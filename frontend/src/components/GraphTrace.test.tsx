// Knowledge graph, the TRACE search (19-Dec, the owner's traceability plan step 3) on the /graph page: type an id (the
// suggestions of GET /api/graph/trace/find, the id's form checked first), the direction (each start type's own first
// one, Backward / Forward), the trace drawn with a big result as ONE group card that opens on a click and reads more
// ("+N more", Show more), never more than VISIBLE_CAP cards, the path bar with its counts, the ranking (a click starts
// its trace), the address (reload and Back keep the start, the direction, the opened groups), the server's 400 / 404
// words, Cancel of a slow trace, no demo words, and what the page assistant is told. The replies are REAL ones,
// captured from the live data (test/traceReplies.ts). ECharts is a fake (jsdom has no canvas).
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { readColours } from '../charts/chartOption'
import { MIN_SCALE, buildTraceOption, traceScale } from '../charts/traceOption'
import { PageHelpProvider, usePageHelpStore } from '../pageHelp'
import { parseRoute } from '../router'
import { charts, lastChart } from '../test/fakeEcharts'
import { type Replies, fakeFetch } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import {
  BAD_START_400, CLAIM_BACK, CLAIM_FORWARD, CLAIM_OTHER_PUMPS_P2, CLAIM_OTHER_PUMPS_P3, FIND_CLM, LOT_FORWARD, NC_BACK, PLAN_BACK,
  RANK_SUPPLIER_CLAIM_2026, RANK_SUPPLIER_NC, SERIAL_BACK, SUPPLIER_FORWARD, TICKET_BACK, UNKNOWN_CLAIM_404, WORK_CENTRE_FORWARD,
} from '../test/traceReplies'
import { PAGE_MORE, findUrl, pageUrl, rankUrl, traceUrl } from '../traceApi'
import type { TraceReply } from '../traceTypes'
import GraphPage from './GraphPage'
import { clearTraceCache } from './GraphTrace'
import {
  AUTO_OPEN, BAD_KEY, NO_TRACE, TRACE_HINT, VISIBLE_CAP, defaultDirection, factsOf, guessStart, parseTraceAddress, pathLine,
  pathSteps, traceAddressPath, traceHelpContext, traceLayout,
} from './traceData'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsGraph', () => ({}))

beforeEach(() => clearTraceCache())
afterEach(() => { charts.length = 0 })

const CLAIM = 'claim:CLM-00683'
const back = traceUrl({ start: CLAIM, direction: 'backward' })
const forward = traceUrl({ start: CLAIM, direction: 'forward' })
const EMPTY_FIND = { q: '', type: '', results: [], counts: {}, hint: '' }

function replies(extra: Replies = {}): Replies {
  return {
    [back]: { body: CLAIM_BACK },
    [forward]: { body: CLAIM_FORWARD },
    [pageUrl(CLAIM_FORWARD.hops.find((h) => h.hop === 'other_pumps')!.expand)]: { body: CLAIM_OTHER_PUMPS_P2 },
    [pageUrl(CLAIM_OTHER_PUMPS_P2.hops[0].expand)]: { body: CLAIM_OTHER_PUMPS_P3 },
    [traceUrl({ start: 'serial:SN-TP-1442-005', direction: 'backward' })]: { body: SERIAL_BACK },
    [traceUrl({ start: 'lot:LOT-PP-BRG-L-001', direction: 'forward' })]: { body: LOT_FORWARD },
    [traceUrl({ start: 'supplier:SUP03', direction: 'forward' })]: { body: SUPPLIER_FORWARD },
    [traceUrl({ start: 'supplier:SUP03', direction: 'forward', from: '2026' })]: { body: SUPPLIER_FORWARD },
    [traceUrl({ start: 'work_centre:CNC-MC01', direction: 'forward', from: '2026-10', to: '2026-10' })]: { body: WORK_CENTRE_FORWARD },
    [rankUrl({ kind: 'supplier', measure: 'nc' })]: { body: RANK_SUPPLIER_NC },
    [rankUrl({ kind: 'supplier', measure: 'claim', from: '2026' })]: { body: RANK_SUPPLIER_CLAIM_2026 },
    [findUrl('CLM-0068')]: { body: FIND_CLM },
    [findUrl('SN-TP-1442-005')]: { body: { ...EMPTY_FIND, q: 'SN-TP-1442-005' } },
    ...extra,
  }
}

