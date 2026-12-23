// 19-Dec: replies of the Product Lifecycle v2 endpoints (/api/lifecycle/v2/overview | stage | drill) and of the picker's
// search (/api/lifecycle/search) in the shape of the backend contract (lifecycle_v2), written by hand for the tests
// (made-up customers; numbers like FG00849's). The bases are mixed on purpose: real orders and invoices, simulated
// plant records, estimated costs, ML predictions and one truly missing stage value.
import type {
  LifecycleBasis, LifecycleKpi, LifecycleNode, LifecycleOverview, LifecycleScopeReply, LifecycleSearch, LifecycleSource,
  LifecycleStageKey, LifecycleStageReply,
} from '../lifecycleTypes'

const kpi = (key: string, label: string, value: number | null, unit: string, basis: LifecycleBasis, text: string,
  extra: Partial<LifecycleKpi> = {}): LifecycleKpi =>
  ({ key, label, value, unit, basis, text, sub: null, target: null, missing: null, ...extra })

const trend = (basis: LifecycleBasis, values: number[]) => ({
  kind: 'trend' as const, basis, unit: 'pct', points: values.map((value, i) => ({ period: `2026-${String(i + 1).padStart(2, '0')}`, value })),
})

function node(key: LifecycleStageKey, title: string, status: LifecycleNode['status'], k: LifecycleKpi, extra: Partial<LifecycleNode> = {}): LifecycleNode {
  return {
    key, title, group: ['invoice', 'support', 'warranty'].includes(key) ? 'post_sale' : 'main', status,
    availability: k.basis === 'real' ? 'real' : k.basis === 'missing' ? 'missing' : 'simulated',
    status_text: `${title} status`, kpi: k, visual: null, alert: null, bases: [k.basis], ...extra,
  }
}

export const NODES: LifecycleNode[] = [
  node('rfq', 'RFQ', 'act', kpi('win_rate', 'Win rate', 32.5, 'pct', 'simulated', '32.5 %', { target: 40 }),
    { visual: trend('simulated', [35, 34, 33, 31, 32.5]), alert: { level: 'act', text: 'Win rate under 40 %', rule: 'win rate < 40 % on >= 3 decided lines', basis: 'simulated',
      value: 32.5, unit: 'pct', short: 'Win rate, target 40 %' }, status_text: '11 RFQ lines open' }),
  node('costing', 'To Be Costing', 'ok', kpi('quoted_margin', 'Quoted margin', 18.2, 'pct', 'estimated', '18.2 %'), { visual: trend('estimated', [17, 18, 18.2]) }),
  node('order', 'Order', 'watch', kpi('invoiced_share', 'Invoiced share', 91.4, 'pct', 'real', '91.4 %'),
    { visual: { kind: 'progress', basis: 'real', unit: 'qty', done: 914, total: 1000, label: '914 of 1,000 units invoiced' },
      alert: { level: 'watch', text: '4 open lines past their promised date', rule: 'open lines past promised date >= 3', basis: 'real',
        value: 4, unit: 'count', short: 'Open lines past promised date' } }),
  node('procurement', 'Procurement', 'act', kpi('accepted_share', 'Accepted share', 97.1, 'pct', 'simulated', '97.1 %'),
    { visual: { kind: 'progress', basis: 'simulated', unit: 'inr', done: 971, total: 1000, label: 'Accepted of received' },
      alert: { level: 'act', text: '2 items overdue to order', rule: 'order-by date passed in the material plan', basis: 'predicted',
        value: 2, unit: 'count', short: 'Components short, order date passed' } }),
  node('planning', 'Planning', 'watch', kpi('on_plan', 'Finished by plan date', 81, 'pct', 'simulated', '81 %'),
    { visual: { kind: 'variance', basis: 'simulated', unit: 'hours', actual: 520, plan: 480, label: 'Load vs capacity' } }),
  node('production', 'Production', 'watch', kpi('fpy', 'First-pass yield', 96.2, 'pct', 'simulated', '96.2 %', { target: 97 }),
    { visual: trend('simulated', [97.4, 97.1, 96.8, 96.2]) }),
  node('shipment', 'Shipment', 'ok', kpi('dispatched_share', 'Dispatched of released', 88, 'pct', 'simulated', '88 %'),
    { visual: { kind: 'progress', basis: 'simulated', unit: 'count', done: 88, total: 100, label: '88 of 100 units' } }),
  node('delivery', 'Delivery', 'watch', kpi('on_time', 'On time (simulated)', 93.5, 'pct', 'simulated', '93.5 %'), { visual: trend('simulated', [96, 95, 93.5]) }),
  node('invoice', 'Invoice', 'ok', kpi('net_sales', 'Net sales', 34000000, 'inr', 'real', 'INR 3.4 Cr'), { visual: trend('real', [2, 3, 2.5, 3.4]) }),
  node('support', 'Support', 'ok', kpi('open_tickets', 'Open tickets', 7, 'count', 'simulated', '7')),
  // truly missing: the server text says "0" - the page must still say "No verified data"
  node('warranty', 'Warranty', 'no_data', kpi('accepted_claims', 'Verified claims', null, 'count', 'missing', '0',
    { missing: { reason: 'Warranty claims are not connected.', fields: ['claim records', 'failure category', 'affected serial'] } }), { status_text: 'Not connected' }),
]

