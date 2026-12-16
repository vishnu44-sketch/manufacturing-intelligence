// 16-Dec: the Order to sale page (/order-to-sale, every user) - a customer order of a trochoid pump from the order
// line to the sale: read-only, no AI call (orderToSaleApi.ts). The order lines, invoices, credit notes and customers
// are REAL; the handoffs between the 12 roles, the allocations, shipments, returns handling, maintenance work orders,
// the capacity plan and the cost are SIMULATED (the cost then CALIBRATED - an assumption). The tabs:
//   Overview (the KPIs, the 14-step handoff chain with its live gate checks, the roles, the calibration, the notes);
//   Orders (?tab=orders: the list with its filters; &line= / &so=&fy= / &invoice=: one order end to end; &example=1:
//     the example order);
//   Maintenance work orders (?tab=maintenance[&machine=]) and Capacity plan (?tab=capacity[&month=&work_centre=]).
// Every filter is in the address, so Back / Forward and a shared link work. Theme colour names only (light + dark).
import { cn } from '@/lib/utils'
import { Link } from '../router'
import { OTS_TABS, type OtsTab, otsPath } from './orderToSaleData'
import { CapacityTab, MaintenanceTab } from './OrderToSaleOps'
import { OrderView } from './OrderToSaleOrder'
import { OrderList } from './OrderToSaleOrders'
import { OverviewTab } from './OrderToSaleOverview'

export interface OrderToSalePageProps {
  tab?: OtsTab
  product?: string
  customer?: string
  from?: string
  to?: string
  status?: string
  q?: string
  line?: string
  so?: string
  fy?: string
  invoice?: string
  example?: boolean
  machine?: string
  month?: string
  workCentre?: string
}

const TAB_LINK = 'inline-flex h-8 items-center rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap no-underline transition-colors '
  + 'text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

function Tabs({ tab }: { tab: OtsTab }) {
  return (
    <nav aria-label="Order to sale views" className="-mx-1 overflow-x-auto px-1">
      <ul className="m-0 flex w-max list-none flex-wrap gap-1 rounded-xl border border-border bg-card p-1 max-[760px]:flex-nowrap">
        {OTS_TABS.map((t) => (
          <li key={t.value}>
            <Link to={otsPath({ tab: t.value })} aria-current={t.value === tab ? 'page' : undefined} data-tab={t.value}
              className={cn(TAB_LINK, t.value === tab && 'bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground')}>
              {t.name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}

export default function OrderToSalePage({
  tab = 'overview', product = '', customer = '', from = '', to = '', status = '', q = '', line = '', so = '', fy = '',
  invoice = '', example = false, machine = '', month = '', workCentre = '',
}: OrderToSalePageProps) {
  const oneOrder = example || !!(line || so || invoice)
  return (
    <section aria-label="Order to sale" className="ui-scope @container flex min-w-0 flex-col gap-4" data-order-to-sale={tab}>
      <Tabs tab={tab} />
      {tab === 'overview' && <OverviewTab />}
      {tab === 'orders' && (oneOrder
        ? <OrderView pick={{ line, so, fy, invoice }} example={example && !(line || so || invoice)} />
        : <OrderList filter={{ product, customer, from, to, status, q }} />)}
      {tab === 'maintenance' && <MaintenanceTab machine={machine} />}
      {tab === 'capacity' && <CapacityTab month={month} workCentre={workCentre} />}
    </section>
  )
}
