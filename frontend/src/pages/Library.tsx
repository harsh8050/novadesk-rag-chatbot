import { FileText, FolderSync, RefreshCw, Trash2, Upload, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Doc, type SyncSummary } from '../api'
import { bytes, timeAgo } from '../lib/format'

const CATEGORIES = ['Product', 'Billing', 'Support', 'FAQ', 'Developer', 'General']

export default function Library({ onChange }: { onChange: () => void }) {
  const [docs, setDocs] = useState<Doc[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null)
  const [category, setCategory] = useState('General')
  const [viewing, setViewing] = useState<Doc | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const load = useCallback(() => { api.documents().then(setDocs).catch(() => {}) }, [])
  useEffect(() => { load() }, [load])

  async function run(label: string, fn: () => Promise<unknown>, ok: (r: never) => string) {
    setBusy(label)
    setMessage(null)
    try {
      const r = await fn()
      setMessage({ kind: 'ok', text: ok(r as never) })
    } catch (err) {
      setMessage({ kind: 'err', text: err instanceof Error ? err.message : String(err) })
    } finally {
      setBusy(null)
      load()
      onChange()
    }
  }

  const syncText = (s: SyncSummary) => {
    const parts = [
      s.added.length && `${s.added.length} added`,
      s.updated.length && `${s.updated.length} updated`,
      s.removed.length && `${s.removed.length} removed`,
      s.failed.length && `${s.failed.length} failed`,
    ].filter(Boolean)
    return `Folder sync complete: ${parts.length ? parts.join(', ') : 'no changes'} (${s.unchanged} unchanged).`
  }

  async function onFiles(files: FileList | null) {
    if (!files?.length) return
    for (const f of Array.from(files)) {
      await run('upload', () => api.upload(f, category), (d: Doc) =>
        d.status === 'indexed' ? `Indexed "${d.title}" into ${d.chunk_count} chunks.` : `"${d.filename}" failed: ${d.error}`)
    }
    if (fileInput.current) fileInput.current.value = ''
  }

  const totals = docs.reduce((a, d) => ({ chunks: a.chunks + d.chunk_count, size: a.size + d.size_bytes }), { chunks: 0, size: 0 })

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <div className="label-caps">NovaDesk / knowledge</div>
      <div className="mt-1 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Knowledge library</h1>
          <p className="mt-1 text-muted">Organize content before indexing it for retrieval.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-ghost" disabled={!!busy}
            onClick={() => run('sync', api.sync, syncText)}>
            <FolderSync size={16} className={busy === 'sync' ? 'animate-spin' : ''} /> Sync folder
          </button>
          <select value={category} onChange={(e) => setCategory(e.target.value)}
            className="rounded-xl border border-cream-300 bg-cream-50 px-3 py-2 text-sm">
            {CATEGORIES.map((c) => <option key={c}>{c}</option>)}
          </select>
          <button className="btn-primary" disabled={!!busy} onClick={() => fileInput.current?.click()}>
            <Upload size={16} /> {busy === 'upload' ? 'Indexing...' : 'Upload document'}
          </button>
          <input ref={fileInput} type="file" multiple accept=".pdf,.md,.markdown,.txt" className="hidden"
            onChange={(e) => onFiles(e.target.files)} />
        </div>
      </div>

      {message && (
        <div className={`mt-4 rounded-xl px-4 py-3 text-sm ${message.kind === 'ok'
          ? 'border border-sage-600/20 bg-sage-600/5 text-sage-600' : 'border border-red-200 bg-red-50 text-red-700'}`}>
          {message.text}
        </div>
      )}

      <div className="mt-6 grid gap-4 sm:grid-cols-3">
        <Stat label="Documents" value={docs.length} />
        <Stat label="Chunks indexed" value={totals.chunks} />
        <Stat label="Source size" value={bytes(totals.size)} />
      </div>

      <div className="card mt-6 overflow-hidden">
        <div className="border-b border-cream-300/70 px-6 py-4">
          <h2 className="text-lg font-bold">Company documents</h2>
        </div>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-muted">
              <th className="px-6 py-3 font-medium">Document</th>
              <th className="px-3 py-3 font-medium">Category</th>
              <th className="px-3 py-3 font-medium">Source</th>
              <th className="px-3 py-3 text-right font-medium">Chunks</th>
              <th className="px-3 py-3 font-medium">Updated</th>
              <th className="px-3 py-3 font-medium">Status</th>
              <th className="px-6 py-3" />
            </tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id} className="border-t border-cream-300/50 hover:bg-cream-100/60">
                <td className="px-6 py-3">
                  <button className="flex items-center gap-2 text-left font-semibold hover:text-clay-600"
                    onClick={() => api.document(d.id).then(setViewing)}>
                    <FileText size={16} className="shrink-0 text-clay-600" /> {d.filename}
                  </button>
                </td>
                <td className="px-3 py-3 text-muted">{d.category}</td>
                <td className="px-3 py-3 text-muted">{d.source === 'folder' ? 'Synced folder' : 'Upload'}</td>
                <td className="px-3 py-3 text-right font-mono">{d.chunk_count}</td>
                <td className="px-3 py-3 text-muted">{timeAgo(d.indexed_at ?? d.updated_at)}</td>
                <td className="px-3 py-3"><StatusBadge doc={d} /></td>
                <td className="px-6 py-3">
                  <div className="flex justify-end gap-1">
                    <button title="Re-index" className="rounded-md p-1.5 text-muted hover:bg-cream-200 hover:text-ink"
                      disabled={!!busy} onClick={() => run('reindex', () => api.reindex(d.id), (r: Doc) => `Re-indexed "${r.title}".`)}>
                      <RefreshCw size={15} />
                    </button>
                    {d.source === 'upload' && (
                      <button title="Delete" className="rounded-md p-1.5 text-muted hover:bg-cream-200 hover:text-clay-600"
                        disabled={!!busy} onClick={() => run('delete', () => api.deleteDocument(d.id), () => `Deleted "${d.title}".`)}>
                        <Trash2 size={15} />
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {docs.length === 0 && <p className="px-6 py-8 text-center text-muted">No documents yet. Upload one or sync the knowledge folder.</p>}
      </div>
      <p className="mt-3 text-xs text-muted">
        Files in the <code>knowledge/</code> folder are synced by content hash (new, changed and removed files). n8n triggers the same sync on a schedule.
      </p>

      {viewing && <ChunkDrawer doc={viewing} onClose={() => setViewing(null)} />}
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="card px-5 py-4">
      <div className="text-sm text-muted">{label}</div>
      <div className="mt-1 text-2xl font-bold">{value}</div>
    </div>
  )
}

