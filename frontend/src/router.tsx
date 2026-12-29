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
//   /graph?step=customer:14[&step=rfq:RFQ-..&...]  28-Dec: the card in the middle, its connections around it;
//                          several steps (an old address of a chain): the last one; an old ?mode=lifecycle is the same
//                          &only=customer:14[&only=...]: only what is related to those cards (the ones the user came through)
//   /graph?trace=claim:CLM-00683[&dir=backward|forward][&open=<hop>...][&from=..&to=..]  19-Dec: the trace of a record
//                          (where it came from / went), its groups opened and a supplier's / work centre's period;
//                          /graph?trace=[&rank=supplier&measure=nc|claim&from=..&to=..] the trace start page (the ranking)
//   /insights?chat=<id> | ?new=1  09-Dec: the old ML Insights page (its chat is now the Assistant's): goes on to the
//                          Assistant - ?chat=<id> to that chat (/c/<id>), ?new=1 to /new. 18-Dec: /insights alone
//                          (the Manufacturing insights page) is gone: an unknown address
//   /lifecycle[?product=FG00849][&line=<sales order line id> | &so=<number>[&fy=2425]][&order_no=..][&serial=..]
//              [&lot=..][&from=YYYY-MM-DD][&to=YYYY-MM-DD][&stage=<key>]
//                          19-Dec: Product Lifecycle (every user): RFQ -> To Be Costing -> Order -> Procurement ->
//                          Planning -> Production -> Shipment -> Delivery, then Invoice -> Support -> Warranty, of all
//                          products, a product, a customer order (and below it a production order / serial / lot) in a
//                          date range; stage= opens that stage's analysis popup (components/lifecycleData.ts).
//                          23-Dec: with no scope the page opens with ONE pump (portal/lifecycle_pumps.py);
//                          ?scope=all = all products
//   /ml-dashboard          the ML Dashboard: the 5 ML result cards (every user)
//   /analytics[?product=FG00849]  19-Dec: the Analytics & ML Insights page is removed (its cards live on in the Product
//                          Lifecycle's stage popups): an old address goes on to /lifecycle[?product=..] (oldAnalyticsPath)
//   /maintenance[?type=turning|?machine=MC01[&category=power]|?product=FG01484|?run=R0001]  09-Dec: Machine Maintenance
//                          (Predictive Maintenance, every user); 23-Dec: the Machines flow, one page per step - a machine
//                          type (its machines), a machine (its categories), a category (its runs) - a product's runs, or
//                          one run (&category= from a category page: the run page's path shows it)
//   /cost                  09-Dec: the Cost Estimator - CAD cost estimation from a STEP file (every user)
//   /cost/pump/<id>[/full|/parts[/<n>]][/2d|/3d]  23-Dec: a whole pump someone uploaded there - its page with the two
//                          buttons, the full pump, its parts, one part. 28-Dec: the full pump and a part open with the
//                          choice "2D drawing" / "3D model"; /2d and /3d behind them are those pages
//   /cost/prices[?q=..][&group=..]  28-Dec: the Price list, every price the costs use (staff); q = the search and
//                          group = the group it opens with, "material_rate:5" = with this row open
//   /catalog               21-Dec: the Data Catalog - what the office data catalog (OpenMetadata) holds (every user);
//                          ?view=chat = its Chat tab (the page assistant drawn full size in the page)
// 18-Dec: Production, Bill of materials (with its Product journey tab), Supply, Order to sale, Manufacturing insights,
// the Document registry and the old /materials address were removed: their addresses are unknown now.
//   /audit[?page=2&user=..&action=..&from=..&to=..&q=..]       the Audit log (staff)
//   /system                the System page: the connections, the main tables and how it works (staff)
// The old Django addresses (/ask/, /ask/new/, /ask/c/<id>/, /ask/<id>/, /app/...) still open the same screens.
import { type LifecycleScope, parseLifecycle } from './components/lifecycleData'
import { type TraceAddress, parseTraceAddress } from './components/traceData'
import {
  type AnchorHTMLAttributes, type MouseEvent, type ReactNode, createContext, useCallback, useContext, useEffect,
  useMemo, useState,
} from 'react'

