// The website's own addresses (no router library). Django serves the same index.html at every one of
// them, and the app shows the screen:
//   /            Home (the first page after signing in)       /history[?page=2]   History
//   /ask         the latest chat (or the new-chat screen)
//   /new[?q=..]  the empty new-chat screen (box filled)      /users              Users (staff)
//   /new?ask=..  09-Dec: a new chat that asks that question once (a card of the ML Dashboard)
//   /c/<id>      one chat                                     /documents[?...]    Documents (staff)
//   /q/<id>      one saved answer with its rows              /data               Data (staff)
//   /login       the sign-in page
//   /graph       the Knowledge graph (every user)            /sql                SQL (staff)
//   /insights?chat=<id> | ?new=1  09-Dec: the old ML Insights page (its chat is now the Assistant's): goes on to the
//                          Assistant - ?chat=<id> to that chat (/c/<id>), ?new=1 to /new
//   /insights[?tab=metrics|cost|make-or-buy|assumptions][&product=..&from=..&to=..][&order=..|&serial=..][&item=..]
//              [&area=..&status=..&module=..&q=..]  16-Dec: Manufacturing insights (every user): the thread metrics
//                          with their formulas, the cost by element, make or buy and the assumptions register
//   /ml-dashboard          the ML Dashboard: the 5 ML result cards (every user)
//   /maintenance[?machine=MC01|?product=FG01484|?run=R0001]  09-Dec: Machine Health (Predictive Maintenance, every user):
//                          the machines and products, a machine's / product's runs, or one run
//   /cost                  09-Dec: the Cost Estimator - CAD cost estimation from a STEP file (every user)
//   /production[?tab=material|yield|time|quality|cost|trace|materials][&product=FG00849&level=machined&from=..&to=..]
//              [&lot=FL-TP-0001][&item=RM-0001&scenario=low|high]  14-Dec: Production (every user): the production
//                          digital thread of the pilot - the analytics tabs, Traceability (?lot=) and the Material plan
//              [&order=PO-TP-0001][&serial=SN-TP-0001-001][&status=held&q=..]  15-Dec: the Orders tab (one order's BOM)
//                          and the Serials tab (the pumps, one pump with its release check and trace)
//   /registry[?doc=12][&q=..&type=drawing&status=approved&kind=item]  15-Dec: the Document registry (every user reads,
//                          staff add, approve and link) - not /documents (the PDFs the chat reads)
//   /bom[?product=FG00849][&date=2026-12-15][&qty=10][&order=PO-TP-0001]  15-Dec: Bill of materials (every user): one
//                          product's synthetic BOM - the three counts, the stage views, revisions and checks
//   /supply[?path=buy|outside_process|direct][&status=open|closed][&q=..][&lot=LOT-..|&osp=OSP-..]  15-Dec: Supply (every
//                          user): the supply paths, vendor-held stock, invoices, orders and one lot's / order's chain
//   /order-to-sale[?tab=orders|maintenance|capacity][&product=..&customer=..&from=..&to=..&status=..&q=..]
//              [&line=11|&so=1&fy=2425|&invoice=INV/2|&example=1][&machine=MC01][&month=2024-05&work_centre=ASSY-FIN]
//                          16-Dec: Order to sale (every user): the handoff chain, the orders, one order end to end,
//                          the maintenance work orders and the capacity plan
//   /materials[?item=RM-0001][&scenario=low|high]  10-Dec: Material planning - 14-Dec: now the Production page's Material
//                          plan tab (/production?tab=materials ...): the old address goes on there
//   /audit[?page=2&user=..&action=..&from=..&to=..&q=..]       the Audit log (staff)
//   /system                the System page: the connections, the main tables and how it works (staff)
// The old Django addresses (/ask/, /ask/new/, /ask/c/<id>/, /ask/<id>/, /app/...) still open the same screens.
import { type ProductionTab, tabOf } from './components/productionData'
import { type OtsTab, otsTabOf } from './components/orderToSaleData'
import { type InsightsTab, insightsTabOf } from './components/insightsData'
import {
  type AnchorHTMLAttributes, type MouseEvent, type ReactNode, createContext, useCallback, useContext, useEffect,
  useMemo, useState,
} from 'react'

