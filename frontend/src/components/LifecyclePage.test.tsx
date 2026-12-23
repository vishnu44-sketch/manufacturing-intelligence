// 19-Dec: the redesigned Product Lifecycle page (/lifecycle): the main screen (the 11 stage nodes with ONE KPI and its
// basis badge, the post-sale loop, the alerts, the decision summary, no tables, the one-window layout), the stage popup
// (<= 3 KPIs, one chart, We have / We see / Next action, the ML labels, the source and data date, Esc), the drill
// up (Zoom out, the breadcrumb: the context stays in the address), 23-Dec: no Details / Next stages / Go to page tabs and
// no "KPIs and charts" box, "Ask AI" in the header with its way back
// (the page assistant gets the stage's context and the question), the scope row and the helpers. Owner decisions
// 19-Dec: the badges Real / Simulated / Estimated / Predicted / Missing on this page; a missing value never reads 0.
// 22-Dec (owner: numbers, not text): no Simple view; the cards show a short label, the number (counting up), the badge,
// the visual and a status dot; a line joins the cards 1 -> 11; the decision summary and every sentence in the popups
// sit behind "Show details" (hidden at first; Next / Previous keep the choice).
// 23-Dec (owner): no glow on an "Act now" card, no progress ring; no status dot and nothing blinking on any card.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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
import { linkPath, loopPath } from './LifecycleFlow'
import LifecyclePage, { lifecycleHelpContext } from './LifecyclePage'
import PageHelpWidget from './PageHelpWidget'
import {
  EMPTY_SCOPE, VIEWS_LINE, VIEW_HINT, countText, kpiText, lifecyclePath, parseLifecycle, plainText, safeThrough, scopeWith, shortLabel, statusLabel, unitText,
} from './lifecycleData'
import { chartBases, smoothPath, sparkPieces } from './LifecycleParts'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const OVERVIEW = '/api/lifecycle/v2/overview'
const STAGE = (q: string) => `/api/lifecycle/v2/stage?${q}`
const ORDER = ['RFQ', 'To Be Costing', 'Order', 'Procurement', 'Planning', 'Production', 'Shipment', 'Delivery']
const POST = ['Invoice', 'Support', 'Warranty']

afterEach(() => {
  vi.useRealTimers()
  charts.length = 0
  document.documentElement.removeAttribute('data-theme')
})

const node = (key: string) => document.querySelector(`[data-stage="${key}"]`) as HTMLElement
const where = () => window.location.pathname + window.location.search
const popup = () => screen.queryByRole('dialog', { name: /./ })
/** The words a person sees (no screen-reader-only text). */
function visibleText(el: Element): string {
  const copy = el.cloneNode(true) as HTMLElement
  copy.querySelectorAll('.sr-only').forEach((s) => s.remove())
  return copy.textContent ?? ''
}
const showDetails = (box: HTMLElement = document.body) => fireEvent.click(within(box).getByRole('button', { name: 'Show details' }))

/** The page at the address, re-rendered on every address change (as App does). */
function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}

