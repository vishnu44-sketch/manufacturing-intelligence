// System (/system, staff only; 23-Nov: moved here from Home): the connections (green pulsing / red dots), the main
// tables (records, dates, a bar against the biggest, the note on later dates), how a question is answered and what
// we use (with the model from /api/system); the card grids' columns; skeletons while it loads; a part that cannot be
// read; a refresh every minute (a failed one keeps the last check); a 403 shows "no access".
import { act, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import type { SystemData } from '../types'
import pageSource from './SystemPage.tsx?raw'
import SystemPage, { REFRESH_MS, checkedText } from './SystemPage'

const SYSTEM: SystemData = {
  connections: [
    { key: 'ss_gold', name: 'MySQL ss_gold', what: 'Company data (read-only)', ok: true, note: 'Reachable' },
    { key: 'docs', name: 'Qdrant mi_docs', what: 'SQL notes for the AI (RAG)', ok: false, note: 'Not reachable right now' },
    { key: 'groq', name: 'Groq AI', what: 'openai/gpt-oss-120b', ok: true, note: 'Key set' },
  ],
  connections_error: null,
  tables: [
    { table: 'fact_invoice_lines', name: 'Sales invoices', note: 'Invoice, credit and debit note lines', rows: 100720,
      rows_text: '100,720', from: '21-Dec-2025', to: '20-Mar-2027', after_today: true },
    { table: 'dim_customers', name: 'Customers', note: 'The customer master', rows: 5001, rows_text: '5,001', from: '', to: '', after_today: false },
  ],
  tables_error: null,
  model: 'openai/gpt-oss-120b',
  checked_at: '2026-11-23T05:26:30Z', // 10:56 AM in India
}

/** 6 tables, as the server sends them. */
const SIX_TABLES = ['fact_invoice_lines', 'fact_sales_orders', 'dim_customers', 'dim_products', 'fact_stock', 'dim_calendar']
  .map((table, i) => ({ ...SYSTEM.tables[1], table, name: `Table ${i + 1}` }))

const grid = (name: string) => document.querySelector(`[data-grid="${name}"]`) as HTMLElement

afterEach(() => { vi.useRealTimers() })

describe('SystemPage', () => {
  it('shows the three sections from /api/system: Connected, Our data and How it works', async () => {
    fakeFetch({ '/api/system': { body: SYSTEM } })

    renderAt('/system', <SystemPage />)

    const connected = await screen.findByRole('region', { name: 'Connected' })
    expect(within(connected).getByText('Checked every minute · last at 10:56 AM IST')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Our data' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'How it works' })).toBeInTheDocument()
    expect(screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'))).toEqual(['Connected', 'Our data', 'How it works'])
  })

  it('shows the connections, each with a green (pulsing) or red dot', async () => {
    fakeFetch({ '/api/system': { body: SYSTEM } })

    renderAt('/system', <SystemPage />)

    const list = await screen.findByRole('list', { name: 'Connections' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
    const gold = document.querySelector('[data-connection="ss_gold"]') as HTMLElement
    expect(gold).toHaveTextContent('Connected: Reachable')
    expect(gold.querySelector('[data-dot]')).toHaveAttribute('data-dot', 'ok')
    expect(gold.querySelector('.animate-ping')).toBeInTheDocument()
    const docs = document.querySelector('[data-connection="docs"]') as HTMLElement
    expect(within(docs).getByText('Not connected:')).toBeInTheDocument()
    // down is real red (destructive), not the blue brand
    expect(docs.querySelector('[data-dot="down"] .bg-destructive')).toBeInTheDocument()
    expect(within(docs).getByText('Not reachable right now')).toHaveClass('text-destructive')
    expect(docs.querySelector('.animate-ping')).toBeNull()
    expect(grid('connections')).toHaveAttribute('data-columns', '3')       // 3 connections: 3 a row
  })

  it('5 connections: all 5 in a row on a wide screen, 3 + 2 in between', async () => {
    const five = ['ss_gold', 'app_db', 'docs', 'pdfs', 'groq'].map((key) => ({ ...SYSTEM.connections[0], key, name: key }))
    fakeFetch({ '/api/system': { body: { ...SYSTEM, connections: five } } })

    renderAt('/system', <SystemPage />)

    await screen.findByRole('list', { name: 'Connections' })
    const connections = grid('connections')
    expect(within(connections).getAllByRole('listitem')).toHaveLength(5)
    expect(connections).toHaveAttribute('data-columns', '5')
    expect(connections).toHaveClass('@min-[1100px]:grid-cols-5', '@min-[720px]:grid-cols-6')
  })

  it('shows the tables with their records, dates, a bar against the biggest and the note on later dates', async () => {
    fakeFetch({ '/api/system': { body: SYSTEM } })

    renderAt('/system', <SystemPage />)

    await waitFor(() => expect(document.querySelector('[data-table="fact_invoice_lines"]')).not.toBeNull())
    const invoices = document.querySelector('[data-table="fact_invoice_lines"]') as HTMLElement
    expect(within(invoices).getByText('100,720')).toBeInTheDocument()
    expect(within(invoices).getByText('21-Dec-2025 to 20-Mar-2027')).toBeInTheDocument()
    expect(within(invoices).getByText(/Has test rows dated after today/)).toBeInTheDocument()
    expect((invoices.querySelector('[data-slot="progress-indicator"]') as HTMLElement).style.width).toBe('100%')
    const customers = document.querySelector('[data-table="dim_customers"]') as HTMLElement
    expect(customers).not.toHaveTextContent('after today')
    expect(parseFloat((customers.querySelector('[data-slot="progress-indicator"]') as HTMLElement).style.width)).toBeCloseTo(4.97, 1)
  })

  it('6 tables: 3 a row on a wide screen', async () => {
    fakeFetch({ '/api/system': { body: { ...SYSTEM, tables: SIX_TABLES } } })

    renderAt('/system', <SystemPage />)

    await waitFor(() => expect(document.querySelectorAll('[data-table]')).toHaveLength(6))
    expect(grid('tables')).toHaveAttribute('data-columns', '3')
    expect(grid('tables')).toHaveClass('@min-[440px]:grid-cols-2', '@min-[720px]:grid-cols-3')
    expect(grid('tables').parentElement).toHaveClass('@container')
  })

  it('shows how it works (6 steps with an explanation each) and what we use, with the model from the server', async () => {
    fakeFetch({ '/api/system': { body: SYSTEM } })

    renderAt('/system', <SystemPage />)

    const stack = screen.getByRole('list', { name: 'What we use' })
    expect(await within(stack).findByText('Groq (openai/gpt-oss-120b)')).toBeInTheDocument()
    const flow = screen.getByRole('list', { name: 'How a question is answered' })
    const steps = within(flow).getAllByRole('listitem')
    expect(steps).toHaveLength(6)
    expect(within(flow).getByText('SQL guard')).toBeInTheDocument()
    for (const step of steps) {
      expect(step.getAttribute('title')).toBeTruthy()                                       // on hover
      expect(step.querySelector('.sr-only')?.textContent).toBe(step.getAttribute('title'))   // and for screen readers
    }
    for (const name of ['Django', 'React', 'LangChain', 'LangGraph', 'Qdrant', 'FastEmbed', 'MCP server', 'ECharts', 'Tailwind + shadcn']) {
      expect(within(stack).getByText(name)).toBeInTheDocument()
    }
  })

  it('shows skeletons while it loads; How it works is there at once', () => {
    fakeFetch({ '/api/system': () => ({ body: SYSTEM }) })

    renderAt('/system', <SystemPage />)

    expect(document.querySelectorAll('[data-slot="skeleton"]').length).toBe(11)     // 5 connections + 6 tables
    expect(screen.getByRole('list', { name: 'How a question is answered' })).toBeInTheDocument()
    expect(screen.getByText('Groq (AI model)')).toBeInTheDocument()                    // no model yet
  })

  it('a part that cannot be read says so; the rest works', async () => {
    const down = "The company data (MySQL) can't be read right now - please try again in a minute."
    fakeFetch({ '/api/system': { body: { ...SYSTEM, tables: [], tables_error: down, connections: [], connections_error: 'Busy.' } } })

    renderAt('/system', <SystemPage />)

    expect(await screen.findByText(/The tables can't be read right now/)).toBeInTheDocument()
    expect(screen.getByText("The connections can't be checked right now. Busy.")).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'How a question is answered' })).toBeInTheDocument()
  })

  it('the whole call failing: a small message, How it works still there', async () => {
    fakeFetch({ '/api/system': { status: 500, body: { detail: 'The server had a problem.' } } })

    renderAt('/system', <SystemPage />)

    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Connected' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'How it works' })).toBeInTheDocument()
  })

  it('asks the server again every minute; a failed refresh keeps the last check', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    let calls = 0
    const fetch = fakeFetch({
      '/api/system': () => {
        calls += 1
        if (calls === 1) return { body: SYSTEM }
        if (calls === 2) return { body: { ...SYSTEM, connections: [{ ...SYSTEM.connections[1], ok: true, note: 'Back' }] } }
        return { status: 500, body: { detail: 'The server had a problem.' } }
      },
    })

    const view = renderAt('/system', <SystemPage />)

    expect(await screen.findByText('Not reachable right now')).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledTimes(1)
    act(() => { vi.advanceTimersByTime(REFRESH_MS) })
    expect(await screen.findByText('Back')).toBeInTheDocument()                      // the new check
    expect(fetch).toHaveBeenCalledTimes(2)
    act(() => { vi.advanceTimersByTime(REFRESH_MS) })
    expect(await screen.findByText(/The last refresh failed - showing the check of 10:56 AM IST/)).toBeInTheDocument()
    expect(screen.getByText('Back')).toBeInTheDocument()                              // the last good check stays

    view.unmount()                                                                   // no more calls once the page is left
    act(() => { vi.advanceTimersByTime(REFRESH_MS * 3) })
    expect(fetch).toHaveBeenCalledTimes(3)
  })

  it('a 403 (not staff): the "no access" card, no sections, no more calls', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const fetch = fakeFetch({ '/api/system': { status: 403, body: { detail: 'Only administrators.' } } })

    renderAt('/system', <SystemPage />)

    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'How it works' })).not.toBeInTheDocument()
    act(() => { vi.advanceTimersByTime(REFRESH_MS * 2) })
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('writes the check time in India time', () => {
    expect(checkedText('2026-11-23T05:26:30Z')).toBe('10:56 AM IST')
    expect(checkedText('2026-11-23T14:05:00Z')).toBe('07:35 PM IST')
    expect(checkedText('')).toBe('')
    expect(checkedText(undefined)).toBe('')
    expect(checkedText('not a time')).toBe('')
  })

  it('has no bg-white and no fixed #hex text colour (light and dark)', () => {
    expect(pageSource).not.toMatch(/\bbg-white(?![/\w-])/)
    expect(pageSource).not.toMatch(/\btext-\[#/)
    expect(pageSource).not.toContain('danger-soft')
  })
})
