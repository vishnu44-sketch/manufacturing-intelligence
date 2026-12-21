// 21-Dec: the top bar's global search - it waits for a pause in typing (one call per endpoint for the last text), reads
// only the existing endpoints (/api/lifecycle/search, /api/graph/trace/find), shows the results in groups (Products,
// Customer orders, Trace ids), opens the right page with Enter / a click (arrow keys move), Ctrl+K and "/" put the
// cursor in it, Esc closes the list; "Nothing matches" and a server error say so.
import { fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import GlobalSearch, { searchItems } from './GlobalSearch'
import Shell from './Shell'

const LIFE = {
  products: [
    { code: 'FG00849', description: 'Trochoid pump TP-1442', coverage: 'full' },
    { code: 'FG00850', description: 'Trochoid pump TP-1443', coverage: 'sales' },
  ],
  orders: [
    { line_id: 52011, so_number: 1442, fy: '2627', order_date: '05-Oct-2026', promised_date: null, qty: 10, status: 'Open',
      customer_code: 'C014', customer_name: 'Allied Castings', product_code: 'FG00849' },
  ],
  example: null, error: null,
}
const FIND = {
  q: '14', type: '', hint: '', counts: { serial: 1, lot: 1 },
  results: [
    { id: 'serial:SN-TP-1442-005', type: 'serial', type_name: 'Pump serial', key: 'SN-TP-1442-005', label: 'SN-TP-1442-005', sub: 'FG00849' },
    { id: 'lot:LOT-PP-14', type: 'lot', type_name: 'Material lot', key: 'LOT-PP-14', label: 'LOT-PP-14', sub: 'Bearing' },
    { id: 'customer:14', type: 'customer', type_name: 'Customer', key: '14', label: 'Not a trace start', sub: '' },
  ],
}

function setup(replies: Record<string, { status?: number; body: unknown }> = {}) {
  const fetch = fakeFetch({
    '/api/lifecycle/search?q=14': { body: LIFE },
    '/api/graph/trace/find?q=14': { body: FIND },
    ...replies,
  })
  renderAt('/history', <GlobalSearch />)
  return { fetch, box: screen.getByRole('combobox', { name: 'Search products, orders and trace ids' }) }
}

const calls = (fetch: ReturnType<typeof fakeFetch>, part: string) =>
  fetch.mock.calls.map(([url]) => String(url)).filter((url) => url.startsWith(part))

describe('GlobalSearch (21-Dec)', () => {
  it('waits for a pause in typing: one call per endpoint, for the last text only', async () => {
    const { fetch, box } = setup()
    fireEvent.change(box, { target: { value: '1' } })
    fireEvent.change(box, { target: { value: '14' } })
    expect(fetch).not.toHaveBeenCalled()                                         // nothing at once
    await screen.findByRole('option', { name: /^FG00849/ })
    expect(calls(fetch, '/api/lifecycle/search')).toEqual(['/api/lifecycle/search?q=14'])
    expect(calls(fetch, '/api/graph/trace/find')).toEqual(['/api/graph/trace/find?q=14'])
    expect(fetch.mock.calls.every(([, init]) => (init?.method ?? 'GET') === 'GET')).toBe(true)   // reads only
  })

  it('one character reads nothing', async () => {
    const { fetch, box } = setup()
    fireEvent.change(box, { target: { value: 'F' } })
    await new Promise((done) => setTimeout(done, 400))
    expect(fetch).not.toHaveBeenCalled()
    expect(box).toHaveAttribute('aria-expanded', 'false')
  })

  it('shows the results in groups: Products, Customer orders, Trace ids (only ids a trace can start from)', async () => {
    const { box } = setup()
    fireEvent.change(box, { target: { value: '14' } })
    const list = await screen.findByRole('listbox', { name: 'Search results' })
    expect(box).toHaveAttribute('aria-expanded', 'true')
    const groups = within(list).getAllByRole('group')
    expect(groups.map((g) => g.getAttribute('aria-labelledby') && document.getElementById(g.getAttribute('aria-labelledby')!)?.textContent))
      .toEqual(['Products', 'Customer orders', 'Trace ids'])
    expect(within(groups[0]).getAllByRole('option').map((o) => o.getAttribute('data-search-item'))).toEqual(['product:FG00849', 'product:FG00850'])
    expect(within(groups[1]).getByRole('option')).toHaveTextContent('SO 1442 · FY 2627 · line 52011')
    expect(within(groups[2]).getAllByRole('option').map((o) => o.getAttribute('data-search-item')))
      .toEqual(['trace:serial:SN-TP-1442-005', 'trace:lot:LOT-PP-14'])             // no customer (not a trace start)
    // the first one is lit, and the box says so
    const first = within(list).getAllByRole('option')[0]
    expect(first).toHaveAttribute('aria-selected', 'true')
    expect(box).toHaveAttribute('aria-activedescendant', first.id)
  })

  it('Enter opens the lit result: a product on the Product Lifecycle', async () => {
    const { box } = setup()
    fireEvent.change(box, { target: { value: '14' } })
    await screen.findByRole('option', { name: /^FG00849/ })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(window.location.pathname + window.location.search).toBe('/lifecycle?product=FG00849')
    expect(box).toHaveValue('')
  })

  it('arrow keys move: a customer order opens its line on the Product Lifecycle, ArrowUp wraps to the last', async () => {
    const { box } = setup()
    fireEvent.change(box, { target: { value: '14' } })
    await screen.findByRole('option', { name: /^FG00849/ })
    fireEvent.keyDown(box, { key: 'ArrowDown' })
    fireEvent.keyDown(box, { key: 'ArrowDown' })
    expect(screen.getByRole('option', { name: /SO 1442/ })).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(window.location.pathname + window.location.search).toBe('/lifecycle?line=52011')
  })

  it('a trace id opens the Knowledge graph trace with that type\'s own first direction', async () => {
    const { box } = setup()
    fireEvent.change(box, { target: { value: '14' } })
    await screen.findByRole('option', { name: /^FG00849/ })
    fireEvent.keyDown(box, { key: 'ArrowUp' })                                     // from the first to the last: the lot
    expect(screen.getByRole('option', { name: /LOT-PP-14/ })).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(window.location.pathname + window.location.search).toBe('/graph?trace=lot%3ALOT-PP-14&dir=forward')
  })

  it('a click on a serial opens its trace backward (where it came from)', async () => {
    const { box } = setup()
    fireEvent.change(box, { target: { value: '14' } })
    fireEvent.click(await screen.findByRole('option', { name: /SN-TP-1442-005/ }))
    expect(window.location.pathname + window.location.search).toBe('/graph?trace=serial%3ASN-TP-1442-005&dir=backward')
  })

  it('Esc closes the list; a second Esc leaves the box', async () => {
    const { box } = setup()
    box.focus()
    fireEvent.change(box, { target: { value: '14' } })
    await screen.findByRole('listbox')
    fireEvent.keyDown(box, { key: 'Escape' })
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(box).toHaveAttribute('aria-expanded', 'false')
    expect(box).toHaveFocus()
    fireEvent.keyDown(box, { key: 'Escape' })
    expect(box).not.toHaveFocus()
  })

  it('Ctrl+K (or Cmd+K) and "/" put the cursor in the box; "/" typed in another field stays a character', () => {
    fakeFetch({})
    renderAt('/history', <><input aria-label="Other field" /><GlobalSearch /></>)
    const box = screen.getByRole('combobox')
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(box).toHaveFocus()
    box.blur()
    fireEvent.keyDown(window, { key: 'K', metaKey: true })
    expect(box).toHaveFocus()
    box.blur()
    fireEvent.keyDown(document.body, { key: '/' })
    expect(box).toHaveFocus()

    const other = screen.getByRole('textbox', { name: 'Other field' })
    other.focus()
    fireEvent.keyDown(other, { key: '/' })
    expect(other).toHaveFocus()
  })

  it('nothing found: says so; both endpoints failing: says the search cannot reach the server', async () => {
    const { box } = setup({
      '/api/lifecycle/search?q=zz': { body: { products: [], orders: [], example: null, error: null } },
      '/api/graph/trace/find?q=zz': { body: { q: 'zz', type: '', hint: '', counts: {}, results: [] } },
    })
    fireEvent.change(box, { target: { value: 'zz' } })
    expect(await screen.findByText('Nothing matches "zz".')).toBeInTheDocument()

    fireEvent.change(box, { target: { value: 'qq' } })                            // both 404 in the fake
    expect(await screen.findByText("The search can't reach the server right now - please try again.")).toBeInTheDocument()
  })

  it('a text the trace search cannot take (an underscore) only asks the Lifecycle search', async () => {
    const { fetch, box } = setup({ '/api/lifecycle/search?q=FG_1': { body: LIFE } })
    fireEvent.change(box, { target: { value: 'FG_1' } })
    await screen.findByRole('option', { name: /^FG00849/ })
    expect(calls(fetch, '/api/graph/trace/find')).toEqual([])
  })

  it('sits in the top bar of every page', () => {
    fakeFetch({})
    renderAt('/history', <Shell me={ASHA} title="History" active="history" onSignOut={() => {}}><p>Page</p></Shell>)
    expect(within(screen.getByRole('banner')).getByRole('search', { name: 'Search the app' })).toBeInTheDocument()
  })

  it('searchItems: the address each result opens', () => {
    const items = searchItems(LIFE as never, FIND.results)
    expect(items.map((item) => item.to)).toEqual([
      '/lifecycle?product=FG00849', '/lifecycle?product=FG00850', '/lifecycle?line=52011',
      '/graph?trace=serial%3ASN-TP-1442-005&dir=backward', '/graph?trace=lot%3ALOT-PP-14&dir=forward',
    ])
    expect(searchItems(null, null)).toEqual([])
  })
})

