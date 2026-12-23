// 18-Dec: the page assistant (PageHelpWidget.tsx + pageHelp.tsx): the robot button on the signed-in pages (not on the
// Login page, not on the Assistant), the panel opening and closing with the conversation kept, the greeting and its
// suggestions, a suggestion asking, a page answer, a data answer with its rows preview and "Open in Assistant", the
// 429 / 503 errors, the question length limit, the keyboard (Enter / Shift+Enter / Escape), "New chat", the
// context the Product Lifecycle page publishes - and no demo / simulated / synthetic words.
// 19-Dec: the streamed answer (typing dots, words as they come, "Checking the database...", reset, error events,
// the fall back to the plain ask) - fake event streams from test/sseStream.ts.
// 19-Dec: in full screen the button and the panel are drawn inside the full-screen element, with the conversation, the
// typed question and an answer being written kept (jsdom has no Fullscreen API: document.fullscreenElement is stubbed
// and 'fullscreenchange' sent by hand). The Knowledge graph's own full screen: GraphPage.test.tsx.
// 19-Dec owner ("the questions are not going, it is staying, and follow-up questions are not coming"): the real flow
// over the stream twice and more in a row (chip, Enter, Send), the chips under the newest answer with their caption,
// follow-ups after a data answer, "New chat" greeting again, the chips back after a failed question, the
// stream let go after its done event and given up when it stalls.
// 19-Dec owner ("I told before only - no hardcode, AI suggestion questions should come"): every chip comes from
// /api/page-help/suggest (the AI) - the opening ones (a placeholder, then the chips), after an answer without
// follow-ups, after a data answer; a click on the page refreshes them only while the greeting is the last word
// (debounced, cached); a failed suggest is no chips, never a fixed list.
// 19-Dec owner ("still hardcode questions coming"): the saved conversation is versioned (STORAGE_VERSION) - a save
// from before the AI-only chips (no version, old fixed chips) is dropped on load; a current one is restored.
// 19-Dec owner decision: on the Product Lifecycle only the answers, streamed words, chips and follow-ups keep the basis
// words (Real / Simulated / Estimated / Predicted / Missing; demo / synthetic still go); every other page (the no-demo-
// word tests run on Machine Maintenance), the greeting and a data answer are cleaned as before.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { PageHelpProvider, STORAGE_VERSION, trimContext, usePageHelpContext } from '../pageHelp'
import { type PageHelpContext, type PageHelpPage, STREAM_STALLED, askStream } from '../pageHelpApi'
import { type Replies, type Reply, callsTo, fakeFetch } from '../test/fakeFetch'
import { OVERVIEW_ALL, STAGE_PRODUCTION } from '../test/lifecycleReplies'
import { ASHA, renderAt } from '../test/render'
import { sseReply, sseStream } from '../test/sseStream'
import type { Me } from '../types'
import LifecyclePage from './LifecyclePage'
import PageHelpWidget, { CHIPS_WAIT_MS } from './PageHelpWidget'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

// both: a save left over from the last test's late update must not greet the next one
beforeEach(() => {
  window.sessionStorage.clear()
})
afterEach(() => {
  window.sessionStorage.clear()
})

const START = '/api/page-help/start'
const ASK = '/api/page-help/ask'
const SUGGEST = '/api/page-help/suggest'
const SAVE = '/api/page-help/chats/save'
const DEMO_WORDS = /\b(demo|simulated|synthetic)\b/i

// 19-Dec: /start brings only the greeting sentence; the chips are the AI's (/suggest)
const GREETING: Reply = { body: { greeting: 'This page shows the lifecycle of one product.', suggestions: [] } }
const OPENING_CHIPS = ['Which step needs attention?', 'What should we do next?', 'How is delivery doing?']
const OPENING: Reply = { body: { suggestions: OPENING_CHIPS, tokens: 900 } }
const placeholder = () => document.querySelector('[data-help-chips-loading]')

/** A JSON reply the test sends when it wants (a suggest call still being written). */
function heldReply() {
  let feed!: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({ start(c) { feed = c } })
  return {
    reply: { body } as Reply,
    send(data: unknown) {
      feed.enqueue(new TextEncoder().encode(JSON.stringify(data)))
      feed.close()
    },
  }
}

function answer(over: Record<string, unknown> = {}): Reply {
  return {
    body: {
      answer: 'Delivery is in progress:\n- 3 shipments in transit\n- on-time 92%', mode: 'page', suggestions: ['What about shipment?'],
      chat_id: null, question_id: null, link: null, rows_preview: null, tokens: 120, error: null, ...over,
    },
  }
}

/** A page that publishes a context (as a real page does with usePageHelpContext). */
function Publisher({ page, context }: { page: PageHelpPage; context: PageHelpContext }) {
  usePageHelpContext(page, context)
  return <p>{context.title} page</p>
}

const LIFECYCLE_CONTEXT: PageHelpContext = {
  title: 'Product Lifecycle', selection: { product: 'FG00849', stage: 'delivery' }, summary: ['Delivery: In progress - 3 shipments in transit'],
}
// a page without basis labels: every demo / simulated / synthetic word goes there
const MAINTENANCE = { page: 'maintenance' as PageHelpPage, context: { title: 'Machine Maintenance' } }

function widget(replies: Replies, { me = ASHA, context = LIFECYCLE_CONTEXT, page = 'lifecycle' }:
  { me?: Me; context?: PageHelpContext; page?: PageHelpPage } = {}) {
  const fetch = fakeFetch({ [SUGGEST]: OPENING, ...replies })
  renderAt('/lifecycle', (
    <PageHelpProvider user={me.username}>
      <Publisher page={page} context={context} />
      <PageHelpWidget me={me} title="Product Lifecycle" />
    </PageHelpProvider>
  ))
  return fetch
}

const button = () => screen.getByRole('button', { name: 'Ask about this page' })
const panel = () => screen.queryByRole('dialog', { name: 'Page assistant' })
const log = () => within(screen.getByRole('log', { name: 'Conversation' }))
const box = () => screen.getByRole('textbox', { name: 'Your question about this page' }) as HTMLTextAreaElement

async function openWithGreeting() {
  fireEvent.click(button())
  expect(await screen.findByText('This page shows the lifecycle of one product.')).toBeInTheDocument()
  await waitFor(() => expect(placeholder()).toBeNull()) // the AI's chips came (or none did)
}

describe('Page assistant: where the button is', () => {
  it('shows the robot button on a signed-in page and asks nothing until it is opened', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA }, '/api/history': { body: { questions: [], page: 1, pages: 1, count: 0, has_previous: false, has_next: false,
      usage: { rows: [], period_start: '', period_end: '', week_start: '', week_end: '' } } } })
    window.history.pushState(null, '', '/history')
    render(<App />)
    const robot = await screen.findByRole('button', { name: 'Ask about this page' })
    expect(robot).toHaveAttribute('title', 'Ask about this page')
    expect(robot).toHaveAttribute('aria-expanded', 'false')
    expect(robot.querySelectorAll('svg')).toHaveLength(2) // the robot and its gear
    expect(callsTo(fetch, START)).toHaveLength(0)
  })

  it('is not on the Login page', async () => {
    fakeFetch({ '/api/me': { status: 401, body: { detail: 'Please sign in.' } } })
    window.history.pushState(null, '', '/history')
    render(<App />)
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ask about this page' })).not.toBeInTheDocument()
  })

  it('is not on the Assistant page (its own question box is there)', async () => {
    fakeFetch({ '/api/me': { body: ASHA }, '/api/chats': { body: { chats: [], removed: [] } } })
    window.history.pushState(null, '', '/ask')
    render(<App />)
    await waitFor(() => expect(screen.getByLabelText('Your question')).toBeInTheDocument())
    expect(screen.queryByRole('button', { name: 'Ask about this page' })).not.toBeInTheDocument()
  })

  it('a page without a context of its own is sent as "other" with its title', async () => {
    const fetch = fakeFetch({ [START]: GREETING })
    renderAt('/history', (
      <PageHelpProvider user="asha"><PageHelpWidget me={ASHA} title="History" /></PageHelpProvider>
    ))
    await openWithGreeting()
    expect(callsTo(fetch, START)).toEqual([{ page: 'other', context: { title: 'History' } }])
    expect(screen.getByText('History', { selector: '[data-page-help-title]' })).toBeInTheDocument()
  })
})

