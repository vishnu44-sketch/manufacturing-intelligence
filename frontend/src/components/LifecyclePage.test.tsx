// 19-Dec: the redesigned Product Lifecycle page (/lifecycle): the main screen (the 11 stage nodes with ONE KPI and its
// basis badge, the post-sale loop, the alerts, the decision summary, no tables, the one-window layout), the stage popup
// (<= 3 KPIs, one chart, We have / We see / Next action, the ML labels, the source and data date, Esc), the drill
// actions (21-Dec names: Details / Zoom out / Next stages / Go to page - the context stays in the address, never a
// removed page; each view has its tooltip and its description line), "Ask AI about this"
// (the page assistant gets the stage's context and the question), the scope row and the helpers. Owner decisions
// 19-Dec: the badges Real / Simulated / Estimated / Predicted / Missing on this page; a missing value never reads 0.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { type DrawnChart, lifecycleChartLabel, lifecycleOption } from '../charts/lifecycleOption'
import { readColours } from '../charts/chartOption'
import { PageHelpProvider } from '../pageHelp'
import { charts, lastChart } from '../test/fakeEcharts'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import {
  OVERVIEW_ALL, OVERVIEW_PRODUCT, SEARCH_PUMP, STAGE_DELIVERY, STAGE_PRODUCTION, STAGE_PRODUCTION_PRODUCT, STAGE_WARRANTY,
} from '../test/lifecycleReplies'
import { ASHA, renderAt } from '../test/render'
import { useRouter } from '../router'
import LifecyclePage, { lifecycleHelpContext } from './LifecyclePage'
import PageHelpWidget from './PageHelpWidget'
import { EMPTY_SCOPE, VIEWS_LINE, VIEW_HINT, kpiText, lifecyclePath, parseLifecycle, safeThrough, scopeWith, unitText } from './lifecycleData'
import { sparkPieces } from './LifecycleParts'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const OVERVIEW = '/api/lifecycle/v2/overview'
const STAGE = (q: string) => `/api/lifecycle/v2/stage?${q}`
const ORDER = ['RFQ', 'To Be Costing', 'Order', 'Procurement', 'Planning', 'Production', 'Shipment', 'Delivery']
const POST = ['Invoice', 'Support', 'Warranty']
const REMOVED = /^\/(production|bom|supply|order-to-sale|insights|documents|materials|registry|analytics)(\/|\?|$)/

afterEach(() => {
  vi.useRealTimers()
  charts.length = 0
  document.documentElement.removeAttribute('data-theme')
})

const node = (key: string) => document.querySelector(`[data-stage="${key}"]`) as HTMLElement
const where = () => window.location.pathname + window.location.search
const popup = () => screen.queryByRole('dialog', { name: /./ })

/** The page at the address, re-rendered on every address change (as App does). */
function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}

async function mainScreen(path = '/lifecycle', replies: Parameters<typeof fakeFetch>[0] = {}) {
  const fetch = fakeFetch({ [OVERVIEW]: { body: OVERVIEW_ALL }, ...replies })
  renderAt(path, <Routed />)
  // (an open popup hides the page from the accessibility tree: wait for the drawn body)
  await waitFor(() => expect(document.querySelector('[data-lifecycle-body]')).not.toBeNull())
  return fetch
}

