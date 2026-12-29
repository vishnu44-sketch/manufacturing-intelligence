// The website: the Login page until the API knows the user, then each page in the shell (dark menu on
// the left, top bar) by its address - Home (at /, the first page), Assistant, History, Knowledge graph, ML Dashboard, and for staff Users, Documents,
// Data, SQL, Audit and System (anyone else gets "no access"). Any 401 from the API brings the Login page back; signing out goes to /login.
// 09-Dec: the ML Insights page is gone - its chat is the Assistant's now (one chat answers data and ML questions);
// an old /insights?chat=<id> (or ?new=1) address goes on to the Assistant. 18-Dec: Product Lifecycle (/lifecycle);
// Production, Bill of materials, Supply, Order to sale, Manufacturing insights and the Document registry are removed
// (their addresses are unknown). 19-Dec: Analytics & ML Insights is removed too - an old /analytics[?product=..]
// address goes on to the Product Lifecycle (/lifecycle[?product=..]).
import { useCallback, useEffect, useState } from 'react'
import { ApiError, api, setUnauthorizedHandler } from './api'
import AskPage from './components/AskPage'
import AuditPage from './components/AuditPage'
import CatalogPage from './components/CatalogPage' // 21-Dec: the Data Catalog (/catalog, every user)
import CatalogLineagePage from './components/CatalogLineagePage' // 22-Dec: a lineage full size (/catalog/lineage)
import CostPumpPage from './components/CostPumpPage' // 23-Dec: a whole pump on the Cost Estimator
import CostPage from './components/CostPage' // 09-Dec: the Cost Estimator (/cost, every user)
import PriceListPage from './components/PriceListPage' // 28-Dec: the Cost Estimator's prices (/cost/prices, staff)
import DataPage from './components/DataPage'
import DocumentsPage from './components/DocumentsPage'
import GraphPage from './components/GraphPage'
import { forgetGraphPage } from './components/graphData'
import HistoryPage from './components/HistoryPage'
import HomePage from './components/HomePage'
import LifecyclePage from './components/LifecyclePage' // 18-Dec: Product Lifecycle (/lifecycle, every user)
import Login from './components/Login'
import MaintenancePage from './components/MaintenancePage' // 09-Dec: Machine Maintenance (/maintenance, every user)
import MlDashboard from './components/MlDashboard'
import Shell, { type MenuItem } from './components/Shell'
import PageHelpWidget from './components/PageHelpWidget' // 18-Dec: the page assistant (robot button, chat panel)
import { PageHelpProvider } from './pageHelp'
import SqlPage from './components/SqlPage'
import SystemPage from './components/SystemPage'
import UsersPage from './components/UsersPage'
import { NoAccess, NotFound } from './components/common'
import { type Route, RouterProvider, oldAnalyticsPath, oldInsightsPath, useRouter } from './router'
import { StaffContext } from './staff'
import type { Me } from './types'

type Auth = { state: 'loading' } | { state: 'out' } | { state: 'in'; me: Me } | { state: 'down'; message: string }

const STAFF_PAGES = new Set<Route['kind']>(['users', 'documents', 'data', 'sql', 'audit', 'system', 'costPrices'])

/** [title, lit menu item] of a page. */
function pageOf(route: Route, me: Me): [string, MenuItem] {
  if (STAFF_PAGES.has(route.kind) && !me.is_staff) return ['No access', '']
  switch (route.kind) {
    case 'home': return ['Home', 'home']
    case 'history': return ['History', 'history']
    case 'graph': return ['Knowledge graph', 'graph']
    case 'mldashboard': return ['ML Dashboard', 'mldashboard']
    case 'maintenance': return ['Machine Maintenance', 'maintenance']
    case 'cost': return ['Cost Estimator', 'cost']
    case 'costPrices': return ['Part prices', 'cost']
    case 'costPump': return ['Cost Estimator', 'cost']
    case 'catalog': return ['Data Catalog', 'catalog'] // 21-Dec
    case 'catalogLineage': return ['Data Catalog', 'catalog'] // 22-Dec
    case 'lifecycle': return ['Product Lifecycle', 'lifecycle'] // 18-Dec
    case 'users': return ['Users', 'users']
    case 'documents': return ['Documents', 'documents']
    case 'data': return ['Data', 'data']
    case 'sql': return ['SQL', 'sql']
    case 'audit': return ['Audit log', 'audit']
    case 'system': return ['System', 'system']
    case 'notfound': return ['Not found', '']
    default: return ['Assistant', 'ask']
  }
}