describe('Page assistant: the panel and the conversation', () => {
  it('greets with the AI\'s 3 suggestions on opening, and keeps the conversation when closed and opened again', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    expect(callsTo(fetch, START)).toEqual([{ page: 'lifecycle', context: LIFECYCLE_CONTEXT }])
    expect(callsTo(fetch, SUGGEST)).toEqual([{ page: 'lifecycle', context: LIFECYCLE_CONTEXT, history: [] }])
    expect(button()).toHaveAttribute('aria-expanded', 'true')
    const chips = within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')
    expect(chips.map((c) => c.textContent)).toEqual(['Which step needs attention?', 'What should we do next?', 'How is delivery doing?'])
    expect(box()).toHaveFocus()

    fireEvent.click(chips[2]) // a chip asks its question
    expect(await screen.findByText('3 shipments in transit')).toBeInTheDocument()
    const body = callsTo(fetch, ASK)[0]
    expect(body).toMatchObject({ page: 'lifecycle', question: 'How is delivery doing?', history: [], chat_id: null })
    expect(body.context).toEqual(LIFECYCLE_CONTEXT)

    fireEvent.click(screen.getByRole('button', { name: 'Minimise' }))
    expect(panel()).not.toBeInTheDocument()
    fireEvent.click(button())
    expect(log().getByText('How is delivery doing?')).toBeInTheDocument() // still there
    expect(log().getByText('3 shipments in transit')).toBeInTheDocument()
    await act(() => new Promise((r) => setTimeout(r, 250)))
    expect(callsTo(fetch, START)).toHaveLength(1) // same page, same selection: no second greeting
    expect(callsTo(fetch, SUGGEST)).toHaveLength(1) // the answer had its own follow-up: no second suggest

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(panel()).not.toBeInTheDocument()
    expect(button()).toHaveFocus()
  })

  it('a page answer shows its bullets and the follow-up suggestion; the next question carries the history', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'How is delivery doing?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    const item = (await screen.findByText('on-time 92%')).closest('li[data-help-message]') as HTMLElement
    expect(item).toHaveAttribute('data-mode', 'page')
    expect(within(item).getAllByRole('listitem')).toHaveLength(2)
    expect(within(item).queryByRole('link')).not.toBeInTheDocument() // a page answer has no Assistant link
    expect(screen.getByRole('button', { name: 'What about shipment?' })).toBeInTheDocument()

    fireEvent.change(box(), { target: { value: 'And shipment?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, ASK)).toHaveLength(2))
    expect(callsTo(fetch, ASK)[1].history).toEqual([
      { role: 'user', text: 'How is delivery doing?' },
      { role: 'assistant', text: 'Delivery is in progress:\n- 3 shipments in transit\n- on-time 92%' },
    ])
  })

  it('a data answer shows at most 5 rows as a short list and "Open in Assistant"; the next question keeps its chat', async () => {
    const rows = Array.from({ length: 7 }, (_, i) => [`Customer ${i + 1}`, 1000000 + i])
    const fetch = widget({
      [START]: GREETING,
      [ASK]: answer({ answer: 'The top customers by sales.', mode: 'data', chat_id: 12, question_id: 40, link: '/c/12',
        rows_preview: { headers: ['Customer', 'Sales INR'], rows } }),
    })
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'Top customers by sales?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    const preview = await screen.findByRole('list', { name: 'First rows' })
    expect(within(preview).getAllByRole('listitem')).toHaveLength(5)
    expect(within(preview).getAllByRole('listitem')[0]).toHaveTextContent('Customer: Customer 1 · Sales INR: 10,00,000')
    expect(document.querySelector('table')).toBeNull()
    const link = screen.getByRole('link', { name: 'Open in Assistant' })
    expect(link).toHaveAttribute('href', '/c/12')

    fireEvent.change(box(), { target: { value: 'And last year?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, ASK)).toHaveLength(2))
    expect(callsTo(fetch, ASK)[1].chat_id).toBe(12)
    await waitFor(() => expect(screen.getAllByRole('link', { name: 'Open in Assistant' })).toHaveLength(2))

    fireEvent.click(screen.getAllByRole('link', { name: 'Open in Assistant' })[0]) // to the Assistant: the panel closes
    expect(window.location.pathname).toBe('/c/12')
    expect(panel()).not.toBeInTheDocument()
  })

  it('a trace answer shows "Open in Knowledge graph" to its trace view; other answers do not', async () => {
    const trace = {
      kind: 'trace', start: 'claim:CLM-00683', start_label: 'Warranty claim CLM-00683', direction: 'forward', rank: null,
      measure: null, period: null, path: [], path_text: 'Warranty claim CLM-00683 › lot LOT-1 › 84 other pumps', found: true,
      link: '/graph?trace=claim:CLM-00683&dir=forward', as_of: '2026-10-31',
    }
    let reply = answer({ answer: 'Lot LOT-1 went into 84 other pumps.\nPath: Warranty claim CLM-00683 › lot LOT-1 › 84 other pumps', mode: 'trace', trace })
    widget({ [START]: GREETING, [ASK]: () => reply })
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'Which customers got pumps built with the lot of claim CLM-00683?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    const link = await screen.findByRole('link', { name: /Open in Knowledge graph/ })
    expect(link).toHaveAttribute('href', '/graph?trace=claim:CLM-00683&dir=forward')
    expect(log().getByText(/Path: Warranty claim CLM-00683/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open in Assistant' })).toBeNull()

    reply = answer({ mode: 'trace', answer: 'No warranty claim CLM-404 in the records.', trace: { ...trace, found: false, link: null } })
    fireEvent.change(box(), { target: { value: 'And CLM-404?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(await screen.findByText('No warranty claim CLM-404 in the records.')).toBeInTheDocument()
    reply = answer({ trace: { ...trace, link: 'https://elsewhere.example/x' } }) // a page answer: never a trace link
    fireEvent.change(box(), { target: { value: 'What does this show?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(log().getAllByText(/Delivery is in progress/)).toHaveLength(1))
    expect(screen.getAllByRole('link', { name: /Open in Knowledge graph/ })).toHaveLength(1)

    fireEvent.click(link) // to the trace view: the panel closes
    expect(window.location.pathname + window.location.search).toBe('/graph?trace=claim:CLM-00683&dir=forward')
    expect(panel()).not.toBeInTheDocument()
  })

  it('says "daily limit reached" on a 429 and "not available right now" on a 503', async () => {
    let status = 429
    widget({ [START]: GREETING, [ASK]: () => ({ status, body: { error: 'limit' } }) })
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'Anything?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(await screen.findByText('Daily limit reached - please try again tomorrow.')).toBeInTheDocument()
    status = 503
    fireEvent.change(box(), { target: { value: 'Again?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(await screen.findByText('The assistant is not available right now - please try again in a little while.')).toBeInTheDocument()
    expect(screen.getAllByRole('alert')).toHaveLength(2)
  })

  it('a failed greeting is a friendly line, and questions can still be asked', async () => {
    widget({ [START]: { status: 503, body: { error: 'down' } }, [ASK]: answer() })
    fireEvent.click(button())
    expect(await screen.findByText(/not available right now/)).toBeInTheDocument()
    expect(box()).toBeEnabled()
  })

  it('cuts the question at the user\'s max_question_chars and counts near the end', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() }, { me: { ...ASHA, max_question_chars: 20 } })
    await openWithGreeting()
    expect(box()).toHaveAttribute('maxLength', '20')
    fireEvent.change(box(), { target: { value: 'x'.repeat(30) } })
    expect(box().value).toHaveLength(20)
    expect(screen.getByText('20/20')).toBeInTheDocument()
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, ASK)).toHaveLength(1))
    expect(callsTo(fetch, ASK)[0].question).toBe('x'.repeat(20))
  })

  it('Shift+Enter does not send, an empty box does not send, Escape closes', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
    fireEvent.change(box(), { target: { value: 'Line one' } })
    fireEvent.keyDown(box(), { key: 'Enter', shiftKey: true })
    expect(callsTo(fetch, ASK)).toHaveLength(0)
    fireEvent.keyDown(box(), { key: 'Escape' })
    expect(panel()).not.toBeInTheDocument()
    expect(button()).toHaveFocus()
  })

  it('"New chat" clears it and greets again', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'How is delivery doing?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await screen.findByText('on-time 92%')
    fireEvent.click(screen.getByRole('button', { name: 'New chat' }))
    expect(screen.queryByText('on-time 92%')).not.toBeInTheDocument()
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    expect(await screen.findByText('This page shows the lifecycle of one product.')).toBeInTheDocument()
  })

  it('moving to another page starts a new chat for it, greeted when open; the one before is saved', async () => { // 23-Dec: was one chat across pages
    const fetch = fakeFetch({ [START]: GREETING, [ASK]: answer(), [SUGGEST]: OPENING })
    let go: (page: 'lifecycle' | 'ml-dashboard') => void = () => {}
    function Pages() {
      const [page, setPage] = useState<'lifecycle' | 'ml-dashboard'>('lifecycle')
      go = setPage
      return page === 'lifecycle'
        ? <Publisher key="l" page="lifecycle" context={LIFECYCLE_CONTEXT} />
        : <Publisher key="m" page="ml-dashboard" context={{ title: 'ML Dashboard', summary: ['Customers at risk: high 4'] }} />
    }
    renderAt('/lifecycle', <PageHelpProvider user="asha"><Pages /><PageHelpWidget me={ASHA} title="x" /></PageHelpProvider>)
    await openWithGreeting()
    fireEvent.change(box(), { target: { value: 'How is delivery doing?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await screen.findByText('on-time 92%')

    act(() => go('ml-dashboard'))
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    expect(callsTo(fetch, START)[1].page).toBe('ml-dashboard')
    expect(log().queryByText('on-time 92%')).not.toBeInTheDocument() // 23-Dec: the earlier chat is in History now
    expect(callsTo(fetch, SAVE).at(-1)).toMatchObject({ page: 'lifecycle', chat_id: null })
    expect(screen.getByText('ML Dashboard', { selector: '[data-page-help-title]' })).toBeInTheDocument()
  })

  it('a click on the same page (another stage) adds no message: only the AI chips change (debounced, cached), never /start', async () => {
    // 19-Dec owner: "if I click some button that text is adding in that bot - not correct"; "no hardcode"
    const suggest = (init?: RequestInit) => {
      const stage = JSON.parse(String(init?.body)).context.selection.stage
      return stage === 'delivery' ? OPENING : { body: { suggestions: [`Why is ${stage} late?`, `What is the ${stage} scrap rate?`] } }
    }
    const fetch = fakeFetch({ [START]: GREETING, [SUGGEST]: suggest, [ASK]: answer() })
    let pick: (stage: string) => void = () => {}
    function Page() {
      const [stage, setStage] = useState('delivery')
      pick = setStage
      return <Publisher page="lifecycle" context={{ ...LIFECYCLE_CONTEXT, selection: { product: 'FG00849', stage } }} />
    }
    renderAt('/lifecycle', <PageHelpProvider user="asha"><Page /><PageHelpWidget me={ASHA} title="x" /></PageHelpProvider>)
    await openWithGreeting()
    expect(await screen.findByRole('button', { name: 'Which step needs attention?' })).toBeInTheDocument()
    const before = log().getAllByRole('listitem').length
    act(() => pick('production'))
    act(() => pick('quality'))                       // quick clicks: one call for the last one
    act(() => pick('production'))
    await act(() => new Promise((r) => setTimeout(r, CHIPS_WAIT_MS / 2)))
    expect(callsTo(fetch, SUGGEST)).toHaveLength(1)  // not yet: it waits for the clicks to stop
    expect(await screen.findByRole('button', { name: 'Why is production late?' })).toBeInTheDocument()
    expect(callsTo(fetch, SUGGEST).map((b) => b.context.selection.stage)).toEqual(['delivery', 'production'])
    expect(callsTo(fetch, START)).toHaveLength(1)    // never /start just to change chips
    expect(log().getAllByRole('listitem')).toHaveLength(before)   // no new greeting in the chat
    expect(document.querySelector('[data-help-chips]')).toHaveTextContent('Suggested questions')

    act(() => pick('delivery'))                      // back and forth: the chips written before, no new call
    expect(await screen.findByRole('button', { name: 'Which step needs attention?' })).toBeInTheDocument()
    act(() => pick('production'))
    expect(await screen.findByRole('button', { name: 'Why is production late?' })).toBeInTheDocument()
    expect(callsTo(fetch, SUGGEST)).toHaveLength(2)

    fireEvent.change(box(), { target: { value: 'How is it?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await screen.findByText('on-time 92%')
    expect(callsTo(fetch, ASK)[0].context.selection.stage).toBe('production')
    expect(screen.getByRole('button', { name: 'What about shipment?' })).toBeInTheDocument()

    act(() => pick('planning'))                      // after an answer: its follow-ups stay
    await act(() => new Promise((r) => setTimeout(r, CHIPS_WAIT_MS + 200)))
    expect(screen.getByRole('button', { name: 'What about shipment?' })).toBeInTheDocument()
    expect(document.querySelector('[data-help-chips]')).toHaveTextContent('Follow-up questions')
    expect(callsTo(fetch, SUGGEST)).toHaveLength(2)
    expect(callsTo(fetch, START)).toHaveLength(1)
  })

  it('keeps the conversation for the browser tab (sessionStorage)', async () => {
    widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    await waitFor(() => expect(window.sessionStorage.getItem('mi.pageHelp.asha') ?? '').toContain('This page shows the lifecycle'))
    expect(JSON.parse(window.sessionStorage.getItem('mi.pageHelp.asha')!).version).toBe(STORAGE_VERSION)
  })

  it('drops a conversation saved in the old format (no version, old fixed chips) on load: fresh greeting and AI chips', async () => {
    const OLD = {
      messages: [{ id: 1, role: 'assistant', kind: 'greeting', text: 'Old greeting from yesterday.', title: 'Product Lifecycle' }],
      suggestions: ['What does this path show?', 'What should we look at next?', 'What does this page show?'],
      chatId: null, startedKey: 'lifecycle||{"product":"FG00849","stage":"delivery"}',
    }
    window.sessionStorage.setItem('mi.pageHelp.asha', JSON.stringify(OLD))
    const fetch = widget({ [START]: GREETING })
    expect(window.sessionStorage.getItem('mi.pageHelp.asha')).toBeNull() // removed on load
    await openWithGreeting()
    expect(callsTo(fetch, START)).toHaveLength(1)
    expect(screen.queryByText('Old greeting from yesterday.')).not.toBeInTheDocument()
    for (const old of OLD.suggestions) expect(screen.queryByText(old)).not.toBeInTheDocument()
    const chips = within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')
    expect(chips.map((c) => c.textContent)).toEqual(OPENING_CHIPS)
    await waitFor(() => expect(JSON.parse(window.sessionStorage.getItem('mi.pageHelp.asha')!).version).toBe(STORAGE_VERSION))
  })

  it('drops a save that does not parse or has another version', async () => {
    for (const raw of ['{not json', JSON.stringify({ version: 1, messages: [], suggestions: ['What does this path show?'], chatId: null, startedKey: 'x' })]) {
      window.sessionStorage.setItem('mi.pageHelp.asha', raw)
      widget({ [START]: GREETING })
      expect(window.sessionStorage.getItem('mi.pageHelp.asha')).toBeNull()
      expect(screen.queryByText('What does this path show?')).not.toBeInTheDocument()
      cleanup()
    }
  })

  it('restores a conversation of the current version after a reload', async () => {
    widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    fireEvent.click(within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')[2])
    expect(await screen.findByText('3 shipments in transit')).toBeInTheDocument()
    await waitFor(() => expect(window.sessionStorage.getItem('mi.pageHelp.asha') ?? '').toContain('3 shipments in transit'))
    cleanup() // the reload: a new provider reads the save

    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    fireEvent.click(button())
    expect(log().getByText('How is delivery doing?')).toBeInTheDocument()
    expect(log().getByText('3 shipments in transit')).toBeInTheDocument()
    expect(log().getByText('This page shows the lifecycle of one product.')).toBeInTheDocument()
    await act(() => new Promise((r) => setTimeout(r, 250)))
    expect(callsTo(fetch, START)).toHaveLength(0) // same page and selection: no new greeting
    expect(window.sessionStorage.getItem('mi.pageHelp.asha') ?? '').toContain('3 shipments in transit')
  })

  it('shows no demo / simulated / synthetic words from the server', async () => {
    widget({
      [START]: { body: { greeting: 'This page shows demo records of one product.', suggestions: [] } },
      [SUGGEST]: { body: { suggestions: ['Which simulated step is late?', 'b', 'c'] } },
      [ASK]: answer({ answer: 'Synthetic data says:\n- 3 demo shipments in transit' }),
    }, MAINTENANCE)
    fireEvent.click(button())
    await screen.findByText('Which step is late?')
    fireEvent.change(box(), { target: { value: 'How?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await screen.findByText('3 shipments in transit')
    const labels = [...document.querySelectorAll('[aria-label], [title]')]
      .map((e) => `${e.getAttribute('aria-label') ?? ''} ${e.getAttribute('title') ?? ''}`).join(' ')
    expect(`${(panel() as HTMLElement).textContent} ${labels}`).not.toMatch(DEMO_WORDS)
  })
})

// 19-Dec: the answer streamed word by word (Server-Sent Events, /api/page-help/ask/stream). The tests above have no
// stream route (fakeFetch: 404), so they also prove the fall back to the plain /api/page-help/ask.
const STREAM = '/api/page-help/ask/stream'
const CHECKING = 'Checking the database...'
const streamingBubble = () => document.querySelector('[data-streaming]') as HTMLElement | null
const typing = () => document.querySelector('[data-typing]') as HTMLElement | null
const statusLine = () => document.querySelector('[data-help-status]') as HTMLElement | null
const done = (over: Record<string, unknown> = {}) => ({ type: 'done', ...(answer(over).body as Record<string, unknown>) })

function typeAndSend(question: string) {
  fireEvent.change(box(), { target: { value: question } })
  fireEvent.keyDown(box(), { key: 'Enter' })
}

describe('Page assistant: the streamed answer', () => {
  it('shows the typing dots until the first word, the words as they come, then the cleaned final answer', async () => {
    const stream = sseStream()
    const fetch = widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    expect(callsTo(fetch, STREAM)[0]).toMatchObject({ page: 'lifecycle', question: 'How is delivery doing?', history: [], chat_id: null })
    expect(typing()).not.toBeNull()                       // the dots, no status text: a page question
    expect(statusLine()).toBeNull()
    expect(streamingBubble()).toBeNull()
    expect(screen.queryByRole('group', { name: 'Suggested questions' })).not.toBeInTheDocument() // no chips while busy

    stream.send({ type: 'token', text: 'Delivery is ' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is'))
    expect(typing()).toBeNull()
    expect(screen.getByRole('button', { name: 'New chat' })).toBeDisabled()
    stream.send({ type: 'token', text: 'in progress' }, { type: 'token', text: ' with 3 shipments' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is in progress with 3 shipments'))
    expect(log().queryByText('on-time 92%')).not.toBeInTheDocument() // not finished yet

    stream.send(done())
    stream.end()
    const item = (await screen.findByText('on-time 92%')).closest('li[data-help-message]') as HTMLElement
    expect(item).toHaveAttribute('data-mode', 'page')
    expect(streamingBubble()).toBeNull()                    // the final answer took the streamed text's place
    expect(screen.queryByText(/with 3 shipments/)).not.toBeInTheDocument()
    expect(log().getAllByText(/Delivery is in progress/)).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'What about shipment?' })).toBeInTheDocument()
    expect(callsTo(fetch, ASK)).toHaveLength(0)            // streamed: no plain ask
  })

  it('a data hand-over shows "Checking the database..." until its first word, then the rows, the link and its chat', async () => {
    const streams = [sseStream(), sseStream()]
    let next = 0
    const fetch = widget({ [START]: GREETING, [STREAM]: () => streams[next++].reply })
    await openWithGreeting()
    typeAndSend('Top customers by sales?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    const [first, second] = streams
    first.send({ type: 'status', text: CHECKING })
    await waitFor(() => expect(statusLine()).toHaveTextContent(CHECKING))
    expect(streamingBubble()).toBeNull()

    first.send({ type: 'token', text: 'The top customers' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('The top customers'))
    expect(statusLine()).toBeNull()                         // gone with the first word
    expect(screen.queryByText(CHECKING)).not.toBeInTheDocument()

    first.send(done({ answer: 'The top customers by sales.', mode: 'data', chat_id: 12, question_id: 40, link: '/c/12', suggestions: [],
      rows_preview: { headers: ['Customer', 'Sales INR'], rows: [['Customer 1', 1000000], ['Customer 2', 900000]] } }))
    first.end()
    const preview = await screen.findByRole('list', { name: 'First rows' })
    expect(within(preview).getAllByRole('listitem')[0]).toHaveTextContent('Customer: Customer 1 · Sales INR: 10,00,000')
    expect(screen.getByRole('link', { name: 'Open in Assistant' })).toHaveAttribute('href', '/c/12')
    expect(screen.getByText('The top customers by sales.').closest('li[data-help-message]')).toHaveAttribute('data-mode', 'data')
    expect(streamingBubble()).toBeNull()

    typeAndSend('And last year?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    expect(callsTo(fetch, STREAM)[1].chat_id).toBe(12)      // the chat of the hand-over is kept
    second.send(done({ answer: 'Last year too.', mode: 'data', chat_id: 12, link: '/c/12' }))
    second.end()
    expect(await screen.findByText('Last year too.')).toBeInTheDocument()
  })

  it('keeps half events until the rest comes (a stream cut anywhere)', async () => {
    widget({ [START]: GREETING, [STREAM]: sseReply([
      { type: 'status', text: CHECKING }, { type: 'token', text: 'The top ' }, { type: 'token', text: 'customers.' },
      done({ answer: 'The top customers by sales.', mode: 'data', chat_id: 7, link: '/c/7' }),
    ], 5) })
    await openWithGreeting()
    typeAndSend('Top customers?')
    expect(await screen.findByText('The top customers by sales.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open in Assistant' })).toHaveAttribute('href', '/c/7')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('a reset takes the streamed text back', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('Which customers bought most?')
    stream.send({ type: 'token', text: 'From the page data' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('From the page data'))
    stream.send({ type: 'reset' }, { type: 'status', text: CHECKING })
    await waitFor(() => expect(statusLine()).toHaveTextContent(CHECKING))
    expect(streamingBubble()).toBeNull()
    expect(screen.queryByText(/From the page data/)).not.toBeInTheDocument()
    stream.send({ type: 'token', text: 'Customer 1 bought most.' }, done({ answer: 'Customer 1 bought most.', mode: 'data', chat_id: 3, link: '/c/3' }))
    stream.end()
    await waitFor(() => expect(streamingBubble()).toBeNull())
    expect(log().getAllByText('Customer 1 bought most.')).toHaveLength(1)
  })

  it('an error event drops the streamed text and shows the friendly line (429 daily limit, 503 not available)', async () => {
    const streams = [sseStream(), sseStream()]
    let next = 0
    const fetch = widget({ [START]: GREETING, [STREAM]: () => streams[next++].reply })
    await openWithGreeting()
    typeAndSend('Anything?')
    streams[0].send({ type: 'token', text: 'Half an answer' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Half an answer'))
    streams[0].send({ type: 'error', status: 429, message: 'Every model has reached its daily limit.' })
    expect(await screen.findByText('Daily limit reached - please try again tomorrow.')).toBeInTheDocument()
    expect(screen.queryByText('Half an answer')).not.toBeInTheDocument()
    expect(streamingBubble()).toBeNull()

    typeAndSend('Again?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    streams[1].send({ type: 'status', text: CHECKING }, { type: 'error', status: 503, message: 'No model answered.' })
    expect(await screen.findByText('The assistant is not available right now - please try again in a little while.')).toBeInTheDocument()
    expect(statusLine()).toBeNull()
    expect(screen.getAllByRole('alert')).toHaveLength(2)
    expect(callsTo(fetch, ASK)).toHaveLength(0)
  })

  it('a stream that ends without its answer is a friendly line, not a half answer', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('Anything?')
    stream.send({ type: 'token', text: 'Half an answer' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Half an answer'))
    stream.end()
    expect(await screen.findByText('The server cannot be reached right now - please try again.')).toBeInTheDocument()
    expect(screen.queryByText('Half an answer')).not.toBeInTheDocument()
  })

  it('a refused question on the stream route (400, 429 as JSON) is shown as before, without a second ask', async () => {
    let status = 400
    const fetch = widget({ [START]: GREETING, [STREAM]: () => ({ status, body: { detail: 'refused', error: 'refused' } }), [ASK]: answer() })
    await openWithGreeting()
    typeAndSend('x')
    expect(await screen.findByText('That question could not be read - please shorten it or ask it another way.')).toBeInTheDocument()
    status = 429
    typeAndSend('y')
    expect(await screen.findByText('Daily limit reached - please try again tomorrow.')).toBeInTheDocument()
    expect(callsTo(fetch, STREAM)).toHaveLength(2)
    expect(callsTo(fetch, ASK)).toHaveLength(0)
  })

  it('no stream route (404) asks the plain way; a chat that is not the user\'s own then fails there too', async () => {
    let plain: Reply = answer()
    // the stream route missing: Django's JSON 404 for any other /api/ address
    const fetch = widget({ [START]: GREETING, [STREAM]: { status: 404, body: { detail: 'Not found.' } }, [ASK]: () => plain })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    expect(await screen.findByText('on-time 92%')).toBeInTheDocument()
    expect(callsTo(fetch, STREAM)).toHaveLength(1)
    expect(callsTo(fetch, ASK)).toEqual([callsTo(fetch, STREAM)[0]])  // the same body
    plain = { status: 404, body: { detail: 'Not found.' } }
    typeAndSend('Again?')
    expect(await screen.findByText('Something went wrong - please try again.')).toBeInTheDocument()
    expect(callsTo(fetch, ASK)).toHaveLength(2)
  })

  it('a stream that is not an event stream (e.g. an HTML page from a proxy) asks the plain way', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer(),
      [STREAM]: { body: new Blob(['<html>proxy</html>']), headers: { 'Content-Type': 'text/html' } } })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    expect(await screen.findByText('on-time 92%')).toBeInTheDocument()
    expect(callsTo(fetch, ASK)).toHaveLength(1)
  })

  it('shows no demo / simulated / synthetic words while streaming', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply }, MAINTENANCE)
    await openWithGreeting()
    typeAndSend('How?')
    stream.send({ type: 'token', text: 'The demo records show ' }, { type: 'token', text: '3 simulated shipments' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('3 shipments'))
    expect((panel() as HTMLElement).textContent).not.toMatch(DEMO_WORDS)
    stream.send(done({ answer: 'Synthetic data says:\n- 3 demo shipments in transit' }))
    stream.end()
    await screen.findByText('3 shipments in transit')
    expect((panel() as HTMLElement).textContent).not.toMatch(DEMO_WORDS)
  })

  it('a move to another page while the answer is written lets it finish in its own chat, then starts the new page\'s', async () => {
    const stream = sseStream()
    const fetch = fakeFetch({ [START]: GREETING, [STREAM]: stream.reply, [SUGGEST]: OPENING })
    let go: (page: 'lifecycle' | 'ml-dashboard') => void = () => {}
    function Pages() {
      const [page, setPage] = useState<'lifecycle' | 'ml-dashboard'>('lifecycle')
      go = setPage
      return page === 'lifecycle'
        ? <Publisher key="l" page="lifecycle" context={LIFECYCLE_CONTEXT} />
        : <Publisher key="m" page="ml-dashboard" context={{ title: 'ML Dashboard', summary: ['Customers at risk: high 4'] }} />
    }
    renderAt('/lifecycle', <PageHelpProvider user="asha"><Pages /><PageHelpWidget me={ASHA} title="x" /></PageHelpProvider>)
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    stream.send({ type: 'token', text: 'Delivery is ' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is'))
    act(() => go('ml-dashboard'))
    await act(() => new Promise((r) => setTimeout(r, 300)))
    expect(callsTo(fetch, START)).toHaveLength(1)            // no greeting yet: the answer is still being written
    expect(streamingBubble()).toHaveTextContent('Delivery is')
    stream.send(done())
    stream.end()
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    expect(callsTo(fetch, START)[1].page).toBe('ml-dashboard')
    // 23-Dec: the answer is in its own chat (saved for its page), one click away
    const saved = callsTo(fetch, SAVE).at(-1)
    expect(saved.page).toBe('lifecycle')
    expect(saved.messages.at(-1)).toMatchObject({ kind: 'answer', text: expect.stringContaining('on-time 92%') })
    expect(log().queryByText('on-time 92%')).not.toBeInTheDocument()
    expect(await screen.findByText('Your answer about Product Lifecycle is ready.')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Show it' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Show it' }))
    expect(log().getByText('on-time 92%')).toBeInTheDocument()
    expect(screen.getByText('Product Lifecycle', { selector: '[data-page-help-title]' })).toBeInTheDocument()
    expect(screen.queryByText(/is ready\.$/)).not.toBeInTheDocument()
  })

  // 19-Dec: the AI's own follow-up questions (the FOLLOW_UPS line of its reply, taken off by the server)
  it('the chips after an answer are the done reply\'s suggestions, and replace the greeting\'s', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    expect(screen.getByRole('button', { name: 'Which step needs attention?' })).toBeInTheDocument()
    typeAndSend('How is delivery doing?')
    stream.send({ type: 'token', text: 'Delivery is in progress.' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is in progress.'))
    const ai = ['Which lanes are late most often?', 'What should logistics change first?', 'How is shipment doing?']
    stream.send(done({ answer: 'Delivery is in progress.', suggestions: ai }))
    stream.end()
    const chips = await screen.findByRole('group', { name: 'Suggested questions' })
    expect(within(chips).getAllByRole('button').map((b) => b.textContent)).toEqual(ai)
    expect(screen.queryByRole('button', { name: 'Which step needs attention?' })).not.toBeInTheDocument()
  })

  it('never shows a FOLLOW_UPS line that comes in a streamed token, nor its start', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    stream.send({ type: 'token', text: 'Delivery is late.\nFOLLOW_U' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is late.'))
    expect((panel() as HTMLElement).textContent).not.toMatch(/FOLLOW/i)
    stream.send({ type: 'token', text: 'PS: Why late? | What next? | Which lanes?' })
    await act(() => new Promise((r) => setTimeout(r, 20)))
    expect(streamingBubble()).toHaveTextContent('Delivery is late.')
    expect((panel() as HTMLElement).textContent).not.toMatch(/FOLLOW|Why late\?/i)
    stream.send(done({ answer: 'Delivery is late.\n**FOLLOW_UPS:** Why late? | What next?', suggestions: ['Why late?', 'What next?'] }))
    stream.end()
    await waitFor(() => expect(streamingBubble()).toBeNull())
    expect(log().getByText('Delivery is late.')).toBeInTheDocument()
    expect(log().queryByText(/FOLLOW_|FOLLOW[ -]?UPS?\s*:/i)).not.toBeInTheDocument() // (the chips' caption may say "Follow-up")
    expect(screen.getByRole('button', { name: 'Why late?' })).toBeInTheDocument()   // a chip, not answer text
  })
})

// 19-Dec owner: "when I gave full screen that bot going hide - don't hide, stay on that page only"
describe('Page assistant: in full screen', () => {
  let shown: Element | null = null   // document.fullscreenElement
  let webkit: Element | null = null  // the older document.webkitFullscreenElement
  beforeEach(() => {
    shown = null
    webkit = null
    Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => shown })
    Object.defineProperty(document, 'webkitFullscreenElement', { configurable: true, get: () => webkit })
  })
  afterEach(() => {
    delete (document as { fullscreenElement?: unknown }).fullscreenElement
    delete (document as { webkitFullscreenElement?: unknown }).webkitFullscreenElement
    document.querySelectorAll('[data-test-full]').forEach((el) => el.remove())
  })

  /** An element the browser would show in full screen (as a page's graph): only it and what is inside it are seen. */
  function fullElement(): HTMLElement {
    const el = document.createElement('div')
    el.setAttribute('data-test-full', '')
    document.body.appendChild(el)
    return el
  }
  /** The browser enters (an element) or leaves (null) its full screen. */
  function fullScreen(el: Element | null) {
    act(() => {
      shown = el
      document.dispatchEvent(new Event('fullscreenchange'))
    })
  }
  const place = () => document.querySelector('[data-page-help]')!.getAttribute('data-page-help-place')

  it('the button and the open panel move into the full-screen element and back, with the messages and the typed question', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    await openWithGreeting()
    fireEvent.click(screen.getByRole('button', { name: 'How is delivery doing?' }))
    expect(await screen.findByText('3 shipments in transit')).toBeInTheDocument()
    fireEvent.change(box(), { target: { value: 'And the shipment?' } })
    expect(box()).toHaveFocus()
    const full = fullElement()
    expect(full).not.toContainElement(button())
    expect(place()).toBe('page')

    fullScreen(full)
    expect(full).toContainElement(button())                     // seen in full screen
    expect(full).toContainElement(panel())
    expect(place()).toBe('full-screen')
    expect(button()).toHaveAttribute('aria-expanded', 'true')   // still open
    expect(log().getByText('How is delivery doing?')).toBeInTheDocument()
    expect(log().getByText('3 shipments in transit')).toBeInTheDocument()
    expect(log().getByText('This page shows the lifecycle of one product.')).toBeInTheDocument()
    expect(box().value).toBe('And the shipment?')               // the typed question stays
    expect(box()).toHaveFocus()                                 // the focus comes back to the box
    expect(screen.getByRole('button', { name: 'What about shipment?' })).toBeInTheDocument() // the chips too

    fullScreen(null)                                            // the browser leaves its full screen
    expect(full).not.toContainElement(button())
    expect(button()).toBeInTheDocument()
    expect(place()).toBe('page')
    expect(panel()).toBeInTheDocument()
    expect(log().getByText('3 shipments in transit')).toBeInTheDocument()
    expect(box().value).toBe('And the shipment?')
    expect(box()).toHaveFocus()
    await act(() => new Promise((r) => setTimeout(r, 250)))
    expect(callsTo(fetch, START)).toHaveLength(1)               // moving is not a new page: no second greeting
  })

  it('a closed panel moves too: only the button, the focus stays where it was', async () => {
    widget({ [START]: GREETING })
    const full = fullElement()
    const outside = document.createElement('button')
    full.appendChild(outside)
    outside.focus()                                             // e.g. the page's own "Full screen" button
    fullScreen(full)
    expect(full).toContainElement(button())
    expect(panel()).not.toBeInTheDocument()
    expect(outside).toHaveFocus()                               // not taken by the assistant
    fullScreen(null)
    expect(full).not.toContainElement(button())
  })

  it('an answer being written keeps its text across the switch, both ways, and finishes', async () => {
    const stream = sseStream()
    const fetch = widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    stream.send({ type: 'token', text: 'Delivery is ' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is'))
    const full = fullElement()

    fullScreen(full)
    expect(full).toContainElement(streamingBubble())
    expect(streamingBubble()).toHaveTextContent('Delivery is')
    expect(log().getByText('How is delivery doing?')).toBeInTheDocument()
    stream.send({ type: 'token', text: 'in progress' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is in progress'))
    expect(full).toContainElement(streamingBubble())

    fullScreen(null)
    expect(full).not.toContainElement(streamingBubble())
    expect(streamingBubble()).toHaveTextContent('Delivery is in progress')
    fullScreen(full)
    stream.send(done())
    stream.end()
    const item = (await screen.findByText('on-time 92%')).closest('li[data-help-message]') as HTMLElement
    expect(full).toContainElement(item)
    expect(streamingBubble()).toBeNull()
    expect(log().getAllByText(/Delivery is in progress/)).toHaveLength(1)
    expect(callsTo(fetch, STREAM)).toHaveLength(1)              // one question, one stream
  })

  it('opens, greets and asks in full screen (also the older webkit name); Escape closes only the panel', async () => {
    const fetch = widget({ [START]: GREETING, [ASK]: answer() })
    const full = fullElement()
    act(() => {
      webkit = full
      document.dispatchEvent(new Event('webkitfullscreenchange'))
    })
    expect(full).toContainElement(button())

    await openWithGreeting()
    expect(full).toContainElement(panel())
    expect(callsTo(fetch, START)).toEqual([{ page: 'lifecycle', context: LIFECYCLE_CONTEXT }]) // the page's context
    fireEvent.click(screen.getByRole('button', { name: 'Which step needs attention?' }))
    expect(await screen.findByText('3 shipments in transit')).toBeInTheDocument()
    expect(callsTo(fetch, ASK)[0]).toMatchObject({ page: 'lifecycle', question: 'Which step needs attention?', context: LIFECYCLE_CONTEXT })
    expect(full).toContainElement(log().getByText('3 shipments in transit'))

    const pageKeys = vi.fn()                                     // e.g. a page that leaves its full screen on Escape
    window.addEventListener('keydown', pageKeys)
    try {
      fireEvent.keyDown(box(), { key: 'Escape' })
      expect(panel()).not.toBeInTheDocument()
      expect(button()).toHaveFocus()
      expect(full).toContainElement(button())
      expect(pageKeys).not.toHaveBeenCalled()                   // the first Escape is the panel's
    } finally {
      window.removeEventListener('keydown', pageKeys)
    }
  })
})

describe('Page assistant: the context a page publishes', () => {
  it('trimContext keeps it short: 12 summary lines and under the size limit', () => {
    const big: PageHelpContext = {
      title: 'T', selection: { product: 'FG1', empty: '' }, summary: Array.from({ length: 20 }, (_, i) => `line ${i}`),
      analysis: Array.from({ length: 40 }, (_, i) => ({ name: `A${i}`, status: 'act', past: 'p'.repeat(400), present: 'q'.repeat(400), future: ['d1', 'd2', 'd3', 'd4'] })),
    }
    const out = trimContext(big)
    expect(out.summary).toHaveLength(12)
    expect(out.selection).toEqual({ product: 'FG1' })
    expect(out.analysis![0].future).toHaveLength(3)
    expect(JSON.stringify(out).length).toBeLessThanOrEqual(8000)
  })

  // 19-Dec: the redesigned Lifecycle page - the open stage's KPIs, chart values, basis labels and record ids (owner
  // decision 19-Dec: the Lifecycle context carries its basis words; the panel's own texts stay without them)
  it('Product Lifecycle: the open stage, its KPIs with their basis, the chart values, the record ids and its analysis', async () => {
    const fetch = fakeFetch({
      '/api/lifecycle/v2/overview': { body: OVERVIEW_ALL }, '/api/lifecycle/v2/stage?stage=production': { body: STAGE_PRODUCTION },
      [START]: GREETING,
    })
    renderAt('/lifecycle?scope=all&stage=production', (
      <PageHelpProvider user="asha">
        <LifecyclePage scope="all" stage="production" />
        <PageHelpWidget me={ASHA} title="Product Lifecycle" />
      </PageHelpProvider>
    ))
    const dialog = await screen.findByRole('dialog', { name: 'Production' })
    await within(dialog).findByRole('group', { name: 'Key figures' })
    await openWithGreeting()
    const { page, context } = callsTo(fetch, START)[0]
    expect(page).toBe('lifecycle')
    expect(context.title).toBe('Product Lifecycle - Production')
    expect(context.selection).toMatchObject({ stage: 'production', level: 'all', record_ids: ['plan:PO-2526-0042', 'serial:SN-849-0007'] })
    expect(context.summary.some((l: string) => l.startsWith('KPI - First-pass yield: 96.2 % (Simulated)'))).toBe(true)
    expect(context.summary.some((l: string) => l.startsWith('Chart - '))).toBe(true)
    expect(context.analysis).toHaveLength(1)
    expect(context.analysis[0]).toMatchObject({ name: 'Production' })
    expect(context.analysis[0].future.length).toBeGreaterThan(0)
    expect((panel() as HTMLElement).textContent).not.toMatch(DEMO_WORDS)
  })
})

// 19-Dec owner: "when I start a conversation the questions are not going, it is staying; follow-up questions are not
// coming" - the real flow, exactly: start -> greeting -> a chip -> the stream -> done -> the next chip / Enter / Send
describe('Page assistant: one question after another over the stream (19-Dec)', () => {
  const chipGroup = () => screen.queryByRole('group', { name: 'Suggested questions' })
  const chipNames = () => within(chipGroup() as HTMLElement).getAllByRole('button').map((b) => b.textContent)
  const caption = () => document.querySelector('[data-help-chips]')

  it('a chip, Enter and Send each ask again after a streamed answer; the chips go while it streams and new ones come under it', async () => {
    const streams = [sseStream(), sseStream(), sseStream(), sseStream()]
    let next = 0
    const fetch = widget({ [START]: GREETING, [STREAM]: () => streams[next++].reply })
    await openWithGreeting()
    expect(caption()).toHaveAttribute('data-help-chips', 'suggestions')
    expect(caption()).toHaveTextContent('Suggested questions')
    expect(screen.getByRole('log', { name: 'Conversation' })).toContainElement(chipGroup())  // in the conversation

    fireEvent.click(screen.getByRole('button', { name: 'How is delivery doing?' }))     // 1: a greeting chip
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    expect(chipGroup()).toBeNull()                                                       // gone while it streams
    streams[0].send({ type: 'token', text: 'Delivery is late.' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('Delivery is late.'))
    expect(chipGroup()).toBeNull()
    streams[0].send(done({ answer: 'Delivery is late.', suggestions: ['Which lanes are late?', 'How is shipment doing?'] }))
    // (no end(): the reader lets the stream go itself once its done event is read)
    await waitFor(() => expect(chipNames()).toEqual(['Which lanes are late?', 'How is shipment doing?']))
    expect(caption()).toHaveAttribute('data-help-chips', 'follow-ups')
    expect(caption()).toHaveTextContent('Follow-up questions')
    expect(streams[0].cancelled).toBe(true)
    expect(screen.queryByRole('button', { name: 'Which step needs attention?' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Which lanes are late?' }))      // 2: a follow-up chip
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    expect(callsTo(fetch, STREAM)[1]).toMatchObject({ question: 'Which lanes are late?',
      history: [{ role: 'user', text: 'How is delivery doing?' }, { role: 'assistant', text: 'Delivery is late.' }] })
    expect(chipGroup()).toBeNull()
    streams[1].send(done({ answer: 'Road Carrier 01 is late.', suggestions: ['What should logistics change first?'] }))
    streams[1].end()
    await waitFor(() => expect(chipNames()).toEqual(['What should logistics change first?']))  // replaced, not added

    typeAndSend('And this month?')                                                       // 3: typed + Enter
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(3))
    expect(box().value).toBe('')
    streams[2].send(done({ answer: 'This month too.', suggestions: ['Which shipments are late?'] }))
    await waitFor(() => expect(chipNames()).toEqual(['Which shipments are late?']))

    fireEvent.change(box(), { target: { value: 'Why?' } })                              // 4: typed + the Send button
    expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(4))
    streams[3].send(done({ answer: 'Because of the carrier.', suggestions: ['What should logistics change first?'] }))
    expect(await screen.findByText('Because of the carrier.')).toBeInTheDocument()
    expect(log().getAllByText(/./, { selector: '[data-help-message="question"] div' }).map((e) => e.textContent))
      .toEqual(['How is delivery doing?', 'Which lanes are late?', 'And this month?', 'Why?'])
    expect(callsTo(fetch, ASK)).toHaveLength(0)
  })

  it('a data answer has AI follow-up chips too (from suggest, with the answer\'s start and columns), and they ask', async () => {
    const streams = [sseStream(), sseStream()]
    let next = 0
    const dataChips = ['Show their sales by month', 'Compare their sales with last year', 'Which products do these customers buy most?']
    const suggest = (init?: RequestInit) => (JSON.parse(String(init?.body)).history.length ? { body: { suggestions: dataChips } } : OPENING)
    const fetch = widget({ [START]: GREETING, [SUGGEST]: suggest, [STREAM]: () => streams[next++].reply })
    await openWithGreeting()
    typeAndSend('Top customers by sales?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    const long = `The top customers by sales. ${'Customer 1 leads. '.repeat(40)}`
    streams[0].send({ type: 'status', text: CHECKING }, done({ answer: long, mode: 'data', chat_id: 12,
      link: '/c/12', rows_preview: { headers: ['Customer', 'Sales INR'], rows: [['Customer 1', 10]] }, suggestions: [] }))
    await waitFor(() => expect(chipNames()).toEqual(dataChips))
    expect(caption()).toHaveTextContent('Follow-up questions')
    const asked = callsTo(fetch, SUGGEST)[1]
    expect(asked.columns).toEqual(['Customer', 'Sales INR'])
    expect(asked.history).toEqual([{ role: 'user', text: 'Top customers by sales?' }, { role: 'assistant', text: long.trim().slice(0, 400) }])
    fireEvent.click(screen.getByRole('button', { name: 'Show their sales by month' }))
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    expect(callsTo(fetch, STREAM)[1]).toMatchObject({ question: 'Show their sales by month', chat_id: 12 })
  })

  it('"New chat" after a streamed answer greets again with its 3 chips, and they ask', async () => {
    const streams = [sseStream(), sseStream()]
    let next = 0
    const fetch = widget({ [START]: GREETING, [STREAM]: () => streams[next++].reply })
    await openWithGreeting()
    fireEvent.click(screen.getByRole('button', { name: 'How is delivery doing?' }))
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    streams[0].send(done({ answer: 'Delivery is late.', suggestions: ['Which lanes are late?'] }))
    await waitFor(() => expect(chipNames()).toEqual(['Which lanes are late?']))

    fireEvent.click(screen.getByRole('button', { name: 'New chat' }))
    expect(screen.queryByText('Delivery is late.')).not.toBeInTheDocument()
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    await waitFor(() => expect(chipNames()).toEqual(OPENING_CHIPS))
    expect(caption()).toHaveTextContent('Suggested questions')
    expect(log().getAllByText('This page shows the lifecycle of one product.')).toHaveLength(1)
    expect(callsTo(fetch, SUGGEST)).toHaveLength(1)                 // the same page + selection: the chips written before

    fireEvent.click(screen.getByRole('button', { name: 'What should we do next?' }))
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    expect(callsTo(fetch, STREAM)[1]).toMatchObject({ question: 'What should we do next?', history: [] })
  })

  it('after a failed question the chips before it come back', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    fireEvent.click(screen.getByRole('button', { name: 'How is delivery doing?' }))
    await waitFor(() => expect(chipGroup()).toBeNull())
    stream.send({ type: 'error', status: 503, message: 'No model answered.' })
    expect(await screen.findByText('The assistant is not available right now - please try again in a little while.')).toBeInTheDocument()
    expect(chipNames()).toEqual(['Which step needs attention?', 'What should we do next?', 'How is delivery doing?'])
  })

  it('the opening chips come from suggest: the greeting at once, a "…" placeholder, then the AI\'s chips', async () => {
    const held = heldReply()
    const fetch = widget({ [START]: GREETING, [SUGGEST]: held.reply })
    fireEvent.click(button())
    expect(await screen.findByText('This page shows the lifecycle of one product.')).toBeInTheDocument()
    await waitFor(() => expect(placeholder()).not.toBeNull())
    expect(placeholder()).toHaveTextContent('…')
    expect(chipGroup()).toBeNull()                                   // no caption over a placeholder, no fixed chips
    expect(caption()).toBeNull()
    expect(box()).toBeEnabled()                                      // asking does not wait for the chips
    held.send({ suggestions: ['What is the delivery on-time rate?', 'How many shipments are in transit?'], tokens: 800 })
    await waitFor(() => expect(chipNames()).toEqual(['What is the delivery on-time rate?', 'How many shipments are in transit?']))
    expect(placeholder()).toBeNull()
    expect(caption()).toHaveTextContent('Suggested questions')
    expect(callsTo(fetch, SUGGEST)).toEqual([{ page: 'lifecycle', context: LIFECYCLE_CONTEXT, history: [] }])
  })

  it('a failed suggest (503, 429, nothing answerable) is no chips and no error line - never a fixed list', async () => {
    for (const reply of [{ status: 503, body: { error: 'down', suggestions: [] } }, { status: 429, body: { error: 'fast', suggestions: [] } },
      { body: { suggestions: [] } }] as Reply[]) {
      window.sessionStorage.clear()
      const fetch = widget({ [START]: GREETING, [SUGGEST]: reply })
      await openWithGreeting()
      expect(callsTo(fetch, SUGGEST)).toHaveLength(1)
      expect(chipGroup()).toBeNull()
      expect(caption()).toBeNull()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
      for (const fixed of [...OPENING_CHIPS, 'What does this page show?', 'What should we fix first?', 'What does this path show?']) {
        expect(screen.queryByText(fixed)).not.toBeInTheDocument()
      }
      cleanup()
    }
  })

  it('a page answer without follow-ups asks suggest once with the chat so far; a question while it writes them drops them', async () => {
    const streams = [sseStream(), sseStream()]
    let next = 0
    const held = heldReply()
    let suggests = 0
    const fetch = widget({ [START]: GREETING, [STREAM]: () => streams[next++].reply,
      [SUGGEST]: () => (suggests++ === 0 ? OPENING : held.reply) })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(1))
    streams[0].send(done({ answer: 'Delivery is late.', suggestions: [] }))
    await waitFor(() => expect(callsTo(fetch, SUGGEST)).toHaveLength(2))
    expect(callsTo(fetch, SUGGEST)[1]).toEqual({ page: 'lifecycle', context: LIFECYCLE_CONTEXT,
      history: [{ role: 'user', text: 'How is delivery doing?' }, { role: 'assistant', text: 'Delivery is late.' }] })
    await waitFor(() => expect(placeholder()).not.toBeNull())
    typeAndSend('And shipment?')                                     // asked before the chips came
    await waitFor(() => expect(callsTo(fetch, STREAM)).toHaveLength(2))
    held.send({ suggestions: ['Too late to show?'] })
    streams[1].send(done({ answer: 'Shipment is on time.', suggestions: ['Which lanes are late?'] }))
    await waitFor(() => expect(chipNames()).toEqual(['Which lanes are late?']))
    expect(screen.queryByText('Too late to show?')).not.toBeInTheDocument()
    expect(callsTo(fetch, SUGGEST)).toHaveLength(2)                  // the answer had its own: no third call
  })

  it('askStream lets the stream go after its done event, and gives a stalled stream up (never busy for ever)', async () => {
    const finished = sseStream()
    fakeFetch({ [STREAM]: finished.reply })
    const body = { page: 'lifecycle' as const, context: { title: 'T' }, question: 'Q', history: [], chat_id: null }
    const reply = askStream(body, () => {})
    finished.send(done({ answer: 'Fine.' }))
    expect((await reply).answer).toBe('Fine.')
    expect(finished.cancelled).toBe(true)

    const stalled = sseStream()
    fakeFetch({ [STREAM]: stalled.reply })
    const events: string[] = []
    const late = askStream(body, (e) => events.push(e.type), 60)
    stalled.send({ type: 'token', text: 'Half' })                 // a word, then nothing more
    await expect(late).rejects.toMatchObject({ status: 0, message: STREAM_STALLED })
    expect(events).toEqual(['token'])
    expect(stalled.cancelled).toBe(true)
  })
})

// 19-Dec owner decision: the Product Lifecycle shows a basis label on every KPI (Real / Simulated / Estimated /
// Predicted / Missing) - its assistant keeps them; the server (page_help.keeps_basis) sends them for page "lifecycle".
describe('Page assistant: the Lifecycle keeps its basis labels', () => {
  const BASIS_ANSWER = 'Delivery: 69.2 % on time (simulated records).\n- Cost: Rs 1,200 (Estimated)\n- Warranty: No verified data (Missing)'
  const BASIS_CHIP = 'Why is delivery 69.2 % on time (simulated records)?'
  const BASIS_FOLLOW_UP = 'Is 69.2 % on time (simulated records) good?'
  const NOT_DEMO = /\b(demos?|synthetic)\b/i

  it('a page answer, its opening chip and its follow-up keep "simulated" and the other basis words', async () => {
    widget({
      [START]: { body: { greeting: 'This page shows simulated records of one product.', suggestions: [] } },
      [SUGGEST]: { body: { suggestions: [BASIS_CHIP] } },
      [ASK]: answer({ answer: BASIS_ANSWER, suggestions: [BASIS_FOLLOW_UP] }),
    })
    fireEvent.click(button())
    // the greeting is rule-made and stays fully cleaned
    expect(await screen.findByText('This page shows records of one product.')).toBeInTheDocument()
    fireEvent.click(await screen.findByRole('button', { name: BASIS_CHIP }))
    expect(await screen.findByText('Delivery: 69.2 % on time (simulated records).')).toBeInTheDocument()
    expect(log().getByText('Cost: Rs 1,200 (Estimated)')).toBeInTheDocument()
    expect(log().getByText('Warranty: No verified data (Missing)')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: BASIS_FOLLOW_UP })).toBeInTheDocument()
  })

  it('the streamed words keep "simulated"; demo / synthetic words still go', async () => {
    const stream = sseStream()
    widget({ [START]: GREETING, [STREAM]: stream.reply })
    await openWithGreeting()
    typeAndSend('How is delivery doing?')
    stream.send({ type: 'token', text: 'The demo records show 69.2 % on time ' }, { type: 'token', text: '(simulated records)' })
    await waitFor(() => expect(streamingBubble()).toHaveTextContent('show 69.2 % on time (simulated records)'))
    expect((panel() as HTMLElement).textContent).not.toMatch(NOT_DEMO)
    stream.send(done({
      answer: 'Synthetic data says: 69.2 % on time (simulated records)\n- 3 demo shipments in transit (Simulated)\n- Gear (synthetic item) late',
      suggestions: ['Which demo shipment is late (simulated records)?'],
    }))
    stream.end()
    expect(await screen.findByText('says: 69.2 % on time (simulated records)')).toBeInTheDocument()
    expect(log().getByText('3 shipments in transit (Simulated)')).toBeInTheDocument()
    expect(log().getByText('Gear late')).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Which shipment is late (simulated records)?' })).toBeInTheDocument()
    expect((panel() as HTMLElement).textContent).not.toMatch(NOT_DEMO)
  })

  it('a data answer of the Assistant is cleaned as on every page', async () => {
    widget({ [START]: GREETING, [ASK]: answer({ answer: 'Sales of simulated orders: 14', mode: 'data', suggestions: [] }) })
    await openWithGreeting()
    typeAndSend('How many orders?')
    expect(await screen.findByText('Sales of orders: 14')).toBeInTheDocument()
  })

  it('the same answer and chips on another page (Knowledge graph, Machine Maintenance) lose "simulated"', async () => {
    for (const other of [{ page: 'graph' as PageHelpPage, context: { title: 'Knowledge graph' } }, MAINTENANCE]) {
      const stream = sseStream()
      widget({ [START]: GREETING, [SUGGEST]: { body: { suggestions: [BASIS_CHIP] } }, [STREAM]: stream.reply }, other)
      fireEvent.click(button())
      fireEvent.click(await screen.findByRole('button', { name: 'Why is delivery 69.2 % on time?' }))
      stream.send({ type: 'token', text: '69.2 % on time (simulated records) so far' })
      await waitFor(() => expect(streamingBubble()).toHaveTextContent('69.2 % on time so far'))
      expect((panel() as HTMLElement).textContent).not.toMatch(DEMO_WORDS)
      stream.send(done({ answer: BASIS_ANSWER, suggestions: [BASIS_FOLLOW_UP] }))
      stream.end()
      expect(await screen.findByText('Delivery: 69.2 % on time.')).toBeInTheDocument()
      expect(await screen.findByRole('button', { name: 'Is 69.2 % on time good?' })).toBeInTheDocument()
      expect((panel() as HTMLElement).textContent).not.toMatch(DEMO_WORDS)
      cleanup()
      window.sessionStorage.clear()
    }
  })
})
