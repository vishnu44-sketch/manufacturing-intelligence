// 15-Dec: the Document registry page (/registry), against replies in the REAL shape of /api/registry/...
// (test/registryReplies.ts, made by portal/registry_api.py): in the menu under Intelligence for every user; the list
// with its search and filters in the address, the demo note; one document (versions with status, effective date,
// SHA-256 and download; its links). Every user reads and downloads; only staff see and use New document, Upload a new
// version, Approve, Add a link and Remove. fetch is a fake (no server).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import App from '../App'
import type { RegistryDetail, RegistryVersion } from '../registryTypes'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { REGISTRY_DETAIL, REGISTRY_LIST } from '../test/registryReplies'
import { ASHA, BOSS } from '../test/render'
import type { Me } from '../types'
import { registryPath, shortSha, sizeText } from './registryData'

const where = () => window.location.pathname + window.location.search
const cellsOf = (table: HTMLElement) => within(table).getAllByRole('row').slice(1).map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent))
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === 'GET').map(([u]) => u)
const posts = (fetch: ReturnType<typeof fakeFetch>, url: string) =>
  fetch.mock.calls.filter(([u, init]) => u === url && init?.method === 'POST').map(([, init]) => init?.body)

const V1 = REGISTRY_DETAIL.versions[0]
const V2: RegistryVersion = {
  ...V1, id: 9, version_no: 2, status: 'draft', approved_by: '', approved_at: null, effective_from: '2027-01-01',
  file_name: 'DRG-FG00849-v2.pdf', sha256: 'ab'.repeat(32), note: 'New tolerance', uploaded_by: 'boss',
}
const detail = (canEdit: boolean, versions = REGISTRY_DETAIL.versions): RegistryDetail =>
  ({ ...REGISTRY_DETAIL, versions, document: { ...REGISTRY_DETAIL.document, latest_version: versions[versions.length - 1] }, can_edit: canEdit })
const APPROVED = detail(true, [{ ...V1, status: 'superseded' }, { ...V2, status: 'approved', approved_by: 'boss', approved_at: '2026-12-15T15:00:00+05:30' }])

function replies(me: Me, extra: Replies = {}): Replies {
  const staff = me.is_staff
  return {
    '/api/me': { body: me },
    '/api/registry/documents': { body: { ...REGISTRY_LIST, can_edit: staff } },
    '/api/registry/documents?type=drawing': { body: { ...REGISTRY_LIST, documents: REGISTRY_LIST.documents.filter((d) => d.doc_type === 'drawing'), total: 1, can_edit: staff } },
    '/api/registry/documents/1': { body: detail(staff, staff ? [V1, V2] : REGISTRY_DETAIL.versions) },
    ...extra,
  }
}

