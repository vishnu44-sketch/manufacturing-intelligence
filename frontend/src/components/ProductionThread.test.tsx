// 15-Dec: the Production page's Orders and Serials tabs and the Affected serials of the Traceability tab, against
// replies in the REAL shape of /api/production/order, /serials, /serial and /affected (test/productionThreadReplies.ts,
// made by portal/production.py from the backend test's fixture): one order's BOM (the revision used, the others not
// used, planned against issued, deviations, child orders, pumps), the pumps list with its filters in the address, one
// pump (the release check - generator against gate, checks, required documents with download -, as-built, the
// backward trace down to the supply records, inspections and instruments, NCs, deviations, documents), a lot forwards
// to the pumps it reached, and the not-generated / unknown / MySQL down states. fetch is a fake (no server).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import App from '../App'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { LOTS, NOT_READY, OVERVIEW } from '../test/productionReplies'
import {
  AFFECTED, ORDER, ORDER_RT, SERIAL, SERIAL_HELD, SERIAL_OK, SERIALS, SERIALS_HELD, TRACE_BACK,
} from '../test/productionThreadReplies'
import { ASHA } from '../test/render'
import { orderPath, productionPath, serialPath } from './productionData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/production': { body: OVERVIEW },
  '/api/production/lots?kind=finished': { body: LOTS },
  '/api/production/order?order=PO-TP-0001': { body: ORDER },
  '/api/production/order?order=PO-TP-0001-RT': { body: ORDER_RT },
  '/api/production/serials': { body: SERIALS },
  '/api/production/serials?status=held': { body: SERIALS_HELD },
  '/api/production/serial?serial=SN-TP-0001-001': { body: SERIAL },
  '/api/production/serial?serial=SN-TP-0001-002': { body: SERIAL_HELD },
  '/api/production/serial?serial=SN-TP-0001-003': { body: SERIAL_OK },
  '/api/production/trace?lot=LOT-RM-A-001': { body: TRACE_BACK },
  '/api/production/affected?lot=LOT-RM-A-001': { body: AFFECTED },
}

const where = () => window.location.pathname + window.location.search
const banner = () => screen.getByRole('note', { name: 'Simulated production records' })
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const cellsOf = (table: HTMLElement) => within(table).getAllByRole('row').slice(1).map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent))
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === 'GET').map(([u]) => u)

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

describe('Production thread: the addresses', () => {
  it('writes the order, serial and serial-list addresses', () => {
    expect(orderPath('PO-TP-0001')).toBe('/production?tab=orders&order=PO-TP-0001')
    expect(serialPath('SN-TP-0001-002')).toBe('/production?tab=serials&serial=SN-TP-0001-002')
    expect(productionPath({ tab: 'serials', product: 'FG00849', order: 'PO-TP-0001', status: 'held', q: '0001' }))
      .toBe('/production?tab=serials&product=FG00849&order=PO-TP-0001&status=held&q=0001')
  })
})

