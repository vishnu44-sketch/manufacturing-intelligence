// 14-Dec: the Production page (/production, every user), against replies in the REAL shape of /api/production/...
// (test/productionReplies.ts, made by portal/production.py from the backend test's fixture): the menu item (under
// Intelligence; Material planning is no longer in Tools), the "Simulated production records (demo)" banner on every
// tab of the records, each tab (Overview with the reconciliation checks, Material variance with the REAL-data check
// kept apart and marked real, Yield & scrap, Production time with no work in progress said so, Quality, Cost
// variance), the filters in the address, Traceability (pick a lot; a finished lot top-down with its documents - open
// and download -, a material lot backwards), the Material plan tab, and the not-generated / MySQL down / bad filter
// states. fetch and ECharts are fakes (no server, no canvas).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { barsLabel, barsOption } from '../charts/productionOption'
import type { ProductionOverview, ProductionTrace } from '../productionTypes'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import {
  BACK, COST, LOTS, MATERIAL, NOT_READY, OVERVIEW, QUALITY, SIM_NOTE, TIME, TRACE, YIELD,
} from '../test/productionReplies'
import { AFFECTED } from '../test/productionThreadReplies'
import { ASHA } from '../test/render'
import { documentIndex, inr, minutes, percent, productionPath, signed, tabOf } from './productionData'
import { RowsTable } from './productionParts'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/production': { body: OVERVIEW },
  '/api/production/material-variance': { body: MATERIAL },
  '/api/production/yield': { body: YIELD },
  '/api/production/time': { body: TIME },
  '/api/production/quality': { body: QUALITY },
  '/api/production/cost': { body: COST },
  '/api/production/lots?kind=finished': { body: LOTS },
  '/api/production/lots?kind=material': { body: LOTS },
  '/api/production/trace?lot=FL-TP-0001': { body: TRACE },
  '/api/production/trace?lot=LOT-RM-A-001': { body: BACK },
  '/api/production/affected?lot=LOT-RM-A-001': { body: AFFECTED }, // 15-Dec: Affected serials of a material lot
}

const where = () => window.location.pathname + window.location.search
const banner = () => screen.getByRole('note', { name: 'Simulated production records' })
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const cellsOf = (table: HTMLElement) => within(table).getAllByRole('row').slice(1).map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent))

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === 'GET').map(([u]) => u)

describe('Production: the helpers', () => {
  it('writes the address, the amounts, the variances and the durations', () => {
    expect(productionPath()).toBe('/production')
    expect(productionPath({ tab: 'overview', product: '' })).toBe('/production')
    expect(productionPath({ tab: 'yield', product: 'FG00849', level: 'machined', from: '2024-05-01' }))
      .toBe('/production?tab=yield&product=FG00849&level=machined&from=2024-05-01')
    expect(productionPath({ tab: 'trace', lot: 'FL-TP-0001' })).toBe('/production?tab=trace&lot=FL-TP-0001')
    expect(productionPath({ tab: 'materials', item: 'RM-0001', scenario: 'high' })).toBe('/production?tab=materials&item=RM-0001&scenario=high')
    expect(tabOf('COST')).toBe('cost')
    expect(tabOf('nothing')).toBe('overview')
    expect(inr(89365721.36)).toBe('INR 8,93,65,721')
    expect(inr(437.11)).toBe('INR 437.11')
    expect(signed(904840.24)).toBe('+9,04,840')
    expect(signed(-2959888.27)).toBe('-29,59,888')
    expect(signed(0)).toBe('0')
    expect(percent(-2.3, true)).toBe('-2.3 %')
    expect(percent(13.44, true)).toBe('+13.4 %')
    expect(minutes(75)).toBe('1 h 15 min')
    expect(minutes(40)).toBe('40 min')
  })

  it('finds the documents of a step: a route operation gets its own and not the other operations\'', () => {
    const docs = documentIndex(TRACE.documents)
    expect(docs('item', 'FG00849').map((d) => d.document.doc_no)).toEqual(['DRG-FG00849'])
    expect(docs('route_operation', 'RT-FG00849-A', 20).map((d) => d.document.doc_no)).toEqual(['WI-FG00849-A-020'])
    expect(docs('route_operation', 'RT-FG00849-A', 10)).toEqual([])
    expect(docs('route_operation', 'RT-FG00849-A', null)).toEqual([])
    expect(docs('production_order', 'PO-TP-0001')).toEqual([])
  })

  it('builds the bar chart option: planned against actual, horizontal for long names, colours of the theme', () => {
    const colours = readColours('light')
    const option = barsOption({
      categories: ['FG00849', 'FG01241'], unit: 'inr', colours, narrow: false,
      series: [{ name: 'Planned', values: [34580.62, 11861.28], colour: 0 }, { name: 'Actual', values: [33946.76, 11763.49], colour: 2 }],
    }) as Record<string, any>
    expect(option.series.map((s: { name: string; type: string }) => [s.name, s.type])).toEqual([['Planned', 'bar'], ['Actual', 'bar']])
    expect(option.series[1].itemStyle.color).toBe(colours.series[2])
    expect(option.xAxis.type).toBe('category')
    const flat = barsOption({ categories: ['a'], unit: 'min', colours, narrow: true, horizontal: true, series: [] }) as Record<string, any>
    expect([flat.xAxis.type, flat.yAxis.type, flat.yAxis.inverse]).toEqual(['value', 'category', true])
    expect(barsLabel('Cost per finished pump', ['FG00849', 'FG01241'], [{ name: 'Actual', values: [33946.76, 11763.49], colour: 0 }], 'inr'))
      .toBe('Cost per finished pump, 2 bar groups: Actual highest at FG00849 (INR 33,947).')
  })
})

