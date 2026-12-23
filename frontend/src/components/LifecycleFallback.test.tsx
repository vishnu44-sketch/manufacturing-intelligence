// 22-Dec: an open customer order line's empty stages show the product's history (portal/lifecycle_fallback.py): the
// note line on the stage card and in the popup, the product's KPIs / chart with their basis badges, the neutral
// "Not reached yet" status (never "Act now" for a stage not reached), and the picker's "Open - in progress" mark.
// No demo / synthetic words in the UI.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { charts } from '../test/fakeEcharts'
import { fakeFetch } from '../test/fakeFetch'
import { OVERVIEW_ALL, SEARCH_PUMP, STAGE_PRODUCTION } from '../test/lifecycleReplies'
import { renderAt } from '../test/render'
import { useRouter } from '../router'
import type { LifecycleFallback, LifecycleNode, LifecycleOverview, LifecycleSearch, LifecycleStageReply } from '../lifecycleTypes'
import LifecyclePage from './LifecyclePage'
import { FallbackNote, OPEN_LINE_LABEL, progressMark } from './LifecycleFallback'
import { statusLabel } from './lifecycleData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

afterEach(() => { charts.length = 0 })

const OVERVIEW = '/api/lifecycle/v2/overview'
const NOTE = "This order is open (ordered 29 Oct 2026, promised 31 Oct 2026) - showing FG00849's past orders."
const FALLBACK: LifecycleFallback = {
  level: 'product', product: 'FG00849', reason: 'No production order records for sales order 7899 (FY 2627) line 99.',
  note: NOTE, line_status: 'Open', ordered: '2026-10-29', promised: '2026-10-31', late: false,
  product_alert: { level: 'act', text: 'Scrap 2.6 % - above the 2 % target', rule: 'scrap > 2 %', basis: 'simulated' },
}
const LATER = ['planning', 'production', 'shipment', 'delivery', 'invoice', 'support', 'warranty']
const SCOPE_LINE = {
  ...OVERVIEW_ALL.scope!, level: 'order' as const, title: 'Sales order 7899 (FY 2627), line 99 - FG00849 Trochoid pump',
  params: { line: '99' },
}
const OVERVIEW_LINE: LifecycleOverview = {
  ...OVERVIEW_ALL, scope: SCOPE_LINE,
  stages: OVERVIEW_ALL.stages.map((n): LifecycleNode => LATER.includes(n.key)
    ? { ...n, status: 'open', alert: null, fallback: FALLBACK, status_text: 'FG00849 history: yield 96.2 %' }
    : { ...n, fallback: null }),
}
const STAGE_LINE: LifecycleStageReply = {
  ...STAGE_PRODUCTION, scope: SCOPE_LINE,
  stage: { ...STAGE_PRODUCTION.stage, status: 'open', status_text: 'FG00849 history: yield 96.2 %' },
  notes: [NOTE, ...STAGE_PRODUCTION.notes], fallback: FALLBACK,
}

function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}

const card = (key: string) => document.querySelector(`[data-stage="${key}"]`) as HTMLElement

describe('Product Lifecycle: the product history of an open order line', () => {
  it('shows the note, the product KPI and "Not reached yet" on the cards of the stages the line has not reached', async () => {
    fakeFetch({ [`${OVERVIEW}?line=99`]: { body: OVERVIEW_LINE } })
    renderAt('/lifecycle?line=99', <Routed />)
    await waitFor(() => expect(card('production')).not.toBeNull())
    for (const key of LATER) {
      const c = card(key)
      expect(c.getAttribute('data-stage-status')).toBe('open')
      expect(c.querySelector('[data-fallback-note="FG00849"]')).toHaveTextContent(NOTE)
      expect(c).toHaveTextContent('Not reached yet')
      expect(c).not.toHaveTextContent('Act now')
    }
    expect(card('production').querySelector('[data-kpi-value]')).toHaveTextContent('96.2 %')
    expect(card('order').querySelector('[data-fallback-note]')).toBeNull()       // the line's own records: no note
    expect(document.body.textContent).not.toMatch(/demo|synthetic/i)
  })

  it('shows the note with the line\'s reason, the product KPIs and the chart in the popup', async () => {
    fakeFetch({
      [`${OVERVIEW}?line=99`]: { body: OVERVIEW_LINE },
      '/api/lifecycle/v2/stage?stage=production&line=99': { body: STAGE_LINE },
    })
    renderAt('/lifecycle?line=99&stage=production', <Routed />)
    const dialog = await screen.findByRole('dialog', { name: /Production/ })
    await waitFor(() => expect(within(dialog).getByRole('group', { name: 'Key figures' })).toBeInTheDocument())
    // 22-Dec: one short line first; the line's reason with "Show details"
    expect(dialog.querySelector('header [data-fallback-note="FG00849"]')).toHaveTextContent(NOTE)
    expect(dialog.querySelector('header [data-fallback-note="FG00849"]')).not.toHaveTextContent(FALLBACK.reason)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show details' }))
    const note = dialog.querySelector('header [data-fallback-note="FG00849"]') as HTMLElement
    expect(note).toHaveTextContent(NOTE)
    expect(note).toHaveTextContent(FALLBACK.reason)
    expect(within(dialog).getByRole('group', { name: 'Key figures' })).toHaveTextContent('96.2 %')
    expect(within(dialog).getAllByText('Simulated').length).toBeGreaterThan(0)    // the basis badges stay
    expect(within(dialog).getAllByText('Not reached yet').length).toBeGreaterThan(0)
    expect(dialog.querySelectorAll('[data-primary-chart]')).toHaveLength(1)
    await waitFor(() => expect(charts.length).toBeGreaterThan(0), { timeout: 8000 })    // the lazy chart is drawn
    expect(dialog.textContent).not.toMatch(/demo|synthetic/i)
  })

  it('marks an open order line "Open - in progress" in the picker; the full-chain lines have no mark', async () => {
    const search: LifecycleSearch = {
      ...SEARCH_PUMP,
      orders: [{ ...SEARCH_PUMP.orders[0], status: 'Closed', progress: 'full' },
        { ...SEARCH_PUMP.orders[0], line_id: 99, so_number: 7899, status: 'Open', progress: 'open' }],
    }
    fakeFetch({ [OVERVIEW]: { body: OVERVIEW_ALL }, '/api/lifecycle/search?q=FG008': { body: search } })
    renderAt('/lifecycle?scope=all', <Routed />)
    await screen.findByRole('list', { name: 'Lifecycle stages' })
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search products and customer orders' }), { target: { value: 'FG008' } })
    const open = await waitFor(() => {
      const pick = document.querySelector('[data-pick="line:99"]') as HTMLElement
      expect(pick).not.toBeNull()
      return pick
    })
    expect(open.querySelector('[data-line-progress="open"]')).toHaveTextContent(OPEN_LINE_LABEL)
    expect(document.querySelector('[data-pick="line:382"] [data-line-progress]')).toBeNull()
    const picks = [...document.querySelectorAll('[data-pick^="line:"]')].map((e) => e.getAttribute('data-pick'))
    expect(picks).toEqual(['line:382', 'line:99'])                               // the server's order is kept
  })

  it('has plain helpers: no note without a fallback, the labels', () => {
    const { container } = render(<FallbackNote fallback={null} />)
    expect(container.innerHTML).toBe('')
    expect(OPEN_LINE_LABEL).toBe('Open - in progress')
    expect(progressMark('open')).toBe(OPEN_LINE_LABEL)
    expect(progressMark('full')).toBe('')
    expect(progressMark(undefined)).toBe('')
    expect(statusLabel('open')).toBe('Not reached yet')
  })
})
