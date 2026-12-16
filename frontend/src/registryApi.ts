// 14-Dec: the production document registry's calls (/api/registry/..., portal/registry_api.py), kept apart from api.ts
// like costApi.ts. They use its request helper (session cookie, CSRF token, 401 -> Login page, ApiError with the
// server's message). Uploads are multipart POSTs: the browser sets their Content-Type (with the boundary), the CSRF
// token goes in X-CSRFToken as with every POST. Reading is for every user; adding, approving and linking for staff.
import { ApiError, check, csrfToken, download, query, request } from './api'
import type {
  RegistryDetail, RegistryListFilter, RegistryListReply, RegistryNewDocument, RegistryNewLink, RegistryTarget,
  RegistryTargetsReply, RegistryVersion,
} from './registryTypes'

/** The biggest file the registry takes (25 MB): a bigger one is refused here, before it is sent. */
export const REGISTRY_MAX_BYTES = 25 * 1024 * 1024
/** The file types the registry takes. */
export const REGISTRY_EXTENSIONS = ['.pdf', '.step', '.stp', '.png', '.jpg', '.jpeg', '.docx', '.xlsx', '.txt']

/** null when the file may be sent, else the reason it is refused (the server checks again, with the content). */
export function registryFileProblem(file: File): string | null {
  const name = file.name.toLowerCase()
  if (!REGISTRY_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return 'Allowed: PDF, STEP (.step / .stp), PNG, JPG, Word (.docx), Excel (.xlsx) or text (.txt).'
  }
  if (file.size === 0) return 'The file is empty.'
  if (file.size > REGISTRY_MAX_BYTES) return 'The file is larger than 25 MB.'
  return null
}

async function sendForm<T>(url: string, form: FormData, file: File): Promise<T> {
  const problem = registryFileProblem(file)
  if (problem) throw new ApiError(400, problem)
  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      credentials: 'include',
      headers: { Accept: 'application/json', 'X-CSRFToken': csrfToken() },
      body: form,
    })
  } catch {
    throw new ApiError(0, 'The server cannot be reached - check that Django is running.')
  }
  let data: unknown = null
  try {
    data = await response.json()
  } catch {
    data = null
  }
  check(response, data)
  return data as T
}

function newDocument(fields: RegistryNewDocument): Promise<RegistryDetail> {
  const form = new FormData()
  form.append('file', fields.file)
  form.append('doc_type', fields.doc_type)
  form.append('title', fields.title)
  if (fields.doc_no) form.append('doc_no', fields.doc_no)
  if (fields.note) form.append('note', fields.note)
  if (fields.owner_role) form.append('owner_role', fields.owner_role)
  if (fields.effective_from) form.append('effective_from', fields.effective_from)
  if (fields.target) {
    form.append('target_kind', fields.target.kind)
    form.append('target_key', fields.target.key)
    if (fields.target.op_no != null) form.append('op_no', String(fields.target.op_no))
  }
  return sendForm<RegistryDetail>('/api/registry/documents', form, fields.file)
}

/** A new version (draft until approved). effectiveFrom: YYYY-MM-DD, empty = the day it is approved (15-Dec). */
function newVersion(documentId: number, file: File, note?: string, effectiveFrom?: string): Promise<RegistryDetail> {
  const form = new FormData()
  form.append('file', file)
  if (note) form.append('note', note)
  if (effectiveFrom) form.append('effective_from', effectiveFrom)
  return sendForm<RegistryDetail>(`/api/registry/documents/${documentId}/versions`, form, file)
}

export const registryApi = {
  list: (filter: RegistryListFilter = {}) =>
    request<RegistryListReply>('GET', `/api/registry/documents${query({ ...filter })}`),
  detail: (documentId: number) => request<RegistryDetail>('GET', `/api/registry/documents/${documentId}`),
  newDocument,
  newVersion,
  approve: (versionId: number) => request<RegistryDetail>('POST', `/api/registry/versions/${versionId}/approve`),
  addLink: (documentId: number, link: RegistryNewLink) =>
    request<RegistryDetail>('POST', `/api/registry/documents/${documentId}/links`, link),
  removeLink: (linkId: number) => request<RegistryDetail>('POST', `/api/registry/links/${linkId}/delete`),
  /** The documents of many targets in one call (the traceability view of the Production page). */
  forTargets: (targets: RegistryTarget[]) =>
    request<RegistryTargetsReply>('POST', '/api/registry/for-targets', {
      targets: targets.map((t) => (t.op_no == null ? { kind: t.kind, key: t.key } : t)),
    }),
  /** Saves a version's file under its stored name (the address alone opens a PDF in the browser). */
  download: (version: RegistryVersion) => download(`${version.download_url}?download=1`),
  /** The same by the address alone (15-Dec: a required document of a pump's release check). */
  downloadUrl: (url: string) => download(`${url}?download=1`),
}
