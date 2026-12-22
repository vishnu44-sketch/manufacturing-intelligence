// 22-Dec: the machine and quality popups of the Product Lifecycle page (LifecycleInsightLaunch.tsx ->
// LifecycleMachinesPopup.tsx / LifecycleQualityPopup.tsx, opened from a stage popup): the KPI tiles with their badges,
// the charts, drill down (a chart bar / point, a row), drill up (a crumb, Back), drill across (another machine, a
// production order on this page, another stage's quality, the record's stage), drill through (Machine Health /
// Knowledge graph only, never a removed page), "Data unavailable" with the reason, the error, the related data note,
// no demo / simulated / synthetic words outside the badges, and the option builders.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readColours } from '../charts/chartOption'
import { insightChartLabel, insightClickKey, insightOption } from '../charts/lifecycleInsightOption'
import type { LifecycleStageReply } from '../lifecycleTypes'
import { useRouter } from '../router'
import { charts } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import {
  MACHINES_ALARM, MACHINES_ALL, MACHINES_MC01, QUALITY_CODE, QUALITY_INVOICE, QUALITY_PRODUCTION, QUALITY_RECORD, QUALITY_UNAVAILABLE,
} from '../test/lifecycleInsightReplies'
import { OVERVIEW_ALL, STAGE_PRODUCTION } from '../test/lifecycleReplies'
import { renderAt } from '../test/render'
import LifecyclePage from './LifecyclePage'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const OVERVIEW = '/api/lifecycle/v2/overview'
const STAGE = (q: string) => `/api/lifecycle/v2/stage?${q}`
const MACHINES = (q = '') => `/api/lifecycle/v2/machines${q ? `?${q}` : ''}`
const QUALITY = (q: string) => `/api/lifecycle/v2/quality?${q}`
const BANNED = /\b(demo|simulated|synthetic)\b/i
const STAGE_WARRANTY: LifecycleStageReply = {
  ...STAGE_PRODUCTION, stage: { ...STAGE_PRODUCTION.stage, key: 'warranty', title: 'Warranty' }, ml: [],
}

afterEach(() => { charts.length = 0 })

const where = () => window.location.pathname + window.location.search

function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}

async function openFrom(stage: string, button: string, title: string, replies: Parameters<typeof fakeFetch>[0]) {
  const fetch = fakeFetch({
    [OVERVIEW]: { body: OVERVIEW_ALL }, [STAGE('stage=production')]: { body: STAGE_PRODUCTION },
    [STAGE('stage=warranty')]: { body: STAGE_WARRANTY }, ...replies,
  })
  renderAt(`/lifecycle?stage=${stage}`, <Routed />)
  const open = await waitFor(() => {
    const found = document.querySelector(button) as HTMLElement | null
    expect(found).not.toBeNull()
    return found!
  })
  fireEvent.click(open)
  const dialog = await screen.findByRole('dialog', { name: title }, { timeout: 8000 }) // the popup loads lazily
  return { fetch, dialog }
}

const openMachines = (replies: Parameters<typeof fakeFetch>[0] = {}) =>
  openFrom('production', '[data-open-machines]', 'Machine health and failure prediction', { [MACHINES()]: { body: MACHINES_ALL }, ...replies })
const openQuality = (replies: Parameters<typeof fakeFetch>[0] = {}) =>
  openFrom('production', '[data-open-quality="production"]', 'Production quality', { [QUALITY('stage=production')]: { body: QUALITY_PRODUCTION }, ...replies })

function chartOf(key: string) {
  const found = charts.filter((c) => !c.disposed && c.dom.closest(`[data-insight-chart="${key}"]`))
  return found[found.length - 1]
}

async function clickChart(key: string, dataIndex = 0) {
  await waitFor(() => expect(chartOf(key)?.option).toBeTruthy(), { timeout: 8000 })
  const handler = chartOf(key).on.mock.calls.find(([name]) => name === 'click')![1] as (p: unknown) => void
  act(() => handler({ dataIndex, componentType: 'series' }))
}

function shownText(box: HTMLElement): string {
  const copy = box.cloneNode(true) as HTMLElement
  copy.querySelectorAll('[data-basis]').forEach((b) => b.remove())
  return copy.textContent ?? ''
}

const level = (dialog: HTMLElement, attr: string) => waitFor(() => {
  const body = dialog.querySelector(`[${attr}]`)
  expect(body).not.toBeNull()
  return body!.getAttribute(attr)
})