export type Route =
  | { kind: 'home' }
  | { kind: 'latest' }
  // q: ?q=, text for the box; ask: ?ask= (09-Dec), a question to ask at once in a new chat ('' none)
  | { kind: 'new'; q: string; ask: string }
  | { kind: 'chat'; id: number }
  | { kind: 'question'; id: number }
  | { kind: 'history'; page: number }
  | { kind: 'documents'; source: string; find: string; q: string }
  | { kind: 'users' }
  | { kind: 'data' }
  | { kind: 'sql' }
  | { kind: 'graph' }
  // 09-Dec: an old ML Insights address (?chat= / ?new=1) - only goes on to the Assistant (oldInsightsPath)
  | { kind: 'insights'; chat: number | null; fresh: boolean }
  // 16-Dec: Manufacturing insights - the tab and the filters of each tab
  | {
    kind: 'mfginsights'; tab: InsightsTab; product: string; from: string; to: string; order: string; serial: string
    item: string; area: string; status: string; module: string; q: string
  }
  | { kind: 'mldashboard' }
  | { kind: 'maintenance'; machine: string; product: string; run: string } // 09-Dec: Machine Health
  | { kind: 'cost' } // 09-Dec: the Cost Estimator
  // 10-Dec: Material planning - 14-Dec: an old address, it goes on to the Production page's Material plan tab
  | { kind: 'materials'; item: string; scenario: 'expected' | 'low' | 'high' }
  // 14-Dec: Production - the tab, the filters of the analytics tabs, the lot traced, the material plan's component
  | {
    kind: 'production'; tab: ProductionTab; product: string; level: string; from: string; to: string; lot: string
    item: string; scenario: 'expected' | 'low' | 'high'; order: string; serial: string; status: string; q: string
  }
  // 15-Dec: the Document registry - the document open (its id, 0 = none) and the list's filters
  | { kind: 'registry'; doc: number; q: string; type: string; status: string; link: string }
  // 15-Dec: Bill of materials - the product (or order), the date and the quantity it is worked out for
  | { kind: 'bom'; product: string; date: string; qty: string; order: string }
  // 15-Dec: Supply - the orders list's filters and the lot / outside-processing order open
  | { kind: 'supply'; path: string; status: string; q: string; lot: string; osp: string }
  // 16-Dec: Order to sale - the tab, the orders list's filters, the order open (line / so+fy / invoice / the example),
  // the maintenance machine and the capacity month and work centre
  | {
    kind: 'ordertosale'; tab: OtsTab; product: string; customer: string; from: string; to: string; status: string; q: string
    line: string; so: string; fy: string; invoice: string; example: boolean; machine: string; month: string; workCentre: string
  }
  | { kind: 'audit'; page: number; user: string; action: string; from: string; to: string; q: string }
  | { kind: 'system' }
  | { kind: 'login' }
  | { kind: 'notfound' }

export function parseRoute(pathname: string, search = ''): Route {
  const params = new URLSearchParams(search)
  let rest = pathname.replace(/^\/app(?=\/|$)/, '') // the old /app/ addresses of the first React version
  rest = rest.replace(/\/+$/, '') || '/'
  if (rest === '/') return { kind: 'home' }
  if (rest === '/ask') return { kind: 'latest' }
  if (rest === '/new' || rest === '/ask/new') {
    return { kind: 'new', q: params.get('q') ?? '', ask: (params.get('ask') ?? '').trim() }
  }
  const chat = rest.match(/^(?:\/ask)?\/c\/(\d+)$/)
  if (chat) return { kind: 'chat', id: Number(chat[1]) }
  const saved = rest.match(/^(?:\/q|\/ask)\/(\d+)$/)
  if (saved) return { kind: 'question', id: Number(saved[1]) }
  if (rest === '/history') return { kind: 'history', page: Math.max(1, Number(params.get('page')) || 1) }
  if (rest === '/documents') {
    return { kind: 'documents', source: params.get('source') ?? '', find: params.get('find') ?? '', q: params.get('q') ?? '' }
  }
  if (rest === '/users') return { kind: 'users' }
  if (rest === '/data') return { kind: 'data' }
  if (rest === '/sql') return { kind: 'sql' }
  if (rest === '/graph') return { kind: 'graph' }
  if (rest === '/insights') {
    // 09-Dec: an old ML Insights chat address goes on to the Assistant; 16-Dec: else Manufacturing insights
    const chat = Number(params.get('chat')) || null
    if (chat !== null || params.get('new') === '1') return { kind: 'insights', chat, fresh: chat === null }
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return {
      kind: 'mfginsights', tab: insightsTabOf(params.get('tab')), product: pick('product').toUpperCase(), from: pick('from'),
      to: pick('to'), order: pick('order').toUpperCase(), serial: pick('serial').toUpperCase(), item: pick('item').toUpperCase(),
      area: pick('area'), status: pick('status'), module: pick('module'), q: pick('q'),
    }
  }
  if (rest === '/ml-dashboard') return { kind: 'mldashboard' }
  if (rest === '/maintenance') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return { kind: 'maintenance', machine: pick('machine'), product: pick('product'), run: pick('run') }
  }
  if (rest === '/cost') return { kind: 'cost' }
  if (rest === '/production') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    const scenario = pick('scenario').toLowerCase()
    return {
      kind: 'production', tab: tabOf(params.get('tab')), product: pick('product').toUpperCase(), level: pick('level').toLowerCase(),
      from: pick('from'), to: pick('to'), lot: pick('lot').toUpperCase(), item: pick('item'),
      scenario: scenario === 'low' || scenario === 'high' ? scenario : 'expected',
      order: pick('order').toUpperCase(), serial: pick('serial').toUpperCase(), status: pick('status').toLowerCase(), q: pick('q'),
    }
  }
  if (rest === '/registry') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return { kind: 'registry', doc: Math.max(0, Math.floor(Number(pick('doc')))) || 0, q: pick('q'), type: pick('type'), status: pick('status'), link: pick('kind') }
  }
  if (rest === '/bom') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return { kind: 'bom', product: pick('product').toUpperCase(), date: pick('date'), qty: pick('qty'), order: pick('order').toUpperCase() }
  }
  if (rest === '/supply') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return {
      kind: 'supply', path: pick('path').toLowerCase(), status: pick('status').toLowerCase(), q: pick('q').toUpperCase(),
      lot: pick('lot').toUpperCase(), osp: pick('osp').toUpperCase(),
    }
  }
  if (rest === '/order-to-sale') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return {
      kind: 'ordertosale', tab: otsTabOf(params.get('tab')), product: pick('product').toUpperCase(), customer: pick('customer'),
      from: pick('from'), to: pick('to'), status: pick('status').toLowerCase(), q: pick('q'), line: pick('line'), so: pick('so'),
      fy: pick('fy'), invoice: pick('invoice'), example: pick('example') === '1', machine: pick('machine').toUpperCase(),
      month: pick('month'), workCentre: pick('work_centre').toUpperCase(),
    }
  }
  if (rest === '/materials') {
    const scenario = (params.get('scenario') ?? '').trim().toLowerCase()
    return { kind: 'materials', item: (params.get('item') ?? '').trim(), scenario: scenario === 'low' || scenario === 'high' ? scenario : 'expected' }
  }
  if (rest === '/audit') {
    return {
      kind: 'audit', page: Math.max(1, Number(params.get('page')) || 1), user: params.get('user') ?? '',
      action: params.get('action') ?? '', from: params.get('from') ?? '', to: params.get('to') ?? '', q: params.get('q') ?? '',
    }
  }
  if (rest === '/system') return { kind: 'system' }
  if (rest === '/login') return { kind: 'login' }
  return { kind: 'notfound' }
}

