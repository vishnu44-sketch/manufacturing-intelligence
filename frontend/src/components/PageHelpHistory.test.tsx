// 23-Dec: the page assistant's New chat and History (PageHelpWidget.tsx, PageHelpHistory.tsx, pageHelpChats.ts): saving
// after each answer, the History view (list, open, go on, delete, its empty / loading / error states, the keyboard), one
// chat per page, a chat of another page, a reload, a save tried again - and the Data Catalog's docked chat left alone.
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { useRef, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { PageHelpProvider, usePageHelpAsk, usePageHelpContext, usePageHelpDock } from '../pageHelp'
import type { PageHelpPage } from '../pageHelpApi'
import { type PageChatDetail, pagePath } from '../pageHelpChats'
import { useRouter } from '../router'
import { type Replies, type Reply, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import PageHelpWidget from './PageHelpWidget'

beforeEach(() => window.sessionStorage.clear())
afterEach(() => window.sessionStorage.clear())

const START = '/api/page-help/start'
const ASK = '/api/page-help/ask'
const CHATS = '/api/page-help/chats'
const SAVE = `${CHATS}/save`

const PAGES: Record<string, { page: PageHelpPage; title: string }> = {
  '/lifecycle': { page: 'lifecycle', title: 'Product Lifecycle' },
  '/maintenance': { page: 'maintenance', title: 'Machine Maintenance' },
}

const LIFE: PageChatDetail = {
  id: 5, key: 'life-chat-0001', page: 'lifecycle', page_title: 'Product Lifecycle', title: 'Why is shipment late?',
  updated_at: '2026-12-22T08:00:00Z', suggestions: ['What about delivery?'], chat_id: 31,
  messages: [
    { kind: 'greeting', text: 'The lifecycle page.' }, { kind: 'question', text: 'Why is shipment late?' },
    { kind: 'answer', mode: 'data', text: 'Lane 3 is late.', link: '/c/31' },
  ],
}
const MACHINE: PageChatDetail = {
  ...LIFE, id: 6, key: 'machine-chat-01', page: 'maintenance', page_title: 'Machine Maintenance', title: 'Is CNC-07 fine?', chat_id: null,
  suggestions: ['What about CNC-08?'],
  messages: [{ kind: 'question', text: 'Is CNC-07 fine?' }, { kind: 'answer', mode: 'page', text: 'The demo bearing wears.' }],
}

function reply(over: Record<string, unknown> = {}): Reply {
  return { body: { answer: 'All fine here.', mode: 'page', suggestions: ['And tomorrow?'], chat_id: null, question_id: null,
    link: null, rows_preview: null, tokens: 1, error: null, ...over } }
}

let pick: (value: string) => void = () => {}
let askPage: ((question: string | null) => void) | null = null
let goTo: (path: string) => void = () => {}

function Site() {
  const { navigate } = useRouter()
  goTo = navigate
  const here = PAGES[window.location.pathname]
  return (
    <>
      {here && <Page key={here.page} {...here} />}
      <PageHelpWidget me={ASHA} title={here?.title ?? 'Assistant'} hidden={!here} />
    </>
  )
}
function Page({ page, title }: { page: PageHelpPage; title: string }) {
  const [product, setProduct] = useState('A')
  pick = setProduct
  askPage = usePageHelpAsk()
  usePageHelpContext(page, { title, selection: { product } })
  return null
}

/** The site at an address, its saved chats kept as the server does. */
function site(path: string, replies: Replies = {}, saved: PageChatDetail[] = []) {
  const rows = [...saved]
  const fetch = fakeFetch({
    [START]: (init) => ({ body: { greeting: `Hello from ${JSON.parse(String(init?.body)).page}.`, suggestions: [] } }),
    '/api/page-help/suggest': { body: { suggestions: ['What is late?'] } },
    [ASK]: reply(),
    [SAVE]: (init) => {
      const chat = JSON.parse(String(init?.body))
      const at = rows.findIndex((c) => c.key === chat.key)
      const row = { ...chat, id: at < 0 ? 100 + rows.length : rows[at].id, updated_at: '2026-12-23T08:00:00Z',
        title: at < 0 ? chat.messages.find((m: { kind: string }) => m.kind === 'question').text : rows[at].title }
      if (at >= 0) rows.splice(at, 1)
      rows.unshift(row)
      return { body: row }
    },
    [CHATS]: () => ({ body: { chats: rows } }),
    ...Object.fromEntries([5, 6, 100].flatMap((id) => [
      [`${CHATS}/${id}`, () => {
        const row = rows.find((c) => c.id === id)
        return row ? { body: row } : { status: 404, body: { detail: 'Not found.' } }
      }],
      [`${CHATS}/${id}/delete`, () => {
        rows.splice(rows.findIndex((c) => c.id === id), 1)
        return { body: { deleted: true } }
      }],
    ])),
    ...replies,
  })
  renderAt(path, <PageHelpProvider user="asha"><Site /></PageHelpProvider>)
  return fetch
}

const button = (name: string | RegExp) => screen.getByRole('button', { name })
const log = () => within(screen.getByRole('log', { name: 'Conversation' }))
const box = () => screen.getByRole('textbox', { name: 'Your question about this page' })
const title = () => document.querySelector('[data-page-help-title]')
const wait = (ms: number) => act(() => new Promise((r) => setTimeout(r, ms)))

async function openPanel(greeting: string) {
  fireEvent.click(button('Ask about this page'))
  await screen.findByText(greeting)
}
async function ask(question: string, answer = 'All fine here.') {
  await waitFor(() => expect(document.querySelector('[data-typing]')).toBeNull())
  fireEvent.change(box(), { target: { value: question } })
  fireEvent.keyDown(box(), { key: 'Enter' })
  await waitFor(() => expect(log().getByText(question)).toBeInTheDocument())
  await waitFor(() => expect(log().getAllByText(answer).length).toBeGreaterThan(0))
}
async function openHistory() {
  fireEvent.click(button('History'))
  return screen.findByRole('list', { name: 'Saved chats' })
}

describe('Page assistant: New chat and saving', () => {
  it('saves after each answer in one chat, without rows; New chat greets again and keeps the old one in History', async () => {
    const fetch = site('/lifecycle', { [ASK]: reply({ mode: 'data', chat_id: 31, link: '/c/31', rows_preview: { headers: ['Customer'], rows: [['C1']] } }) })
    await openPanel('Hello from lifecycle.')
    await wait(100)
    expect(callsTo(fetch, SAVE)).toEqual([])               // no question yet
    await ask('First?')
    await waitFor(() => expect(callsTo(fetch, SAVE).length).toBeGreaterThan(0))
    await ask('Second?')
    await waitFor(() => expect(callsTo(fetch, SAVE).at(-1).messages).toHaveLength(5))
    const saves = callsTo(fetch, SAVE)
    expect(new Set(saves.map((s) => s.key)).size).toBe(1)
    expect(saves.at(-1)).toMatchObject({ page: 'lifecycle', page_title: 'Product Lifecycle', chat_id: 31 })
    expect(saves.at(-1).messages[2]).toEqual({ kind: 'answer', text: 'All fine here.', mode: 'data', link: '/c/31' })

    fireEvent.click(button('New chat'))
    expect(log().queryByText('First?')).not.toBeInTheDocument()
    expect(box()).toHaveFocus()
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    await ask('Third?')
    await waitFor(() => expect(callsTo(fetch, SAVE).at(-1).messages[1].text).toBe('Third?'))
    expect(callsTo(fetch, SAVE).at(-1).key).not.toBe(saves[0].key)
    expect(callsTo(fetch, ASK).at(-1)).toMatchObject({ history: [], chat_id: null })
    const list = await openHistory()
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Third?Product Lifecycle · 23 Dec 2026, 1:30 pm', 'First?Product Lifecycle · 23 Dec 2026, 1:30 pm'])
    expect(within(list).getByRole('button', { name: /^Third/ })).toHaveAttribute('aria-current', 'true')
  })

  it('a save that fails is tried again with the next answer and after a reload', async () => {
    const fetch = site('/lifecycle', { [SAVE]: { status: 503, body: { detail: 'down' } } })
    await openPanel('Hello from lifecycle.')
    await ask('First?')
    await waitFor(() => expect(callsTo(fetch, SAVE)).toHaveLength(1))
    expect(window.sessionStorage.getItem('mi.pageHelpUnsaved.asha')).toContain('First?')
    cleanup()
    const again = site('/lifecycle')
    await waitFor(() => expect(callsTo(again, SAVE)).toHaveLength(1))
    expect(callsTo(again, SAVE)[0].messages[1].text).toBe('First?')
    await waitFor(() => expect(window.sessionStorage.getItem('mi.pageHelpUnsaved.asha')).toBeNull())
  })

  it('a reload shows the same chat and goes on saving in it, without saving it anew', async () => {
    const first = site('/lifecycle')
    await openPanel('Hello from lifecycle.')
    await ask('First?')
    await waitFor(() => expect(callsTo(first, SAVE)).toHaveLength(1))
    cleanup()
    const fetch = site('/lifecycle')
    fireEvent.click(button('Ask about this page'))
    expect(log().getByText('First?')).toBeInTheDocument()
    await wait(300)
    expect(callsTo(fetch, SAVE)).toEqual([])
    await ask('Second?')
    await waitFor(() => expect(callsTo(fetch, SAVE)).toHaveLength(1))
    expect(callsTo(fetch, SAVE)[0].key).toBe(callsTo(first, SAVE)[0].key)
  })
})

describe('Page assistant: the History view', () => {
  it('opens a chat of this page with its link and chips, cleaned, and it goes on', async () => {
    const fetch = site('/maintenance', {}, [MACHINE, LIFE])
    await openPanel('Hello from maintenance.')
    const list = await openHistory()
    expect(screen.queryByRole('log')).not.toBeInTheDocument()     // it takes the whole panel
    fireEvent.click(within(list).getByRole('button', { name: /^Is CNC-07 fine/ }))
    expect(await screen.findByText('The bearing wears.')).toBeInTheDocument()
    expect(box()).toHaveFocus()
    expect(button('What about CNC-08?')).toBeInTheDocument()
    await wait(1000)
    expect(callsTo(fetch, SAVE)).toEqual([])                     // reading does not save
    expect(callsTo(fetch, START)).toHaveLength(1)                // nor greet
    await ask('And CNC-08?')
    expect(callsTo(fetch, ASK)[0]).toMatchObject({ page: 'maintenance', history: [
      { role: 'user', text: 'Is CNC-07 fine?' }, { role: 'assistant', text: 'The bearing wears.' }] })
    await waitFor(() => expect(callsTo(fetch, SAVE).at(-1)).toMatchObject({ key: 'machine-chat-01' }))
  })

  it('a chat of another page is read under its page\'s name; "Open <page>" goes there and it goes on with that page\'s data', async () => {
    const fetch = site('/maintenance', {}, [LIFE])
    await openPanel('Hello from maintenance.')
    fireEvent.click(within(await openHistory()).getByRole('button', { name: /^Why is shipment late/ }))
    expect(await screen.findByText('Lane 3 is late.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open in Assistant' })).toHaveAttribute('href', '/c/31')
    expect(title()).toHaveTextContent('Product Lifecycle')
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()  // no question with the wrong page's data
    expect(screen.queryByRole('button', { name: 'What about delivery?' })).not.toBeInTheDocument()
    await wait(300)
    expect(log().getByText('Lane 3 is late.')).toBeInTheDocument() // it stays
    const link = screen.getByRole('link', { name: 'Open Product Lifecycle' })
    expect(link).toHaveFocus()
    fireEvent.click(link)
    expect(window.location.pathname).toBe('/lifecycle')
    await waitFor(() => expect(box()).toHaveFocus())
    await wait(300)
    await ask('And now?')
    expect(callsTo(fetch, ASK)[0]).toMatchObject({ page: 'lifecycle', context: { title: 'Product Lifecycle' }, chat_id: 31 })
    await waitFor(() => expect(callsTo(fetch, SAVE).at(-1)).toMatchObject({ key: 'life-chat-0001', page: 'lifecycle' }))
    act(() => goTo('/maintenance'))                               // now it is this page's chat: moving on starts a new one
    expect(await screen.findByText('Hello from maintenance.')).toBeInTheDocument()
    expect(log().queryByText('And now?')).not.toBeInTheDocument()
  })

  it('"Ask AI about this" on the page gets a chat of its own when another page\'s chat is open', async () => {
    const fetch = site('/maintenance', {}, [LIFE])
    await openPanel('Hello from maintenance.')
    fireEvent.click(within(await openHistory()).getByRole('button', { name: /^Why is shipment late/ }))
    await screen.findByText('Lane 3 is late.')
    act(() => askPage!('Explain this machine'))
    await waitFor(() => expect(callsTo(fetch, ASK)).toHaveLength(1))
    expect(callsTo(fetch, ASK)[0]).toMatchObject({ page: 'maintenance', question: 'Explain this machine', history: [], chat_id: null })
    expect(log().queryByText('Lane 3 is late.')).not.toBeInTheDocument()
  })

  it('deletes chats; deleting the one in the panel starts a new chat', async () => {
    const fetch = site('/maintenance', {}, [LIFE])
    await openPanel('Hello from maintenance.')
    await ask('Mine?')
    await waitFor(() => expect(callsTo(fetch, SAVE)).toHaveLength(1))
    const list = await openHistory()
    fireEvent.click(within(list).getByRole('button', { name: 'Delete chat: Why is shipment late?' }))
    await waitFor(() => expect(screen.queryByText('Why is shipment late?')).not.toBeInTheDocument())
    await waitFor(() => expect(within(list).getByRole('button', { name: /^Mine/ })).toHaveFocus())
    fireEvent.click(screen.getByRole('button', { name: 'Delete chat: Mine?' }))
    expect(await screen.findByText(/No saved chats yet/)).toBeInTheDocument()
    expect(callsTo(fetch, START)).toHaveLength(1)                 // no greeting behind the list
    fireEvent.click(button('Back to the chat'))
    await waitFor(() => expect(callsTo(fetch, START)).toHaveLength(2))
    expect(log().queryByText('Mine?')).not.toBeInTheDocument()
    expect(callsTo(fetch, SAVE)).toHaveLength(1)                  // not saved again
  })

  it('while an answer is written the list can be read, but no other chat opened', async () => {
    const fetch = site('/maintenance', { [ASK]: { body: new ReadableStream() } }, [LIFE])
    await openPanel('Hello from maintenance.')
    fireEvent.change(box(), { target: { value: 'Slow one?' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    await waitFor(() => expect(callsTo(fetch, ASK)).toHaveLength(1))
    expect(button('New chat')).toBeDisabled()
    const list = await openHistory()
    expect(screen.getByText(/An answer is being written/)).toBeInTheDocument()
    expect(within(list).getByRole('button', { name: /^Why is shipment late/ })).toBeDisabled()
    fireEvent.click(button('Back to the chat'))
    expect(log().getByText('Slow one?')).toBeInTheDocument()
  })

  it('loading, error with Try again, a chat that is gone; Escape and Back return to the chat', async () => {
    let status = 503
    site('/maintenance', { [CHATS]: () => (status === 200 ? { body: { chats: [LIFE] } } : { status, body: { detail: 'down' } }) })
    await openPanel('Hello from maintenance.')
    fireEvent.click(button('History'))
    expect(screen.getByText('Loading your chats…')).toBeInTheDocument()
    expect(button('Back to the chat')).toHaveFocus()
    expect(await screen.findByText('Your chats could not be read right now.')).toBeInTheDocument()
    status = 200
    fireEvent.click(button('Try again'))
    fireEvent.click(await screen.findByRole('button', { name: /^Why is shipment late/ }))
    expect(await screen.findByText('That chat is no longer there.')).toBeInTheDocument()

    fireEvent.keyDown(button('Back to the chat'), { key: 'Escape' })
    expect(log().getByText('Hello from maintenance.')).toBeInTheDocument()  // the panel is still open
    expect(button('History')).toHaveFocus()
    fireEvent.click(button('History'))
    fireEvent.click(button('Back to the chat'))
    expect(button('History')).toHaveFocus()
    fireEvent.keyDown(button('History'), { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('Page assistant: one chat per page', () => {
  it('another selection on the same page keeps the chat; the Assistant and back keeps it too', async () => {
    site('/lifecycle')
    await openPanel('Hello from lifecycle.')
    await ask('First?')
    act(() => pick('B'))
    await wait(1000)
    expect(log().getByText('First?')).toBeInTheDocument()
    act(() => goTo('/c/31'))
    await wait(300)
    act(() => goTo('/lifecycle'))
    await wait(300)
    expect(log().getByText('First?')).toBeInTheDocument()
  })

  it('moving with the panel closed starts a new chat too', async () => {
    const fetch = site('/lifecycle')
    await openPanel('Hello from lifecycle.')
    await ask('First?')
    fireEvent.click(button('Close'))
    act(() => goTo('/maintenance'))
    await wait(300)
    expect(callsTo(fetch, START)).toHaveLength(1)                 // nothing is asked while it is closed
    await openPanel('Hello from maintenance.')
    expect(log().queryByText('First?')).not.toBeInTheDocument()
    await waitFor(() => expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'History' })).toBeEnabled())
    expect(within(await openHistory()).getByRole('button', { name: /^First/ })).toBeInTheDocument()
  })

  it('knows where a page is, and who may open it', () => {
    expect(pagePath('graph', 'x', false)).toBe('/graph')
    expect(pagePath('other', 'Users', false)).toBeNull()
    expect(pagePath('other', 'Users', true)).toBe('/users')
    expect(pagePath('other', 'Gone page', true)).toBeNull()
  })
})

describe('Page assistant: the docked chat (Data Catalog)', () => {
  it('has no New chat / History of its own, is not saved in History, and leaves the robot\'s chat alone', async () => {
    let dock: (on: boolean) => void = () => {}
    function Catalog() {
      const area = useRef<HTMLDivElement>(null)
      const [on, setOn] = useState(false)
      dock = setOn
      usePageHelpContext('catalog', { title: 'Data Catalog' })
      usePageHelpDock(area, on)
      return <div ref={area} />
    }
    const fetch = fakeFetch({ [START]: { body: { greeting: 'The catalog.' } }, [ASK]: reply(), '/api/page-help/suggest': { body: { suggestions: [] } } })
    renderAt('/catalog', <PageHelpProvider user="asha"><Catalog /><PageHelpWidget me={ASHA} title="Data Catalog" /></PageHelpProvider>)
    await openPanel('The catalog.')
    await ask('By the robot?')
    await waitFor(() => expect(callsTo(fetch, SAVE)).toHaveLength(1))
    act(() => dock(true))
    const chat = await screen.findByRole('region', { name: 'Chat' })
    expect(within(chat).queryByRole('button', { name: /New chat|New conversation|History/ })).toBeNull()
    expect(await within(chat).findByText('The catalog.')).toBeInTheDocument()
    expect(within(chat).queryByText('By the robot?')).not.toBeInTheDocument()
    await ask('In the tab?')
    await wait(200)
    expect(callsTo(fetch, SAVE)).toHaveLength(1)
    act(() => dock(false))
    expect(log().getByText('By the robot?')).toBeInTheDocument()
    expect(log().queryByText('In the tab?')).not.toBeInTheDocument()
  })
})
