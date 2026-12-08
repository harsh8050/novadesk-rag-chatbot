import { ArrowUp, Plus, Search, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, streamChat, type AppConfig, type Conversation, type Message, type Source } from '../api'
import AssistantMessage from '../components/AssistantMessage'
import { PROVIDER_LABEL, SUGGESTED_QUESTIONS, timeAgo } from '../lib/format'

type Pending = {
  question: string
  text: string
  sources: Source[]
  candidates: Source[]
  grounded: boolean | null
  status: 'retrieving' | 'answering'
  notice?: string
}

export default function Chat({ config, onChange }: { config: AppConfig | null; onChange: () => void }) {
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<Message[]>([])
  const [retrievals, setRetrievals] = useState<Record<string, Source[]>>({})
  const [pending, setPending] = useState<Pending | null>(null)
  const [input, setInput] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [showRetrieval, setShowRetrieval] = useState(() => new URLSearchParams(window.location.search).has('debug'))
  const scroller = useRef<HTMLDivElement>(null)
  const activeId = useRef<string | null>(conversationId ?? null)

  const loadConversations = useCallback(() => {
    api.conversations().then(setConversations).catch(() => {})
  }, [])

  useEffect(() => { loadConversations() }, [loadConversations])

  useEffect(() => {
    activeId.current = conversationId ?? null
    if (!conversationId) { setMessages([]); return }
    if (pending) return // the stream that created this conversation is still filling it
    api.conversation(conversationId).then((c) => setMessages(c.messages ?? [])).catch(() => navigate('/'))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId])

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' })
  }, [messages, pending?.text, pending?.status])

  async function send(text: string) {
    const question = text.trim()
    if (!question || pending) return
    setInput('')
    setError(null)
    const tempUser: Message = {
      id: `tmp-${Date.now()}`, role: 'user', content: question, kind: 'question', sources: [],
      confidence: null, provider: null, feedback: 0, created_at: new Date().toISOString(),
    }
    setMessages((m) => [...m, tempUser])
    setPending({ question, text: '', sources: [], candidates: [], grounded: null, status: 'retrieving' })
    let candidates: Source[] = []
    try {
      await streamChat(question, activeId.current, (e) => {
        if (e.type === 'meta') {
          if (activeId.current !== e.conversation_id) {
            activeId.current = e.conversation_id
            navigate(`/c/${e.conversation_id}`, { replace: !conversationId })
          }
          setMessages((m) => m.map((x) => (x.id === tempUser.id ? { ...x, id: e.user_message_id } : x)))
        } else if (e.type === 'retrieval') {
          candidates = e.candidates
          setPending((p) => p && { ...p, candidates: e.candidates, grounded: e.grounded, status: 'answering' })
        } else if (e.type === 'sources') {
          setPending((p) => p && { ...p, sources: e.sources })
        } else if (e.type === 'token') {
          setPending((p) => p && { ...p, text: p.text + e.text, status: 'answering' })
        } else if (e.type === 'notice') {
          setPending((p) => p && { ...p, notice: e.text })
        } else if (e.type === 'error') {
          setError(e.message)
        } else if (e.type === 'done') {
          const msg: Message = {
            id: e.message_id, role: 'assistant', content: e.content, kind: e.kind, sources: e.sources,
            confidence: e.confidence, provider: null, feedback: 0, created_at: new Date().toISOString(),
          }
          setRetrievals((r) => ({ ...r, [e.message_id]: candidates }))
          setMessages((m) => [...m, msg])
          setPending(null)
        }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setPending(null)
      loadConversations()
      onChange()
    }
  }

  async function remove(id: string) {
    await api.deleteConversation(id)
    if (id === conversationId) navigate('/')
    loadConversations()
    onChange()
  }

  const empty = messages.length === 0 && !pending

  return (
    <div className="flex h-full min-h-0">
      {/* conversation list */}
      <section className="hidden w-64 shrink-0 flex-col border-r border-cream-300/70 bg-cream-100/60 lg:flex">
        <div className="p-4">
          <button className="btn-ghost w-full" onClick={() => navigate('/')}>
            <Plus size={16} /> New conversation
          </button>
        </div>
        <div className="label-caps px-5 pb-2">Recent</div>
        <div className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-4">
          {conversations.length === 0 && <p className="px-3 text-xs text-muted">No conversations yet.</p>}
          {conversations.map((c) => (
            <div key={c.id}
              className={`group flex cursor-pointer items-start gap-2 rounded-lg px-3 py-2 text-sm ${
                c.id === conversationId ? 'bg-cream-200' : 'hover:bg-cream-200/60'}`}
              onClick={() => navigate(`/c/${c.id}`)}>
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{c.title}</div>
                <div className="text-xs text-muted">{timeAgo(c.updated_at)} · {c.channel}</div>
              </div>
              <button className="invisible mt-0.5 text-muted hover:text-clay-600 group-hover:visible"
                title="Delete conversation" onClick={(ev) => { ev.stopPropagation(); remove(c.id) }}>
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* chat */}
      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-cream-300/70 px-8 py-4">
          <div>
            <h1 className="text-xl font-bold">Knowledge assistant</h1>
            <p className="text-sm text-muted">Answers grounded in company documents, with source references.</p>
          </div>
          <label className="flex cursor-pointer select-none items-center gap-2 text-sm text-muted">
            <Search size={15} />
            Show retrieval
            <input type="checkbox" className="accent-clay-600" checked={showRetrieval}
              onChange={(e) => setShowRetrieval(e.target.checked)} />
          </label>
        </header>

        <div ref={scroller} className="flex-1 overflow-y-auto px-8 py-6">
          <div className="mx-auto max-w-3xl space-y-6">
            {empty && <Welcome config={config} onAsk={send} />}
            {messages.map((m) => m.role === 'user' ? (
              <UserBubble key={m.id} text={m.content} />
            ) : (
              <AssistantMessage key={m.id} message={m} conversationId={conversationId ?? activeId.current}
                candidates={retrievals[m.id] ?? m.retrieval} showRetrieval={showRetrieval} onHandoff={onChange} />
            ))}
            {pending && (
              <AssistantMessage
                pending
                message={{ id: 'pending', role: 'assistant', content: pending.text, kind: 'answer', sources: pending.sources,
                  confidence: null, provider: null, feedback: 0, created_at: '' }}
                status={pending.status} notice={pending.notice}
                candidates={pending.candidates} showRetrieval={showRetrieval} conversationId={null} />
            )}
            {error && <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
          </div>
        </div>

        <footer className="border-t border-cream-300/70 bg-cream-50/70 px-8 py-4">
          <form className="mx-auto flex max-w-3xl items-end gap-3"
            onSubmit={(e) => { e.preventDefault(); send(input) }}>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input) } }}
              rows={1}
              placeholder="Ask about setup, billing, security or troubleshooting..."
              className="max-h-40 min-h-[46px] flex-1 resize-none rounded-xl border border-cream-300 bg-white px-4 py-3 text-[15px] outline-none placeholder:text-muted/70 focus:border-clay-500"
            />
            <button type="submit" className="btn-primary h-[46px] w-[46px] !px-0" disabled={!input.trim() || !!pending}
              aria-label="Send">
              <ArrowUp size={18} />
            </button>
          </form>
          <p className="mx-auto mt-2 max-w-3xl text-xs text-muted">
            {config ? `${PROVIDER_LABEL[config.llm_provider]}${config.llm_model ? ` · ${config.llm_model}` : ''} · remembers the last ${config.memory_turns} messages` : ''}
          </p>
        </footer>
      </section>
    </div>
  )
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="rise flex justify-end">
      <div className="max-w-[80%] rounded-2xl bg-cream-200 px-5 py-3 text-[15px] font-medium">{text}</div>
    </div>
  )
}

function Welcome({ config, onAsk }: { config: AppConfig | null; onAsk: (q: string) => void }) {
  return (
    <div className="pt-6">
      <div className="label-caps">NovaDesk / help center</div>
      <h2 className="mt-2 text-3xl font-bold tracking-tight">How can we help?</h2>
      <p className="mt-2 max-w-xl text-muted">
        Ask a question in your own words. Every answer comes from {config ? `${config.documents} indexed documents` : 'the knowledge library'} and shows its source. If the documentation doesn't cover it, you can hand off to a person.
      </p>
      <div className="mt-6 grid gap-2 sm:grid-cols-2">
        {SUGGESTED_QUESTIONS.map((q) => (
          <button key={q} onClick={() => onAsk(q)}
            className="rounded-xl border border-cream-300/80 bg-cream-50 px-4 py-3 text-left text-sm font-medium transition hover:border-clay-500 hover:bg-white">
            {q}
          </button>
        ))}
      </div>
    </div>
  )
}
