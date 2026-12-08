export type Source = {
  n: number
  chunk_id: string
  document_id: string
  title: string
  category: string
  section: string
  section_title: string
  page: number | null
  snippet: string
  score: number
  vector_score: number
}

export type MessageKind = 'answer' | 'no_answer' | 'smalltalk' | 'question'

export type Message = {
  id: string
  role: 'user' | 'assistant'
  content: string
  kind: MessageKind
  sources: Source[]
  retrieval?: Source[]
  confidence: number | null
  provider: string | null
  feedback: number
  created_at: string
  handoff_requested?: boolean
}

export type Conversation = {
  id: string
  title: string
  channel: string
  created_at: string
  updated_at: string
  message_count?: number
  messages?: Message[]
}

export type AppConfig = {
  llm_provider: 'anthropic' | 'openai' | 'extractive'
  llm_model: string | null
  embeddings: string
  semantic_embeddings: boolean
  vector_store: 'local' | 'pgvector'
  top_k: number
  min_coverage: number
  memory_turns: number
  n8n_configured: boolean
  sync_interval_seconds: number
  documents: number
  chunks: number
}

export type Doc = {
  id: string
  filename: string
  title: string
  category: string
  source: 'folder' | 'upload'
  size_bytes: number
  status: 'processing' | 'indexed' | 'failed'
  error: string | null
  chunk_count: number
  created_at: string
  updated_at: string
  indexed_at: string | null
  chunks?: { id: string; ord: number; section_num: string | null; section_title: string | null; page: number | null; content: string }[]
}

export type Handoff = {
  id: string
  conversation_id: string | null
  message_id: string | null
  question: string
  name: string
  email: string
  note: string
  status: 'open' | 'resolved'
  delivery: 'sent' | 'dry_run' | 'failed' | ''
  delivery_detail: string
  created_at: string
  resolved_at: string | null
}

export type Insights = {
  questions: number
  answered: number
  unanswered: number
  answer_rate: number | null
  conversations: number
  handoffs_total: number
  handoffs_open: number
  feedback_up: number
  feedback_down: number
  top_sources: { title: string; section: string; section_title: string; count: number }[]
  knowledge_gaps: { question: string; created_at: string; conversation_id: string; message_id: string; handed_off: number }[]
}

export type SyncSummary = { added: string[]; updated: string[]; removed: string[]; unchanged: number; failed: string[] }

export type ChatEvent =
  | { type: 'meta'; conversation_id: string; user_message_id: string; provider: string }
  | { type: 'retrieval'; query: string; grounded: boolean; confidence: number; candidates: Source[] }
  | { type: 'sources'; sources: Source[] }
  | { type: 'token'; text: string }
  | { type: 'notice'; text: string }
  | { type: 'error'; message: string }
  | { type: 'done'; message_id: string; kind: MessageKind; content: string; sources: Source[]; confidence: number | null; handoff_offered: boolean }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`
    try {
      const body = await r.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch { /* not JSON */ }
    throw new Error(detail)
  }
  return r.json() as Promise<T>
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  config: () => request<AppConfig>('/api/config'),
  conversations: () => request<Conversation[]>('/api/conversations'),
  conversation: (id: string) => request<Conversation>(`/api/conversations/${id}`),
  deleteConversation: (id: string) => request(`/api/conversations/${id}`, { method: 'DELETE' }),
  feedback: (id: string, value: number) => request(`/api/messages/${id}/feedback`, json({ value })),
  documents: () => request<Doc[]>('/api/documents'),
  document: (id: string) => request<Doc>(`/api/documents/${id}`),
  upload: (file: File, category: string) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('category', category)
    return request<Doc>('/api/documents', { method: 'POST', body: fd })
  },
  reindex: (id: string) => request<Doc>(`/api/documents/${id}/reindex`, { method: 'POST' }),
  deleteDocument: (id: string) => request(`/api/documents/${id}`, { method: 'DELETE' }),
  sync: () => request<SyncSummary>('/api/sync', { method: 'POST' }),
  handoffs: () => request<Handoff[]>('/api/handoffs'),
  createHandoff: (body: { name: string; email: string; note: string; conversation_id: string; message_id: string }) =>
    request<Handoff>('/api/handoffs', json(body)),
  resolveHandoff: (id: string) => request<Handoff>(`/api/handoffs/${id}/resolve`, { method: 'POST' }),
  insights: () => request<Insights>('/api/insights'),
  resetDemo: () => request<SyncSummary>('/api/admin/reset-demo', { method: 'POST' }),
}

/** POST a chat message and read the Server-Sent Events stream. */
export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch('/api/chat/stream', { ...json({ message, conversation_id: conversationId }), signal })
  if (!r.ok || !r.body) throw new Error(`Chat failed: ${r.status}`)
  const reader = r.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let idx
    while ((idx = buffer.indexOf('\n\n')) >= 0) {
      const frame = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      const line = frame.split('\n').find((l) => l.startsWith('data: '))
      if (line) onEvent(JSON.parse(line.slice(6)) as ChatEvent)
    }
  }
}