describe('Production: the Orders tab', () => {
  it('one order: header, the BOM revision used and the others not used, planned against issued', async () => {
    openApp('/production?tab=orders&order=PO-TP-0001')
    const lines = await screen.findByRole('table', { name: 'Requirement lines' })
    expect(screen.getByRole('link', { name: 'Orders' })).toHaveAttribute('aria-current', 'page')
    expect(banner()).toBeInTheDocument()
    const header = document.querySelector('[data-order-header="PO-TP-0001"]') as HTMLElement
    expect(header).toHaveTextContent('Finished product · FG00849 Trochoid pump PR-123-2C 7.5kW')
    expect(header).toHaveTextContent('10 planned, 11 started, 10 good')
    expect(header.querySelector('[data-real-anchor]')).toHaveTextContent('SI 7 row 10')
    expect(header.querySelector('[data-simulated-mark]')).not.toBeNull()
    expect(within(header).getByRole('link', { name: 'FL-TP-0001' })).toHaveAttribute('href', '/production?tab=trace&lot=FL-TP-0001')

    expect(document.querySelector('[data-bom-used="MBOM-FG00849-A"]')).toHaveTextContent('Used by this order')
    const others = within(screen.getByRole('list', { name: 'Other BOM revisions' })).getAllByRole('listitem')
    expect(others.map((o) => o.getAttribute('data-other-revision'))).toEqual(['MBOM-FG00849-C', 'MBOM-FG00849-B'])
    others.forEach((o) => expect(o).toHaveTextContent('Not used by this order'))
    expect(others[0]).toHaveTextContent('not approved for production (proposed)')
    expect(others[1]).toHaveTextContent('after the order date 2024-05-10')

    expect(cellsOf(lines)[1]).toEqual(
      ['20', 'PP-MOTMotor 7.5 kW · Motor', '10 EA', '11 EA', '+1 (+10 %)', 'Normal 10, Replacement for scrap 1', 'LOT-PP-MOT-001', '-', '-', 'INR 11,220'])
    expect(within(lines).getByRole('link', { name: 'FL-TP-0001-RT' })).toHaveAttribute('href', '/production?tab=trace&lot=FL-TP-0001-RT')
    expect(tile('Requirement lines')).toHaveTextContent('2')
    expect(tile('Over plan')).toHaveTextContent('2')
    expect(tile('Issued cost')).toHaveTextContent('INR 12,210')
    expect(tile('Serial numbers')).toHaveTextContent('11')
    expect(screen.getByRole('link', { name: 'See the pumps' })).toHaveAttribute('href', '/production?tab=serials&order=PO-TP-0001')
    expect(cellsOf(screen.getByRole('table', { name: 'Deviations' })).map((r) => [r[0], r[5]])).toEqual([['DEV-00001', 'Approved'], ['DEV-00002', 'Pending']])
    expect(screen.getByRole('list', { name: 'Non-conformances' })).toHaveTextContent('NC-00002 op 20: RUN-04 Seized rotor')
    expect(within(screen.getByRole('list', { name: 'Child orders' })).getByRole('link', { name: 'PO-TP-0001-RT' }))
      .toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001-RT')
  })

  it('pick an order from the list, or type one in full - its parent then links back', async () => {
    const fetch = openApp('/production?tab=orders')
    const list = await screen.findByRole('list', { name: 'Finished-product orders' })
    expect(screen.getByText(/Pick an order to see the BOM revision/)).toBeInTheDocument()
    fireEvent.click(within(list).getByRole('link', { name: /PO-TP-0001/ }))
    expect(where()).toBe('/production?tab=orders&order=PO-TP-0001')
    await screen.findByRole('table', { name: 'Requirement lines' })
    fireEvent.change(screen.getByRole('textbox', { name: 'Order number or product code' }), { target: { value: 'po-tp-0001-rt' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find' }))
    expect(where()).toBe('/production?tab=orders&order=PO-TP-0001-RT')
    const parent = await screen.findByRole('list', { name: 'Parent order' })
    expect(within(parent).getByRole('link', { name: 'PO-TP-0001' })).toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001')
    expect(document.querySelector('[data-line="10"]')).toHaveTextContent('RM-B (ratio 1)')
    expect(screen.queryByRole('list', { name: 'Pumps of this order' })).not.toBeInTheDocument()
    expect(gets(fetch)).toContain('/api/production/order?order=PO-TP-0001-RT')
  })

  it('an unknown order (404) and MySQL down (503, Try again) say so', async () => {
    let tries = 0
    openApp('/production?tab=orders&order=PO-TP-9999', {
      ...REPLIES,
      '/api/production/order?order=PO-TP-9999': () => {
        tries += 1
        return tries === 1
          ? { status: 503, body: { detail: "The production records (MySQL) can't be read right now - please try again in a minute." } }
          : { status: 404, body: { detail: 'There is no production order PO-TP-9999 in the production records.' } }
      },
    })
    expect(await screen.findByText("The production records (MySQL) can't be read right now - please try again in a minute.")).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('There is no production order PO-TP-9999 in the production records.')).toBeInTheDocument()
  })
})

describe('Production: the Serials tab', () => {
  it('the list: counts, status badges, checks and test reports; the filters go into the address', async () => {
    const fetch = openApp('/production?tab=serials')
    const table = await screen.findByRole('table', { name: 'Serial numbers' })
    expect(banner()).toBeInTheDocument()
    const rows = cellsOf(table)
    expect(rows).toHaveLength(11)
    expect(rows[0]).toEqual(['SN-TP-0001-001', 'Released', 'FG00849Trochoid pump PR-123-2C 7.5kW', 'PO-TP-0001', 'FL-TP-0001', '08-May-2024 10:00', 'Passed', 'Missing'])
    expect(rows[10].slice(0, 2)).toEqual(['SN-TP-0001-011', 'Scrapped'])
    expect(rows[10].slice(6)).toEqual(['Not passed', '-'])
    expect(within(table).getByRole('link', { name: 'SN-TP-0001-002' })).toHaveAttribute('href', '/production?tab=serials&serial=SN-TP-0001-002')
    expect(tile('Pumps')).toHaveTextContent('11')
    expect(tile('Released')).toHaveTextContent('9')
    expect(tile('Held')).toHaveTextContent('1')
    const product = screen.getByRole('combobox', { name: 'Product' })
    await waitFor(() => expect(within(product).getAllByRole('option').map((o) => o.textContent))
      .toEqual(['All products', 'FG00849 - Trochoid pump PR-123-2C 7.5kW']))

    fireEvent.change(screen.getByRole('combobox', { name: 'Status' }), { target: { value: 'held' } })
    expect(where()).toBe('/production?tab=serials&status=held')
    await waitFor(() => expect(cellsOf(screen.getByRole('table', { name: 'Serial numbers' }))).toHaveLength(1))
    expect(gets(fetch)).toContain('/api/production/serials?status=held')
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(where()).toBe('/production?tab=serials')

    // a full serial number opens that pump
    fireEvent.change(screen.getByRole('textbox', { name: 'Search' }), { target: { value: 'sn-tp-0001-002' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    expect(where()).toBe('/production?tab=serials&serial=SN-TP-0001-002')
    expect(await screen.findByRole('list', { name: 'Release checks' })).toBeInTheDocument()
  })

  it('a long list is bounded: the server says how many and the table grows on demand', async () => {
    const many = { ...SERIALS, total: 900, shown: 2, truncated: true, serials: SERIALS.serials!.slice(0, 2) }
    openApp('/production?tab=serials', { ...REPLIES, '/api/production/serials': { body: many } })
    await screen.findByRole('table', { name: 'Serial numbers' })
    expect(screen.getByText('Only the first 2 of 900 pumps are listed - use the filters to narrow them down.')).toBeInTheDocument()
    expect(tile('Pumps')).toHaveTextContent('first 2 listed')
  })

  it('one pump: the release check - generator against gate, each check and each required document', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const created = vi.fn(() => 'blob:doc')
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() })
    onTestFinished(() => {
      delete (URL as Partial<typeof URL>).createObjectURL
      delete (URL as Partial<typeof URL>).revokeObjectURL
    })
    const fetch = openApp('/production?tab=serials&serial=SN-TP-0001-001', {
      ...REPLIES,
      '/api/registry/versions/1/download?download=1': {
        body: new Response('%PDF-1.4').body,
        headers: { 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="DRG-FG00849.pdf"' },
      },
    })
    const checks = await screen.findByRole('list', { name: 'Release checks' })
    expect(banner()).toBeInTheDocument()
    const header = document.querySelector('[data-serial-header="SN-TP-0001-001"]') as HTMLElement
    expect(header).toHaveTextContent('Released')
    expect(header).toHaveTextContent('LOT-PP-MOT-001-001')
    expect(within(header).getByRole('link', { name: 'FL-TP-0001-RT' })).toHaveAttribute('href', '/production?tab=trace&lot=FL-TP-0001-RT')
    expect(within(header).getByRole('link', { name: 'PO-TP-0001-RT' })).toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001-RT')
    expect(screen.getByRole('link', { name: 'All serial numbers' })).toHaveAttribute('href', '/production?tab=serials')

    // the generator says Released; the gate does not agree (an open NC of its order, its test report missing)
    expect(document.querySelector('[data-release]')).toHaveAttribute('data-release', 'no')
    expect(document.querySelector('[data-gate]')).toHaveTextContent('Not releasable')
    expect(document.querySelector('[data-agrees]')).toHaveTextContent("The gate does not agree with the generator's status.")
    const reasons = within(screen.getByRole('list', { name: 'Why not releasable' })).getAllByRole('listitem').map((li) => li.textContent)
    expect(reasons).toEqual(['No open NC of its order: Open: NC-00002.',
      '1 of 4 required documents have no approved version in the registry: TR-SN-TP-0001-001.'])
    expect([...checks.querySelectorAll('[data-check]')].map((c) => [c.getAttribute('data-check'), c.getAttribute('data-ok')])).toEqual([
      ['run_test', 'yes'], ['insulation', 'yes'], ['final_inspection', 'yes'], ['leak_test', 'yes'], ['no_open_nc', 'no'], ['deviations_approved', 'yes']])
    const docs = screen.getByRole('list', { name: 'Required documents' })
    expect([...docs.querySelectorAll('[data-required-document]')].map((d) => [d.getAttribute('data-required-document'), d.getAttribute('data-present')])).toEqual([
      ['DRG-FG00849', 'yes'], ['WI-FG00849-A-020', 'yes'], ['MTC-LOT-RM-A-001', 'yes'], ['TR-SN-TP-0001-001', 'no']])
    expect(docs.querySelector('[data-required-document="TR-SN-TP-0001-001"]')).toHaveTextContent('Missing')
    expect(within(docs).queryByRole('button', { name: 'Download TR-SN-TP-0001-001' })).not.toBeInTheDocument()
    expect(within(docs).getByRole('link', { name: 'DRG-FG00849' })).toHaveAttribute('href', '/registry?doc=1')
    fireEvent.click(within(docs).getByRole('button', { name: 'Download DRG-FG00849' }))
    await waitFor(() => expect(created).toHaveBeenCalled())
    expect(gets(fetch)).toContain('/api/registry/versions/1/download?download=1')
  })

  it('one pump: as built, the backward trace down to the supply records, inspections, instruments, NCs and documents', async () => {
    openApp('/production?tab=serials&serial=SN-TP-0001-001')
    const built = await screen.findByRole('table', { name: 'As-built lines' })
    expect(cellsOf(built).map((r) => [r[1], r[3], r[4]])).toEqual([['Pump head', 'FL-TP-0001-RT', '-'], ['Motor', 'LOT-PP-MOT-001', 'LOT-PP-MOT-001-001']])
    expect(cellsOf(built)[1][6]).toBe('Synthetic Supplier 03')

    const trace = screen.getByRole('list', { name: 'Backward trace' })
    const raw = within(trace).getByRole('list', { name: 'Lots used for FL-TP-0001-RT' }).querySelector('[data-lot-node="LOT-RM-A-001"]') as HTMLElement
    expect(raw).toHaveTextContent('Supplier lot')
    expect(raw).toHaveTextContent('Synthetic Supplier 01, batch HT1')
    const supply = within(raw).getByRole('group', { name: 'Supply records of LOT-RM-A-001' })
    expect([...supply.querySelectorAll('[data-supply]')].map((s) => s.getAttribute('data-supply'))).toEqual(
      ['purchase_order_lines', 'goods_receipts', 'incoming_inspections', 'outside_processing', 'invoices'])
    expect(supply.querySelector('[data-supply="purchase_order_lines"]')).toHaveTextContent('PO-SUP-00001 line 1 · Material · SUP01 · 20 KG ordered')
    expect(supply.querySelector('[data-supply="goods_receipts"]')).toHaveTextContent('GRN-00001 · Supplier delivery · for PO-SUP-00001 · 20 accepted · received 01-May-2024 09:00 · batch HB-77')
    expect(supply.querySelector('[data-supply="incoming_inspections"]')).toHaveTextContent('IQC-00001 · of GRN-00001 · sample 3 · Accepted')
    expect(supply.querySelector('[data-supply="outside_processing"]')).toHaveTextContent('OSP-00001 · Stress relieving · Synthetic Heat Treater 01 · 20 sent · 20 returned · Returned')
    expect(supply.querySelector('[data-supply="invoices"]')).toHaveTextContent('SINV-00001 · Material · 20 billed · INR 400')
    expect(screen.getByText(/below the pump head the trace is at lot level/)).toBeInTheDocument()

    expect(cellsOf(screen.getByRole('table', { name: 'Inspections of this pump' }))[0].slice(0, 7))
      .toEqual(['20', 'Flow at rated speed', '114 – 132 L/min', '121', 'Pass', '1', 'FLOW-01'])
    expect(cellsOf(screen.getByRole('table', { name: 'Inspections of its orders' }))[0]).toEqual(
      ['PO-TP-0001-RT', '10', 'Rotor outer diameter', '5', '5', '0', 'GAU-01'])
    expect(document.querySelector('[data-instrument="FLOW-01"]')).toHaveTextContent('Calibrated on the result dates')
    expect(document.querySelector('[data-instrument="GAU-01"]')).toHaveTextContent('Not calibrated on 09-May-2024')
    expect(cellsOf(screen.getByRole('table', { name: 'Non-conformances' })).map((r) => [r[0], r[1]])).toEqual(
      [['NC-00001', 'order'], ['NC-00002', 'order'], ['NC-00003', 'pump head order']])
    expect(cellsOf(screen.getByRole('table', { name: 'Deviations' })).map((r) => r[0])).toEqual(['DEV-00001', 'DEV-00002'])
    // the documents linked to the pump's targets (a whole route: also its operations' work instructions)
    expect(screen.getByRole('list', { name: 'Documents of route RT-FG00849-A' })).toHaveTextContent('WI-FG00849-A-020')
    expect(screen.getByRole('list', { name: 'Documents of lot LOT-RM-A-001' })).toHaveTextContent('MTC-LOT-RM-A-001')
    expect(screen.getByRole('list', { name: 'Documents of item FG00849' })).toHaveTextContent('DRG-FG00849')
  })

  it('a held pump: the gate agrees, and says why; a releasable pump has every check and document', async () => {
    openApp('/production?tab=serials&serial=SN-TP-0001-002')
    await screen.findByRole('list', { name: 'Release checks' })
    expect(document.querySelector('[data-agrees]')).toHaveTextContent("The gate agrees with the generator's status.")
    expect(document.querySelector('[data-check="insulation"]')).toHaveAttribute('data-ok', 'no')
    expect(screen.getByRole('list', { name: 'Why not releasable' })).toHaveTextContent('Insulation check, last attempt: Fail.')
    expect(cellsOf(screen.getByRole('table', { name: 'Deviations' })).find((r) => r[0]?.startsWith('DEV-00002'))?.[0]).toBe('DEV-00002This pump')

    window.history.pushState(null, '', '/production?tab=serials&serial=SN-TP-0001-003')
    window.dispatchEvent(new PopStateEvent('popstate'))
    await waitFor(() => expect(document.querySelector('[data-release]')).toHaveAttribute('data-release', 'yes'))
    expect(document.querySelector('[data-gate]')).toHaveTextContent('Releasable')
    expect(document.querySelector('[data-gate]')?.parentElement).toHaveTextContent('Checks all passed · documents 4 of 4 present')
    expect(screen.queryByRole('list', { name: 'Why not releasable' })).not.toBeInTheDocument()
    expect([...document.querySelectorAll('[data-required-document]')].every((d) => d.getAttribute('data-present') === 'yes')).toBe(true)
  })

  it('an unknown serial (404) and records not generated yet say so', async () => {
    openApp('/production?tab=serials&serial=SN-TP-9999-001', {
      ...REPLIES,
      '/api/production/serial?serial=SN-TP-9999-001': { status: 404, body: { detail: 'There is no serial number SN-TP-9999-001 in the production records.' } },
    })
    expect(await screen.findByText('There is no serial number SN-TP-9999-001 in the production records.')).toBeInTheDocument()
    window.history.pushState(null, '', '/production?tab=serials')
    fakeFetch({ ...REPLIES, '/api/production/serials': { body: { ...NOT_READY } } })
    window.dispatchEvent(new PopStateEvent('popstate'))
    expect(await screen.findByText('The production records are not generated yet')).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Serial numbers' })).not.toBeInTheDocument()
  })
})

describe('Production: Affected serials of a material lot (forwards)', () => {
  it('the counts, the lots made from it, the finished lots and the pumps it reached', async () => {
    const fetch = openApp('/production?tab=trace&lot=LOT-RM-A-001')
    const pumps = await screen.findByRole('table', { name: 'Affected serials' })
    expect(screen.getByRole('heading', { name: 'Affected serials' })).toBeInTheDocument()
    expect(tile('Pumps reached')).toHaveTextContent('11')
    expect(tile('Held')).toHaveTextContent('1')
    expect(tile('Scrapped')).toHaveTextContent('1')
    expect(cellsOf(screen.getByRole('table', { name: 'Lots made from it' }))[0].slice(0, 3)).toEqual(['FL-TP-0001-RT', 'MC-XMachined rotor set (synthetic item)', 'PO-TP-0001-RT'])
    expect(cellsOf(screen.getByRole('table', { name: 'Finished lots reached' }))[0]).toEqual(
      ['FL-TP-0001', 'PO-TP-0001', 'FG00849Trochoid pump PR-123-2C 7.5kW', '10-May-2024 18:00', '11', '9', '1', '1'])
    expect(cellsOf(pumps)).toHaveLength(11)
    expect(cellsOf(pumps)[1]).toEqual(['SN-TP-0001-002', 'Held', 'FG00849', 'PO-TP-0001', 'FL-TP-0001', 'FL-TP-0001-RT (pump head)'])
    expect(within(pumps).getByRole('link', { name: 'SN-TP-0001-002' })).toHaveAttribute('href', '/production?tab=serials&serial=SN-TP-0001-002')
    // the order of where-used opens its BOM
    expect(within(screen.getByRole('list', { name: 'Where used' })).getByRole('link', { name: 'PO-TP-0001-RT' }))
      .toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001-RT')
    expect(gets(fetch)).toContain('/api/production/affected?lot=LOT-RM-A-001')
  })

  it('a finished lot has no Affected serials panel', async () => {
    const { TRACE } = await import('../test/productionReplies')
    const fetch = openApp('/production?tab=trace&lot=FL-TP-0001', { ...REPLIES, '/api/production/trace?lot=FL-TP-0001': { body: TRACE } })
    await screen.findByRole('list', { name: 'Order tree' })
    expect(screen.queryByRole('heading', { name: 'Affected serials' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'BOM of order PO-TP-0001' })).toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001')
    expect(gets(fetch).filter((u) => u.startsWith('/api/production/affected'))).toEqual([])
  })
})