function StatusBadge({ doc }: { doc: Doc }) {
  if (doc.status === 'indexed') return <span className="font-semibold text-sage-600">Indexed</span>
  if (doc.status === 'processing') return <span className="font-semibold text-amber-700">Processing</span>
  return <span className="font-semibold text-red-700" title={doc.error ?? ''}>Failed</span>
}

function ChunkDrawer({ doc, onClose }: { doc: Doc; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-20 flex justify-end bg-ink/20" onClick={onClose}>
      <div className="h-full w-full max-w-xl overflow-y-auto bg-cream-50 p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="label-caps">{doc.category}</div>
            <h2 className="mt-1 text-xl font-bold">{doc.title}</h2>
            <p className="text-sm text-muted">{doc.filename} · {doc.chunk_count} chunks</p>
          </div>
          <button className="rounded-md p-1.5 hover:bg-cream-200" onClick={onClose}><X size={18} /></button>
        </div>
        {doc.error && <p className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{doc.error}</p>}
        <div className="mt-5 space-y-3">
          {doc.chunks?.map((c) => (
            <div key={c.id} className="rounded-xl border border-cream-300/70 bg-white p-4">
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="font-semibold text-clay-600">
                  {c.section_num ? `Section ${c.section_num} · ${c.section_title}` : 'Overview'}
                </span>
                <span className="font-mono text-muted">#{c.ord}{c.page ? ` · p${c.page}` : ''} · {c.content.length} chars</span>
              </div>
              <p className="text-sm leading-relaxed text-muted">{c.content}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
