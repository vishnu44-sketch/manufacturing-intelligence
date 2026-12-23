// The frame of every page: the top bar (brand, the global search, New chat, the user's badge with the dark mode,
// History, Administration for staff and Sign out), the left menu in groups - 21-Dec: it starts as the thin icon rail,
// each icon with a tooltip on hover and focus, and can be expanded and collapsed again (the choice is kept in this
// browser) - and the page title row on every page but Home (header={false}).
import { fireEvent, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ASHA, BOSS, renderAt } from '../test/render'
import Shell from './Shell'

afterEach(() => {
  delete document.documentElement.dataset.theme
})

function page(onSignOut = () => {}) {
  return renderAt('/history', <Shell me={ASHA} title="History" active="history" onSignOut={onSignOut}><p>Page</p></Shell>)
}

/** The left menu (the top bar has its own "History" link). */
const menu = () => within(screen.getByRole('navigation', { name: 'Main menu' }))
const topBar = () => within(screen.getByRole('banner'))

describe('Shell: the thin icon rail (21-Dec)', () => {
  it('starts as the rail; "Expand the menu" opens it, "Collapse to icons" makes it the rail again - remembered', () => {
    const { container } = page()
    const shell = container.querySelector('.mi-shell')
    expect(shell).toHaveClass('mi-shell-slim')                                        // the rail by default
    const expand = screen.getByRole('button', { name: 'Expand the menu' })
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    expect(expand).toHaveAttribute('aria-controls', 'mi-shell-menu')

    fireEvent.click(expand)
    expect(shell).not.toHaveClass('mi-shell-slim')
    expect(window.localStorage.getItem('mi.menuSlim')).toBe('0')                     // the choice is kept
    const collapse = screen.getByRole('button', { name: 'Collapse to icons' })
    expect(collapse).toHaveAttribute('aria-expanded', 'true')

    fireEvent.click(collapse)
    expect(shell).toHaveClass('mi-shell-slim')
    expect(window.localStorage.getItem('mi.menuSlim')).toBe('1')
  })

  it('stays open on the next page and after a refresh when it was opened', () => {
    window.localStorage.setItem('mi.menuSlim', '0')
    const { container } = page()
    expect(container.querySelector('.mi-shell')).not.toHaveClass('mi-shell-slim')
    expect(screen.getByRole('button', { name: 'Collapse to icons' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('an older "small menu" choice stays the rail', () => {
    window.localStorage.setItem('mi.menuSlim', '1')
    const { container } = page()
    expect(container.querySelector('.mi-shell')).toHaveClass('mi-shell-slim')
  })

  it('each icon says its name: aria-label, and a tooltip on hover and on keyboard focus', () => {
    page()
    const graph = menu().getByRole('link', { name: 'Knowledge graph' })
    expect(graph).toHaveAttribute('aria-label', 'Knowledge graph')
    expect(graph).not.toHaveAttribute('title')                                       // no second (browser) tooltip
    expect(screen.queryByRole('tooltip')).toBeNull()

    fireEvent.pointerEnter(graph)
    expect(screen.getByRole('tooltip')).toHaveTextContent('Knowledge graph')
    fireEvent.pointerLeave(graph)
    expect(screen.queryByRole('tooltip')).toBeNull()

    const cost = menu().getByRole('link', { name: 'Cost Estimator' })
    fireEvent.focus(cost)                                                              // Tab onto it
    expect(screen.getByRole('tooltip')).toHaveTextContent('Cost Estimator')
    fireEvent.blur(cost)
    expect(screen.queryByRole('tooltip')).toBeNull()

    fireEvent.focus(screen.getByRole('button', { name: 'Expand the menu' }))
    expect(screen.getByRole('tooltip')).toHaveTextContent('Expand the menu')
  })

  it('no tooltip in the open menu (the names are written there)', () => {
    window.localStorage.setItem('mi.menuSlim', '0')
    page()
    fireEvent.pointerEnter(menu().getByRole('link', { name: 'Knowledge graph' }))
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('the page it is on is the filled blue pill, in the rail and in the open menu; Enter follows a link', () => {
    page()
    const lit = () => menu().getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page')
    expect(lit().map((a) => a.getAttribute('aria-label'))).toEqual(['History'])
    expect(lit()[0]).toHaveClass('bg-primary', 'font-semibold')
    expect(lit()[0]).toHaveClass('focus-visible:outline-2')                           // a visible focus ring
    expect(menu().getByRole('link', { name: 'Home' })).not.toHaveClass('bg-primary')
    fireEvent.click(screen.getByRole('button', { name: 'Expand the menu' }))
    expect(lit()[0]).toHaveClass('bg-primary')
    fireEvent.click(menu().getByRole('link', { name: 'Machine Maintenance' }))              // a link: Enter clicks it
    expect(window.location.pathname).toBe('/maintenance')
  })
})

describe('Shell: the menu (05-Nov)', () => {
  it('has Home first (at /) and Assistant at /ask, also in the rail', () => {
    renderAt('/', <Shell me={ASHA} title="Home" active="home" onSignOut={() => {}}><p>Page</p></Shell>)
    const links = menu().getAllByRole('link')
    expect(links[0]).toHaveAccessibleName('Home')
    expect(links[0]).toHaveAttribute('href', '/')
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(links[0]).toHaveAttribute('aria-label', 'Home')                  // the name, also in the rail
    expect(links[0].querySelector('svg')).not.toBeNull()
    expect(menu().getByRole('link', { name: 'Assistant' })).toHaveAttribute('href', '/ask')
    expect(document.title).toBe('Home · SS Manufacturing')
  })

  it('is in groups: Home, Intelligence, Tools - and Administration for staff only (12-Nov)', () => {
    const names = (group: string) => within(menu().getByRole('group', { name: group })).getAllByRole('link').map((a) => a.textContent)
    const first = page()
    expect(menu().getAllByRole('group').map((g) => g.querySelector('p')?.textContent)).toEqual(['Home', 'Intelligence', 'Tools'])
    expect(names('Home')).toEqual(['Home', 'Assistant'])
    // 18-Dec: the client-facing menu - Product Lifecycle first; Production, Bill of materials, Supply, Order to sale,
    // Manufacturing insights and Document registry removed; the Cost Estimator stays. 19-Dec: Analytics & ML Insights
    // removed too (its cards live on in the Product Lifecycle's stage popups)
    expect(names('Intelligence')).toEqual(['Product Lifecycle', 'Knowledge graph', 'ML Dashboard', 'Machine Maintenance', 'Cost Estimator', 'Data Catalog'])
    expect(menu().getByRole('link', { name: 'Product Lifecycle' })).toHaveAttribute('href', '/lifecycle')
    expect(menu().queryByRole('link', { name: 'Analytics & ML Insights' })).toBeNull()
    expect(menu().getByRole('link', { name: 'Machine Maintenance' })).toHaveAttribute('href', '/maintenance')   // 09-Dec
    expect(menu().getByRole('link', { name: 'ML Dashboard' })).toHaveAttribute('href', '/ml-dashboard')
    for (const gone of ['Production', 'Bill of materials', 'Supply', 'Order to sale', 'Manufacturing insights', 'Document registry']) {
      expect(menu().queryByRole('link', { name: gone })).not.toBeInTheDocument()
    }
    for (const path of ['/production', '/bom', '/supply', '/order-to-sale', '/insights', '/registry']) {
      expect(menu().getAllByRole('link').some((a) => (a.getAttribute('href') ?? '').startsWith(path))).toBe(false)
    }
    // 19-Nov: no Memory page; 14-Dec: no Material planning (the Production page's Material plan tab); 15-Dec: the Cost
    // Estimator moved to Intelligence
    expect(names('Tools')).toEqual(['History'])
    expect(menu().queryByRole('link', { name: 'Material planning' })).not.toBeInTheDocument()
    expect(menu().getByRole('link', { name: 'Cost Estimator' })).toHaveAttribute('href', '/cost')
    expect(menu().getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page').map((a) => a.textContent)).toEqual(['History'])
    first.unmount()

    renderAt('/users', <Shell me={BOSS} title="Users" active="users" onSignOut={() => {}}><p>Page</p></Shell>)
    expect(names('Administration')).toEqual(['Users', 'Documents', 'Data', 'SQL', 'Audit', 'System'])   // 23-Nov: System
    expect(menu().getByRole('link', { name: 'System' })).toHaveAttribute('href', '/system')
    expect(menu().getByRole('link', { name: 'Users' })).toHaveAttribute('aria-current', 'page')
  })

  it('lights Product Lifecycle on its page (18-Dec)', () => {
    renderAt('/lifecycle', <Shell me={ASHA} title="Product Lifecycle" active="lifecycle" onSignOut={() => {}}><p>Page</p></Shell>)
    expect(menu().getByRole('link', { name: 'Product Lifecycle' })).toHaveAttribute('aria-current', 'page')
    expect(document.title).toBe('Product Lifecycle · SS Manufacturing')
  })
})

describe('Shell: the page title row (06-Nov)', () => {
  it('shows the page title by default', () => {
    const { container } = page()
    expect(screen.getByRole('heading', { level: 1, name: 'History' })).toBeInTheDocument()
    expect(container.querySelector('.mi-shell-title')).toHaveTextContent('History')
  })

  it('header={false} (Home) leaves the title row out, the tab title stays', () => {
    const { container } = renderAt('/', <Shell me={ASHA} title="Home" active="home" onSignOut={() => {}} header={false}><p>Page</p></Shell>)
    expect(container.querySelector('.mi-shell-title')).toBeNull()
    expect(screen.queryByRole('heading', { level: 1 })).not.toBeInTheDocument()
    expect(screen.getByText('Page')).toBeInTheDocument()
    expect(document.title).toBe('Home · SS Manufacturing')
  })
})

describe('Shell: the top bar (12-Nov)', () => {
  it('has the brand, the search box and "New chat" to /new (21-Dec: History is in the user menu)', async () => {
    page()
    expect(topBar().getByText('SS Manufacturing')).toBeInTheDocument()
    expect(topBar().getByText('Intelligence Platform')).toBeInTheDocument()
    expect(topBar().getByRole('combobox', { name: 'Search products, orders and trace ids' }))
      .toHaveAttribute('placeholder', 'Search products, orders, serials, lots...')
    expect(topBar().getByRole('link', { name: 'New chat' })).toHaveAttribute('href', '/new')
    expect(topBar().queryByRole('link', { name: 'History' })).toBeNull()
    fireEvent.click(topBar().getByRole('button', { name: 'User menu' }))
    const history = await topBar().findByRole('link', { name: 'History' })
    expect(history).toHaveAttribute('href', '/history')
    fireEvent.click(history)
    expect(window.location.pathname).toBe('/history')

    fireEvent.click(topBar().getByRole('link', { name: 'New chat' }))
    expect(window.location.pathname).toBe('/new')
  })

  it('"New chat" on the ML Dashboard starts a new Assistant chat (09-Dec: no ML Insights chat any more)', () => {
    renderAt('/ml-dashboard', <Shell me={ASHA} title="ML Dashboard" active="mldashboard" onSignOut={() => {}}><p>Page</p></Shell>)
    expect(menu().getByRole('link', { name: 'ML Dashboard' })).toHaveAttribute('aria-current', 'page')
    expect(document.title).toBe('ML Dashboard · SS Manufacturing')
    expect(menu().queryByRole('link', { name: 'ML Insights' })).not.toBeInTheDocument()
    expect(topBar().getByRole('link', { name: 'New chat' })).toHaveAttribute('href', '/new')
    fireEvent.click(topBar().getByRole('link', { name: 'New chat' }))
    expect(window.location.pathname + window.location.search).toBe('/new')
  })

  it('the round badge opens a small menu with the name, the role and Sign out', async () => {
    const onSignOut = vi.fn()
    page(onSignOut)
    const badge = screen.getByRole('button', { name: 'User menu' })
    expect(badge).toHaveTextContent('AS')
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()

    fireEvent.click(badge)
    const signOut = await screen.findByRole('button', { name: 'Sign out' })
    const box = within(signOut.closest('[data-slot="popover-content"]') as HTMLElement)
    expect(box.getByText('Asha')).toBeInTheDocument()
    expect(box.getByText('User')).toBeInTheDocument()

    fireEvent.click(signOut)
    expect(onSignOut).toHaveBeenCalledTimes(1)
  })

  it('the round badge has the Administration pages for staff only (21-Dec)', async () => {
    const first = page()
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    const mine = (await screen.findByRole('button', { name: 'Sign out' })).closest('[data-slot="popover-content"]') as HTMLElement
    expect(within(mine).queryByRole('group', { name: 'Administration' })).toBeNull()
    first.unmount()

    renderAt('/users', <Shell me={BOSS} title="Users" active="users" onSignOut={() => {}}><p>Page</p></Shell>)
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    const box = (await screen.findByRole('button', { name: 'Sign out' })).closest('[data-slot="popover-content"]') as HTMLElement
    const admin = within(box).getByRole('group', { name: 'Administration' })
    expect(within(admin).getAllByRole('link').map((a) => a.textContent)).toEqual(['Users', 'Documents', 'Data', 'SQL', 'Audit', 'System'])
    fireEvent.click(within(admin).getByRole('link', { name: 'Audit' }))
    expect(window.location.pathname).toBe('/audit')
  })

  it('the dark-mode switch (in the user menu since 21-Dec) switches to the dark look and back, and the choice is kept', async () => {
    page()
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    const moon = await screen.findByRole('button', { name: 'Dark mode' })
    expect(moon).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(moon)
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(window.localStorage.getItem('mi.theme')).toBe('dark')
    const sun = screen.getByRole('button', { name: 'Light mode' })
    expect(sun).toHaveAttribute('aria-pressed', 'true')

    fireEvent.click(sun)
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(screen.getByRole('button', { name: 'Dark mode' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('starts in the dark look when that was chosen before', async () => {
    window.localStorage.setItem('mi.theme', 'dark')
    page()
    fireEvent.click(screen.getByRole('button', { name: 'User menu' }))
    expect(await screen.findByRole('button', { name: 'Light mode' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('Shell: the phone drawer (12-Nov)', () => {
  it('the ☰ button opens the menu, the backdrop, Esc and a new page close it', () => {
    const { container } = page()
    const shell = container.querySelector('.mi-shell')
    const burger = screen.getByRole('button', { name: 'Menu' })
    expect(burger).toHaveAttribute('aria-expanded', 'false')

    fireEvent.click(burger)
    expect(shell).toHaveClass('mi-shell-drawer-open')
    expect(burger).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(container.querySelector('.mi-shell-backdrop')!)
    expect(shell).not.toHaveClass('mi-shell-drawer-open')

    fireEvent.click(burger)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(shell).not.toHaveClass('mi-shell-drawer-open')

    fireEvent.click(burger)
    fireEvent.click(menu().getByRole('link', { name: 'Knowledge graph' }))
    expect(window.location.pathname).toBe('/graph')
    expect(shell).not.toHaveClass('mi-shell-drawer-open')
  })
})
