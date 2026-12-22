// 22-Dec: replies of /api/lifecycle/v2/machines and /api/lifecycle/v2/quality for the tests of the Product Lifecycle
// page's machine and quality popups (shapes of portal/lifecycle_machines.py and portal/lifecycle_quality.py).
import type { MachinesReply, QualityReply } from '../lifecycleInsightTypes'
import type { LifecycleKpi } from '../lifecycleTypes'

const LABELS = { real: 'Real', simulated: 'Simulated', estimated: 'Estimated', predicted: 'Predicted', missing: 'Missing' }

const kpi = (key: string, label: string, value: number | null, text: string, basis: LifecycleKpi['basis'], sub: string | null = null): LifecycleKpi => ({
  key, label, value, unit: 'count', basis: value == null ? 'missing' : basis, text, sub, target: null,
  missing: value == null ? { reason: 'No record.', fields: [] } : null,
})

const MACHINE_CARDS: MachinesReply['machines'] = [
  { machine_id: 'MC01', machine_name: 'CNC Lathe L-01', machine_type: 'CNC lathe', status: 'act', status_text: 'Power Failure flagged in the newest runs',
    runs: 23, run_hours: 184, flagged_runs: 12, alarms: 8, open_alarms: 1, health_score: 92.6,
    likely_failure: { failure_type: 'Power Failure', readings: 26, avg_probability_pct: 97.3, max_probability_pct: 100, source: 'Random Forest', basis: 'predicted' } },
  { machine_id: 'MC03', machine_name: 'Machining Centre VMC-03', machine_type: 'Vertical machining centre', status: 'watch', status_text: 'Unusual readings',
    runs: 30, run_hours: 240, flagged_runs: 0, alarms: 9, open_alarms: 2, health_score: 95.1, likely_failure: null },
]
const BASE = { ready: true, error: null, basis_labels: LABELS, period: { from: null, to: null }, as_of: '2026-10-19',
  machines: MACHINE_CARDS, readings: [], missing: null, source: { tables: ['sim_machines'], as_of: '2026-10-19' },
  notes: ['The fault class (Random Forest) and the anomaly (Isolation Forest) are predictions - an anomaly is a reason to inspect, not a confirmed failure.'] }

export const MACHINES_ALL: MachinesReply = {
  ...BASE, level: 'all', title: 'All machines',
  kpis: [kpi('machines', 'Machines', 4, '4', 'simulated'), kpi('running', 'Machines running in the period', 4, '4', 'simulated'),
    kpi('at_risk', 'At risk', 2, '2', 'predicted', 'MC01, MC03'), kpi('anomalies', 'Anomalies (alarms) in the period', 36, '36', 'predicted'),
    kpi('likely_failure', 'Most likely failure: Power Failure', 100, '100 %', 'predicted'), kpi('health', 'Plant health score', 92.2, '92.2 %', 'predicted')],
  charts: [
    { type: 'bars', key: 'health', title: 'Health score per machine', unit: 'pct', basis: 'predicted', categories: ['MC01', 'MC03'], keys: ['MC01', 'MC03'],
      series: [{ name: 'Health score', basis: 'predicted', values: [92.6, 95.1] }], horizontal: false, stacked: false, drill: 'machine' },
    { type: 'donut', key: 'failures', title: 'What may fail: readings per fault type', unit: 'count', basis: 'predicted', drill: null,
      parts: [{ label: 'Power Failure', value: 26, basis: 'predicted', key: 'Power Failure' }, { label: 'Tool Wear Failure', value: 80, basis: 'predicted', key: 'Tool Wear Failure' }] },
  ],
  runs: [], alarms: [], events: [], failures: [], focus: null, orders: null, up: null,
  through: [{ label: 'Open Machine Health', href: '/maintenance', page: 'maintenance', record_id: null },
    { label: 'Old page', href: '/production?x=1', page: 'production', record_id: null }],
}

const ALARM = { alarm_id: 'A-R0099-4719', run_id: 'R0099', machine_id: 'MC01', start_time: '2026-05-05T08:20:00', end_time: '2026-05-05T09:50:00',
  readings: 10, top_input_label: 'Temperature gap', deviation_pct: 40, max_anomaly_score: 0.6079, named_fault: 'No Failure', status: 'Unknown problem', review: null }