function Page({ route, me }: { route: Route; me: Me }) {
  if (STAFF_PAGES.has(route.kind) && !me.is_staff) return <NoAccess />
  switch (route.kind) {
    case 'home': return <HomePage me={me} />
    case 'history': return <HistoryPage page={route.page} />
    case 'graph': return <GraphPage />
    case 'insights': return null // on its way to the Assistant
    case 'mldashboard': return <MlDashboard />
    case 'oldAnalytics': return null // on its way to the Product Lifecycle
    case 'maintenance': return <MaintenancePage machine={route.machine} product={route.product} run={route.run} type={route.type} category={route.category} />
    case 'cost': return <CostPage />
    case 'costPrices': return <PriceListPage key={`${route.q}|${route.group}`} q={route.q} start={route.group} />
    case 'costPump': return <CostPumpPage key={route.id} id={route.id} user={me.username} view={route.view} seq={route.seq} draw={route.draw} />
    case 'catalog': return <CatalogPage view={route.view} />
    case 'catalogLineage': return <CatalogLineagePage fqn={route.fqn} type={route.type} />
    case 'lifecycle': {
      const { kind: _kind, ...pick } = route // 19-Dec: the scope, the drill level and the open stage
      return <LifecyclePage {...pick} />
    }
    case 'users': return <UsersPage />
    case 'documents': return <DocumentsPage source={route.source} find={route.find} q={route.q} />
    case 'data': return <DataPage />
    case 'sql': return <SqlPage />
    case 'audit':
      return <AuditPage page={route.page} user={route.user} action={route.action} from={route.from} to={route.to} q={route.q} />
    case 'system': return <SystemPage />
    case 'notfound': return <NotFound />
    default: return <AskPage me={me} />
  }
}

function Site() {
  const { route, navigate } = useRouter()
  const [auth, setAuth] = useState<Auth>({ state: 'loading' })

  const loadMe = useCallback(() => {
    api
      .me()
      .then((me) => setAuth({ state: 'in', me }))
      .catch((error) => {
        if (error instanceof ApiError) setAuth({ state: 'down', message: error.message })
        // an AuthError already switched to the Login page (the 401 handler)
      })
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      forgetGraphPage() // the next person to sign in here must not see this user's graph
      setAuth({ state: 'out' })
    })
    loadMe()
    return () => setUnauthorizedHandler(null)
  }, [loadMe])

  // an old ML Insights address: on to the Assistant, in place of it (Back does not come back here)
  useEffect(() => {
    if (route.kind === 'insights') navigate(oldInsightsPath(route), { replace: true })
    // 19-Dec: an old Analytics & ML Insights address: on to the Product Lifecycle (a bookmark does not 404)
    if (route.kind === 'oldAnalytics') navigate(oldAnalyticsPath(route), { replace: true })
  }, [route, navigate])

  // signed in on /login: on to Home
  useEffect(() => {
    if (auth.state === 'in' && route.kind === 'login') navigate('/', { replace: true })
  }, [auth.state, route.kind, navigate])

  async function signOut() {
    try {
      await api.logout()
    } catch {
      // signed out on this side anyway
    } finally {
      forgetGraphPage()
      setAuth({ state: 'out' })
      navigate('/login')
    }
  }

  if (auth.state === 'loading') {
    return (
      <div className="app-loading">
        <span className="dots"><i /><i /><i /></span> Loading…
      </div>
    )
  }
  if (auth.state === 'down') {
    return (
      <div className="app-loading">
        <div className="errbox">{auth.message}</div>
      </div>
    )
  }
  if (auth.state === 'out') return <Login onSignedIn={loadMe} />
  if (route.kind === 'login') return null // on its way to / (Home)
  const [title, active] = pageOf(route, auth.me)
  // 22-Dec owner: the lineage full size fills the whole screen - no sidebar, top bar, title or page robot
  if (route.kind === 'catalogLineage') {
    return (
      <PageHelpProvider user={auth.me.username}>
        <div className="ui-scope bg-background text-foreground" data-full-screen="">
          <Page route={route} me={auth.me} />
        </div>
      </PageHelpProvider>
    )
  }
  return (
    // Home has no title row (its banner shows the greeting and the clock), nor has the Assistant (16-Nov: the
    // conversation gets the room; the browser tab shows the open chat's title)
    // 18-Dec: the page assistant on every signed-in page but the Assistant's own chat pages; pages publish their
    // context to it (pageHelp.tsx), the conversation lives in the provider while moving between pages
    <PageHelpProvider user={auth.me.username}>
      <StaffContext value={auth.me.is_staff}>
      <Shell me={auth.me} title={title} active={active} onSignOut={signOut} header={route.kind !== 'home' && active !== 'ask'}>
        <Page route={route} me={auth.me} />
      </Shell>
      </StaffContext>
      <PageHelpWidget me={auth.me} title={title} hidden={active === 'ask'} />
    </PageHelpProvider>
  )
}

export default function App() {
  return (
    <RouterProvider>
      <Site />
    </RouterProvider>
  )
}
