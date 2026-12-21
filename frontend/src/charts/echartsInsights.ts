// 19-Dec: the extra ECharts part of the sales forecast chart of the ML Dashboard: the vertical "Data to" and "Today"
// lines (markLine). Loaded only with that chart (InsightsChart.tsx), like echartsMaintenance.ts.
import { MarkLineComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([MarkLineComponent])
