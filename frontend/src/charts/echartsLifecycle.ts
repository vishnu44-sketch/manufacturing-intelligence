// 19-Dec: the extra ECharts part of the Product Lifecycle popup: the Sankey of the production flow (raw-material lot ->
// issue -> operation -> assembly -> test -> serial, scrap and rework branching off). Loaded only with that chart
// (LifecycleChart.tsx), like echartsMaintenance.ts.
import { SankeyChart } from 'echarts/charts'
import { use } from 'echarts/core'

use([SankeyChart])