describe('machine health and failures popup', () => {
  it('opens from the Production stage with KPI tiles, badges, the charts and the machine cards', async () => {
    const { fetch, dialog } = await openMachines()
    expect(fetch).toHaveBeenCalledWith(MACHINES(), expect.anything())
    await waitFor(() => expect(dialog.querySelectorAll('[data-kpi]')).toHaveLength(6))
    expect(within(dialog.querySelector('[data-kpi="at_risk"]') as HTMLElement).getByText('Predicted')).toBeInTheDocument()
    expect(dialog.querySelector('[data-chart-card="health"] [data-basis]')).not.toBeNull()
    await waitFor(() => expect(chartOf('failures')?.types()).toEqual(['pie']), { timeout: 8000 })
    expect(chartOf('health').types()).toEqual(['bar'])
    expect(dialog.querySelectorAll('[data-insight-row^="machine-"]')).toHaveLength(2)
    // through: Machine Health only; the removed page's link is dropped
    const through = [...dialog.querySelectorAll('[data-through]')].map((a) => a.getAttribute('href'))
    expect(through).toEqual(['/maintenance'])
    expect(shownText(dialog)).not.toMatch(BANNED)
  })

  it('drills down machine -> anomaly, across to another machine and a production order, and up again', async () => {
    const { fetch, dialog } = await openMachines({
      [MACHINES('machine=MC01')]: { body: MACHINES_MC01 },
      [MACHINES('machine=MC01&run=R0099&alarm=A-R0099-4719')]: { body: MACHINES_ALARM },
      [MACHINES('machine=MC03')]: { body: { ...MACHINES_MC01, title: 'MC03', machines: MACHINES_MC01.machines } },
    })
    await clickChart('health', 0)
    expect(await level(dialog, 'data-machines-level')).toBe('machine')
    expect(fetch).toHaveBeenCalledWith(MACHINES('machine=MC01'), expect.anything())
    expect(dialog.querySelector('[data-insight-crumbs]')!.textContent).toContain('All machines')
    expect(dialog.querySelector('[data-across-machine="MC03"]')).not.toBeNull()
    // the anomaly row -> the alarm level with the window shaded on the readings
    fireEvent.click(dialog.querySelector('[data-insight-row="alarm-A-R0099-4719"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-machines-level="alarm"]')).not.toBeNull())
    await waitFor(() => expect(chartOf('sensors')?.option).toBeTruthy(), { timeout: 8000 })
    const line = chartOf('sensors').option!.series[0]
    expect(line.markArea.data[0][0].xAxis).toBe(1)
    expect(line.markPoint.data).toHaveLength(2)
    expect(line.markLine.data[0].yAxis).toBe(10)
    expect(dialog.querySelector('[data-kpi="review"] [data-kpi-value]')!.textContent).toBe('Not reviewed yet')
    expect(dialog.querySelector('[data-insight-row="event-121"]')).not.toBeNull()
    // up: Back -> the machine
    fireEvent.click(dialog.querySelector('[data-insight-back]')!)
    await waitFor(() => expect(dialog.querySelector('[data-machines-level="machine"]')).not.toBeNull())
    // across: a production order of the work centre -> the Production stage of this page for that order
    fireEvent.click(dialog.querySelector('[data-insight-row="order-PO-TP-0313-RT"]')!)
    await waitFor(() => expect(where()).toContain('order_no=PO-TP-0313-RT'))
    expect(where()).toContain('stage=production')
    expect(screen.queryByRole('dialog', { name: /Machine health and failure prediction/ })).toBeNull()
  })

  it('shows the error and tries again', async () => {
    const { dialog } = await openMachines({ [MACHINES()]: { status: 503, body: { ready: false, detail: 'The database cannot be reached right now.' } } })
    const alert = await within(dialog).findByRole('alert')
    expect(alert.textContent).toContain('cannot be reached')
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})

describe('quality popup', () => {
  it('opens from a stage with the KPI tiles, the Pareto and drills down to a defect code and an NC', async () => {
    const { fetch, dialog } = await openQuality({
      [QUALITY('stage=production&code=TRN-01')]: { body: QUALITY_CODE },
      [QUALITY('stage=production&code=TRN-01&record=NC-43438')]: { body: QUALITY_RECORD },
    })
    expect(await level(dialog, 'data-quality-level')).toBe('stage')
    expect(fetch).toHaveBeenCalledWith(QUALITY('stage=production'), expect.anything())
    expect([...dialog.querySelectorAll('[data-kpi]')].map((t) => t.getAttribute('data-kpi'))).toEqual(['first_pass', 'ncs', 'ppm', 'top_defect'])
    await waitFor(() => expect(chartOf('codes')?.types()).toEqual(['bar', 'line']), { timeout: 8000 })
    expect(chartOf('codes').option!.yAxis[1].max).toBe(100)
    expect(shownText(dialog)).not.toMatch(BANNED)
    // down: a Pareto bar -> the code
    await clickChart('codes', 0)
    await waitFor(() => expect(dialog.querySelector('[data-quality-level="code"]')).not.toBeNull())
    // down: a record row -> the NC with its facts, trace and its stage on this page
    fireEvent.click(dialog.querySelector('[data-insight-row="item-NC-43438"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-quality-level="record"]')).not.toBeNull())
    expect(dialog.querySelector('[data-quality-detail]')!.textContent).toContain('2026-09-02 10:15')
    expect(dialog.querySelector('[data-through="graph"]')).toHaveAttribute('href', '/graph?trace=nc%3ANC-43438')
    const crumbs = dialog.querySelectorAll('[data-insight-crumbs] li')
    expect([...crumbs].slice(0, 3).map((c) => c.textContent)).toEqual(['Production quality', 'TRN-01', 'NC-43438'])
    // up: the first crumb -> the stage again
    fireEvent.click(within(crumbs[0] as HTMLElement).getByRole('button'))
    await waitFor(() => expect(dialog.querySelector('[data-quality-level="stage"]')).not.toBeNull())
  })

  it('drills across to the record stage on this page and to another stage quality with its related data', async () => {
    const { dialog } = await openQuality({
      [QUALITY('stage=production&code=TRN-01')]: { body: QUALITY_CODE },
      [QUALITY('stage=production&code=TRN-01&record=NC-43438')]: { body: QUALITY_RECORD },
      [QUALITY('stage=invoice')]: { body: QUALITY_INVOICE },
    })
    await level(dialog, 'data-quality-level')
    fireEvent.click(dialog.querySelector('[data-quality-stage="invoice"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-quality-related]')).not.toBeNull())
    expect(dialog.querySelector('[data-quality-related]')!.textContent).toContain('Missing: return reason code')
    expect(within(dialog.querySelector('[data-kpi="cn_lines"]') as HTMLElement).getByText('Real')).toBeInTheDocument()
    fireEvent.click(dialog.querySelector('[data-insight-back]')!)
    await waitFor(() => expect(dialog.querySelector('[data-quality-level="stage"]')).not.toBeNull())
    expect(dialog.querySelector('[data-quality-stage="production"]')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(dialog.querySelector('[data-insight-row="item-TRN-01"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-quality-level="code"]')).not.toBeNull())
    fireEvent.click(dialog.querySelector('[data-insight-row="item-NC-43438"]')!)
    await waitFor(() => expect(dialog.querySelector('[data-insight-row="lifecycle-production"]')).not.toBeNull())
    fireEvent.click(dialog.querySelector('[data-insight-row="lifecycle-production"]')!)
    await waitFor(() => expect(where()).toContain('order_no=PO-GC-4354'))
  })

  it('a work-centre bar traces it in the Knowledge graph', async () => {
    const { dialog } = await openQuality()
    await level(dialog, 'data-quality-level')
    await clickChart('wc', 0)
    await waitFor(() => expect(where()).toBe('/graph?trace=work_centre%3ACNC-MC02'))
  })

  it('says Data unavailable with the reason when nothing exists', async () => {
    const { dialog } = await openFrom('warranty', '[data-open-quality="warranty"]', 'Warranty quality',
      { [QUALITY('stage=warranty')]: { body: QUALITY_UNAVAILABLE } })
    await waitFor(() => expect(dialog.querySelector('[data-quality-unavailable]')).not.toBeNull())
    expect(dialog.querySelector('[data-quality-unavailable]')!.textContent).toBe('Data unavailable - No warranty claim in this scope.')
    expect(document.querySelector('[data-open-machines]')).toBeNull() // the machine popup belongs to Production
  })
})

