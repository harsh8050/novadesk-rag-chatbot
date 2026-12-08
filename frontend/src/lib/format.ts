export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export const pad2 = (n: number) => String(n).padStart(2, '0')

export const PROVIDER_LABEL: Record<string, string> = {
  anthropic: 'Claude',
  openai: 'OpenAI',
  extractive: 'Demo mode (quoted answers)',
}

export const STORE_LABEL: Record<string, string> = {
  local: 'Local vector store',
  pgvector: 'Supabase / pgvector',
}

export const SUGGESTED_QUESTIONS = [
  'How do I upgrade my subscription?',
  'Is there a free trial?',
  'Can I get a custom SLA?',
  'How long are backups kept?',
  'Why is the widget not showing on my site?',
  'Can I get a refund on an annual plan?',
]
