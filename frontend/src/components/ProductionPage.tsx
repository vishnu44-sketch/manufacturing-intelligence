// 14-Dec: the Production page (/production, every user) - the production digital thread of the trochoid pumps (77 with
// real receipts): read-only, no AI call (productionApi.ts). From top to bottom:
//   the tabs - Overview, Material variance, Yield & scrap, Production time, Quality, Cost variance, Traceability and
//     Material plan (the material planning that had its own page until 14-Dec: /materials now opens this tab);
//   the "Simulated production records (demo)" banner on every tab of the records (the material plan has its own note
//     on the synthetic BOM); the real-data check inside Material variance is marked REAL;
//   the filters (product, level, from - to) on the six analytics tabs: they go into the address (?product= &level=
//     &from= &to=), so Back / Forward and a shared link work, and the server checks them (a 400 says what is wrong);
//   the tab itself (ProductionViews.tsx, ProductionTrace.tsx, MaterialsPage.tsx).
// 15-Dec: the Orders tab (?tab=orders&order=PO-..: one order's frozen BOM against its issues) and the Serials tab
//   (?tab=serials[&product= &order= &status= &q=]: the pumps; &serial=SN-..: one pump) - ProductionOrders.tsx,
//   ProductionSerials.tsx.
// Tailwind + shadcn/ui in the theme's colour names only, so the page follows the light and the dark theme.
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import type { MaterialScenario } from '../materialsTypes'
import { type ProductionQuery, productionApi } from '../productionApi'
import type { ProductionChoices } from '../productionTypes'
import { Link, useRouter } from '../router'
import { LABEL, SELECT } from './costShared'
import MaterialsPage from './MaterialsPage'
import { LEVELS, type ProductionTab, TABS, hasFilters, productionPath, queryOf } from './productionData'
import { OrdersTab } from './ProductionOrders'
import { SimulatedBanner } from './productionParts'
import { SerialsTab } from './ProductionSerials'
import { TraceTab } from './ProductionTrace'
import { CostTab, MaterialTab, OverviewTab, QualityTab, TimeTab, YieldTab } from './ProductionViews'

export interface ProductionPageProps {
  tab?: ProductionTab
  product?: string
  level?: string
  from?: string
  to?: string
  lot?: string
  item?: string
  scenario?: MaterialScenario
  order?: string
  serial?: string
  status?: string
  q?: string
}

const TAB_LINK = 'inline-flex h-8 items-center rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap no-underline transition-colors '
  + 'text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

function Tabs({ tab, filters }: { tab: ProductionTab; filters: ProductionQuery }) {
  return (
    <nav aria-label="Production views" className="-mx-1 overflow-x-auto px-1">
      <ul className="m-0 flex w-max list-none flex-wrap gap-1 rounded-xl border border-border bg-card p-1 max-[760px]:flex-nowrap">
        {TABS.map((t) => (
          <li key={t.value}>
            <Link to={productionPath(t.filtered ? { tab: t.value, ...filters } : { tab: t.value })}
              aria-current={t.value === tab ? 'page' : undefined} data-tab={t.value}
              className={cn(TAB_LINK, t.value === tab && 'bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground')}>
              {t.name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}

function FilterBar({ tab, filters, choices }: { tab: ProductionTab; filters: ProductionQuery; choices: ProductionChoices | null }) {
  const { navigate } = useRouter()
  const go = (change: Partial<ProductionQuery>) => navigate(productionPath({ tab, ...filters, ...change }), { replace: true })
  const products = choices?.products ?? []
  const known = !filters.product || products.some((p) => p.product_code === filters.product)
  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Filters" onSubmit={(e) => e.preventDefault()}>
      <label className={cn(LABEL, 'w-[260px] max-[520px]:w-full')}>
        Product
        <select className={SELECT} value={filters.product ?? ''} onChange={(e) => go({ product: e.target.value })}>
          <option value="">All trochoid pumps</option>
          {!known && <option value={filters.product}>{filters.product}</option>}
          {products.map((p) => (
            <option key={p.product_code} value={p.product_code}>{p.product_code} - {p.description}</option>
          ))}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[200px] max-[520px]:w-full')}>
        Level
        <select className={SELECT} value={filters.level ?? ''} onChange={(e) => go({ level: e.target.value })}>
          <option value="">All levels</option>
          {LEVELS.map((l) => <option key={l.value} value={l.value}>{l.name}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[160px]')}>
        From
        <Input type="date" className="h-9" value={filters.from ?? ''} min={choices?.date_from ?? undefined} max={choices?.date_to ?? undefined}
          onChange={(e) => go({ from: e.target.value })} />
      </label>
      <label className={cn(LABEL, 'w-[160px]')}>
        To
        <Input type="date" className="h-9" value={filters.to ?? ''} min={choices?.date_from ?? undefined} max={choices?.date_to ?? undefined}
          onChange={(e) => go({ to: e.target.value })} />
      </label>
      {hasFilters(filters) && (
        <Button type="button" variant="ghost" size="sm" onClick={() => navigate(productionPath({ tab }), { replace: true })}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

export default function ProductionPage({
  tab = 'overview', product = '', level = '', from = '', to = '', lot = '', item = '', scenario = 'expected',
  order = '', serial = '', status = '', q = '',
}: ProductionPageProps) {
  const filters = queryOf({ product, level, from, to })
  const [choices, setChoices] = useState<ProductionChoices | null>(null)
  const filtered = TABS.find((t) => t.value === tab)?.filtered ?? false
  const needChoices = ((filtered && tab !== 'overview') || (tab === 'serials' && !serial)) && !choices

  // the filter choices (products, dates) on a tab other than the overview: the overview's reply, read once
  useEffect(() => {
    if (!needChoices) return
    let gone = false
    productionApi.overview()
      .then((r) => { if (!gone && r.choices) setChoices(r.choices) })
      .catch(() => {}) // the filters still work without the product list (the address keeps the product)
    return () => { gone = true }
  }, [needChoices])
  return (
    <section aria-label="Production" className="ui-scope @container flex min-w-0 flex-col gap-4" data-production={tab}>
      <Tabs tab={tab} filters={filters} />
      {tab === 'materials' ? <MaterialsPage item={item} scenario={scenario} /> : (
        <>
          <SimulatedBanner />
          {filtered && <FilterBar tab={tab} filters={filters} choices={choices} />}
          {tab === 'overview' && <OverviewTab filters={filters} onChoices={setChoices} />}
          {tab === 'material' && <MaterialTab filters={filters} />}
          {tab === 'yield' && <YieldTab filters={filters} />}
          {tab === 'time' && <TimeTab filters={filters} />}
          {tab === 'quality' && <QualityTab filters={filters} />}
          {tab === 'cost' && <CostTab filters={filters} />}
          {tab === 'orders' && <OrdersTab order={order} />}
          {tab === 'serials' && <SerialsTab serial={serial} filter={{ product, order, status, q }} choices={choices} />}
          {tab === 'trace' && <TraceTab lot={lot} />}
        </>
      )}
    </section>
  )
}