describe('Product Lifecycle: the main screen', () => {
  it('shows the 8 stages and the post-sale loop, each with ONE KPI, its basis badge, a status and a tiny visual', async () => {
    const fetch = await mainScreen()
    expect(fetch).toHaveBeenCalledWith(OVERVIEW, expect.anything())
    const main = within(screen.getByRole('list', { name: 'Lifecycle stages' }))
    expect(main.getAllByRole('button').map((b) => b.querySelector('[data-stage-title]')?.textContent)).toEqual(ORDER)
    const post = within(screen.getByRole('list', { name: 'Post-sale loop' }))
    expect(post.getAllByRole('button').map((b) => b.querySelector('[data-stage-title]')?.textContent)).toEqual(POST)
    for (const n of OVERVIEW_ALL.stages) {
      const box = node(n.key)
      expect(box.querySelectorAll('[data-kpi-value]')).toHaveLength(1)
      expect(box.querySelector('[data-basis]')).toHaveAttribute('data-basis', n.kpi.basis)
      expect(box.querySelector('[data-status]')).not.toBeNull()
    }
    // the owner's badges (19-Dec): real, simulated, estimated and missing are all named on the nodes
    expect(within(node('order')).getByText('Real')).toBeInTheDocument()
    expect(within(node('rfq')).getByText('Simulated')).toBeInTheDocument()
    expect(within(node('costing')).getByText('Estimated')).toBeInTheDocument()
    expect(within(node('warranty')).getByText('Missing')).toBeInTheDocument()
    // tiny visuals: a sparkline, a progress bar, a variance bar
    expect(node('rfq').querySelector('[data-visual="trend"]')).not.toBeNull()
    expect(node('order').querySelector('[data-visual="progress"]')).not.toBeNull()
    expect(node('planning').querySelector('[data-visual="variance"]')).not.toBeNull()
    // an alert dot only where the API sends one
    expect([...document.querySelectorAll('[data-stage] [data-alert]')].map((a) => a.closest('[data-stage]')!.getAttribute('data-stage')))
      .toEqual(['rfq', 'order', 'procurement'])
    // no tables on the main screen
    expect(document.querySelectorAll('table')).toHaveLength(0)
  })

  it('a missing value reads "No verified data" with its missing fields - never 0', async () => {
    await mainScreen()
    const warranty = node('warranty')
    expect(warranty.querySelector('[data-kpi-value]')).toHaveTextContent('No verified data')
    expect(warranty.querySelector('[data-kpi-value]')!.textContent).not.toMatch(/\d/)
    expect(warranty.querySelector('[data-missing-fields]')).toHaveAttribute('data-missing-fields', 'claim records|failure category|affected serial')
    expect(within(warranty).getByText('Not connected')).toBeInTheDocument()
    // the decision summary's missing evidence too
    const have = within(screen.getByRole('list', { name: 'What we have' }))
    expect(have.getByText('Not connected')).toBeInTheDocument()
  })

  it('shows the decision summary: what we have, what is happening, the ranked next actions', async () => {
    await mainScreen()
    const summary = within(screen.getByRole('complementary', { name: 'Decision summary' }))
    expect(summary.getByRole('heading', { name: 'What we have' })).toBeInTheDocument()
    expect(summary.getAllByRole('listitem').length).toBeGreaterThanOrEqual(4)
    expect(summary.getByText('PP-MOT-0075 motor is short for 3 production orders')).toBeInTheDocument()
    expect(document.querySelector('[data-signal="shortage"] [data-basis]')).toHaveAttribute('data-basis', 'predicted')
    const next = within(summary.getByRole('list', { name: 'What to do next' }))
    expect(next.getAllByRole('button').map((b) => b.getAttribute('data-action'))).toEqual(['1', '2', '3'])
    expect(next.getAllByRole('button')[0]).toHaveTextContent('Order 18 motors PP-MOT-0075 now')
  })

  it('fits one desktop window: a fixed-height layout, no scroll box of its own, the basis legend and the data date', async () => {
    await mainScreen()
    const page = document.querySelector('[data-lifecycle-page]') as HTMLElement
    expect(page).toHaveAttribute('data-lifecycle-fit')
    expect(page.className).not.toMatch(/overflow-(y-)?(auto|scroll)/)
    expect(document.querySelector('[data-lifecycle-body]')!.className).toMatch(/@min-\[940px\]:grid-cols-\[minmax\(0,1fr\)_300px\]/)
    expect(screen.getByRole('list', { name: 'Lifecycle stages' }).className).toMatch(/@min-\[600px\]:grid-cols-4/)
    expect(within(screen.getByRole('group', { name: 'Data basis' })).getAllByText(/Real|Simulated|Estimated|Predicted|Missing/)).toHaveLength(5)
    expect(document.querySelector('[data-lifecycle-scope] [data-as-of]')).toHaveTextContent('Data as of 2026-12-18')
  })

  it('uses theme colours only (dark mode)', async () => {
    document.documentElement.setAttribute('data-theme', 'dark')
    await mainScreen()
    const classes = [...document.querySelectorAll('[data-lifecycle-page] *')].map((el) => el.getAttribute('class') ?? '').join(' ')
    expect(classes).not.toMatch(/\b(bg-white|text-black|bg-black|text-white|bg-gray-\d+|text-gray-\d+)\b/)
    expect(node('rfq').className).toMatch(/\bbg-card\b/)
  })

  it('an action with a drill target opens its stage at that record', async () => {
    await mainScreen('/lifecycle', {
      [`${OVERVIEW}?product=FG00849`]: { body: OVERVIEW_PRODUCT },
      [STAGE('stage=procurement&product=FG00849')]: { body: { ...STAGE_PRODUCTION_PRODUCT, stage: { ...STAGE_PRODUCTION.stage, key: 'procurement', title: 'Procurement' } } },
    })
    fireEvent.click(document.querySelector('[data-action="1"]') as HTMLElement)
    await waitFor(() => expect(where()).toBe('/lifecycle?product=FG00849&stage=procurement'))
  })

  it('shows an error with Try again', async () => {
    let calls = 0
    fakeFetch({ [OVERVIEW]: () => (calls++ ? { body: OVERVIEW_ALL } : { status: 503, body: { detail: 'The database is not reachable.' } }) })
    renderAt('/lifecycle', <LifecyclePage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The database is not reachable.')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('list', { name: 'Lifecycle stages' })).toBeInTheDocument()
  })
})

describe('Product Lifecycle: the scope row', () => {
  it('finds a product, keeps it in the address and goes back to all products', async () => {
    const fetch = fakeFetch({
      [OVERVIEW]: { body: OVERVIEW_ALL }, [`${OVERVIEW}?product=FG00849`]: { body: OVERVIEW_PRODUCT },
      '/api/lifecycle/search?q=FG008': { body: SEARCH_PUMP },
    })
    renderAt('/lifecycle', <Routed />)
    await screen.findByRole('list', { name: 'Lifecycle stages' })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search products and customer orders' }), { target: { value: 'FG008' } })
    fireEvent.click(await waitFor(() => {
      const pick = document.querySelector('[data-pick="product:FG00849"]') as HTMLElement
      expect(pick).not.toBeNull()
      return pick
    }))
    expect(where()).toBe('/lifecycle?product=FG00849')
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(`${OVERVIEW}?product=FG00849`, expect.anything()))
    expect(document.querySelector('[data-scope-chip="product"]')).toHaveTextContent('Product FG00849')
    fireEvent.change(screen.getByLabelText('From date'), { target: { value: '2026-04-01' } })
    expect(where()).toBe('/lifecycle?product=FG00849&from=2026-04-01')
    fireEvent.click(screen.getByRole('button', { name: 'Remove Product FG00849' }))
    expect(where()).toBe('/lifecycle?from=2026-04-01')
  })
})

