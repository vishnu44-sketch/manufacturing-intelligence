// The frame of every page: a top bar across the window (the "MI" mark and the product name on the left, the search box
// in the middle; on the right "New chat" (a new Assistant chat) and the user's round badge, which opens a small menu with
// the name, the role, the dark-mode switch, History, the Administration pages for staff and "Sign out"), and under it
// the light menu on the left, in groups: Home (Home, Assistant),
// Intelligence (Product Lifecycle, Knowledge graph, ML Dashboard, Machine Maintenance, Cost Estimator, Data Catalog), Tools (History) and - for staff only - Administration (Users,
// Documents, Data, SQL, Audit, System). The page it is on is a filled pill. The browser tab shows "<page> · SS Manufacturing".
// Above the page is a row with its title (a page can go without it: header={false}, as Home and the Assistant do).
// The « button under the menu makes it small (icons only, the name on hover) on every page; » opens it again. The
// choice is kept in this browser (localStorage). On a phone the menu is a drawer, opened by the ☰ button in the top bar.
// 21-Dec (ideas borrowed from a dashboard template, in our own blue look): the menu STARTS as the thin icon rail (68 px)
// on tablet / desktop until the person opens it (then that choice is kept: mi.menuSlim '0' open, '1' rail); in the rail
// every icon shows its name in a small tooltip next to it on hover AND on keyboard focus (the link's aria-label is the
// name), the groups are thin lines, the page it is on is the filled blue pill. The top bar has the global search
// (GlobalSearch.tsx: products, orders, trace ids; Ctrl+K or "/"), and History and the dark-mode switch moved into the
// user's menu (the badge).
// Colours are the names of src/tailwind.css (light and dark); the layout is in shell.css.
// 09-Dec: no "ML Insights" in the menu - its chat is the Assistant's now (one chat for data and ML questions), so
// "New chat" is a new Assistant chat on every page, the ML Dashboard too.
// 18-Dec: the client-facing menu - Product Lifecycle first; Production, Bill of materials, Supply, Order to sale,
// Manufacturing insights and the Document registry are removed (pages and all). 19-Dec: Analytics & ML Insights too
// (its cards live on in the Product Lifecycle's stage popups).
import {
  Calculator, ChevronsLeft, ChevronsRight, Clock, Database, FileText, HeartPulse, History, House, LayoutDashboard, LibraryBig, LogOut, type LucideIcon, Menu,
  MessageSquareText, Moon, Network, Plus, Server, ShieldCheck, SquareTerminal, Sun, Users, Workflow,
} from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import GlobalSearch from './GlobalSearch'
import { cn } from '@/lib/utils'
import { useTheme } from '@/lib/theme'
import { Link, ML_DASHBOARD_PATH, useRouter } from '../router'
import type { Me } from '../types'
import { APP_NAME, APP_SUBTITLE, FOOTER_TEXT, tabTitle } from '../lib/brand'
import BrandMark from './BrandMark'
import PageGuide from './PageGuide' // 24-Dec: a page's one sentence and its "How to use" button
import { Popover, PopoverContent, PopoverTrigger } from './ui/popover'
import './shell.css'

export type MenuItem = 'home' | 'ask' | 'history' | 'graph' | 'mldashboard' | 'users' | 'documents' | 'data' | 'sql' | 'audit' | 'system' | 'cost' | 'maintenance' | 'lifecycle' | 'catalog' | ''

/** A time as the clock shows it, in India time: "Friday, 06 November 2026 · 10:56 AM IST". */
export function istText(at: Date): string {
  const parts: Record<string, string> = {}
  new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata', weekday: 'long', day: '2-digit', month: 'long', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: true,
  }).formatToParts(at).forEach((p) => { parts[p.type] = p.value })
  return `${parts.weekday}, ${parts.day} ${parts.month} ${parts.year} · ${parts.hour}:${parts.minute} ${(parts.dayPeriod || '').toUpperCase()} IST`
}

/** The time now, changing exactly when the minute changes (the clock in the Home banner). */
export function useMinute(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    let every: number | undefined
    const first = window.setTimeout(() => {
      setNow(new Date())
      every = window.setInterval(() => setNow(new Date()), 60000)
    }, 60000 - (Date.now() % 60000))
    return () => { window.clearTimeout(first); window.clearInterval(every) }
  }, [])
  return now
}

interface Entry { to: string; item: MenuItem; name: string; icon: LucideIcon }
interface Group { name: string; staffOnly?: boolean; entries: Entry[] }

