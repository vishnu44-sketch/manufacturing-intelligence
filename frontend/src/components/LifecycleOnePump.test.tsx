// 23-Dec (owner): the Product Lifecycle page shows ONE pump at a time - the default pump of the server's list, "Select
// product" at the right end of the top bar (names and codes only, a tick on the current one), "All products" at its end
// (?scope=all), the old addresses, late replies, and the first reply without the material plan.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { LifecycleOverview } from '../lifecycleTypes'
import { useRouter } from '../router'
import { charts } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { OVERVIEW_ALL, OVERVIEW_PRODUCT, STAGE_PRODUCTION, STAGE_PRODUCTION_PRODUCT } from '../test/lifecycleReplies'
import { renderAt } from '../test/render'
import LifecyclePage, { lifecycleHelpContext } from './LifecyclePage'
import { EMPTY_SCOPE, lifecyclePath, parseLifecycle, scopeWith, stageQuery } from './lifecycleData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
afterEach(() => { charts.length = 0; vi.unstubAllGlobals() })

const PUMPS = '/api/lifecycle/v2/pumps'
const OVERVIEW = '/api/lifecycle/v2/overview'
const LIST = [
  { code: 'FG01656', name: 'Trochoid pump GX-280-1B 7.5kW (415V 50Hz)' }, { code: 'FG01116', name: 'Procon Pump PR-317-3A 7.5kW (415V 50Hz)' },
  { code: 'FG01633', name: 'Procon Pump CP-285-1B 2.2kW (415V 50Hz)' }, { code: 'FG00644', name: 'Trochoid pump CP-802-3A 7.5kW (415V 50Hz)' },
  { code: 'FG01429', name: 'Procon Pump PR-894-1B 7.5kW (415V 50Hz)' }, { code: 'FG00653', name: 'Coolant pump CP-166-3A 7.5kW (415V 50Hz)' },
]
const [ONE, TWO] = LIST
const PUMPS_REPLY = { body: { ready: true, error: null, default: ONE.code, pumps: LIST } }

/** The overview of one product: every card's number carries `mark`. */
function overviewOf(p: { code: string; name: string }, mark: string, extra: Partial<LifecycleOverview> = {}): LifecycleOverview {
  return {
    ...OVERVIEW_PRODUCT, ...extra,
    scope: { ...OVERVIEW_PRODUCT.scope!, title: p.code, product: { code: p.code, description: p.name, category: 'PUMP' }, params: { product: p.code } },
    stages: OVERVIEW_PRODUCT.stages.map((n) => ({ ...n, kpi: { ...n.kpi, value: 1, basis: 'real' as const, text: mark, missing: null } })),
  }
}
const REPLIES: Replies = {
  [PUMPS]: PUMPS_REPLY,
  [OVERVIEW]: { body: OVERVIEW_ALL },
  [`${OVERVIEW}?product=${ONE.code}`]: { body: overviewOf(ONE, 'one') },
  [`${OVERVIEW}?product=${TWO.code}`]: { body: overviewOf(TWO, 'two') },
}

function Routed() {
  const { route } = useRouter()
  if (route.kind !== 'lifecycle') return null
  const { kind: _kind, ...pick } = route
  return <LifecyclePage {...pick} />
}
const where = () => window.location.pathname + window.location.search
const heading = () => document.querySelector('[data-lifecycle-heading] h2')?.textContent ?? ''
const numbers = () => [...document.querySelectorAll('[data-stage] [data-kpi-value]')].map((v) => v.textContent)
const all = (mark: string) => Array.from({ length: 11 }, () => mark)
const button = () => screen.getByRole('button', { name: 'Select product' })
const menu = () => screen.queryByRole('menu', { name: 'Select product' })
const urls = (fetch: ReturnType<typeof fakeFetch>, part: string) => fetch.mock.calls.map(([u]) => String(u)).filter((u) => u.includes(part))

/** A fetch whose replies to some addresses are held back until release(address). */
function heldFetch(replies: Replies, held: string[]) {
  const waiting = new Map<string, () => void>()
  const inner = fakeFetch(replies)
  vi.stubGlobal('fetch', vi.fn((url: string, init?: RequestInit) => (held.includes(url)
    ? new Promise<void>((go) => { waiting.set(url, go) }).then(() => inner(url, init)) : inner(url, init))))
  return async (url: string) => {
    await waitFor(() => expect(waiting.has(url)).toBe(true))
    await act(async () => { waiting.get(url)!(); await Promise.resolve() })
  }
}

