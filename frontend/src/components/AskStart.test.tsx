// The start screen of the Ask page: the heading, the question box in the middle (no "MySQL ss_gold" label: 12-Nov)
// and the round send button, the four starter cards (a click fills the box, nothing is asked yet), and the
// box moving to the bottom once a question is asked.
// 09-Dec: under the cards the ML questions (a click fills the box), and /new?ask=<question> asks that question once.
// 10-Dec: every question on it is the AI's of the day (GET /api/suggestions) - none is written in the code.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode } from 'react'
import { describe, expect, it } from 'vitest'
import { RouterProvider } from '../router'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import type { Card, ChatSummary } from '../types'
import AskPage from './AskPage'
import { DAY, SUGGESTIONS } from '../test/suggestions'

const SEGMENTS = DAY.ml.segments as string

describe('AskStart: the start screen', () => {
  it('shows the heading, the big question box and the four starter cards', async () => {
    fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } }, ...SUGGESTIONS })
    renderAt('/new', <AskPage me={ASHA} />)

    const start = (await screen.findByRole('heading', { name: 'What would you like to know?' })).closest('#welcome') as HTMLElement
    const box = within(start).getByLabelText('Your question')                     // the box is in the middle, not docked
    expect(box).toHaveAttribute('placeholder', 'Ask about sales, customers, orders, stock or documents…')
    expect(screen.queryByText(/MySQL ss_gold/)).not.toBeInTheDocument()   // 12-Nov: "remove this, no need"
    expect(within(start).getByRole('button', { name: 'Ask' })).toBeInTheDocument()
    expect(box).toHaveAttribute('rows', '1')                                       // 17-Nov: the same one-row pill, a little bigger
    expect(box).toHaveClass('max-h-[220px]!')                                       // it may grow higher than under a chat
    expect(document.querySelector('.composer')).toBeNull()
    expect(document.querySelector('.conv-head')).toBeNull()                        // no "New chat" head row (16-Nov)
    expect(screen.queryByRole('button', { name: 'Options for this chat' })).not.toBeInTheDocument()
    const cards = within(await within(start).findByRole('list', { name: 'Starter questions' })).getAllByRole('button')
    expect(cards.map((c) => c.textContent)).toEqual([
      expect.stringMatching(/^Sales/), expect.stringMatching(/^Customers/),
      expect.stringMatching(/^Open orders/), expect.stringMatching(/^Stock/)])
  })

  it('a starter card fills the box with the question of the AI and does not ask', async () => {
    const fetch = fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } }, ...SUGGESTIONS })
    renderAt('/new', <AskPage me={ASHA} />)

    fireEvent.click(await screen.findByRole('button', { name: /^Stock/ }))
    expect(screen.getByLabelText('Your question')).toHaveValue(DAY.starters.stock)
    fireEvent.click(screen.getByRole('button', { name: /^Customers/ }))
    expect(screen.getByLabelText('Your question')).toHaveValue(DAY.starters.customers)
    expect(callsTo(fetch, '/api/ask')).toHaveLength(0)
    expect(callsTo(fetch, '/api/ask/stream')).toHaveLength(0)
  })

  it('lists the ML questions of the AI under the cards; a click fills the box and does not ask (09-Dec)', async () => {
    const fetch = fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } }, ...SUGGESTIONS })
    renderAt('/new', <AskPage me={ASHA} />)

    const list = within(await screen.findByRole('list', { name: 'ML questions' }))
    expect(list.getAllByRole('button').map((b) => b.textContent)).toEqual([DAY.ml.forecast, DAY.ml.risk,
      SEGMENTS, DAY.ml.cross_sell, DAY.ml.reorder])
    expect(screen.getByText('Forecasts and ML results')).toBeInTheDocument()
    fireEvent.click(list.getByRole('button', { name: DAY.ml.reorder }))
    expect(screen.getByLabelText('Your question')).toHaveValue(DAY.ml.reorder)
    expect(callsTo(fetch, '/api/ask/stream')).toHaveLength(0)
  })

  it('10-Dec: before the AI made any questions there are no cards and no ML questions - none is written in the code', async () => {
    fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } },
                '/api/suggestions': { body: { ...DAY, fresh: false, day: null, starters: {}, ml: {}, examples: [] } } })
    renderAt('/new', <AskPage me={ASHA} />)
    await screen.findByRole('heading', { name: 'What would you like to know?' })
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Starter questions' })).toBeNull())
    expect(screen.queryByRole('list', { name: 'ML questions' })).toBeNull()
    expect(screen.getByLabelText('Your question')).toBeInTheDocument()            // asking works as before
  })

  it('/new?ask=<question> asks it once in a new chat, also in StrictMode, and the address drops ?ask= (09-Dec)', async () => {
    const chat: ChatSummary = { id: 8, title: SEGMENTS, archived: false, created_at: '', created_text: '', updated_at: '',
                                updated_text: '', group: 'Today', questions: 1 }
    const card: Card = {
      id: 81, text: SEGMENTS, status: 'ok', answer: 'There are 4 customer groups.', understood_as: '', backup_model: '',
      token_notice: '', time_steps: [], sql: '', sources: [], secs: 1, tries: 1, row_count: null, has_rows: false,
      rows_url: '', excel_url: '', created_at: '', created_text: '', edited: false,
    }
    const stream = () => {
      const lines = [{ type: 'step', label: 'Ask again with the ML results' }, { type: 'done', chat, card }]
        .map((event) => `${JSON.stringify(event)}\n`).join('')
      const body = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode(lines)); c.close() } })
      return { body, headers: { 'Content-Type': 'application/x-ndjson' } }
    }
    const fetch = fakeFetch({
      '/api/chats': { body: { chats: [], removed: [] } }, '/api/ask/stream': stream,
      '/api/chats/8': { body: { chat, total: 1, earlier: 0, cards: [card] } },
    })
    window.history.pushState(null, '', `/new?ask=${encodeURIComponent(SEGMENTS)}`)
    render(<StrictMode><RouterProvider><AskPage me={ASHA} /></RouterProvider></StrictMode>)

    expect(await screen.findByText('There are 4 customer groups.')).toBeInTheDocument()
    await waitFor(() => expect(window.location.pathname).toBe('/c/8'))
    expect(callsTo(fetch, '/api/ask/stream')).toEqual([{ question: SEGMENTS, chat_id: null }])   // once, no "mode"
  })

  it('an open chat has the question box at the bottom, without the start screen', async () => {
    const CHAT = { id: 1, title: 'Net sales', archived: false, created_at: '', created_text: '', updated_at: '', updated_text: '', group: 'Today', questions: 0 }
    fakeFetch({
      '/api/chats': { body: { chats: [CHAT], removed: [] } },
      '/api/chats/1': { body: { chat: CHAT, total: 0, earlier: 0, cards: [] } },
    })
    renderAt('/c/1', <AskPage me={ASHA} />)

    const box = await screen.findByPlaceholderText('Ask about sales, customers, orders, stock or documents…')
    expect(box.closest('.composer')).not.toBeNull()
    expect(screen.queryByText('What would you like to know?')).not.toBeInTheDocument()
    // 12-Nov: no "SS Manufacturing data" text, no "MySQL ss_gold" label; 16-Nov: one row under a conversation (it grows with the text)
    expect(box).toHaveAttribute('rows', '1')
    expect(screen.queryByText(/MySQL ss_gold/)).not.toBeInTheDocument()
    expect(screen.queryByPlaceholderText(/SS Manufacturing data/)).not.toBeInTheDocument()
    // one short line under it; the longer tips sit behind the (i)
    const hint = screen.getByText('Enter to send · Shift+Enter for a new line')
    const tips = hint.parentElement!.querySelector('[title]')!
    expect(tips.getAttribute('title')).toMatch(/Follow-up questions work .* sales month \(21st to 20th\)/)
    expect(tips).toHaveTextContent(/the AI sees the last 3 questions of this chat/)    // read out by a screen reader
  })
})
