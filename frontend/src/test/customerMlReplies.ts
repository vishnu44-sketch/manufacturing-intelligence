// 22-Dec: replies of /api/lifecycle/v2/ml/<model> for the customer ML popup tests (made-up customers, no server).
import type { CustomerMlReply } from '../customerMlTypes'
import type { LifecycleKpi } from '../lifecycleTypes'

const kpi = (key: string, label: string, value: number | null, text: string, basis: LifecycleKpi['basis'], unit = 'count'): LifecycleKpi =>
  ({ key, label, value, unit, basis, text, sub: null, target: null, missing: value == null ? { reason: 'No ML sales forecast for this customer.', fields: ['ml_sales_forecast rows'] } : null })

const BASE = {
  ready: true, error: null, scope: null, as_of: '2026-10-31',
  basis_labels: { real: 'Real', simulated: 'Simulated', estimated: 'Estimated', predicted: 'Predicted', missing: 'Missing' },
  run: { run_at: '2026-12-10T11:00:00', data_to: '2026-10-31', validation: 'customer groups: 5.00', method: 'Clustering of every invoiced customer.' },
  notes: [], missing: [], focus: null, source: { tables: ['ml_customer_segments', 'fact_invoice_lines'] },
}
const SEGMENTS = ['Big regular buyers', 'Regular buyers', 'Lapsed']
const ACROSS_SEGMENTS = SEGMENTS.map((s, i) => ({ label: s, params: { segment: s }, model: 'segments' as const, current: false, kpi: kpi('customers', 'Customers', 3 - i, String(3 - i), 'predicted') }))

export const SEG_OVERVIEW: CustomerMlReply = {
  ...BASE, model: 'segments',
  view: { level: 'overview', key: null, title: 'Customer segments', crumbs: [{ label: 'Customer segments', params: {} }] },
  kpis: [kpi('customers', 'Customers segmented', 6, '6', 'predicted'), kpi('sales', 'Their lifetime sales', 1250000, 'INR 12.5 L', 'real', 'inr')],
  charts: [
    { key: 'share', type: 'bars', title: 'Share of customers vs share of sales per segment', unit: 'pct', basis: 'predicted', horizontal: true,
      categories: SEGMENTS, series: [{ name: 'Customers %', basis: 'predicted', values: [33, 50, 17] }, { name: 'Sales %', basis: 'real', values: [72, 24, 4] }],
      targets: SEGMENTS.map((s) => ({ segment: s })), note: '' },
    { key: 'profile', type: 'scatter', title: 'Segment profile', unit: 'count', basis: 'predicted',
      x: { label: 'Days since last invoice (average)', unit: 'days' }, y: { label: 'Invoices per customer (average)', unit: 'count' },
      points: SEGMENTS.map((s, i) => ({ x: 20 + i * 200, y: 30 - i * 10, size: 1000 - i * 300, label: s, group: s, params: { segment: s } })), note: '' },
  ],
  items: { title: 'Segments - click one to see its customers', kind: 'segment', total: 3,
    rows: SEGMENTS.map((s) => ({ key: s, label: s, sub: '2 customers', kpi: kpi('share', 'Share of sales', 30, '30.0 %', 'real', 'pct'), params: { segment: s }, badges: [] })) },
  across: ACROSS_SEGMENTS,
  through: [{ label: 'Ask the Assistant', href: '/new?q=Which+segments', page: 'assistant' },
    { label: 'Old production page', href: '/production?x=1', page: 'production' }],
}

export const SEG_BIG: CustomerMlReply = {
  ...SEG_OVERVIEW,
  view: { level: 'segment', key: 'Big regular buyers', title: "Segment 'Big regular buyers'",
    crumbs: [{ label: 'Customer segments', params: {} }, { label: 'Big regular buyers', params: { segment: 'Big regular buyers' } }] },
  kpis: [kpi('customers', 'Customers in the segment', 2, '2', 'predicted'), kpi('share', 'Share of sales', 72, '72.0 %', 'real', 'pct')],
  charts: [{ key: 'top', type: 'bars', title: "Top customers in 'Big regular buyers' by sales", unit: 'inr', basis: 'real', horizontal: true,
    categories: ['Asha Pumps (C0014)', 'Ravi Tools (C0022)'], series: [{ name: 'Sales', basis: 'real', values: [600000, 300000] }],
    targets: [{ segment: 'Big regular buyers', customer: 'C0014' }, { segment: 'Big regular buyers', customer: 'C0022' }], note: '' }],
  items: { title: "Customers in 'Big regular buyers' (biggest first)", kind: 'customer', total: 2, rows: [
    { key: 'C0014', label: 'Asha Pumps (C0014)', sub: 'Palakkad, Kerala · 40 invoices', kpi: kpi('sales', 'Sales', 600000, 'INR 6.0 L', 'real', 'inr'), params: { segment: 'Big regular buyers', customer: 'C0014' }, badges: [] },
    { key: 'C0022', label: 'Ravi Tools (C0022)', sub: 'place not given · 20 invoices', kpi: kpi('sales', 'Sales', 300000, 'INR 3.0 L', 'real', 'inr'), params: { segment: 'Big regular buyers', customer: 'C0022' }, badges: [] },
  ] },
  across: ACROSS_SEGMENTS.map((a) => ({ ...a, current: a.label === 'Big regular buyers' })),
  through: [],
}

const CUSTOMER_ACROSS = (['segments', 'buyers', 'basket'] as const).map((m) => ({ label: m, params: { customer: 'C0014' }, model: m, kpi: null, current: m === 'segments' }))