export const SOURCE: LifecycleSource = {
  tables: ['fact_sales_order_lines', 'fact_invoice_lines', 'sim_production_orders'],
  as_of: '2026-12-18', refreshed: { sales: '2026-12-18', plant_records: '2026-12-17', ml: '2026-12-18T06:00:00' },
}

const SCOPE_ALL: LifecycleScopeReply = {
  level: 'all', title: 'All products', product: null, order: null, order_no: null, serial: null, lot: null, from: null, to: null, params: {},
}

const SCOPE_PRODUCT: LifecycleScopeReply = {
  ...SCOPE_ALL, level: 'product', title: 'FG00849 Trochoid pump PR-123-2C 7.5kW',
  product: { code: 'FG00849', description: 'Trochoid pump PR-123-2C 7.5kW', category: 'Trochoid pumps' }, params: { product: 'FG00849' },
}

export const OVERVIEW_ALL: LifecycleOverview = {
  ready: true, error: null, scope: SCOPE_ALL, as_of: '2026-12-18',
  basis_labels: { real: 'Real', simulated: 'Simulated', estimated: 'Estimated', predicted: 'Predicted', missing: 'Missing' },
  stages: NODES,
  summary: {
    have: [
      { key: 'orders', label: 'Customer order lines', value: 1240, unit: 'count', text: '1,240', basis: 'real', stage: 'order' },
      { key: 'invoiced', label: 'Net sales', value: 34000000, unit: 'inr', text: 'INR 3.4 Cr', basis: 'real', stage: 'invoice' },
      { key: 'serials', label: 'Finished serials', value: 812, unit: 'count', text: '812', basis: 'simulated', stage: 'production' },
      { key: 'delivered', label: 'Verified deliveries', value: null, unit: 'count', text: 'Not connected', basis: 'missing', stage: 'delivery' },
    ],
    happening: {
      kind: 'shortage', stage: 'procurement', headline: 'PP-MOT-0075 motor is short for 3 production orders',
      text: '3 of 12 planned orders wait for 18 motors; order-by date passed 6 days ago.', basis: 'predicted', severity: 'act',
      impact: { value: 1850000, unit: 'inr', text: 'INR 18.5 L' }, evidence: [], record_ids: ['item:PP-MOT-0075'],
    },
    next: [
      { rank: 2, stage: 'production', text: 'Check the scrap at the winding work centre', why: 'Scrap 2.6 % over the 2 % target', basis: 'simulated',
        impact: { value: 420000, unit: 'inr', text: 'INR 4.2 L' }, evidence: [], record_ids: [], drill: null },
      { rank: 1, stage: 'procurement', text: 'Order 18 motors PP-MOT-0075 now', why: 'The order-by date passed; 3 orders wait', basis: 'predicted',
        impact: { value: 1850000, unit: 'inr', text: 'INR 18.5 L' }, evidence: [], record_ids: ['item:PP-MOT-0075'],
        drill: { label: 'FG00849', sub: null, level: 'product', params: { product: 'FG00849', stage: 'procurement' }, kpi: null, record_id: 'item:PP-MOT-0075' } },
      { rank: 3, stage: 'order', text: 'Call the customers of 4 late order lines', why: '4 open lines past their promised date', basis: 'real',
        impact: { value: 260000, unit: 'inr', text: 'INR 2.6 L' }, evidence: [], record_ids: ['so_line:382'], drill: null },
    ],
  },
  source: SOURCE, timing_ms: 120,
}