const handler = (name: string) => lastChart().on.mock.calls.find(([event]) => event === name)![1] as (p: unknown) => void
const cards = () => (lastChart().option!.series[0].data as { id: string; name: string }[])
const ids = () => cards().map((card) => card.id)
const click = (id: string) => act(() => handler('click')({ dataType: 'node', data: { id } }))
const dblclick = (id: string) => act(() => handler('dblclick')({ dataType: 'node', data: { id } }))
const pathBar = () => screen.getByRole('navigation', { name: 'Trace path' })
const panel = () => screen.getByRole('complementary', { name: 'Trace details' })
const asked = (fetch: ReturnType<typeof fakeFetch>) => fetch.mock.calls.map(([url]) => String(url))
const address = () => new URLSearchParams(window.location.search)
const box = () => screen.getByRole('combobox', { name: 'Trace an id' })
const typeIn = (text: string) => fireEvent.change(box(), { target: { value: text } })

async function drawn(id: string) {
  await waitFor(() => expect(charts.length).toBeGreaterThan(0))
  await waitFor(() => expect(ids()).toContain(id))
}

describe('the parts of the trace', () => {
  it('reads and writes the address: start, direction, opened groups, period; ?trace= alone is the ranking', () => {
    expect(parseRoute('/graph', '?trace=')).toEqual({ kind: 'graph', trace: NO_TRACE })
    expect(parseRoute('/graph', '?trace=wc:cnc-mc01&dir=forward&open=orders&open=orders&open=BAD!&from=2026-10&to=2026-10x'))
      .toEqual({ kind: 'graph', trace: { ...NO_TRACE, start: 'work_centre:CNC-MC01', dir: 'forward', open: ['orders'], from: '2026-10' } })
    expect(parseRoute('/graph', '?trace=foo:1&dir=up').kind).toBe('graph')
    expect(parseTraceAddress(new URLSearchParams('trace=foo:1&dir=up'))).toEqual(NO_TRACE)
    // the chain's steps are not read while the trace is shown
    expect(parseRoute('/graph', '?trace=claim:CLM-00683&step=customer:14')).toEqual({ kind: 'graph', trace: { ...NO_TRACE, start: CLAIM } })
    expect(traceAddressPath({ ...NO_TRACE, start: CLAIM, open: ['other_pumps'], from: '2026' }))
      .toBe('/graph?trace=claim%3ACLM-00683&dir=backward&open=other_pumps')            // a claim has no period
    expect(traceAddressPath({ ...NO_TRACE, start: 'supplier:SUP03', from: '2026-10', to: '2026-10' }))
      .toBe('/graph?trace=supplier%3ASUP03&dir=forward&from=2026-10&to=2026-10')
    expect(traceAddressPath({ ...NO_TRACE, rank: 'lot', measure: 'claim', from: '2026' })).toBe('/graph?trace=&rank=lot&measure=claim&from=2026')
  })

  it('each start type begins with its own direction; an id typed is read by its head', () => {
    expect(['claim', 'serial', 'ticket', 'nc', 'plan'].map(defaultDirection)).toEqual(Array(5).fill('backward'))
    expect(['lot', 'supplier', 'work_centre'].map(defaultDirection)).toEqual(['forward', 'forward', 'forward'])
    expect(guessStart('clm-00683')).toEqual({ start: CLAIM })
    expect(guessStart(' SN-TP-1442-005 ')).toEqual({ start: 'serial:SN-TP-1442-005' })
    expect(guessStart('LOT-PP-BRG-L-001')).toEqual({ start: 'lot:LOT-PP-BRG-L-001' })
    expect(guessStart('SUP03')).toEqual({ start: 'supplier:SUP03' })
    expect(guessStart('CNC-MC01')).toEqual({ start: 'work_centre:CNC-MC01' })
    expect(guessStart('saw-01')).toEqual({ start: 'work_centre:SAW-01' })
    expect(guessStart('PO-TP-1442')).toEqual({ start: 'plan:PO-TP-1442' })
    expect(guessStart('TKT-02755')).toEqual({ start: 'ticket:TKT-02755' })
    expect(guessStart('NC-21802')).toEqual({ start: 'nc:NC-21802' })
    expect(guessStart('order:po-1')).toEqual({ start: 'plan:PO-1' })
    expect(guessStart('x%y')).toEqual({ error: BAD_KEY })
    expect(guessStart('pump:SN-1')).toEqual({ error: expect.stringContaining('is not a record the trace starts from') })
    expect(guessStart('hello')).toEqual({ error: expect.stringContaining('Not sure what "hello" is') })
  })

  it('a big hop is one group card; a hop of one record is that record; a small hop is drawn open', () => {
    const layout = traceLayout(CLAIM_FORWARD, [])
    expect(layout.hubs.serial).toBe('i:serial:serial:SN-YP-1132-026')
    expect(layout.hubs.lot_supplier).toBe('i:lot_supplier:supplier:SUP03')
    expect(layout.hubs.other_pumps).toBe('g:other_pumps')
    const group = layout.cards.find((card) => card.id === 'g:other_pumps')!
    expect(group.label).toBe('84 pumps')
    expect(group.open).toBeUndefined()
    expect(layout.cards.filter((card) => card.hop === 'other_pumps')).toHaveLength(1)
    // 2 production orders (<= AUTO_OPEN): drawn open, both listed
    expect(layout.cards.filter((card) => card.hop === 'used_in' && card.kind === 'item').map((card) => card.label))
      .toEqual(['PO-YP-1132', 'PO-YP-1180'])
    expect(CLAIM_FORWARD.hops.find((h) => h.hop === 'used_in')!.count).toBeLessThanOrEqual(AUTO_OPEN)
    expect(layout.cards.find((card) => card.hop === 'claims')).toMatchObject({ label: '0 warranty claims', empty: true })
    // each hop hangs under the hop it starts from: the start -> suspected lot -> used in -> other pumps -> shipments
    expect(layout.links).toEqual(expect.arrayContaining([
      ['s:claim:CLM-00683', 'i:suspected_lot:lot:LOT-PP-MOT-0150-151'], ['i:suspected_lot:lot:LOT-PP-MOT-0150-151', 'g:used_in'],
      ['g:used_in', 'g:other_pumps'], ['g:other_pumps', 'g:shipments'], ['g:shipments', 'g:customers'],
    ]))
    const x = (id: string) => layout.cards.find((card) => card.id === id)!.x
    expect(x('g:used_in')).toBeLessThan(x('g:other_pumps'))
    expect(x('g:other_pumps')).toBeLessThan(x('g:shipments'))
  })

  it(`never draws more than ${VISIBLE_CAP} cards: what does not fit stays in its group, the last group opened first`, () => {
    const every = LOT_FORWARD.hops.map((h) => h.hop)
    const pumps = LOT_FORWARD.hops.find((h) => h.hop === 'pumps')!
    const more = Array.from({ length: 80 }, (_, i) => ({ ...pumps.items[0], id: `serial:SN-X-${i}`, key: `SN-X-${i}`, label: `SN-X-${i}` }))
    const layout = traceLayout(LOT_FORWARD, every, { pumps: more })
    expect(layout.cards.length).toBeLessThanOrEqual(VISIBLE_CAP)
    expect(layout.capped.pumps).toBe(true)
    expect(layout.cards.find((card) => card.id === 'm:pumps')).toMatchObject({ kind: 'more', label: `+${(686 - layout.shown.pumps).toLocaleString('en-IN')} more` })
    // the last group opened gets its cards first
    const last = traceLayout(LOT_FORWARD, ['pumps', 'used_in'], { pumps: more, used_in: more })
    expect(last.shown.used_in).toBeGreaterThan(last.shown.pumps)
    expect(last.cards.length).toBeLessThanOrEqual(VISIBLE_CAP)
  })

  it('the path: every hop in order with its count; a hop of one by its record', () => {
    expect(pathSteps(CLAIM_FORWARD).map((chip) => chip.label)).toEqual([
      'Pump serial SN-YP-1132-026', 'Service ticket TKT-02755', 'Material lot LOT-PP-MOT-0150-151',
      'Supplier Supplier 03 - motors and couplings', '2 production orders', '84 pumps', '24 shipments', '19 customers',
      '3 service tickets', '0 warranty claims'])
    expect(pathLine(CLAIM_FORWARD)).toMatch(/^Warranty claim CLM-00683 › Pump serial SN-YP-1132-026 › .* › 84 pumps › 24 shipments › 19 customers › /)
  })

  it('a record\'s facts in plain words; the hop page address is the expand values; one real reply per start type', () => {
    expect(factsOf(CLAIM_FORWARD.start)).toEqual(expect.arrayContaining([
      { label: 'Claim date', value: '25-Feb-2025' }, { label: 'Failure mode', value: 'Motor overheating' },
      { label: 'Suspected lot', value: 'LOT-PP-MOT-0150-151' }]))
    expect(pageUrl(CLAIM_FORWARD.hops.find((h) => h.hop === 'other_pumps')!.expand))
      .toBe(`/api/graph/trace?start=claim%3ACLM-00683&direction=forward&hop=other_pumps&offset=10&limit=${PAGE_MORE}`)
    for (const reply of [CLAIM_BACK, CLAIM_FORWARD, SERIAL_BACK, LOT_FORWARD, SUPPLIER_FORWARD, WORK_CENTRE_FORWARD, PLAN_BACK,
      TICKET_BACK, NC_BACK] as TraceReply[]) {
      const layout = traceLayout(reply, reply.hops.map((h) => h.hop))
      expect(layout.cards.length).toBeLessThanOrEqual(VISIBLE_CAP)
      expect(pathSteps(reply)).toHaveLength(reply.hops.length)
      const words = JSON.stringify([layout.cards.map((card) => [card.label, card.caption]), pathLine(reply),
        ...reply.hops.flatMap((h) => h.items.map((n) => factsOf(n)))])
      expect(words).not.toMatch(/demo|simulated|synthetic|\bFalse\b/i)
    }
  })

  it('no two cards overlap, for every real reply with every group open (and more pages read)', () => {
    for (const reply of [CLAIM_BACK, CLAIM_FORWARD, SERIAL_BACK, LOT_FORWARD, SUPPLIER_FORWARD, WORK_CENTRE_FORWARD, PLAN_BACK,
      TICKET_BACK, NC_BACK] as TraceReply[]) {
      const pages = Object.fromEntries(reply.hops.map((h) => [h.hop, CLAIM_OTHER_PUMPS_P2.hops[0].items]))
      for (const open of [[], reply.hops.map((h) => h.hop)]) {
        const all = traceLayout(reply, open, pages).cards
        for (const [i, a] of all.entries()) {
          for (const b of all.slice(i + 1)) {
            const apart = Math.abs(a.x - b.x) * 2 >= a.w + b.w || Math.abs(a.y - b.y) * 2 >= a.h + b.h
            expect(apart, `${reply.start.id}: ${a.id} and ${b.id}`).toBe(true)
          }
        }
      }
    }
  })

  it('the drawing: text in the theme\'s colours, the selected card a thicker border, smaller (not under MIN_SCALE) when narrow', () => {
    const layout = traceLayout(CLAIM_FORWARD, [])
    const option = buildTraceOption(layout, readColours('light'), { width: 2000, selected: 'g:other_pumps' }) as any
    const group = option.series[0].data.find((d: { id: string }) => d.id === 'g:other_pumps')
    expect(group.itemStyle.borderWidth).toBe(3)
    expect(group.label.formatter).toContain('84 pumps')
    expect(option.series[0].links).toHaveLength(layout.links.length)
    expect(traceScale(layout, 2000)).toBe(1)
    expect(traceScale(layout, 300)).toBe(MIN_SCALE)
  })
})

