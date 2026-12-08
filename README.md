# NovaDesk: RAG Chatbot & Knowledge Base Automation

**An AI knowledge assistant that answers customer questions from company documents, cites the exact source section, and hands off to a person when the documentation doesn't cover the question.**

Built with **FastAPI · LangChain · Claude / OpenAI · Supabase (pgvector) · n8n · React**.

![Grounded answer with source reference and retrieval trace](docs/screenshots/retrieval.png)

> NovaDesk is a fictional help-desk SaaS company. The sample knowledge base (`knowledge/`) is generated demo content.

---

## What it does

| | |
|---|---|
| **Answers with source references** | Every answer shows where it came from, e.g. *Subscription Guide / Section 3*, and you can expand it to see the original passage. |
| **Grounded or nothing** | If no retrieved passage covers the question, the bot says *"I could not find this in the available documentation"* instead of guessing. |
| **Human escalation** | Unanswered questions offer a **support handoff**. The customer leaves a name and email, and n8n alerts Slack and emails the support inbox with the full transcript. |
| **Conversational memory** | Follow-ups work: *"Is there a free trial?"* → *"Do I need a credit card for it?"* |
| **Knowledge library** | Upload PDF, Markdown or TXT files, or drop them in a synced folder. Files are split into chunks by section and their status is tracked (indexed / failed). |
| **Automated document sync** | New, changed and deleted files are detected by content hash, triggered by n8n on a schedule, by the UI, or by an interval timer. |
| **Insights** | Answer rate, open handoffs, the most-cited sources, and a list of **knowledge gaps** (questions the docs don't cover yet). |
| **Runs with zero keys** | Demo mode uses local embeddings and answers by quoting the source text directly. Add a Claude or OpenAI key to get answers written by an LLM. |

## Screenshots

| Grounded answers + memory | Source unavailable → support handoff |
|---|---|
| ![Chat](docs/screenshots/chat.png) | ![Escalation](docs/screenshots/escalation.png) |

| Knowledge library | Insights & handoff queue |
|---|---|
| ![Library](docs/screenshots/library.png) | ![Insights](docs/screenshots/insights.png) |

![Architecture](docs/screenshots/architecture.png)

## Architecture

```mermaid
flowchart LR
    subgraph Index["01 / Index knowledge"]
        D[PDF / MD / TXT<br/>folder sync or upload] --> L[Load & split<br/>section-aware chunks]
        L --> E[Embed<br/>OpenAI or local]
        E --> V[(Vector store<br/>local or Supabase pgvector)]
    end
    subgraph Answer["02 / Answer questions"]
        Q[Question + memory] --> R[Hybrid retrieval<br/>vector + BM25, RRF]
        V --> R
        R --> G{Grounded?}
        G -- yes --> A[Answer + citations<br/>Claude / OpenAI / quoted]
        G -- no --> H[Offer support handoff]
    end
    H --> N[n8n webhook] --> S[Slack + email]
    N8[n8n schedule] -->|POST /api/sync| D
```

**Retrieval.** Each question is searched two ways: by vector similarity, and by BM25 keyword scoring over every chunk (BM25 is a standard keyword-relevance ranking). The two ranked lists are merged with *reciprocal rank fusion*, a method that rewards chunks ranked highly by either search.

**Grounding check.** For each retrieved chunk, NovaDesk measures how many of the question's key terms it contains. Rarer terms count for more (IDF weighting), so a match on "SLA" matters more than a match on "plan". A question counts as answerable when one chunk covers at least `MIN_COVERAGE` (default 55%) of the weighted terms. With OpenAI embeddings, a cosine similarity of at least `MIN_SEMANTIC_SCORE` also qualifies.

**LLM safeguard.** The LLM only sees the numbered sources, must cite them as `[n]`, and must reply `NO_ANSWER` when the sources don't contain the answer. That reply becomes a handoff offer, and only the sources the LLM actually cited are shown.

**Section-aware chunks.** PDF headings such as `3. Upgrading or changing your plan` and Markdown `##` headings are carried onto every chunk. That is what makes citations like *Subscription Guide / Section 3* possible.

## Quick start (demo mode, no API keys)

Requirements: Python 3.11+, Node 20+.

```bash
git clone https://github.com/harsh8050/novadesk-rag-chatbot.git
cd novadesk-rag-chatbot

# backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r backend/requirements.txt
cp .env.example .env
uvicorn app.main:app --app-dir backend --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

On first start, the six sample documents in `knowledge/` are indexed automatically. Try these:

- *How do I upgrade my subscription?* → Subscription Guide / Section 3
- *Is there a free trial?*, then *Do I need a credit card for it?* (follow-up memory)
- *Can I get a custom SLA?* → not in the docs → **Offer support handoff**

### With Docker (app + n8n)

```bash
cp .env.example .env
docker compose up --build                       # app :8000, n8n :5678
docker compose --profile pgvector up --build    # + Postgres/pgvector (set VECTOR_STORE=pgvector)
```

## Configuration

Everything is configured through `.env` (see [.env.example](.env.example)).

| Setting | Options | Default |
|---|---|---|
| `LLM_PROVIDER` | `auto` · `anthropic` · `openai` · `extractive` | `auto`: Claude if `ANTHROPIC_API_KEY` is set, else OpenAI, else demo |
| `ANTHROPIC_MODEL` / `OPENAI_CHAT_MODEL` | model ids | `claude-opus-5-5` / `gpt-5-mini` |
| `EMBEDDINGS_PROVIDER` | `auto` · `openai` · `local` | OpenAI `text-embedding-3-small` when `OPENAI_API_KEY` is set |
| `VECTOR_STORE` | `local` · `pgvector` | `local` (SQLite + NumPy) |
| `DATABASE_URL` | Supabase / Postgres URI | needed for `pgvector` |
| `TOP_K`, `CHUNK_SIZE`, `CHUNK_OVERLAP` | retrieval tuning | 4, 900, 120 |
| `MIN_COVERAGE`, `MIN_SEMANTIC_SCORE` | grounding thresholds | 0.55, 0.45 |
| `MEMORY_TURNS` | conversation memory | 6 messages |
| `N8N_WEBHOOK_BASE`, `N8N_WEBHOOK_SECRET` | handoff webhook | empty = dry run |
| `SYNC_INTERVAL_SECONDS` | auto-sync the knowledge folder | 0 (off) |

If you change the embedding model, every document is re-embedded automatically on the next start.

### Supabase (pgvector)

1. In Supabase, open **Database → Extensions** and enable `vector`.
2. Optionally, run [`supabase/migrations/001_novadesk_chunks.sql`](supabase/migrations/001_novadesk_chunks.sql). It creates the `novadesk_chunks` table, an HNSW index and a `match_novadesk_chunks()` RPC function.
3. Set `VECTOR_STORE=pgvector` and `DATABASE_URL=<your Supabase connection string>`.

If you skip step 2, NovaDesk creates the table itself and sizes the `vector(n)` column to match the active embedding model. Chunk text and metadata (title, category, section, page) are stored alongside each vector, so other Supabase clients and the n8n Supabase node can query the same table.

## n8n workflows

Import the files from [`n8n/workflows/`](n8n/workflows) (generated by `n8n/build_workflows.py`):

| Workflow | Trigger | What it does |
|---|---|---|
| **Document sync** | Every 15 min | `POST /api/sync`, then, if any files changed, posts a summary to Slack |
| **Chat webhook** | `POST /webhook/novadesk-chat` | Forwards `{message, conversation_id}` to `/api/chat` and returns the answer and sources. Use it to plug the bot into Slack, WhatsApp, forms or a website. |
| **Support handoff** | `POST /webhook/novadesk-support-handoff` (called by NovaDesk) | Checks the shared secret, alerts Slack, emails the support inbox with the transcript, and replies to NovaDesk |

Environment variables on the n8n container: `NOVADESK_API_URL`, `NOVADESK_WEBHOOK_SECRET` (must equal NovaDesk's `N8N_WEBHOOK_SECRET`), `SLACK_WEBHOOK_URL`, `SUPPORT_INBOX_EMAIL`. The email step also needs an SMTP credential named *NovaDesk SMTP*.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/chat/stream` | Chat as a Server-Sent Events stream: `meta`, `retrieval`, `sources`, `token`, `done` |
| `POST` | `/api/chat` | Chat as plain JSON (used by n8n and bots) |
| `POST` | `/api/search` | Retrieval only, with scores and matched terms |
| `GET` | `/api/conversations[/{id}]` | Conversation history, including the chunks retrieved for each answer |
| `GET/POST/DELETE` | `/api/documents` | List, upload (multipart), re-index and delete documents |
| `POST` | `/api/sync` | Re-scan the knowledge folder |
| `POST/GET` | `/api/handoffs` | Create or list handoffs; `POST /api/handoffs/{id}/resolve` resolves one |
| `GET` | `/api/insights` | Answer rate, knowledge gaps, top sources, feedback |

Example:

```bash
curl -s localhost:8000/api/chat -H 'Content-Type: application/json' \
  -d '{"message": "How long are backups kept?"}'
# {"conversation_id": "...", "kind": "answer",
#  "answer": "Encrypted backups are taken every day and kept for 35 days. ...",
#  "sources": [{"title": "Security FAQ", "section": "Section 5", ...}], "handoff_offered": false}
```

## Project structure

```
backend/app/
  main.py              FastAPI routes
  rag/loaders.py       PDF / Markdown / TXT -> sections -> chunks (LangChain splitter)
  rag/embeddings.py    OpenAI embeddings or local hashed embeddings
  rag/indexer.py       indexing pipeline, folder sync by content hash, re-embedding
  rag/retriever.py     hybrid vector + BM25 retrieval, grounding check
  rag/answer.py        memory, answer generation, escalation, persistence
  llm/                 Claude (Anthropic SDK) and OpenAI streaming answerers
  stores/              local (SQLite + NumPy) and pgvector (Supabase) vector stores
  handoff.py           human escalation + n8n webhook
backend/tests/         pytest suite (ingestion, chat, grounding, handoffs, LLM path, pgvector)
frontend/src/          React + TypeScript + Tailwind UI
knowledge/             sample company documents (synced folder)
n8n/                   workflow generator + importable workflows
supabase/migrations/   pgvector schema + match function
```

## Tests

```bash
pip install -r backend/requirements-dev.txt
pytest backend/tests
```

28 tests cover:

- **Parsing and indexing:** section parsing, chunking, folder sync idempotency, and the upload, re-index and delete flow.
- **Answers:** grounded answers that cite the correct section, refusals that offer a handoff, follow-up memory, and the SSE stream.
- **Handoffs:** creation, validation, duplicate protection and the insights page.
- **LLM path, with a simulated provider:** only cited sources are kept, a `NO_ANSWER` reply becomes an escalation, and a provider error falls back to a quoted answer.

With `pip install pgserver` installed, one more test runs the whole flow against a real Postgres + pgvector instance. It starts from the Supabase migration's table.

## Notes & limitations

- The **local embeddings** are hashed bag-of-words vectors: they need no download and no key, but they match words rather than meaning. A question that uses a synonym the docs don't contain can miss. Set `OPENAI_API_KEY` to switch to semantic embeddings.
- The Claude and OpenAI answer paths are covered by tests that simulate the provider. They need your own API key to run for real.
- The n8n workflow JSON is generated for n8n 1.x node versions. Review the Slack and SMTP steps after importing.
- There is no authentication: run it behind your own auth or a reverse proxy before exposing it publicly.

## License

MIT, see [LICENSE](LICENSE).
