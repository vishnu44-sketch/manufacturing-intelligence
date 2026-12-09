// The website as a whole: a 401 shows the sign-in, the left menu shows the staff pages only to staff, a
// staff page for anyone else says "no access", Home opens first at / (the Ask page is at /ask), the old Django
// addresses open the same screens, and signing out goes back to the sign-in page at /login.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'
import { parseRoute } from './router'
import { callsTo, fakeFetch } from './test/fakeFetch'
import { ASHA, BOSS } from './test/render'

const EMPTY_CHATS = { body: { chats: [], removed: [] } }
const HOME = { body: { first_name: 'Asha', today: '05-Nov-2026', calendar: null, headline: [], kpis: [], kpi_error: '',
  usage: null, usage_error: '' } }

function open(path: string) {
  window.history.pushState(null, '', path)
  return render(<App />)
}

/** The left menu (the top bar has its own "History" link). */
const menu = () => within(screen.getByRole('navigation', { name: 'Main menu' }))
/** Waits for the Ask page: its question box (the box is drawn again once the chats are loaded). */
const askPage = () => waitFor(() => expect(screen.getByLabelText('Your question')).toBeInTheDocument())

describe('App', () => {
  it('shows the sign-in page when the API says 401', async () => {
    fakeFetch({ '/api/me': { status: 401, body: { detail: 'Please sign in.' } } })

    open('/history')

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByText('History')).not.toBeInTheDocument()
  })

  it('hides the staff menu items from a normal user and says "no access" on a staff page', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA } })

    open('/users')

    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'No access' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Home' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: 'Assistant' })).toHaveAttribute('href', '/ask')
    expect(menu().getByRole('link', { name: 'History' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Memory' })).not.toBeInTheDocument()   // 19-Nov: no Memory page
    for (const name of [/Users/, /Documents/, /Data/, /Audit/, /System/]) {
      expect(screen.queryByRole('link', { name })).not.toBeInTheDocument()
    }
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/me'])   // no staff data was asked for
  })

  it('says "no access" on the Audit page for a normal user without asking the API', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA } })

    open('/audit?action=login_failed')

    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Audit/ })).not.toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/me'])
  })

  it('shows the Audit menu item to staff and opens the log with its filters from the address', async () => {
    fakeFetch({
      '/api/me': { body: BOSS },
      '/api/audit?action=login_failed': { body: { lines: [], page: 1, pages: 1, count: 0, has_previous: false, has_next: false,
                                                  actions: [{ code: 'login_failed', text: 'Sign-in failed' }],
                                                  filters: { user: '', action: 'login_failed', from: '', to: '', q: '' } } },
    })

    open('/audit?action=login_failed')

    expect(await screen.findByText('No audit lines match these filters.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Audit/ })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: /Audit/ })).toHaveAttribute('href', '/audit')
    expect(document.title).toBe('Audit log · SS Manufacturing')
    expect(parseRoute('/audit', '?page=3&user=asha')).toEqual(
      { kind: 'audit', page: 3, user: 'asha', action: '', from: '', to: '', q: '' })
  })

  it('says "no access" on the System page for a normal user without asking the API (23-Nov)', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA } })

    open('/system')

    expect(await screen.findByText('You do not have access to this page')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'No access' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /System/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Connected' })).not.toBeInTheDocument()
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/me'])
  })

  it('shows the System menu item to staff and opens the page from /api/system (23-Nov)', async () => {
    fakeFetch({
      '/api/me': { body: BOSS },
      '/api/system': { body: { connections: [{ key: 'ss_gold', name: 'MySQL ss_gold', what: 'Company data', ok: true, note: 'Reachable' }],
                               connections_error: null, tables: [], tables_error: null, model: 'openai/gpt-oss-120b',
                               checked_at: '2026-11-23T05:26:30Z' } },
    })

    open('/system')

    expect(await screen.findByText('Reachable')).toBeInTheDocument()
    const link = menu().getByRole('link', { name: 'System' })
    expect(link).toHaveAttribute('href', '/system')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'System' })).toBeInTheDocument()
    expect(document.title).toBe('System · SS Manufacturing')
    expect(parseRoute('/system')).toEqual({ kind: 'system' })
    expect(parseRoute('/system/')).toEqual({ kind: 'system' })
  })

  it('has no Memory page any more (19-Nov): the old /memory address is not found and asks the API nothing', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA } })

    open('/memory')

    expect(await screen.findByText('This page does not exist')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Memory' })).not.toBeInTheDocument()
    expect(parseRoute('/memory')).toEqual({ kind: 'notfound' })
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/me'])
  })

  it('shows the staff menu to staff with the page lit', async () => {
    fakeFetch({
      '/api/me': { body: BOSS },
      '/api/data': { body: { database: 'ss_gold', mysql_error: '', tables: [], table_count: 0, total: '0',
                             invoices_from: '', invoices_to: '', last_load: '' } },
    })

    open('/data')

    const data = await screen.findByRole('link', { name: /Data/ })
    expect(data).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: /Users/ })).toHaveAttribute('href', '/users')
    expect(screen.getByRole('link', { name: /Documents/ })).toHaveAttribute('href', '/documents')
    expect(await screen.findByText('Records in each table')).toBeInTheDocument()
    expect(document.title).toBe('Data · SS Manufacturing')
  })

  it('moves between pages without a page load', async () => {
    fakeFetch({
      '/api/me': { body: ASHA },
      '/api/chats': EMPTY_CHATS,
      '/api/history': { body: { questions: [], page: 1, pages: 1, count: 0, has_previous: false, has_next: false,
                                usage: { rows: [], period_start: '', period_end: '', week_start: 'Sat 31-Oct 8:20 PM', week_end: 'Sat 07-Nov 8:20 PM' } } },
    })

    open('/ask')
    await askPage()
    expect(screen.getByRole('link', { name: 'Assistant' })).toHaveAttribute('aria-current', 'page')

    fireEvent.click(menu().getByRole('link', { name: /History/ }))

    expect(await screen.findByText('No chats yet')).toBeInTheDocument()
    expect(window.location.pathname).toBe('/history')
  })

  it('signs out and goes back to the sign-in page', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA }, '/api/chats': EMPTY_CHATS, '/api/logout': { body: { ok: true } } })

    open('/ask')
    fireEvent.click(await screen.findByRole('button', { name: 'User menu' }))   // the round badge in the top bar
    fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(window.location.pathname).toBe('/login')
    expect(callsTo(fetch, '/api/logout')).toHaveLength(1)
  })

  it('goes on to Home when a signed-in user opens /login', async () => {
    fakeFetch({ '/api/me': { body: ASHA }, '/api/home': HOME })

    open('/login')

    await waitFor(() => expect(window.location.pathname).toBe('/'))
    expect(await screen.findByRole('heading', { name: /, Asha/ })).toBeInTheDocument()
  })

  it('opens Home first at /, as the first menu item, and the Ask page from the menu at /ask', async () => {
    const fetch = fakeFetch({ '/api/me': { body: ASHA }, '/api/home': HOME, '/api/chats': EMPTY_CHATS })

    open('/')

    expect(await screen.findByRole('heading', { name: /, Asha/ })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { level: 1, name: 'Home' })).not.toBeInTheDocument()   // Home has no title row
    expect(document.querySelector('.mi-shell-title')).toBeNull()
    const links = menu().getAllByRole('link')
    expect(links[0]).toHaveAccessibleName('Home')
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(links[1]).toHaveAccessibleName('Assistant')
    expect(document.title).toBe('Home · SS Manufacturing')
    expect(callsTo(fetch, '/api/home', 'GET')).toHaveLength(1)
    expect(callsTo(fetch, '/api/chats', 'GET')).toHaveLength(0)   // the Ask page is not opened

    fireEvent.click(links[1])                                      // Assistant, second in the menu

    await askPage()
    expect(window.location.pathname).toBe('/ask')
    expect(document.title).toBe('Assistant · SS Manufacturing')
    // 16-Nov: the Assistant has no title row either - the conversation gets the room
    expect(screen.queryByRole('heading', { level: 1, name: 'Assistant' })).not.toBeInTheDocument()
    expect(document.querySelector('.mi-shell-title')).toBeNull()
  })

  it('keeps the title row on the other pages; the Assistant tab shows the open chat title', async () => {
    const SALES = { id: 1, title: 'Net sales by month', archived: false, created_at: '', created_text: '03 Nov 2026 09:00 AM',
                    updated_at: '', updated_text: '', group: 'Today', questions: 0 }
    fakeFetch({
      '/api/me': { body: ASHA },
      '/api/chats': { body: { chats: [SALES], removed: [] } },
      '/api/chats/1': { body: { chat: SALES, total: 0, earlier: 0, cards: [] } },
    })

    open('/nothing')                                                      // the Not found page has the title row
    expect(await screen.findByRole('heading', { level: 1, name: 'Not found' })).toBeInTheDocument()

    fireEvent.click(menu().getByRole('link', { name: 'Assistant' }))      // /ask opens the latest chat

    await waitFor(() => expect(window.location.pathname).toBe('/c/1'))
    await waitFor(() => expect(document.title).toBe('Net sales by month · SS Manufacturing'))
    expect(document.querySelector('.mi-shell-title')).toBeNull()
    expect(screen.getByRole('button', { name: 'Options for this chat' })).toBeInTheDocument()

  })

  it('the top bar opens a new chat and the History page', async () => {
    fakeFetch({
      '/api/me': { body: ASHA }, '/api/home': HOME, '/api/chats': EMPTY_CHATS,
      '/api/history': { body: { questions: [], page: 1, pages: 1, count: 0, has_previous: false, has_next: false,
                                usage: { rows: [], period_start: '', period_end: '', week_start: '', week_end: '' } } },
    })

    open('/')
    const bar = within(await screen.findByRole('banner'))

    fireEvent.click(bar.getByRole('link', { name: 'History' }))
    expect(await screen.findByText('No chats yet')).toBeInTheDocument()
    expect(window.location.pathname).toBe('/history')

    fireEvent.click(bar.getByRole('link', { name: 'New chat' }))
    await askPage()
    expect(window.location.pathname).toBe('/new')
  })

  it('understands its own addresses and the old Django ones', () => {
    expect(parseRoute('/')).toEqual({ kind: 'home' })
    expect(parseRoute('/ask')).toEqual({ kind: 'latest' })
    expect(parseRoute('/new', '?q=Open%20orders')).toEqual({ kind: 'new', q: 'Open orders' })
    expect(parseRoute('/c/12')).toEqual({ kind: 'chat', id: 12 })
    expect(parseRoute('/q/7')).toEqual({ kind: 'question', id: 7 })
    expect(parseRoute('/history', '?page=2')).toEqual({ kind: 'history', page: 2 })
    expect(parseRoute('/documents', '?source=a.md&q=x')).toEqual({ kind: 'documents', source: 'a.md', find: '', q: 'x' })
    expect(parseRoute('/ask/')).toEqual({ kind: 'latest' })
    expect(parseRoute('/ask/c/3/')).toEqual({ kind: 'chat', id: 3 })
    expect(parseRoute('/ask/9/')).toEqual({ kind: 'question', id: 9 })
    expect(parseRoute('/app/c/4')).toEqual({ kind: 'chat', id: 4 })
    expect(parseRoute('/history/')).toEqual({ kind: 'history', page: 1 })
    expect(parseRoute('/nothing')).toEqual({ kind: 'notfound' })
    expect(parseRoute('/system')).toEqual({ kind: 'system' })
  })
})
