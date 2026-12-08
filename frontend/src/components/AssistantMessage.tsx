import { CheckCircle2, ChevronDown, LifeBuoy, ThumbsDown, ThumbsUp } from 'lucide-react'
import { Fragment, useState, type FormEvent, type ReactNode } from 'react'
import { api, type Handoff, type Message, type Source } from '../api'
import { pad2 } from '../lib/format'

export default function AssistantMessage({ message, pending, status, notice, candidates, showRetrieval, conversationId, onHandoff }: {
  message: Message
  pending?: boolean
  status?: 'retrieving' | 'answering'
  notice?: string
  candidates?: Source[]
  showRetrieval: boolean
  conversationId: string | null
  onHandoff?: () => void
}) {
  const [feedback, setFeedback] = useState(message.feedback)
  const noAnswer = message.kind === 'no_answer'

  async function vote(v: number) {
    const next = feedback === v ? 0 : v
    setFeedback(next)
    await api.feedback(message.id, next).catch(() => setFeedback(feedback))
  }

  return (
    <div className="rise">
      <div className="label-caps mb-1.5">NovaDesk assistant</div>
      {pending && status === 'retrieving' && !message.content ? (
        <div className="flex items-center gap-2 text-sm text-muted">
          <span className="pulse-dot h-2 w-2 rounded-full bg-clay-500" /> Searching the knowledge library...
        </div>
      ) : (
        <div className="prose-answer text-[16px] leading-relaxed">
          {renderAnswer(message.content)}
          {pending && <span className="pulse-dot ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 bg-clay-500" />}
        </div>
      )}
      {notice && <p className="mt-2 text-xs text-amber-700">{notice}</p>}

      {message.sources.length > 0 && (
        <div className="mt-4 space-y-2">
          {message.sources.map((s, i) => <SourceCard key={s.chunk_id} source={s} index={i + 1} />)}
        </div>
      )}

      {noAnswer && !pending && (
        <HandoffCard conversationId={conversationId} messageId={message.id}
          alreadyRequested={!!message.handoff_requested} onDone={onHandoff} />
      )}

      {!pending && message.kind === 'answer' && (
        <div className="mt-3 flex items-center gap-1 text-muted">
          <span className="mr-1 text-xs">Helpful?</span>
          <button title="Helpful" onClick={() => vote(1)}
            className={`rounded-md p-1.5 hover:bg-cream-200 ${feedback === 1 ? 'text-sage-600' : ''}`}>
            <ThumbsUp size={14} />
          </button>
          <button title="Not helpful" onClick={() => vote(-1)}
            className={`rounded-md p-1.5 hover:bg-cream-200 ${feedback === -1 ? 'text-clay-600' : ''}`}>
            <ThumbsDown size={14} />
          </button>
          {message.confidence != null && (
            <span className="ml-2 text-xs">Coverage {Math.round(message.confidence * 100)}%</span>
          )}
        </div>
      )}

      {showRetrieval && candidates && candidates.length > 0 && <RetrievalPanel candidates={candidates} />}
    </div>
  )
}

/** Render paragraphs / numbered lists and turn [n] markers into citation chips. */
function renderAnswer(text: string): ReactNode {
  const blocks = text.split(/\n{2,}/)
  return blocks.map((block, bi) => {
    const lines = block.split('\n').filter(Boolean)
    if (lines.length > 1 && lines.every((l) => /^\s*(\d+[.)]|[-*])\s+/.test(l))) {
      const ordered = /^\s*\d/.test(lines[0])
      const items = lines.map((l, i) => <li key={i}>{cite(l.replace(/^\s*(\d+[.)]|[-*])\s+/, ''))}</li>)
      return ordered ? <ol key={bi}>{items}</ol> : <ul key={bi}>{items}</ul>
    }
    return <p key={bi}>{lines.map((l, i) => <Fragment key={i}>{i > 0 && <br />}{cite(l)}</Fragment>)}</p>
  })
}

function cite(line: string): ReactNode {
  const parts = line.split(/(\[\d+\])/g)
  return parts.map((p, i) => {
    const m = p.match(/^\[(\d+)\]$/)
    return m ? (
      <sup key={i} className="mx-0.5 rounded bg-clay-600/10 px-1 py-0.5 text-[10px] font-bold text-clay-600">{m[1]}</sup>
    ) : <Fragment key={i}>{p.replace(/\*\*(.+?)\*\*/g, '$1')}</Fragment>
  })
}

