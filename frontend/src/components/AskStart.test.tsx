// The start screen of the Ask page: the heading, the question box in the middle (no "MySQL ss_gold" label: 12-Nov)
// and the round send button, the four starter cards (a click fills the box, nothing is asked yet), and the
// box moving to the bottom once a question is asked.
// 09-Dec: under the cards the ML questions (the ML Dashboard cards' questions; a click fills the box), and
// /new?ask=<question> asks that question once.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode } from 'react'
import { describe, expect, it } from 'vitest'
import { RouterProvider } from '../router'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import type { Card, ChatSummary } from '../types'
import AskPage from './AskPage'
import { starterQuestions } from './AskStart'
import { ASK, ML_QUESTIONS } from './MlDashboard'

describe('AskStart: the start screen', () => {
  it('shows the heading, the big question box and the four starter cards', async () => {
    fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } } })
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
    const cards = within(within(start).getByRole('list', { name: 'Starter questions' })).getAllByRole('button')
    expect(cards.map((c) => c.textContent)).toEqual([
      expect.stringMatching(/^Sales/), expect.stringMatching(/^Customers/),
      expect.stringMatching(/^Open orders/), expect.stringMatching(/^Stock/)])
  })

  it('a starter card fills the box and does not ask', async () => {
    const fetch = fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } } })
    renderAt('/new', <AskPage me={ASHA} />)

    fireEvent.click(await screen.findByRole('button', { name: /^Stock/ }))
    expect(screen.getByLabelText('Your question')).toHaveValue('Stock value by item group on the latest stock report')
    fireEvent.click(screen.getByRole('button', { name: /^Customers/ }))            // one of the user's own examples
    expect(screen.getByLabelText('Your question')).toHaveValue('Top 5 customers by invoice value in Aug 2026?')
    expect(callsTo(fetch, '/api/ask')).toHaveLength(0)
    expect(callsTo(fetch, '/api/ask/stream')).toHaveLength(0)
  })

  it('lists the ML questions under the cards; a click fills the box and does not ask (09-Dec)', async () => {
    const fetch = fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } } })
    renderAt('/new', <AskPage me={ASHA} />)

    const list = within(await screen.findByRole('list', { name: 'ML questions' }))
    expect(list.getAllByRole('button').map((b) => b.textContent)).toEqual(ML_QUESTIONS)
    expect(screen.getByText('Forecasts and ML results')).toBeInTheDocument()
    fireEvent.click(list.getByRole('button', { name: ASK.stock }))
    expect(screen.getByLabelText('Your question')).toHaveValue('Which raw materials should we reorder first?')
    expect(callsTo(fetch, '/api/ask/stream')).toHaveLength(0)
  })

  it('leaves out an ML question that a starter card shows already', async () => {
    fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } } })
    renderAt('/new', <AskPage me={{ ...ASHA, examples: [ASK.forecast] }} />)   // "sales": the Sales card takes it
    expect(await screen.findByRole('button', { name: /^Sales/ })).toHaveTextContent(ASK.forecast)
    const list = within(screen.getByRole('list', { name: 'ML questions' }))
    expect(list.getAllByRole('button').map((b) => b.textContent)).toEqual(ML_QUESTIONS.filter((q) => q !== ASK.forecast))
  })

  it('/new?ask=<question> asks it once in a new chat, also in StrictMode, and the address drops ?ask= (09-Dec)', async () => {
    const chat: ChatSummary = { id: 8, title: ASK.segments, archived: false, created_at: '', created_text: '', updated_at: '',
                                updated_text: '', group: 'Today', questions: 1 }
    const card: Card = {
      id: 81, text: ASK.segments, status: 'ok', answer: 'There are 4 customer groups.', understood_as: '', backup_model: '',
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
    window.history.pushState(null, '', `/new?ask=${encodeURIComponent(ASK.segments)}`)
    render(<StrictMode><RouterProvider><AskPage me={ASHA} /></RouterProvider></StrictMode>)

    expect(await screen.findByText('There are 4 customer groups.')).toBeInTheDocument()
    await waitFor(() => expect(window.location.pathname).toBe('/c/8'))
    expect(callsTo(fetch, '/api/ask/stream')).toEqual([{ question: ASK.segments, chat_id: null }])   // once, no "mode"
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

describe('starterQuestions', () => {
  it('uses the fixed questions when no example fits', () => {
    expect(starterQuestions([])).toEqual([
      'Net sales of the last 6 sales months as a line chart', 'Top 10 customers this FY by net sales',
      'List the open sales orders up to today', 'Stock value by item group on the latest stock report'])
  })

  it('gives each fitting example to one card, the most exact card first', () => {
    const picked = starterQuestions(ASHA.examples)
    expect(picked[1]).toBe('Top 5 customers by invoice value in Aug 2026?')            // Customers, not Sales
    expect(picked[2]).toBe('How many sales orders are open and what is their value?')  // Open orders, not Sales
    expect(picked[0]).toBe('Net sales of the last 6 sales months as a line chart')
  })
})
