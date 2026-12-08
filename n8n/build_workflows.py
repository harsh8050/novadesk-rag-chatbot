"""Generate the importable n8n workflow JSON files in ./workflows.

1. document-sync.json    Schedule (15 min) -> POST /api/sync -> IF anything changed -> Slack summary
2. chat-webhook.json     Webhook /novadesk-chat -> POST /api/chat -> respond with answer + sources
3. support-handoff.json  Webhook /novadesk-support-handoff (called by NovaDesk) -> check secret
                         -> Slack alert -> email the support inbox -> respond

Environment variables read by the workflows (set them on the n8n container):
    NOVADESK_API_URL           e.g. http://novadesk:8000 inside docker compose
    NOVADESK_WEBHOOK_SECRET    must equal N8N_WEBHOOK_SECRET in NovaDesk's .env
    SLACK_WEBHOOK_URL          Slack incoming-webhook URL
    SUPPORT_INBOX_EMAIL        where handoffs are emailed
Run:  python n8n/build_workflows.py
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

OUT = Path(__file__).parent / "workflows"
NS = uuid.UUID("3b8f6a52-1c4e-4f0a-9a7e-5d2c8b1e7f30")
API = "$env.NOVADESK_API_URL"


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def node(wf: str, name: str, type_: str, version: float, pos: list[int], params: dict, **extra) -> dict:
    return {"id": uid(wf, name), "name": name, "type": type_, "typeVersion": version, "position": pos,
            "parameters": params, **extra}


def webhook(wf: str, name: str, path: str, pos: list[int]) -> dict:
    return node(wf, name, "n8n-nodes-base.webhook", 2, pos,
                {"httpMethod": "POST", "path": path, "responseMode": "responseNode", "options": {}},
                webhookId=uid(wf, "hook"))


def http_post(wf: str, name: str, url_expr: str, body_expr: str, pos: list[int]) -> dict:
    return node(wf, name, "n8n-nodes-base.httpRequest", 4.2, pos, {
        "method": "POST", "url": "=" + url_expr, "sendBody": True, "specifyBody": "json",
        "jsonBody": "={{ JSON.stringify(" + body_expr + ") }}", "options": {"timeout": 60000}})


def slack(wf: str, name: str, text_expr: str, pos: list[int]) -> dict:
    return http_post(wf, name, "{{ $env.SLACK_WEBHOOK_URL }}", "{ text: " + text_expr + " }", pos)


def if_node(wf: str, name: str, left: str, op: dict, right: str, pos: list[int]) -> dict:
    return node(wf, name, "n8n-nodes-base.if", 2, pos, {"options": {}, "conditions": {
        "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
        "combinator": "and",
        "conditions": [{"id": uid(wf, name, "cond"), "leftValue": left, "rightValue": right, "operator": op}]}})


def respond(wf: str, name: str, body_expr: str, code: int, pos: list[int]) -> dict:
    return node(wf, name, "n8n-nodes-base.respondToWebhook", 1.1, pos, {
        "respondWith": "json", "responseBody": "={{ JSON.stringify(" + body_expr + ") }}",
        "options": {"responseCode": code}})


def workflow(name: str, nodes: list[dict], edges: list[tuple[str, int, str]]) -> dict:
    connections: dict = {}
    for src, out, dst in edges:
        outs = connections.setdefault(src, {"main": []})["main"]
        while len(outs) <= out:
            outs.append([])
        outs[out].append({"node": dst, "type": "main", "index": 0})
    return {"name": name, "nodes": nodes, "connections": connections, "active": False,
            "settings": {"executionOrder": "v1"}, "pinData": {}, "tags": []}


def document_sync() -> dict:
    wf = "sync"
    trigger = node(wf, "Every 15 minutes", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 300],
                   {"rule": {"interval": [{"field": "minutes", "minutesInterval": 15}]}})
    sync = http_post(wf, "Sync knowledge folder", "{{ " + API + " }}/api/sync", "{}", [240, 300])
    changed = if_node(wf, "Anything changed?",
                      "={{ $json.added.length + $json.updated.length + $json.removed.length + $json.failed.length }}",
                      {"type": "number", "operation": "gt"}, "0", [480, 300])
    notify = slack(wf, "Post summary to Slack",
                   "':books: NovaDesk knowledge sync | added: ' + ($json.added.join(', ') || '-') + "
                   "' | updated: ' + ($json.updated.join(', ') || '-') + ' | removed: ' + "
                   "($json.removed.join(', ') || '-') + ($json.failed.length ? ' | FAILED: ' + "
                   "$json.failed.join(', ') : '')", [720, 200])
    done = node(wf, "No changes", "n8n-nodes-base.noOp", 1, [720, 400], {})
    return workflow("NovaDesk - Document sync", [trigger, sync, changed, notify, done], [
        (trigger["name"], 0, sync["name"]), (sync["name"], 0, changed["name"]),
        (changed["name"], 0, notify["name"]), (changed["name"], 1, done["name"])])


def chat_webhook() -> dict:
    wf = "chat"
    hook = webhook(wf, "Incoming question", "novadesk-chat", [0, 300])
    ask = http_post(wf, "Ask NovaDesk", "{{ " + API + " }}/api/chat",
                    "{ message: $json.body.message, conversation_id: $json.body.conversation_id ?? null, "
                    "channel: $json.body.channel ?? 'n8n' }", [240, 300])
    reply = respond(wf, "Respond with answer",
                    "{ answer: $json.answer, kind: $json.kind, sources: $json.sources.map(s => s.title + ' / ' + "
                    "s.section), handoff_offered: $json.handoff_offered, conversation_id: $json.conversation_id }",
                    200, [480, 300])
    return workflow("NovaDesk - Chat webhook", [hook, ask, reply], [
        (hook["name"], 0, ask["name"]), (ask["name"], 0, reply["name"])])


def support_handoff() -> dict:
    wf = "handoff"
    hook = webhook(wf, "NovaDesk handoff", "novadesk-support-handoff", [0, 300])
    check = if_node(wf, "Valid secret?", "={{ $json.headers['x-novadesk-secret'] ?? '' }}",
                    {"type": "string", "operation": "equals"}, "={{ $env.NOVADESK_WEBHOOK_SECRET ?? '' }}",
                    [240, 300])
    body = "$('NovaDesk handoff').item.json.body"
    alert = slack(wf, "Alert #support on Slack",
                  f"':sos: *Support handoff* from ' + {body}.customer.name + ' <' + {body}.customer.email + '> | "
                  f"Question: ' + {body}.question + ({body}.note ? ' | Note: ' + {body}.note : '') + "
                  f"' | ID ' + {body}.handoff_id", [480, 200])
    mail = node(wf, "Email support inbox", "n8n-nodes-base.emailSend", 2.1, [720, 200], {
        "fromEmail": "={{ $env.SUPPORT_FROM_EMAIL ?? 'assistant@novadesk.example' }}",
        "toEmail": "={{ $env.SUPPORT_INBOX_EMAIL ?? 'support@novadesk.example' }}",
        "subject": "=NovaDesk handoff: {{ " + body + ".question.slice(0, 80) }}",
        "emailFormat": "text",
        "text": "=Customer: {{ " + body + ".customer.name }} <{{ " + body + ".customer.email }}>\n"
                "Question: {{ " + body + ".question }}\nNote: {{ " + body + ".note || '-' }}\n\n"
                "Transcript:\n{{ " + body + ".transcript.map(m => m.role + ': ' + m.content).join('\\n') }}",
        "options": {"appendAttribution": False}},
        credentials={"smtp": {"id": "novadesk-smtp", "name": "NovaDesk SMTP"}})
    ok = respond(wf, "Respond: accepted", "{ ok: true, handoff_id: " + body + ".handoff_id }", 200, [960, 200])
    deny = respond(wf, "Respond: unauthorized", "{ ok: false, error: 'invalid secret' }", 401, [480, 420])
    return workflow("NovaDesk - Support handoff", [hook, check, alert, mail, ok, deny], [
        (hook["name"], 0, check["name"]), (check["name"], 0, alert["name"]), (check["name"], 1, deny["name"]),
        (alert["name"], 0, mail["name"]), (mail["name"], 0, ok["name"])])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for fname, wf in {"document-sync.json": document_sync(), "chat-webhook.json": chat_webhook(),
                      "support-handoff.json": support_handoff()}.items():
        (OUT / fname).write_text(json.dumps(wf, indent=2) + "\n", encoding="utf-8")
        print("wrote", OUT / fname)


if __name__ == "__main__":
    main()
