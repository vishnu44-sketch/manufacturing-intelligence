// 21-Dec: the Data Catalog page (/catalog, every user): the menu entry and the route, the KPI tiles and services, the
// data quality list (status icon + word, All / Failed / Passed, the rule drawer with its history and failed records),
// the tables (search, layer, the table drawer with columns and SQL, "Show its lineage"), the lineage flow chart (its
// columns, a click centres it), the not-connected and error states, the page robot's context and the wording rule.
// ECharts and fetch are fakes (test/catalogReplies.ts); no real server.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { readColours } from '../charts/chartOption'
import { buildLineageOption } from '../charts/lineageOption'
import { parseRoute } from '../router'
import { charts } from '../test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { useFakeReactFlow } from '../test/fakeReactFlow'
import { ASHA, BOSS, renderAt } from '../test/render'
import { forgetModels } from './AskThread'
import {
  BRZ_LINEAGE, CATALOG_REPLIES, FAILED_RULE, LINEAGE, NOT_CONNECTED, OVERVIEW, TABLE_LIST, columnLineageUrl, fqn,
} from '../test/catalogReplies'
import type { CatalogConnectionState } from '../catalogTypes'
import { PageHelpProvider } from '../pageHelp'
import { catalogPart } from './CatalogChats'
import CatalogPage from './CatalogPage'
import PageHelpWidget from './PageHelpWidget'
import { catalogHelpContext, columnLinks, defaultLineageStart, flowLayout, whenText } from './catalogData'

useFakeReactFlow() // 22-Dec: the chat's lineage diagram (React Flow)

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

afterEach(() => {
  charts.length = 0
  vi.useRealTimers()
})

type Option = Record<string, any>

// the UI wording rule: none of these words (or where-data-comes-from labels) anywhere on the page
const BANNED = /\b(demo|simulated|simulation|synthetic|sample data|generated|real data|real source data)\b/i

function pageWords(): string {
  const attrs = [...document.querySelectorAll('[aria-label], [title], [placeholder]')]
    .map((el) => `${el.getAttribute('aria-label') ?? ''} ${el.getAttribute('title') ?? ''} ${el.getAttribute('placeholder') ?? ''}`)
  return `${document.body.textContent ?? ''} ${attrs.join(' ')}`
}

function openPage(replies: Replies = CATALOG_REPLIES) {
  const fetch = fakeFetch(replies)
  renderAt('/catalog', <CatalogPage />)
  return fetch
}

/** The lineage chart (the fake ECharts chart with a graph series of layer heads). */
function lineageChart() {
  return charts.filter((c) => !c.disposed).find((c) => (c.option?.series?.[0]?.data ?? []).some((d: Option) => String(d.id).startsWith('head:')))
}

describe('Data Catalog: the helpers', () => {
  it('starts the lineage at a clean silver table and lays the flow out in layer columns', () => {
    expect(defaultLineageStart(TABLE_LIST)).toBe(fqn('SLV_SALES_CLEAN'))
    expect(defaultLineageStart(TABLE_LIST.filter((t) => t.layer !== 'silver'))).toBe(fqn('BRZ_SALES'))
    expect(defaultLineageStart([])).toBe('')

    const layout = flowLayout(LINEAGE)
    expect(layout.heads.map((h) => h.name)).toEqual(['Files', 'Bronze', 'Silver', 'Gold', 'Power BI'])
    const x = (name: string) => layout.cards.find((c) => c.node.name === name)!.x
    expect(x('sales_2026.xlsx')).toBeLessThan(x('BRZ_SALES'))
    expect(x('BRZ_SALES')).toBeLessThan(x('SLV_SALES_CLEAN'))
    expect(x('SLV_SALES_CLEAN')).toBeLessThan(x('FCT_SALES'))
    expect(x('FCT_SALES')).toBeLessThan(x('Sales Overview'))
    expect(layout.cards.filter((c) => c.center).map((c) => c.node.name)).toEqual(['SLV_SALES_CLEAN'])
    expect(layout.links).toHaveLength(4)
  })

  it('puts a pipeline between its neighbours and names the column links', () => {
    const withPipeline = {
      ...LINEAGE,
      nodes: [...LINEAGE.nodes, { id: 'p', fqn: 'airflow_consumer_goods.load', name: 'load', title: 'load', type: 'pipeline', layer: 'pipeline' as const, service: 'airflow_consumer_goods', centrable: true }],
      edges: [...LINEAGE.edges, { from: fqn('BRZ_SALES'), to: 'airflow_consumer_goods.load', columns: [], pipeline: null },
        { from: 'airflow_consumer_goods.load', to: fqn('FCT_SALES'), columns: [], pipeline: null }],
    }
    const layout = flowLayout(withPipeline)
    expect(layout.cards.find((c) => c.node.name === 'load')!.column).toBe(2)
    expect(columnLinks(LINEAGE, fqn('SLV_SALES_CLEAN')).map((l) => l.text)).toEqual([
      'BRZ_SALES.ORDER_ID → SLV_SALES_CLEAN.ORDER_ID', 'BRZ_SALES.QTY → SLV_SALES_CLEAN.QUANTITY', 'SLV_SALES_CLEAN.QUANTITY → FCT_SALES.QUANTITY'])
  })

  it('draws the centre with a thick border and the layer names on top', () => {
    const option = buildLineageOption(flowLayout(LINEAGE), readColours('light')) as Option
    const data = option.series[0].data as Option[]
    expect(data.filter((d) => String(d.id).startsWith('head:')).map((d) => d.name)).toEqual(['Files', 'Bronze', 'Silver', 'Gold', 'Power BI'])
    expect(data.find((d) => d.id === fqn('SLV_SALES_CLEAN'))!.itemStyle.borderWidth).toBe(3)
    expect(data.find((d) => d.id === fqn('BRZ_SALES'))!.itemStyle.borderWidth).toBe(1.5)
    expect(option.series[0].edgeSymbol).toEqual(['none', 'arrow'])
  })

  it('tells the robot only the names on screen and the KPI lines', () => {
    expect(catalogHelpContext(OVERVIEW, { table: fqn('FCT_SALES'), lineage: fqn('SLV_SALES_CLEAN') })).toEqual({
      title: 'Data Catalog', selection: { table: fqn('FCT_SALES'), lineage: fqn('SLV_SALES_CLEAN') },
      summary: ['Tables: 6', 'Rules passed: 1', 'Rules failed: 1', `Last pipeline run: Successful ${whenText(OVERVIEW.last_run!.at)}`],
    })
    expect(catalogHelpContext(NOT_CONNECTED, {}).summary).toEqual(['The data catalog is not connected yet'])
    expect(whenText(null)).toBe('-')
  })
})

