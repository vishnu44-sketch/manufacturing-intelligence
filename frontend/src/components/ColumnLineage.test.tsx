// 21-Dec: the end-to-end column lineage (the Lineage section's "Columns" view of the Data Catalog page): the pure
// helpers (layer columns, shown rows, lines, a column's path, the curve) and the view on the page (cards in layer
// order, failed columns red with their rule code and icon, the others blue, hover lights a path, a header click
// centres, a red column opens its rule, the rule drawer's "Show end-to-end lineage", not connected / error states and
// the wording rule). jsdom has no layout: the line geometry is tested in the helpers; the view gets zero sizes.
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { charts } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import { CATALOG_REPLIES, COLUMN_LINEAGE, columnLineageUrl, fqn } from '../test/catalogReplies'
import type { ColumnLineageNode } from '../catalogTypes'
import CatalogPage from './CatalogPage'
import {
  ROW_LIMIT, boxIn, colKey, curve, headKey, layerColumns, outOfSight, pathOf, shownColumns, wireLit, wiresOf,
} from './columnLineageData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

afterEach(() => { charts.length = 0 })

const BANNED = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data|real source data)\b/i
function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title], [placeholder]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${el.getAttribute('placeholder') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}

const FILE = 'consumer_goods_files.sales_2026.xlsx'
const PAGE = 'powerbi_pbit_consumer_goods.Sales Overview'
const all = (lineage = COLUMN_LINEAGE) => (f: string) => new Set(lineage.nodes.find((n) => n.fqn === f)?.columns.map((c) => c.name) ?? [])