export const MACHINES_MC01: MachinesReply = {
  ...BASE, level: 'machine', title: 'MC01 CNC Lathe L-01',
  kpis: [kpi('health', 'Health score', 92.6, '92.6 %', 'predicted'), kpi('run_hours', 'Run hours', 184, '184 h', 'simulated')],
  charts: [
    { type: 'readings', key: 'runs', title: 'Run by run: highest fault probability and anomaly score', unit: 'pct', basis: 'predicted',
      times: ['2026-04-01T06:00', '2026-05-05T06:00'], keys: ['R0090', 'R0099'], drill: 'run', window: null, normal: null,
      series: [{ name: 'Highest fault probability', basis: 'predicted', values: [12, 2], unit: 'pct', axis: 0 },
        { name: 'Highest anomaly score', basis: 'predicted', values: [0.5, 0.61], unit: 'count', axis: 1 }],
      markers: [{ index: 1, label: '1 anomaly', level: 'alarm' }] },
  ],
  runs: [{ run_id: 'R0099', machine_id: 'MC01', product_code: 'FG00542', run_start: '2026-05-05T06:00:00', run_end: '2026-05-05T14:00:00',
    readings: 48, flagged_readings: 0, max_fault_probability: 0.0197, unusual_readings: 10, alarms: 1 }],
  alarms: [ALARM], events: [],
  failures: [{ failure_type: 'Power Failure', readings: 26, avg_probability_pct: 97.3, max_probability_pct: 100, source: 'Random Forest', basis: 'predicted' }],
  focus: null,
  orders: { work_centre: { code: 'CNC-MC01', name: 'CNC turning' }, missing: null,
    items: [{ order_no: 'PO-TP-0313-RT', item_code: 'MC-TPRT-RM0001', order_level: 'Machined component', status: 'Closed',
      run_start: '2024-11-13T14:33:00', input_qty: 58, good_qty: 44, scrap_qty: 14, downtime_min: 0, params: { order_no: 'PO-TP-0313-RT', stage: 'production' } }] },
  up: { label: 'All machines', params: {} },
  through: [{ label: 'Open MC01 in Machine Health', href: '/maintenance?machine=MC01', page: 'maintenance', record_id: 'MC01' },
    { label: 'Trace work centre CNC-MC01 in the Knowledge graph', href: '/graph?trace=work_centre%3ACNC-MC01', page: 'graph', record_id: 'CNC-MC01' }],
}

export const MACHINES_ALARM: MachinesReply = {
  ...BASE, level: 'alarm', title: 'Anomaly A-R0099-4719 on MC01',
  kpis: [kpi('score', 'Anomaly score', 0.6079, '0.608', 'predicted'), kpi('review', 'Review', null, 'Not reviewed yet', 'predicted')],
  charts: [
    { type: 'readings', key: 'sensors', title: 'Machine readings while running', unit: 'count', basis: 'simulated',
      times: ['08:10', '08:20', '08:30', '08:40'], keys: [], drill: null, window: { from: 1, to: 2 }, normal: 10,
      series: [{ name: 'Temperature gap (K)', basis: 'simulated', values: [10.1, 13.9, 14.2, 10.3], unit: 'count', axis: 0 }],
      markers: [{ index: 1, label: 'Anomaly', level: 'alarm' }, { index: 2, label: 'Anomaly', level: 'alarm' }] },
  ],
  runs: [MACHINES_MC01.runs![0]], alarms: [ALARM],
  events: [{ event_id: 121, event_time: '2026-05-05T09:03:00', event_type: 'Fault flagged', outcome: 'Operator alarm: spindle running hot' }],
  failures: [{ failure_type: 'Unknown problem', readings: 10, avg_probability_pct: null, max_probability_pct: null, source: 'Isolation Forest', basis: 'predicted' }],
  focus: ALARM, orders: null,
  up: { label: 'Run R0099', params: { machine: 'MC01', run: 'R0099' } },
  through: [{ label: 'Open run R0099 in Machine Health', href: '/maintenance?run=R0099', page: 'maintenance', record_id: 'R0099' }],
}

const Q = { ready: true, error: null, basis_labels: LABELS, available: true, related: false, notes: [], missing: null, items_note: null,
  detail: [], lifecycle: [], through: [], up: null, source: { tables: ['sim_nonconformances'], as_of: '2026-10-31' },
  across: [{ stage: 'invoice' as const, title: 'Invoice', text: 'Real credit notes per month', available: true, related: true }] }

