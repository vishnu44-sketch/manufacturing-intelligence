// 16-Dec: the Manufacturing insights page (/insights?tab=.., every user) - read-only numbers of the synthetic production
// digital thread, no AI call (insightsApi.ts). The tabs:
//   Metrics (?tab=metrics[&product=&from=&to=]): the dashboard metrics by section, each with how it is worked out;
//     the top delays and top cost overruns;
//   Cost (?tab=cost[&product=|&order=|&serial=]): planned against actual cost by element, the calibration and the
//     REAL freight beside it, the three-way match and the material usage;
//   Make or buy (?tab=make-or-buy[&product=&item=]): in house against an ASSUMED buy option per machined part;
//   Assumptions (?tab=assumptions[&area=&status=&module=&q=]): the register of the project assumptions.
// Every tab shows the synthetic notice and handles loading, a failure and "not generated yet". Every filter is in the
// address, so Back / Forward and a shared link work. Theme colour names only (light + dark).
// An old ML Insights address (/insights?chat=<id> or ?new=1) still goes on to the Assistant (router.tsx).
import { cn } from '@/lib/utils'
import { Link } from '../router'
import { AssumptionsTab } from './InsightsAssumptions'
import { CostTab } from './InsightsCost'
import { INSIGHTS_TABS, type InsightsTab, insightsPath } from './insightsData'
import { MakeOrBuyTab } from './InsightsMakeOrBuy'
import { MetricsTab } from './InsightsMetrics'

export interface InsightsPageProps {
  tab?: InsightsTab
  product?: string
  from?: string
  to?: string
  order?: string
  serial?: string
  item?: string
  area?: string
  status?: string
  module?: string
  q?: string
}

const TAB_LINK = 'inline-flex h-8 items-center rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap no-underline transition-colors '
  + 'text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

function Tabs({ tab }: { tab: InsightsTab }) {
  return (
    <nav aria-label="Manufacturing insights views" className="-mx-1 overflow-x-auto px-1">
      <ul className="m-0 flex w-max list-none flex-wrap gap-1 rounded-xl border border-border bg-card p-1 max-[760px]:flex-nowrap">
        {INSIGHTS_TABS.map((t) => (
          <li key={t.value}>
            <Link to={insightsPath({ tab: t.value })} aria-current={t.value === tab ? 'page' : undefined} data-tab={t.value}
              className={cn(TAB_LINK, t.value === tab && 'bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground')}>
              {t.name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}

export default function InsightsPage({
  tab = 'metrics', product = '', from = '', to = '', order = '', serial = '', item = '', area = '', status = '', module = '', q = '',
}: InsightsPageProps) {
  return (
    <section aria-label="Manufacturing insights" className="ui-scope @container flex min-w-0 flex-col gap-4" data-insights={tab}>
      <Tabs tab={tab} />
      {tab === 'metrics' && <MetricsTab filter={{ product, from, to }} />}
      {tab === 'cost' && <CostTab pick={{ product, order, serial }} />}
      {tab === 'make-or-buy' && <MakeOrBuyTab pick={{ product, item }} />}
      {tab === 'assumptions' && <AssumptionsTab filter={{ area, status, module, q }} />}
    </section>
  )
}