describe('Column lineage: the helpers', () => {
  it('lays the items out in layer columns, a pipeline between its neighbours, the centre first', () => {
    const columns = layerColumns(COLUMN_LINEAGE)
    expect(columns.map((c) => c.name)).toEqual(['Files', 'Bronze', 'Pipelines', 'Silver', 'Gold', 'Power BI'])
    expect(columns.map((c) => c.nodes.map((n) => n.name))).toEqual([
      ['sales_2026.xlsx'], ['BRZ_SALES'], ['consumer_goods_pipeline'], ['SLV_SALES_CLEAN'], ['FCT_SALES'], ['Sales Overview']])
    const twoGold = { ...COLUMN_LINEAGE, nodes: [...COLUMN_LINEAGE.nodes, { ...COLUMN_LINEAGE.nodes[1], id: 'x', fqn: fqn('A_FIRST'), name: 'A_FIRST', failed: false }] }
    expect(layerColumns(twoGold).find((c) => c.name === 'Gold')!.nodes.map((n) => n.name)).toEqual(['FCT_SALES', 'A_FIRST'])
  })

  it('shows the failed, affected and linked columns first when a card has many, all when open', () => {
    const many: ColumnLineageNode = {
      ...COLUMN_LINEAGE.nodes[1],
      columns: Array.from({ length: 20 }, (_, i) => ({ name: `C${i}`, data_type: 'number', failed: i === 18, affected: false, rules: [] })),
    }
    const shown = shownColumns(many, new Set(['C19']), false)
    expect(shown).toHaveLength(ROW_LIMIT)
    expect(shown.map((c) => c.name)).toEqual(expect.arrayContaining(['C18', 'C19', 'C0']))
    expect(shown.map((c) => c.name).indexOf('C18')).toBeGreaterThan(shown.map((c) => c.name).indexOf('C0')) // the table's order
    expect(shownColumns(many, undefined, true)).toHaveLength(20)
    expect(shownColumns(COLUMN_LINEAGE.nodes[1], undefined, false)).toHaveLength(3)
  })

  it('draws a line per column link, red from a failed column, card to card where there are no column links', () => {
    const wires = wiresOf(COLUMN_LINEAGE, all())
    expect(wires).toHaveLength(11 + 2) // 11 column links + the pipeline's 2 item links
    const failed = wires.filter((w) => w.failed)
    expect(failed.map((w) => w.id)).toEqual([`${colKey(fqn('FCT_SALES'), 'QUANTITY')}>${colKey(PAGE, 'Total Quantity')}`])
    const inferred = wires.filter((w) => w.inferred)
    expect(inferred.map((w) => w.id)).toEqual([`${colKey(fqn('SLV_SALES_CLEAN'), 'REGION')}>${colKey(fqn('FCT_SALES'), 'REGION')}`])
    const pipe = wires.filter((w) => !w.pairs.length)
    expect(pipe.map((w) => w.from)).toEqual([headKey(fqn('BRZ_SALES')), headKey('airflow_consumer_goods.consumer_goods_pipeline')])
  })

  it('a hidden column draws its line from / to its card header', () => {
    const wires = wiresOf(COLUMN_LINEAGE, (f) => (f === fqn('BRZ_SALES') ? new Set<string>() : all()(f)))
    const intoBrz = wires.filter((w) => w.to === headKey(fqn('BRZ_SALES')))
    expect(intoBrz.map((w) => w.from)).toEqual([colKey(FILE, 'Order'), colKey(FILE, 'Qty'), colKey(FILE, 'Region')])
    const outOfBrz = wires.filter((w) => w.from === headKey(fqn('BRZ_SALES')) && w.pairs.length)
    expect(outOfBrz.map((w) => w.to)).toEqual(['ORDER_ID', 'QUANTITY', 'REGION'].map((c) => colKey(fqn('SLV_SALES_CLEAN'), c)))
  })

  it('finds a column\'s whole path upstream and downstream', () => {
    const path = pathOf(COLUMN_LINEAGE, colKey(fqn('FCT_SALES'), 'QUANTITY'))
    expect([...path].sort()).toEqual([
      colKey(FILE, 'Qty'), colKey(fqn('BRZ_SALES'), 'QTY'), colKey(fqn('SLV_SALES_CLEAN'), 'QUANTITY'),
      colKey(fqn('FCT_SALES'), 'QUANTITY'), colKey(PAGE, 'Total Quantity')].sort())
    const wires = wiresOf(COLUMN_LINEAGE, all())
    expect(wires.filter((w) => wireLit(w, path))).toHaveLength(4)
  })

  it('a hidden column shares its header line; a line is dashed only when all its links were matched by name', () => {
    const wires = wiresOf(COLUMN_LINEAGE, (f) => (f === fqn('FCT_SALES') ? new Set<string>() : all()(f)))
    const toHead = wires.filter((w) => w.to === headKey(fqn('FCT_SALES')))
    expect(toHead.map((w) => [w.from, w.inferred])).toEqual([
      [colKey(fqn('SLV_SALES_CLEAN'), 'ORDER_ID'), false], [colKey(fqn('SLV_SALES_CLEAN'), 'QUANTITY'), false], [colKey(fqn('SLV_SALES_CLEAN'), 'REGION'), true]])
    expect(outOfSight({ left: 0, right: 10, top: 400, bottom: 420 }, { left: 0, right: 10, top: 0, bottom: 340 })).toBe(true)
    expect(outOfSight({ left: 0, right: 10, top: 100, bottom: 120 }, { left: 0, right: 10, top: 0, bottom: 340 })).toBe(false)
    expect(outOfSight({ left: 0, right: 0, top: 0, bottom: 0 }, { left: 0, right: 0, top: 0, bottom: 0 })).toBe(false) // no layout
  })

  it('curves a line from the right middle of one box to the left middle of the next', () => {
    expect(curve({ left: 0, right: 100, top: 0, bottom: 20 }, { left: 200, right: 300, top: 40, bottom: 60 }))
      .toBe('M 100 10 C 150 10, 150 50, 200 50')
    expect(curve({ left: 0, right: 0, top: 0, bottom: 0 }, { left: 0, right: 0, top: 0, bottom: 0 })).toBe('M 0 0 C 32 0, -32 0, 0 0')
    expect(boxIn({ left: 110, right: 150, top: 220, bottom: 240 }, { left: 100, top: 200 })).toEqual({ left: 10, right: 50, top: 20, bottom: 40 })
  })
})

function openPage(replies: Replies = CATALOG_REPLIES) {
  const fetch = fakeFetch(replies)
  renderAt('/catalog', <CatalogPage />)
  return fetch
}

/** The page with the Lineage section switched to Columns. */
async function openColumns(replies: Replies = CATALOG_REPLIES) {
  const fetch = openPage(replies)
  const lineage = await screen.findByRole('region', { name: 'Lineage' })
  const tables = within(lineage).getByRole('button', { name: 'Tables' })
  await waitFor(() => expect(tables).toHaveAttribute('aria-pressed', 'true'))
  fireEvent.click(within(lineage).getByRole('button', { name: 'Columns' }))
  return { fetch, lineage }
}

