// 22-Dec: the replies of /api/lifecycle/v2/rfq-cost for the RFQ cost estimate popup's tests (RfqCostPopup.test.tsx):
// the scope level (all products), one RFQ and one RFQ line - the shapes of portal/lifecycle_rfq_cost.py.
import type { LifecycleBasis, LifecycleKpi, LifecycleScopeReply } from '../lifecycleTypes'
import type { RfqCostEstimate, RfqCostLine, RfqCostReply } from '../rfqCostTypes'

const kpi = (key: string, label: string, value: number | null, unit: string, basis: LifecycleBasis, text: string, sub: string | null = null): LifecycleKpi => ({
  key, label, value, unit, basis: value == null ? 'missing' : basis, text, sub, target: null,
  missing: value == null ? { reason: 'No line of this RFQ has a product with a STEP part.', fields: ['STEP file of a part in the product\'s bill of materials'] } : null,
})

const SCOPE: LifecycleScopeReply = {
  level: 'all', title: 'All products', product: null, order: null, order_no: null, serial: null, lot: null, from: null, to: null, params: {},
}
const MODEL = { label: 'STEP-Based ML Estimate', trained_at: '2026-12-16T10:00:00+05:30', mae_inr_per_part: 27.23, mae_pct: 4.1, retrain_needed: false, basis: 'predicted' as const }
const NOTES = ["The estimate covers the machined parts with a STEP file (direct material + machining by the Cost Estimator's costing rule).",
  'Batch per part = RFQ quantity x the part\'s quantity per finished unit (from the bill of materials).']

const ESTIMATE: RfqCostEstimate = {
  ok: true, basis: 'estimated', unavailable: null, total: 8736.86, per_unit: 873.69, material: 5133.5, machining: 3603.36,
  heads: [{ label: 'Material', value: 5133.5 }, { label: 'CNC turning', value: 2200 }, { label: 'Milling', value: 1403.36 }],
  parts: [{
    code: 'RM0001', description: 'Rotor FC200 type 1', drawing_no: 'D-RM0001', revision: 'A', step_file: 'RM0001_revA.step',
    material_grade: 'FC200', route: 'Rotor / cover: CNC turning, milling', qty_per_unit: 1.04, batch: 11, per_part: 794.26,
    batch_total: 8736.86, material: 5133.5, machining: 3603.36,
    heads: [{ label: 'Material', value: 5133.5 }, { label: 'CNC turning', value: 2200 }, { label: 'Milling', value: 1403.36 }],
    missing: [], ml: { label: 'STEP-Based ML Estimate', machining_per_part: 310.5, mae_inr_per_part: 27.23, low: 283.27, high: 337.73, note: '' },
  }],
  ml: { basis: 'predicted', machining: 3415.5, low: 8249.47, high: 8848.53, total: 8549 },
}
const LINE_1: RfqCostLine = {
  line_no: 1, product_code: 'FG00849', description: 'Trochoid pump PR-123-2C 7.5kW', qty: 10, quoted_unit_price: 26000,
  quoted_value: 260000, assumed_unit_cost: 18000, estimate: ESTIMATE,
}
const LINE_2: RfqCostLine = {
  line_no: 2, product_code: 'FG00850', description: 'Gear pump', qty: 3, quoted_unit_price: 20000, quoted_value: 60000,
  assumed_unit_cost: 15000, estimate: { ...ESTIMATE, ok: false, basis: 'missing', unavailable: "no part of this product's bill of materials has a STEP file", total: null, per_unit: null, material: null, machining: null, heads: [], parts: [], ml: null },
}
const RFQ = {
  rfq_no: 'RFQ-2627-000001', enquiry_date: '2026-10-01', quote_no: 'QT-2627-000001', quote_date: '2026-10-03', status: 'Open',
  lost_reason: null, decision_date: null, so_number: null, customer: { id: 14, code: 'C0014', name: 'Customer 14' }, lines: [LINE_1, LINE_2],
}

