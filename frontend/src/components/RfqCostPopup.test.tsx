// 22-Dec: the RFQ cost estimate popup of the Product Lifecycle page (RfqCostPopup.tsx, opened from the RFQ stage popup):
// the KPI tiles with their basis badges (a missing value never reads 0), the charts (cost-heads donut, bars), the RFQ
// rows, drill down (a product / result bar, an RFQ row, a line), drill up (Zoom out, the breadcrumb), drill across (the
// product's RFQs, To Be Costing), drill through (a part -> the Cost Estimator; never a removed page), "Data unavailable"
// with the reason, the error, no demo / simulated / synthetic words outside the badges, the option builders, and the
// To Be Costing composition's missing note under the chart (owner feedback 22-Dec).
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readColours } from '../charts/chartOption'
import { rfqCostChartLabel, rfqCostClickKey, rfqCostOption } from '../charts/rfqCostOption'
import type { LifecycleStageReply } from '../lifecycleTypes'
import { useRouter } from '../router'
import { charts } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { OVERVIEW_ALL, STAGE_PRODUCTION } from '../test/lifecycleReplies'
import { RFQ_COST_ALL, RFQ_COST_LINE, RFQ_COST_OPEN, RFQ_COST_PRODUCT, RFQ_COST_RFQ } from '../test/rfqCostReplies'
import { renderAt } from '../test/render'
import LifecyclePage from './LifecyclePage'
import { PRICE_LABELS } from '../test/priceWords'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const OVERVIEW = '/api/lifecycle/v2/overview'
const STAGE = (q: string) => `/api/lifecycle/v2/stage?${q}`
const COST = (q = '') => `/api/lifecycle/v2/rfq-cost${q ? `?${q}` : ''}`
const RFQ = 'RFQ-2627-000001'
const BANNED = /\b(demo|simulated|synthetic)\b/i

const STAGE_RFQ: LifecycleStageReply = {
  ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'rfq', title: 'RFQ' }, ml: [],
}
const STAGE_COSTING: LifecycleStageReply = {
  ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'costing', title: 'To Be Costing' }, ml: [],
  chart: {
    type: 'composition', title: 'Cost per finished unit from the BOM and the STEP estimate', unit: 'inr', basis: 'estimated',
    parts: [{ label: 'Purchased parts (BOM standard cost)', value: 6755.63, basis: 'simulated' },
      { label: 'Machining of 3 STEP parts (Cost Estimator)', value: 4982.48, basis: 'estimated' }],
    total: 11738.11, price: 145000, margin_pct: 91.9,
    missing: { reason: 'No production-order cost is recorded for this order line.', fields: ['production-order cost per unit', 'freight cost'] },
  },
}

afterEach(() => { charts.length = 0 })

const where = () => window.location.pathname + window.location.search

function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}