function SourceCard({ source, index }: { source: Source; index: number }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="rounded-xl bg-cream-200/70">
      <button className="flex w-full items-center gap-3 px-4 py-3 text-left" onClick={() => setOpen((o) => !o)}>
        <div className="min-w-0 flex-1">
          <div className="label-caps">Source {pad2(source.n || index)}</div>
          <div className="mt-0.5 truncate text-[15px] font-bold">
            {source.title} <span className="font-normal text-muted">/</span> {source.section}
          </div>
          {source.section_title && <div className="truncate text-xs text-muted">{source.section_title}{source.page ? ` · page ${source.page}` : ''}</div>}
        </div>
        <ChevronDown size={16} className={`shrink-0 text-muted transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <blockquote className="mx-4 mb-3 border-l-2 border-clay-500/50 pl-3 text-sm leading-relaxed text-muted">
          {source.snippet}
        </blockquote>
      )}
    </div>
  )
}

function HandoffCard({ conversationId, messageId, alreadyRequested, onDone }: {
  conversationId: string | null
  messageId: string
  alreadyRequested: boolean
  onDone?: () => void
}) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<Handoff | null>(null)

  if (alreadyRequested || result) {
    return (
      <div className="mt-4 flex items-start gap-3 rounded-xl border border-sage-600/20 bg-sage-600/5 px-4 py-3 text-sm">
        <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-sage-600" />
        <div>
          <div className="font-semibold text-sage-600">Sent to the support team</div>
          <div className="text-muted">
            {result ? `${result.name}, we'll reply to ${result.email}. ` : ''}
            {result?.delivery === 'dry_run' ? 'Recorded in the handoff queue (n8n not connected: dry run).'
              : result?.delivery === 'failed' ? 'Saved to the handoff queue; n8n delivery failed and can be retried.'
                : 'A person will follow up by email.'}
          </div>
        </div>
      </div>
    )
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!conversationId) return
    setBusy(true)
    setError(null)
    try {
      setResult(await api.createHandoff({ name, email, note, conversation_id: conversationId, message_id: messageId }))
      onDone?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-4 rounded-xl border border-clay-600/20 bg-clay-600/5">
      {!open ? (
        <button className="flex w-full items-center gap-2 px-4 py-3 text-left text-[15px] font-semibold text-clay-700"
          onClick={() => setOpen(true)}>
          <LifeBuoy size={17} /> Offer support handoff
          <span className="ml-auto text-xs font-normal text-muted">Talk to a person</span>
        </button>
      ) : (
        <form className="space-y-3 p-4" onSubmit={submit}>
          <div className="flex items-center gap-2 text-[15px] font-semibold text-clay-700">
            <LifeBuoy size={17} /> Hand off to the support team
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name"
              className="rounded-lg border border-cream-300 bg-white px-3 py-2 text-sm outline-none focus:border-clay-500" />
            <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email for the reply"
              className="rounded-lg border border-cream-300 bg-white px-3 py-2 text-sm outline-none focus:border-clay-500" />
          </div>
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} placeholder="Anything else we should know? (optional)"
            className="w-full resize-none rounded-lg border border-cream-300 bg-white px-3 py-2 text-sm outline-none focus:border-clay-500" />
          {error && <p className="text-sm text-red-700">{error}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
            <button className="btn-primary" disabled={busy}>{busy ? 'Sending...' : 'Send to support'}</button>
          </div>
        </form>
      )}
    </div>
  )
}

function RetrievalPanel({ candidates }: { candidates: Source[] }) {
  return (
    <div className="mt-4 rounded-xl border border-dashed border-cream-300 bg-white/60 p-4">
      <div className="label-caps mb-2 !text-muted">Retrieved chunks (hybrid vector + BM25)</div>
      <div className="space-y-2">
        {candidates.map((c) => (
          <div key={c.chunk_id} className="text-xs">
            <div className="flex items-center gap-2">
              <span className="w-5 font-mono text-muted">{c.n}</span>
              <span className="min-w-0 flex-1 truncate font-medium">{c.title} / {c.section} · {c.section_title || 'Overview'}</span>
              <span className="w-24 shrink-0">
                <span className="block h-1.5 rounded-full bg-cream-200">
                  <span className="block h-1.5 rounded-full bg-clay-500" style={{ width: `${Math.round(c.score * 100)}%` }} />
                </span>
              </span>
              <span className="w-10 shrink-0 text-right font-mono text-muted">{c.score.toFixed(2)}</span>
            </div>
          </div>
        ))}
      </div>
      <p className="mt-2 text-[11px] text-muted">Bar = share of the question's key terms found in the chunk (IDF-weighted). Below the threshold, the assistant escalates instead of answering.</p>
    </div>
  )
}