/** The left menu, group by group. */
const MENU: Group[] = [
  { name: 'Home', entries: [
    { to: '/', item: 'home', name: 'Home', icon: House },
    { to: '/ask', item: 'ask', name: 'Assistant', icon: MessageSquareText },
  ] },
  { name: 'Intelligence', entries: [
    // 18-Dec: the client-facing entry first - one product / sales order from RFQ to delivery
    { to: '/lifecycle', item: 'lifecycle', name: 'Product Lifecycle', icon: Workflow },
    { to: '/graph', item: 'graph', name: 'Knowledge graph', icon: Network },
    { to: ML_DASHBOARD_PATH, item: 'mldashboard', name: 'ML Dashboard', icon: LayoutDashboard },
    // 09-Dec: Machine Maintenance (Predictive Maintenance), every user
    { to: '/maintenance', item: 'maintenance', name: 'Machine Maintenance', icon: HeartPulse },
    // 09-Dec: the Cost Estimator (CAD cost estimation from a STEP file), every user; under Intelligence since 15-Dec
    { to: '/cost', item: 'cost', name: 'Cost Estimator', icon: Calculator },
    // 21-Dec: the Data Catalog (the office data catalog's tables, quality rules and lineage), every user
    { to: '/catalog', item: 'catalog', name: 'Data Catalog', icon: LibraryBig },
  ] },
  { name: 'Tools', entries: [
    { to: '/history', item: 'history', name: 'History', icon: History },
  ] },
  { name: 'Administration', staffOnly: true, entries: [
    { to: '/users', item: 'users', name: 'Users', icon: Users },
    { to: '/documents', item: 'documents', name: 'Documents', icon: FileText },
    { to: '/data', item: 'data', name: 'Data', icon: Database },
    { to: '/sql', item: 'sql', name: 'SQL', icon: SquareTerminal },
    { to: '/audit', item: 'audit', name: 'Audit', icon: ShieldCheck },
    { to: '/system', item: 'system', name: 'System', icon: Server },
  ] },
]

const SLIM_KEY = 'mi.menuSlim'
const EXPAND = 'Expand the menu'
const COLLAPSE = 'Collapse to icons'
/** The Administration pages (staff), also in the user's menu. */
const ADMIN = MENU.find((group) => group.staffOnly)?.entries ?? []

/** Is the menu the thin icon rail? 21-Dec: the rail unless the person opened the menu in this browser ('0'); no
 *  storage: the rail. (On a phone the menu is always the full drawer - shell.css.) */
export function readSlim(): boolean {
  try {
    return window.localStorage.getItem(SLIM_KEY) !== '0'
  } catch {
    return true
  }
}

/** True on a tablet / desktop, where the rail is shown (no matchMedia, as in the tests: true). */
function railShown(): boolean {
  return typeof window.matchMedia !== 'function' || window.matchMedia('(min-width: 768px)').matches
}

/** Where the rail's tooltip shows: its text and the middle of the right edge of the icon it names. */
interface Tip { name: string; top: number; left: number }

// a button or link of the top bar: text with an icon, a soft tint under the mouse
const TOP_ITEM = 'inline-flex h-9 flex-none items-center justify-center gap-1.5 rounded-full px-3 text-[13.5px] font-medium transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'
// a row of the user's menu
const USER_ROW = 'flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-[13.5px] font-medium transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'
// a round icon button of the top bar
const TOP_ICON = 'inline-flex size-9 flex-none items-center justify-center rounded-full transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

function MenuLink({ entry, active, onTip }:
  { entry: Entry; active: MenuItem; onTip: (name: string, el: HTMLElement | null) => void }) {
  const on = entry.item === active
  const Icon = entry.icon
  const show = (event: { currentTarget: HTMLElement }) => onTip(entry.name, event.currentTarget)
  const hide = () => onTip('', null)
  return (
    // the colour is on the row: the link takes it over (shell.css), so the site's link colour does not show
    <li className={on ? 'text-primary-foreground' : 'text-sidebar-foreground'}>
      <Link to={entry.to} aria-current={on ? 'page' : undefined} aria-label={entry.name} data-menu-item={entry.item}
        onPointerEnter={show} onPointerLeave={hide} onFocus={show} onBlur={hide}
        className={cn(
          'mi-shell-link flex h-10 items-center gap-3 rounded-full px-3.5 text-[13.5px] transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
          on ? 'bg-primary font-semibold' : 'font-medium hover:bg-sidebar-accent')}>
        <Icon size={17} strokeWidth={1.8} className="flex-none" />
        <span className="mi-shell-text truncate">{entry.name}</span>
      </Link>
    </li>
  )
}