/** 28-Dec: how the full pump or a part of it is looked at. */
export type PumpDraw = '2d' | '3d'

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
  // the card in the middle ('customer:14'; an old chain's address has several: the last one); none: the Browse start page. 19-Dec: trace = the trace
  // search (components/traceData.ts) - the steps are not read then
  // only: the cards the user came through (just what is related to them is shown; none: the whole card)
  | { kind: 'graph'; steps?: string[]; only?: string[]; trace?: TraceAddress }
  // 09-Dec: an old ML Insights address (?chat= / ?new=1) - only goes on to the Assistant (oldInsightsPath)
  | { kind: 'insights'; chat: number | null; fresh: boolean }
  | { kind: 'mldashboard' }
  // 19-Dec: an old Analytics & ML Insights address - only goes on to the Product Lifecycle (oldAnalyticsPath)
  | { kind: 'oldAnalytics'; product: string }
  // 09-Dec: Machine Maintenance; 22-Dec: type (a machine type's page) and category (a machine's category page)
  | { kind: 'maintenance'; machine: string; product: string; run: string; type: string; category: string }
  | { kind: 'cost' } // 09-Dec: the Cost Estimator
  | { kind: 'costPrices'; q: string; group: string } // 28-Dec: its Price list (staff)
  | { kind: 'costPump'; id: number; view: 'home' | 'full' | 'parts' | 'part'; seq: number; draw?: PumpDraw } // 23-Dec: a whole pump
  | { kind: 'catalog'; view?: 'chat' } // 21-Dec: the Data Catalog (?view=chat: its Chat tab)
  | { kind: 'catalogLineage'; fqn: string; type: string } // 22-Dec: a lineage full size (/catalog/lineage?fqn=&type=)
  // 19-Dec: Product Lifecycle - the scope (product, customer order, production order / serial / lot, date range) and
  // the stage whose popup is open ('' none)
  | ({ kind: 'lifecycle'; stage: string } & LifecycleScope)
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
  if (rest === '/graph') {
    // 19-Dec: the trace search (?trace=, also empty: its start page with the ranking)
    if (params.has('trace')) return { kind: 'graph', trace: parseTraceAddress(params) }
    // the card in the middle (an old chain's address: several; an old ?mode=lifecycle address: the same - the mode is not read any more)
    const steps = params.getAll('step').map((step) => step.trim()).filter(Boolean)
    const only = params.getAll('only').map((step) => step.trim()).filter(Boolean)
    return steps.length ? { kind: 'graph', steps, ...(only.length ? { only } : {}) } : { kind: 'graph' }
  }
  if (rest === '/insights') {
    // 09-Dec: an old ML Insights chat address goes on to the Assistant; 18-Dec: nothing else is at /insights
    const chat = Number(params.get('chat')) || null
    if (chat !== null || params.get('new') === '1') return { kind: 'insights', chat, fresh: chat === null }
    return { kind: 'notfound' }
  }
  if (rest === '/ml-dashboard') return { kind: 'mldashboard' }
  if (rest === '/analytics') return { kind: 'oldAnalytics', product: (params.get('product') ?? '').trim().toUpperCase() }
  if (rest === '/maintenance') {
    const pick = (name: string) => (params.get(name) ?? '').trim()
    return {
      kind: 'maintenance', machine: pick('machine'), product: pick('product'), run: pick('run'),
      type: pick('type').toLowerCase(), category: pick('category').toLowerCase(),
    }
  }
  if (rest === '/cost') return { kind: 'cost' }
  if (rest === '/cost/prices') return { kind: 'costPrices', q: (params.get('q') ?? '').trim(), group: params.get('group') ?? '' }
  const pump = /^\/cost\/pump\/(\d{1,9})(?:\/(full|parts)(?:\/(\d{1,4}))?(?:\/(2d|3d))?)?$/.exec(rest)
  if (pump && !(pump[2] === 'full' && pump[3]) && !(pump[2] === 'parts' && pump[4] && !pump[3])) {
    const view = pump[3] ? 'part' : (pump[2] as 'full' | 'parts' | undefined) ?? 'home'
    return { kind: 'costPump', id: Number(pump[1]), view, seq: Number(pump[3] ?? 0), ...(pump[4] ? { draw: pump[4] as PumpDraw } : {}) }
  }
  if (rest === '/catalog') return params.get('view') === 'chat' ? { kind: 'catalog', view: 'chat' } : { kind: 'catalog' }
  if (rest === '/catalog/lineage') return { kind: 'catalogLineage', fqn: (params.get('fqn') ?? '').trim(), type: (params.get('type') ?? '').trim() || 'table' }
  if (rest === '/lifecycle') return { kind: 'lifecycle', ...parseLifecycle(params) }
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

