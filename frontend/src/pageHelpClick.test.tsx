// 24-Dec: a click on a number, a card, a chart point or a graph card writes a question into the page assistant's text box
// (pageHelpClick.tsx + components/PageHelpWidget.tsx): fill, replace, the user's own / changed text kept, after sending,
// the panel closed, the page's own click still working, another page, a drag, the keyboard, and a question on each page.
// ECharts, 3D and fetch are fakes; no AI call.
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { forecastAsk, lifecycleAsk, readingAsk } from './charts/chartAsk'
import PageHelpWidget from './components/PageHelpWidget'
import { PageHelpProvider, usePageHelpContext } from './pageHelp'
import type { PageHelpContext, PageHelpPage } from './pageHelpApi'
import { askAbout, isOrAre, offerAsk, questionFor } from './pageHelpClick'
import { charts, lastChart } from './test/fakeEcharts'
import { type Replies, callsTo, fakeFetch } from './test/fakeFetch'
import { OVERVIEW_ALL } from './test/lifecycleReplies'
import { MACHINES, MACHINES_OVERVIEW } from './test/maintenanceMachinesReplies'
import { replies as pumpReplies } from './test/pumpReplies'
import { ASHA, renderAt } from './test/render'

vi.mock('./charts/echarts', () => import('./test/fakeEcharts'))
vi.mock('./charts/echartsGraph', () => ({}))

const HELP: Replies = {
  '/api/page-help/start': { body: { greeting: 'Hello from the page.', suggestions: [] } },
  '/api/page-help/suggest': { body: { suggestions: [], tokens: 0 } },
  '/api/page-help/ask': { body: { answer: 'It is fine.', mode: 'page', suggestions: [], chat_id: null, question_id: null, link: null, rows_preview: null, tokens: 1, error: null } },
}
const PUMP: PageHelpContext = { title: 'Product Lifecycle', selection: { product: 'FG1', product_name: 'Trochoid pump GX-280-1B' }, summary: [] }
const MACHINE: PageHelpContext = { title: 'Machine Maintenance', selection: { machine: 'MC03' }, summary: [] }

beforeEach(() => window.sessionStorage.clear())
afterEach(() => {
  window.sessionStorage.clear()
  charts.length = 0
})

const box = () => screen.getByRole('textbox', { name: 'Your question about this page' }) as HTMLTextAreaElement
const openPanel = async () => {
  fireEvent.click(await screen.findByRole('button', { name: 'Ask about this page' }))
  await waitFor(() => expect(box()).toBeInTheDocument())
}
/** A real mouse click: detail 1 (0 is the keyboard's). */
const click = (el: Element, at = {}) => fireEvent.click(el, { detail: 1, ...at })

const opened = vi.fn()
function Tiles({ page, context }: { page: PageHelpPage; context: PageHelpContext }) {
  usePageHelpContext(page, context)
  return (
    <div>
      <p {...askAbout({ name: 'RFQ win rate', value: '36.8%' })} data-testid="rate">36.8% <button type="button">Info</button></p>
      <button type="button" onClick={opened} {...askAbout({ name: 'Open orders', value: '12' })}>Orders 12</button>
      <button type="button">Tab</button>
      <p>Plain text</p>
    </div>
  )
}
function Pages() {
  const [second, setSecond] = useState(false)
  return (
    <>
      <Tiles page={second ? 'maintenance' : 'lifecycle'} context={second ? MACHINE : PUMP} />
      <button type="button" onClick={() => setSecond(true)}>Other page</button>
    </>
  )
}
async function start(open = true) {
  opened.mockClear()
  const fetch = fakeFetch(HELP)
  renderAt('/lifecycle', <PageHelpProvider user={ASHA.username}><Pages /><PageHelpWidget me={ASHA} title="Product Lifecycle" /></PageHelpProvider>)
  if (open) await openPanel()
  return fetch
}
const RATE = 'Product Lifecycle, Trochoid pump GX-280-1B: RFQ win rate is 36.8%. What does this mean?'
const ORDERS = 'Product Lifecycle, Trochoid pump GX-280-1B: open orders are 12. What does this mean?'
const orders = () => screen.getByRole('button', { name: 'Orders 12' })

