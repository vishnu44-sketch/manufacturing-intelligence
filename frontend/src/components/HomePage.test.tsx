// Home: the welcome banner (greeting, the clock, sales month / FY badges, the quick start), 21-Dec: the FY target card
// (FY so far, the bar to last FY's full year, the same-dates change, 3 small tiles; "Data unavailable" with the reason,
// never 0) and the KPI cards without the numbers the target card shows,
// the KPI cards (icon, counting number, small line of the last months, change badge, a click opens the Ask page),
// the recent questions, the usage bar colours; skeletons while it loads; MySQL down (only the data parts say so),
// the whole call failing, and an older server without headline / trend / ask / facts / name / recent. The
// connections, the tables and "How it works" are on the System page now (SystemPage.test.tsx), not on Home. The
// card grids: their columns chosen from the number of cards (8 KPI cards: 4 a row, 6: 3 a row), the facts chips
// where there is no small line, the top customer / product cards.
// Also the small Badge and Progress parts.
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Badge } from './ui/badge'
import { Progress } from './ui/progress'
import { fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import type { HomeData } from '../types'
import pageSource from './HomePage.tsx?raw'
import HomePage, { gridClass, greeting, shortTokens, usageColour, wideColumns } from './HomePage'
import { changeText } from './HomeHero'

const TREND = [
  { label: 'May 2026', value: 900000 }, { label: 'Jun 2026', value: 1100000 }, { label: 'Jul 2026', value: 950000 },
  { label: 'Aug 2026', value: 1300000 }, { label: 'Sep 2026', value: 1000000 }, { label: 'Oct 2026', value: 1200000 },
]

const HOME: HomeData = {
  first_name: 'Asha',
  today: '05-Nov-2026',
  calendar: { today: '05-Nov-2026', month: 'Nov 2026', month_from: '21-Oct-2026', month_to: '20-Nov-2026', fy: '2627', fy_label: 'FY 2026-27' },
  headline: [
    { key: 'fy_so_far', label: 'Net sales FY 2026-27 so far', value: 3360000000, text: '336.0 Cr', change_pct: 20.06,
      change_note: 'vs same dates last year', note: '01-Apr-2026 to 05-Nov-2026' },
    { key: 'last_month', label: 'Last sales month (Oct 2026)', value: 120000000, text: '12.0 Cr', change_pct: -5.04,
      change_note: 'vs Sep 2026', note: '21-Sep-2026 to 20-Oct-2026' },
    { key: 'open_orders', label: 'Open sales orders', value: 5335415, text: '53.4 L', change_pct: null,
      change_note: '', note: '10 orders, before GST' },
    { key: 'next_forecast', label: 'Forecast Nov 2026', value: 130000000, text: '13.0 Cr', change_pct: 8.3,
      change_note: 'vs Oct 2026', note: 'Machine-learning estimate, not actual sales' },
  ],
  fy_progress: {
    ok: true, reason: '', fy_label: 'FY 2026-27', as_of: '31-Oct-2026', so_far: 3360017609.08, so_far_text: '336.0 Cr',
    last_fy_label: 'FY 2025-26', same_dates: 2798457848.67, same_dates_text: '279.8 Cr', same_dates_note: '01-Apr-2025 to 31-Oct-2025',
    change_pct: 20.1, compare_reason: '', last_fy_total: 5169611634.51, last_fy_total_text: '517.0 Cr',
    last_fy_note: '01-Apr-2025 to 31-Mar-2026', last_fy_reason: '', pct_of_last_fy: 65, same_dates_pct: 54.1,
  },
  kpis: [
    { key: 'month_sales', label: 'Net sales Oct 2026', money: true, value: 1200000, text: 'INR 1,200,000.00',
      note: '21-Sep-2026 to 20-Oct-2026 (last complete sales month)', change: { pct: 20, direction: 'up', text: '20.0% vs Sep 2026' },
      trend: TREND, ask: 'What were the net sales in Oct 2026?' },
    { key: 'fy_sales', label: 'Net sales FY 2026-27 so far', money: true, value: 4360522752.5, text: 'INR 4,360,522,752.50',
      note: '01-Apr-2026 to 05-Nov-2026', change: null, trend: null, ask: 'Net sales in FY 2026-27 so far?' },
    { key: 'customers', label: 'Active customers', money: false, value: 2063, text: '2,063',
      note: 'of 5,000 customers bought in FY 2026-27 so far', change: { pct: -12.5, direction: 'down', text: '12.5% vs the same dates of FY 2025-26' },
      trend: [{ label: 'Oct 2026', value: 400 }], ask: 'How many customers bought in FY 2026-27?' },
    { key: 'products', label: 'Products sold', money: false, value: 3811, text: '3,811', note: 'different products invoiced', change: null },
    { key: 'open_orders', label: 'Open sales orders', money: true, value: 5335415, text: 'INR 5,335,415.00',
      note: '10 orders (14 lines) before GST, as of 05-Nov-2026', change: null, trend: null, ask: '',
      facts: ['10 orders', '14 lines', 'INR 60.6 L incl. GST'] },
    { key: 'stock', label: 'Stock value', money: true, value: 23856971.91, text: 'INR 23,856,971.91',
      note: 'Stock report of 20-Sep-2026 (52 items)', change: null, trend: null, ask: 'What is the stock value?',
      facts: ['52 items', 'Report 20-Sep-2026'] },
    { key: 'top_customer', label: 'Top customer Oct 2026', name: 'Allied Castings Limited', money: true, value: 63648019,
      text: 'INR 63,648,019.00', note: 'Net sales 21-Sep-2026 to 20-Oct-2026', change: null, trend: null,
      ask: 'Top customers by net sales in Oct 2026?', facts: ['2.7% of Oct 2026 sales'] },
    { key: 'top_product', label: 'Top product Oct 2026', name: 'Brake drum BD-220 heavy duty, machined', money: true,
      value: 12450000, text: 'INR 12,450,000.00', note: 'Net sales 21-Sep-2026 to 20-Oct-2026', change: null, trend: null,
      ask: 'Top products by net sales in Oct 2026?', facts: null },
  ],
  kpi_error: '',
  usage: { questions_today: 9, my_tokens_today: 90403, my_tokens_text: '90,403', model: 'openai/gpt-oss-120b',
           tokens_24h: '143,064', limit: '200,000', pct: 72, period_tokens: '0', period_pct: 0, questions_left: 19, period_end: '' },
  usage_error: '',
  recent: [
    { id: 41, text: 'Top 5 customers by invoice value in Oct 2026?', status: 'ok', when: '05-Nov 2:04 PM', url: '/q/41' },
    { id: 40, text: 'What does a credit note mean here?', status: 'docs', when: '05-Nov 1:50 PM', url: '/q/40' },
    { id: 39, text: 'Sales of product X in 2030?', status: 'nodata', when: '04-Nov 6:12 PM', url: '/q/39' },
    { id: 38, text: 'Write me a poem', status: 'refused', when: '04-Nov 6:10 PM', url: '/q/38' },
    { id: 37, text: 'Stock by warehouse?', status: 'error', when: '04-Nov 5:00 PM', url: '/q/37' },
  ],
  recent_error: '',
}

/** 21-Dec: without the headline (so no target card numbers) every KPI card shows - for the tests of the cards themselves. */
const ALL_CARDS: HomeData = { ...HOME, headline: undefined, fy_progress: undefined }

/** What an older server sends: the first 6 KPI cards only, no trend, ask, facts or name, no recent. */
function oldServer(): HomeData {
  const { recent: _recent, recent_error: _error, headline: _headline, fy_progress: _progress, ...rest } = HOME
  return { ...rest, kpis: HOME.kpis.slice(0, 6).map(({ trend: _trend, ask: _ask, facts: _facts, name: _name, ...kpi }) => kpi) }
}

const grid = (name: string) => document.querySelector(`[data-grid="${name}"]`) as HTMLElement

const ME = { ...ASHA, examples: ['Top 5 customers?', 'Open orders?', 'Stock value?', 'A fourth one'] }

const kpi = (key: string) => document.querySelector(`[data-kpi="${key}"]`) as HTMLElement
const valueOf = (key: string) => kpi(key).querySelector('[data-slot="kpi-value"]') as HTMLElement

/** Lets the KPI numbers count: the browser allows motion, and the animation frames run when the test says so. */
function controlledMotion() {
  const had = { matchMedia: window.matchMedia, raf: window.requestAnimationFrame, caf: window.cancelAnimationFrame }
  let waiting: FrameRequestCallback[] = []
  window.matchMedia = ((query: string) => ({ matches: !query.includes('reduce') })) as unknown as typeof window.matchMedia
  window.requestAnimationFrame = (cb) => { waiting.push(cb); return waiting.length }
  window.cancelAnimationFrame = () => {}
  return {
    frame(time: number) {
      const now = waiting
      waiting = []
      act(() => { for (const cb of now) cb(time) })
    },
    restore() {
      if (had.matchMedia) window.matchMedia = had.matchMedia
      else delete (window as Partial<Window>).matchMedia
      window.requestAnimationFrame = had.raf
      window.cancelAnimationFrame = had.caf
    },
  }
}

describe('HomePage', () => {
  it('shows the welcome banner: the greeting, the clock, the sales month / FY badges and the quick start (no buttons)', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByText('Sales month Nov 2026 · 21-Oct-2026 to 20-Nov-2026')).toBeInTheDocument()
    const hero = screen.getByRole('region', { name: 'Welcome' })
    expect(within(hero).getByRole('heading', { name: /^Good (morning|afternoon|evening), Asha/ })).toBeInTheDocument()
    const today = within(hero).getByRole('list', { name: 'Today' })
    expect(within(today).getAllByRole('listitem')).toHaveLength(2)                 // the date is in the clock now
    expect(within(today).getByText('FY 2026-27')).toHaveAttribute('data-slot', 'badge')
    expect(hero.querySelector('[data-slot="hero-clock"]')).toHaveTextContent(/IST$/)   // today's date and time

    expect(within(hero).queryByRole('link', { name: 'Assistant' })).not.toBeInTheDocument()   // the feature cards have them
    expect(within(hero).queryByRole('link', { name: 'Knowledge graph' })).not.toBeInTheDocument()
    expect(within(hero).getByRole('link', { name: 'Top 5 customers?' })).toHaveAttribute('href', '/new?q=Top%205%20customers%3F')
    expect(screen.queryByRole('link', { name: 'A fourth one' })).not.toBeInTheDocument()   // only 3
    fireEvent.click(within(hero).getByRole('link', { name: 'Open orders?' }))
    expect(window.location.pathname + window.location.search).toBe('/new?q=Open%20orders%3F')   // nothing asked yet
  })

  it('the banner no longer repeats the headline numbers: they are in the FY target card under it (21-Dec)', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    const card = await screen.findByRole('region', { name: 'Sales this financial year' })
    const hero = screen.getByRole('region', { name: 'Welcome' })
    expect(within(hero).queryByRole('list', { name: 'Headline numbers' })).toBeNull()
    expect(hero.querySelector('[data-headline]')).toBeNull()
    expect(hero.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()   // right under the banner
    const features = screen.getByRole('region', { name: 'The Assistant and the Knowledge graph' })
    expect(card.compareDocumentPosition(features) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('the FY target card: FY so far, the change against the same dates of last FY, the bar to last FY\'s full year', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    const card = await screen.findByRole('region', { name: 'Sales this financial year' })
    expect(within(card).getByText('FY 2026-27 · net sales so far')).toBeInTheDocument()
    expect(within(card).getByText('INR 336.0 Cr')).toBeInTheDocument()
    expect(card.querySelector('[data-slot="target-as-of"]')).toHaveTextContent('up to 31-Oct-2026')
    const up = card.querySelector('[data-change]') as HTMLElement
    expect(up).toHaveAttribute('data-change', 'up')
    expect(up).toHaveTextContent('+20.1% vs same dates of FY 2025-26 (INR 279.8 Cr)')
    // the bar: honestly labelled - last FY's full year, not a target
    const bar = within(card).getByRole('progressbar')
    expect(bar).toHaveAttribute('aria-valuenow', '65')
    expect(bar).toHaveAccessibleName("FY 2026-27 so far against FY 2025-26's full year")
    expect((card.querySelector('[data-slot="target-fill"]') as HTMLElement).style.width).toBe('65%')
    expect(card.querySelector('[data-slot="target-pct"]')).toHaveTextContent("65.0% of FY 2025-26's full year")
    expect(card.querySelector('[data-slot="target-end"]')).toHaveTextContent('Last FY full year (FY 2025-26) INR 517.0 Cr')
    expect((card.querySelector('[data-slot="target-mark"]') as HTMLElement).style.left).toBe('54.1%')   // last FY on the same dates
    expect(card.querySelector('[data-slot="target-mark-note"]')).toHaveTextContent('FY 2025-26 on the same dates (01-Apr-2025 to 31-Oct-2025): INR 279.8 Cr (54.1% of its year)')
    expect(card.textContent).not.toMatch(/target of|sales target/i)                // no invented target
  })

  it('the FY target card\'s 3 tiles: last month, open orders and the ML forecast - each opens its page and lifts on hover', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    const tiles = await screen.findByRole('list', { name: 'This FY at a glance' })
    expect(within(tiles).getAllByRole('listitem').map((li) => li.getAttribute('data-headline'))).toEqual(['last_month', 'open_orders', 'next_forecast'])
    const tile = (key: string) => tiles.querySelector(`[data-headline="${key}"]`) as HTMLElement
    expect(tile('last_month').querySelector('[data-slot="headline-value"]')).toHaveTextContent('12.0 Cr')
    const down = tile('last_month').querySelector('[data-change]') as HTMLElement
    expect(down).toHaveTextContent('-5.0% vs Sep 2026')
    expect(down.className).toMatch(/text-destructive/)
    expect(tile('open_orders').querySelector('[data-slot="headline-value"]')).toHaveTextContent('53.4 L')
    expect(tile('open_orders').querySelector('[data-change]')).toBeNull()

    // last month asks its KPI card's question; open orders has an empty ask: a plain tile, no lift
    const month = tile('last_month').querySelector('a') as HTMLElement
    expect(month).toHaveAttribute('href', '/new?q=What%20were%20the%20net%20sales%20in%20Oct%202026%3F')
    expect(month).toHaveClass('mi-lift')
    expect(tile('open_orders').querySelector('a')).toBeNull()
    expect(tile('open_orders').querySelector('.mi-lift')).toBeNull()
    // the forecast: dashed, "Predicted (ML)", opens the ML Dashboard
    const forecast = tile('next_forecast')
    expect(forecast).toHaveAttribute('data-estimate')
    expect(within(forecast).getByText('Predicted (ML)')).toHaveAttribute('data-slot', 'estimate-tag')
    expect(forecast.querySelector('a')).toHaveAttribute('href', '/ml-dashboard')
    expect(forecast.querySelector('a')).toHaveClass('border-dashed', 'mi-lift')
    // the big card itself is not a link (a static card: no lift)
    expect(screen.getByRole('region', { name: 'Sales this financial year' })).not.toHaveClass('mi-lift')
  })

  it('every number shows once: the KPI cards the target card already shows are left out (5 cards, 5 a row)', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect([...document.querySelectorAll('[data-kpi]')].map((el) => el.getAttribute('data-kpi')))
      .toEqual(['customers', 'products', 'stock', 'top_customer', 'top_product'])
    expect(grid('kpis')).toHaveAttribute('data-columns', '5')
    expect(screen.getAllByText('336.0 Cr', { exact: false })).toHaveLength(1)
  })

  it('the FY target card never shows a 0 for missing data: "Data unavailable" with the reason', async () => {
    const progress = { ...HOME.fy_progress!, same_dates: null, same_dates_text: '', change_pct: null, same_dates_pct: null,
      compare_reason: 'The invoices start on 21-Dec-2025, after last FY began', last_fy_total: null, last_fy_total_text: '',
      pct_of_last_fy: null, last_fy_reason: 'The invoices start on 21-Dec-2025, after FY 2025-26 began' }
    fakeFetch({ '/api/home': { body: { ...HOME, fy_progress: progress } } })

    renderAt('/', <HomePage me={ME} />)

    const card = await screen.findByRole('region', { name: 'Sales this financial year' })
    expect(within(card).getByText('INR 336.0 Cr')).toBeInTheDocument()
    expect(within(card).queryByRole('progressbar')).toBeNull()
    expect(card.querySelector('[data-slot="target-no-compare"]')).toHaveTextContent('No comparison with last FY: The invoices start on 21-Dec-2025, after last FY began')
    const missing = card.querySelector('[data-unavailable]') as HTMLElement
    expect(missing).toHaveTextContent('Data unavailable - no full-year comparison: The invoices start on 21-Dec-2025, after FY 2025-26 began')
    expect(card.textContent).not.toMatch(/INR 0\b|0\.0%/)
  })

  it('the FY target card when nothing can be read, and on a server without it', async () => {
    const down = { ...HOME.fy_progress!, ok: false, reason: "MySQL can't be read right now", so_far: null, so_far_text: '',
      last_fy_total: null, pct_of_last_fy: null }
    fakeFetch({ '/api/home': { body: { ...HOME, fy_progress: down } } })
    const first = renderAt('/', <HomePage me={ME} />)
    const card = await screen.findByRole('region', { name: 'Sales this financial year' })
    expect(card.querySelector('[data-unavailable]')).toHaveTextContent("Data unavailable - MySQL can't be read right now")
    expect(within(card).queryByRole('progressbar')).toBeNull()
    first.unmount()

    // a server with the headline but without fy_progress: the FY number from the headline, the bar says why it is missing
    fakeFetch({ '/api/home': { body: { ...HOME, fy_progress: undefined } } })
    renderAt('/', <HomePage me={ME} />)
    const older = await screen.findByRole('region', { name: 'Sales this financial year' })
    expect(within(older).getByText('INR 336.0 Cr')).toBeInTheDocument()
    expect(older.querySelector('[data-unavailable]')).toHaveTextContent("Data unavailable - no full-year comparison: this server does not send last FY's total yet")
  })

  it('the FY target card in less motion: the bar is drawn at once (no fill animation) and the number does not count', async () => {
    window.matchMedia = ((query: string) => ({ matches: query.includes('reduce') })) as unknown as typeof window.matchMedia
    try {
      fakeFetch({ '/api/home': { body: HOME } })
      renderAt('/', <HomePage me={ME} />)
      const card = await screen.findByRole('region', { name: 'Sales this financial year' })
      expect((card.querySelector('[data-slot="target-fill"]') as HTMLElement).style.width).toBe('65%')
      expect(within(card).getByText('INR 336.0 Cr')).not.toHaveAttribute('aria-hidden')   // no counting
    } finally {
      delete (window as Partial<Window>).matchMedia
    }
  })

  it('no longer shows Connected, Our data or How it works (they are on the System page)', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect(screen.queryByRole('region', { name: 'Connected' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Our data' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'How it works' })).not.toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Connections' })).not.toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'How a question is answered' })).not.toBeInTheDocument()
    expect(document.querySelector('[data-table], [data-connection]')).toBeNull()
  })

  it('writes the change with its sign and one decimal', () => {
    expect(changeText(20.06)).toBe('+20.1%')
    expect(changeText(-5.04)).toBe('-5.0%')
    expect(changeText(0)).toBe('0.0%')
    expect(changeText(-0.04)).toBe('0.0%')      // rounds to nothing: no sign
  })

  it('shows the KPI cards: short and full amounts, the change badges, the small line only with a trend', async () => {
    fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect(document.querySelectorAll('[data-kpi]')).toHaveLength(8)
    const month = kpi('month_sales')
    expect(within(month).getByText('Net sales Oct 2026')).toBeInTheDocument()
    expect(within(month).getByText('INR 12 L')).toBeInTheDocument()                 // short, in Indian units
    expect(within(month).getByText('INR 1,200,000.00')).toBeInTheDocument()         // and in full, as on the Ask page
    const up = month.querySelector('[data-change]') as HTMLElement
    expect(up).toHaveAttribute('data-change', 'up')
    expect(up).toHaveTextContent('▲Up 20.0% vs Sep 2026')
    expect(up.className).toContain('text-success')      // a rise is green (the Badge's own "success" look)
    const down = kpi('customers').querySelector('[data-change]') as HTMLElement
    expect(down).toHaveTextContent('▼Down 12.5% vs the same dates of FY 2025-26')
    expect(down.className).toMatch(/text-destructive/)    // a fall is red (the Badge's own "destructive" look)

    // the small line: 6 months drawn, hidden from screen readers, said in a sentence instead
    const line = month.querySelector('[data-slot="sparkline"]') as HTMLElement
    expect(line).toBeInTheDocument()
    expect(line.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
    expect(line.querySelector('polyline')?.getAttribute('points')?.split(' ')).toHaveLength(6)
    expect(within(line).getByText(/The last 6 sales months: May 2026: INR 9 L, .*Oct 2026: INR 12 L\./)).toBeInTheDocument()
    expect(kpi('fy_sales').querySelector('[data-slot="sparkline"]')).toBeNull()      // trend null
    expect(kpi('customers').querySelector('[data-slot="sparkline"]')).toBeNull()     // only 1 month
    expect(kpi('products').querySelector('[data-slot="sparkline"]')).toBeNull()      // no trend at all
  })

  it('a KPI card with a question opens the Ask page with it filled in; one without is not a link', async () => {
    fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    const month = kpi('month_sales')
    expect(month.tagName).toBe('A')
    expect(month).toHaveAttribute('href', '/new?q=What%20were%20the%20net%20sales%20in%20Oct%202026%3F')
    expect(month).toHaveAccessibleName(/Net sales Oct 2026.*Ask the Assistant about this\s?: What were the net sales in Oct 2026\?/)
    expect(kpi('products').tagName).toBe('DIV')       // no ask
    expect(kpi('open_orders').tagName).toBe('DIV')    // an empty ask

    fireEvent.click(kpi('customers'))
    expect(window.location.pathname + window.location.search).toBe('/new?q=How%20many%20customers%20bought%20in%20FY%202026-27%3F')
  })

  it('the KPI numbers count up and end with exactly the text from the server', async () => {
    const motion = controlledMotion()
    try {
      fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

      renderAt('/', <HomePage me={ME} />)

      await screen.findByText('Net sales Oct 2026')
      expect(valueOf('month_sales')).toHaveTextContent('INR 0 L')          // the count starts at 0, in the final's unit
      expect(valueOf('month_sales')).toHaveAttribute('aria-hidden', 'true') // screen readers get the final number
      expect(within(kpi('month_sales')).getByText('INR 12 L')).toHaveClass('sr-only')
      motion.frame(1000)
      motion.frame(1350)
      expect(valueOf('customers').textContent).not.toBe('2,063')            // half way
      motion.frame(1800)
      expect(valueOf('month_sales').textContent).toBe('INR 12 L')
      expect(valueOf('customers').textContent).toBe('2,063')
      expect(valueOf('fy_sales').textContent).toBe('INR 436 Cr')
      expect(valueOf('stock').textContent).toBe('INR 2.4 Cr')
      expect(valueOf('top_customer').textContent).toBe('INR 6.4 Cr')
      expect(valueOf('customers')).not.toHaveAttribute('aria-hidden')
      expect(within(kpi('customers')).queryByText('2,063', { selector: '.sr-only' })).toBeNull()
    } finally {
      motion.restore()
    }
  })

  it('less motion asked for (or a browser that cannot say): the exact numbers at once', async () => {
    window.matchMedia = ((query: string) => ({ matches: query.includes('reduce') })) as unknown as typeof window.matchMedia
    try {
      fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

      renderAt('/', <HomePage me={ME} />)

      await screen.findByText('Net sales Oct 2026')
      expect(valueOf('month_sales').textContent).toBe('INR 12 L')
      expect(valueOf('customers').textContent).toBe('2,063')
    } finally {
      delete (window as Partial<Window>).matchMedia
    }
  })

  it('8 KPI cards: 4 a row on a wide screen (2 on a tablet, 1 on a phone)', async () => {
    fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    const kpis = grid('kpis')
    expect(kpis).toHaveAttribute('data-columns', '4')
    expect(kpis).toHaveClass('grid', '@min-[440px]:grid-cols-2', '@min-[900px]:grid-cols-4')
    expect(kpis.className).not.toContain('grid-cols-3')
    expect(kpis.className).not.toContain('auto-fill')
    expect(kpis.parentElement).toHaveClass('@container')        // the grid measures its own room, not the window
  })

  it('6 KPI cards (an older server): 3 a row on a wide screen', async () => {
    fakeFetch({ '/api/home': { body: { ...ALL_CARDS, kpis: HOME.kpis.slice(0, 6) } } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect(grid('kpis')).toHaveAttribute('data-columns', '3')
    expect(grid('kpis')).toHaveClass('@min-[720px]:grid-cols-3')
    expect(grid('kpis').className).not.toContain('grid-cols-4')
  })

  it('shows the Assistant and Knowledge graph feature cards above the key numbers', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    const numbers = await screen.findByRole('region', { name: 'Key numbers' })
    const features = screen.getByRole('region', { name: 'The Assistant and the Knowledge graph' })
    expect(features.compareDocumentPosition(numbers) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(features).getByRole('link', { name: 'Open the Assistant' })).toHaveAttribute('href', '/ask')
    expect(within(features).getByRole('link', { name: 'Open Knowledge graph' })).toHaveAttribute('href', '/graph')
  })

  it('chooses the columns from the number of cards, so the last row is never half empty', () => {
    expect(wideColumns(8, 4)).toBe(4)
    expect(wideColumns(6, 4)).toBe(3)
    expect(wideColumns(4, 4)).toBe(4)
    expect(wideColumns(7, 4)).toBe(4)     // 4 + 3
    expect(wideColumns(5, 4)).toBe(3)     // 3 + 2
    expect(wideColumns(6, 3)).toBe(3)
    expect(wideColumns(4, 3)).toBe(2)     // 2 + 2
    expect(wideColumns(5, 5)).toBe(5)
    expect(wideColumns(2, 4)).toBe(2)
    expect(wideColumns(1, 4)).toBe(1)
    expect(wideColumns(0, 4)).toBe(1)
    expect(gridClass(1, 4)).toBe('grid')                                             // one card: the whole width
    expect(gridClass(7, 4)).toContain('@min-[440px]:[&>*:last-child]:col-span-2')   // at 2 columns the 7th takes the row
    expect(gridClass(8, 4)).not.toContain('last-child')
  })

  it('cards without a small line show their facts as chips; none when there are no facts', async () => {
    fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    const orders = kpi('open_orders').querySelector('[data-slot="kpi-facts"]') as HTMLElement
    expect(within(orders).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['10 orders', '14 lines', 'INR 60.6 L incl. GST'])
    expect(within(orders).getByText('10 orders')).toHaveAttribute('data-slot', 'badge')
    const stock = kpi('stock').querySelector('[data-slot="kpi-facts"]') as HTMLElement
    expect(within(stock).getAllByRole('listitem')).toHaveLength(2)
    expect(kpi('stock')).toHaveAccessibleName(/52 items.*Report 20-Sep-2026/)            // read out with the card
    expect(kpi('top_product').querySelector('[data-slot="kpi-facts"]')).toBeNull()      // facts null
    expect(kpi('products').querySelector('[data-slot="kpi-facts"]')).toBeNull()         // no facts at all
    expect(kpi('month_sales').querySelector('[data-slot="kpi-facts"]')).toBeNull()      // has the small line instead
    // every card fills its row's height, with the note and the link at the bottom, so the bottoms line up
    for (const card of document.querySelectorAll('[data-kpi]')) {
      expect(card).toHaveClass('h-full', 'flex', 'flex-col')
    }
  })

  it('the KPI label is never cut: it wraps, next to the icon', async () => {
    fakeFetch({ '/api/home': { body: ALL_CARDS } })   // every card (no target card)

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    const label = kpi('fy_sales').querySelector('[data-slot="kpi-label"]') as HTMLElement
    expect(label).toHaveTextContent('Net sales FY 2026-27 so far')
    expect(label.className).not.toContain('truncate')
    expect(label.className).not.toContain('line-clamp')
    expect(label.className).not.toContain('whitespace-nowrap')
    expect(label.parentElement).toHaveClass('items-start')
  })

  it('the top customer and top product cards: the name, the counting amount, the facts and the Ask link', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    const top = kpi('top_customer')
    expect(within(top).getByText('Top customer Oct 2026')).toBeInTheDocument()
    const name = top.querySelector('[data-slot="kpi-name"]') as HTMLElement
    expect(name).toHaveTextContent('Allied Castings Limited')
    expect(name).toHaveAttribute('title', 'Allied Castings Limited')
    expect(name).toHaveClass('truncate', 'font-semibold')
    expect(valueOf('top_customer')).toHaveTextContent('INR 6.4 Cr')
    expect(within(top).getByText('INR 63,648,019.00')).toBeInTheDocument()
    expect(within(top).getByText('2.7% of Oct 2026 sales')).toHaveAttribute('data-slot', 'badge')
    expect(top.tagName).toBe('A')
    expect(top).toHaveAttribute('href', '/new?q=Top%20customers%20by%20net%20sales%20in%20Oct%202026%3F')
    expect(top.querySelector('svg.lucide-crown')).toBeInTheDocument()

    const product = kpi('top_product')
    expect(product.querySelector('[data-slot="kpi-name"]')).toHaveAttribute('title', 'Brake drum BD-220 heavy duty, machined')
    expect(valueOf('top_product')).toHaveTextContent('INR 1.2 Cr')
    expect(within(product).getByText(/Ask the Assistant about this/)).toBeInTheDocument()
    expect(product.querySelector('svg.lucide-award')).toBeInTheDocument()
  })

  it('a top card with no sales: a dash, no name, no full amount', async () => {
    const none = { ...HOME.kpis[6], name: '', value: 0, text: '-', facts: null }
    fakeFetch({ '/api/home': { body: { ...HOME, kpis: [...HOME.kpis.slice(0, 6), none, HOME.kpis[7]] } } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect(valueOf('top_customer').textContent).toBe('-')
    expect(kpi('top_customer').querySelector('[data-slot="kpi-name"]')).toBeNull()
    expect(within(kpi('top_customer')).queryByText(/^INR/)).toBeNull()
  })

  // 18-Nov: the "Your usage" card is gone (its numbers were the app's own estimate, not the Groq account's)
  it('has no usage card; the recent questions use the full width', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByRole('region', { name: 'Your recent questions' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Your usage' })).not.toBeInTheDocument()
    expect(screen.queryByRole('progressbar', { name: 'AI tokens of the daily limit' })).not.toBeInTheDocument()
  })

  it('shows the recent questions with their status; a click opens the saved answer', async () => {
    fakeFetch({ '/api/home': { body: HOME } })

    renderAt('/', <HomePage me={ME} />)

    const list = await screen.findByRole('list', { name: 'Your recent questions' })
    const rows = within(list).getAllByRole('link')
    expect(rows).toHaveLength(5)
    expect(rows[0]).toHaveAttribute('href', '/q/41')
    expect(rows[0]).toHaveTextContent('Top 5 customers by invoice value in Oct 2026?')
    expect(rows[0]).toHaveTextContent('05-Nov 2:04 PM')
    expect(rows.map((row) => within(row).getByText(/./, { selector: '[data-slot="badge"]' }).textContent))
      .toEqual(['Answered', 'From documents', 'No data', 'Refused', 'Failed'])
    expect(screen.getByRole('link', { name: 'See all in History' })).toHaveAttribute('href', '/history')

    fireEvent.click(rows[1])
    expect(window.location.pathname).toBe('/q/40')
  })

  it('shows a general answer (not about the company) as "General answer", and a refused one still as "Refused"', async () => {
    fakeFetch({ '/api/home': { body: { ...HOME, recent: [
      { id: 43, text: 'What is GST?', status: 'general', when: '05-Nov 3:00 PM', url: '/q/43' },
      { id: 42, text: 'Delete all credit notes', status: 'refused', when: '05-Nov 2:58 PM', url: '/q/42' },
    ] } } })

    renderAt('/', <HomePage me={ME} />)

    const list = await screen.findByRole('list', { name: 'Your recent questions' })
    const badges = within(list).getAllByText(/./, { selector: '[data-slot="badge"]' })
    expect(badges.map((badge) => badge.textContent)).toEqual(['General answer', 'Refused'])
    expect(badges[0]).toHaveAttribute('data-status', 'general')
  })

  it('no questions yet: a friendly line with the example questions', async () => {
    fakeFetch({ '/api/home': { body: { ...HOME, recent: [] } } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByText('No questions yet - try one of these')).toBeInTheDocument()
    const examples = screen.getByRole('list', { name: 'Example questions' })
    expect(within(examples).getAllByRole('link')).toHaveLength(3)
    expect(within(examples).getByRole('link', { name: 'Stock value?' })).toHaveAttribute('href', '/new?q=Stock%20value%3F')
  })

  it('recent questions that cannot be read: a small message, the rest works', async () => {
    fakeFetch({ '/api/home': { body: { ...HOME, recent: [], recent_error: 'The app database is busy.' } } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByText(/Your recent questions can't be read right now. The app database is busy./)).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Your recent questions' })).toBeInTheDocument()
  })

  it('an older server (no headline, trend, ask or recent): the cards are plain, no small lines, History is pointed to', async () => {
    fakeFetch({ '/api/home': { body: oldServer() } })

    renderAt('/', <HomePage me={ME} />)

    await screen.findByText('2,063')
    expect(document.querySelectorAll('[data-kpi]')).toHaveLength(6)
    expect(screen.queryByRole('region', { name: 'Sales this financial year' })).not.toBeInTheDocument()   // no headline: no target card
    expect(document.querySelectorAll('a[data-kpi]')).toHaveLength(0)
    expect(document.querySelectorAll('[data-slot="sparkline"]')).toHaveLength(0)
    expect(document.querySelectorAll('[data-slot="kpi-facts"], [data-slot="kpi-name"]')).toHaveLength(0)
    expect(grid('kpis')).toHaveAttribute('data-columns', '3')      // 6 cards: 3 a row, no gap
    expect(screen.queryAllByText(/Ask the Assistant about this/)).toHaveLength(0)
    const recent = screen.getByRole('region', { name: 'Your recent questions' })
    expect(within(recent).getByRole('link', { name: 'History' })).toHaveAttribute('href', '/history')
    expect(screen.getByRole('region', { name: 'Your recent questions' })).toBeInTheDocument()
  })

  it('shows skeletons while it loads', () => {
    fakeFetch({ '/api/home': () => ({ body: HOME }) })

    renderAt('/', <HomePage me={ME} />)

    expect(document.querySelectorAll('[data-slot="skeleton"]').length).toBeGreaterThan(6)
    const target = screen.getByRole('region', { name: 'Sales this financial year' })   // 21-Dec: the target card's skeleton
    expect(target).toHaveAttribute('aria-busy', 'true')
    expect(target.querySelectorAll('[data-slot="skeleton"]')).toHaveLength(6)
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeInTheDocument()
  })

  it('MySQL down: only the data parts say so, the rest of the page works', async () => {
    const down = 'The company data (MySQL) can\'t be read right now - please try again in a minute.'
    const headline = HOME.headline!.map((item) => ({ ...item, value: null, text: '-', change_pct: null, note: "MySQL can't be read right now" }))
    const fyProgress = { ...HOME.fy_progress!, ok: false, reason: "MySQL can't be read right now", so_far: null }
    fakeFetch({ '/api/home': { body: { ...HOME, calendar: null, kpis: [], kpi_error: down, headline, fy_progress: fyProgress } } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByText(/The key numbers can't be read right now/)).toBeInTheDocument()
    // 21-Dec: the target card's tiles stay, saying "Data unavailable" with the reason (never 0 or a bare dash), no chip
    expect(document.querySelectorAll('[data-headline] [data-slot="headline-value"]')).toHaveLength(3)
    for (const value of document.querySelectorAll('[data-slot="headline-value"]')) expect(value.textContent).toBe('Data unavailable')
    expect(document.querySelectorAll('[data-headline] [data-change]')).toHaveLength(0)
    expect(screen.getAllByText("MySQL can't be read right now").length).toBeGreaterThanOrEqual(3)
    expect(document.querySelectorAll('[data-kpi]')).toHaveLength(0)
    expect(screen.queryByText(/Sales month/)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /, Asha/ })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Your recent questions' })).toBeInTheDocument()  // the rest still shows
    expect(screen.getAllByRole('link', { name: /Top 5 customers by invoice value/ })).toHaveLength(1)   // and the recent questions
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeInTheDocument()
  })

  it('the whole call failing: a small message, the welcome and the quick start still there', async () => {
    fakeFetch({ '/api/home': { status: 500, body: { detail: 'The server had a problem.' } } })

    renderAt('/', <HomePage me={ME} />)

    expect(await screen.findByText('The server had a problem.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /, Asha/ })).toBeInTheDocument()             // the name from /api/me
    expect(screen.getByRole('region', { name: 'Welcome' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Sales this financial year' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Top 5 customers?' })).toBeInTheDocument()       // the quick start
    expect(screen.queryByText('Key numbers')).not.toBeInTheDocument()
  })

  it('says good morning, afternoon or evening by the hour', () => {
    expect(greeting(6)).toBe('Good morning')
    expect(greeting(11)).toBe('Good morning')
    expect(greeting(12)).toBe('Good afternoon')
    expect(greeting(16)).toBe('Good afternoon')
    expect(greeting(17)).toBe('Good evening')
    expect(greeting(23)).toBe('Good evening')
  })

  it('writes token counts short and picks the bar colour', () => {
    expect(shortTokens('143,064')).toBe('143k')
    expect(shortTokens('200,000')).toBe('200k')
    expect(shortTokens('1,500')).toBe('1.5k')
    expect(shortTokens('1,250,000')).toBe('1.3M')
    expect(shortTokens('950')).toBe('950')
    expect(shortTokens('-')).toBe('-')
    expect(usageColour(70)).toBe('bg-success')
    expect(usageColour(71)).toBe('bg-warning')
    expect(usageColour(90)).toBe('bg-warning')
    expect(usageColour(91)).toBe('bg-destructive')
  })
})

describe('Badge and Progress', () => {
  it('a badge takes its variant colours', () => {
    render(<><Badge variant="success">Answered</Badge><Badge variant="destructive">Failed</Badge><Badge>New</Badge></>)
    expect(screen.getByText('Answered')).toHaveClass('bg-success-soft', 'text-success')
    expect(screen.getByText('Failed').className).toMatch(/text-destructive/)
    expect(screen.getByText('New')).toHaveClass('bg-primary')
  })

  it('a progress bar says its value and keeps it between 0 and 100', () => {
    render(<><Progress value={42.4} aria-label="a" /><Progress value={140} aria-label="b" /><Progress value={-5} aria-label="c" /></>)
    expect(screen.getByRole('progressbar', { name: 'a' })).toHaveAttribute('aria-valuenow', '42')
    expect(screen.getByRole('progressbar', { name: 'a' })).toHaveAttribute('aria-valuemax', '100')
    expect(screen.getByRole('progressbar', { name: 'b' })).toHaveAttribute('aria-valuenow', '100')
    expect(screen.getByRole('progressbar', { name: 'c' })).toHaveAttribute('aria-valuenow', '0')
  })
})

const SOURCES: [string, string][] = [['HomePage.tsx', pageSource]]

describe('Home page colours (light and dark)', () => {
  it.each(SOURCES)('%s has no bg-white and no fixed #hex text colour', (_name, source) => {
    expect(source).not.toMatch(/\bbg-white(?![/\w-])/)       // bg-white/15 (glass on the blue banner / card) is fine
    expect(source).not.toMatch(/\btext-\[#/)
    expect(source).not.toMatch(/var\(--(red2?|red-bg|charcoal|purple|purple-bg)\)/)   // the old brand variables
    expect(source).not.toContain('danger-soft')              // red is only for errors now: destructive
  })
})