describe('Production: the page', () => {
  it('is in the menu under Intelligence for every user, lit on its page, with its title and the simulated banner', async () => {
    openApp('/production')
    const link = await screen.findByRole('link', { name: 'Production' }, { timeout: 4000 })
    expect(link).toHaveAttribute('href', '/production')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(within(screen.getByRole('group', { name: 'Intelligence' })).getByRole('link', { name: 'Production' })).toBe(link)
    expect(within(screen.getByRole('group', { name: 'Tools' })).queryByRole('link', { name: 'Material planning' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Production' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Production · SS Manufacturing'))
    expect(banner()).toHaveTextContent('Simulated production records (demo)')
    const tabs = within(screen.getByRole('navigation', { name: 'Production views' })).getAllByRole('link').map((a) => a.textContent)
    expect(tabs).toEqual(['Overview', 'Material variance', 'Yield & scrap', 'Production time', 'Quality', 'Cost variance', 'Orders', 'Serials', 'Traceability', 'Material plan'])
    expect(screen.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    // no company name in the page's own words
    expect(screen.getByRole('region', { name: 'Production' }).textContent).not.toMatch(/SS Manufacturing/)
  })

  it('Overview: the tiles, the levels, the reconciliation checks and the lathes', async () => {
    openApp('/production')
    await screen.findByRole('list', { name: 'Production summary' })
    expect(tile('Production orders')).toHaveTextContent('2')
    expect(tile('Production orders')).toHaveTextContent('1 finished-product orders, 10 pumps received')
    expect(tile('Scrap')).toHaveTextContent('8.7 %')
    expect(tile('Material variance')).toHaveTextContent('+10.1 %')
    expect(tile('First-pass acceptance')).toHaveTextContent('93.8 %')
    expect(tile('Non-conformances')).toHaveTextContent('1 open')
    expect(tile('Work in progress')).toHaveTextContent('0')
    expect(cellsOf(screen.getByRole('table', { name: 'Production by level' }))[0]).toEqual(
      ['Finished product', '1', '11', '10', '1', '2', '9.1 %', '90.9 %', '72.7 %'])
    const checks = screen.getByRole('list', { name: 'Reconciliation checks' })
    expect(within(checks).getAllByRole('listitem')).toHaveLength(5)
    expect([...checks.querySelectorAll('[data-ok]')].map((c) => c.getAttribute('data-ok'))).toEqual(['yes', 'yes', 'yes', 'yes', 'yes'])
    expect(screen.getByRole('link', { name: 'MC01' })).toHaveAttribute('href', '/maintenance?machine=MC01')
    expect(document.querySelector('[data-wip-note]')).toHaveTextContent('No work in progress')
  })

  it('a failing check is shown as failing', async () => {
    const broken: ProductionOverview = {
      ...OVERVIEW,
      checks: OVERVIEW.checks!.map((c, i) => (i === 0 ? { ...c, ok: false, problems: 1, detail: 'PO-TP-0001: received 9, good 10.' } : c)),
    }
    openApp('/production', { ...REPLIES, '/api/production': { body: broken } })
    const failing = await screen.findByLabelText('Fails')
    expect(failing.closest('li')).toHaveTextContent('PO-TP-0001: received 9, good 10.')
    expect(failing.closest('li')).toHaveTextContent('1 problems')
  })

  it('the filters go into the address and the API; Clear filters takes them off', async () => {
    const fetch = openApp('/production?tab=yield', {
      ...REPLIES, '/api/production/yield?product=FG00849': { body: YIELD }, '/api/production/yield?product=FG00849&level=machined': { body: YIELD },
    })
    await screen.findByRole('table', { name: 'Yield and scrap by operation' })
    const product = screen.getByRole('combobox', { name: 'Product' })
    expect(within(product).getAllByRole('option').map((o) => o.textContent)).toEqual(['All trochoid pumps', 'FG00849 - Trochoid pump PR-123-2C 7.5kW'])
    fireEvent.change(product, { target: { value: 'FG00849' } })
    expect(where()).toBe('/production?tab=yield&product=FG00849')
    fireEvent.change(screen.getByRole('combobox', { name: 'Level' }), { target: { value: 'machined' } })
    expect(where()).toBe('/production?tab=yield&product=FG00849&level=machined')
    await waitFor(() => expect(gets(fetch)).toContain('/api/production/yield?product=FG00849&level=machined'))
    // the other tabs keep the filters; Traceability and the material plan do not take them
    expect(screen.getByRole('link', { name: 'Cost variance' })).toHaveAttribute('href', '/production?tab=cost&product=FG00849&level=machined')
    expect(screen.getByRole('link', { name: 'Traceability' })).toHaveAttribute('href', '/production?tab=trace')
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(where()).toBe('/production?tab=yield')
  })

  it('Material variance: the simulated variance with its quantity and price parts, then the REAL-data check apart', async () => {
    openApp('/production?tab=material')
    const totals = await screen.findByRole('list', { name: 'Material variance totals' })
    expect(within(totals).getAllByRole('listitem').map((li) => li.getAttribute('data-tile'))).toEqual(
      ['Planned material', 'Actual material', 'Variance', 'Quantity part', 'Price part'])
    expect(tile('Variance')).toHaveTextContent('+1,173')
    expect(tile('Quantity part')).toHaveTextContent('+1,123')
    expect(tile('Price part')).toHaveTextContent('+50')
    const components = cellsOf(screen.getByRole('table', { name: 'Material variance by component' }))
    expect(components[0].slice(0, 5)).toEqual(['PP-MOTMotor 7.5 kW', 'FG00849Finished product · line 20', '10', '11', '+1 (+10 %)'])
    expect(cellsOf(screen.getByRole('table', { name: 'Material variance by order' }))[0][0]).toBe('PO-TP-0001')
    expect(screen.getByRole('link', { name: 'PO-TP-0001' })).toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001')   // 15-Dec: the order's BOM
    const simulated = document.querySelector('[data-production-panel="material"]') as HTMLElement
    expect(simulated.querySelector('[data-simulated-mark]')).not.toBeNull()
    expect(simulated.querySelector('[data-real-mark]')).toBeNull()
    // the real data: marked REAL, in its own panel, never mixed with the simulated numbers
    const real = document.querySelector('[data-production-panel="real"]') as HTMLElement
    expect(real.querySelector('[data-real-mark]')).toHaveTextContent('REAL DATA')
    expect(real.querySelector('[data-simulated-mark]')).toBeNull()
    expect(real).toHaveTextContent('The real data has no production orders')
    expect(cellsOf(within(real).getByRole('table', { name: 'Real issues and receipts per month' }))).toEqual([
      ['Jun 2024', 'INR 2,000', 'INR 0', 'INR 2,000', 'INR 5,000', '40 %'],
      ['May 2024', 'INR 540', 'INR 100', 'INR 640', 'INR 3,00,000', '0.2 %'],
    ])
    await waitFor(() => expect(charts.some((c) => c.option?.series?.[0]?.name === 'Issued (MR)')).toBe(true))
    expect(within(real).getByRole('img').getAttribute('aria-label')).toMatch(/^Real issues and receipts per month, 2 bar groups/)
  })

  it('Yield & scrap: per operation with its top reasons, by item and the reasons', async () => {
    openApp('/production?tab=yield')
    const table = await screen.findByRole('table', { name: 'Yield and scrap by operation' })
    const mount = cellsOf(table).find((r) => r[0]?.startsWith('10 Mount'))!
    expect(mount.slice(1, 7)).toEqual(['11', '0', '2', '0 %', '0 %', '81.8 %'])
    expect(mount[7]).toBe('MNT-01 Coupling misaligned - realigned - 2 rework')
    expect(cellsOf(screen.getByRole('table', { name: 'Scrap and rework reasons' })).map((r) => r[0])).toEqual(
      ['MNT-01 Coupling misaligned - realigned', 'CST-01 Material defect found at cut', 'RUN-04 Seized rotor'])
    expect(screen.getByRole('table', { name: 'Yield and scrap by item' })).toBeInTheDocument()
    expect(banner()).toBeInTheDocument()
  })

  it('Production time: planned against actual, the slowest runs, work centres, lead times - and no work in progress, said so', async () => {
    openApp('/production?tab=time')
    const table = await screen.findByRole('table', { name: 'Time by operation' })
    const test = cellsOf(table).find((r) => r[0]?.startsWith('20 Run test'))!
    expect(test.slice(1)).toEqual(['1', '1 h', '1 h 40 min', '10 min', '+66.7 %', '60 %'])
    expect(cellsOf(screen.getByRole('table', { name: 'Slowest runs' }))[0].slice(0, 2)).toEqual(['PO-TP-0001', '20 Run test'])
    expect(cellsOf(screen.getByRole('table', { name: 'Work centres' })).map((r) => r[0])).toContain('CNC-MC01CNC turning on MC01 · MC01')
    expect(cellsOf(screen.getByRole('table', { name: 'Lead times' }))[0]).toEqual(['Finished product', '1', '60 h', '54 h', '54 h'])
    const wip = document.querySelector('[data-production-panel="wip"]') as HTMLElement
    expect(within(wip).queryByRole('table')).toBeNull()
    expect(wip).toHaveTextContent('No work in progress: every simulated order is anchored on a finished-goods receipt')
  })

  it('Quality: first-pass acceptance, characteristics, defect codes and the open NCs', async () => {
    openApp('/production?tab=quality')
    await screen.findByRole('list', { name: 'Quality totals' })
    expect(tile('First-pass acceptance')).toHaveTextContent('93.8 %')
    expect(tile('First-pass acceptance')).toHaveTextContent('15 of 16 first tests passed')
    expect(cellsOf(screen.getByRole('table', { name: 'First-pass acceptance by characteristic' }))[0].slice(1, 5))
      .toEqual(['114 – 132 L/min', '11', '1', '90.9 %'])
    expect(cellsOf(screen.getByRole('table', { name: 'Open non-conformances' }))).toEqual([
      ['NC-00002', 'PO-TP-0001', 'RUN-04 Seized rotor', 'Scrap', '1', '01-Oct-2026 09:00', '30'],
    ])
    expect(screen.getByText(/Days open are counted to the data date, 31-Oct-2026/)).toBeInTheDocument()
  })

  it('Cost variance: totals split into material (quantity, price) and operations, per finished pump and per order', async () => {
    openApp('/production?tab=cost')
    await screen.findByRole('list', { name: 'Cost totals' })
    expect(tile('Planned cost')).toHaveTextContent('INR 12,278')
    expect(tile('Actual cost')).toHaveTextContent('INR 13,610')
    expect(tile('Material')).toHaveTextContent('quantity +1,123, price +50')
    expect(tile('Operations')).toHaveTextContent('+160')
    expect(cellsOf(screen.getByRole('table', { name: 'Cost per finished pump' }))[0].slice(1)).toEqual(
      ['1', '10', 'INR 1,100', 'INR 1,221', 'INR 70', 'INR 86', 'INR 115.5', 'INR 1,170', 'INR 1,307', '+11.7 %'])
    expect(cellsOf(screen.getByRole('table', { name: 'Cost variance by order' })).map((r) => r[0])).toEqual(['PO-TP-0001', 'PO-TP-0001-RT'])
    await waitFor(() => expect(charts.some((c) => c.option?.series?.length === 4)).toBe(true))
  })
})

describe('Production: traceability', () => {
  it('lists the finished lots and the material lots; a click opens the lot\'s thread', async () => {
    openApp('/production?tab=trace')
    const finished = await screen.findByRole('list', { name: 'Finished lots' })
    expect(within(finished).getAllByRole('link').map((a) => a.textContent)).toEqual(['FL-TP-0001FG00849 · 10 pumps · 10-May-2024 18:00 · SI 7'])
    fireEvent.click(screen.getByRole('button', { name: 'Material lot' }))
    const material = await screen.findByRole('list', { name: 'Material lots' })
    expect(within(material).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(
      ['/production?tab=trace&lot=LOT-PP-MOT-001', '/production?tab=trace&lot=LOT-RM-A-001'])
    // a full lot number typed opens it at once
    fireEvent.change(screen.getByRole('textbox', { name: 'Lot number or item code' }), { target: { value: 'fl-tp-0001' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find' }))
    expect(where()).toBe('/production?tab=trace&lot=FL-TP-0001')
    expect(await screen.findByRole('list', { name: 'Order tree' })).toBeInTheDocument()
  })

  it('a finished lot top-down: the order, BOM and route revisions, operations, lots, inspections, NCs, receipt, the orders that fed it', async () => {
    openApp('/production?tab=trace&lot=FL-TP-0001')
    const tree = await screen.findByRole('list', { name: 'Order tree' })
    const lot = document.querySelector('[data-trace-lot="FL-TP-0001"]') as HTMLElement
    expect(lot).toHaveTextContent('Finished lot')
    expect(lot.querySelector('[data-real-anchor]')).toHaveTextContent('REAL DATA')
    expect(lot.querySelector('[data-real-anchor]')).toHaveTextContent('SI 7 row 10')
    const top = tree.querySelector('[data-order="PO-TP-0001"]') as HTMLElement
    expect(top.querySelector('summary')).toHaveTextContent('PO-TP-0001Finished product · FG00849 Trochoid pump PR-123-2C 7.5kW10 good of 11 started')
    expect(top.querySelector('[data-bom="MBOM-FG00849-A"]')).toHaveTextContent('revision A, effective 01-Apr-2024 – 31-Dec-2026 (Superseded)')
    expect(top.querySelector('[data-later-revision="MBOM-FG00849-B"]')).toHaveTextContent(
      'Later revision B (MBOM-FG00849-B, effective 01-Jan-2027, Released) - not used by this order: Second kit.')
    expect(top.querySelector('[data-route="RT-FG00849-A"]')).toHaveTextContent('Route RT-FG00849-A revision A')
    const ops = within(top).getByRole('list', { name: 'Operations of PO-TP-0001' })
    expect([...ops.querySelectorAll(':scope > li')].map((li) => li.getAttribute('data-operation'))).toEqual(['10', '20'])
    expect(ops.querySelector('[data-operation="20"]')).toHaveTextContent('1 h 40 min against 1 h planned (+66.7 %) · 10 min stopped: Tool change')
    const materials = cellsOf(within(top).getAllByRole('table', { name: 'Material issued' })[0])
    expect(materials.map((r) => r[1])).toEqual(['FL-TP-0001-RT', 'FL-TP-0001-RT', 'LOT-PP-MOT-001', 'LOT-PP-MOT-001'])
    expect(materials[2][2]).toBe('Synthetic Supplier 03')
    expect(materials[0][2]).toBe('made by PO-TP-0001-RT')
    expect(within(top).getAllByRole('table', { name: 'Inspections of PO-TP-0001' })).toHaveLength(1)
    expect([...top.querySelectorAll('[data-nc]')].slice(0, 2).map((n) => n.getAttribute('data-nc'))).toEqual(['NC-00001', 'NC-00002'])
    expect(top.querySelector('[data-receipt="FL-TP-0001"]')).toHaveTextContent('Received 10 as lot FL-TP-0001 on 10-May-2024 18:00 (SI 7 row 10, store 03)')
    // the order that fed it, inside the tree, with its machine
    const child = within(top).getByRole('list', { name: 'Orders that fed PO-TP-0001' }).querySelector('[data-order="PO-TP-0001-RT"]') as HTMLElement
    expect(child).toHaveTextContent('Machined component')
    expect(child.querySelector('[data-operation="10"]')).toHaveTextContent('machine MC01')
    expect(banner()).toBeInTheDocument()
  })

  it('shows the documents of each step - open in the browser or download', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    // jsdom has no object URLs: a stand-in for this test (taken away again at the end)
    const created = vi.fn(() => 'blob:doc')
    Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() })
    onTestFinished(() => {
      delete (URL as Partial<typeof URL>).createObjectURL
      delete (URL as Partial<typeof URL>).revokeObjectURL
    })
    const fetch = openApp('/production?tab=trace&lot=FL-TP-0001', {
      ...REPLIES,
      '/api/registry/versions/11/download?download=1': {
        body: new Response('%PDF-1.4').body, // the file as bytes (jsdom's Blob cannot be the body of a Response)
        headers: { 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="DRG-FG00849.pdf"' },
      },
    })
    await screen.findByRole('list', { name: 'Order tree' })
    // the lot's documents: on the lot itself and again at the order's receipt
    const [lotDocs, receiptDocs] = screen.getAllByRole('list', { name: 'Documents of lot FL-TP-0001' })
    expect(receiptDocs.closest('[data-receipt]')).toHaveAttribute('data-receipt', 'FL-TP-0001')
    expect(within(lotDocs).getByRole('link', { name: 'Open DRG-FG00849' })).toHaveAttribute('href', '/api/registry/versions/11/download')
    expect(within(lotDocs).getByRole('link', { name: 'Open DRG-FG00849' })).toHaveAttribute('target', '_blank')
    expect(lotDocs).toHaveTextContent('Drawing · v14 approved')
    expect(lotDocs).toHaveTextContent('Demo placeholder')
    expect(screen.getByRole('list', { name: 'Documents of item FG00849' })).toHaveTextContent('DRG-FG00849')
    // the work instruction of op 20 is under op 20 only
    expect(screen.getByRole('list', { name: 'Documents of op 20 of RT-FG00849-A' })).toHaveTextContent('WI-FG00849-A-020')
    expect(screen.queryByRole('list', { name: 'Documents of op 10 of RT-FG00849-A' })).not.toBeInTheDocument()
    // the material certificate goes with the raw-material lot in the machined order
    expect(screen.getByRole('list', { name: 'Documents of lot LOT-RM-A-001' })).toHaveTextContent('MTC-LOT-RM-A-001')
    fireEvent.click(within(lotDocs).getByRole('button', { name: 'Download DRG-FG00849' }))
    await waitFor(() => expect(created).toHaveBeenCalled())
    expect(gets(fetch)).toContain('/api/registry/versions/11/download?download=1')
  })

  it('a material lot backwards: where it was used, up to the finished lot', async () => {
    openApp('/production?tab=trace&lot=LOT-RM-A-001')
    const uses = await screen.findByRole('list', { name: 'Where used' })
    const lot = document.querySelector('[data-trace-lot="LOT-RM-A-001"]') as HTMLElement
    expect(lot).toHaveTextContent('Material lot (supplier delivery)')
    expect(lot).toHaveTextContent('Synthetic Supplier 01 · batch HT1')
    expect(lot.querySelector('[data-real-anchor]')).toBeNull()
    expect(screen.queryByRole('list', { name: 'Order tree' })).not.toBeInTheDocument()
    const use = within(uses).getAllByRole('listitem')[0]
    expect(use).toHaveTextContent('12 EA issued to PO-TP-0001-RT (MC-X, op 10, normal) on 02-May-2024 06:00')
    expect(within(use).getByRole('link', { name: 'FL-TP-0001' })).toHaveAttribute('href', '/production?tab=trace&lot=FL-TP-0001')
    expect(screen.getByRole('list', { name: 'Non-conformances' })).toHaveTextContent('NC-00003 op 10: CST-01 Material defect found at cut')
    expect(screen.getByRole('list', { name: 'Documents of lot LOT-RM-A-001' })).toHaveTextContent('MTC-LOT-RM-A-001')
  })

  it('an unknown lot says so (404), and the registry left out says why', async () => {
    const noDocs: ProductionTrace = { ...TRACE, documents: [], documents_problem: "The documents can't be read right now." }
    openApp('/production?tab=trace&lot=FL-TP-0999', {
      ...REPLIES,
      '/api/production/trace?lot=FL-TP-0999': { status: 404, body: { detail: 'There is no lot FL-TP-0999 in the production records.' } },
    })
    expect(await screen.findByText('There is no lot FL-TP-0999 in the production records.')).toBeInTheDocument()
    window.history.pushState(null, '', '/production?tab=trace&lot=FL-TP-0001')
    fakeFetch({ ...REPLIES, '/api/production/trace?lot=FL-TP-0001': { body: noDocs } })
    window.dispatchEvent(new PopStateEvent('popstate'))
    expect(await screen.findByText("The documents can't be read right now.")).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /^Open / })).not.toBeInTheDocument()
  })
})

describe('Production: the material plan and the states', () => {
  it('the Material plan tab is the material planning, with its own synthetic-BOM note and no production banner', async () => {
    const fetch = openApp('/production?tab=materials', {
      ...REPLIES, '/api/materials?scenario=expected': { body: { ready: false, error: null, scenario: 'expected', inputs: { ok: false, issues: [] }, items: [], products: [] } },
    })
    expect(await screen.findByText('No material plan yet')).toBeInTheDocument()
    expect(screen.getByRole('note', { name: 'Synthetic data' })).toBeInTheDocument()
    expect(screen.queryByRole('note', { name: 'Simulated production records' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Material plan' })).toHaveAttribute('aria-current', 'page')
    expect(gets(fetch).filter((u) => u.startsWith('/api/production'))).toEqual([])
  })

  it('not generated yet: says so with the command, on every tab - no numbers', async () => {
    openApp('/production', {
      ...REPLIES, '/api/production': { body: NOT_READY }, '/api/production/cost': { body: { ...NOT_READY } },
    })
    const card = await screen.findByText('The production records are not generated yet')
    expect(card.closest('[data-production-not-ready]')?.querySelector('[data-command]')).toHaveTextContent('python ml/production_demo.py')
    expect(screen.queryByRole('list', { name: 'Production summary' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: 'Cost variance' }))
    expect(await screen.findByText('The production records are not generated yet')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Cost totals' })).not.toBeInTheDocument()
  })

  it('MySQL down (503): the server\'s message and Try again', async () => {
    const down = { status: 503, body: { detail: 'The production records cannot be read right now - the database is not reachable.' } }
    let tries = 0
    const fetch = openApp('/production?tab=quality', {
      ...REPLIES, '/api/production/quality': () => { tries += 1; return tries === 1 ? down : { body: QUALITY } },
    })
    expect(await screen.findByText('The production records cannot be read right now - the database is not reachable.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('list', { name: 'Quality totals' })).toBeInTheDocument()
    expect(gets(fetch).filter((u) => u === '/api/production/quality')).toHaveLength(2)
  })

  it('a bad filter in the address (400): the server says what is wrong', async () => {
    openApp('/production?tab=cost&from=2025-01-01&to=2024-01-01', {
      ...REPLIES,
      '/api/production/cost?from=2025-01-01&to=2024-01-01': { status: 400, body: { detail: "The 'from' date must not be after the 'to' date." } },
    })
    expect(await screen.findByText("The 'from' date must not be after the 'to' date.")).toBeInTheDocument()
    expect(screen.getByLabelText('From')).toHaveValue('2025-01-01')
  })

  it('the server\'s simulated note names no company', () => {
    expect(SIM_NOTE).toMatch(/^Simulated production records \(demo\)/)
    expect(SIM_NOTE).not.toMatch(/SS Manufacturing/)
  })
})

describe('Production: a long table (14-Dec, thousands of orders of 77 pumps)', () => {
  const columns = [{ head: 'Order', cell: (r: { no: string }) => r.no }]
  const make = (n: number) => Array.from({ length: n }, (_, i) => ({ no: `PO-TP-${String(i + 1).padStart(4, '0')}` }))
  const bodyRows = () => document.querySelectorAll('table[aria-label="Orders"] tbody tr').length

  it('grows 100 rows at a time and can go back to the first rows', () => {
    render(<RowsTable label="Orders" columns={columns} rows={make(250)} rowKey={(r) => r.no} limit={15} />)
    expect(bodyRows()).toBe(15)
    expect(screen.getByText('Showing 15 of 250')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Show all/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show 100 more' }))
    fireEvent.click(screen.getByRole('button', { name: 'Show 100 more' }))
    expect(bodyRows()).toBe(215)
    fireEvent.click(screen.getByRole('button', { name: 'Show 35 more' }))
    expect(bodyRows()).toBe(250)
    expect(screen.queryByRole('button', { name: /more$/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show the first 15' }))
    expect(bodyRows()).toBe(15)
  })

  it('a short table still shows all at once', () => {
    render(<RowsTable label="Orders" columns={columns} rows={make(40)} rowKey={(r) => r.no} limit={10} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show all 40' }))
    expect(bodyRows()).toBe(40)
    fireEvent.click(screen.getByRole('button', { name: 'Show the first 10' }))
    expect(bodyRows()).toBe(10)
  })
})