describe('A click on the page writes a question', () => {
  it('fills the box, says so, takes no focus and asks nothing; the next click replaces it', async () => {
    const fetch = await start()
    const focused = document.activeElement
    click(screen.getByTestId('rate'))
    expect(box()).toHaveValue(RATE)
    expect(box()).toHaveAttribute('data-lit')
    expect(document.querySelector('[data-help-said]')).toHaveTextContent('A question about RFQ win rate is in the chat box.')
    expect(document.activeElement).toBe(focused)
    click(orders())
    expect(box()).toHaveValue(ORDERS)
    expect(callsTo(fetch, '/api/page-help/ask')).toHaveLength(0)
  })

  it('keeps typed text and a changed question; an emptied box is filled again', async () => {
    await start()
    fireEvent.change(box(), { target: { value: 'My own question' } })
    click(screen.getByTestId('rate'))
    expect(box()).toHaveValue('My own question')
    fireEvent.change(box(), { target: { value: '' } })
    click(screen.getByTestId('rate'))
    expect(box()).toHaveValue(RATE)
    fireEvent.change(box(), { target: { value: `${RATE} Is it good?` } })
    click(orders())
    expect(box()).toHaveValue(`${RATE} Is it good?`)
    fireEvent.change(box(), { target: { value: '' } })
    click(orders())
    expect(box()).toHaveValue(ORDERS)
  })

  it('fills again after the question was sent', async () => {
    const fetch = await start()
    click(screen.getByTestId('rate'))
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(box()).toHaveValue(''))
    expect(await screen.findByText('It is fine.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/page-help/ask').length).toBeGreaterThan(0)
    click(orders())
    expect(box()).toHaveValue(ORDERS)
  })

  it('does nothing while the panel is closed', async () => {
    await start(false)
    click(orders())
    expect(opened).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('dialog', { name: 'Page assistant' })).toBeNull()
    expect(document.documentElement).not.toHaveAttribute('data-ask-clicks')
    await openPanel()
    expect(box()).toHaveValue('')
  })

  it("leaves the page's own click working, by mouse and by keyboard", async () => {
    await start()
    click(orders())
    expect(opened).toHaveBeenCalledTimes(1)
    fireEvent.change(box(), { target: { value: '' } })
    fireEvent.click(orders(), { detail: 0 }) // Enter / Space on a button: a click with detail 0
    expect(opened).toHaveBeenCalledTimes(2)
    expect(box()).toHaveValue(ORDERS)
  })

  it('leaves buttons, a button inside a tile and plain text alone', async () => {
    await start()
    for (const el of [screen.getByRole('button', { name: 'Tab' }), screen.getByRole('button', { name: 'Info' }), screen.getByText('Plain text')]) click(el)
    expect(box()).toHaveValue('')
  })

  it('takes a drag for no click', async () => {
    await start()
    const rate = screen.getByTestId('rate')
    const pointer = (type: string, x: number) => act(() => { rate.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: x, clientY: 5 })) })
    pointer('pointerdown', 10); pointer('pointerup', 60)
    click(rate)
    act(() => offerAsk({ card: 'the part Shaft' }, rate))
    expect(box()).toHaveValue('')
    pointer('pointerdown', 10); pointer('pointerup', 12)
    click(rate)
    expect(box()).toHaveValue(RATE)
    // the 3D graph's library sends a pointerup of its own (another pointer, at 0, 0) after each press: no drag
    pointer('pointerdown', 300)
    act(() => { document.dispatchEvent(Object.assign(new MouseEvent('pointerup', { bubbles: true }), { pointerId: 9 })) })
    act(() => offerAsk({ item: '', card: 'the RFQ RFQ-1' }, rate))
    expect(box()).toHaveValue('Product Lifecycle: Tell me about the RFQ RFQ-1.')
  })

  it('ignores a dialog lying over the assistant', async () => {
    await start()
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    dialog.innerHTML = '<p data-ask=\'{"name":"Cost","value":"5"}\'>5</p>'
    document.body.append(dialog)
    click(dialog.firstElementChild!)
    expect(box()).toHaveValue('')
    dialog.remove()
  })

  it("another page: the old page's question goes, also a changed one; typed text stays", async () => {
    await start()
    click(screen.getByTestId('rate'))
    fireEvent.change(box(), { target: { value: `${RATE} Why?` } })
    click(screen.getByRole('button', { name: 'Other page' }))
    await waitFor(() => expect(box()).toHaveValue(''))
    click(orders())
    expect(box()).toHaveValue('Machine Maintenance, machine MC03: open orders are 12. What does this mean?')
  })
})

describe('The words of a question', () => {
  const ask = (about: Parameters<typeof questionFor>[2], most?: number) => questionFor('lifecycle', PUMP, about, most)
  it('ends by what was clicked, and never says where the data is from', () => {
    expect(ask({ name: 'Win rate', value: '', missing: true })).toMatch(/there is no value for win rate\. What is missing\?$/)
    expect(ask({ item: '', card: 'the customer Northern Tech', value: 'Pune' })).toBe('Product Lifecycle: Tell me about the customer Northern Tech (Pune).')
    expect(ask({ chart: 'Win rate per month', at: 'Nov-2026', value: '32.5 %' })).toMatch(/shows 32\.5 % for Nov-2026\. How does this compare/)
    expect(ask({ name: 'Simulated runs', value: '4 (demo data)' })).not.toMatch(/demo|simulated|synthetic/i)
    expect(ask({ name: 'Runs' })).toBe('')
    expect(ask({ name: 'Runs', value: 'x'.repeat(900) }, 200).length).toBeLessThanOrEqual(200)
    expect([isOrAre('Flagged runs'), isOrAre('Win rate'), isOrAre('Cost for 3 pumps'), isOrAre('Status')]).toEqual(['are', 'is', 'is', 'is'])
  })

  it('names the period of a chart point', () => {
    const trend = { type: 'trend', title: 'Win rate', unit: 'pct', categories: ['Oct', 'Nov'], series: [{ name: 'Win rate', values: [31, 32.5] }] }
    expect(lifecycleAsk(trend as never, { index: 1, series: 0 })).toMatchObject({ chart: 'Win rate', at: 'Nov', value: expect.stringContaining('32.5') })
    expect(lifecycleAsk(trend as never, { index: 9, series: null })).toBeNull()
    const series = MACHINES.types[0].forecast!.series
    expect(forecastAsk('Flagged readings per 14 days', series, { index: 0, series: null })?.value).toMatch(/%/)
    expect(readingAsk({ lines: [] } as never, [], { index: 0, series: 0 })).toBeNull()
  })
})