/** 23-Dec: a whole pump on the Cost Estimator: its page, 'full', 'parts' or one part; draw = the 2D or 3D page of it. */
export const pumpPath = (id: number, at?: 'full' | 'parts' | number, draw?: PumpDraw) =>
  `/cost/pump/${id}${at == null ? '' : typeof at === 'number' ? `/parts/${at}` : `/${at}`}${draw ? `/${draw}` : ''}`
export const ASK_PATH = '/ask' // the Ask page (the latest chat); "/" is Home
export const chatPath = (id: number) => `/c/${id}`
export const questionPath = (id: number) => `/q/${id}`
/** 09-Dec: the Assistant asks this question once, in a new chat (a card's "Ask about this" on the ML Dashboard, an
 *  old answer's "Ask again here"); the address then drops ?ask=, so a refresh or Back does not ask it again. */
export const askPath = (question: string) => `/new?ask=${encodeURIComponent(question)}`
/** The ML Dashboard: the 5 ML result cards. */
export const ML_DASHBOARD_PATH = '/ml-dashboard'
/** 09-Dec: where an old ML Insights address (/insights?chat=<id> | ?new=1) goes now - the Assistant: that chat or a
 *  new chat. Every chat (also an old ML one) opens on the Assistant. */
export const oldInsightsPath = (route: { chat: number | null; fresh: boolean }) =>
  (route.chat ? chatPath(route.chat) : route.fresh ? '/new' : ASK_PATH)
/** 19-Dec: where an old Analytics & ML Insights address (/analytics[?product=..]) goes now - the Product Lifecycle of
 *  the same product (its stage popups carry the Analytics cards' numbers), so a bookmark does not end on "Not found". */
export const oldAnalyticsPath = (route: { product: string }) =>
  (route.product ? `/lifecycle?product=${encodeURIComponent(route.product)}` : '/lifecycle')

interface Router {
  route: Route
  state: unknown // what navigate() passed along (e.g. History's "Ask again", Machine Maintenance's page it came from)
  navigate: (path: string, options?: { replace?: boolean; state?: unknown; keepScroll?: boolean }) => void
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
  const navigate = useCallback((path: string, options: { replace?: boolean; state?: unknown; keepScroll?: boolean } = {}) => {
    const state = options.state ?? null
    if (options.replace) window.history.replaceState(state, '', path)
    else window.history.pushState(state, '', path)
    setWhere(current())
    if (!options.keepScroll) window.scrollTo?.(0, 0)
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
 *  opens a new tab as usual. `state` (23-Dec) goes along with the new address (navigate's state); `replace` (28-Dec) puts
 *  the new address in the place of this one, so Back does not stop here. */
export function Link({ to, state, replace, onClick, children, ...rest }:
  { to: string; state?: unknown; replace?: boolean; children: ReactNode } & Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href'>) {
  const { navigate } = useRouter()
  function follow(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event)
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return
    event.preventDefault()
    navigate(to, state === undefined && !replace ? undefined : { state, replace })
  }
  return <a href={to} onClick={follow} {...rest}>{children}</a>
}
