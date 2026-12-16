// 15-Dec: the Bill of materials page (/bom) against replies in the REAL shape of /api/bom, /api/bom/products and
// /api/bom/changes (test/bomReplies.ts, made by portal/bom.py from the backend test's fixture): the menu entry, the
// product picker with its families, the synthetic notice with the reply's note, THE THREE COUNTS apart (BOM
// structures, the six stage views - each a link to its section -, the instances), the design and manufacturing trees,
// the EBOM -> MBOM map, the raw-material and sourcing requirements (grouped by the three supply paths), a proposed
// revision shown as not used, the checks (OK / failed / not checked), the explosion, an order's frozen lines with the
// links to the Production page, the settings in the address, and the not-generated / MySQL down states. fetch is a fake.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import { parseRoute } from '../router'
import { BOM, BOM_CHANGES, BOM_NOT_READY, BOM_ORDER, BOM_PRODUCTS, BOM_PRODUCTS_TP } from '../test/bomReplies'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { ASHA } from '../test/render'
import { bomPath, supplyPath } from './bomData'

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/bom/products': { body: BOM_PRODUCTS },
  '/api/bom/products?q=Trochoid+pump': { body: BOM_PRODUCTS_TP },
  '/api/bom?product=FG00849': { body: BOM },
  '/api/bom?product=FG00849&date=2026-12-15&qty=10': { body: BOM },
  '/api/bom?order=PO-TP-0001': { body: BOM_ORDER },
  '/api/bom/changes': { body: BOM_CHANGES },
}

const where = () => window.location.pathname + window.location.search
const gets = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.map(([u]) => u)
const countCard = (id: string) => document.querySelector(`[data-count="${id}"]`) as HTMLElement
const cellsOf = (table: HTMLElement) =>
  within(table).getAllByRole('row').slice(1).map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent))

function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

async function openFg00849(path = '/bom?product=FG00849') {
  const fetch = openApp(path)
  await screen.findByRole('table', { name: 'Manufacturing BOM tree' })
  return fetch
}

describe('Bill of materials: the addresses', () => {
  it('writes and reads /bom and /supply', () => {
    expect(bomPath({ product: 'FG00849', date: '2026-12-15', qty: '10' })).toBe('/bom?product=FG00849&date=2026-12-15&qty=10')
    expect(bomPath({ order: 'PO-TP-0001' })).toBe('/bom?order=PO-TP-0001')
    expect(bomPath()).toBe('/bom')
    expect(parseRoute('/bom', '?product=fg00849&qty=5&order=po-tp-0001'))
      .toEqual({ kind: 'bom', product: 'FG00849', date: '', qty: '5', order: 'PO-TP-0001' })
    expect(supplyPath({ path: 'buy', status: 'open', q: 'RM0011' })).toBe('/supply?path=buy&status=open&q=RM0011')
    expect(parseRoute('/supply', '?lot=lot-rm0006-001&path=BUY'))
      .toEqual({ kind: 'supply', path: 'buy', status: '', q: '', lot: 'LOT-RM0006-001', osp: '' })
  })
})