describe('One question on each page', () => {
  const app = async (path: string, replies: Replies) => {
    fakeFetch({ '/api/me': { body: ASHA }, '/api/page-help/chats': { body: { chats: [] } }, ...replies, ...HELP })
    renderAt(path, <App />)
    await openPanel()
  }
  it('Product Lifecycle: a stage card, whose popup opens as before', async () => {
    await app('/lifecycle?scope=all', { '/api/lifecycle/v2/overview': { body: OVERVIEW_ALL } })
    await waitFor(() => expect(document.querySelector('[data-stage="rfq"]')).not.toBeNull())
    click(document.querySelector('[data-stage="rfq"]')!)
    expect(box().value).toMatch(/^Product Lifecycle, .*RFQ win rate is 32\.5 ?%\. What does this mean\?$/)
    await waitFor(() => expect(window.location.search).toContain('stage=rfq'))
  })

  it('Machine Maintenance: a machine type card and the forecast tile', async () => {
    await app('/maintenance', { '/api/maintenance': { body: MACHINES_OVERVIEW }, '/api/maintenance/machines': { body: MACHINES } })
    await waitFor(() => expect(document.querySelector('[data-type-card="turning"] [data-card-open]')).not.toBeNull())
    click(document.querySelector('[data-type-card="turning"] [data-card-open]')!)
    expect(box().value).toMatch(/^Machine Maintenance, Turning centre.*: share of normal runs is \d+%\. What does this mean\?$/)
    await waitFor(() => expect(document.querySelector('[data-forecast-tile]')).not.toBeNull())
    click(document.querySelector('[data-forecast-tile]')!)
    expect(box().value).toMatch(/usual share of flagged readings for the next 14 days of .* is .*%\. What does this mean\?$/)
  })

  it('Cost Estimator: a part card', async () => {
    await app('/cost/pump/5/parts', pumpReplies())
    await waitFor(() => expect(document.querySelector('[data-pump-part="1"]')).not.toBeNull())
    click(document.querySelector('[data-pump-part="1"]')!)
    expect(box().value).toMatch(/^Cost Estimator, .*: Tell me about the part .* \(.*in one pump.*\)\.$/)
  })

  it('Knowledge graph: a fact of the top card, then a card on the 2D graph (still selected as before)', async () => {
    const node = (type: string, key: string, label: string, sub: string) => ({ id: `${type}:${key}`, type, type_name: type === 'rfq' ? 'RFQ' : type, key, label, sub, amount: null, amount_text: '' })
    const top = node('customer', '14', 'Sakura Pumps', 'Pune')
    const rfq = node('rfq', 'RFQ-1', 'RFQ-1', 'Won')
    await app('/graph?step=customer:14', {
      '/api/graph/types': { body: { types: [] } },
      '/api/graph/lifecycle?step=customer%3A14': { body: {
        mode: 'lifecycle', node: top, path: [top], period: { fy: '', label: 'All', from: '', to: '', so_far: true, text: 'All data' }, neighbours: [rfq],
        edges: [{ id: 'e', source: top.id, target: rfq.id, type: 'RFQS' }], notes: [], state: 'open', groups: [{ edge: 'RFQS', band: 'RFQS', type: 'rfq', shown: 1, total: 1 }],
        stage_index: 1, stages: [], next_band: 'RFQS', reason: null, top_facts: [{ label: 'RFQs won / lost', value: '18 / 27', source: 'real' }] } },
    })
    await waitFor(() => expect(lastChart()?.on.mock.calls.some(([event]) => event === 'click')).toBe(true))
    await waitFor(() => expect(document.querySelector('[data-ask*="won / lost"]')).not.toBeNull())
    click(document.querySelector('[data-ask*="won / lost"]')!)
    expect(box()).toHaveValue('Knowledge graph, customer Sakura Pumps: RFQs won / lost is 18 / 27. What does this mean?')
    const pick = lastChart().on.mock.calls.find(([event]) => event === 'click')![1] as (p: unknown) => void
    act(() => pick({ dataType: 'node', data: { id: rfq.id } }))
    await waitFor(() => expect(box().value).toMatch(/^Knowledge graph: Tell me about the RFQ RFQ-1 \(Won\)\.$/))
    expect(document.querySelector('[data-ask*="won / lost"]')).toBeNull() // the details are the picked card's now
  })
})
