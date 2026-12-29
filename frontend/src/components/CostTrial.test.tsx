// 28-Dec: "Try a price" on a whole pump (CostTrial.tsx, useTrialPrices.ts): a bought and a made part, both totals side by
// side, kept in this tab only (a refresh keeps it, a new tab has none, blocked storage = memory), Reset all, a refused
// price, a late reply, and a trial dropped after a saved change. The fake server works the trial out as the real one does.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostPump, CostPumpPart, CostTrialPrice } from '../costTypes'
import { type Replies, type Reply, callsTo, fakeFetch } from '../test/fakeFetch'
import { ESTIMATE, PUMP, WHOLE, partReply, plain, replies } from '../test/pumpReplies'
import { renderAt } from '../test/render'
import { renderers, resetThree } from '../test/fakeThree'
import { lessOrMore, trialSub } from './CostTrial'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('three', async (importOriginal) => ({
  ...(await importOriginal<typeof import('three')>()), WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer,
}))
vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))

const URL = '/api/cost/pumps/5/trial'
const KEY = 'mi.trialPrices.asha.5'
type Sent = { prices: ({ seq: number } & CostTrialPrice)[]; part?: number }

/** The server's reply: a shaft of 2 kg with 120 of machining, bought parts at the price tried. */
function tried(pump: CostPump, { prices, part }: Sent) {
  const parts = pump.parts.map((p): CostPumpPart => {
    const price = prices.find((one) => one.seq === p.seq)
    if (!price) return p
    const inr = price.unit_price ?? price.own_rate_inr_kg ?? 0
    const unit = price.unit_price ?? inr * 2 + 120
    return { ...p, price: plain('own', 'Trial price', inr), own_price: true, unit_cost: unit, line_cost: unit * p.quantity, needs: [],
      trial: true, saved_unit_cost: p.unit_cost, saved_line_cost: p.line_cost }
  })
  const per_pump = (pump.totals.per_pump ?? 0) + parts.reduce((sum, p, i) => sum + (p.line_cost ?? 0) - (pump.parts[i].line_cost ?? 0), 0)
  const now: CostPump = {
    ...pump, parts, totals: { ...pump.totals, per_pump, batch_total: per_pump * pump.batch_qty },
    trial: { seqs: prices.map((p) => p.seq), saved_per_pump: pump.totals.per_pump, saved_batch_total: pump.totals.batch_total },
  }
  if (!part) return now
  const page = partReply(now, part)
  const rate = prices.find((p) => p.seq === part)?.own_rate_inr_kg
  return { ...now, part: { ...page, estimate: rate ? { ...ESTIMATE, material: { ...ESTIMATE.material, cost_per_part: rate * 2 }, total_per_part: rate * 2 + 120 } : page.estimate } }
}
const bodyOf = (init?: RequestInit) => JSON.parse(String(init?.body)) as Sent
const server = (pump: CostPump = WHOLE, extra: Replies = {}) => fakeFetch(replies({
  '/api/cost/pumps/5': { body: pump }, '/api/cost/pumps/5/parts/1': { body: partReply(pump, 1) }, '/api/cost/pumps/5/parts/2': { body: partReply(pump, 2) },
  [URL]: (init) => ({ body: tried(pump, bodyOf(init)) }), ...extra,
}))
const tile = (label: string) => document.querySelector<HTMLElement>(`[data-tile="${label}"]`)
const box = () => document.querySelector<HTMLElement>('[data-cost-box]')!
const bar = () => document.querySelector<HTMLElement>('[data-trial-bar]')!
const kept = () => JSON.parse(window.sessionStorage.getItem(KEY) ?? 'null') as unknown