export const OVERVIEW_PRODUCT: LifecycleOverview = { ...OVERVIEW_ALL, scope: SCOPE_PRODUCT }

const AI = (stage: string, extra: Partial<LifecycleStageReply['ai_context'] & object> = {}) => ({
  page: 'lifecycle' as const, title: `Product Lifecycle - ${stage}`, selection: { stage },
  kpis: [], chart: null, statements: { have: '', see: '', next: '' }, bases: ['simulated' as const, 'predicted' as const],
  record_ids: ['plan:PO-2526-0042', 'serial:SN-849-0007'], sources: ['sim_production_orders', 'sim_serials'], as_of: '2026-12-18',
  rules: ['Simulated records are not factory facts.'],
  actions: ['Explain this KPI', 'What is causing this bottleneck?', 'What should we check next?'], ...extra,
})

export const STAGE_PRODUCTION: LifecycleStageReply = {
  ready: true, error: null, scope: SCOPE_ALL, as_of: '2026-12-18',
  stage: { key: 'production', title: 'Production', group: 'main', status: 'watch', availability: 'simulated', status_text: 'Yield under target',
    bases: ['simulated', 'predicted'], badge: 'simulated' },
  kpis: [
    kpi('fpy', 'First-pass yield', 96.2, 'pct', 'simulated', '96.2 %', { target: 97, sub: 'Target 97 %' }),
    kpi('scrap', 'Scrap', 2.6, 'pct', 'simulated', '2.6 %'),
    kpi('limiting', 'Limiting operation', 4.1, 'pct', 'simulated', 'Winding (4.1 %)', { sub: 'Highest scrap + rework share' }),
  ],
  chart: {
    type: 'flow', title: 'From raw-material lot to finished serial', unit: 'count', basis: 'simulated',
    nodes: [
      { key: 'lot', label: 'Lots issued', value: 120, basis: 'simulated' },
      { key: 'operation', label: 'Operations', value: 118, basis: 'simulated' },
      { key: 'serial', label: 'Released serials', value: 112, basis: 'simulated' },
      { key: 'scrap', label: 'Scrap', value: 3, basis: 'simulated' },
      { key: 'rework', label: 'Rework', value: 3, basis: 'simulated' },
    ],
    links: [
      { from: 'lot', to: 'operation', value: 118, kind: 'good' },
      { from: 'operation', to: 'serial', value: 112, kind: 'good' },
      { from: 'operation', to: 'scrap', value: 3, kind: 'scrap' },
      { from: 'operation', to: 'rework', value: 3, kind: 'rework' },
    ],
  },
  statements: {
    have: { text: '812 finished serials from 64 production orders.', basis: 'simulated', record_ids: ['plan:PO-2526-0042'] },
    see: { text: 'Scrap at winding is 2.6 %, over the 2 % target.', basis: 'simulated', record_ids: [] },
    next: { text: 'Inspect the winding machine MC03 - an anomaly to investigate.', basis: 'predicted', record_ids: ['machine:MC03'] },
  },
  ml: [
    { key: 'machine_health', title: 'Machine health', kind: 'classification', supervised: true, basis: 'predicted', input_basis: 'simulated',
      run_at: '2026-12-18T06:00:00', data_to: '2026-12-17', horizon: 'next run', trained_on: 'simulated machine readings',
      validation: { label: 'Fault recall', value: 91, unit: 'pct', text: '91 %' }, headline: 'MC03 likely bearing wear.',
      values: [], caution: 'Trained on simulated machine readings.', missing: null },
    { key: 'machine_anomaly', title: 'Machine anomalies', kind: 'anomaly', supervised: false, basis: 'predicted', input_basis: 'simulated',
      run_at: '2026-12-18T06:00:00', data_to: '2026-12-17', horizon: null, trained_on: null, validation: null,
      headline: '4 runs look unusual - investigate.', values: [kpi('alarms', 'Open alarms', 4, 'count', 'predicted', '4')],
      caution: 'An anomaly is a reason to inspect, not a confirmed failure.', missing: null },
  ],
  drill: {
    up: null,
    down: { level: 'product', title: 'Products by production orders', total: 30, missing: null, items: [
      { label: 'FG00849', sub: 'Trochoid pump PR-123-2C', level: 'product', params: { product: 'FG00849' },
        kpi: kpi('fpy', 'First-pass yield', 95.8, 'pct', 'simulated', '95.8 %'), record_id: 'product:FG00849' },
    ] },
    across: [
      { stage: 'planning', title: 'Planning', text: '3 of 12 production orders wait for PP-MOT-0075', basis: 'simulated', params: {} },
      { stage: 'delivery', title: 'Delivery', text: '5 shipments exposed', basis: 'simulated', params: {} },
    ],
    through: [
      { label: 'Production order in the Knowledge graph', href: '/graph?step=plan:PO-2526-0042', page: 'graph', record_id: 'plan:PO-2526-0042' },
      { label: 'Machine Maintenance', href: '/maintenance?machine=MC03', page: 'maintenance', record_id: 'machine:MC03' },
      // a removed page must never be shown, even when a reply names it
      { label: 'Old production page', href: '/production?product=FG00849', page: 'graph', record_id: null },
    ],
  },
  source: { ...SOURCE, tables: ['sim_production_orders', 'sim_operation_logs', 'sim_serials'] },
  ai_context: AI('Production'),
  notes: ['Simulated operation minutes are not factory cycle times.'],
}