describe('insight chart options', () => {
  const colours = readColours('light')
  it('draws a Pareto with the cumulative line, a readings chart with markers and gives the click keys', () => {
    const pareto = QUALITY_PRODUCTION.charts[0]
    const option = insightOption(pareto, colours) as { series: { type: string; yAxisIndex?: number }[] }
    expect(option.series.map((s) => s.type)).toEqual(['bar', 'line'])
    expect(option.series[1].yAxisIndex).toBe(1)
    expect(insightClickKey(pareto, { dataIndex: 1, componentType: 'series' })).toBe('DIM-09')
    expect(insightClickKey(pareto, { dataIndex: 0, componentType: 'markLine' })).toBe('')
    const runs = MACHINES_MC01.charts[0]
    const r = insightOption(runs, colours) as { yAxis: unknown[]; series: { markPoint?: { data: unknown[] } }[] }
    expect(r.yAxis).toHaveLength(2)
    expect(r.series[0].markPoint!.data).toHaveLength(1)
    expect(insightClickKey(runs, { dataIndex: 1 })).toBe('R0099')
    expect(insightClickKey(MACHINES_ALL.charts[1], { dataIndex: 0 })).toBe('') // a donut without a drill
    expect(insightChartLabel(pareto)).toContain('TRN-01 8,482 (cumulative 62.9 %)')
    const measures = { type: 'measures' as const, key: 'm', title: 'Measured values', unit: 'count', basis: 'simulated' as const,
      points: [{ label: 'Flow', unit: 'L/min', value: 18.2, nominal: 20, low: 19, high: 21, result: 'Fail' }] }
    const m = insightOption(measures, colours) as { series: { type: string; data: unknown[] }[] }
    expect(m.series.map((s) => s.type)).toEqual(['bar', 'bar', 'scatter'])
    expect(m.series[1].data).toEqual([2])
  })
})
