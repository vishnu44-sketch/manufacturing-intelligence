// 14-Dec: the document registry's API client (registryApi.ts): the addresses, query strings, JSON bodies and multipart
// uploads it sends, the CSRF token on every POST, and the server's errors as ApiError. fetch is a fake (no server).
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './api'
import { registryApi, registryFileProblem, REGISTRY_MAX_BYTES } from './registryApi'
import type { RegistryDetail, RegistryVersion } from './registryTypes'
import { callsTo, fakeFetch } from './test/fakeFetch'

const VERSION: RegistryVersion = {
  id: 7, version_no: 1, status: 'approved', file_name: 'DRG-FG00849.pdf', content_type: 'application/pdf',
  size_bytes: 900, sha256: 'ab'.repeat(32), note: '', uploaded_by: '', uploaded_at: '2026-12-14T10:00:00+05:30',
  approved_by: '', approved_at: '2026-12-14T10:00:00+05:30', download_url: '/api/registry/versions/7/download',
}
const DETAIL: RegistryDetail = {
  document: {
    id: 3, doc_no: 'DRG-FG00849', doc_type: 'drawing', doc_type_label: 'Drawing', title: 'Drawing FG00849',
    status: 'approved', synthetic: true, source: 'seed_production_documents: synthetic placeholder', created_by: '',
    created_at: '2026-12-14T10:00:00+05:30', latest_version: VERSION, approved_version: VERSION, link_count: 1,
  },
  versions: [VERSION],
  links: [],
  can_edit: true,
}

function pdf(name = 'rotor.pdf', size = 10) {
  return new File([new Uint8Array(size)], name, { type: 'application/pdf' })
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.cookie = 'ask_csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT'
})

describe('registryApi', () => {
  it('lists with the filters as a query string', async () => {
    const fetch = fakeFetch({
      '/api/registry/documents?kind=route_operation&key=RT-FG00849-A&op_no=20': {
        body: { documents: [DETAIL.document], total: 1, truncated: false, doc_types: [], target_kinds: [], can_edit: false },
      },
      '/api/registry/documents': { body: { documents: [], total: 0, truncated: false, doc_types: [], target_kinds: [], can_edit: false } },
    })
    const reply = await registryApi.list({ kind: 'route_operation', key: 'RT-FG00849-A', op_no: 20 })
    expect(reply.documents[0].doc_no).toBe('DRG-FG00849')
    expect((await registryApi.list()).total).toBe(0)
    expect(fetch).toHaveBeenCalledTimes(2)
  })

  it('reads one document', async () => {
    fakeFetch({ '/api/registry/documents/3': { body: DETAIL } })
    expect((await registryApi.detail(3)).versions[0].version_no).toBe(1)
  })

  it('asks for the documents of many targets in one POST, op_no only when given', async () => {
    document.cookie = 'ask_csrftoken=tok123'
    const fetch = fakeFetch({ '/api/registry/for-targets': { body: { targets: [] } } })
    await registryApi.forTargets([
      { kind: 'finished_lot', key: 'FL-TP-0001' },
      { kind: 'route_operation', key: 'RT-FG00849-A', op_no: 20 },
      { kind: 'production_order', key: 'PO-TP-0001', op_no: null },
    ])
    expect(callsTo(fetch, '/api/registry/for-targets')).toEqual([{
      targets: [
        { kind: 'finished_lot', key: 'FL-TP-0001' },
        { kind: 'route_operation', key: 'RT-FG00849-A', op_no: 20 },
        { kind: 'production_order', key: 'PO-TP-0001' },
      ],
    }])
    const init = fetch.mock.calls[0][1]!
    expect((init.headers as Record<string, string>)['X-CSRFToken']).toBe('tok123')
  })

  it('approves, links and unlinks with POSTs', async () => {
    const fetch = fakeFetch({
      '/api/registry/versions/7/approve': { body: DETAIL },
      '/api/registry/documents/3/links': { status: 201, body: DETAIL },
      '/api/registry/links/9/delete': { body: DETAIL },
    })
    await registryApi.approve(7)
    await registryApi.addLink(3, { target_kind: 'production_order', target_key: 'PO-TP-0001', version_no: 1 })
    await registryApi.removeLink(9)
    expect(callsTo(fetch, '/api/registry/documents/3/links')).toEqual([
      { target_kind: 'production_order', target_key: 'PO-TP-0001', version_no: 1 },
    ])
    expect(callsTo(fetch, '/api/registry/versions/7/approve')).toHaveLength(1)
    expect(callsTo(fetch, '/api/registry/links/9/delete')).toHaveLength(1)
  })

  it('uploads a new document as multipart with its link', async () => {
    document.cookie = 'ask_csrftoken=tok123'
    const fetch = fakeFetch({ '/api/registry/documents': { status: 201, body: DETAIL } })
    const file = pdf()
    await registryApi.newDocument({
      file, doc_type: 'work_instruction', title: 'Turning', doc_no: 'WI-1',
      target: { kind: 'route_operation', key: 'RT-MC-TPRT-RM0008-A', op_no: 20 },
    })
    const init = fetch.mock.calls[0][1]!
    expect(init.method).toBe('POST')
    expect((init.headers as Record<string, string>)['X-CSRFToken']).toBe('tok123')
    expect((init.headers as Record<string, string>)['Content-Type']).toBeUndefined() // the browser sets the boundary
    const form = init.body as FormData
    expect(form.get('file')).toBe(file)
    expect([form.get('doc_type'), form.get('title'), form.get('doc_no'), form.get('note')]).toEqual([
      'work_instruction', 'Turning', 'WI-1', null])
    expect([form.get('target_kind'), form.get('target_key'), form.get('op_no')]).toEqual([
      'route_operation', 'RT-MC-TPRT-RM0008-A', '20'])
  })

  it('uploads a new version', async () => {
    const fetch = fakeFetch({ '/api/registry/documents/3/versions': { status: 201, body: DETAIL } })
    await registryApi.newVersion(3, pdf('rev-b.pdf'), 'rev B')
    const form = fetch.mock.calls[0][1]!.body as FormData
    expect(form.get('note')).toBe('rev B')
  })

  it('refuses a wrong or too big file before sending it', async () => {
    const fetch = fakeFetch({})
    await expect(registryApi.newVersion(3, pdf('virus.exe'))).rejects.toBeInstanceOf(ApiError)
    await expect(registryApi.newVersion(3, pdf('empty.pdf', 0))).rejects.toThrow('empty')
    expect(fetch).not.toHaveBeenCalled()
    expect(registryFileProblem(pdf('Part.STP'))).toBeNull()
    expect(registryFileProblem({ name: 'big.pdf', size: REGISTRY_MAX_BYTES + 1 } as File)).toContain('25 MB')
  })

  it("gives the server's message as an ApiError", async () => {
    fakeFetch({
      '/api/registry/versions/7/approve': { status: 403, body: { detail: 'Only administrators can open this page.' } },
      '/api/registry/documents': { status: 400, body: { detail: "The file's content does not match its .pdf extension." } },
    })
    await expect(registryApi.approve(7)).rejects.toMatchObject({ status: 403, message: 'Only administrators can open this page.' })
    await expect(registryApi.newDocument({ file: pdf(), doc_type: 'drawing', title: 'T' }))
      .rejects.toMatchObject({ status: 400, message: "The file's content does not match its .pdf extension." })
  })
})