describe('the trace on the Knowledge graph page', () => {
  it('Trace (next to Browse) opens the trace start page: the ranking as bars; a click on a supplier traces it forward', async () => {
    const fetch = fakeFetch(replies({ '/api/graph/types': { body: { period: {}, types: [] } } }))
    renderAt('/graph', <GraphPage />)
    fireEvent.click(screen.getByRole('button', { name: 'Trace' }))
    expect(address().get('trace')).toBe('')
    const ranking = await screen.findByRole('region', { name: 'Ranking' })
    const bars = await within(ranking).findByRole('list', { name: 'Suppliers by nonconformances' })
    expect(within(bars).getAllByRole('listitem')).toHaveLength(RANK_SUPPLIER_NC.items.length)
    expect(asked(fetch)).toContain(rankUrl({ kind: 'supplier', measure: 'nc' }))
    // by warranty claims in 2026
    fireEvent.click(within(ranking).getByRole('button', { name: 'by warranty claims' }))
    expect(address().get('measure')).toBe('claim')
    fireEvent.change(screen.getByRole('textbox', { name: 'From' }), { target: { value: '2026' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(address().get('from')).toBe('2026')
    const claims = await within(ranking).findByRole('list', { name: 'Suppliers by warranty claims' })
    expect(within(ranking).getByRole('status').textContent).toContain('1,775 warranty claims in the period, 392 without a supplier')
    const sup03 = within(claims).getByRole('button', { name: /Supplier 03 - motors and couplings/ })
    expect(sup03.textContent).toContain('485')
    fireEvent.click(sup03)
    expect(window.location.search).toBe('?trace=supplier%3ASUP03&dir=forward&from=2026')
    await drawn('s:supplier:SUP03')
    expect(asked(fetch)).toContain(traceUrl({ start: 'supplier:SUP03', direction: 'forward', from: '2026' }))
  })

  it('the search suggests ids, checks their form, and starts each type in its own direction', async () => {
    const fetch = fakeFetch(replies({
      [findUrl('pump:SN-1')]: { status: 400, body: { detail: "No record type 'pump': use one of serial, lot, supplier, work_centre, plan, claim, ticket, nc (e.g. claim:CLM-00683), or type only the id." } },
    }))
    renderAt('/graph?trace=', <GraphPage />)
    await screen.findByRole('region', { name: 'Ranking' })
    expect(screen.getByText(TRACE_HINT)).toBeTruthy()
    typeIn('x%y')                                                           // checked here: no call
    expect(screen.getByText(BAD_KEY)).toBeTruthy()
    typeIn('pump:SN-1')                                                     // the server's own 400 words
    expect(await screen.findByText(/No record type 'pump'/)).toBeTruthy()
    typeIn('CLM-0068')
    const list = await screen.findByRole('listbox', { name: 'Matching ids' })
    expect(within(list).getAllByRole('option')).toHaveLength(FIND_CLM.results.length)
    fireEvent.click(within(list).getByText('CLM-00683'))
    expect(window.location.search).toBe('?trace=claim%3ACLM-00683&dir=backward')
    await drawn('s:claim:CLM-00683')
    expect(asked(fetch)).toContain(back)
    // an id typed whole and Enter: its type from its head
    typeIn('SN-TP-1442-005')
    await waitFor(() => expect(asked(fetch)).toContain(findUrl('SN-TP-1442-005')))
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(window.location.search).toBe('?trace=serial%3ASN-TP-1442-005&dir=backward')
    await drawn('s:serial:SN-TP-1442-005')
    typeIn('hello')
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(await screen.findByText(/Not sure what "hello" is/)).toBeTruthy()
  })

  it('a big group is one card; a click opens its first page, "+N more" and Show more read the next ones, the cap holds', async () => {
    const fetch = fakeFetch(replies())
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward`, <GraphPage />)
    await drawn('g:other_pumps')
    expect(cards().find((card) => card.id === 'g:other_pumps')!.name).toBe('84 pumps')
    expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toEqual([])
    click('g:other_pumps')
    await waitFor(() => expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toHaveLength(10))
    expect(address().getAll('open')).toEqual(['other_pumps'])
    expect(cards().find((card) => card.id === 'm:other_pumps')!.name).toBe('+74 more')
    expect(within(panel()).getByRole('region', { name: 'Step details' }).textContent).toContain('84 pumps')
    // "+N more": the next page (PAGE_MORE)
    click('m:other_pumps')
    await waitFor(() => expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toHaveLength(35))
    expect(asked(fetch)).toContain(pageUrl(CLAIM_FORWARD.hops.find((h) => h.hop === 'other_pumps')!.expand))
    expect(within(panel()).getByText(/Showing 35 of 84/)).toBeTruthy()
    // Show more in the panel: 60 read - more than the drawing may hold
    fireEvent.click(within(panel()).getByRole('button', { name: 'Show more' }))
    await waitFor(() => expect(within(panel()).getByText(/Showing 60 of 84/)).toBeTruthy())
    expect(cards().length).toBeLessThanOrEqual(VISIBLE_CAP)
    expect(within(panel()).getByText(/At most 60 cards are drawn/)).toBeTruthy()
    // fold it into one card again
    fireEvent.click(within(panel()).getByRole('button', { name: 'Fold into one card' }))
    await waitFor(() => expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toEqual([]))
    expect(address().getAll('open')).toEqual([])
  })

  it('the path bar: the hops in order with their counts; a click selects that hop', async () => {
    fakeFetch(replies())
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward`, <GraphPage />)
    await drawn('g:other_pumps')
    const chips = within(pathBar()).getAllByRole('button').map((chip) => chip.textContent)
    expect(chips).toEqual(['Warranty claim CLM-00683', ...pathSteps(CLAIM_FORWARD).map((chip) => chip.label)])
    fireEvent.click(within(pathBar()).getByRole('button', { name: '24 shipments' }))
    expect(within(pathBar()).getByRole('button', { name: '24 shipments' }).getAttribute('aria-current')).toBe('step')
    expect(within(panel()).getByRole('region', { name: 'Step details' }).textContent).toContain('Shipments that carried them')
    await waitFor(() => expect(lastChart().option!.series[0].data.find((d: { id: string }) => d.id === 'g:shipments').itemStyle.borderWidth).toBe(3))
    fireEvent.click(within(pathBar()).getByRole('button', { name: 'Material lot LOT-PP-MOT-0150-151' }))
    expect(within(panel()).getByRole('region', { name: 'Card details' }).textContent).toContain('LOT-PP-MOT-0150-151')
  })

  it('the address keeps it: reload with an opened group; the direction is a new entry and Back returns (asked once)', async () => {
    const fetch = fakeFetch(replies())
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward&open=other_pumps`, <GraphPage />)
    await waitFor(() => expect(charts.length).toBeGreaterThan(0))
    await waitFor(() => expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toHaveLength(10))
    fireEvent.click(screen.getByRole('button', { name: '‹ Backward' }))
    expect(window.location.search).toBe('?trace=claim%3ACLM-00683&dir=backward')
    await drawn('i:suspected_lot:lot:LOT-PP-MOT-0150-151')
    expect(ids()).toContain('g:as_built')                                          // 4 component lots: one group card
    expect(screen.getByRole('button', { name: '‹ Backward' }).getAttribute('aria-pressed')).toBe('true')
    act(() => window.history.back())
    await waitFor(() => expect(address().get('dir')).toBe('forward'))
    await waitFor(() => expect(ids().filter((id) => id.startsWith('i:other_pumps:'))).toHaveLength(10))
    expect(asked(fetch).filter((url) => url === forward)).toHaveLength(1)          // kept: Back asked nothing again
  })

  it('a double-click on a record (or Trace from here ›) traces from it', async () => {
    fakeFetch(replies())
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward`, <GraphPage />)
    await drawn('i:lot_supplier:supplier:SUP03')
    click('i:suspected_lot:lot:LOT-PP-MOT-0150-151')
    expect(within(panel()).getByRole('button', { name: 'Trace from here ›' })).toBeTruthy()
    dblclick('i:lot_supplier:supplier:SUP03')
    expect(window.location.search).toBe('?trace=supplier%3ASUP03&dir=forward')
    await drawn('s:supplier:SUP03')
    expect(within(pathBar()).getAllByRole('button')[0].textContent).toBe('Supplier Supplier 03 - motors and couplings')
  })

  it('shows the server\'s 404 words; a slow trace has Cancel and is stopped when another one starts', async () => {
    const signals: AbortSignal[] = []
    const fetch = fakeFetch(replies({
      [traceUrl({ start: 'claim:CLM-99999', direction: 'backward' })]: { status: 404, body: UNKNOWN_CLAIM_404 },
    }))
    const given = fetch.getMockImplementation()!
    fetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.startsWith('/api/graph/trace?start=work_centre%3ASAW-01')) {
        signals.push(init!.signal!)
        return new Promise<Response>(() => {})                                       // never answers (the slow one)
      }
      return given(url, init)
    })
    renderAt('/graph?trace=claim:CLM-99999', <GraphPage />)
    expect((await screen.findByRole('alert')).textContent).toContain('No warranty claim CLM-99999 in the production and service records.')
    expect(BAD_START_400.detail).toMatch(/^Start the trace from a record id/)
    typeIn('saw-01')
    fireEvent.keyDown(box(), { key: 'Enter' })
    const loading = await screen.findByRole('status', { name: 'Reading the trace' })
    expect(loading.textContent).toContain('Tracing Work centre SAW-01 forward')
    fireEvent.click(within(loading).getByRole('button', { name: 'Cancel' }))
    expect(signals[0].aborted).toBe(true)
    expect(screen.getByRole('status', { name: 'Reading the trace' }).textContent).toContain('Stopped')
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(signals).toHaveLength(2))
    typeIn('CLM-00683')                                                              // another trace: the slow one stops
    fireEvent.keyDown(box(), { key: 'Enter' })
    await drawn('s:claim:CLM-00683')
    expect(signals[1].aborted).toBe(true)
  })

  it('Browse goes back to the Browse page; the trace page never says demo / simulated / synthetic', async () => {
    fakeFetch(replies({ '/api/graph/types': { body: { period: {}, types: [] } } }))
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward&open=other_pumps&open=shipments`, <GraphPage />)
    await drawn('g:other_pumps')
    click('i:suspected_lot:lot:LOT-PP-MOT-0150-151')
    const shown = [document.body.textContent, JSON.stringify(cards().map((card) => card.name)),
      JSON.stringify(lastChart().option!.series[0].data.map((d: { label: { formatter: string } }) => d.label.formatter))].join(' ')
    expect(shown).not.toMatch(/demo|simulated|synthetic/i)
    fireEvent.click(screen.getByRole('button', { name: 'Rankings' }))
    await screen.findByRole('list', { name: 'Suppliers by nonconformances' })
    expect(document.body.textContent).not.toMatch(/demo|simulated|synthetic/i)
    fireEvent.click(screen.getByRole('button', { name: 'Browse' }))
    expect(window.location.pathname + window.location.search).toBe('/graph')
    expect(await screen.findByRole('region', { name: 'Browse' })).toBeTruthy()
  })
})

describe('the trace tells the page assistant what it shows', () => {
  function Published() {
    const published = usePageHelpStore()?.published
    return <pre data-testid="published">{published ? JSON.stringify({ page: published.page, ...published.context }) : ''}</pre>
  }
  const published = () => JSON.parse(screen.getByTestId('published').textContent || '{}')

  it('the start, the direction, the path with its counts, the records drawn and the card selected', async () => {
    fakeFetch(replies())
    renderAt(`/graph?trace=${encodeURIComponent(CLAIM)}&dir=forward`, <PageHelpProvider user="asha"><GraphPage /><Published /></PageHelpProvider>)
    await drawn('g:other_pumps')
    await waitFor(() => expect(published().title).toBe('Knowledge graph - trace'))
    let ctx = published()
    expect(ctx.page).toBe('graph')
    expect(ctx.selection.trace_start).toBe('Warranty claim CLM-00683')
    expect(ctx.selection.direction).toBe('forward (where it went)')
    expect(ctx.selection.path).toEqual(['Warranty claim CLM-00683', ...pathSteps(CLAIM_FORWARD).map((chip) => chip.label)])
    expect(ctx.selection.path.slice(6, 9)).toEqual(['84 pumps', '24 shipments', '19 customers'])
    expect(ctx.selection.selected_card.name).toBe('CLM-00683')
    expect(ctx.summary[5]).toBe('Step 6 · other pumps built with the same lot: 84')
    click('g:other_pumps')
    await waitFor(() => expect(published().summary[5]).toMatch(/^Step 6 · other pumps built with the same lot: 84 \(shown: SN-YP-1132-001, /))
    ctx = published()
    expect(ctx.selection.selected_card).toMatchObject({ name: '84 pumps', step: 6, count: 84 })
    expect(JSON.stringify(ctx)).not.toMatch(/simulated|demo|synthetic/i)
    // the pure context as well: nothing on the screen yet
    expect(traceHelpContext(null, null, { kind: 'start' }, null)).toEqual({ title: 'Knowledge graph - trace' })
  })
})