export const RFQ_COST_ALL: RfqCostReply = {
  ready: true, error: null, level: 'scope', scope: SCOPE, as_of: '2026-10-31', status: null, model: MODEL,
  kpis: [
    kpi('rfqs', 'RFQs', 3, 'count', 'simulated', '3', '5 RFQ lines'),
    kpi('covered', 'RFQ lines with a STEP estimate', 3, 'count', 'estimated', '3', '1 products with STEP parts'),
    kpi('coverage', 'Coverage', 60, 'pct', 'estimated', '60.0 %', '3 of 5 lines'),
    kpi('estimate', 'Estimated STEP-part cost', 21842.15, 'inr', 'estimated', 'INR 21,842'),
    kpi('per_unit', 'Average STEP-part cost per unit', 873.69, 'inr', 'estimated', 'INR 874'),
    kpi('share', 'STEP-part cost / quoted value', null, 'pct', 'estimated', 'No verified data'),
  ],
  charts: [
    { key: 'heads', type: 'donut', title: 'Cost heads of the STEP parts', unit: 'inr', basis: 'estimated', total: 21842.15,
      slices: [{ label: 'Material', value: 12833.75, basis: 'estimated' }, { label: 'CNC turning', value: 5500, basis: 'estimated' }, { label: 'Milling', value: 3508.4, basis: 'estimated' }] },
    { key: 'products', type: 'bars', title: 'Estimate by product (top 10) - click a bar for its RFQs', unit: 'inr', basis: 'estimated',
      categories: ['FG00849'], keys: ['FG00849'], series: [{ name: 'STEP-part estimate', basis: 'estimated', values: [21842.15] }], stacked: false, horizontal: true },
    { key: 'status', type: 'bars', title: 'Estimate by RFQ result - click a bar to list those RFQs', unit: 'inr', basis: 'estimated',
      categories: ['Won', 'Open'], keys: ['Won', 'Open'], series: [{ name: 'STEP-part estimate', basis: 'estimated', values: [17473.72, 4368.43] }], stacked: false, horizontal: false },
    { key: 'parts', type: 'bars', title: 'Estimate by STEP part - click a bar to open it in the Cost Estimator', unit: 'inr', basis: 'estimated',
      categories: ['RM0001'], keys: ['RM0001'], series: [{ name: 'STEP-part estimate', basis: 'estimated', values: [21842.15] }], stacked: false, horizontal: true },
  ],
  rfqs: [
    { rfq_no: 'RFQ-2627-000001', enquiry_date: '2026-10-01', status: 'Open', customer: { id: 14, code: 'C0014', name: 'Customer 14' }, lines: 2,
      products: ['FG00849', 'FG00850'], qty: 13, quoted_value: 320000, estimate: 8736.86, covered_lines: 1, basis: 'estimated', unavailable: null },
    { rfq_no: 'RFQ-2627-000002', enquiry_date: '2026-09-30', status: 'Lost', customer: { id: 15, code: 'C0015', name: 'Customer 15' }, lines: 1,
      products: ['FG00999'], qty: 2, quoted_value: 30000, estimate: null, covered_lines: 0, basis: 'missing', unavailable: 'no manufacturing bill of materials for this product' },
  ],
  rfq: null, line: null,
  unavailable: [{ reason: "no part of this product's bill of materials has a STEP file", lines: 1, products: 1 }, { reason: 'no manufacturing bill of materials for this product', lines: 1, products: 1 }],
  drill: {
    up: null,
    across: [{ label: 'To Be Costing stage', sub: 'the quoted margin and cost of the same scope', stage: 'costing', params: { stage: 'costing' } },
      { label: 'RFQ stage', sub: 'win rate and lost reasons of the same scope', stage: 'rfq', params: { stage: 'rfq' } }],
    through: [{ label: 'Cost Estimator: RM0001', href: '/cost?part=RM0001', page: 'cost', record_id: 'RM0001' },
      { label: 'Old production page', href: '/production?x=1', page: 'production', record_id: null }],
  },
  notes: NOTES, source: { tables: ['sim_rfqs'], as_of: '2026-10-31' },
}

export const RFQ_COST_PRODUCT: RfqCostReply = {
  ...RFQ_COST_ALL, scope: { ...SCOPE, level: 'product', title: 'FG00849', product: { code: 'FG00849', description: 'Trochoid pump', category: null }, params: { product: 'FG00849' } },
  charts: RFQ_COST_ALL.charts.filter((c) => c.key !== 'products'),
  drill: { ...RFQ_COST_ALL.drill, up: { label: 'All products', params: {} } },
}