describe('Data Catalog page', () => {
  it('has its own address and menu entry', async () => {
    expect(parseRoute('/catalog')).toEqual({ kind: 'catalog' })
    fakeFetch({ '/api/me': { body: ASHA }, ...CATALOG_REPLIES })
    window.history.pushState(null, '', '/catalog')
    render(<App />)
    const link = await screen.findByRole('link', { name: 'Data Catalog' })
    expect(link).toHaveAttribute('href', '/catalog')
    expect(link).toHaveAttribute('aria-current', 'page')
    await screen.findByRole('region', { name: 'Catalog in numbers' })
    expect(document.title).toMatch(/^Data Catalog/)
  })

  it('shows the KPI tiles and the services', async () => {
    openPage()
    const kpis = await screen.findByRole('region', { name: 'Catalog in numbers' })
    const tile = (name: string) => kpis.querySelector(`[data-kpi="${name}"]`)!
    expect(tile('Tables')).toHaveTextContent('6')
    expect(tile('Tables')).toHaveTextContent('Bronze 1 · Silver 2 · Gold 3')
    expect(tile('Rules passed').querySelector('[data-kpi-value]')).toHaveTextContent('1')
    expect(tile('Rules failed').querySelector('[data-kpi-value]')).toHaveTextContent('1')
    expect(tile('Last pipeline run')).toHaveTextContent('Successful')
    expect(tile('Last pipeline run')).toHaveTextContent('consumer_goods_pipeline')
    const services = screen.getByRole('list', { name: 'Services' })
    expect(within(services).getAllByRole('listitem')).toHaveLength(4)
    expect(services).toHaveTextContent('consumer_goods_files · CustomStorage · 5 files')
  })

  it('lists the rules failed first with a status icon and word, and filters them', async () => {
    const fetch = openPage()
    const panel = await screen.findByRole('region', { name: 'Data quality rules' })
    await waitFor(() => expect(panel.querySelectorAll('[data-rule]')).toHaveLength(3))
    const rows = [...panel.querySelectorAll('[data-rule]')]
    expect(rows.map((r) => r.getAttribute('data-rule'))).toEqual(['quantity_between', 'row_count_check', 'order_id_not_null'])
    const failed = rows[0].querySelector('[data-rule-status="failed"]')!
    expect(failed).toHaveTextContent('Failed')
    expect(failed.querySelector('svg')).not.toBeNull()                                   // an icon AND the word
    expect(rows[0]).toHaveTextContent('FCT_SALES · QUANTITY')
    expect(rows[0]).toHaveTextContent('Found 7 values outside 1..1000.')
    expect(rows[1]).toHaveTextContent('Not run yet')

    fireEvent.click(within(panel).getByRole('button', { name: 'Failed (1)' }))
    await waitFor(() => expect(panel.querySelectorAll('[data-rule]')).toHaveLength(1))
    expect(callsTo(fetch, '/api/catalog/quality?status=failed', 'GET')).toHaveLength(1)
    fireEvent.click(within(panel).getByRole('button', { name: 'Passed (1)' }))
    await waitFor(() => expect(panel.querySelector('[data-rule="order_id_not_null"]')).not.toBeNull())
  })

  it('opens a rule drawer with its history and the failed records', async () => {
    openPage()
    const panel = await screen.findByRole('region', { name: 'Data quality rules' })
    fireEvent.click(await within(panel).findByRole('button', { name: /quantity between/ }))
    const drawer = await screen.findByRole('dialog')
    expect(within(drawer).getByRole('heading', { name: 'quantity between' })).toBeInTheDocument()
    await within(drawer).findByRole('region', { name: 'History' })
    expect(drawer.querySelectorAll('[data-rule-history] li')).toHaveLength(3)
    const records = within(drawer).getByRole('region', { name: 'Failed records' })
    expect(within(records).getAllByRole('row')).toHaveLength(3)                          // the head + 2 records
    expect(records).toHaveTextContent('5000')
    expect(pageWords()).not.toMatch(BANNED)
    fireEvent.click(within(drawer).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('searches the tables, filters a layer and opens a table with its columns and SQL', async () => {
    const fetch = openPage()
    const panel = await screen.findByRole('region', { name: 'Tables' })
    await waitFor(() => expect(panel.querySelectorAll('[data-table]')).toHaveLength(6))
    fireEvent.click(within(panel).getByRole('button', { name: 'Gold' }))
    await waitFor(() => expect(panel.querySelectorAll('[data-table]')).toHaveLength(3))
    fireEvent.click(within(panel).getByRole('button', { name: 'All' }))
    fireEvent.change(within(panel).getByRole('searchbox', { name: 'Search the tables' }), { target: { value: 'quantity' } })
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/tables?q=quantity', 'GET')).toHaveLength(1), { timeout: 2000 })
    await waitFor(() => expect([...panel.querySelectorAll('[data-table]')].map((t) => t.getAttribute('data-table'))).toEqual(['SLV_SALES_CLEAN', 'FCT_SALES']))
    expect(panel.querySelector('[data-table="FCT_SALES"]')).toHaveTextContent('1 rule failed')

    fireEvent.click(panel.querySelector('[data-table="SLV_SALES_CLEAN"]')!)
    const drawer = await screen.findByRole('dialog')
    const columns = await within(drawer).findByRole('region', { name: 'Columns' })
    expect(within(columns).getAllByRole('row')).toHaveLength(4)
    expect(columns).toHaveTextContent('Units sold')
    expect(within(drawer).getByRole('region', { name: 'SQL (DBT)' })).toHaveTextContent('select order_id, quantity, region from brz_sales')
    expect(within(drawer).getByRole('region', { name: 'Data quality rules' })).toHaveTextContent('order id not null')
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('draws the lineage around a silver table, shows its column links and centres on a clicked card', async () => {
    const fetch = openPage()
    const lineage = await screen.findByRole('region', { name: 'Lineage' })
    await waitFor(() => expect(lineageChart()).toBeDefined())
    expect(callsTo(fetch, `/api/catalog/lineage/${encodeURIComponent(fqn('SLV_SALES_CLEAN'))}`, 'GET')).toHaveLength(1)
    const links = within(lineage).getByRole('list', { name: 'Column links' })
    expect(links).toHaveTextContent('BRZ_SALES.QTY → SLV_SALES_CLEAN.QUANTITY')
    expect(lineage.querySelector('[role="img"]')!.getAttribute('aria-label')).toBe('Lineage of SLV_SALES_CLEAN: 5 items, 4 links')

    const chart = lineageChart()!
    const click = chart.on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
    act(() => click({ dataType: 'node', data: { id: fqn('BRZ_SALES') } }))
    await waitFor(() => expect(callsTo(fetch, `/api/catalog/lineage/${encodeURIComponent(fqn('BRZ_SALES'))}`, 'GET')).toHaveLength(1))
    await waitFor(() => expect(within(lineage).getByRole('img')).toHaveAttribute('aria-label', `Lineage of BRZ_SALES: ${BRZ_LINEAGE.nodes.length} items, 3 links`))
    act(() => click({ dataType: 'node', data: { id: 'head:0' } }))                     // a layer name: nothing
    expect(callsTo(fetch, `/api/catalog/lineage/${encodeURIComponent(fqn('SLV_SALES_CLEAN'))}`, 'GET')).toHaveLength(1)
  })

  it('"Show its lineage" in a table drawer shows the column lineage of that table', async () => {
    const fetch = openPage({
      ...CATALOG_REPLIES,
      [`/api/catalog/table/${encodeURIComponent(fqn('BRZ_SALES'))}`]: { body: { connected: true, state: 'connected', error: null, table: {
        fqn: fqn('BRZ_SALES'), name: 'BRZ_SALES', title: 'BRZ_SALES', layer: 'bronze', description: 'Raw sales lines.', service: 'oracle_consumer_goods',
        database: 'default', schema: 'VISHNU_AROHA26', table_type: 'Regular', owners: [], tags: [], columns: [], sql: null, rules: [] } } },
    })
    const panel = await screen.findByRole('region', { name: 'Tables' })
    await waitFor(() => expect(panel.querySelector('[data-table="BRZ_SALES"]')).not.toBeNull())
    fireEvent.click(panel.querySelector('[data-table="BRZ_SALES"]')!)
    const drawer = await screen.findByRole('dialog')
    expect(await within(drawer).findByText('Data unavailable - the catalog keeps no SQL for this table.')).toBeInTheDocument()
    fireEvent.click(within(drawer).getByRole('button', { name: 'Show its lineage' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await waitFor(() => expect(callsTo(fetch, `/api/catalog/column-lineage/${encodeURIComponent(fqn('BRZ_SALES'))}?type=table`, 'GET')).toHaveLength(1))
    const lineage = screen.getByRole('region', { name: 'Lineage' })
    expect(within(lineage).getByRole('button', { name: 'Columns' })).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(lineage.querySelector('[data-lineage-card="BRZ_SALES"]')).toHaveAttribute('data-center', 'true'))
  })

  it('says clearly when the catalog is not connected and reads nothing else', async () => {
    const fetch = openPage({ '/api/catalog/overview': { body: NOT_CONNECTED } })
    const card = await screen.findByRole('heading', { name: 'The data catalog is not connected yet' })
    expect(card.closest('[data-catalog-state]')).toHaveAttribute('data-catalog-state', 'not_connected')
    expect(screen.queryByRole('region', { name: 'Data quality rules' })).not.toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url).sort()).toEqual(['/api/catalog/connection', '/api/catalog/overview'])
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('shows the server text with Try again when the catalog cannot be reached', async () => {
    const fetch = openPage({
      '/api/catalog/overview': () => ({ status: 503, body: { detail: 'The data catalog cannot be reached right now - please try again in a minute.', state: 'unreachable' } }),
    })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('The data catalog cannot be reached right now')
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/overview', 'GET')).toHaveLength(2))
  })

  it('an empty catalog shows "Data unavailable" notes, never blank sections', async () => {
    openPage({
      '/api/catalog/overview': { body: { ...OVERVIEW, tables: { total: 0, bronze: 0, silver: 0, gold: 0, other: 0 }, rules: { total: 0, passed: 0, failed: 0, other: 0 }, last_run: null } },
      '/api/catalog/quality': { body: { connected: true, state: 'connected', error: null, status: 'all', rules: [], counts: null } },
      '/api/catalog/tables': { body: { connected: true, state: 'connected', error: null, q: '', layer: 'all', tables: [], counts: null } },
    })
    expect(await screen.findByText('Data unavailable - the catalog has no data quality rules.')).toBeInTheDocument()
    expect(await screen.findByText('Data unavailable - the catalog has no tables.')).toBeInTheDocument()
    expect(await screen.findByText('Data unavailable - the catalog has no table to start the lineage from.')).toBeInTheDocument()
    expect(screen.getByText('Data unavailable - the catalog has no pipeline run')).toBeInTheDocument()
  })

  it('the robot gets the page as "catalog" with the open table', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA }, ...CATALOG_REPLIES,
      '/api/page-help/start': { body: { greeting: "You're looking at the Data Catalog: its tables, data quality rules and lineage.", suggestions: [] } },
      '/api/page-help/suggest': { body: { suggestions: [] } } })
    window.history.pushState(null, '', '/catalog')
    render(<App />)
    const panel = await screen.findByRole('region', { name: 'Tables' })
    await waitFor(() => expect(panel.querySelector('[data-table="SLV_SALES_CLEAN"]')).not.toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Ask about this page' }))
    await waitFor(() => expect(callsTo(fetch, '/api/page-help/start')).toHaveLength(1))
    const [body] = callsTo(fetch, '/api/page-help/start')
    expect(body.page).toBe('catalog')
    expect(body.context.title).toBe('Data Catalog')
    expect(body.context.selection.lineage).toBe(fqn('SLV_SALES_CLEAN'))
    expect(FAILED_RULE.status).toBe('failed')
  })
})

// 21-Dec: the connection form - admins paste the catalog address and a read-only token on the page
const NONE: CatalogConnectionState = {
  source: 'none', connected: false, can_edit: true, url: null, token_hint: null, updated_at: null, updated_by: null, problem: null,
}
const SAVED: CatalogConnectionState = {
  ...NONE, source: 'page', connected: true, url: 'http://192.168.1.183:8591', token_hint: '••••WXYZ', updated_by: 'boss',
}

describe('Data Catalog: the connection form', () => {
  it('lets an admin test and save the address and token, then reads the catalog', async () => {
    let saved = false
    const fetch = openPage({
      '/api/catalog/overview': () => ({ body: saved ? OVERVIEW : NOT_CONNECTED }),
      '/api/catalog/connection': () => ({ body: saved ? SAVED : NONE }),
      '/api/catalog/connection/test': { body: { ok: true, state: 'connected', message: 'Connected. The catalog has 30 tables.', tables: 30 } },
      '/api/catalog/connection/save': () => { saved = true; return { body: { ok: true, state: 'connected', message: 'Connected.', tables: 30, ...SAVED } } },
      ...Object.fromEntries(Object.entries(CATALOG_REPLIES).filter(([url]) => url !== '/api/catalog/overview')),
    })
    const form = await screen.findByRole('form', { name: 'Catalog connection' })
    const save = within(form).getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    fireEvent.change(within(form).getByLabelText('Catalog address'), { target: { value: 'http://192.168.1.183:8591' } })
    const token = within(form).getByLabelText('Access token')
    expect(token).toHaveAttribute('type', 'password')
    fireEvent.change(token, { target: { value: 'eyJbot-token-WXYZ' } })

    fireEvent.click(within(form).getByRole('button', { name: 'Test connection' }))
    expect(await within(form).findByRole('status')).toHaveTextContent('Connected. The catalog has 30 tables.')
    expect(callsTo(fetch, '/api/catalog/connection/test')).toEqual([{ url: 'http://192.168.1.183:8591', token: 'eyJbot-token-WXYZ' }])
    expect(callsTo(fetch, '/api/catalog/connection/save')).toEqual([])

    fireEvent.click(save)
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/connection/save')).toEqual([{ url: 'http://192.168.1.183:8591', token: 'eyJbot-token-WXYZ' }]))
    expect(await screen.findByRole('region', { name: 'Data quality rules' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Catalog connection' })).toBeInTheDocument()
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('shows why a token does not work and saves nothing', async () => {
    const fetch = openPage({
      '/api/catalog/overview': { body: NOT_CONNECTED },
      '/api/catalog/connection': { body: NONE },
      '/api/catalog/connection/save': { status: 400, body: { detail: 'The catalog refused this access token - copy it again.', state: 'token_refused' } },
    })
    const form = await screen.findByRole('form', { name: 'Catalog connection' })
    fireEvent.change(within(form).getByLabelText('Catalog address'), { target: { value: 'http://192.168.1.183:8591' } })
    fireEvent.change(within(form).getByLabelText('Access token'), { target: { value: 'wrong-token-1234' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }))
    expect(await within(form).findByRole('status')).toHaveTextContent('The catalog refused this access token')
    expect(callsTo(fetch, '/api/catalog/overview', 'GET')).toHaveLength(1)
  })

  it('a saved connection shows only the last 4 characters of the token and can be removed', async () => {
    const fetch = openPage({
      ...CATALOG_REPLIES,
      '/api/catalog/connection': { body: SAVED },
      '/api/catalog/connection/remove': { body: { ...NONE } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Catalog connection' }))
    const form = screen.getByRole('form', { name: 'Catalog connection' })
    expect(within(form).getByLabelText('Catalog address')).toHaveValue('http://192.168.1.183:8591')
    expect(within(form).getByLabelText('Access token')).toHaveValue('')
    expect(within(form).getByLabelText('Access token')).toHaveAttribute('placeholder', expect.stringContaining('••••WXYZ'))
    expect(within(form).getByRole('button', { name: 'Save' })).toBeEnabled()   // a blank token keeps the saved one
    fireEvent.click(within(form).getByRole('button', { name: 'Remove saved connection' }))
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/connection/remove')).toHaveLength(1))
  })

  it('a person who is not an admin is asked to contact one and gets no form', async () => {
    openPage({
      '/api/catalog/overview': { body: NOT_CONNECTED },
      '/api/catalog/connection': { body: { ...NONE, can_edit: false } },
    })
    expect(await screen.findByText('Ask an administrator to connect the catalog.')).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Catalog connection' })).not.toBeInTheDocument()
  })

  it('a connected page offers no connection button to a person who is not an admin', async () => {
    openPage({ ...CATALOG_REPLIES, '/api/catalog/connection': { body: { ...SAVED, can_edit: false, url: null, token_hint: null } } })
    await screen.findByRole('region', { name: 'Data quality rules' })
    expect(screen.queryByRole('button', { name: 'Catalog connection' })).not.toBeInTheDocument()
  })
})

// 21-Dec: the Chat tab - the page assistant drawn full size in the page; its greeting and chips are the AI's
describe('Data Catalog: the Chat tab', () => {
  it('reads ?view=chat from the address', () => {
    expect(parseRoute('/catalog', '?view=chat')).toEqual({ kind: 'catalog', view: 'chat' })
    expect(parseRoute('/catalog')).toEqual({ kind: 'catalog' })
  })

  it('shows the chat full size with the AI greeting and AI chips, no robot button', async () => {
    const fetch = fakeFetch({
      ...CATALOG_REPLIES,
      '/api/page-help/start': { body: { greeting: 'This catalog has 26 tables and 4 failed rules.' } },
      '/api/page-help/suggest': { body: { suggestions: ['Which rules failed and why?', 'Where does FCT_SALES come from?'] } },
    })
    window.sessionStorage.clear()
    renderAt('/catalog?view=chat', (
      <PageHelpProvider user="asha">
        <CatalogPage view="chat" />
        <PageHelpWidget me={ASHA} title="Data Catalog" />
      </PageHelpProvider>
    ))
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    expect(chatArea.closest('[data-catalog-chat]')).not.toBeNull()
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables and 4 failed rules.'), { timeout: 5000 })
    expect(await within(chatArea).findByRole('button', { name: 'Which rules failed and why?' }, { timeout: 5000 })).toBeInTheDocument()
    expect(within(chatArea).getByRole('textbox', { name: 'Your question about this page' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ask about this page' })).not.toBeInTheDocument()
    expect(within(chatArea).queryByRole('button', { name: 'Close' })).not.toBeInTheDocument()
    expect(callsTo(fetch, '/api/page-help/start')[0]).toMatchObject({ page: 'catalog' })
    expect(screen.queryByRole('region', { name: 'Data quality rules' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Chat/ })).toHaveAttribute('aria-pressed', 'true')
    expect(pageWords()).not.toMatch(BANNED)
  })

  it('the Overview tab brings back the floating robot button', async () => {
    fakeFetch(CATALOG_REPLIES)
    renderAt('/catalog', (
      <PageHelpProvider user="asha">
        <CatalogPage />
        <PageHelpWidget me={ASHA} title="Data Catalog" />
      </PageHelpProvider>
    ))
    await screen.findByRole('region', { name: 'Data quality rules' })
    expect(screen.getByRole('button', { name: 'Ask about this page' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Chat' })).not.toBeInTheDocument()
  })
})

// 21-Dec: the Chat tab's "Chats" list - New chat, saved chats (open, delete) and saving after an answer
describe('Data Catalog: saved chats', () => {
  const SAVED_CHAT = {
    id: 7, title: 'Which rules failed and why?', updated_at: '2026-12-21T10:00:00Z', questions: 1,
    messages: [
      { role: 'assistant', kind: 'greeting', text: 'You are looking at the Data Catalog.' },
      { role: 'user', kind: 'question', text: 'Which rules failed and why?' },
      { role: 'assistant', kind: 'answer', text: '4 rules have problems:\n- R002 - SLV_SALES_ORDERS: 1 order shipped early (failure)' },
    ],
    suggestions: ['What does R002 check?'],
  }

  function chatPage(replies: Replies) {
    const fetch = fakeFetch({
      ...CATALOG_REPLIES,
      '/api/page-help/start': { body: { greeting: 'This catalog has 26 tables.', suggestions: [] } },
      '/api/page-help/suggest': { body: { suggestions: ['Which rules failed and why?'] } },
      ...replies,
    })
    renderAt('/catalog?view=chat', (
      <PageHelpProvider user="asha">
        <CatalogPage view="chat" />
        <PageHelpWidget me={ASHA} title="Data Catalog" />
      </PageHelpProvider>
    ))
    return fetch
  }

  it('keeps only the Data Catalog part of the conversation, without error lines', () => {
    const msgs = [
      { id: 1, role: 'assistant' as const, kind: 'greeting' as const, text: 'Lifecycle hello', title: 'Product Lifecycle' },
      { id: 2, role: 'user' as const, kind: 'question' as const, text: 'old question' },
      { id: 3, role: 'assistant' as const, kind: 'greeting' as const, text: 'Catalog hello', title: 'Data Catalog' },
      { id: 4, role: 'user' as const, kind: 'question' as const, text: 'Which rules failed?' },
      { id: 5, role: 'assistant' as const, kind: 'error' as const, text: 'busy' },
    ]
    expect(catalogPart(msgs)).toEqual([
      { role: 'assistant', kind: 'greeting', text: 'Catalog hello' }, { role: 'user', kind: 'question', text: 'Which rules failed?' },
    ])
    expect(catalogPart(msgs.slice(0, 2))).toEqual([])
  })

  it('lists the saved chats and opens one with its AI chips, without a new greeting', async () => {
    window.sessionStorage.clear()
    const fetch = chatPage({
      '/api/catalog/chats': { body: { chats: [SAVED_CHAT] } },
      '/api/catalog/chats/7': { body: SAVED_CHAT },
    })
    const list = await screen.findByRole('region', { name: 'Chats' })
    fireEvent.click(await within(list).findByRole('button', { name: /^Which rules failed and why\?/ }))
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('1 order shipped early'))
    expect(within(chatArea).getByRole('button', { name: 'What does R002 check?' })).toBeInTheDocument()
    expect(within(list).getByRole('button', { name: /^Which rules failed and why\?/ })).toHaveAttribute('aria-current', 'true')
    await new Promise((r) => setTimeout(r, 900))
    expect(callsTo(fetch, '/api/catalog/chats/save')).toEqual([])   // opening a chat does not save it again
  })

  it('New chat clears the chat and the assistant greets again', async () => {
    window.sessionStorage.clear()
    const fetch = chatPage({ '/api/catalog/chats': { body: { chats: [SAVED_CHAT] } }, '/api/catalog/chats/7': { body: SAVED_CHAT } })
    const list = await screen.findByRole('region', { name: 'Chats' })
    fireEvent.click(await within(list).findByRole('button', { name: /^Which rules failed and why\?/ }))
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('1 order shipped early'))
    fireEvent.click(within(list).getByRole('button', { name: 'New chat' }))
    await waitFor(() => expect(chatArea).not.toHaveTextContent('1 order shipped early'))
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    expect(callsTo(fetch, '/api/page-help/start').length).toBeGreaterThan(0)
  })

  it('saves a chat after its answer and deletes one', async () => {
    window.sessionStorage.clear()
    window.sessionStorage.setItem('mi.pageHelp.asha', JSON.stringify({
      version: 2, chatId: null, startedKey: 'catalog||{}', suggestions: ['What does R002 check?'],
      messages: SAVED_CHAT.messages.map((m, i) => ({ id: i + 1, ...m, ...(m.kind === 'greeting' ? { title: 'Data Catalog' } : {}) })),
    }))
    const fetch = chatPage({
      '/api/catalog/chats': { body: { chats: [] } },
      '/api/catalog/chats/save': { body: { id: 9, title: 'Which rules failed and why?', updated_at: '2026-12-21T11:00:00Z', questions: 1 } },
      '/api/catalog/chats/9/delete': { body: { deleted: true } },
    })
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/chats/save')).toHaveLength(1), { timeout: 5000 })
    expect(callsTo(fetch, '/api/catalog/chats/save')[0]).toEqual({
      id: null, suggestions: ['What does R002 check?'],
      messages: SAVED_CHAT.messages,
    })
    const list = screen.getByRole('region', { name: 'Chats' })
    const del = await within(list).findByRole('button', { name: 'Delete chat: Which rules failed and why?' })
    fireEvent.click(del)
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/chats/9/delete')).toHaveLength(1))
    await waitFor(() => expect(within(list).queryByRole('button', { name: /Delete chat/ })).not.toBeInTheDocument())
    expect(pageWords()).not.toMatch(BANNED)
  })
})

// 21-Dec: the Chat tab works like the Assistant - copy, edit, ask again, stop, the records as a table + Excel,
// jump to latest; follow-up questions send the chat so far
describe('Data Catalog: chat like the Assistant', () => {
  const RECORDS = [{ rule: 'R001_brz_distributors_id_loaded_once', fqn: 'test.R001', table: 'BRZ_DISTRIBUTORS',
    columns: ['DISTRIBUTOR_ID', 'CITY'], rows: [['DIS003', 'Guwahati'], ['DIS003', 'Guwahati']], rows_kept: 2 }]
  const ANSWER = {
    answer: '2 records fail R001:\n- DIS003 - Guwahati\n- DIS003 - Guwahati', mode: 'page', suggestions: ['What does R004 check?'],
    chat_id: null, question_id: null, link: null, rows_preview: null, records: RECORDS, tokens: 300, error: null,
  }

  function chatPage(ask: Replies[string], me = ASHA) {
    window.sessionStorage.clear()
    const fetch = fakeFetch({
      ...CATALOG_REPLIES,
      '/api/catalog/chats': { body: { chats: [] } },
      '/api/catalog/chats/save': { body: { id: 3, title: 'q', updated_at: '2026-12-21T10:00:00Z', questions: 1 } },
      '/api/page-help/start': { body: { greeting: 'This catalog has 26 tables.', suggestions: [] } },
      '/api/page-help/suggest': { body: { suggestions: ['Which rules failed and why?'] } },
      '/api/page-help/ask': ask,
      '/api/models': { body: { models: [{ id: 'auto', label: 'Auto', available: true },
        { id: 'groq-main', label: 'Main model', available: true }, { id: 'groq-backup', label: 'Backup model', available: true }] } },
    })
    renderAt('/catalog?view=chat', (
      <PageHelpProvider user={me.username}>
        <CatalogPage view="chat" />
        <PageHelpWidget me={me} title="Data Catalog" />
      </PageHelpProvider>
    ))
    return fetch
  }

  async function askIt(chatArea: HTMLElement, question: string) {
    const box = within(chatArea).getByRole('textbox', { name: 'Your question about this page' })
    fireEvent.change(box, { target: { value: question } })
    fireEvent.keyDown(box, { key: 'Enter' })
  }

  it('shows the records as a table with Excel, and copies, edits and asks again', async () => {
    const fetch = chatPage({ body: ANSWER })
    const writeText = vi.fn(async () => undefined)
    Object.assign(navigator, { clipboard: { writeText } })
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    await askIt(chatArea, 'can I get the records of R001?')

    const table = await within(chatArea).findByRole('table', {}, { timeout: 5000 })
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(within(table).getAllByText('DIS003')).toHaveLength(2)
    expect(within(chatArea).getByRole('link', { name: 'Download Excel' })).toHaveAttribute('href', '/api/catalog/records.xlsx?rule=test.R001')

    fireEvent.click(within(chatArea).getByRole('button', { name: 'Copy answer' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(ANSWER.answer))
    expect(await within(chatArea).findByRole('button', { name: 'Copied' })).toBeInTheDocument()

    fireEvent.click(within(chatArea).getByRole('button', { name: 'Edit this question' }))
    expect(within(chatArea).getByRole('textbox', { name: 'Your question about this page' })).toHaveValue('can I get the records of R001?')

    fireEvent.click(within(chatArea).getByRole('button', { name: 'Ask again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/page-help/ask')).toHaveLength(2))
    const again = callsTo(fetch, '/api/page-help/ask')[1]
    expect(again.question).toBe('can I get the records of R001?')
    expect(again.history.map((t: { text: string }) => t.text)).toEqual(['can I get the records of R001?', ANSWER.answer])
    expect(pageWords()).not.toMatch(BANNED)
  })

  // 22-Dec owner: "show lineage for X" in Chat draws X's end-to-end column lineage under the answer - that table only
  it('draws the end-to-end column lineage of the asked table under the answer', async () => {
    const fetch = chatPage({ body: { ...ANSWER, records: [], answer: 'FCT_SALES gets its data from SLV_SALES_CLEAN.',
      lineage: { fqn: fqn('FCT_SALES'), name: 'FCT_SALES' } } })
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    await askIt(chatArea, 'Show lineage for FCT_SALES')
    // 22-Dec: the shared diagram, compact, with "Open full size"
    const full = await within(chatArea).findByRole('link', { name: 'Open full size' }, { timeout: 5000 })
    expect(full).toHaveAttribute('href', `/catalog/lineage?fqn=${encodeURIComponent(fqn('FCT_SALES'))}`)
    expect(within(chatArea).getByText('Lineage of FCT_SALES')).toBeInTheDocument()
    await waitFor(() => expect(chatArea.querySelector(`[data-flow-card="${CSS.escape(fqn('FCT_SALES'))}"]`)).toHaveAttribute('data-flow-start', 'true'))
    expect(callsTo(fetch, columnLineageUrl(fqn('FCT_SALES')), 'GET')).toHaveLength(1)
    // saved with the chat, so it comes back when the chat is opened again
    await waitFor(() => expect(callsTo(fetch, '/api/catalog/chats/save')).toHaveLength(1), { timeout: 5000 })
    const saved = callsTo(fetch, '/api/catalog/chats/save')[0].messages
    expect(saved[saved.length - 1].lineage).toEqual({ fqn: fqn('FCT_SALES'), name: 'FCT_SALES' })
    expect(pageWords()).not.toMatch(BANNED)
  })

  // 22-Dec owner: the Assistant's model pill in the Data Catalog chat - administrators only
  it('an administrator picks the AI model; everyone else asks with Auto and sees no pill', async () => {
    forgetModels()
    const fetch = chatPage({ body: ANSWER }, BOSS)
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    const pill = await within(chatArea).findByRole('combobox', { name: 'AI model' }, { timeout: 5000 })
    fireEvent.change(pill, { target: { value: 'groq-backup' } })
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    await askIt(chatArea, 'Which rules failed?')
    await waitFor(() => expect(callsTo(fetch, '/api/page-help/ask')).toHaveLength(1))
    expect(callsTo(fetch, '/api/page-help/ask')[0].model).toBe('groq-backup')
    window.localStorage.clear()
  })

  it('a user who is not an administrator has no model pill', async () => {
    forgetModels()
    const fetch = chatPage({ body: ANSWER })
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    expect(within(chatArea).queryByRole('combobox', { name: 'AI model' })).toBeNull()
    expect(callsTo(fetch, '/api/models', 'GET')).toHaveLength(0)
  })

  it('Stop ends an answer that is being written', async () => {
    chatPage({ body: ANSWER })
    const plain = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>
    vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => (url === '/api/page-help/ask'
      ? new Promise<Response>((_, fail) => init?.signal?.addEventListener('abort', () => fail(new DOMException('stopped', 'AbortError'))))
      : plain(url, init))))
    const chatArea = await screen.findByRole('region', { name: 'Chat' })
    await waitFor(() => expect(chatArea).toHaveTextContent('This catalog has 26 tables.'), { timeout: 5000 })
    await askIt(chatArea, 'Which rules failed?')
    fireEvent.click(await within(chatArea).findByRole('button', { name: 'Stop' }))
    expect(await within(chatArea).findByText('Stopped - ask again when you are ready.')).toBeInTheDocument()
    expect(within(chatArea).getByRole('button', { name: 'Send' })).toBeInTheDocument()
  })
})
