// The frame of every page: the top bar (brand, New chat, History, dark mode, the user's badge with Sign out),
// the left menu in groups, which can be made small (icons only) and opened again - the choice is kept in this
// browser - and the page title row on every page but Home (header={false}).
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

describe('Shell: the small menu (04-Nov)', () => {
  it('« makes the menu small, the links keep their names, » opens it again', () => {
    const { container } = page()
    expect(container.querySelector('.mi-shell')).not.toHaveClass('mi-shell-slim')

    fireEvent.click(screen.getByRole('button', { name: 'Make the menu small' }))
    expect(container.querySelector('.mi-shell')).toHaveClass('mi-shell-slim')
    const history = menu().getByRole('link', { name: 'History' })                   // still read out by its name
    expect(history).toHaveAttribute('title', 'History')                             // and shown on hover
    expect(window.localStorage.getItem('mi.menuSlim')).toBe('1')

    fireEvent.click(screen.getByRole('button', { name: 'Open the menu' }))
    expect(container.querySelector('.mi-shell')).not.toHaveClass('mi-shell-slim')
    expect(menu().getByRole('link', { name: 'History' })).not.toHaveAttribute('title')
    expect(window.localStorage.getItem('mi.menuSlim')).toBeNull()
  })

  it('stays small on the next page and after a refresh', () => {
    window.localStorage.setItem('mi.menuSlim', '1')
    const { container } = page()
    expect(container.querySelector('.mi-shell')).toHaveClass('mi-shell-slim')
    expect(screen.getByRole('button', { name: 'Open the menu' })).toHaveAttribute('aria-expanded', 'false')
  })
})

describe('Shell: the menu (05-Nov)', () => {
  it('has Home first (at /) and Assistant at /ask, also in the small menu', () => {
    window.localStorage.setItem('mi.menuSlim', '1')
    renderAt('/', <Shell me={ASHA} title="Home" active="home" onSignOut={() => {}}><p>Page</p></Shell>)
    const links = menu().getAllByRole('link')
    expect(links[0]).toHaveAccessibleName('Home')
    expect(links[0]).toHaveAttribute('href', '/')
    expect(links[0]).toHaveAttribute('aria-current', 'page')
    expect(links[0]).toHaveAttribute('title', 'Home')                       // the name on hover in the small menu
    expect(links[0].querySelector('svg')).not.toBeNull()
    expect(menu().getByRole('link', { name: 'Assistant' })).toHaveAttribute('href', '/ask')
    expect(document.title).toBe('Home · SS Manufacturing')
  })

  it('is in groups: Home, Intelligence, Tools - and Administration for staff only (12-Nov)', () => {
    const names = (group: string) => within(menu().getByRole('group', { name: group })).getAllByRole('link').map((a) => a.textContent)
    const first = page()
    expect(menu().getAllByRole('group').map((g) => g.querySelector('p')?.textContent)).toEqual(['Home', 'Intelligence', 'Tools'])
    expect(names('Home')).toEqual(['Home', 'Assistant'])
    expect(names('Intelligence')).toEqual(['Knowledge graph', 'ML Dashboard', 'Machine Health', 'Production', 'Bill of materials', 'Supply', 'Order to sale', 'Manufacturing insights', 'Cost Estimator', 'Document registry'])   // 18-Nov: ML Dashboard; 09-Dec: no ML Insights, Machine Health; 14-Dec: Production; 15-Dec: Bill of materials, Supply, Cost Estimator, Document registry; 16-Dec: Order to sale, Manufacturing insights
    expect(menu().getByRole('link', { name: 'Machine Health' })).toHaveAttribute('href', '/maintenance')   // 09-Dec
    expect(menu().getByRole('link', { name: 'ML Dashboard' })).toHaveAttribute('href', '/ml-dashboard')
    expect(menu().getByRole('link', { name: 'Production' })).toHaveAttribute('href', '/production')   // 14-Dec
    expect(menu().getByRole('link', { name: 'Document registry' })).toHaveAttribute('href', '/registry')   // 15-Dec
    expect(menu().getByRole('link', { name: 'Bill of materials' })).toHaveAttribute('href', '/bom')   // 15-Dec
    expect(menu().getByRole('link', { name: 'Supply' })).toHaveAttribute('href', '/supply')   // 15-Dec
    expect(menu().getByRole('link', { name: 'Order to sale' })).toHaveAttribute('href', '/order-to-sale')   // 16-Dec
    expect(menu().getByRole('link', { name: 'Manufacturing insights' })).toHaveAttribute('href', '/insights?tab=metrics')   // 16-Dec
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
  it('has the brand, "New chat" to /new and "History" to /history', () => {
    page()
    expect(topBar().getByText('SS Manufacturing')).toBeInTheDocument()
    expect(topBar().getByText('Intelligence Platform')).toBeInTheDocument()
    expect(topBar().getByRole('link', { name: 'New chat' })).toHaveAttribute('href', '/new')
    expect(topBar().getByRole('link', { name: 'History' })).toHaveAttribute('href', '/history')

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

  it('the moon button switches to the dark look and back, and the choice is kept', () => {
    page()
    const moon = screen.getByRole('button', { name: 'Dark mode' })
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

  it('starts in the dark look when that was chosen before', () => {
    window.localStorage.setItem('mi.theme', 'dark')
    page()
    expect(screen.getByRole('button', { name: 'Light mode' })).toHaveAttribute('aria-pressed', 'true')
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
