import { ArrowDown, ArrowRight } from 'lucide-react'
import type { ReactNode } from 'react'
import type { AppConfig } from '../api'
import { PROVIDER_LABEL, STORE_LABEL } from '../lib/format'

export default function Architecture({ config }: { config: AppConfig | null }) {
  const store = config ? STORE_LABEL[config.vector_store] : 'Local / Supabase pgvector'
  const emb = config ? (config.semantic_embeddings ? 'OpenAI embeddings' : 'Local hashed embeddings') : 'Embeddings'
  const llm = config ? PROVIDER_LABEL[config.llm_provider] : 'Claude / OpenAI'

  return (
    <div className="mx-auto max-w-5xl px-8 py-8">
      <div className="label-caps">NovaDesk / architecture</div>
      <h1 className="mt-1 text-3xl font-bold tracking-tight">RAG solution architecture</h1>
      <p className="mt-1 text-muted">Two pipelines: document indexing and question answering.</p>
      <hr className="my-6 border-cream-300" />

      <Pipeline label="01 / Index knowledge" steps={[
        ['Documents', 'PDF, Markdown, TXT · folder sync or upload'],
        ['Load & split', 'Section-aware chunks (LangChain splitter)'],
        ['Embed & store', `${emb} → ${store}`],
      ]} />
      <div className="my-2 flex justify-end pr-[15%] text-clay-600"><ArrowDown size={22} /></div>
      <Pipeline label="02 / Answer questions" steps={[
        ['User question', 'Chat UI, API or n8n webhook + memory'],
        ['Retrieve context', 'Hybrid vector + BM25, rank fusion'],
        ['Generate answer', `${llm} + source references`],
      ]} />
      <div className="mt-4 rounded-xl bg-cream-200 px-5 py-4 text-[17px] font-semibold">
        If context is insufficient: say so and offer human support (handoff → n8n → Slack + email).
      </div>

      <h2 className="mt-12 text-2xl font-bold">Automation workflows (n8n)</h2>
      <p className="mt-1 text-muted">Import from <code>n8n/workflows/</code>. Each one calls the NovaDesk API or is called by it.</p>
      <div className="mt-5 grid gap-4 md:grid-cols-3">
        <Flow title="Document sync" trigger="Schedule (every 15 min)"
          steps={['POST /api/sync', 'IF files changed', 'Post summary to Slack']} />
        <Flow title="Chat webhook" trigger="Webhook POST /novadesk-chat"
          steps={['POST /api/chat', 'Return answer + sources', 'Use from Slack, WhatsApp, forms']} />
        <Flow title="Support handoff" trigger="Webhook from NovaDesk"
          steps={['Check shared secret', 'Slack alert to #support', 'Email the support inbox']} />
      </div>

      <h2 className="mt-12 text-2xl font-bold">Grounding rules</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Rule title="Source available" tone="ok"
          body="At least one retrieved chunk covers the question's key terms (or passes the semantic score with OpenAI embeddings). The answer uses only those chunks and cites them." />
        <Rule title="Source unavailable" tone="warn"
          body="Nothing relevant was retrieved, or the LLM replies NO_ANSWER. The assistant says it could not find the answer and offers a support handoff instead of guessing." />
      </div>

      {config && (
        <>
          <h2 className="mt-12 text-2xl font-bold">Current configuration</h2>
          <div className="card mt-4 grid gap-x-8 gap-y-2 p-6 text-sm sm:grid-cols-2">
            <KV k="Answer generation" v={`${PROVIDER_LABEL[config.llm_provider]}${config.llm_model ? ` (${config.llm_model})` : ''}`} />
            <KV k="Embeddings" v={config.embeddings} />
            <KV k="Vector store" v={STORE_LABEL[config.vector_store]} />
            <KV k="Chunks retrieved per question" v={String(config.top_k)} />
            <KV k="Grounding threshold" v={`${Math.round(config.min_coverage * 100)}% term coverage`} />
            <KV k="Conversation memory" v={`last ${config.memory_turns} messages`} />
            <KV k="Folder auto-sync" v={config.sync_interval_seconds ? `every ${config.sync_interval_seconds}s` : 'via n8n / manual'} />
            <KV k="n8n webhooks" v={config.n8n_configured ? 'connected' : 'dry run (not configured)'} />
          </div>
        </>
      )}
    </div>
  )
}

function Pipeline({ label, steps }: { label: string; steps: [string, string][] }) {
  return (
    <div>
      <div className="mb-3 text-lg font-bold uppercase tracking-wide text-clay-600">{label}</div>
      <div className="grid grid-cols-[1fr_auto_1fr_auto_1fr] items-center gap-2">
        {steps.map(([t, d], i) => (
          <Step key={t} last={i === steps.length - 1}>
            <div className="text-lg font-bold">{t}</div>
            <div className="text-sm text-muted">{d}</div>
          </Step>
        ))}
      </div>
    </div>
  )
}

function Step({ children, last }: { children: ReactNode; last: boolean }) {
  return (
    <>
      <div className="h-full rounded-xl border border-cream-300 bg-cream-50 px-5 py-4">{children}</div>
      {!last && <ArrowRight size={20} className="text-clay-600" />}
    </>
  )
}

function Flow({ title, trigger, steps }: { title: string; trigger: string; steps: string[] }) {
  return (
    <div className="card p-5">
      <div className="font-bold">{title}</div>
      <div className="label-caps mt-2 !normal-case !tracking-normal">{trigger}</div>
      <ol className="mt-3 space-y-1.5 text-sm text-muted">
        {steps.map((s, i) => (
          <li key={s} className="flex gap-2"><span className="font-mono text-clay-600">{i + 1}</span>{s}</li>
        ))}
      </ol>
    </div>
  )
}

function Rule({ title, body, tone }: { title: string; body: string; tone: 'ok' | 'warn' }) {
  return (
    <div className="card p-5">
      <div className={`text-lg font-bold ${tone === 'ok' ? 'text-sage-600' : 'text-clay-600'}`}>{title}</div>
      <p className="mt-2 text-sm text-muted">{body}</p>
    </div>
  )
}

function KV({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4 border-b border-cream-300/50 py-1.5">
      <span className="text-muted">{k}</span>
      <span className="text-right font-medium">{v}</span>
    </div>
  )
}