const card = (name: string) => document.querySelector<HTMLElement>(`[data-lineage-card="${name}"]`)!
const row = (cardName: string, column: string) => card(cardName).querySelector<HTMLElement>(`[data-column="${column}"]`)!

describe('Column lineage on the Data Catalog page', () => {
  it('switches to Columns and shows every item in layer order with its columns', async () => {
    const { fetch, lineage } = await openColumns()
    await waitFor(() => expect(lineage.querySelectorAll('[data-lineage-card]')).toHaveLength(6))
    expect(callsTo(fetch, columnLineageUrl(fqn('SLV_SALES_CLEAN')), 'GET')).toHaveLength(1)
    expect([...lineage.querySelectorAll('[data-layer-column]')].map((c) => c.getAttribute('data-layer-column')))
      .toEqual(['Files', 'Bronze', 'Pipelines', 'Silver', 'Gold', 'Power BI'])
    expect([...lineage.querySelectorAll('[data-lineage-card]')].map((c) => c.getAttribute('data-lineage-card')))
      .toEqual(['sales_2026.xlsx', 'BRZ_SALES', 'consumer_goods_pipeline', 'SLV_SALES_CLEAN', 'FCT_SALES', 'Sales Overview'])
    expect(card('SLV_SALES_CLEAN')).toHaveAttribute('data-center', 'true')
    expect(within(card('BRZ_SALES')).getAllByRole('listitem')).toHaveLength(4)
    expect(card('BRZ_SALES')).toHaveTextContent('timestamp')                                 // the data type
    expect(within(lineage).getByRole('button', { name: 'Columns' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(lineage).getByRole('list', { name: 'Legend' })).toHaveTextContent('Data from a failed column')
    // zero sizes in jsdom: every line still has a curve, and the failed one is red
    const paths = lineage.querySelectorAll('svg[data-lineage-lines] path[data-wire]')
    expect(paths).toHaveLength(13)
    expect(lineage.querySelectorAll('path[data-wire][data-failed="true"]')).toHaveLength(1)
    expect(lineage.querySelector('path[data-failed="true"]')).toHaveClass('stroke-destructive')
    expect(lineage.querySelector('path[data-failed="true"]')).not.toHaveAttribute('stroke-dasharray')
    // a link matched by column name is dashed, an item link without columns dotted
    const dashed = lineage.querySelectorAll('path[data-inferred="true"]')
    expect(dashed).toHaveLength(1)
    expect(dashed[0]).toHaveAttribute('stroke-dasharray', '7 5')
    expect(dashed[0]).toHaveClass('stroke-primary')
    expect(lineage.querySelectorAll('path[data-item-link="true"]')).toHaveLength(2)
    expect(within(lineage).getByRole('list', { name: 'Legend' })).toHaveTextContent('Dashed = matched by column name')
    expect(within(lineage).getByRole('list', { name: 'Notes' })).toHaveTextContent('1 column link was matched by column name')
    // the page gets data from a failed table: a red edge on its header, its columns stay blue
    expect(card('Sales Overview')).toHaveAttribute('data-affected', 'true')
    expect(card('Sales Overview').querySelector('[data-card-head]')).toHaveClass('border-l-4')
    expect(card('Sales Overview').querySelectorAll('[data-column][data-failed="true"]')).toHaveLength(0)
    expect(card('BRZ_SALES')).not.toHaveAttribute('data-affected')
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('marks the failed column red with its rule code and an icon, the others blue', async () => {
    const { lineage } = await openColumns()
    await waitFor(() => expect(card('FCT_SALES')).toBeTruthy())
    const failed = row('FCT_SALES', 'QUANTITY')
    expect(failed).toHaveAttribute('data-failed', 'true')
    expect(failed.querySelector('[data-rule-badge="R003"]')).toHaveTextContent('R003')
    expect(failed.querySelector('svg')).not.toBeNull()
    const button = within(failed).getByRole('button')
    expect(button.getAttribute('aria-label')).toMatch(/QUANTITY, number, failed rule R003 quantity between/)
    expect(button).toHaveClass('text-destructive')
    const fine = row('FCT_SALES', 'REGION')
    expect(fine).toHaveAttribute('data-failed', 'false')
    expect(fine.querySelector('[data-rule-badge]')).toBeNull()
    expect(within(fine).getByRole('button')).toHaveClass('text-primary')
    expect(lineage.querySelectorAll('[data-column][data-failed="true"]')).toHaveLength(1)
    const affected = row('Sales Overview', 'Total Quantity')
    expect(affected).toHaveAttribute('data-affected', 'true')
    expect(within(affected).getByRole('button').getAttribute('aria-label')).toMatch(/gets data from a failed column/)
    // the table rule: a red header with its code
    expect(card('FCT_SALES')).toHaveAttribute('data-failed', 'true')
    expect(card('FCT_SALES').querySelector('[data-card-head]')).toHaveClass('bg-danger-soft')
    expect(within(card('FCT_SALES')).getByRole('button', { name: /^Rule R005: row count between - failed/ })).toBeInTheDocument()
    expect(card('BRZ_SALES')).toHaveAttribute('data-failed', 'false')
    expect(lineage.querySelector('[data-column-lineage-summary]')).toHaveTextContent('1 failed column')
  })

  it('hovering a column lights its whole path and dims the rest', async () => {
    const { lineage } = await openColumns()
    await waitFor(() => expect(card('FCT_SALES')).toBeTruthy())
    fireEvent.mouseEnter(within(row('FCT_SALES', 'QUANTITY')).getByRole('button'))
    expect(row('SLV_SALES_CLEAN', 'QUANTITY')).toHaveAttribute('data-lit', 'on')
    expect(row('BRZ_SALES', 'QTY')).toHaveAttribute('data-lit', 'on')
    expect(row('sales_2026.xlsx', 'Qty')).toHaveAttribute('data-lit', 'on')
    expect(row('Sales Overview', 'Total Quantity')).toHaveAttribute('data-lit', 'on')
    expect(row('FCT_SALES', 'REGION')).toHaveAttribute('data-lit', 'dim')
    expect(lineage.querySelectorAll('path[data-lit="on"]')).toHaveLength(4)
    fireEvent.mouseLeave(within(row('FCT_SALES', 'QUANTITY')).getByRole('button'))
    expect(row('FCT_SALES', 'REGION')).not.toHaveAttribute('data-lit')
    // a click on a blue column keeps its path lit
    fireEvent.click(within(row('BRZ_SALES', 'REGION')).getByRole('button'))
    expect(within(row('BRZ_SALES', 'REGION')).getByRole('button')).toHaveAttribute('aria-pressed', 'true')
    expect(row('FCT_SALES', 'REGION')).toHaveAttribute('data-lit', 'on')
  })

  it('a click on a card name centres the lineage on it; a pipeline cannot be centred', async () => {
    const { fetch, lineage } = await openColumns()
    fireEvent.click(await within(lineage).findByRole('button', { name: 'Centre the lineage on FCT_SALES' }))
    await waitFor(() => expect(callsTo(fetch, columnLineageUrl(fqn('FCT_SALES')), 'GET')).toHaveLength(1))
    await waitFor(() => expect(card('FCT_SALES')).toHaveAttribute('data-center', 'true'))
    expect(within(lineage).getByRole('button', { name: 'Columns' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(lineage).queryByRole('button', { name: 'Centre the lineage on consumer_goods_pipeline' })).not.toBeInTheDocument()
    expect(within(lineage).queryByRole('button', { name: 'Centre the lineage on FCT_SALES' })).not.toBeInTheDocument()
  })

  it('a click on a red column opens its rule', async () => {
    await openColumns()
    await waitFor(() => expect(card('FCT_SALES')).toBeTruthy())
    fireEvent.click(within(row('FCT_SALES', 'QUANTITY')).getByRole('button'))
    const drawer = await screen.findByRole('dialog')
    expect(await within(drawer).findByRole('heading', { name: 'quantity between' })).toBeInTheDocument()
  })

  it('"Show end-to-end lineage" in a rule drawer shows the columns of the rule\'s table', async () => {
    const fetch = openPage()
    const panel = await screen.findByRole('region', { name: 'Data quality rules' })
    fireEvent.click(await within(panel).findByRole('button', { name: /quantity between/ }))
    const drawer = await screen.findByRole('dialog')
    fireEvent.click(await within(drawer).findByRole('button', { name: 'Show end-to-end lineage' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await waitFor(() => expect(callsTo(fetch, columnLineageUrl(fqn('FCT_SALES')), 'GET')).toHaveLength(1))
    const lineage = screen.getByRole('region', { name: 'Lineage' })
    expect(within(lineage).getByRole('button', { name: 'Columns' })).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(card('FCT_SALES')).toHaveAttribute('data-center', 'true'))
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('back to Tables shows the flow chart again', async () => {
    const { fetch, lineage } = await openColumns()
    await waitFor(() => expect(card('FCT_SALES')).toBeTruthy())
    fireEvent.click(within(lineage).getByRole('button', { name: 'Tables' }))
    await waitFor(() => expect(lineage.querySelector('[data-lineage-chart]')).not.toBeNull())
    expect(lineage.querySelector('[data-column-lineage]')).toBeNull()
    expect(callsTo(fetch, `/api/catalog/lineage/${encodeURIComponent(fqn('SLV_SALES_CLEAN'))}`, 'GET').length).toBeGreaterThan(0)
  })

  it('says "Data unavailable" with the reason when not connected or on an error', async () => {
    const url = columnLineageUrl(fqn('SLV_SALES_CLEAN'))
    const { lineage } = await openColumns({
      ...CATALOG_REPLIES,
      [url]: { body: { connected: false, state: 'not_connected', error: 'The data catalog is not connected yet.', center: null, nodes: [], node_edges: [], column_edges: [] } },
    })
    expect(await within(lineage).findByText('Data unavailable - The data catalog is not connected yet.')).toBeInTheDocument()
    expect(lineage.querySelector('[data-column-lineage-state="not_connected"]')).not.toBeNull()
    expect(lineage.querySelector('[data-lineage-card]')).toBeNull()
  })

  it('shows the server text with Try again when the column lineage cannot be read', async () => {
    const url = columnLineageUrl(fqn('SLV_SALES_CLEAN'))
    let tries = 0
    const { fetch, lineage } = await openColumns({
      ...CATALOG_REPLIES,
      [url]: () => { tries += 1; return tries === 1 ? { status: 503, body: { detail: 'The data catalog cannot be reached right now.' } } : { body: COLUMN_LINEAGE } },
    })
    const alert = await within(lineage).findByRole('alert')
    expect(alert).toHaveTextContent('Data unavailable - The data catalog cannot be reached right now.')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, url, 'GET')).toHaveLength(2))
    await waitFor(() => expect(lineage.querySelectorAll('[data-lineage-card]')).toHaveLength(6))
  })

  it('a card with many columns shows 12 (the failed one kept) and opens to all of them in a scrolling body', async () => {
    const wide = {
      ...COLUMN_LINEAGE,
      nodes: COLUMN_LINEAGE.nodes.map((n) => (n.name !== 'FCT_SALES' ? n : {
        ...n, columns: [...Array.from({ length: 19 }, (_, i) => ({ name: `EXTRA_${i}`, data_type: 'varchar', failed: false, affected: false, rules: [] })), ...n.columns],
      })),
    }
    const { lineage } = await openColumns({ ...CATALOG_REPLIES, [columnLineageUrl(fqn('SLV_SALES_CLEAN'))]: { body: wide } })
    await waitFor(() => expect(card('FCT_SALES')).toBeTruthy())
    const body = () => card('FCT_SALES').querySelector('[data-card-body]')!
    expect(body().querySelectorAll('[data-column]')).toHaveLength(ROW_LIMIT)
    expect(row('FCT_SALES', 'QUANTITY')).toHaveAttribute('data-failed', 'true')        // kept although it is column 21
    expect(body()).not.toHaveClass('overflow-y-auto')
    fireEvent.click(within(card('FCT_SALES')).getByRole('button', { name: 'Show all 22 columns' }))
    expect(body().querySelectorAll('[data-column]')).toHaveLength(22)
    expect(body()).toHaveClass('overflow-y-auto')
    expect(within(card('FCT_SALES')).getByRole('button', { name: 'Show fewer columns' })).toHaveAttribute('aria-expanded', 'true')
    expect(lineage.querySelectorAll('path[data-wire]').length).toBeGreaterThan(0)
  })

  it('an empty reply says so instead of a blank box', async () => {
    const { lineage } = await openColumns({
      ...CATALOG_REPLIES,
      [columnLineageUrl(fqn('SLV_SALES_CLEAN'))]: { body: { ...COLUMN_LINEAGE, nodes: [], node_edges: [], column_edges: [] } },
    })
    expect(await within(lineage).findByText('Data unavailable - the catalog has no column lineage for this table yet.')).toBeInTheDocument()
  })
})