export default function Shell({ me, title, active, onSignOut, header = true, children }:
  { me: Me; title: string; active: MenuItem; onSignOut: () => void; header?: boolean; children: ReactNode }) {
  useEffect(() => {
    document.title = tabTitle(title)
  }, [title])

  const [slim, setSlim] = useState(readSlim)
  const [tip, setTip] = useState<Tip | null>(null)
  const toggleMenu = () => {
    const next = !slim
    setSlim(next)
    setTip(null)
    try {
      window.localStorage.setItem(SLIM_KEY, next ? '1' : '0')
    } catch {
      // storage blocked: this way until the page is loaded again
    }
  }
  // the rail's tooltip: only in the rail (not in the open menu, not in the phone drawer); '' / null hides it
  const onTip = (name: string, el: HTMLElement | null) => {
    if (!name || !el || !slim || !railShown()) {
      setTip(null)
      return
    }
    const box = el.getBoundingClientRect()
    setTip({ name, top: box.top + box.height / 2, left: box.right + 10 })
  }

  // the phone drawer: closed again on every new page and by the Esc key
  const [drawer, setDrawer] = useState(false)
  const [userMenu, setUserMenu] = useState(false)
  const { route } = useRouter()
  useEffect(() => { setDrawer(false); setUserMenu(false); setTip(null) }, [route])
  useEffect(() => {
    if (!drawer) return
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setDrawer(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [drawer])

  const [theme, toggleTheme] = useTheme()
  const dark = theme === 'dark'
  const themeName = dark ? 'Light mode' : 'Dark mode' // what a press switches to

  return (
    <div className={cn('mi-shell ui-scope bg-background text-foreground', slim && 'mi-shell-slim', drawer && 'mi-shell-drawer-open')}>
      <header className="mi-shell-top flex items-center gap-2 border-b border-border bg-card px-3 text-foreground sm:px-5">
        <button type="button" className={cn(TOP_ICON, 'mi-shell-burger')} aria-label="Menu" aria-expanded={drawer}
          aria-controls="mi-shell-menu" onClick={() => setDrawer(!drawer)}>
          <Menu size={19} strokeWidth={1.8} />
        </button>
        <Link to="/" className="mi-shell-link flex min-w-0 items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
          <BrandMark size={36} />
          <span className="mi-shell-brand flex min-w-0 flex-col leading-tight">
            <span className="truncate text-[16px] font-extrabold tracking-[.01em]">{APP_NAME}</span>
            <span className="text-[10px] font-semibold uppercase tracking-[.14em] text-muted-foreground">{APP_SUBTITLE}</span>
          </span>
        </Link>

        {/* 21-Dec: the global search (products, orders, trace ids) - the rest of the bar's width, up to 560 px */}
        <div className="mx-auto flex min-w-0 flex-1 justify-center px-1 sm:px-4">
          <div className="flex w-full max-w-[560px] min-w-0"><GlobalSearch /></div>
        </div>

        <div className="flex flex-none items-center gap-1">
          {/* "New chat": a new Assistant chat (09-Dec: on every page - the ML questions are asked there too) */}
          <Link to="/new" className={cn(TOP_ITEM, 'mi-shell-link')}>
            <Plus size={17} strokeWidth={2} className="flex-none" />
            <span className="mi-shell-label">New chat</span>
          </Link>
          {/* the user's round badge: the name, the role, the dark mode, History, Administration (staff), Sign out */}
          <Popover open={userMenu} onOpenChange={setUserMenu}>
            <PopoverTrigger asChild>
              <button type="button" aria-label="User menu" title={me.name}
                className="ml-1 inline-flex size-9 flex-none items-center justify-center rounded-full bg-primary text-[12.5px] font-bold text-primary-foreground ring-2 ring-primary/20 transition-shadow hover:ring-primary/40 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
                {me.username.slice(0, 2).toUpperCase()}
              </button>
            </PopoverTrigger>
            <PopoverContent align="end" sideOffset={8} portal={false} className="w-60 p-2">
              <div className="flex items-center gap-2.5 px-2.5 pt-1.5 pb-2">
                <span aria-hidden="true" className="inline-flex size-9 flex-none items-center justify-center rounded-full bg-primary-soft text-[12.5px] font-bold text-primary">
                  {me.username.slice(0, 2).toUpperCase()}
                </span>
                <div className="min-w-0">
                  <div className="truncate text-[13.5px] font-semibold">{me.name}</div>
                  <div className="text-[12px] text-muted-foreground">{me.is_staff ? 'Admin' : 'User'}</div>
                </div>
              </div>
              <div className="flex flex-col gap-0.5 border-t border-border pt-1.5">
                <button type="button" className={USER_ROW} aria-label={themeName} aria-pressed={dark} onClick={toggleTheme}>
                  {dark ? <Sun size={16} strokeWidth={1.8} className="flex-none" /> : <Moon size={16} strokeWidth={1.8} className="flex-none" />}
                  {themeName}
                </button>
                <Link to="/history" className={cn(USER_ROW, 'mi-shell-link')} onClick={() => setUserMenu(false)}>
                  <Clock size={16} strokeWidth={1.8} className="flex-none" />
                  History
                </Link>
              </div>
              {me.is_staff && (
                <div className="mt-1.5 flex flex-col gap-0.5 border-t border-border pt-1.5" role="group" aria-label="Administration">
                  <p className="m-0 px-2.5 pb-0.5 text-[10.5px] font-semibold tracking-[.08em] text-muted-foreground uppercase">Administration</p>
                  {ADMIN.map((entry) => (
                    <Link key={entry.item} to={entry.to} className={cn(USER_ROW, 'mi-shell-link')} onClick={() => setUserMenu(false)}>
                      <entry.icon size={16} strokeWidth={1.8} className="flex-none" />
                      {entry.name}
                    </Link>
                  ))}
                </div>
              )}
              <div className="mt-1.5 border-t border-border pt-1.5">
                <button type="button" onClick={onSignOut} className={USER_ROW}>
                  <LogOut size={16} strokeWidth={1.8} className="flex-none" />
                  Sign out
                </button>
              </div>
            </PopoverContent>
          </Popover>
        </div>
      </header>

      <div className="mi-shell-body">
        {/* behind the open phone drawer: a tap on it closes the drawer */}
        {drawer && <div className="mi-shell-backdrop" onClick={() => setDrawer(false)} />}
        <aside id="mi-shell-menu" onScroll={() => setTip(null)}
          className="mi-shell-menu gap-4 border-r border-border bg-sidebar px-3 pt-4 pb-3 text-sidebar-foreground">
          <nav aria-label="Main menu" className="flex flex-col gap-4">
            {MENU.filter((group) => !group.staffOnly || me.is_staff).map((group) => (
              <div key={group.name} role="group" aria-labelledby={`mi-shell-group-${group.name}`} className="mi-shell-group border-border">
                <p id={`mi-shell-group-${group.name}`}
                  className="mi-shell-group-name m-0 px-3.5 pb-1.5 text-[11px] font-semibold uppercase tracking-[.1em] text-sidebar-muted">
                  {group.name}
                </p>
                <ul className="m-0 flex list-none flex-col gap-1 p-0">
                  {group.entries.map((entry) => <MenuLink key={entry.item} entry={entry} active={active} onTip={onTip} />)}
                </ul>
              </div>
            ))}
          </nav>
          <button type="button" onClick={toggleMenu} aria-expanded={!slim} aria-controls="mi-shell-menu"
            aria-label={slim ? EXPAND : COLLAPSE}
            onPointerEnter={(event) => onTip(EXPAND, event.currentTarget)} onPointerLeave={() => onTip('', null)}
            onFocus={(event) => onTip(EXPAND, event.currentTarget)} onBlur={() => onTip('', null)}
            className="mi-shell-slim-toggle mt-auto ml-auto inline-flex size-9 flex-none items-center justify-center rounded-full text-sidebar-muted transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
            {slim ? <ChevronsRight size={17} strokeWidth={1.8} /> : <ChevronsLeft size={17} strokeWidth={1.8} />}
          </button>
        </aside>
        {/* the rail's tooltip: fixed, so the menu's own scrolling never cuts it off; only for the eye (the link's
            aria-label already says the name) */}
        {tip && (
          <div role="tooltip" data-shell-tip="" style={{ top: tip.top, left: tip.left }}
            className="mi-shell-tip pointer-events-none fixed z-50 -translate-y-1/2 rounded-md bg-foreground px-2.5 py-1 text-[12.5px] font-medium whitespace-nowrap text-background shadow-[0_8px_20px_-10px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)]">
            {tip.name}
          </div>
        )}

        <div className="mi-shell-main">
          {/* the page title (Home has none: its banner has the greeting and the clock; the Assistant has none either) */}
          {header && (
            <div className="mi-shell-title flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <h1 className="m-0 text-[20px] leading-tight font-semibold text-foreground">{title}</h1>
              <PageGuide />
            </div>
          )}
          <div className="content">{children}</div>
          <footer className="app-foot">
            <span>© {new Date().getFullYear()} {FOOTER_TEXT}</span>
          </footer>
        </div>
      </div>
    </div>
  )
}
