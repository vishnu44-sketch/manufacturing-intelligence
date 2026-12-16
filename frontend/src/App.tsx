// The website: the Login page until the API knows the user, then each page in the shell (dark menu on
// the left, top bar) by its address - Home (at /, the first page), Assistant, History, Knowledge graph, ML Dashboard, and for staff Users, Documents,
// Data, SQL, Audit and System (anyone else gets "no access"). Any 401 from the API brings the Login page back; signing out goes to /login.
// 09-Dec: the ML Insights page is gone - its chat is the Assistant's now (one chat answers data and ML questions);
// an old /insights?chat=<id> (or ?new=1) address goes on to the Assistant; 16-Dec: /insights alone is Manufacturing insights.
import { useCallback, useEffect, useState } from 'react'
import { ApiError, api, setUnauthorizedHandler } from './api'
import AskPage from './components/AskPage'
import AuditPage from './components/AuditPage'
import BomPage from './components/BomPage' // 15-Dec: Bill of materials (/bom, every user)
import CostPage from './components/CostPage' // 09-Dec: the Cost Estimator (/cost, every user)
import DataPage from './components/DataPage'
import DocumentsPage from './components/DocumentsPage'
import GraphPage from './components/GraphPage'
import { forgetGraphPage } from './components/graphData'
import HistoryPage from './components/HistoryPage'
import HomePage from './components/HomePage'
import InsightsPage from './components/InsightsPage' // 16-Dec: Manufacturing insights (/insights, every user)
import Login from './components/Login'
import MaintenancePage from './components/MaintenancePage' // 09-Dec: Machine Health (/maintenance, every user)
import { materialsPath } from './components/materialsData'
import ProductionPage from './components/ProductionPage' // 14-Dec: Production (/production, every user), with the Material plan
import RegistryPage from './components/RegistryPage' // 15-Dec: the Document registry (/registry, every user; staff edit)
import MlDashboard from './components/MlDashboard'
import Shell, { type MenuItem } from './components/Shell'
import SqlPage from './components/SqlPage'
import SupplyPage from './components/SupplyPage' // 15-Dec: Supply (/supply, every user)
import OrderToSalePage from './components/OrderToSalePage' // 16-Dec: Order to sale (/order-to-sale, every user)
import SystemPage from './components/SystemPage'
import UsersPage from './components/UsersPage'
import { NoAccess, NotFound } from './components/common'
import { type Route, RouterProvider, oldInsightsPath, useRouter } from './router'
import type { Me } from './types'

type Auth = { state: 'loading' } | { state: 'out' } | { state: 'in'; me: Me } | { state: 'down'; message: string }

const STAFF_PAGES = new Set<Route['kind']>(['users', 'documents', 'data', 'sql', 'audit', 'system'])

/** [title, lit menu item] of a page. */
function pageOf(route: Route, me: Me): [string, MenuItem] {
  if (STAFF_PAGES.has(route.kind) && !me.is_staff) return ['No access', '']
  switch (route.kind) {
    case 'home': return ['Home', 'home']
    case 'history': return ['History', 'history']
    case 'graph': return ['Knowledge graph', 'graph']
    case 'mldashboard': return ['ML Dashboard', 'mldashboard']
    case 'maintenance': return ['Machine Health', 'maintenance']
    case 'cost': return ['Cost Estimator', 'cost']
    case 'production': return ['Production', 'production']
    case 'materials': return ['Production', 'production'] // on its way to the Production page's Material plan tab
    case 'registry': return ['Document registry', 'registry']
    case 'bom': return ['Bill of materials', 'bom']
    case 'supply': return ['Supply', 'supply']
    case 'ordertosale': return ['Order to sale', 'ordertosale']
    case 'mfginsights': return ['Manufacturing insights', 'mfginsights']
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
    case 'maintenance': return <MaintenancePage machine={route.machine} product={route.product} run={route.run} />
    case 'cost': return <CostPage />
    case 'production':
      return (
        <ProductionPage tab={route.tab} product={route.product} level={route.level} from={route.from} to={route.to}
          lot={route.lot} item={route.item} scenario={route.scenario} order={route.order} serial={route.serial}
          status={route.status} q={route.q} />
      )
    case 'registry':
      return <RegistryPage canEdit={me.is_staff} doc={route.doc} q={route.q} type={route.type} status={route.status} link={route.link} />
    case 'bom': return <BomPage product={route.product} date={route.date} qty={route.qty} order={route.order} />
    case 'supply': return <SupplyPage path={route.path} status={route.status} q={route.q} lot={route.lot} osp={route.osp} />
    case 'ordertosale':
      return (
        <OrderToSalePage tab={route.tab} product={route.product} customer={route.customer} from={route.from} to={route.to}
          status={route.status} q={route.q} line={route.line} so={route.so} fy={route.fy} invoice={route.invoice}
          example={route.example} machine={route.machine} month={route.month} workCentre={route.workCentre} />
      )
    case 'mfginsights':
      return (
        <InsightsPage tab={route.tab} product={route.product} from={route.from} to={route.to} order={route.order}
          serial={route.serial} item={route.item} area={route.area} status={route.status} module={route.module} q={route.q} />
      )
    case 'materials': return null // on its way to the Production page's Material plan tab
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
    // 14-Dec: Material planning is the Production page's Material plan tab now
    if (route.kind === 'materials') navigate(materialsPath({ item: route.item, scenario: route.scenario }), { replace: true })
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
  return (
    // Home has no title row (its banner shows the greeting and the clock), nor has the Assistant (16-Nov: the
    // conversation gets the room; the browser tab shows the open chat's title)
    <Shell me={auth.me} title={title} active={active} onSignOut={signOut} header={route.kind !== 'home' && active !== 'ask'}>
      <Page route={route} me={auth.me} />
    </Shell>
  )
}

export default function App() {
  return (
    <RouterProvider>
      <Site />
    </RouterProvider>
  )
}
