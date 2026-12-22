// 22-Dec: the extra ECharts part of the RFQ cost estimate popup: the title component (the total in the middle of the
// cost-heads donut). Loaded only with those charts (RfqCostChart.tsx), like echartsLifecycle.ts.
import { TitleComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([TitleComponent])