function openApp(path: string, me: Me = ASHA, extra: Replies = {}) {
  const fetch = fakeFetch(replies(me, extra))
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

describe('Document registry: the helpers', () => {
  it('writes the address, the size and the short checksum', () => {
    expect(registryPath()).toBe('/registry')
    expect(registryPath({ doc: 4, q: ' pump ', type: 'drawing', status: 'approved', link: 'item' }))
      .toBe('/registry?doc=4&q=pump&type=drawing&status=approved&kind=item')
    expect(sizeText(1238)).toBe('1.2 KB')
    expect(sizeText(2_500_000)).toBe('2.4 MB')
    expect(shortSha('bd2a1fb547071adcdea9c027')).toBe('bd2a1fb54707…')
  })
})

describe('Document registry: every user reads', () => {
  it('is in the menu under Intelligence, with its title, the demo note and the list', async () => {
    openApp('/registry')
    const table = await screen.findByRole('table', { name: 'Documents' })
    const link = within(screen.getByRole('group', { name: 'Intelligence' })).getByRole('link', { name: 'Document registry' })
    expect(link).toHaveAttribute('href', '/registry')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'Document registry' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Document registry · SS Manufacturing'))
    expect(screen.getByRole('note', { name: 'Demo documents' })).toHaveTextContent('generated files for the simulated production records')
    expect(screen.getByText('4 documents')).toBeInTheDocument()
    const rows = cellsOf(table)
    expect(rows.map((r) => r[0])).toEqual(['TR-SN-TP-0001-003', 'MTC-LOT-RM-A-001', 'WI-FG00849-A-020', 'DRG-FG00849'])
    expect(rows[0]).toEqual(['TR-SN-TP-0001-003', 'Test reportDemo placeholder', 'Test report', 'approved', 'v1 approved', '15-Dec-2026', 'Test bay (synthetic role)', '1'])
    expect(within(table).getByRole('link', { name: 'DRG-FG00849' })).toHaveAttribute('href', '/registry?doc=1')
    // read-only: no staff buttons
    expect(screen.queryByRole('button', { name: 'New document' })).not.toBeInTheDocument()
    // the Administration Documents page is not touched
    expect(screen.getByRole('region', { name: 'Document registry' }).textContent).not.toMatch(/SS Manufacturing/)
  })

  it('the filters go into the address and the API; a document keeps them for "All documents"', async () => {
    const fetch = openApp('/registry')
    await screen.findByRole('table', { name: 'Documents' })
    const type = screen.getByRole('combobox', { name: 'Type' })
    expect(within(type).getAllByRole('option')).toHaveLength(17) // All types + the 16 types of the server
    fireEvent.change(type, { target: { value: 'drawing' } })
    expect(where()).toBe('/registry?type=drawing')
    await waitFor(() => expect(cellsOf(screen.getByRole('table', { name: 'Documents' }))).toHaveLength(1))
    expect(gets(fetch)).toContain('/api/registry/documents?type=drawing')
    fireEvent.change(screen.getByRole('combobox', { name: 'Linked to' }), { target: { value: 'serial' } })
    expect(where()).toBe('/registry?type=drawing&kind=serial')
    fireEvent.change(screen.getByRole('textbox', { name: 'Search' }), { target: { value: 'pump' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(where()).toBe('/registry?q=pump&type=drawing&kind=serial')
    await waitFor(() => expect(gets(fetch)).toContain('/api/registry/documents?q=pump&type=drawing&kind=serial'))
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(where()).toBe('/registry')
  })

  it('one document: versions with status, effective date, checksum and download; its links; read-only', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const created = vi.fn(() => 'blob:doc')
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() })
    onTestFinished(() => {
      delete (URL as Partial<typeof URL>).createObjectURL
      delete (URL as Partial<typeof URL>).revokeObjectURL
    })
    const fetch = openApp('/registry?doc=1&type=drawing', ASHA, {
      '/api/registry/versions/1/download?download=1': {
        body: new Response('%PDF-1.4').body,
        headers: { 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="DRG-FG00849.pdf"' },
      },
    })
    const versions = await screen.findByRole('table', { name: 'Versions' })
    const doc = screen.getByRole('region', { name: 'Document DRG-FG00849' })
    expect(doc).toHaveTextContent('Pump drawing')
    expect(doc).toHaveTextContent('Demo placeholder')
    expect(doc).toHaveTextContent('v1 from 15-Dec-2026')
    expect(cellsOf(versions)).toEqual([
      ['v1', 'approved', '15-Dec-2026', 'DRG-FG00849.pdf1.2 KB', 'bd2a1fb54707…', 'seed · 15-Dec-2026 14:05', 'seed · 15-Dec-2026 14:05', '-', 'Download']])
    expect(within(versions).getByText('bd2a1fb54707…')).toHaveAttribute('title', V1.sha256)
    expect(cellsOf(screen.getByRole('table', { name: 'Links' }))).toEqual([
      ['Finished lot', 'FL-TP-0001', '-', 'latest approved (v1)', '-'],
      ['Item', 'FG00849', '-', 'latest approved (v1)', '-'],
    ])
    // read-only: no approve, remove, upload or link
    expect(screen.queryByRole('button', { name: /^Approve/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Remove/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Upload a new version' })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add a link' })).not.toBeInTheDocument()
    expect(document.querySelector('[data-read-only]')).toHaveTextContent('Adding, approving and linking are for administrators.')
    expect(screen.getByRole('link', { name: 'All documents' })).toHaveAttribute('href', '/registry?type=drawing')
    fireEvent.click(screen.getByRole('button', { name: 'Download DRG-FG00849 v1' }))
    await waitFor(() => expect(created).toHaveBeenCalled())
    expect(gets(fetch)).toContain('/api/registry/versions/1/download?download=1')
  })

  it('a document that is not there (404) and the registry down say so', async () => {
    openApp('/registry?doc=77', ASHA, { '/api/registry/documents/77': { status: 404, body: { detail: 'Not found.' } } })
    expect(await screen.findByText('Not found.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('the list failing shows the server\'s message with Try again', async () => {
    let tries = 0
    openApp('/registry', ASHA, {
      '/api/registry/documents': () => {
        tries += 1
        return tries === 1 ? { status: 503, body: { detail: 'The app database is not reachable.' } } : { body: { ...REGISTRY_LIST, can_edit: false } }
      },
    })
    expect(await screen.findByText('The app database is not reachable.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('table', { name: 'Documents' })).toBeInTheDocument()
  })
})

describe('Document registry: staff add, approve and link', () => {
  it('a new document: number, type, title, owner role, file, effective date and a first link', async () => {
    const made = detail(true)
    const fresh: RegistryDetail = { ...made, document: { ...made.document, id: 5, doc_no: 'DRG-NEW-01', title: 'New drawing', synthetic: false } }
    const fetch = openApp('/registry', BOSS, {
      '/api/registry/documents': (init) => (init?.method === 'POST' ? { status: 201, body: fresh } : { body: { ...REGISTRY_LIST, can_edit: true } }),
      '/api/registry/documents/5': { body: fresh },
    })
    await screen.findByRole('table', { name: 'Documents' })
    fireEvent.click(screen.getByRole('button', { name: 'New document' }))
    const form = screen.getByRole('form', { name: 'New document' })
    fireEvent.click(within(form).getByRole('button', { name: 'Add document' }))
    expect(within(form).getByRole('alert')).toHaveTextContent('Give the document a title.')
    fireEvent.change(within(form).getByLabelText('Document number'), { target: { value: 'DRG-NEW-01' } })
    fireEvent.change(within(form).getByLabelText('Type'), { target: { value: 'drawing' } })
    fireEvent.change(within(form).getByLabelText('Title'), { target: { value: 'New drawing' } })
    fireEvent.change(within(form).getByLabelText('Owner role'), { target: { value: 'Design engineer' } })
    fireEvent.change(within(form).getByLabelText('File'), { target: { files: [new File(['%PDF-1.4'], 'new.pdf', { type: 'application/pdf' })] } })
    fireEvent.change(within(form).getByLabelText('Effective from'), { target: { value: '2027-01-01' } })
    fireEvent.change(within(form).getByLabelText('Link to'), { target: { value: 'item' } })
    fireEvent.change(within(form).getByLabelText('Key'), { target: { value: 'FG00849' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add document' }))
    await waitFor(() => expect(where()).toBe('/registry?doc=5'))
    const [body] = posts(fetch, '/api/registry/documents') as FormData[]
    expect(body).toBeInstanceOf(FormData)
    expect(Object.fromEntries([...body.entries()].filter(([k]) => k !== 'file'))).toEqual({
      doc_type: 'drawing', title: 'New drawing', doc_no: 'DRG-NEW-01', owner_role: 'Design engineer', effective_from: '2027-01-01',
      target_kind: 'item', target_key: 'FG00849',
    })
    expect((body.get('file') as File).name).toBe('new.pdf')
    expect(await screen.findByRole('region', { name: 'Document DRG-NEW-01' })).toBeInTheDocument()
  })

  it('a refused document (409) says why; a wrong file type is refused before it is sent', async () => {
    const fetch = openApp('/registry', BOSS, {
      '/api/registry/documents': (init) => (init?.method === 'POST'
        ? { status: 409, body: { detail: 'The document number DRG-FG00849 is already used.' } }
        : { body: { ...REGISTRY_LIST, can_edit: true } }),
    })
    await screen.findByRole('table', { name: 'Documents' })
    fireEvent.click(screen.getByRole('button', { name: 'New document' }))
    const form = screen.getByRole('form', { name: 'New document' })
    fireEvent.change(within(form).getByLabelText('Title'), { target: { value: 'Again' } })
    fireEvent.change(within(form).getByLabelText('File'), { target: { files: [new File(['x'], 'tool.exe')] } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add document' }))
    expect(await within(form).findByRole('alert')).toHaveTextContent('Allowed: PDF, STEP')
    expect(posts(fetch, '/api/registry/documents')).toHaveLength(0)
    fireEvent.change(within(form).getByLabelText('Document number'), { target: { value: 'DRG-FG00849' } })
    fireEvent.change(within(form).getByLabelText('File'), { target: { files: [new File(['%PDF'], 'a.pdf')] } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add document' }))
    expect(await within(form).findByText('The document number DRG-FG00849 is already used.')).toBeInTheDocument()
    fireEvent.click(within(form).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('form', { name: 'New document' })).not.toBeInTheDocument()
  })

  it('approve a draft version: the older approved one becomes superseded', async () => {
    const fetch = openApp('/registry?doc=1', BOSS, { '/api/registry/versions/9/approve': { body: APPROVED } })
    const versions = await screen.findByRole('table', { name: 'Versions' })
    expect(cellsOf(versions).map((r) => [r[0], r[1], r[2], r[4], r[7]])).toEqual([
      ['v2', 'draft', '01-Jan-2027', 'abababababab…', 'New tolerance'], ['v1', 'approved', '15-Dec-2026', 'bd2a1fb54707…', '-']])
    expect(screen.queryByRole('button', { name: 'Approve DRG-FG00849 v1' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve DRG-FG00849 v2' }))
    await waitFor(() => expect(cellsOf(screen.getByRole('table', { name: 'Versions' })).map((r) => r[1])).toEqual(['approved', 'superseded']))
    expect(callsTo(fetch, '/api/registry/versions/9/approve')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: /^Approve/ })).not.toBeInTheDocument()
  })

  it('upload a new version with a note and an effective date', async () => {
    const fetch = openApp('/registry?doc=1', BOSS, { '/api/registry/documents/1/versions': { status: 201, body: detail(true, [V1, V2]) } })
    const form = await screen.findByRole('form', { name: 'Upload a new version' })
    fireEvent.click(within(form).getByRole('button', { name: 'Upload' }))
    expect(within(form).getByRole('alert')).toHaveTextContent('Choose the file of the new version.')
    fireEvent.change(within(form).getByLabelText('File'), { target: { files: [new File(['%PDF-1.4'], 'v2.pdf')] } })
    fireEvent.change(within(form).getByLabelText('Note'), { target: { value: 'New tolerance' } })
    fireEvent.change(within(form).getByLabelText('Effective from'), { target: { value: '2027-01-01' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Upload' }))
    await waitFor(() => expect(posts(fetch, '/api/registry/documents/1/versions')).toHaveLength(1))
    const body = posts(fetch, '/api/registry/documents/1/versions')[0] as FormData
    expect([body.get('note'), body.get('effective_from'), (body.get('file') as File).name]).toEqual(['New tolerance', '2027-01-01', 'v2.pdf'])
  })

  it('add a link to a route operation (with its op no) and remove a link after asking', async () => {
    const linked = detail(true, [V1, V2])
    const fetch = openApp('/registry?doc=1', BOSS, {
      '/api/registry/documents/1/links': { status: 201, body: linked },
      '/api/registry/links/1/delete': { body: { ...linked, links: linked.links.filter((l) => l.id !== 1) } },
    })
    const form = await screen.findByRole('form', { name: 'Add a link' })
    expect(within(form).queryByLabelText('Op no')).not.toBeInTheDocument()
    fireEvent.change(within(form).getByLabelText('Kind'), { target: { value: 'route_operation' } })
    fireEvent.change(within(form).getByLabelText('Key'), { target: { value: 'RT-FG00849-A' } })
    fireEvent.change(within(form).getByLabelText('Op no'), { target: { value: '20' } })
    fireEvent.change(within(form).getByLabelText('Version'), { target: { value: '2' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Add link' }))
    await waitFor(() => expect(callsTo(fetch, '/api/registry/documents/1/links')).toEqual([
      { target_kind: 'route_operation', target_key: 'RT-FG00849-A', op_no: 20, version_no: 2 }]))

    fireEvent.click(screen.getByRole('button', { name: 'Remove the link to Item FG00849' }))
    expect(callsTo(fetch, '/api/registry/links/1/delete')).toHaveLength(0) // asks first
    fireEvent.click(screen.getByRole('button', { name: 'Yes, remove' }))
    await waitFor(() => expect(cellsOf(screen.getByRole('table', { name: 'Links' })).map((r) => r[1])).toEqual(['FL-TP-0001']))
    expect(callsTo(fetch, '/api/registry/links/1/delete')).toHaveLength(1)
  })

  it('a non-staff user never sees the staff controls, even if a reply said can_edit', async () => {
    openApp('/registry?doc=1', ASHA, { '/api/registry/documents/1': { body: detail(true, [V1, V2]) } })
    await screen.findByRole('table', { name: 'Versions' })
    expect(screen.queryByRole('button', { name: /^Approve/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add a link' })).not.toBeInTheDocument()
  })
})
