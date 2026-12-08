import { CheckCircle2, LifeBuoy, RotateCcw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Handoff, type Insights as InsightsT } from '../api'
import { timeAgo } from '../lib/format'

export default function Insights({ onChange }: { onChange: () => void }) {
  const [data, setData] = useState<InsightsT | null>(null)
  const [handoffs, setHandoffs] = useState<Handoff[]>([])
  const [resetting, setResetting] = useState(false)

  const load = useCallback(() => {
    api.insights().then(setData).catch(() => {})
    api.handoffs().then(setHandoffs).catch(() => {})
  }, [])
  useEffect(() => { load() }, [load])

  async function resolve(id: string) {
    await api.resolveHandoff(id)
    load()
    onChange()
  }

  async function reset() {
    if (!confirm('Clear all conversations, handoffs and uploaded documents, then re-sync the sample knowledge folder?')) return
    setResetting(true)
    try { await api.resetDemo() } finally { setResetting(false); load(); onChange() }
  }

  const maxCount = Math.max(1, ...(data?.top_sources.map((s) => s.count) ?? [1]))

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <div className="label-caps">NovaDesk / operations</div>
      <div className="mt-1 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Insights & handoffs</h1>
          <p className="mt-1 text-muted">What customers ask, what the documentation covers, and what needs a person.</p>
        </div>
        <button className="btn-ghost" onClick={reset} disabled={resetting}>
          <RotateCcw size={15} /> {resetting ? 'Resetting...' : 'Reset demo data'}
        </button>
      </div>

      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Questions asked" value={data?.questions ?? '-'} sub={`${data?.conversations ?? 0} conversations`} />
        <Stat label="Answered from sources" value={data?.answer_rate != null ? `${Math.round(data.answer_rate * 100)}%` : '-'}
          sub={`${data?.answered ?? 0} answered · ${data?.unanswered ?? 0} not covered`} />
        <Stat label="Open handoffs" value={data?.handoffs_open ?? '-'} sub={`${data?.handoffs_total ?? 0} total`} accent />
        <Stat label="Answer feedback" value={`${data?.feedback_up ?? 0} / ${data?.feedback_down ?? 0}`} sub="helpful / not helpful" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        <section className="card p-6 lg:col-span-3">
          <h2 className="text-lg font-bold">Support handoff queue</h2>
          <p className="text-sm text-muted">Questions the assistant could not answer, escalated by customers. n8n notifies Slack and email.</p>
          <div className="mt-4 space-y-3">
            {handoffs.length === 0 && <p className="py-6 text-center text-sm text-muted">No handoffs yet. Ask something the docs don't cover, e.g. "Can I get a custom SLA?"</p>}
            {handoffs.map((h) => (
              <div key={h.id} className={`rounded-xl border p-4 ${h.status === 'open' ? 'border-clay-600/25 bg-clay-600/5' : 'border-cream-300/70 bg-cream-100/50'}`}>
                <div className="flex items-start gap-3">
                  {h.status === 'open'
                    ? <LifeBuoy size={18} className="mt-0.5 shrink-0 text-clay-600" />
                    : <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-sage-600" />}
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold">"{h.question}"</div>
                    <div className="mt-0.5 text-sm text-muted">
                      {h.name} · {h.email} · {timeAgo(h.created_at)}
                    </div>
                    {h.note && <div className="mt-1 text-sm">Note: {h.note}</div>}
                    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                      <DeliveryBadge h={h} />
                      {h.conversation_id && <Link className="text-clay-600 hover:underline" to={`/c/${h.conversation_id}`}>Open conversation</Link>}
                    </div>
                  </div>
                  {h.status === 'open'
                    ? <button className="btn-ghost !px-3 !py-1.5 text-xs" onClick={() => resolve(h.id)}>Mark resolved</button>
                    : <span className="text-xs font-semibold text-sage-600">Resolved</span>}
                </div>
              </div>
            ))}
          </div>
        </section>

        <div className="space-y-6 lg:col-span-2">
          <section className="card p-6">
            <h2 className="text-lg font-bold">Knowledge gaps</h2>
            <p className="text-sm text-muted">Recent questions with no supporting source. Add these to the docs.</p>
            <ul className="mt-3 divide-y divide-cream-300/60">
              {data?.knowledge_gaps.length === 0 && <li className="py-3 text-sm text-muted">No gaps recorded.</li>}
              {data?.knowledge_gaps.map((g) => (
                <li key={g.message_id} className="flex items-center gap-2 py-2.5 text-sm">
                  <span className="min-w-0 flex-1 truncate">{g.question}</span>
                  {g.handed_off ? <span className="shrink-0 text-xs text-clay-600">handed off</span> : null}
                  <span className="shrink-0 text-xs text-muted">{timeAgo(g.created_at)}</span>
                </li>
              ))}
            </ul>
          </section>

          <section className="card p-6">
            <h2 className="text-lg font-bold">Most cited sources</h2>
            <div className="mt-3 space-y-3">
              {data?.top_sources.length === 0 && <p className="text-sm text-muted">Ask a few questions to see which documents answer them.</p>}
              {data?.top_sources.map((s) => (
                <div key={`${s.title}-${s.section}`} className="text-sm">
                  <div className="flex justify-between gap-2">
                    <span className="truncate font-medium">{s.title} / {s.section}</span>
                    <span className="font-mono text-muted">{s.count}</span>
                  </div>
                  <div className="mt-1 h-1.5 rounded-full bg-cream-200">
                    <div className="h-1.5 rounded-full bg-clay-500" style={{ width: `${(s.count / maxCount) * 100}%` }} />
                  </div>
                  {s.section_title && <div className="mt-0.5 truncate text-xs text-muted">{s.section_title}</div>}
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}

function Stat({ label, value, sub, accent }: { label: string; value: string | number; sub: string; accent?: boolean }) {
  return (
    <div className="card px-5 py-4">
      <div className="text-sm text-muted">{label}</div>
      <div className={`mt-1 text-2xl font-bold ${accent ? 'text-clay-600' : ''}`}>{value}</div>
      <div className="mt-0.5 text-xs text-muted">{sub}</div>
    </div>
  )
}

function DeliveryBadge({ h }: { h: Handoff }) {
  const map = {
    sent: ['bg-sage-600/10 text-sage-600', 'Sent via n8n'],
    dry_run: ['bg-cream-200 text-muted', 'n8n dry run'],
    failed: ['bg-red-50 text-red-700', 'n8n delivery failed'],
    '': ['bg-cream-200 text-muted', 'Pending'],
  } as const
  const [cls, label] = map[h.delivery]
  return <span className={`rounded-full px-2 py-0.5 font-medium ${cls}`} title={h.delivery_detail}>{label}</span>
}