describe('Bill of materials: choosing a product', () => {
  it('lights its menu entry, lists the products with their families, and a family searches that family', async () => {
    const fetch = openApp('/bom')
    expect(await screen.findByRole('heading', { level: 1, name: 'Bill of materials' })).toBeInTheDocument()
    const menu = within(screen.getByRole('navigation', { name: 'Main menu' }))
    expect(menu.getByRole('link', { name: 'Bill of materials' })).toHaveAttribute('aria-current', 'page')

    const list = await screen.findByRole('list', { name: 'Products' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(6)
    expect(document.querySelector('[data-bom-choose]')).toHaveTextContent('Choose a product')
    // the notice carries the reply's own note
    const notice = screen.getByRole('note', { name: 'Simulated / synthetic demo data' })
    expect(notice).toHaveTextContent(BOM_PRODUCTS.note)
    // FG00849 has a proposed change waiting
    expect(within(list).getByRole('link', { name: /FG00849/ })).toHaveTextContent('Change waiting for approval')

    const families = within(screen.getByRole('group', { name: 'Families' }))
    fireEvent.click(families.getByRole('button', { name: /Trochoid pump/ }))
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Products' })).getAllByRole('listitem')).toHaveLength(2))
    expect(gets(fetch)).toContain('/api/bom/products?q=Trochoid+pump')
    expect(families.getByRole('button', { name: /Trochoid pump/ })).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(within(screen.getByRole('list', { name: 'Products' })).getByRole('link', { name: /FG00849/ }))
    expect(where()).toBe('/bom?product=FG00849')
    await screen.findByRole('table', { name: 'Design BOM tree' })
  })

  it('the date and quantity go into the address with Show, and an order number replaces them', async () => {
    const fetch = await openFg00849()
    const form = within(screen.getByRole('form', { name: 'BOM settings' }))
    fireEvent.change(form.getByLabelText('Date'), { target: { value: '2026-12-15' } })
    fireEvent.change(form.getByLabelText('Quantity'), { target: { value: '10' } })
    fireEvent.click(form.getByRole('button', { name: 'Show' }))
    expect(where()).toBe('/bom?product=FG00849&date=2026-12-15&qty=10')
    await waitFor(() => expect(gets(fetch)).toContain('/api/bom?product=FG00849&date=2026-12-15&qty=10'))

    fireEvent.change(form.getByLabelText('Order number'), { target: { value: 'po-tp-0001' } })
    expect(form.getByLabelText('Date')).toBeDisabled()
    fireEvent.click(form.getByRole('button', { name: 'Show' }))
    expect(where()).toBe('/bom?product=FG00849&order=PO-TP-0001')
    await screen.findByRole('table', { name: 'Frozen requirement lines' })
    expect(gets(fetch)).toContain('/api/bom?order=PO-TP-0001')
  })
})

describe('Bill of materials: one product', () => {
  it('shows the synthetic notice and THE THREE COUNTS apart, with their definitions', async () => {
    await openFg00849()
    expect(screen.getByRole('note', { name: 'Simulated / synthetic demo data' })).toHaveTextContent(BOM.note)
    expect(document.querySelector('[data-bom-product="FG00849"]')).toHaveTextContent('FG00849 · Trochoid pump PR-123-2C 7.5kW')

    // three separate cards, in this order
    const cards = [...document.querySelectorAll('[data-three-counts] > [data-count]')].map((c) => c.getAttribute('data-count'))
    expect(cards).toEqual(['bom_structures', 'stage_views', 'instances'])

    // 1. BOM structures: 12 = 4 EBOM + 8 MBOM; 10 approved, 2 proposed; by level
    const s = countCard('bom_structures')
    expect(within(s).getByRole('heading', { name: '1. BOM structures' })).toBeInTheDocument()
    expect(s.querySelector('[data-count-total]')).toHaveTextContent('12')
    expect(s).toHaveTextContent('4 design (EBOM) · 8 manufacturing (MBOM)')
    expect(s).toHaveTextContent('10 approved · 2 proposed')
    expect(cellsOf(within(s).getByRole('table', { name: 'BOM structures by level' }))[0]).toEqual(['Finished product', '1', '3', '3', '4', '2'])
    expect(s).toHaveTextContent(BOM.counts!.bom_structures.note)

    // 2. the six stage views with has data and rows
    const v = countCard('stage_views')
    expect(within(v).getByRole('heading', { name: '2. Stage views' })).toBeInTheDocument()
    const views = within(within(v).getByRole('list', { name: 'Stage views' })).getAllByRole('listitem')
    expect(views.map((li) => li.getAttribute('data-stage-view'))).toEqual(
      ['design_bom', 'raw_material_requirements', 'sourcing_requirements', 'manufacturing_bom', 'production_order_bom', 'as_built_bom'])
    expect(views[0]).toHaveTextContent('Design BOMDefined12 rows')
    expect(views[2]).toHaveTextContent('Sourcing requirementsCalculated14 rows')
    expect(views[5]).toHaveTextContent('As-built BOMRecorded4 rows')
    expect(v).toHaveTextContent(BOM.definitions.stage_views)

    // 3. the instances
    const i = countCard('instances')
    expect(within(i).getByRole('heading', { name: '3. Instances' })).toBeInTheDocument()
    expect(i.querySelector('[data-instance="production_orders"]')).toHaveTextContent('3')
    expect(i.querySelector('[data-instance="requirement_lines"]')).toHaveTextContent('7')
    expect(i.querySelector('[data-instance="serials"]')).toHaveTextContent('3')
    expect(i.querySelector('[data-instance="as_built_lines"]')).toHaveTextContent('4')
    expect(i).toHaveTextContent('Serials: 2 Released · 1 Scrapped')

    // the counts do not mix: the stage-view rows are not in the structures card, the orders not in the views card
    expect(s).not.toHaveTextContent('rows')
    expect(v).not.toHaveTextContent('Serials')
    expect(document.querySelector('[data-definitions]')).toHaveTextContent(BOM.definitions.gross_qty)
  })

  it('a stage view is a link to its section', async () => {
    await openFg00849()
    const v = within(countCard('stage_views'))
    const link = v.getByRole('link', { name: /Sourcing requirements/ })
    expect(link).toHaveAttribute('href', '#bom-sourcing_requirements')
    fireEvent.click(link)
    expect(document.activeElement).toBe(document.getElementById('bom-sourcing_requirements'))
    expect(screen.getByRole('heading', { level: 2, name: 'Sourcing requirements' })).toBeInTheDocument()
  })

  it('the design and manufacturing trees open and close; the MBOM has scrap, gross, supply policy and cost', async () => {
    await openFg00849()
    const design = screen.getByRole('table', { name: 'Design BOM tree' })
    expect(within(design).getAllByRole('row')).toHaveLength(1 + 13)
    fireEvent.click(within(design).getByRole('button', { name: 'Collapse SA-TPH-123L' }))
    expect(within(design).getAllByRole('row')).toHaveLength(1 + 6)

    const mbom = screen.getByRole('table', { name: 'Manufacturing BOM tree' })
    expect(mbom.querySelector('[data-node="FG00849>SA-TPH-123L>MC-TPCS-RM0011>RM0011"]')).toBeNull()
    fireEvent.click(within(mbom).getByRole('button', { name: 'Expand MC-TPCS-RM0011' }))
    const raw = mbom.querySelector('[data-node="FG00849>SA-TPH-123L>MC-TPCS-RM0011>RM0011"]') as HTMLElement
    expect(raw).toHaveTextContent('Raw stock of Casing')
    expect(raw).toHaveTextContent('3 %')
    expect(raw).toHaveTextContent('1.03')
    expect(raw).toHaveTextContent('Buy + outside process')
    expect(raw).toHaveTextContent('INR 411')
    fireEvent.click(screen.getAllByRole('button', { name: 'Expand all' })[1])
    expect(mbom.querySelector('[data-node="FG00849>SA-TPH-123L>MC-TPSH-RM0014>RM0014"]')).toHaveTextContent('Buy, direct to subcontractor')
  })

  it('the EBOM -> MBOM map: same item or manufacturing only', async () => {
    await openFg00849()
    const group = screen.getByRole('group', { name: 'Show map lines' })
    fireEvent.click(within(group).getByRole('button', { name: /Manufacturing only/ }))
    const map = screen.getByRole('table', { name: 'EBOM to MBOM map' })
    const rows = within(map).getAllByRole('row').slice(1)
    expect(rows.length).toBeGreaterThan(0)
    rows.forEach((r) => expect(r).toHaveAttribute('data-relation', 'Manufacturing only'))
    expect(map).toHaveTextContent('PP-CTN-L')
  })

  it('raw-material requirements are calculated, with whole pieces', async () => {
    await openFg00849()
    const raw = document.querySelector('[data-raw-item="RM0011"]') as HTMLElement
    expect([...raw.querySelectorAll('td')].map((td) => td.textContent)).toEqual(
      ['RM0011', 'Casing FC200 type 11', 'Casing FC200', '1.03 EA', '2', 'Buy + outside process', 'MC-TPCS-RM0011'])
  })

  it('sourcing requirements are grouped by the three supply paths', async () => {
    await openFg00849()
    const groups = [...document.querySelectorAll('[data-sourcing-path]')]
    expect(groups.map((g) => g.getAttribute('data-sourcing-path'))).toEqual(['buy', 'outside_process', 'direct'])
    expect(groups.map((g) => g.querySelector('h3')?.textContent)).toEqual(
      ['Buy completed part', 'Our material for outside processing', 'Direct delivery to subcontractor'])
    expect(document.querySelector('[data-sourcing-totals]')).toHaveTextContent('14 bought items')

    const osp = groups[1] as HTMLElement
    expect(osp).toHaveTextContent('1 items')
    const casing = osp.querySelector('[data-sourcing-item="RM0011"]') as HTMLElement
    expect(casing).toHaveTextContent('Synthetic Supplier 01 - castings and blanks')
    expect(casing).toHaveTextContent('Synthetic Heat Treater 01 - stress relief')
    expect(casing).toHaveTextContent('Stress relieving')
    expect(casing).toHaveTextContent('30 + 8 = 38 days')
    const shaft = (groups[2] as HTMLElement).querySelector('[data-sourcing-item="RM0014"]') as HTMLElement
    expect(shaft).toHaveTextContent('Annealing')
    expect(shaft).toHaveTextContent('15 + 9 = 24 days')
    expect(within(groups[0] as HTMLElement).getByRole('table', { name: 'Sourcing: Buy completed part' })).toBeInTheDocument()
    expect((groups[0] as HTMLElement).querySelector('[data-sourcing-item="RM0011"]')).toBeNull()
  })

  it('a proposed revision shows as not used - waiting for approval', async () => {
    await openFg00849()
    expect(document.querySelector('[data-revision-summary]')).toHaveTextContent('12 revisions · 10 approved · 2 proposed (not used)')
    const proposed = document.querySelector('[data-revision="MBOM-FG00849-C"]') as HTMLElement
    expect(proposed).toHaveAttribute('data-used', 'no')
    expect(proposed).toHaveTextContent('Not used - waiting for approval')
    expect(document.querySelector('[data-revision="EBOM-FG00849-C"]')).toHaveTextContent('Not used - waiting for approval')
    expect(document.querySelector('[data-revision="MBOM-FG00849-A"]')).toHaveTextContent('Used')
    expect(document.querySelector('[data-revision="MBOM-FG00849-A"]')).not.toHaveTextContent('Not used')
    expect(document.querySelector('[data-revision="MBOM-FG00849-B"]')).toHaveTextContent('Not used on this date')

    const changes = await screen.findByRole('list', { name: 'Engineering changes' })
    expect(within(changes).getAllByRole('listitem').map((li) => li.getAttribute('data-change'))).toEqual(['ECN-0001', 'ECN-0002', 'ECN-0003'])
    expect(changes.querySelector('[data-change="ECN-0003"]')).toHaveTextContent('Proposed - waiting for approval, not used')
  })

  it('the checks: OK, failed and not checked', async () => {
    const failing = {
      ...BOM,
      checks: BOM.checks.map((c, n) => (n === 1 ? { ...c, ok: false, problems: 2 } : n === 2 ? { ...c, ok: null } : c)),
    }
    openApp('/bom?product=FG00849', { ...REPLIES, '/api/bom?product=FG00849': { body: failing } })
    const list = await screen.findByRole('list', { name: 'BOM checks' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(9)
    expect(document.querySelector('[data-check-summary]')).toHaveTextContent('7 OK · 1 failed · 1 not checked')
    expect(list.querySelector('[data-check="units"]')).toHaveAttribute('data-check-state', 'failed')
    expect(list.querySelector('[data-check="units"]')).toHaveTextContent('Failed')
    expect(list.querySelector('[data-check="gross_formula"]')).toHaveTextContent('Not checked')
    expect(list.querySelector('[data-check="approved_only"]')).toHaveTextContent('OK')
  })

  it('the explosion with unit factor and scrap, per line and per component', async () => {
    await openFg00849()
    const lines = screen.getByRole('table', { name: 'Explosion lines' })
    const heads = within(lines).getAllByRole('columnheader').map((h) => h.textContent)
    expect(heads).toEqual(expect.arrayContaining(['Unit factor', 'Scrap', 'Gross per', 'Net', 'Scrap qty', 'Gross']))
    expect(within(lines).getAllByRole('row')).toHaveLength(1 + 12) // bounded: the first 12 of 19
    fireEvent.click(within(document.getElementById('bom-explosion')!).getByRole('button', { name: 'Show all 19' }))
    expect(within(lines).getAllByRole('row')).toHaveLength(1 + 19)
    expect(document.querySelector('[data-tile="Material cost"]')).toHaveTextContent('INR 30,626.38')

    fireEvent.click(screen.getByRole('button', { name: 'Per component' }))
    expect(screen.getByRole('table', { name: 'Explosion per component' })).toBeInTheDocument()
  })

  it('an order: its frozen lines against the explosion, and links to the Production page tabs', async () => {
    openApp('/bom?order=PO-TP-0001')
    const frozen = await screen.findByRole('table', { name: 'Frozen requirement lines' })
    expect(within(frozen).getAllByRole('row')).toHaveLength(1 + 7)
    expect(document.querySelector('[data-bom-order="PO-TP-0001"]')).toHaveTextContent('MBOM-FG00849-A (rev A), 10 planned on 2024-05-10')
    expect(screen.getByRole('link', { name: 'Open order PO-TP-0001 on the Production page' }))
      .toHaveAttribute('href', '/production?tab=orders&order=PO-TP-0001')
    expect(screen.getByRole('link', { name: 'Open the serials of FG00849 on the Production page' }))
      .toHaveAttribute('href', '/production?tab=serials&product=FG00849')
    expect(screen.getByRole('list', { name: 'BOM checks' }).querySelector('[data-check="order_frozen"]')).toHaveAttribute('data-check-state', 'ok')
  })
})

describe('Bill of materials: not ready and errors', () => {
  it('before the BOM demo is generated: its text, the command and the missing tables', async () => {
    openApp('/bom?product=FG00849', { ...REPLIES, '/api/bom?product=FG00849': { body: BOM_NOT_READY } })
    const card = await screen.findByRole('heading', { name: 'The BOM demo is not generated yet' })
    const box = card.closest('[data-demo-not-ready]') as HTMLElement
    expect(box).toHaveTextContent(BOM_NOT_READY.not_ready!.text)
    expect(box.querySelector('[data-command]')).toHaveTextContent('python ml/bom_demo.py')
    expect(box).toHaveTextContent('Missing tables: sim_product_variants')
    expect(screen.getByRole('note', { name: 'Simulated / synthetic demo data' })).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Design BOM tree' })).not.toBeInTheDocument()
  })

  it('MySQL down (503) says so, with Try again; an unknown product (404) too', async () => {
    let down = true
    const text = "The bill-of-materials data (MySQL) can't be read right now - please try again in a minute."
    openApp('/bom?product=FG00849', {
      ...REPLIES,
      '/api/bom?product=FG00849': () => (down ? { status: 503, body: { detail: text, error: text } } : { body: BOM }),
      '/api/bom?product=FG99999': { status: 404, body: { detail: 'Product FG99999 is not in the BOM demo.' } },
    })
    expect(await screen.findByRole('alert')).toHaveTextContent(text)
    down = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await screen.findByRole('table', { name: 'Design BOM tree' })

    window.history.pushState(null, '', '/bom?product=FG99999')
    window.dispatchEvent(new PopStateEvent('popstate'))
    expect(await screen.findByText('Product FG99999 is not in the BOM demo.')).toBeInTheDocument()
  })
})
