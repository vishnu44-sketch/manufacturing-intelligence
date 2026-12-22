// 22-Dec: the extra ECharts parts of the Product Lifecycle page's machine and quality popups: the anomaly / fault points
// (markPoint), the anomaly window (markArea), the normal value and the Pareto 80 % line (markLine), the total in the
// middle of a donut (title) and zooming a long run with the mouse wheel (dataZoom inside). Loaded only with those
// charts (LifecycleInsightChart.tsx), like echartsMaintenance.ts.
import { DataZoomInsideComponent, MarkAreaComponent, MarkLineComponent, MarkPointComponent, TitleComponent } from 'echarts/components'
import { use } from 'echarts/core'

use([MarkPointComponent, MarkLineComponent, MarkAreaComponent, TitleComponent, DataZoomInsideComponent])
