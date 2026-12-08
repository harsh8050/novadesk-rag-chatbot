import { BarChart3, BookOpen, MessagesSquare, Workflow } from 'lucide-react'
import type { ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import type { AppConfig } from '../api'
import { PROVIDER_LABEL, STORE_LABEL } from '../lib/format'

const NAV = [
  { to: '/', label: 'Knowledge assistant', icon: MessagesSquare },
  { to: '/library', label: 'Knowledge library', icon: BookOpen },
  { to: '/insights', label: 'Insights & handoffs', icon: BarChart3 },
  { to: '/architecture', label: 'Architecture', icon: Workflow },
]

export default function Layout({ config, openHandoffs, children }: {
  config: AppConfig | null
  openHandoffs: number
  children: ReactNode
}) {
  const { pathname } = useLocation()
  return (
    <div className="flex h-full min-h-0">
      <aside className="flex w-64 shrink-0 flex-col border-r border-cream-300/70 bg-cream-50">
        <div className="px-6 pt-6 pb-5">
          <div className="flex items-center gap-2.5">
            <div className="grid h-9 w-9 place-items-center rounded-xl bg-clay-600 text-lg font-bold text-cream-50">N</div>
            <div>
              <div className="text-[17px] font-bold leading-tight">NovaDesk</div>
              <div className="text-xs text-muted">Knowledge assistant</div>
            </div>
          </div>
        </div>
        <nav className="flex flex-col gap-1 px-3">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to !== '/'}
              className={({ isActive }) => {
                const active = to === '/' ? pathname === '/' || pathname.startsWith('/c/') : isActive
                return `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  active ? 'bg-cream-200 text-ink' : 'text-muted hover:bg-cream-100 hover:text-ink'}`
              }}
            >
              <Icon size={17} />
              <span className="flex-1">{label}</span>
              {to === '/insights' && openHandoffs > 0 && (
                <span className="rounded-full bg-clay-600 px-2 py-0.5 text-[11px] font-semibold text-white">{openHandoffs}</span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="mt-auto space-y-2 p-4">
          <div className="rounded-xl border border-cream-300/70 bg-cream-100 p-3 text-xs">
            <div className="label-caps mb-2">Runtime</div>
            {config ? (
              <dl className="space-y-1.5 text-muted">
                <Row k="Answers" v={PROVIDER_LABEL[config.llm_provider] ?? config.llm_provider} />
                <Row k="Embeddings" v={config.semantic_embeddings ? 'OpenAI' : 'Local (hashed)'} />
                <Row k="Vectors" v={STORE_LABEL[config.vector_store]} />
                <Row k="Indexed" v={`${config.documents} docs · ${config.chunks} chunks`} />
                <Row k="n8n" v={config.n8n_configured ? 'Connected' : 'Dry run'} />
              </dl>
            ) : (
              <div className="text-muted">API offline</div>
            )}
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 overflow-y-auto">{children}</main>
    </div>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-2">
      <dt>{k}</dt>
      <dd className="truncate text-right font-medium text-ink">{v}</dd>
    </div>
  )
}