export const QUALITY_PRODUCTION: QualityReply = {
  ...Q, stage: 'production', title: 'Production quality', subtitle: 'In-process inspection and nonconformances', level: 'stage', code: null, record: null,
  kpis: [kpi('first_pass', 'First-pass acceptance', 98.4, '98.4 %', 'simulated'), kpi('ncs', 'Nonconformances', 64215, '64,215', 'simulated'),
    kpi('ppm', 'NC units PPM', 44094, '44,094', 'simulated'), kpi('top_defect', 'Top defect: TRN-01', 8482, '8,482', 'simulated', 'Oversize bore')],
  charts: [
    { type: 'pareto', key: 'codes', title: 'Pareto of defect codes (nonconformances)', unit: 'count', basis: 'simulated',
      categories: ['TRN-01', 'DIM-09'], values: [8482, 5000], cumulative: [62.9, 100], keys: ['TRN-01', 'DIM-09'], drill: 'code' },
    { type: 'bars', key: 'wc', title: 'Nonconformances by work centre', unit: 'count', basis: 'simulated', categories: ['CNC-MC02'], keys: ['CNC-MC02'],
      series: [{ name: 'Nonconformances', basis: 'simulated', values: [452] }], horizontal: true, stacked: false, drill: 'through_wc' },
  ],
  items_title: 'Defect codes',
  items: [{ key: 'TRN-01', label: 'TRN-01 Oversize bore', sub: '10,425 units', value: 8482, unit: 'count', text: '8,482', basis: 'simulated', level: 'code' }],
  through: [{ label: 'Trace work centre CNC-MC02 in the Knowledge graph', href: '/graph?trace=work_centre%3ACNC-MC02', page: 'graph', record_id: 'work_centre:CNC-MC02' }],
}

export const QUALITY_CODE: QualityReply = {
  ...QUALITY_PRODUCTION, level: 'code', code: 'TRN-01',
  kpis: [kpi('ncs', 'Nonconformances TRN-01', 8482, '8,482', 'simulated')], charts: [],
  items_title: 'Nonconformances TRN-01 (newest first)',
  items: [{ key: 'NC-43438', label: 'NC-43438 PO-GC-4354-SH', sub: 'Scrap, Open', value: 1, unit: 'count', text: '1', basis: 'simulated', level: 'record' }],
  up: { label: 'Production quality', code: null, record: null }, through: [],
}

export const QUALITY_RECORD: QualityReply = {
  ...QUALITY_PRODUCTION, level: 'record', code: 'TRN-01', record: 'NC-43438',
  kpis: [kpi('qty', 'Units affected', 1, '1', 'simulated')], charts: [], items: [], items_title: '',
  detail: [{ label: 'Defect', value: 'TRN-01 - Oversize bore' }, { label: 'Detected', value: '2026-09-02T10:15:00' }],
  up: { label: 'TRN-01', code: 'TRN-01', record: null },
  lifecycle: [{ label: 'Order PO-GC-4354 in Production', params: { order_no: 'PO-GC-4354', stage: 'production' } }],
  through: [{ label: 'Trace nc NC-43438 in the Knowledge graph', href: '/graph?trace=nc%3ANC-43438', page: 'graph', record_id: 'nc:NC-43438' }],
}

export const QUALITY_INVOICE: QualityReply = {
  ...Q, stage: 'invoice', title: 'Invoice quality', subtitle: 'Real credit notes per month', level: 'stage', related: true,
  kpis: [kpi('cn_lines', 'Credit-note lines', 242, '242', 'real')],
  charts: [{ type: 'bars', key: 'trend', title: 'Credit notes per month (net taxable value)', unit: 'inr', basis: 'real', categories: ['2026-09'], keys: ['2026-09'],
    series: [{ name: 'Credit notes', basis: 'real', values: [26000] }], horizontal: false, stacked: false, drill: null }],
  items: [], items_note: 'No inspection records at this stage; this is the related data. Missing: return reason code.',
  notes: ['Credit notes are real; their reasons are generic, so they are a returns measure, not a defect count.'],
}

export const QUALITY_UNAVAILABLE: QualityReply = {
  ...Q, stage: 'warranty', title: 'Warranty quality', subtitle: 'Warranty claims by failure mode', level: 'stage', available: false,
  kpis: [kpi('warranty', 'Warranty claims by failure mode', null, 'No verified data', 'missing')], charts: [], items: [],
  missing: { reason: 'No warranty claim in this scope.', fields: [] },
}
