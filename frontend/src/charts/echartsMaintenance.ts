// 09-Dec: the extra ECharts parts of the Machine Maintenance charts: the vertical event / selected-reading lines
// (markLine) and the shaded spans the model flags (markArea). Loaded only with those charts (MaintenanceChart.tsx).
import { MarkAreaComponent, MarkLineComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([MarkLineComponent, MarkAreaComponent])