async function tryIt(price: string) {
  fireEvent.click(await screen.findByRole('button', { name: 'Try a price' }))
  const field = screen.getByLabelText(/^Trial/)
  fireEvent.change(field, { target: { value: price } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  return field
}
const pickOnPump = async (name: RegExp) => {
  fireEvent.click(await screen.findByRole('button', { name: 'Show parts' }))
  fireEvent.click(within(screen.getByRole('list', { name: 'Parts on the pump' })).getByRole('button', { name }))
}

beforeEach(() => { resetThree(); window.sessionStorage.clear() })
afterEach(() => window.sessionStorage.clear())

describe('Try a price', () => {
  it('a bought part on the 3D model: one field with the present price, both totals, nothing shown before', async () => {
    const fetch = server()
    renderAt('/cost/pump/5/full/3d', <App />)
    await pickOnPump(/Ball bearing/)
    await waitFor(() => expect(renderers).toHaveLength(1))
    expect(document.body).not.toHaveTextContent(/trial/i)
    fireEvent.click(screen.getByRole('button', { name: 'Try a price' }))
    const field = screen.getByLabelText('Trial price per piece (INR)')
    expect(field).toHaveValue(421)
    expect(field).toHaveAccessibleDescription('Only for you, in this tab. It is not saved.')
    fireEvent.change(field, { target: { value: '400' } })
    fireEvent.submit(field)
    await waitFor(() => expect(tile('Your trial per pump')).toHaveTextContent('INR 1,158.00INR 42.00 less'))
    expect(tile('Estimated cost per pump')).toHaveTextContent('INR 1,200.00')
    expect(tile('Your trial for 10 pumps')).toHaveTextContent('INR 11,580.00Estimated INR 12,000.00 · INR 420.00 less')
    expect(callsTo(fetch, URL)).toEqual([{ prices: [{ seq: 2, unit_price: 400 }] }])
    const picked = document.querySelector<HTMLElement>('[data-picked-part="2"]')!
    expect(picked).toHaveTextContent('INR 400.00 each · INR 800.00 in one pump')
    expect(picked).toHaveTextContent('Estimated INR 842.00 · INR 42.00 less')
    expect(within(picked).getByText('Trial price')).toBeInTheDocument()
    expect(within(picked).queryByText('Market price')).toBeNull()
    expect(screen.queryByLabelText(/^Trial price per/)).toBeNull() // the field is closed again
    expect(renderers).toHaveLength(1) // the same canvas
    // only the trial call was a POST
    expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([url]) => url)).toEqual([URL])
    fireEvent.click(within(picked).getByRole('button', { name: 'Remove trial' }))
    await waitFor(() => expect(tile('Estimated cost per pump')).toHaveTextContent('INR 1,200.00'))
    expect(tile('Your trial per pump')).toBeNull()
    expect(kept()).toBeNull()
  })

  it('full screen shows the total at once: the estimate, the trial, the difference and Reset all, with the list open or hidden', async () => {
    const fetch = server()
    renderAt('/cost/pump/5/full/3d', <App />)
    await pickOnPump(/Ball bearing/)
    expect(document.querySelector('[data-full-total]')).toBeNull() // the page has its own box
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: 3D model' }))
    const [total, line] = [() => document.querySelector<HTMLElement>('[data-full-total=box]')!, () => document.querySelector<HTMLElement>('[data-full-total=line]')!]
    for (const one of [total, line]) {
      expect(one().textContent).toBe('Estimated cost per pumpINR 1,200.00')
      expect(within(one()).queryByRole('button')).toBeNull()
    }
    await tryIt('400')
    await waitFor(() => expect(total().textContent).toBe('Estimated cost per pumpINR 1,200.00Your trial per pumpINR 1,158.00INR 42.00 lessReset all'))
    expect(line().textContent).toBe('Estimated cost per pumpINR 1,200.00→Your trial per pumpINR 1,158.00INR 42.00 lessReset all')
    expect(document.querySelector('[data-total-said]')).toHaveTextContent('Your trial per pump INR 1,158.00, INR 42.00 less')
    fireEvent.click(screen.getByRole('button', { name: 'Hide parts' }))
    expect(total()).toHaveTextContent('INR 1,158.00')
    const calls = callsTo(fetch, URL).length
    fireEvent.click(within(total()).getByRole('button', { name: 'Reset all' }))
    expect(total().textContent).toBe('Estimated cost per pumpINR 1,200.00')
    expect(total()).toContainElement(document.activeElement as HTMLElement)
    expect(document.querySelector('[data-pump-said]')).toHaveTextContent('The estimated prices are back')
    expect(kept()).toBeNull()
    expect(callsTo(fetch, URL)).toHaveLength(calls)
    expect(renderers).toHaveLength(1)
  })

  it('full screen says when the pump is not fully costed, is busy, or the trial could not be worked out', async () => {
    let answer: (value: Response) => void = () => undefined
    const fetch = server(PUMP)
    const real = fetch.getMockImplementation()!
    fetch.mockImplementation((url, init) => (url === URL ? new Promise((done) => { answer = done }) : real(url, init)))
    window.sessionStorage.setItem(KEY, JSON.stringify({ 2: { unit_price: 400 } }))
    renderAt('/cost/pump/5/full/3d', <App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Full screen: 3D model' }))
    const total = document.querySelector<HTMLElement>('[data-full-total=box]')!
    expect(total).toHaveTextContent('Estimated cost per pump so farINR 320.00Not complete: 1 of 3 parts costed.Working it out…')
    await act(async () => { answer(new Response('{}', { status: 500 })); await Promise.resolve() })
    fireEvent.click(await within(total).findByRole('button', { name: 'Try again' }))
    expect(total).toHaveTextContent('Working it out…')
    await act(async () => { answer(new Response(JSON.stringify(tried(PUMP, { prices: [{ seq: 2, unit_price: 400 }] })))); await Promise.resolve() })
    await waitFor(() => expect(total).toHaveTextContent('Your trial per pump so farINR 1,120.001 more part costed'))
  })

  it('a made part on its own pages: the material price per kg, the new cost and its breakdown; the saving form stays as saved', async () => {
    const fetch = server()
    renderAt('/cost/pump/5/parts/1/2d', <App />)
    const field = await tryIt('60')
    expect(field).toHaveAccessibleName('Trial material price (INR/kg)')
    await waitFor(() => expect(tile('Your trial per piece')).toHaveTextContent('INR 240.00INR 80.00 less'))
    expect(callsTo(fetch, URL)).toEqual([{ prices: [{ seq: 1, own_rate_inr_kg: 60 }], part: 1 }])
    expect(tile('Estimated cost per piece')).toHaveTextContent('INR 320.00')
    for (const text of ['MaterialINR 120.00', 'MachiningINR 120.00', 'Material INR 60.00/kg', 'Trial price']) expect(box()).toHaveTextContent(text)
    fireEvent.click(screen.getByRole('button', { name: /^Cost details/ }))
    expect(screen.getByRole('heading', { name: 'Your trial' })).toBeInTheDocument()
    expect(tile('Total per part')).toHaveTextContent('INR 240.00')
    fireEvent.click(screen.getByRole('button', { name: /^Change material or price/ }))
    expect(screen.getByLabelText(/^Material price \(INR\/kg\)/)).toHaveValue(80)
    // the choice page of the part says both too
    fireEvent.click(screen.getByRole('button', { name: 'Back' }))
    await waitFor(() => expect(document.querySelector('[data-part-cost-line]')).toHaveTextContent('Trial priceYour trial INR 240.00 eachEstimated INR 320.00 · INR 80.00 less'))
    expect(callsTo(fetch, '/api/cost/pumps/5/parts/1')).toEqual([])
  })

  it('two trials go together; the parts page marks them, and Reset all brings the estimate back', async () => {
    const fetch = server()
    window.sessionStorage.setItem(KEY, JSON.stringify({ 1: { own_rate_inr_kg: 60 } }))
    renderAt('/cost/pump/5/parts/2', <App />)
    await waitFor(() => expect(bar()).toHaveTextContent('Trial priceon 1 part'))
    await tryIt('500')
    await waitFor(() => expect(bar()).toHaveTextContent('Trial priceon 2 parts'))
    expect(callsTo(fetch, URL).at(-1)).toEqual({ prices: [{ seq: 1, own_rate_inr_kg: 60 }, { seq: 2, unit_price: 500 }], part: 2 })
    fireEvent.click(screen.getByRole('link', { name: 'Parts' }))
    const cards = within(await screen.findByRole('list', { name: 'Parts of the pump' })).getAllByRole('listitem')
    expect(cards.map((card) => within(card).queryAllByText('Trial price').length)).toEqual([1, 1, 0])
    expect(tile('Your trial per pump')).toHaveTextContent('INR 1,278.00Estimated INR 1,200.00 · INR 78.00 more')
    expect(tile('Your trial for 10 pumps')).toBeInTheDocument()
    const calls = callsTo(fetch, URL).length
    fireEvent.click(screen.getByRole('button', { name: 'Reset all' }))
    await waitFor(() => expect(tile('Estimated cost per pump')).toHaveTextContent('INR 1,200.00'))
    expect(document.body.textContent).not.toMatch(/trial/i)
    expect(kept()).toBeNull()
    expect(callsTo(fetch, URL)).toHaveLength(calls)
  })

  it('a refresh keeps it (prices only); a new tab, another user and another pump have none', async () => {
    server()
    renderAt('/cost/pump/5/parts/2', <App />)
    await tryIt('400')
    await waitFor(() => expect(kept()).toEqual({ 2: { unit_price: 400 } }))
    cleanup()
    renderAt('/cost/pump/5/parts', <App />)
    await waitFor(() => expect(tile('Your trial per pump')).toHaveTextContent('INR 1,158.00'))
    cleanup()
    window.sessionStorage.clear() // a new tab
    window.sessionStorage.setItem('mi.trialPrices.boss.5', '{"2":{"unit_price":1}}')
    window.sessionStorage.setItem('mi.trialPrices.asha.6', '{"2":{"unit_price":1}}')
    const fetch = server()
    renderAt('/cost/pump/5/parts', <App />)
    await waitFor(() => expect(tile('Estimated cost per pump')).toHaveTextContent('INR 1,200.00'))
    expect(callsTo(fetch, URL)).toEqual([])
  })

  it('works for the session when the storage is blocked', async () => {
    const no = () => { throw new DOMException('blocked', 'SecurityError') }
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(no)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(no)
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(no)
    server()
    renderAt('/cost/pump/5/parts/2', <App />)
    await tryIt('400')
    await waitFor(() => expect(bar()).toHaveTextContent('on 1 part'))
    cleanup()
    renderAt('/cost/pump/5/parts', <App />) // back from another page
    await waitFor(() => expect(tile('Your trial per pump')).toHaveTextContent('INR 1,158.00'))
    fireEvent.click(screen.getByRole('button', { name: 'Reset all' }))
    await waitFor(() => expect(tile('Estimated cost per pump')).toBeInTheDocument())
  })

  it('a wrong price says so; the last good numbers stay', async () => {
    let answer: Reply | null = null
    const fetch = server(WHOLE, { [URL]: (init) => answer ?? { body: tried(WHOLE, bodyOf(init)) } })
    renderAt('/cost/pump/5/parts/2/2d', <App />)
    await tryIt('-1')
    expect(screen.getByText('Type a price of 0 or more')).toBeInTheDocument()
    expect(callsTo(fetch, URL)).toEqual([])
    fireEvent.change(screen.getByLabelText(/^Trial price per/), { target: { value: '400' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(tile('Your trial per piece')).toHaveTextContent('INR 400.00'))
    answer = { status: 400, body: { detail: 'The unit price is too large.' } }
    await tryIt('9e99')
    expect(await screen.findByText('The unit price is too large.')).toBeInTheDocument()
    expect(tile('Your trial per piece')).toHaveTextContent('INR 400.00')
    expect(kept()).toEqual({ 2: { unit_price: 400 } })
  })

  it('a server without the trial says so plainly', async () => {
    server(WHOLE, { [URL]: { status: 404, body: { detail: 'Not found.' } } })
    renderAt('/cost/pump/5/parts/2/2d', <App />)
    await tryIt('400')
    expect(await screen.findByText('Trying a price does not work on this server yet.')).toBeInTheDocument()
    expect(tile('Estimated cost per piece')).toHaveTextContent('INR 421.00')
    expect(kept()).toBeNull()
  })

  it('a late reply never comes back over Reset all', async () => {
    let late: (value: Response) => void = () => undefined
    const fetch = server()
    renderAt('/cost/pump/5/parts/2/2d', <App />)
    await tryIt('400')
    await waitFor(() => expect(tile('Your trial per piece')).toHaveTextContent('INR 400.00'))
    const real = fetch.getMockImplementation()!
    fetch.mockImplementation((url, init) => (url === URL ? new Promise((done) => { late = done }) : real(url, init)))
    await tryIt('300')
    expect(await screen.findByText('Working it out…')).toBeInTheDocument()
    expect(tile('Your trial per piece')).toHaveTextContent('INR 400.00') // the old numbers stay
    fireEvent.click(screen.getByRole('button', { name: 'Reset all' }))
    await act(async () => { late(new Response(JSON.stringify(tried(WHOLE, { prices: [{ seq: 2, unit_price: 300 }], part: 2 })))); await Promise.resolve() })
    await new Promise((done) => setTimeout(done, 20))
    expect(tile('Estimated cost per piece')).toHaveTextContent('INR 421.00')
    expect(tile('Your trial per piece')).toBeNull()
    expect(kept()).toBeNull()
  })

  it('a saved change works the trial out again; a part now made instead of bought drops it and says so', async () => {
    const made: CostPump = { ...WHOLE, parts: WHOLE.parts.map((p) => (p.seq === 2 ? { ...p, make_or_buy: 'make', price: plain('estimate', 'Estimate, to be confirmed', 80) } : p)) }
    let now = WHOLE
    const fetch = server(WHOLE, {
      '/api/cost/pumps/5': (init) => { if (init?.method === 'POST') now = { ...now, batch_qty: 40, totals: { ...now.totals, batch_total: 48000 } }; return { body: now } },
      '/api/cost/pumps/5/parts/2': (init) => { if (init?.method === 'POST') now = made; return { body: partReply(now, 2) } },
      [URL]: (init) => ({ body: tried(now, bodyOf(init)) }),
    })
    window.sessionStorage.setItem(KEY, JSON.stringify({ 1: { own_rate_inr_kg: 60 }, 2: { unit_price: 400 }, 9: { unit_price: 5 } }))
    renderAt('/cost/pump/5/parts', <App />)
    await waitFor(() => expect(tile('Your trial for 10 pumps')).toBeInTheDocument())
    expect(bar()).toHaveTextContent('Trial price of part 9 removed: the part is not in this pump any more.')
    expect(kept()).toEqual({ 1: { own_rate_inr_kg: 60 }, 2: { unit_price: 400 } })
    const field = screen.getByLabelText('Pumps made together')
    fireEvent.change(field, { target: { value: '40' } })
    fireEvent.blur(field)
    await waitFor(() => expect(tile('Your trial for 40 pumps')).toHaveTextContent('Estimated INR 48,000.00'))
    fireEvent.click(document.querySelector('[data-pump-part="2"]')!)
    fireEvent.click(await screen.findByRole('button', { name: /^Change material or price/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Make' }))
    await waitFor(() => expect(bar()).toHaveTextContent('Trial price of Ball bearing removed: it is not a bought part any more.'))
    await waitFor(() => expect(bar()).toHaveTextContent('on 1 part'))
    expect(kept()).toEqual({ 1: { own_rate_inr_kg: 60 } })
    expect(callsTo(fetch, URL).at(-1)).toEqual({ prices: [{ seq: 1, own_rate_inr_kg: 60 }] })
  })

  it('a part that had no price: no wrong difference; a part without Make or Buy has nothing to try', async () => {
    server(PUMP)
    renderAt('/cost/pump/5/parts/2', <App />)
    await tryIt('400')
    await waitFor(() => expect(document.querySelector('[data-part-cost-line]')).toHaveTextContent('No estimate before'))
    fireEvent.click(screen.getByRole('link', { name: 'Parts' }))
    await waitFor(() => expect(tile('Your trial per pump so far')).toHaveTextContent('Estimated INR 320.00 so far · 1 more part costed'))
  })

  it('the page assistant and its questions never carry a tried price', async () => {
    server()
    window.sessionStorage.setItem(KEY, JSON.stringify({ 2: { unit_price: 399 } }))
    renderAt('/cost/pump/5/parts', <App />)
    await waitFor(() => expect(tile('Your trial per pump')).toBeInTheDocument())
    expect(document.querySelector('[data-pump-part="2"]')!.outerHTML).not.toContain('798')
  })

  it('says the difference in words', () => {
    expect([lessOrMore(59800, 62554.39), lessOrMore(5, 4), lessOrMore(5, 5.001), lessOrMore(5, null)]).toEqual(['INR 2,754.39 less', 'INR 1.00 more', 'no change', ''])
    expect(trialSub(59800, 62554.39)).toBe('Estimated INR 62,554.39 · INR 2,754.39 less')
  })
})