export const SEG_CUSTOMER: CustomerMlReply = {
  ...BASE, model: 'segments',
  view: { level: 'customer', key: 'C0014', title: 'Asha Pumps (C0014)', crumbs: [
    { label: 'Customer segments', params: {} }, { label: 'Big regular buyers', params: { segment: 'Big regular buyers' } },
    { label: 'Asha Pumps (C0014)', params: { customer: 'C0014' } }] },
  customer: { code: 'C0014', name: 'Asha Pumps', id: 14, place: 'Palakkad, Kerala', segment: 'Big regular buyers' },
  kpis: [kpi('lifetime', 'Lifetime sales', 600000, 'INR 6.0 L', 'real', 'inr'), kpi('forecast', 'ML sales forecast, next 6 sales months', null, 'No verified data', 'missing', 'inr')],
  charts: [{ key: 'history', type: 'trend', title: 'Sales per sales month and the ML forecast', unit: 'inr', basis: 'predicted',
    categories: ['Sep 2026', 'Oct 2026', 'Nov 2026'], band: null,
    series: [{ name: 'Sales (real)', basis: 'real', values: [100000, 120000, null] }, { name: 'ML sales forecast', basis: 'predicted', values: [null, 120000, 110000], dashed: true }], note: '' }],
  items: { title: 'Latest invoices', kind: 'invoice', total: 1, rows: [{ key: 'INV/9', label: 'Invoice INV/9', sub: '2026-10-26', kpi: kpi('value', 'Value', 52000, 'INR 52,000', 'real', 'inr'), params: null, badges: [] }] },
  across: [...ACROSS_SEGMENTS, ...CUSTOMER_ACROSS],
  through: [{ label: 'Knowledge graph at customer C0014', href: '/graph?step=customer%3A14', page: 'graph' }],
}

export const BUYERS_CUSTOMER: CustomerMlReply = {
  ...SEG_CUSTOMER, model: 'buyers',
  view: { level: 'customer', key: 'C0014', title: 'Asha Pumps (C0014)', crumbs: [{ label: 'Future buyers (time series forecast)', params: {} }, { label: 'Asha Pumps (C0014)', params: { customer: 'C0014' } }] },
  kpis: [kpi('due', 'Products due, next 3 months', 2, '2', 'predicted')],
  charts: [
    { key: 'matrix', type: 'heatmap', title: 'Customer x product: expected units per purchase', unit: 'qty', basis: 'predicted',
      rows: ['Asha Pumps (C0014)'], cols: ['FG00849', 'FG00500'], row_targets: [{ customer: 'C0014' }], col_targets: [{ item: 'FG00849' }, { item: 'FG00500' }],
      cells: [[0, 0, 2], [1, 0, 2]], note: '' },
  ],
  items: { title: 'Likely next purchases', kind: 'pair', total: 1, rows: [{ key: 'C0014~FG00849', label: 'FG00849 Trochoid pump', sub: 'every 30 days · expected around 2026-11-19', kpi: kpi('exp_value', 'Expected value', 50000, 'INR 50,000', 'predicted', 'inr'), params: { item: 'FG00849' }, badges: [] }] },
  across: CUSTOMER_ACROSS.map((a) => ({ ...a, current: a.model === 'buyers' })),
  notes: ['Predicted from past purchase rhythm and the ML forecasts - not an order. No purchase probability is claimed.'],
}

export const BASKET_OVERVIEW: CustomerMlReply = {
  ...BASE, model: 'basket',
  view: { level: 'overview', key: null, title: 'Market basket - buy-together offers', crumbs: [{ label: 'Market basket - buy-together offers', params: {} }] },
  kpis: [kpi('rules', 'Rules shown', 2, '2', 'predicted'), kpi('value', 'Expected value of the offers', 16000, 'INR 16,000', 'estimated', 'inr')],
  charts: [{ key: 'network', type: 'network', title: 'Products bought together', unit: 'qty', basis: 'predicted',
    nodes: [{ id: 'FG00849', label: 'FG00849 Trochoid pump', rules: 1 }, { id: 'FG00500', label: 'FG00500 Coolant unit', rules: 1 }],
    links: [{ source: 'FG00849', target: 'FG00500', lift: 12.5, confidence: 40, params: { rule: 'FG00849~FG00500' } }], note: '' }],
  items: { title: 'Rules - click one to see the customers to offer', kind: 'rule', total: 40, rows: [
    { key: 'FG00849~FG00500', label: 'FG00849 -> FG00500', sub: 'confidence 40.0 %', kpi: kpi('value', 'Expected value', 16000, 'INR 16,000', 'estimated', 'inr'), params: { rule: 'FG00849~FG00500' }, badges: ['weak evidence'] }] },
  across: [{ label: 'FG00849 -> FG00500', params: { rule: 'FG00849~FG00500' }, model: 'basket', current: false, kpi: kpi('lift', 'Lift', 12.5, '12.5', 'predicted', 'qty') }],
  through: [{ label: 'ML Dashboard (cross-sell backtest)', href: '/ml-dashboard', page: 'ml_dashboard' }],
}

export const BASKET_RULE: CustomerMlReply = {
  ...BASKET_OVERVIEW,
  view: { level: 'rule', key: 'FG00849~FG00500', title: 'FG00849 -> FG00500: customers who bought FG00849 but not FG00500',
    crumbs: [{ label: 'Market basket - buy-together offers', params: {} }, { label: 'FG00849 -> FG00500', params: { rule: 'FG00849~FG00500' } }] },
  kpis: [kpi('customers', 'Customers to offer', 2, '2', 'predicted')],
  charts: [],
  missing: ['Every customer of FG00849 already bought FG00500.'],
  items: null,
}