export const ASK_PATH = '/ask' // the Ask page (the latest chat); "/" is Home
export const chatPath = (id: number) => `/c/${id}`
export const questionPath = (id: number) => `/q/${id}`
/** 09-Dec: the Assistant asks this question once, in a new chat (a card's "Ask about this" on the ML Dashboard, an
 *  old answer's "Ask again here"); the address then drops ?ask=, so a refresh or Back does not ask it again. */
export const askPath = (question: string) => `/new?ask=${encodeURIComponent(question)}`
/** The ML Dashboard: the 5 ML result cards. */
export const ML_DASHBOARD_PATH = '/ml-dashboard'
/** 09-Dec: where an old ML Insights address (/insights?chat=<id> | ?new=1) goes now - the Assistant: that chat or a
 *  new chat. Every chat (also an old ML one) opens on the Assistant. 16-Dec: /insights alone is Manufacturing insights. */
export const oldInsightsPath = (route: { chat: number | null; fresh: boolean }) =>
  (route.chat ? chatPath(route.chat) : route.fresh ? '/new' : ASK_PATH)

interface Router {
  route: Route
  state: unknown // what navigate() passed along (e.g. History's "Ask again")
  navigate: (path: string, options?: { replace?: boolean; state?: unknown }) => void
}

const RouterContext = createContext<Router | null>(null)

function current() {
  return { route: parseRoute(window.location.pathname, window.location.search), state: window.history.state as unknown }
}

/** Holds the address for the whole app: navigate() changes it without a page load, Back / Forward too. */
export function RouterProvider({ children }: { children: ReactNode }) {
  const [where, setWhere] = useState(current)
  useEffect(() => {
    const back = () => setWhere(current())
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])
  const navigate = useCallback((path: string, options: { replace?: boolean; state?: unknown } = {}) => {
    const state = options.state ?? null
    if (options.replace) window.history.replaceState(state, '', path)
    else window.history.pushState(state, '', path)
    setWhere(current())
    window.scrollTo?.(0, 0)
  }, [])
  const value = useMemo(() => ({ ...where, navigate }), [where, navigate])
  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>
}

export function useRouter(): Router {
  const router = useContext(RouterContext)
  if (!router) throw new Error('useRouter needs a RouterProvider around the app')
  return router
}

/** A link inside the app: a plain click changes the screen without a page load; Ctrl / middle click
 *  opens a new tab as usual. */
export function Link({ to, onClick, children, ...rest }:
  { to: string; children: ReactNode } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
  const { navigate } = useRouter()
  function follow(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event)
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return
    event.preventDefault()
    navigate(to)
  }
  return <a href={to} onClick={follow} {...rest}>{children}</a>
}