/** The page with the RFQ stage open, then the cost estimate popup opened. */
async function openCost(replies: Parameters<typeof fakeFetch>[0] = {}) {
  const fetch = fakeFetch({
    [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=rfq')]: { body: STAGE_RFQ }, [COST()]: { body: RFQ_COST_ALL }, ...replies,
  })
  renderAt('/lifecycle?scope=all&stage=rfq', <Routed />)
  const open = await waitFor(() => {
    const button = document.querySelector('[data-rfq-cost-open]') as HTMLElement | null
    expect(button).not.toBeNull()
    return button!
  })
  fireEvent.click(open)
  const dialog = await screen.findByRole('dialog', { name: 'RFQ cost estimate from STEP files' })
  await waitFor(() => expect(dialog.querySelector('[data-rfq-body]')).not.toBeNull())
  return { fetch, dialog }
}

/** The fake chart drawn in the card of a chart key. */
function chartOf(key: string) {
  const found = charts.filter((c) => !c.disposed && c.dom.closest(`[data-rfq-cost-chart="${key}"]`))
  return found[found.length - 1]
}

async function clickBar(key: string, dataIndex = 0) {
  await waitFor(() => expect(chartOf(key)?.option).toBeTruthy(), { timeout: 8000 })
  const handler = chartOf(key).on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
  act(() => handler({ dataIndex }))
}

function shownText(box: HTMLElement): string {
  const copy = box.cloneNode(true) as HTMLElement
  copy.querySelectorAll('[data-basis]').forEach((b) => b.remove())
  return copy.textContent ?? ''
}

describe('RFQ cost estimate popup', () => {
  it('opens from the RFQ stage with the KPI tiles, their badges and the charts', async () => {
    const { fetch, dialog } = await openCost()
    expect(fetch).toHaveBeenCalledWith(COST(), expect.anything())
    const tiles = dialog.querySelectorAll('[data-kpi]')
    expect([...tiles].map((t) => t.getAttribute('data-kpi'))).toEqual(['rfqs', 'covered', 'coverage', 'estimate', 'per_unit', 'share'])
    expect(within(tiles[0] as HTMLElement).getByText('Simulated')).toBeInTheDocument()
    expect(within(tiles[3] as HTMLElement).getByText('Estimated')).toBeInTheDocument()
    // a missing value never reads 0
    const share = dialog.querySelector('[data-kpi="share"]') as HTMLElement
    expect(share.querySelector('[data-kpi-value]')!.textContent).toBe('No verified data')
    expect(share.querySelector('[data-basis]')).toHaveAttribute('data-basis', 'missing')
    for (const key of ['heads', 'products', 'status', 'parts']) {
      expect(dialog.querySelector(`[data-rfq-chart="${key}"] [data-basis]`)).not.toBeNull()
    }
    await waitFor(() => expect(chartOf('heads')?.types()).toEqual(['pie']), { timeout: 8000 })
    expect(chartOf('products').types()).toEqual(['bar'])
    // the RFQ rows: an estimate with its badge, or "Data unavailable - <reason>"
    const rows = dialog.querySelectorAll('[data-rfq]')
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('INR 8,736.86')
    expect(rows[1].textContent).toContain('Data unavailable - no manufacturing bill of materials for this product')
    // 22-Dec: the "Not estimated" box and the model line only with "Show details"
    expect(dialog.querySelector('[data-rfq-unavailable]')).toBeNull()
    expect(dialog.querySelector('[data-rfq-model]')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show details' }))
    expect(dialog.querySelector('[data-rfq-unavailable]')!.textContent).toContain('Data unavailable')
    expect(dialog.querySelector('[data-rfq-model]')!.textContent).toContain('STEP-Based ML Estimate')
  })

  it('drills down to an RFQ and a line, then up again', async () => {
    const { fetch, dialog } = await openCost({
      [COST(`rfq=${RFQ}`)]: { body: RFQ_COST_RFQ }, [COST(`rfq=${RFQ}&rfq_line=1`)]: { body: RFQ_COST_LINE },
    })
    fireEvent.click(dialog.querySelector(`[data-rfq="${RFQ}"]`)!)
    await waitFor(() => expect(dialog.querySelector('[data-rfq-lines]')).not.toBeNull())
    expect(fetch).toHaveBeenCalledWith(COST(`rfq=${RFQ}`), expect.anything())
    expect(dialog.querySelector('[data-rfq-line="2"]')!.textContent).toContain("Data unavailable - no part of this product's bill of materials has a STEP file")
    expect(dialog.querySelector('[data-kpi="ml_total"] [data-basis]')).toHaveAttribute('data-basis', 'predicted')
    fireEvent.click(dialog.querySelector('[data-rfq-line="1"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-rfq-parts]')).not.toBeNull())
    const part = dialog.querySelector('[data-rfq-part="RM0001"]') as HTMLAnchorElement
    expect(part.getAttribute('href')).toBe('/cost?part=RM0001')
    expect(part.textContent).toContain('RM0001_revA.step')
    // one badge per basis (no series names); a "mixed" chart shows its series' bases
    expect([...dialog.querySelector('[data-rfq-chart="rule_vs_ml"] > span')!.querySelectorAll('[data-basis]')].map((b) => b.getAttribute('data-basis')))
      .toEqual(['estimated', 'predicted'])
    expect([...dialog.querySelectorAll('[data-rfq-crumbs] li')].map((li) => li.textContent)).toEqual(['All products', RFQ, 'Line 1'])
    fireEvent.click(dialog.querySelector('[data-rfq-up]')!)
    await waitFor(() => expect(dialog.querySelector('[data-rfq-lines]')).not.toBeNull())
    fireEvent.click(within(dialog.querySelector('[data-rfq-crumbs]') as HTMLElement).getByText('All products'))
    await waitFor(() => expect(dialog.querySelector('[data-rfq-list]')).not.toBeNull())
  })

  it('drills down from a chart bar and the result filter', async () => {
    const { fetch, dialog } = await openCost({
      [COST('product=FG00849')]: { body: RFQ_COST_PRODUCT }, [COST('status=Open')]: { body: RFQ_COST_OPEN },
    })
    await clickBar('status', 1)
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(COST('status=Open'), expect.anything()))
    await waitFor(() => expect(dialog.querySelector('[data-status-filter="Open"]')).toHaveAttribute('aria-pressed', 'true'))
    fireEvent.click(dialog.querySelector('[data-status-filter="all"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-rfq-chart="products"]')).not.toBeNull())
    await clickBar('products')
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(COST('product=FG00849'), expect.anything()))
    await waitFor(() => expect(dialog.querySelector('[data-rfq-chart="products"]')).toBeNull())
    expect([...dialog.querySelectorAll('[data-rfq-crumbs] li')].map((li) => li.textContent)).toEqual(['All products', 'FG00849'])
    fireEvent.click(dialog.querySelector('[data-rfq-up]')!) // the server's way up: all products
    await waitFor(() => expect(dialog.querySelector('[data-rfq-chart="products"]')).not.toBeNull())
  })

  it('drills across to the To Be Costing stage and the product, through to the Cost Estimator only', async () => {
    const { dialog } = await openCost({ [COST(`rfq=${RFQ}`)]: { body: RFQ_COST_RFQ }, [COST('product=FG00849')]: { body: RFQ_COST_PRODUCT } })
    const links = [...dialog.querySelectorAll('[data-rfq-through] a')].map((a) => a.getAttribute('href'))
    expect(links).toEqual(['/cost?part=RM0001']) // the removed page is never a link
    fireEvent.click(dialog.querySelector(`[data-rfq="${RFQ}"]`)!)
    await waitFor(() => expect(dialog.querySelector('[data-rfq-across-target="FG00849"]')).not.toBeNull())
    fireEvent.click(dialog.querySelector('[data-rfq-across-target="FG00849"]')!)
    await waitFor(() => expect([...dialog.querySelectorAll('[data-rfq-crumbs] li')].map((li) => li.textContent)).toEqual(['All products', 'FG00849']))
    fireEvent.click(dialog.querySelector('[data-rfq-across-target="costing"]')!)
    await waitFor(() => expect(where()).toBe('/lifecycle?scope=all&stage=costing'))
  })

  it('a part bar opens the part in the Cost Estimator', async () => {
    await openCost()
    await clickBar('parts')
    await waitFor(() => expect(where()).toBe('/cost?part=RM0001'))
  })

  it('has no demo / simulated / synthetic words outside the badges', async () => {
    const { dialog } = await openCost()
    expect(BANNED.test(shownText(dialog))).toBe(false)
    expect(dialog.textContent).not.toMatch(PRICE_LABELS)
  })

  it('shows the server message when the estimate cannot be read', async () => {
    fakeFetch({
      [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=rfq')]: { body: STAGE_RFQ },
      [COST()]: { status: 503, body: { detail: 'The lifecycle records (MySQL) can\'t be read right now - please try again in a minute.' } },
    })
    renderAt('/lifecycle?scope=all&stage=rfq', <Routed />)
    const open = await waitFor(() => { const b = document.querySelector('[data-rfq-cost-open]'); expect(b).not.toBeNull(); return b as HTMLElement })
    fireEvent.click(open)
    const alert = await waitFor(() => { const a = document.querySelector('[data-rfq-error]'); expect(a).not.toBeNull(); return a as HTMLElement })
    expect(alert.textContent).toContain("can't be read right now")
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('the To Be Costing composition keeps its chart and shows what is missing under it', async () => {
    fakeFetch({ [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=costing')]: { body: STAGE_COSTING } })
    renderAt('/lifecycle?scope=all&stage=costing', <Routed />)
    const card = await waitFor(() => { const c = document.querySelector('[data-primary-chart="composition"]'); expect(c).not.toBeNull(); return c as HTMLElement })
    expect(card.querySelector('[data-chart-missing]')).toBeNull()
    expect(card.querySelector('[data-missing-fields]')).toBeNull() // 22-Dec: the missing note with "Show details"
    fireEvent.click(within(screen.getByRole('dialog', { name: 'To Be Costing' })).getByRole('button', { name: 'Show details' }))
    expect(card.querySelector('[data-missing-fields]')).toHaveAttribute('data-missing-fields', 'production-order cost per unit|freight cost')
    expect(document.querySelector('[data-rfq-cost-open]')).toBeNull() // the cost estimate button is the RFQ stage's
  })
})

describe('RFQ cost chart options', () => {
  const colours = readColours('light')
  it('draws the cost heads as a donut with the total and the bars with the Lifecycle builder', () => {
    const donut = RFQ_COST_ALL.charts[0]
    const option = rfqCostOption(donut, colours) as { series: { type: string; data: unknown[] }[]; title: { text: string } }
    expect(option.series[0].type).toBe('pie')
    expect(option.series[0].data).toHaveLength(3)
    expect(option.title.text).toContain('INR')
    const bars = rfqCostOption(RFQ_COST_ALL.charts[2], colours) as { series: { type: string }[] }
    expect(bars.series.map((s) => s.type)).toEqual(['bar'])
    expect(rfqCostChartLabel(donut)).toContain('Material')
    expect(rfqCostClickKey(RFQ_COST_ALL.charts[2], { dataIndex: 1 })).toBe('Open')
    expect(rfqCostClickKey(donut, { dataIndex: 0 })).toBe('')
  })
})