describe('Product Lifecycle: one pump at a time', () => {
  it('opens with the default pump: its name as the heading, its numbers on every card, nothing company-wide read', async () => {
    const fetch = fakeFetch(REPLIES)
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(numbers()).toEqual(all('one')))
    expect(heading()).toBe(ONE.name)
    expect(document.querySelector('[data-product-code]')).toHaveTextContent(ONE.code)
    expect(urls(fetch, OVERVIEW)).toEqual([`${OVERVIEW}?product=${ONE.code}`])
    expect(document.querySelector('[data-scope-chip]')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Reset' })).toBeNull()
    expect(menu()).toBeNull() // the list is not on the page until it is asked for
    // the button is the last thing of the top bar
    const inBar = [...document.querySelectorAll('[data-lifecycle-scope] button')]
    expect(inBar[inBar.length - 1]).toBe(button())
  })

  it('the list: the 6 names and codes, no numbers, a tick on the current pump, "All products" last', async () => {
    fakeFetch(REPLIES)
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(heading()).toBe(ONE.name))
    fireEvent.click(button())
    const items = within(menu()!).getAllByRole('menuitemradio')
    expect(items.map((i) => i.textContent)).toEqual([...LIST.map((p) => `${p.name}${p.code}`), 'All products'])
    expect(items.map((i) => i.getAttribute('aria-checked'))).toEqual(['true', 'false', 'false', 'false', 'false', 'false', 'false'])
    expect(menu()!.textContent).not.toMatch(/INR|%|Cr/)
    await waitFor(() => expect(items[0]).toHaveFocus())
    // the keyboard: arrows go round, Home / End, Escape closes and the focus is back on the button
    fireEvent.keyDown(items[0], { key: 'ArrowDown' })
    expect(items[1]).toHaveFocus()
    fireEvent.keyDown(items[1], { key: 'End' })
    expect(items[6]).toHaveFocus()
    fireEvent.keyDown(items[6], { key: 'ArrowDown' })
    expect(items[0]).toHaveFocus()
    fireEvent.keyDown(items[0], { key: 'ArrowUp' })
    expect(items[6]).toHaveFocus()
    fireEvent.keyDown(items[6], { key: 'Escape' })
    await waitFor(() => expect(menu()).toBeNull())
    await waitFor(() => expect(button()).toHaveFocus())
    expect(where()).toBe('/lifecycle')
  })

  it('another pump: every card, the heading and the address change, the dates stay, the list closes; Back returns', async () => {
    const dates = 'from=2026-04-01&to=2026-09-30'
    fakeFetch({
      ...REPLIES,
      [`${OVERVIEW}?product=${ONE.code}&${dates}`]: { body: overviewOf(ONE, 'one in the dates') },
      [`${OVERVIEW}?product=${TWO.code}&${dates}`]: { body: overviewOf(TWO, 'two in the dates') },
    })
    renderAt(`/lifecycle?${dates}`, <Routed />)
    await waitFor(() => expect(numbers()).toEqual(all('one in the dates')))
    fireEvent.click(button())
    fireEvent.click(within(menu()!).getByRole('menuitemradio', { name: new RegExp(TWO.code) }))
    expect(where()).toBe(`/lifecycle?product=${TWO.code}&${dates}`)
    expect(heading()).toBe(TWO.name) // at once, before the numbers
    expect(numbers()).toEqual([]) // never the old pump's numbers under the new name
    await waitFor(() => expect(menu()).toBeNull())
    await waitFor(() => expect(numbers()).toEqual(all('two in the dates')))
    fireEvent.click(button())
    expect(within(menu()!).getByRole('menuitemradio', { checked: true })).toHaveTextContent(TWO.code)
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    act(() => { window.history.back() })
    await waitFor(() => expect(where()).toBe(`/lifecycle?${dates}`))
    await waitFor(() => expect(numbers()).toEqual(all('one in the dates')))
    expect(heading()).toBe(ONE.name)
  })

  it('a refresh of ?product= shows that pump; loading is calm (nothing pulses)', async () => {
    const release = heldFetch(REPLIES, [`${OVERVIEW}?product=${TWO.code}`])
    renderAt(`/lifecycle?product=${TWO.code}`, <Routed />)
    await waitFor(() => expect(heading()).toBe(TWO.name))
    const loading = document.querySelector('[data-lifecycle-loading]') as HTMLElement
    expect(within(loading).getByRole('status')).toHaveTextContent('Loading the lifecycle')
    for (const s of document.querySelectorAll('[data-slot="skeleton"]')) expect(s.className).not.toContain('animate-pulse')
    await release(`${OVERVIEW}?product=${TWO.code}`)
    await waitFor(() => expect(numbers()).toEqual(all('two')))
  })

  it('a late reply of the pump before does not show under the new name', async () => {
    const release = heldFetch(REPLIES, [`${OVERVIEW}?product=${ONE.code}`])
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(heading()).toBe(ONE.name))
    fireEvent.click(button())
    fireEvent.click(within(menu()!).getByRole('menuitemradio', { name: new RegExp(TWO.code) }))
    await waitFor(() => expect(numbers()).toEqual(all('two')))
    await release(`${OVERVIEW}?product=${ONE.code}`)
    await act(async () => { await new Promise((r) => setTimeout(r, 20)) })
    expect(heading()).toBe(TWO.name)
    expect(numbers()).toEqual(all('two'))
  })

  it('"All products" is the company-wide view at ?scope=all; Back returns to the pump', async () => {
    const fetch = fakeFetch(REPLIES)
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(numbers()).toEqual(all('one')))
    fireEvent.click(button())
    fireEvent.click(within(menu()!).getByRole('menuitemradio', { name: 'All products' }))
    expect(where()).toBe('/lifecycle?scope=all')
    await waitFor(() => expect(numbers()).toContain('INR 3.4 Cr'))
    expect(heading()).toBe('All products')
    expect(document.querySelector('[data-product-code]')).toBeNull()
    expect(urls(fetch, OVERVIEW)).toContain(OVERVIEW) // scope= itself is not sent
    fireEvent.click(button())
    expect(within(menu()!).getByRole('menuitemradio', { checked: true })).toHaveTextContent('All products')
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    act(() => { window.history.back() })
    await waitFor(() => expect(heading()).toBe(ONE.name))
  })

  it('a product that is not in the list keeps its address: its name, a chip, and its x goes back to the default pump', async () => {
    fakeFetch({ ...REPLIES, [`${OVERVIEW}?product=FG00849`]: { body: overviewOf({ code: 'FG00849', name: 'Coolant pump PX 0.75kW' }, 'other') } })
    renderAt('/lifecycle?product=FG00849', <Routed />)
    await waitFor(() => expect(heading()).toBe('Coolant pump PX 0.75kW'))
    fireEvent.click(button())
    expect(within(menu()!).queryByRole('menuitemradio', { checked: true })).toBeNull()
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    fireEvent.click(await screen.findByRole('button', { name: 'Remove Product FG00849' }))
    expect(where()).toBe('/lifecycle')
    await waitFor(() => expect(heading()).toBe(ONE.name))
  })

  it('an unknown code: the server\'s message, and another pump can still be chosen', async () => {
    fakeFetch({ ...REPLIES, [`${OVERVIEW}?product=FG99999`]: { status: 404, body: { detail: 'No product FG99999.' } } })
    renderAt('/lifecycle?product=FG99999', <Routed />)
    expect(await screen.findByRole('alert')).toHaveTextContent('No product FG99999.')
    expect(heading()).toBe('FG99999')
    fireEvent.click(button())
    fireEvent.click(await within(menu()!).findByRole('menuitemradio', { name: new RegExp(TWO.code) }))
    await waitFor(() => expect(numbers()).toEqual(all('two')))
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('the list cannot be read: a message with Try again; an address with a product still works', async () => {
    let calls = 0
    fakeFetch({ ...REPLIES, [PUMPS]: () => (calls++ ? PUMPS_REPLY : { status: 503, body: { detail: 'The database is not reachable.' } }) })
    renderAt('/lifecycle', <Routed />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The database is not reachable.')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(numbers()).toEqual(all('one')))
  })

  it('no pump of the list is in the database: the company-wide view', async () => {
    fakeFetch({ ...REPLIES, [PUMPS]: { body: { ready: true, error: null, default: null, pumps: [] } } })
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(heading()).toBe('All products'))
  })

  it('a first reply without the material plan is shown at once, then the full one takes its place', async () => {
    const url = `${OVERVIEW}?product=${ONE.code}`
    const full = overviewOf(ONE, 'one')
    full.stages = full.stages.map((n) => (n.key === 'procurement' ? { ...n, status: 'act' } : { ...n, status: 'ok' }))
    const first = { ...full, partial: true, stages: full.stages.map((n) => ({ ...n, status: 'ok' as const })) }
    const release = heldFetch({ ...REPLIES, [url]: { body: first }, [`${url}&full=1`]: { body: full } }, [`${url}&full=1`])
    renderAt('/lifecycle', <Routed />)
    await waitFor(() => expect(numbers()).toEqual(all('one')))
    const card = () => document.querySelector('[data-stage="procurement"]')
    expect(card()).toHaveAttribute('data-stage-status', 'ok')
    await release(`${url}&full=1`)
    await waitFor(() => expect(card()).toHaveAttribute('data-stage-status', 'act'))
    expect(numbers()).toEqual(all('one'))
  })

  it('a stage opened from the default pump, and an old ?stage= address, are about that pump and name it', async () => {
    const reply = { body: STAGE_PRODUCTION_PRODUCT }
    const fetch = fakeFetch({ ...REPLIES, [`/api/lifecycle/v2/stage?stage=production&product=${ONE.code}`]: reply })
    renderAt('/lifecycle?stage=production', <Routed />)
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    expect(dialog.querySelector(`[data-popup-product="${ONE.code}"]`)).toHaveTextContent(`${ONE.name} ${ONE.code}`)
    expect(urls(fetch, '/v2/stage')).toEqual([`/api/lifecycle/v2/stage?stage=production&product=${ONE.code}`])
    fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }))
    expect(where()).toBe(`/lifecycle?product=${ONE.code}`)
  })

  it('an order in the address is not replaced by the default pump', async () => {
    const line = { ...overviewOf({ code: 'FG00849', name: 'Coolant pump PX' }, 'line') }
    const fetch = fakeFetch({ ...REPLIES, [`${OVERVIEW}?line=382`]: { body: line } })
    renderAt('/lifecycle?line=382', <Routed />)
    await waitFor(() => expect(numbers()).toEqual(all('line')))
    expect(heading()).toBe('Coolant pump PX')
    expect(document.querySelector('[data-scope-chip="order"]')).toHaveTextContent('Order line 382')
    expect(urls(fetch, OVERVIEW)).toEqual([`${OVERVIEW}?line=382`])
  })

  it('the page assistant is told which pump is shown', () => {
    const scope = { ...EMPTY_SCOPE, product: ONE.code }
    const main = lifecycleHelpContext(overviewOf(ONE, 'one'), null, scope, '', ONE)
    expect(main.selection).toMatchObject({ product: ONE.code, product_name: ONE.name, level: 'product' })
    expect(lifecycleHelpContext(null, STAGE_PRODUCTION, scope, 'production', ONE).selection).toMatchObject({ product_name: ONE.name })
    expect(lifecycleHelpContext(OVERVIEW_ALL, null, { ...EMPTY_SCOPE, scope: 'all' }, '').selection).not.toHaveProperty('product_name')
  })

  it('the address: scope=all only when nothing else is named; it is never sent as a filter', () => {
    expect(parseLifecycle(new URLSearchParams('scope=all')).scope).toBe('all')
    expect(parseLifecycle(new URLSearchParams('scope=all&product=FG1')).scope).toBe('')
    expect(parseLifecycle(new URLSearchParams('scope=x')).scope).toBe('')
    expect(lifecyclePath({ scope: 'all', from: '2026-04-01', stage: 'rfq' })).toBe('/lifecycle?scope=all&from=2026-04-01&stage=rfq')
    expect(scopeWith({ ...EMPTY_SCOPE, product: 'FG1', to: '2026-04-01' }, {})).toEqual({ ...EMPTY_SCOPE, scope: 'all', to: '2026-04-01' })
    expect(stageQuery({ ...EMPTY_SCOPE, scope: 'all' })).not.toHaveProperty('scope')
  })
})