async function mainScreen(path = '/lifecycle?scope=all', replies: Parameters<typeof fakeFetch>[0] = {}) {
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
    // tiny visuals: a sparkline, a variance bar; a share (Order) has none
    expect(node('rfq').querySelector('[data-visual="trend"]')).not.toBeNull()
    expect(node('order').querySelector('[data-visual]')).toBeNull()
    expect(node('planning').querySelector('[data-visual="variance"]')).not.toBeNull()
    // an alert (in words) only where the API sends one
    expect([...document.querySelectorAll('[data-stage] [data-alert]')].map((a) => a.closest('[data-stage]')!.getAttribute('data-stage')))
      .toEqual(['rfq', 'order', 'procurement'])
    // 22-Dec: a short label, no status chip words and no bottom lines - the status is the card's tooltip / screen-reader text
    expect(node('rfq').querySelector('[data-kpi-label]')).toHaveTextContent('Win rate')
    expect(node('planning').querySelector('[data-kpi-label]')!.textContent).toBe('On plan')
    expect(node('delivery').querySelector('[data-kpi-label]')!.textContent).toBe('On time')
    expect(node('rfq').getAttribute('title')).toMatch(/Status: Act now\. 11 RFQ lines open\. Alert: Win rate under 40 %/)
    const words = node('rfq').querySelector('[data-status="act"]') as HTMLElement
    expect(words).toHaveClass('sr-only')
    expect(words).toHaveTextContent(/^Status: Act now\. 11 RFQ lines open\. Alert: Win rate under 40 %/)
    for (const n of OVERVIEW_ALL.stages) {
      const seen = visibleText(node(n.key))
      for (const gone of ['Act now', 'Watch', 'On track', n.status_text]) expect(seen).not.toContain(gone)
    }
    expect(visibleText(node('order'))).not.toContain('914 of 1,000 units invoiced') // the bar's words
    expect(visibleText(node('warranty'))).not.toContain('Warranty claims are not connected.') // the reason is its tooltip
    // the post-sale loop has a small label, no sentence
    expect(document.body.textContent).not.toContain('After delivery: invoice, support and warranty.')
    // no tables on the main screen
    expect(document.querySelectorAll('table')).toHaveLength(0)
  })

  it('a missing value reads "No verified data" with its missing fields - never 0', async () => {
    await mainScreen()
    const warranty = node('warranty')
    expect(warranty.querySelector('[data-kpi-value]')).toHaveTextContent('No verified data')
    expect(warranty.querySelector('[data-kpi-value]')!.textContent).not.toMatch(/\d/)
    expect(warranty.querySelector('[data-missing-fields]')).toHaveAttribute('data-missing-fields', 'claim records|failure category|affected serial')
    expect(warranty.querySelector('[data-status]')!.textContent).toBe('Status: No verified data. Not connected.')
    // the decision summary's missing evidence too (behind "Show details")
    showDetails()
    const have = within(screen.getByRole('list', { name: 'What we have' }))
    expect(have.getByText('Not connected')).toBeInTheDocument()
  })

  it('hides the decision summary until "Show details"; then the cards share the width with it', async () => {
    await mainScreen()
    const body = document.querySelector('[data-lifecycle-body]') as HTMLElement
    expect(screen.queryByRole('complementary', { name: 'Decision summary' })).toBeNull()
    expect(body).toHaveAttribute('data-details', 'hidden')
    expect(body.className).not.toMatch(/_300px/)
    const toggle = screen.getByRole('button', { name: 'Show details' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(screen.getByRole('complementary', { name: 'Decision summary' })).toHaveAttribute('id', 'lifecycle-summary')
    expect(screen.getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-controls', 'lifecycle-summary')
    expect(body.className).toMatch(/@min-\[940px\]:grid-cols-\[minmax\(0,1fr\)_300px\]/)
    fireEvent.click(screen.getByRole('button', { name: 'Hide details' }))
    expect(screen.queryByRole('complementary', { name: 'Decision summary' })).toBeNull()
  })

  it('joins the cards 1 -> 11 with one line in the stage order (the post-sale loop too)', async () => {
    await mainScreen()
    const line = document.querySelector('[data-lifecycle-flow] svg[data-flow-line]') as SVGElement
    expect(line).toHaveAttribute('aria-hidden', 'true')
    const keys = OVERVIEW_ALL.stages.map((n) => n.key)
    expect([...line.querySelectorAll('[data-flow-step]')].map((g) => g.getAttribute('data-flow-step')))
      .toEqual(keys.slice(0, -1).map((k, i) => `${k}>${keys[i + 1]}`))
    for (const g of line.querySelectorAll('[data-flow-step]')) {
      expect(g.querySelector('.lc-flow-base')).not.toBeNull()
      expect(g.querySelector('.lc-flow-run')).toHaveAttribute('marker-end', 'url(#lc-flow-arrow)')
    }
    // the old chevrons between the cards are gone
    expect(document.querySelectorAll('[data-lifecycle-flow] .lucide-chevron-right, [data-lifecycle-flow] .lucide-chevron-left')).toHaveLength(0)
  })

  it('23-Dec: no status dot and no blinking on a card at any status; the words stay for screen readers', async () => {
    const statuses = ['ok', 'watch', 'act', 'open', 'no_data'] as const
    const stages = OVERVIEW_ALL.stages.map((n, i) => ({
      ...n, status: statuses[i % 5], alert: { level: i % 2 ? 'act' as const : 'watch' as const, text: 'Look at this', rule: 'r', basis: 'real' as const },
    }))
    await mainScreen('/lifecycle?scope=all', { [OVERVIEW]: { body: { ...OVERVIEW_ALL, stages } } })
    for (const n of stages) {
      const card = node(n.key)
      expect(card).toHaveClass('lc-card')
      expect(card).not.toHaveAttribute('data-glow')
      expect(card).toHaveAttribute('data-stage-status', n.status) // the strip on top keeps the colour
      expect(card.querySelector('.lc-dot, .lc-dot-core')).toBeNull()
      expect(card.outerHTML).not.toMatch(/animate-|lc-dot/)
      const words = card.querySelectorAll('[data-status]')
      expect(words).toHaveLength(1)
      expect(words[0]).toHaveClass('sr-only')
      expect(words[0]).toHaveTextContent(`Status: ${statusLabel(n.status)}`)
      expect(words[0]).toHaveTextContent('Look at this')
    }
    expect(document.querySelector('[data-lifecycle-page]')!.innerHTML).not.toMatch(/animate-(ping|pulse|bounce)/)
  })

  it('22-Dec redesign: every card has its own stage icon; a trend is an area sparkline, plan a bar, a share has no ring', async () => {
    await mainScreen()
    const icons = OVERVIEW_ALL.stages.map((n) => {
      const icon = node(n.key).querySelector(`[data-stage-icon="${n.key}"]`) as HTMLElement
      expect(icon).toHaveAttribute('aria-hidden', 'true')
      const svg = icon.querySelector('svg')!
      expect(svg).not.toBeNull()
      return svg.getAttribute('class')
    })
    expect(new Set(icons).size).toBe(OVERVIEW_ALL.stages.length) // one icon per stage, none shared
    expect(icons[OVERVIEW_ALL.stages.findIndex((n) => n.key === 'shipment')]).toMatch(/truck/)
    // the share stages (Order, Procurement, Shipment): the label, number and badge only; no ring on any card
    for (const key of ['order', 'procurement', 'shipment']) {
      expect(node(key).querySelector('[data-visual]')).toBeNull()
      expect(node(key).querySelector('[data-kpi-label]')!.textContent).not.toBe('')
      expect(node(key).querySelector('[data-kpi-value]')!.textContent).toMatch(/\d/)
      expect(node(key).querySelector('[data-basis]')).not.toBeNull()
    }
    expect(document.querySelectorAll('[data-stage] .lc-ring, [data-stage] [data-ring-arc], [data-stage] [data-visual="progress"]')).toHaveLength(0)
    // a trend: the smooth line, its soft fill and the end dot
    const spark = node('rfq').querySelector('[data-visual="trend"]') as HTMLElement
    expect(spark.querySelector('[data-spark-line]')!.getAttribute('d')).toMatch(/^M[\d.]+,[\d.]+ C/)
    expect(spark.querySelector('[data-spark-area]')!.getAttribute('fill')).toMatch(/^url\(#lc-spark-[A-Za-z0-9_-]+\)$/)
    expect(spark.querySelector('.lc-spark-dot')).not.toBeNull()
    // actual against plan: the rounded bar, amber over plan (520 h load on 480 h)
    expect(node('planning').querySelector('[data-visual="variance"] .lc-bar-fill')).toHaveAttribute('data-over', 'true')
    // no value: no visual, a quiet rule instead
    expect(node('warranty').querySelector('[data-visual]')).toBeNull()
    expect(node('warranty').querySelector('.lc-empty')).not.toBeNull()
    // the post-sale label is a pill
    expect(document.querySelector('[data-post-sale] [data-loop-pill]')).toHaveTextContent('Post-sale loop')
  })

  it('counts the card numbers up when the page opens; at once with reduced motion', async () => {
    const frames: FrameRequestCallback[] = []
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }))
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => { frames.push(cb); return frames.length })
    vi.stubGlobal('cancelAnimationFrame', () => {})
    await mainScreen()
    const value = () => node('invoice').querySelector('[data-kpi-value]') as HTMLElement
    expect(value()).toHaveAttribute('data-counting')
    expect(value().querySelector('.sr-only')).toHaveTextContent('INR 3.4 Cr') // screen readers: the final text only
    act(() => { for (const t of [0, 350]) frames.splice(0).forEach((f) => f(t)) })
    expect(value()).toHaveAttribute('data-counting')
    expect(value().querySelector('[aria-hidden]')!.textContent).toMatch(/^INR \d\.\d Cr$/)
    act(() => { frames.splice(0).forEach((f) => f(2000)) })
    expect(value()).not.toHaveAttribute('data-counting')
    expect(value().textContent).toBe('INR 3.4 Cr')
    // a missing value never counts
    expect(node('warranty').querySelector('[data-kpi-value]')).not.toHaveAttribute('data-counting')
  })

  it('no count-up with reduced motion', async () => {
    vi.stubGlobal('matchMedia', (q: string) => ({ matches: q.includes('reduce'), media: q, addEventListener() {}, removeEventListener() {} }))
    await mainScreen()
    expect(document.querySelectorAll('[data-counting]')).toHaveLength(0)
    expect(node('rfq').querySelector('[data-kpi-value]')!.textContent).toBe('32.5 %')
  })

  it('shows the decision summary: what we have, what is happening, the ranked next actions', async () => {
    await mainScreen()
    showDetails()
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
    showDetails()
    const page = document.querySelector('[data-lifecycle-page]') as HTMLElement
    expect(page).toHaveAttribute('data-lifecycle-fit')
    expect(page.className).not.toMatch(/overflow-(y-)?(auto|scroll)/)
    expect(document.querySelector('[data-lifecycle-body]')!.className).toMatch(/@min-\[940px\]:grid-cols-\[minmax\(0,1fr\)_300px\]/)
    expect(screen.getByRole('list', { name: 'Lifecycle stages' }).className).toMatch(/@min-\[600px\]:grid-cols-4/)
    expect(within(screen.getByRole('group', { name: 'Data basis' })).getAllByText(/Real|Simulated|Estimated|Predicted|Missing/)).toHaveLength(5)
    expect(document.querySelector('[data-lifecycle-heading] [data-as-of]')).toHaveTextContent('Data as of 2026-12-18')
  })

  it('uses theme colours only (dark mode)', async () => {
    document.documentElement.setAttribute('data-theme', 'dark')
    await mainScreen()
    const classes = [...document.querySelectorAll('[data-lifecycle-page] *')].map((el) => el.getAttribute('class') ?? '').join(' ')
    expect(classes).not.toMatch(/\b(bg-white|text-black|bg-black|text-white|bg-gray-\d+|text-gray-\d+)\b/)
    // 22-Dec: the card's surface, accent and tones are theme variables (--surface, --green ...) in lifecycle.css
    expect(node('rfq')).toHaveClass('lc-card')
  })

  it('an action with a drill target opens its stage at that record', async () => {
    await mainScreen('/lifecycle?scope=all', {
      [`${OVERVIEW}?product=FG00849`]: { body: OVERVIEW_PRODUCT },
      [STAGE('stage=procurement&product=FG00849')]: { body: { ...STAGE_PRODUCTION_PRODUCT, stage: { ...STAGE_PRODUCTION.stage, key: 'procurement', title: 'Procurement' } } },
    })
    showDetails()
    fireEvent.click(document.querySelector('[data-action="1"]') as HTMLElement)
    await waitFor(() => expect(where()).toBe('/lifecycle?product=FG00849&stage=procurement'))
  })

  it('shows an error with Try again', async () => {
    let calls = 0
    fakeFetch({ [OVERVIEW]: () => (calls++ ? { body: OVERVIEW_ALL } : { status: 503, body: { detail: 'The database is not reachable.' } }) })
    renderAt('/lifecycle?scope=all', <Routed />)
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
    renderAt('/lifecycle?scope=all', <Routed />)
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
  it('opens on a click with <= 3 KPIs and one chart; the statements, ML details and source behind "Show details"; Esc closes', async () => {
    const fetch = await mainScreen('/lifecycle?scope=all', { [STAGE('stage=production')]: { body: STAGE_PRODUCTION } })
    fireEvent.click(node('production'))
    expect(where()).toBe('/lifecycle?scope=all&stage=production')
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    expect(fetch).toHaveBeenCalledWith(STAGE('stage=production'), expect.anything())
    expect(dialog.querySelectorAll('[data-kpi]').length).toBeLessThanOrEqual(3)
    expect(dialog.querySelectorAll('[data-primary-chart]')).toHaveLength(1)
    await waitFor(() => expect(lastChart()?.types()).toEqual(['sankey']))
    // 22-Dec: numbers first - no sentences until "Show details"
    expect(dialog.querySelectorAll('[data-statement]')).toHaveLength(0)
    expect(dialog.querySelector('[data-ml-meta]')).toBeNull()
    expect(dialog.querySelector('[data-ml-headline]')).toBeNull()
    expect(dialog.querySelector('[data-kpi="fpy"] [data-kpi-sub]')).toBeNull()
    expect(dialog.querySelector('[data-source-tables]')).toBeNull()
    expect(dialog.querySelector('[data-stage-notes]')).toBeNull()
    expect(dialog.textContent).not.toContain('Simulated operation minutes are not factory cycle times.') // the rule note is never shown
    expect(dialog.querySelector('[data-ml="machine_health"] [data-ml-label]')).toHaveTextContent('Prediction') // the ML numbers stay
    showDetails(dialog)
    expect(within(dialog).getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-expanded', 'true')
    expect(dialog.querySelector('[data-kpi="fpy"] [data-kpi-sub]')).toHaveTextContent('Target 97 %')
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
    expect(dialog.textContent).not.toContain('Simulated operation minutes are not factory cycle times.')
    // the focus is inside; Esc closes and the address drops the stage
    expect(dialog.contains(document.activeElement)).toBe(true)
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(where()).toBe('/lifecycle?scope=all')
  })

  it('a missing KPI shows "Not connected" and its fields; a missing chart shows "No verified data"', async () => {
    await mainScreen('/lifecycle?scope=all&stage=delivery', { [STAGE('stage=delivery')]: { body: STAGE_DELIVERY }, [STAGE('stage=warranty')]: { body: STAGE_WARRANTY } })
    const dialog = await screen.findByRole('dialog', { name: 'Delivery' })
    const verified = await waitFor(() => dialog.querySelector('[data-kpi="verified_delivery"]') as HTMLElement)
    expect(verified.querySelector('[data-kpi-value]')).toHaveTextContent('Not connected')
    expect(verified).not.toHaveTextContent('Missing:') // the fields only with "Show details"
    showDetails(dialog)
    expect(verified).toHaveTextContent('Missing: real dispatch date, carrier, delivery date, proof of delivery.')
    // one badge per basis in the chart's title row, without the series names
    const chartHead = dialog.querySelector('[data-primary-chart] > span') as HTMLElement
    expect([...chartHead.querySelectorAll('[data-basis]')].map((b) => b.getAttribute('data-basis'))).toEqual(['simulated', 'real'])
    expect(dialog.querySelectorAll('[data-series-basis]')).toHaveLength(0)
    // the KPI label keeps no "(simulated)" words - the badge says it
    expect(dialog.querySelector('[data-kpi="on_time"]')!.textContent).toContain('On time')
    expect(visibleText(dialog.querySelector('[data-kpi="on_time"] > span') as HTMLElement)).toBe('On time')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next stage: Invoice' })) // Delivery -> Invoice -> Support -> Warranty
    fireEvent.keyDown(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }), { key: 'ArrowRight' })
    fireEvent.keyDown(within(screen.getByRole('dialog')).getByRole('button', { name: 'Close' }), { key: 'ArrowRight' })
    expect(where()).toBe('/lifecycle?scope=all&stage=warranty')
    const warranty = await screen.findByRole('dialog', { name: 'Warranty' })
    // Next / Previous keep the "Show details" choice
    expect(within(warranty).getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-expanded', 'true')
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
    await mainScreen('/lifecycle?scope=all&stage=costing', { [STAGE('stage=costing')]: { body: costing } })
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
    await mainScreen('/lifecycle?scope=all&stage=costing', { [STAGE('stage=costing')]: { body: costing } })
    const dialog = await screen.findByRole('dialog', { name: 'To Be Costing' })
    const plan = await waitFor(() => dialog.querySelector('[data-chart-plan]') as HTMLElement)
    expect(plan).toHaveTextContent('Planned cost: No verified data')
    expect(plan).not.toHaveTextContent('vs plan')
  })
})

/** 23-Dec: what the owner removed from every stage's popup. */
function expectNoOldViews(dialog: HTMLElement) {
  expect(within(dialog).queryByRole('tablist')).toBeNull()
  expect(within(dialog).queryByRole('tab')).toBeNull()
  expect(within(dialog).queryByRole('tabpanel')).toBeNull()
  for (const gone of ['Overview', 'Details', 'Next stages', 'Go to page', 'KPIs and charts', 'Quality at this stage', 'Machine health and failures'])
    expect(within(dialog).queryByText(gone)).toBeNull()
  expect(dialog.querySelector('[data-insight-launch], [data-open-quality], [data-open-machines], [data-drill-panel]')).toBeNull()
}

describe('Product Lifecycle: one view in the popup (23-Dec), Zoom out keeps the context in the address', () => {
  it.each([
    ['production', 'Production', STAGE_PRODUCTION, 'two'],
    ['delivery', 'Delivery', STAGE_DELIVERY, 'one'],
    ['warranty', 'Warranty', STAGE_WARRANTY, 'one'],
  ] as const)('%s: no tabs, no "KPIs and charts" box; the rest shows and an empty side closes up', async (key, title, reply, columns) => {
    await mainScreen(`/lifecycle?scope=all&stage=${key}`, { [STAGE(`stage=${key}`)]: { body: reply } })
    const dialog = await screen.findByRole('dialog', { name: title })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    expectNoOldViews(dialog)
    expect(dialog.querySelectorAll('[data-kpi]').length).toBeGreaterThan(0)
    expect(dialog.querySelectorAll('[data-primary-chart]')).toHaveLength(1)
    expect(dialog.querySelectorAll('[data-ml]')).toHaveLength(reply.ml.length)
    const body = dialog.querySelector('[data-popup-body]') as HTMLElement
    expect(body).toHaveAttribute('data-popup-body', columns)
    expect(body.children).toHaveLength(columns === 'two' ? 2 : 1)
    expect(/lg:grid-cols-/.test(body.className)).toBe(columns === 'two')
    // "Show details" adds the statements, so the side comes back
    showDetails(dialog)
    expect(body).toHaveAttribute('data-popup-body', 'two')
    expect(dialog.querySelectorAll('[data-statement]')).toHaveLength(3)
    expectNoOldViews(dialog)
  })

  it('the customer parts of a stage stay (segments, suggestions, Explore the customers)', async () => {
    const block = (key: 'segments' | 'cross_sell', title: string) => ({ ...STAGE_PRODUCTION.ml[0], key, title, kind: 'pattern' as const })
    const order = { ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'order', title: 'Order' },
      ml: [block('segments', 'Customer segments'), block('cross_sell', 'Cross-sell suggestions')] } as typeof STAGE_PRODUCTION
    await mainScreen('/lifecycle?scope=all&stage=order', { [STAGE('stage=order')]: { body: order } })
    const dialog = await screen.findByRole('dialog', { name: 'Order' })
    expect(await within(dialog).findByText('Explore the customers')).toBeInTheDocument()
    expect(within(dialog).getByText('Customer segments')).toBeInTheDocument()
    expect(within(dialog).getByText('Cross-sell suggestions')).toBeInTheDocument()
    expect(dialog.querySelectorAll('[data-open-customer-ml]').length).toBeGreaterThan(0)
    expectNoOldViews(dialog)
  })

  it('an old address with a tab or view opens the popup as usual', async () => {
    for (const old of ['tab=down', 'tab=across', 'view=through', 'tab=analysis&quality=production']) {
      await mainScreen(`/lifecycle?scope=all&stage=production&${old}#lc-tab-down`, { [STAGE('stage=production')]: { body: STAGE_PRODUCTION } })
      const dialog = await screen.findByRole('dialog', { name: 'Production' })
      await within(dialog).findByRole('group', { name: 'Key figures' })
      expect(within(dialog).queryByRole('alert')).toBeNull()
      expectNoOldViews(dialog)
      cleanup()
    }
  })

  it('zooms out from a product to all products (the footer and the breadcrumb), the date range stays', async () => {
    await mainScreen('/lifecycle?product=FG00849&from=2026-04-01&stage=production', {
      [`${OVERVIEW}?from=2026-04-01`]: { body: OVERVIEW_ALL },
      [STAGE('stage=production&from=2026-04-01')]: { body: STAGE_PRODUCTION },
      [`${OVERVIEW}?product=FG00849&from=2026-04-01`]: { body: OVERVIEW_PRODUCT },
      [STAGE('stage=production&product=FG00849&from=2026-04-01')]: { body: STAGE_PRODUCTION_PRODUCT },
    })
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    const up = await within(dialog).findByRole('button', { name: 'Zoom out: All products' })
    expect(up).toHaveAttribute('title', VIEW_HINT.up)
    expect(up).toHaveAttribute('aria-description', VIEW_HINT.up)
    const path = within(dialog).getByRole('navigation', { name: 'Scope' })
    expect(path).toHaveTextContent('FG00849')
    expect(within(path).getByRole('button', { name: 'All products' }).getAttribute('title')).toMatch(/^Zoom out: All products\. Return to the wider view/)
    fireEvent.click(up)
    expect(where()).toBe('/lifecycle?scope=all&from=2026-04-01&stage=production')
  })

  it('below the customer order "Zoom out" comes from the drill endpoint, and only that is read', async () => {
    const q = 'product=FG00849&line=382&order_no=PO-1'
    const target = { label: 'Order line 382', sub: null, level: 'order', params: { product: 'FG00849', line: '382' }, kpi: null, record_id: null }
    const fetch = fakeFetch({
      [STAGE(`stage=production&${q}`)]: { body: STAGE_PRODUCTION_PRODUCT },
      [`/api/lifecycle/v2/drill?stage=production&dir=up&${q}`]: { body: { ready: true, error: null, drill: { up: target } } },
    })
    renderAt(`/lifecycle?${q}&stage=production`, <Routed />)
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    fireEvent.click(await within(dialog).findByRole('button', { name: 'Zoom out: Order line 382' }))
    expect(where()).toBe('/lifecycle?product=FG00849&line=382&stage=production')
    const drills = fetch.mock.calls.map(([u]) => String(u)).filter((u) => u.includes('/drill?'))
    expect(drills).toHaveLength(1)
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

describe('Product Lifecycle: Ask AI', () => {
  it('opens from the header (also on a stage without a side column), Back returns; the focus follows; another stage closes it', async () => {
    await mainScreen('/lifecycle?scope=all&stage=delivery', { [STAGE('stage=delivery')]: { body: STAGE_DELIVERY }, [STAGE('stage=invoice')]: { body: STAGE_WARRANTY } })
    const dialog = await screen.findByRole('dialog', { name: 'Delivery' })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    const ask = within(dialog.querySelector('header') as HTMLElement).getByRole('button', { name: 'Ask AI' })
    expect(ask).toHaveAttribute('aria-expanded', 'false')
    expect(ask).toHaveAttribute('title', VIEW_HINT.ask)
    fireEvent.click(ask)
    expect(ask).toHaveAttribute('aria-expanded', 'true')
    expect([...dialog.querySelectorAll('[data-ask-action]')].map((b) => b.textContent)).toEqual(['Explain this KPI', 'What should we check next?'])
    const back = within(dialog).getByRole('button', { name: 'Back' })
    expect(back).toHaveFocus()
    fireEvent.click(back)
    expect(dialog.querySelector('[data-ask-panel]')).toBeNull()
    expect(ask).toHaveFocus()
    expect(dialog.querySelector('[data-popup-body]')).toHaveAttribute('data-popup-body', 'one')
    fireEvent.click(ask)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next stage: Invoice' }))
    await waitFor(() => expect(where()).toBe('/lifecycle?scope=all&stage=invoice'))
    await waitFor(() => expect(document.querySelector('[data-popup-body]')).not.toBeNull())
    expect(document.querySelector('[data-ask-panel]')).toBeNull()
  })

  it('publishes the stage context and asks the page assistant the quick question', async () => {
    const fetch = fakeFetch({
      [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=production')]: { body: STAGE_PRODUCTION },
      '/api/page-help/start': { body: { greeting: 'This page shows the lifecycle.', suggestions: [] } },
      '/api/page-help/suggest': { body: { suggestions: [] } },
      '/api/page-help/ask': { body: { answer: 'First-pass yield is 96.2 % (simulated records).', mode: 'page', suggestions: [], chat_id: null,
        question_id: null, link: null, rows_preview: null, tokens: 10, error: null } },
    })
    renderAt('/lifecycle?scope=all&stage=production', (
      <PageHelpProvider user="asha">
        <Routed />
        <PageHelpWidget me={ASHA} title="Product Lifecycle" />
      </PageHelpProvider>
    ))
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    // the robot is drawn inside the dialog while it is open
    await waitFor(() => expect(dialog.querySelector('[data-page-help-button]')).not.toBeNull())
    await within(dialog).findByRole('group', { name: 'Key figures' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Ask AI' }))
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
    window.history.pushState(null, '', '/lifecycle?scope=all')
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Product Lifecycle' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Product Lifecycle' })).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByRole('list', { name: 'Lifecycle stages' })).toBeInTheDocument()
    // a click opens the popup through the address (Back closes it)
    fakeFetch({ '/api/me': { body: ASHA }, [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=order')]: { body: { ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'order', title: 'Order' } } } })
    fireEvent.click(node('order'))
    expect(await screen.findByRole('dialog', { name: 'Order' })).toBeInTheDocument()
    act(() => { window.history.back() })
    await waitFor(() => expect(where()).toBe('/lifecycle?scope=all'))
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

  it('22-Dec helpers: the count-up text, the short labels, plain words, the badges of a chart and the line path', () => {
    expect(countText('INR 3.4 Cr', 0.5)).toBe('INR 1.7 Cr')
    expect(countText('67,462', 0.5)).toBe('33,731')
    expect(countText('96.2 %', 1)).toBe('96.2 %')
    expect(countText('No verified data', 0.5)).toBeNull()
    expect(shortLabel({ key: 'over_capacity', label: 'Work-centre months over capacity' })).toBe('Over capacity')
    expect(shortLabel({ key: 'new_one', label: 'Lines waiting for a long review' })).toBe('Lines waiting for')
    expect(plainText('On time (simulated) and invoiced by the promised date (real), %')).toBe('On time and invoiced by the promised date, %')
    expect(plainText('Simulated machine data: learned from readings.')).toBe('Machine data: learned from readings.')
    expect(chartBases('simulated', [{ basis: 'simulated' }, { basis: 'real' }])).toEqual(['simulated', 'real'])
    expect(chartBases('mixed', [{ basis: 'estimated' }, { basis: 'predicted' }])).toEqual(['estimated', 'predicted'])
    expect(chartBases('real', [])).toEqual(['real'])
    const card = (x: number, y: number) => ({ x, y, w: 100, h: 60 })
    expect(linkPath(card(0, 0), card(124, 0))).toBe('M100,30 H124') // along a row
    expect(linkPath(card(124, 80), card(0, 80))).toBe('M124,110 H100') // the post-sale loop runs back to the left
    expect(linkPath(card(372, 0), card(372, 80))).toBe('M422,60 V80') // straight down (Delivery -> Invoice)
    // the wrap to the next row, with rounded corners (radius: half the gap)
    expect(linkPath(card(372, 0), card(0, 80))).toBe('M422,60 V60 Q422,70 412,70 H60 Q50,70 50,80 V80')
    expect(linkPath(card(0, 0), card(372, 100))).toBe('M50,60 V68 Q50,80 62,80 H410 Q422,80 422,92 V100') // radius at most 12
    // the loop's return from Warranty into the pill on its left; none when they are not side by side
    expect(loopPath(card(124, 80), { x: 20, y: 100, w: 60, h: 20 })).toBe('M124,110 C109.3,125 94.7,125 80,110')
    expect(loopPath(card(124, 80), { x: 20, y: 200, w: 60, h: 20 })).toBeNull()
  })

  it('draws the sparkline in pieces around a gap, each a smooth line that stays between its values', () => {
    expect(sparkPieces([{ value: 1 }, { value: 2 }, { value: null }, { value: 3 }, { value: 4 }])).toHaveLength(2)
    expect(sparkPieces([{ value: 1 }])).toEqual([])
    const d = smoothPath([[0, 20], [50, 10], [100, 10]])
    expect(d.startsWith('M0,20 C')).toBe(true)
    expect(d.match(/C/g)).toHaveLength(2)
    const ys = d.replace(/[MC]/g, ' ').trim().split(/\s+/).map((p) => Number(p.split(',')[1]))
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(10) // monotone: no swing above the flat end
    expect(smoothPath([[0, 1]])).toBe('')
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