describe('Product Lifecycle: the stage popup', () => {
  it('opens on a click with <= 3 KPIs, one chart, the three statements, the ML labels, the source and the data date; Esc closes', async () => {
    const fetch = await mainScreen('/lifecycle', { [STAGE('stage=production')]: { body: STAGE_PRODUCTION } })
    fireEvent.click(node('production'))
    expect(where()).toBe('/lifecycle?stage=production')
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    expect(fetch).toHaveBeenCalledWith(STAGE('stage=production'), expect.anything())
    expect(dialog.querySelectorAll('[data-kpi]').length).toBeLessThanOrEqual(3)
    expect(dialog.querySelectorAll('[data-primary-chart]')).toHaveLength(1)
    await waitFor(() => expect(lastChart()?.types()).toEqual(['sankey']))
    expect([...dialog.querySelectorAll('[data-statement]')].map((s) => s.getAttribute('data-statement'))).toEqual(['We have', 'We see', 'Next action'])
    for (const s of dialog.querySelectorAll('[data-statement]')) expect(s.querySelector('[data-basis]')).not.toBeNull()
    // the ML block: a prediction and a pattern to investigate, run date, input basis, validation
    const health = dialog.querySelector('[data-ml="machine_health"]') as HTMLElement
    expect(health.querySelector('[data-ml-label]')).toHaveTextContent('Prediction')
    expect(health.querySelector('[data-ml-meta]')).toHaveTextContent('Model run: 2026-12-18')
    expect(health.querySelector('[data-ml-meta]')).toHaveTextContent('Validation: Fault recall 91 %')
    expect(health.querySelector('[data-ml-meta] [data-basis="simulated"]')).not.toBeNull()
    const anomaly = dialog.querySelector('[data-ml="machine_anomaly"]') as HTMLElement
    expect(anomaly.querySelector('[data-ml-label]')).toHaveTextContent('Pattern - investigate')
    expect(anomaly).toHaveTextContent('not a confirmed failure')
    expect(dialog.querySelector('footer [data-source]')).toHaveTextContent('Source: sim_production_orders, sim_operation_logs, sim_serials')
    expect(dialog.querySelector('[data-as-of]')).toHaveTextContent('Data as of 2026-12-18')
    expect(within(dialog).getByText('Simulated operation minutes are not factory cycle times.')).toBeInTheDocument()
    // the focus is inside; Esc closes and the address drops the stage
    expect(dialog.contains(document.activeElement)).toBe(true)
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(where()).toBe('/lifecycle')
  })

  it('a missing KPI shows "Not connected" and its fields; a missing chart shows "No verified data"', async () => {
    await mainScreen('/lifecycle?stage=delivery', { [STAGE('stage=delivery')]: { body: STAGE_DELIVERY }, [STAGE('stage=warranty')]: { body: STAGE_WARRANTY } })
    const dialog = await screen.findByRole('dialog', { name: 'Delivery' })
    const verified = await waitFor(() => dialog.querySelector('[data-kpi="verified_delivery"]') as HTMLElement)
    expect(verified.querySelector('[data-kpi-value]')).toHaveTextContent('Not connected')
    expect(verified).toHaveTextContent('Missing: real dispatch date, carrier, delivery date, proof of delivery.')
    expect(dialog.querySelectorAll('[data-series-basis]')).toHaveLength(2) // each series' basis is named
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next stage: Invoice' })) // Delivery -> Invoice -> Support -> Warranty
    fireEvent.keyDown(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }), { key: 'ArrowRight' })
    fireEvent.keyDown(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }), { key: 'ArrowRight' })
    expect(where()).toBe('/lifecycle?stage=warranty')
    const warranty = await screen.findByRole('dialog', { name: 'Warranty' })
    expect(await within(warranty).findByText('No verified data', { selector: '[data-chart-missing] span' })).toBeInTheDocument()
    expect(warranty.querySelector('[data-kpi-value]')).toHaveTextContent('No verified data')
  })

  it('the costing popup shows the planned cost per unit beside the total (19-Dec, from the removed Analytics cost card)', async () => {
    const costing = {
      ...STAGE_PRODUCTION,
      stage: { ...STAGE_PRODUCTION.stage, key: 'costing', title: 'To Be Costing' },
      chart: {
        type: 'composition' as const, title: 'Cost per finished unit', unit: 'inr', basis: 'simulated' as const,
        parts: [{ label: 'Material incl. made parts', value: 9000, basis: 'simulated' as const }, { label: 'Final operations', value: 1550, basis: 'simulated' as const }],
        total: 10550, price: 12000, margin_pct: 12.1, plan_total: 10000, vs_plan_pct: 5.5,
      },
    }
    await mainScreen('/lifecycle?stage=costing', { [STAGE('stage=costing')]: { body: costing } })
    const dialog = await screen.findByRole('dialog', { name: 'To Be Costing' })
    const plan = await waitFor(() => dialog.querySelector('[data-chart-plan]') as HTMLElement)
    expect(plan).toHaveTextContent('Planned cost: INR 10,000 (+5.5 % vs plan)')
    expect(dialog.querySelector('[data-chart-totals]')).toHaveTextContent('Total cost: INR 10,550')
  })

  it('a missing planned cost reads "No verified data", never 0', async () => {
    const costing = {
      ...STAGE_PRODUCTION,
      stage: { ...STAGE_PRODUCTION.stage, key: 'costing', title: 'To Be Costing' },
      chart: {
        type: 'composition' as const, title: 'Cost per finished unit', unit: 'inr', basis: 'simulated' as const,
        parts: [{ label: 'Final operations', value: 1550, basis: 'simulated' as const }],
        total: 1550, price: null, margin_pct: null, plan_total: null, vs_plan_pct: null,
      },
    }
    await mainScreen('/lifecycle?stage=costing', { [STAGE('stage=costing')]: { body: costing } })
    const dialog = await screen.findByRole('dialog', { name: 'To Be Costing' })
    const plan = await waitFor(() => dialog.querySelector('[data-chart-plan]') as HTMLElement)
    expect(plan).toHaveTextContent('Planned cost: No verified data')
    expect(plan).not.toHaveTextContent('vs plan')
  })
})