export const RFQ_COST_OPEN: RfqCostReply = { ...RFQ_COST_ALL, status: 'Open', rfqs: RFQ_COST_ALL.rfqs.slice(0, 1) }

export const RFQ_COST_RFQ: RfqCostReply = {
  ...RFQ_COST_ALL, level: 'rfq', rfqs: [], rfq: RFQ,
  kpis: [
    kpi('lines', 'RFQ lines', 2, 'count', 'simulated', '2', '13 units asked for'),
    kpi('covered', 'Lines with a STEP estimate', 1, 'count', 'estimated', '1', 'of 2 lines'),
    kpi('estimate', 'Estimated STEP-part cost', 8736.86, 'inr', 'estimated', 'INR 8,737'),
    kpi('per_unit', 'STEP-part cost per unit', 873.69, 'inr', 'estimated', 'INR 874'),
    kpi('quoted', 'Quoted value', 320000, 'inr', 'simulated', 'INR 3.2 L'),
    kpi('ml_total', 'ML estimate (material + ML machining)', 8549, 'inr', 'predicted', 'INR 8,549', 'range INR 8,249 - INR 8,849'),
  ],
  charts: [
    { key: 'heads', type: 'donut', title: 'Cost heads of this RFQ', unit: 'inr', basis: 'estimated', total: 8736.86, slices: ESTIMATE.heads.map((h) => ({ ...h, basis: 'estimated' as const })) },
    { key: 'lines', type: 'bars', title: 'Material and machining per line - click a line for its parts', unit: 'inr', basis: 'estimated', categories: ['Line 1 FG00849'], keys: ['1'],
      series: [{ name: 'Material', basis: 'estimated', values: [5133.5] }, { name: 'Machining', basis: 'estimated', values: [3603.36] }], stacked: true, horizontal: false },
  ],
  unavailable: [{ reason: "no part of this product's bill of materials has a STEP file", lines: 1, products: 1, line_no: 2, product_code: 'FG00850' }],
  drill: {
    up: { label: 'All RFQs of this scope', params: {} },
    across: [{ label: 'Other RFQs of FG00849', sub: "the same product's RFQs and their estimate", stage: null, params: { product: 'FG00849' } },
      { label: 'To Be Costing stage', sub: 'quoted margin and cost of FG00849', stage: 'costing', params: { product: 'FG00849', stage: 'costing' } }],
    through: [{ label: 'Cost Estimator: RM0001', href: '/cost?part=RM0001', page: 'cost', record_id: 'RM0001' },
      { label: 'Knowledge graph at RFQ RFQ-2627-000001', href: '/graph?step=rfq%3ARFQ-2627-000001', page: 'graph', record_id: 'rfq:RFQ-2627-000001' }],
  },
}

export const RFQ_COST_LINE: RfqCostReply = {
  ...RFQ_COST_RFQ, level: 'rfq_line', line: LINE_1,
  kpis: [
    kpi('qty', 'Quantity asked for', 10, 'qty', 'simulated', '10', 'FG00849'),
    kpi('estimate', 'Estimated STEP-part cost', 8736.86, 'inr', 'estimated', 'INR 8,737', '1 STEP parts'),
    kpi('ml_total', 'ML estimate (material + ML machining)', 8549, 'inr', 'predicted', 'INR 8,549', 'range INR 8,249 - INR 8,849'),
  ],
  charts: [
    { key: 'part_heads', type: 'bars', title: 'Cost heads per STEP part (batch)', unit: 'inr', basis: 'estimated', categories: ['RM0001'], keys: ['RM0001'],
      series: [{ name: 'Material', basis: 'estimated', values: [5133.5] }, { name: 'CNC turning', basis: 'estimated', values: [2200] }], stacked: true, horizontal: false },
    { key: 'rule_vs_ml', type: 'bars', title: 'Machining per part: costing rule vs STEP-based ML', unit: 'inr', basis: 'mixed', categories: ['RM0001'], keys: ['RM0001'],
      series: [{ name: 'Costing rule', basis: 'estimated', values: [327.58] }, { name: 'STEP-based ML', basis: 'predicted', values: [310.5] }], stacked: false, horizontal: false },
  ],
  unavailable: [],
  drill: { ...RFQ_COST_RFQ.drill, up: { label: 'RFQ RFQ-2627-000001', params: { rfq: 'RFQ-2627-000001' } } },
}
