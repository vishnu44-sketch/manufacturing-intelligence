// 15-Dec: the Document registry page's small helpers: its address, sizes and the short checksum.
import type { RegistryStatus } from '../registryTypes'

export interface RegistryTo {
  doc?: number // the document open (0 / none = the list only)
  q?: string
  type?: string
  status?: string
  link?: string // ?kind= : documents linked to this kind of target
}

/** /registry[?doc=12][&q=..&type=..&status=..&kind=..] - the list's filters stay while a document is open. */
export function registryPath(to: RegistryTo = {}): string {
  const search = new URLSearchParams()
  if (to.doc) search.set('doc', String(to.doc))
  if (to.q?.trim()) search.set('q', to.q.trim())
  if (to.type) search.set('type', to.type)
  if (to.status) search.set('status', to.status)
  if (to.link) search.set('kind', to.link)
  const text = search.toString()
  return text ? `/registry?${text}` : '/registry'
}

export const REGISTRY_STATUSES: { value: RegistryStatus; name: string }[] = [
  { value: 'draft', name: 'Draft' },
  { value: 'approved', name: 'Approved' },
  { value: 'superseded', name: 'Superseded' },
]

export function statusVariant(status: string | null | undefined): 'success' | 'warning' | 'outline' {
  return status === 'approved' ? 'success' : status === 'draft' ? 'warning' : 'outline'
}

/** 1238 -> '1.2 KB', 2_500_000 -> '2.4 MB'. */
export function sizeText(bytes: number | null | undefined): string {
  if (!Number.isFinite(bytes)) return '-'
  const n = bytes as number
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

/** The first 12 characters of a SHA-256 (the full one is in the title). */
export const shortSha = (sha: string | null | undefined) => (sha ? `${sha.slice(0, 12)}…` : '-')