describe('Product Lifecycle: Details, Zoom out, Next stages and Go to page keep the context in the address', () => {
  it('down to a product and back up, across to another stage, through only to the existing pages', async () => {
    await mainScreen('/lifecycle?from=2026-04-01&stage=production', {
      [`${OVERVIEW}?from=2026-04-01`]: { body: OVERVIEW_ALL },
      [STAGE('stage=production&from=2026-04-01')]: { body: STAGE_PRODUCTION },
      [`${OVERVIEW}?product=FG00849&from=2026-04-01`]: { body: OVERVIEW_PRODUCT },
      [STAGE('stage=production&product=FG00849&from=2026-04-01')]: { body: STAGE_PRODUCTION_PRODUCT },
    })
    let dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('tablist', { name: 'Stage views' })
    // Details (drill down): a product of this stage (the date range stays)
    fireEvent.click(within(dialog).getByRole('tab', { name: 'Details' }))
    fireEvent.click(within(dialog).getByRole('button', { name: /FG00849/ }))
    expect(where()).toBe('/lifecycle?product=FG00849&from=2026-04-01&stage=production')
    // Zoom out (drill up) again from the product (also the breadcrumb's first crumb)
    dialog = await screen.findByRole('dialog', { name: 'Production' })
    expect(within(dialog).getByRole('navigation', { name: 'Scope' })).toHaveTextContent('All products')
    expect(within(dialog).getByRole('navigation', { name: 'Scope' })).toHaveTextContent('FG00849')
    const up = await within(dialog).findByRole('button', { name: 'Zoom out: All products' })
    expect(up).toHaveTextContent('Zoom out: All products')
    expect(up).toHaveAttribute('title', VIEW_HINT.up)
    expect(up).toHaveAttribute('aria-description', VIEW_HINT.up)
    const crumb = within(within(dialog).getByRole('navigation', { name: 'Scope' })).getByRole('button', { name: 'All products' })
    expect(crumb.getAttribute('title')).toMatch(/^Zoom out: All products\. Return to the wider view/)
    // Next stages (drill across) first (the same product), then Zoom out: the same scope, another stage
    fireEvent.click(within(dialog).getByRole('tab', { name: 'Next stages' }))
    fireEvent.click(dialog.querySelector('[data-drill-across="planning"]') as HTMLElement)
    expect(where()).toBe('/lifecycle?product=FG00849&from=2026-04-01&stage=planning')
    window.history.back() // Back: the production stage of the product again
    await waitFor(() => expect(where()).toBe('/lifecycle?product=FG00849&from=2026-04-01&stage=production'))
    dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('tablist', { name: 'Stage views' })
    // Go to page (drill through): only the existing pages (the removed /production link of the reply is not shown)
    fireEvent.click(within(dialog).getByRole('tab', { name: 'Go to page' }))
    const links = [...dialog.querySelectorAll('[data-drill-through]')].map((a) => a.getAttribute('href') ?? '')
    expect(links).toEqual(['/graph?step=plan:PO-2526-0042', '/maintenance?machine=MC03'])
    for (const href of links) expect(href).not.toMatch(REMOVED)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Zoom out: All products' }))
    expect(where()).toBe('/lifecycle?from=2026-04-01&stage=production')
    expect(up).toBeTruthy()
  })

  it('every view has its business name, its tooltip / description and one description line while it is open', async () => {
    await mainScreen('/lifecycle?stage=production', {
      [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=production')]: { body: STAGE_PRODUCTION },
    })
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    const tabs = await within(dialog).findByRole('tablist', { name: 'Stage views' })
    expect(within(tabs).getAllByRole('tab').map((t) => t.textContent)).toEqual(['Overview', 'Details', 'Next stages', 'Go to page', 'Ask AI'])
    const views: [string, string, string][] = [
      ['Details', 'down', 'Split this number into smaller parts: product › customer order › production order › lot / serial.'],
      ['Next stages', 'across', 'Keep the same product or order and see its effect on the next stages, e.g. a material shortage › planning › production › delivery.'],
      ['Go to page', 'through', 'Open this record on another page: Knowledge graph, Cost Estimator, Machine Health or ML Dashboard.'],
      ['Ask AI', 'ask', "Ask a question about these numbers. The answer uses only this stage's records."],
      ['Overview', 'analysis', 'What the numbers show, what it means, and the next action.'],
    ]
    // the first open tab is Overview, with its line
    expect(dialog.querySelector('[data-view-hint]')).toHaveAttribute('data-view-hint', 'analysis')
    for (const [name, key, hint] of views) {
      const tab = within(dialog).getByRole('tab', { name })
      expect(tab).toHaveAttribute('title', hint)
      expect(tab).toHaveAttribute('aria-description', hint)
      fireEvent.click(tab)
      expect(tab).toHaveAttribute('aria-selected', 'true')
      const line = dialog.querySelector('[data-view-hint]') as HTMLElement
      expect(line).toHaveAttribute('data-view-hint', key)
      expect(line).toHaveTextContent(hint)
      expect(line).toHaveClass('truncate')
      expect(dialog.querySelectorAll('[data-view-hint]')).toHaveLength(1)
      expect(within(dialog).getByRole('tabpanel')).toHaveAttribute('aria-describedby', line.id)
    }
    expect(within(dialog).queryByText(/drill/i)).toBeNull()
    expect(within(dialog).queryByRole('tab', { name: /drill|analysis/i })).toBeNull()
  })

  it('the arrow keys and the header buttons move to the next / previous stage with the same scope', async () => {
    await mainScreen('/lifecycle?product=FG00849&stage=production', {
      [`${OVERVIEW}?product=FG00849`]: { body: OVERVIEW_PRODUCT },
      [STAGE('stage=production&product=FG00849')]: { body: STAGE_PRODUCTION_PRODUCT },
    })
    // the popup stays open while the stage changes (its replies are not given here: it shows its loading state)
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    fireEvent.keyDown(within(dialog).getByRole('button', { name: 'Close' }), { key: 'ArrowRight' })
    expect(where()).toBe('/lifecycle?product=FG00849&stage=shipment')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Previous stage: Production' }))
    expect(where()).toBe('/lifecycle?product=FG00849&stage=production')
  })
})

describe('Product Lifecycle: Ask AI about this', () => {
  it('publishes the stage context and asks the page assistant the quick question', async () => {
    const fetch = fakeFetch({
      [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=production')]: { body: STAGE_PRODUCTION },
      '/api/page-help/start': { body: { greeting: 'This page shows the lifecycle.', suggestions: [] } },
      '/api/page-help/suggest': { body: { suggestions: [] } },
      '/api/page-help/ask': { body: { answer: 'First-pass yield is 96.2 % (simulated records).', mode: 'page', suggestions: [], chat_id: null,
        question_id: null, link: null, rows_preview: null, tokens: 10, error: null } },
    })
    renderAt('/lifecycle?stage=production', (
      <PageHelpProvider user="asha">
        <Routed />
        <PageHelpWidget me={ASHA} title="Product Lifecycle" />
      </PageHelpProvider>
    ))
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    // the robot is drawn inside the dialog while it is open
    await waitFor(() => expect(dialog.querySelector('[data-page-help-button]')).not.toBeNull())
    fireEvent.click(await within(dialog).findByRole('tab', { name: 'Ask AI' }))
    fireEvent.click(within(dialog).getByRole('button', { name: 'Explain this KPI' }))
    await waitFor(() => expect(callsTo(fetch, '/api/page-help/ask')).toHaveLength(1), { timeout: 3000 })
    const [{ context }] = callsTo(fetch, '/api/page-help/start')
    expect(context.title).toBe('Product Lifecycle - Production')
    expect(context.selection).toMatchObject({ stage: 'production', level: 'all', record_ids: ['plan:PO-2526-0042', 'serial:SN-849-0007'] })
    expect(context.summary.some((l: string) => l.startsWith('KPI - First-pass yield: 96.2 % (Simulated)'))).toBe(true)
    expect(context.summary.some((l: string) => l.startsWith('Chart - From raw-material lot to finished serial (Simulated):'))).toBe(true)
    expect(context.summary.some((l: string) => l.startsWith('Sources: sim_production_orders'))).toBe(true)
    // 21-Dec: the view names go to the robot (its suggestions use them), never the old drill words
    expect(context.summary).toContain(VIEWS_LINE)
    expect(context.summary.join(' ')).not.toMatch(/drill/i)
    expect(context.summary.length).toBeLessThanOrEqual(12)
    expect(context.analysis[0]).toMatchObject({ name: 'Production', future: ['Inspect the winding machine MC03 - an anomaly to investigate. (Predicted)'] })
    expect(callsTo(fetch, '/api/page-help/ask')[0]).toMatchObject({ page: 'lifecycle', question: 'Explain this KPI' })
    expect(await within(dialog).findByText(/First-pass yield is 96.2 %/)).toBeInTheDocument()
  })

  it('the main screen context has the decision summary and every stage', () => {
    const context = lifecycleHelpContext(OVERVIEW_ALL, null, EMPTY_SCOPE, '')
    expect(context.title).toBe('Product Lifecycle')
    expect(context.summary![0]).toBe('Showing: All products; data as of 2026-12-18')
    expect(context.summary![1]).toMatch(/^Happening: PP-MOT-0075/)
    expect(context.summary!.join(' ')).toContain('Warranty: No verified data, Verified claims No verified data (Missing)')
    expect(context.summary!.length).toBeLessThanOrEqual(12)
    expect(context.analysis![0].name).toBe('Decision summary')
  })
})

describe('Product Lifecycle: inside the app', () => {
  it('/lifecycle has its title and lit menu entry', async () => {
    fakeFetch({ '/api/me': { body: ASHA }, [OVERVIEW]: { body: OVERVIEW_ALL } })
    window.history.pushState(null, '', '/lifecycle')
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Product Lifecycle' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Product Lifecycle' })).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByRole('list', { name: 'Lifecycle stages' })).toBeInTheDocument()
    // a click opens the popup through the address (Back closes it)
    fakeFetch({ '/api/me': { body: ASHA }, [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=order')]: { body: { ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'order', title: 'Order' } } } })
    fireEvent.click(node('order'))
    expect(await screen.findByRole('dialog', { name: 'Order' })).toBeInTheDocument()
    act(() => { window.history.back() })
    await waitFor(() => expect(where()).toBe('/lifecycle'))
    await waitFor(() => expect(popup()).toBeNull())
  })
})

describe('Product Lifecycle: the helpers', () => {
  it('reads and builds the address with every level', () => {
    expect(lifecyclePath()).toBe('/lifecycle')
    expect(lifecyclePath({ product: 'fg00849', line: '382', serial: 'SN-1', from: '2026-04-01', stage: 'production' }))
      .toBe('/lifecycle?product=FG00849&line=382&serial=SN-1&from=2026-04-01&stage=production')
    expect(lifecyclePath({ stage: 'bom' })).toBe('/lifecycle')
    expect(parseLifecycle(new URLSearchParams('product=fg1&line=x&so=12&fy=24&from=2026-1-1&to=2026-12-31&lot=L-1&stage=Invoice')))
      .toEqual({ ...EMPTY_SCOPE, product: 'FG1', so: '12', to: '2026-12-31', lot: 'L-1', stage: 'invoice' })
    // a drill target names its whole scope; the date range stays
    expect(scopeWith({ ...EMPTY_SCOPE, product: 'FG1', serial: 'S1', from: '2026-04-01' }, { product: 'FG1', line: '9' }))
      .toEqual({ ...EMPTY_SCOPE, product: 'FG1', line: '9', from: '2026-04-01' })
  })

  it('never writes a missing value as a number; guards the drill-through links', () => {
    expect(kpiText({ value: null, text: '0', basis: 'missing' })).toBe('No verified data')
    expect(kpiText({ value: null, text: 'Not connected', basis: 'missing' })).toBe('Not connected')
    expect(kpiText({ value: 0, text: '0', basis: 'real' })).toBe('0')
    expect(unitText(null, 'pct')).toBe('No verified data')
    expect(unitText(34000000, 'inr')).toBe('INR 3.4 Cr')
    expect(safeThrough('/graph?step=plan:PO-1')).toBe('/graph?step=plan:PO-1')
    expect(safeThrough('/new?q=Hi')).toBe('/new?q=Hi')
    for (const bad of ['/production', '/bom?x', '/supply', '/order-to-sale', '/insights', '/documents', '/materials', '/analytics', '/analytics?product=FG00849', '//evil', 'https://x', '/users'])
      expect(safeThrough(bad)).toBe('')
  })

  it('draws the sparkline in pieces around a gap', () => {
    expect(sparkPieces([{ value: 1 }, { value: 2 }, { value: null }, { value: 3 }, { value: 4 }])).toHaveLength(2)
    expect(sparkPieces([{ value: 1 }])).toEqual([])
  })

  it('the chart options: a dashed forecast with its band, a Sankey without empty links, a sentence for screen readers', () => {
    const colours = readColours('light')
    const forecast = lifecycleOption({
      type: 'trend', title: 'Units', unit: 'qty', basis: 'real', categories: ['2026-11', '2026-12', '2027-01'],
      series: [{ name: 'Ordered', basis: 'real', values: [10, 12, null] }, { name: 'Forecast', basis: 'predicted', values: [null, 12, 14], dashed: true }],
      band: { name: '80 % band', low: [null, 10, 11], high: [null, 14, 17] },
    }, colours) as { series: { name: string; lineStyle?: { type?: string }; data: (number | null)[] }[] }
    expect(forecast.series.find((s) => s.name === 'Forecast')!.lineStyle!.type).toBe('dashed')
    expect(forecast.series.find((s) => s.name === 'Ordered')!.lineStyle!.type).toBe('solid')
    expect(forecast.series.find((s) => s.name === '80 % band')!.data).toEqual([null, 4, 6])
    const flow = lifecycleOption({ ...(STAGE_PRODUCTION.chart as object), links: [{ from: 'lot', to: 'operation', value: null, kind: 'good' }, { from: 'operation', to: 'scrap', value: 3, kind: 'scrap' }] } as DrawnChart, colours) as
      { series: { type: string; links: unknown[]; data: unknown[] }[] }
    expect(flow.series[0].type).toBe('sankey')
    expect(flow.series[0].links).toHaveLength(1)
    expect(flow.series[0].data).toHaveLength(2)
    expect(lifecycleChartLabel(STAGE_WARRANTY.chart)).toBe('Claims by failure mode: no verified data.')
  })
})