export const STAGE_PRODUCTION_PRODUCT: LifecycleStageReply = {
  ...STAGE_PRODUCTION, scope: SCOPE_PRODUCT,
  drill: {
    ...STAGE_PRODUCTION.drill,
    up: { label: 'All products', sub: null, level: 'all', params: {}, kpi: null, record_id: null },
    down: { level: 'order', title: 'Customer order lines', total: 1, missing: null, items: [
      { label: 'SO 125 · line 382', sub: 'Customer C014', level: 'order', params: { product: 'FG00849', line: '382' }, kpi: null, record_id: 'so_line:382' },
    ] },
  },
}

export const STAGE_DELIVERY: LifecycleStageReply = {
  ...STAGE_PRODUCTION,
  stage: { key: 'delivery', title: 'Delivery', group: 'main', status: 'watch', availability: 'mixed', status_text: 'No verified delivery',
    bases: ['simulated', 'real', 'missing'], badge: 'simulated' },
  kpis: [
    kpi('on_time', 'On time (simulated)', 93.5, 'pct', 'simulated', '93.5 %'),
    kpi('invoiced_by_promise', 'Invoiced by the promised date', 78.4, 'pct', 'real', '78.4 %'),
    kpi('verified_delivery', 'Verified actual delivery', null, 'pct', 'missing', 'Not connected',
      { missing: { reason: 'No real delivery evidence.', fields: ['real dispatch date', 'carrier', 'delivery date', 'proof of delivery'] } }),
  ],
  chart: {
    type: 'trend', title: 'On time per month', unit: 'pct', basis: 'simulated', categories: ['2026-10', '2026-11', '2026-12'],
    series: [
      { name: 'On time', basis: 'simulated', values: [96, 95, 93.5], dashed: false },
      { name: 'Invoiced by promise', basis: 'real', values: [80, 79, 78.4], dashed: false },
    ],
    band: null,
  },
  ml: [],
  ai_context: AI('Delivery', { actions: ['Explain this KPI', 'What should we check next?'] }),
  notes: ['Simulated on-time delivery is not a real customer-service KPI.'],
}

export const STAGE_WARRANTY: LifecycleStageReply = {
  ...STAGE_PRODUCTION,
  stage: { key: 'warranty', title: 'Warranty', group: 'post_sale', status: 'no_data', availability: 'missing', status_text: 'Not connected', bases: ['missing'], badge: 'missing' },
  kpis: [NODES[10].kpi],
  chart: { type: 'missing', title: 'Claims by failure mode', basis: 'missing', missing: { reason: 'Warranty claims are not connected.', fields: ['claim records', 'failure category'] } },
  ml: [],
}

export const SEARCH_PUMP: LifecycleSearch = {
  products: [{ code: 'FG00849', description: 'Trochoid pump PR-123-2C 7.5kW', coverage: 'full' }],
  orders: [{ line_id: 382, so_number: 125, fy: '2526', order_date: '2026-04-02', promised_date: '2026-05-10', qty: 4, status: 'Invoiced',
    customer_code: 'C014', customer_name: 'Example Pumps Ltd', product_code: 'FG00849' }],
  example: null, error: null,
}
