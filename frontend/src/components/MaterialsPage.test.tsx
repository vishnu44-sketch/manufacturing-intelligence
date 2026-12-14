// 10-Dec: Material planning (/materials, every user), against the reply shape of the real /api/materials:
// the SYNTHETIC BOM note and the "Synthetic" mark on generated items; the demand switch (Lower demand | Expected |
// Higher demand: it asks again with ?scenario=, says the cases are "all products at their lower / upper bound", NOT an
// 80 % range of a component's requirement, and that it changes only the demand, not the BOM quantities); the summary
// tiles (planned production, overdue orders); the input checks; the product demand forecast with its range, the
// planned production and the model's track record; the components (most urgent first, Buy / Make, reserved stock,
// overdue orders, substitutes, the filters); one component (its numbers and the drilldown step by step: demand ->
// finished stock -> planned production -> BOM -> stock -> net requirement -> orders, with the checks); the
// missing-input states (no demand forecast, a stale stock report, a missing BOM, a component missing from the item
// master: said in the server's words and NO recommendation shown); the red boxes, the address and the menu item.
// fetch is a fake (no server).
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'
import type { MaterialItem, MaterialItemDetail, MaterialPlan } from '../materialsTypes'
import { parseRoute } from '../router'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import {
  SCENARIO_NOTE, accuracyRows, filterItems, fullPath, itemTypes, materialsPath, pct, perUnit, qty, rangeText, scenarioOf,
  segmentText, stampText, statusesOf,
} from './materialsData'
import MaterialsPage from './MaterialsPage'

const NOTE_TEXT = "Lower demand and Higher demand are planning cases: all products at their lower / upper bound at the same time. "
  + "They are not an 80 % range of a component's requirement - products do not all miss their forecast in the same direction, "
  + "so the sum of the products' bounds is not a calibrated range for a component."

// a bought raw material that is short: usable 230 + 50 arriving against 400 and 709
const BAR: MaterialItem = {
  item_code: 'RM-0001', description: 'Steel bar 40 mm', item_type: 'Raw stock', uom: 'kg', supplier: 'Synthetic Supplier 01',
  lead_time_days: 21, safety_stock: 100, on_hand: 250, incoming: 50, requirement: 1109,
  per_month: [
    { month: 'Nov 2026', requirement: 400, projected_stock: 0, shortage: 120, incoming: 50, net_requirement: 220, planned_order: 250, stock_after_orders: 130, make_qty: 0 },
    { month: 'Dec 2026', requirement: 709, projected_stock: 0, shortage: 709, incoming: 0, net_requirement: 679, planned_order: 700, stock_after_orders: 121, make_qty: 0 },
  ],
  shortage_qty: 829, suggested_order_qty: 950, order_by_date: '2026-10-10', need_by_date: '2026-10-31',
  order_value_inr: 114000, status: 'Shortage', synthetic: true,
  action: 'Buy', make_qty: 0, unit_cost_inr: 120, reserved: 20, usable: 230, order_overdue: true, offset_days: 10, blocked: [],
  orders: [
    { month: 'Nov 2026', qty: 250, need_by_date: '2026-10-31', order_by_date: '2026-10-10', overdue: true, value_inr: 30000 },
    { month: 'Dec 2026', qty: 700, need_by_date: '2026-11-21', order_by_date: '2026-10-31', overdue: false, value_inr: 84000 },
  ],
  substitutes: [{ item_code: 'RM-0009', description: 'Steel bar 42 mm', on_hand: 300, ratio: 1, spare_qty: 180, can_cover_qty: 180 }],
}
const SEAL: MaterialItem = {
  item_code: 'PP-0002', description: 'Shaft seal 25 mm', item_type: 'Purchased part', uom: 'pcs', supplier: 'Synthetic Supplier 02',
  lead_time_days: 1, safety_stock: 40, on_hand: 300, incoming: 0, requirement: 280,
  per_month: [
    { month: 'Nov 2026', requirement: 140, projected_stock: 160, shortage: 0, incoming: 0, net_requirement: 0, planned_order: 0, stock_after_orders: 160, make_qty: 0 },
    { month: 'Dec 2026', requirement: 140, projected_stock: 20, shortage: 0, incoming: 0, net_requirement: 20, planned_order: 60, stock_after_orders: 80, make_qty: 0 },
  ],
  shortage_qty: 0, suggested_order_qty: 60, order_by_date: '2026-11-30', need_by_date: '2026-12-01',
  order_value_inr: 5400, status: 'Order now', synthetic: true,
  action: 'Buy', make_qty: 0, unit_cost_inr: 90, reserved: 0, usable: 300, order_overdue: false, offset_days: 0, blocked: [],
  orders: [{ month: 'Dec 2026', qty: 60, need_by_date: '2026-12-01', order_by_date: '2026-11-30', overdue: false, value_inr: 5400 }],
  substitutes: [],
}
const OIL: MaterialItem = {
  item_code: 'ITM0003', description: 'Cutting oil', item_type: 'Consumable', uom: 'L', supplier: null,
  lead_time_days: 7, safety_stock: 20, on_hand: 500, incoming: 100, requirement: 90,
  per_month: [
    { month: 'Nov 2026', requirement: 45, projected_stock: 525, shortage: 0, incoming: 100, net_requirement: 0, planned_order: 0, stock_after_orders: 525, make_qty: 0 },
    { month: 'Dec 2026', requirement: 45, projected_stock: 480, shortage: 0, incoming: 0, net_requirement: 0, planned_order: 0, stock_after_orders: 480, make_qty: 0 },
  ],
  shortage_qty: 0, suggested_order_qty: 0, order_by_date: null, need_by_date: null, order_value_inr: 0, status: 'OK', synthetic: false,
  action: 'Buy', make_qty: 0, unit_cost_inr: 310, reserved: 30, usable: 470, order_overdue: false, offset_days: 0, blocked: [], orders: [], substitutes: [],
}
// a made item: built lot for lot, nothing is bought for it
const ROTOR: MaterialItem = {
  item_code: 'MC-0021', description: 'Machined rotor', item_type: 'Machined component', uom: 'pcs', supplier: null,
  lead_time_days: null, safety_stock: 0, on_hand: 10, incoming: 0, requirement: 1440,
  per_month: [
    { month: 'Nov 2026', requirement: 540, projected_stock: 0, shortage: 0, incoming: 0, net_requirement: 0, planned_order: 0, stock_after_orders: 0, make_qty: 530 },
    { month: 'Dec 2026', requirement: 900, projected_stock: 0, shortage: 0, incoming: 0, net_requirement: 0, planned_order: 0, stock_after_orders: 0, make_qty: 900 },
  ],
  shortage_qty: 0, suggested_order_qty: 0, order_by_date: null, need_by_date: null, order_value_inr: 0, status: 'OK', synthetic: true,
  action: 'Make', make_qty: 1430, unit_cost_inr: 0, reserved: 0, usable: 10, order_overdue: false, offset_days: 3, blocked: [], orders: [], substitutes: [],
}

const MONTHS = [
  { month: 'Nov 2026', period_start: '2026-11-01', period_end: '2026-11-30' },
  { month: 'Dec 2026', period_start: '2026-12-01', period_end: '2026-12-31' },
]
const PUMP_MONTHS = [
  { month: 'Nov 2026', forecast_id: 11, forecast_units: 500, low_units: 380, high_units: 640, low_units_95: 300, high_units_95: 720, method: 'Average of the last 6 months',
    demand: 500, scheduled_receipts: 0, stock_used: 100, planned_production: 400, bom_revision: 'A' },
  { month: 'Dec 2026', forecast_id: 12, forecast_units: 740, low_units: 590, high_units: 910, low_units_95: null, high_units_95: null, method: 'Average of the last 6 months',
    demand: 740, scheduled_receipts: 0, stock_used: 0, planned_production: 740, bom_revision: 'B' },
]
const MOTOR_MONTHS = [
  { month: 'Nov 2026', forecast_id: 21, forecast_units: 150, low_units: 90, high_units: 200, low_units_95: 60, high_units_95: 240, method: 'New product: shrunk to its family',
    demand: 150, scheduled_receipts: 5, stock_used: 10, planned_production: 140, bom_revision: 'A' },
  { month: 'Dec 2026', forecast_id: 22, forecast_units: 160, low_units: 100, high_units: 210, low_units_95: 70, high_units_95: 250, method: 'New product: shrunk to its family',
    demand: 160, scheduled_receipts: 0, stock_used: 0, planned_production: 160, bom_revision: 'A' },
]
const DEMAND = {
  source: 'ml_demand_forecast', month_definition: 'calendar', model_version: 'demand-1.0/2026-10', train_cutoff: '2026-10-31',
  data_to: '2026-10-31', run_at: '2026-12-10 12:05:00',
  methods: [{ method: 'Average of the last 6 months', rows: 2 }, { method: 'New product: shrunk to its family', rows: 2 }],
  fallback_rows: 2, forecast_products: 2, products_in_plan: 2,
}
const ACCURACY = [
  { method: 'Selected system', period: 'SELECTION', segment_type: 'OVERALL', segment: 'all products', n_values: 900, n_months: 12, wape_pct: 55.5, bias_pct: 1.2, mae: 3.1, chosen: 'Y', period_from_month: 'May 2025', period_to_month: 'Apr 2026' },
  { method: 'Selected system', period: 'FINAL_TEST', segment_type: 'HORIZON', segment: '2', n_values: 120, n_months: 5, wape_pct: 44.4, bias_pct: 6, mae: 4.2, chosen: 'Y', period_from_month: 'May 2026', period_to_month: 'Oct 2026' },
  { method: 'Selected system', period: 'FINAL_TEST', segment_type: 'OVERALL', segment: 'all products', n_values: 600, n_months: 6, wape_pct: 41.25, bias_pct: -3.4, mae: 3.875, chosen: 'Y', period_from_month: 'May 2026', period_to_month: 'Oct 2026' },
  { method: 'Average of the last 6 months', period: 'FINAL_TEST', segment_type: 'VOLUME_CLASS', segment: 'high-volume', n_values: 300, n_months: 6, wape_pct: 28, bias_pct: 2.5, mae: 6.5, chosen: 'Y', period_from_month: 'May 2026', period_to_month: 'Oct 2026' },
  { method: 'Selected system', period: 'FINAL_TEST', segment_type: 'FAMILY', segment: 'Pumps', n_values: 200, n_months: 6, wape_pct: 39, bias_pct: 0, mae: 3, chosen: 'Y', period_from_month: 'May 2026', period_to_month: 'Oct 2026' },
  { method: 'Selected system', period: 'FINAL_TEST', segment_type: 'FAMILY', segment: 'Valves', n_values: 90, n_months: 6, wape_pct: 61, bias_pct: 9, mae: 2, chosen: 'Y', period_from_month: 'May 2026', period_to_month: 'Oct 2026' },
]
const COVERAGE = [
  { segment_type: 'OVERALL', segment: 'all products', interval_pct: 80, months_ahead: 0, hits: 510, tested: 600, tested_months: 6, coverage_pct: 85, coverage_sold_pct: 71.5, enough_data: 'Y' },
  { segment_type: 'VOLUME_CLASS', segment: 'new', interval_pct: 95, months_ahead: 0, hits: 9, tested: 10, tested_months: 3, coverage_pct: null, coverage_sold_pct: null, enough_data: 'N' },
]

const PLAN: MaterialPlan = {
  ready: true, synthetic: true, error: null, scenario: 'expected', scenario_label: 'Expected demand',
  scenario_meaning: 'Every product at its forecast.', scenario_note: NOTE_TEXT,
  as_of: '2026-10-31', forecast_to: '2026-10-31', today: '2026-12-10', month_definition: 'calendar', months: MONTHS, months_skipped: [],
  summary: { products: 2, components: 4, shortages: 1, order_now: 1, overdue: 1, blocked: 0, purchase_value_inr: 119400, forecast_units: 1550, planned_production: 1440 },
  demand: DEMAND, model_performance: { accuracy: ACCURACY, coverage: COVERAGE },
  inputs: {
    ok: true, issues: [],
    stock: { as_of: '2026-10-31', from_stock_report: true, forecast_date: '2026-10-31', days_older_than_forecast: 0, stale: false, stale_after_days: 45, age_days_today: 40 },
    finished_stock: { known: true, products_in_report: 2, products: 2, text: 'Finished-goods stock is in the stock report: 2 of the 2 products planned have a closing balance; a product that is not in the report has no stock.' },
  },
  rules: ['Months are calendar months (1st to the last day), the same as purchasing; the demand comes from the product demand forecast only.',
    'One suggested order per month that needs one.'],
  products: [
    { product_code: 'FG01484', description: 'Gear pump GP-120', family: 'Pumps', forecast_units: 1240, expected_units: 1240, finished_stock: 100,
      finished_stock_in_report: true, finished_reserved: 25, finished_incoming: 0, stock_used: 100, planned_production: 1140,
      method: 'Average of the last 6 months', volume_class: 'high-volume', is_fallback: false, model_version: 'demand-1.0/2026-10', issues: [], per_month: PUMP_MONTHS },
    { product_code: 'FG00006', description: 'Hydraulic motor HM-346-1B', family: 'Motors', forecast_units: 310, expected_units: 310, finished_stock: 5,
      finished_stock_in_report: true, finished_reserved: 0, finished_incoming: 5, stock_used: 10, planned_production: 300,
      method: 'New product: shrunk to its family', volume_class: 'new', is_fallback: true, model_version: 'demand-1.0/2026-10', issues: [], per_month: MOTOR_MONTHS },
  ],
  items: [BAR, SEAL, OIL, ROTOR],
}
// every product at the upper bound of its own range: more units, so a bigger requirement - the same components
const HIGH: MaterialPlan = {
  ...PLAN, scenario: 'high', scenario_label: 'Higher demand',
  scenario_meaning: 'Every product at the upper bound of its own 80 % forecast range, all at the same time.',
  summary: { ...PLAN.summary!, shortages: 2, order_now: 0, purchase_value_inr: 251000, forecast_units: 1960, planned_production: 1850 },
  products: [{ ...PLAN.products[0], forecast_units: 1550, planned_production: 1450 }, { ...PLAN.products[1], forecast_units: 410, planned_production: 400 }],
  items: [{ ...BAR, requirement: 1625 }, { ...SEAL, status: 'Shortage', shortage_qty: 64, requirement: 364 }, OIL, ROTOR],
}
// every product at its lower bound: nothing is short
const LOW: MaterialPlan = {
  ...PLAN, scenario: 'low', scenario_label: 'Lower demand',
  scenario_meaning: 'Every product at the lower bound of its own 80 % forecast range, all at the same time.',
  summary: { ...PLAN.summary!, shortages: 0, order_now: 0, overdue: 0, purchase_value_inr: 0 },
  items: [BAR, SEAL, OIL, ROTOR].map((i) => ({
    ...i, status: 'OK' as const, shortage_qty: 0, suggested_order_qty: 0, order_by_date: null, order_value_inr: 0, order_overdue: false, orders: [],
  })),
}

const DETAIL: MaterialItemDetail = {
  item: BAR,
  used_in: [
    { product_code: 'FG01484', description: 'Gear pump GP-120', qty_per_unit: 0.85, forecast_units: 1240, planned_production: 1140, requirement: 969, path: ['FG01484', 'SA-0010', 'MC-0021'], qty_change: null },
    { product_code: 'FG00006', description: 'Hydraulic motor HM-346-1B', qty_per_unit: 0.5, forecast_units: 310, planned_production: 300, requirement: 140, path: ['FG00006', 'MC-0033'], qty_change: '0.52 per unit from Dec 2026' },
  ],
  error: null, as_of: '2026-10-31', demand: DEMAND,
  drilldown: {
    demand: [
      { product_code: 'FG00006', description: 'Hydraulic motor HM-346-1B', method: 'New product: shrunk to its family', volume_class: 'new', model_version: 'demand-1.0/2026-10',
        is_fallback: true, finished_stock: 5, finished_reserved: 0, finished_incoming: 5, per_month: MOTOR_MONTHS },
      { product_code: 'FG01484', description: 'Gear pump GP-120', method: 'Average of the last 6 months', volume_class: 'high-volume', model_version: 'demand-1.0/2026-10',
        is_fallback: false, finished_stock: 100, finished_reserved: 25, finished_incoming: 0, per_month: PUMP_MONTHS },
    ],
    bom: [
      { product_code: 'FG01484', path: ['FG01484', 'SA-0010', 'MC-0021'], qty_per_unit: 0.85, qty_change: null, planned_production: 1140, requirement: 969,
        levels: [
          { parent: 'FG01484', component: 'SA-0010', revision: 'A', qty_per: 1, scrap_pct: 0, gross_qty_per: 1 },
          { parent: 'SA-0010', component: 'MC-0021', revision: 'A', qty_per: 1, scrap_pct: 0, gross_qty_per: 1 },
          { parent: 'MC-0021', component: 'RM-0001', revision: 'A', qty_per: 0.8173, scrap_pct: 4, gross_qty_per: 0.85 },
        ],
        per_month: [
          { month: 'Nov 2026', planned_production: 400, revisions: ['A', 'A', 'A'], qty_per_unit: 0.85, gross: 340, covered_by_made_stock: 0, requirement: 340 },
          { month: 'Dec 2026', planned_production: 740, revisions: ['B', 'A', 'A'], qty_per_unit: 0.85, gross: 629, covered_by_made_stock: 0, requirement: 629 },
        ] },
      { product_code: 'FG00006', path: ['FG00006', 'MC-0033'], qty_per_unit: 0.5, qty_change: '0.52 per unit from Dec 2026', planned_production: 300, requirement: 140,
        levels: [
          { parent: 'FG00006', component: 'MC-0033', revision: 'A', qty_per: 1, scrap_pct: 0, gross_qty_per: 1 },
          { parent: 'MC-0033', component: 'RM-0001', revision: 'A', qty_per: 0.5, scrap_pct: 0, gross_qty_per: 0.5 },
        ],
        per_month: [
          { month: 'Nov 2026', planned_production: 140, revisions: ['A', 'A'], qty_per_unit: 0.5, gross: 70, covered_by_made_stock: 10, requirement: 60 },
          { month: 'Dec 2026', planned_production: 160, revisions: ['A', 'A'], qty_per_unit: 0.5, gross: 80, covered_by_made_stock: 0, requirement: 80 },
        ] },
    ],
    stock: { as_of: '2026-10-31', on_hand: 250, reserved: 20, usable: 230, incoming: 50, safety_stock: 100, min_order_qty: 100, order_multiple: 50, lead_time_days: 21, offset_days: 10 },
    netting: [
      { month: 'Nov 2026', stock_start: 230, incoming: 50, available: 280, requirement: 400, safety_stock: 100, net_requirement: 220, planned_order: 250, stock_end: 130, shortage_without_order: 120 },
      { month: 'Dec 2026', stock_start: 130, incoming: 0, available: 130, requirement: 709, safety_stock: 100, net_requirement: 679, planned_order: 700, stock_end: 121, shortage_without_order: 709 },
    ],
    orders: BAR.orders!,
    checks: [
      { text: 'For every product and month: demand - finished stock used = planned production.', ok: true },
      { text: 'The requirements of all products and paths add up to the component\'s requirement of each month.', ok: true },
      { text: 'The suggested orders of the months add up to the suggested order quantity.', ok: true },
    ],
  },
}
const ROTOR_DETAIL: MaterialItemDetail = {
  item: ROTOR, used_in: [], error: null,
  drilldown: {
    demand: [], bom: [],
    stock: { as_of: '2026-10-31', on_hand: 10, reserved: 0, usable: 10, incoming: 0, safety_stock: 0, min_order_qty: 0, order_multiple: 0, lead_time_days: null, offset_days: 3 },
    netting: [], orders: [],
    checks: [{ text: 'For every month: stock at the start + incoming + suggested order - requirement = stock at the end.', ok: null }],
  },
}

const REPLIES: Replies = {
  '/api/me': { body: ASHA },
  '/api/materials?scenario=expected': { body: PLAN },
  '/api/materials?scenario=high': { body: HIGH },
  '/api/materials?scenario=low': { body: LOW },
  '/api/materials?item=RM-0001&scenario=expected': { body: DETAIL },
  '/api/materials?item=RM-0001&scenario=high': { body: { ...DETAIL, item: { ...BAR, requirement: 1625 } } },
  '/api/materials?item=ITM0003&scenario=expected': { body: { item: OIL, used_in: [], error: null } },
  '/api/materials?item=MC-0021&scenario=expected': { body: ROTOR_DETAIL },
}

const where = () => window.location.pathname + window.location.search
const notice = () => screen.getByRole('note', { name: 'Synthetic data' })
const tile = (label: string) => document.querySelector(`[data-tile="${label}"]`) as HTMLElement
const rows = () => [...document.querySelectorAll('table[aria-label="Components"] tbody tr')] as HTMLElement[]
const codes = () => rows().map((r) => r.getAttribute('data-item'))
const row = (code: string) => document.querySelector(`tr[data-item="${code}"]`) as HTMLElement
const cellsOf = (table: HTMLElement) => within(table).getAllByRole('row').slice(1).map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent))
const headsOf = (table: HTMLElement) => within(table).getAllByRole('columnheader').map((th) => th.textContent)

/** The whole app at an address (the switch and a component's link change the address and so the view). */
function openApp(path: string, replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  window.history.pushState(null, '', path)
  render(<App />)
  return fetch
}

/** The page alone, with the expected demand. */
async function openPage(replies: Replies = REPLIES) {
  const fetch = fakeFetch(replies)
  renderAt('/materials', <MaterialsPage />)
  await screen.findByRole('table', { name: 'Components' })
  return fetch
}

describe('Material planning: the helpers', () => {
  it('reads and writes the address, the scenario and a quantity', () => {
    expect(parseRoute('/materials')).toEqual({ kind: 'materials', item: '', scenario: 'expected' })
    expect(parseRoute('/materials/', '?scenario=high')).toEqual({ kind: 'materials', item: '', scenario: 'high' })
    expect(parseRoute('/materials', '?item=RM-0001&scenario=LOW')).toEqual({ kind: 'materials', item: 'RM-0001', scenario: 'low' })
    expect(parseRoute('/materials', '?scenario=worst')).toEqual({ kind: 'materials', item: '', scenario: 'expected' })
    // 14-Dec: the plan is the Production page's Material plan tab
    expect(materialsPath()).toBe('/production?tab=materials')
    expect(materialsPath({ scenario: 'expected' })).toBe('/production?tab=materials')
    expect(materialsPath({ scenario: 'high' })).toBe('/production?tab=materials&scenario=high')
    expect(materialsPath({ item: 'RM-0001' })).toBe('/production?tab=materials&item=RM-0001')
    expect(materialsPath({ item: 'RM-0001', scenario: 'low' })).toBe('/production?tab=materials&item=RM-0001&scenario=low')
    expect(parseRoute('/production', '?tab=materials&item=RM-0001&scenario=LOW')).toMatchObject({ kind: 'production', tab: 'materials', item: 'RM-0001', scenario: 'low' })
    expect(scenarioOf('HIGH')).toBe('high')
    expect(scenarioOf(null)).toBe('expected')
    expect(qty(1250.5, 'kg')).toBe('1,250.5 kg')
    expect(qty(150000, 'pcs')).toBe('1,50,000 pcs')
    expect(qty(null, 'kg')).toBe('-')
    expect(qty(12)).toBe('12')
    expect(perUnit(0.0315, 'kg')).toBe('0.0315 kg')
    expect(perUnit(null, 'kg')).toBe('-')
    expect(rangeText(380, 640)).toBe('380 – 640')
    expect(rangeText(null, 640)).toBe('-')
    expect(pct(41.25)).toBe('41.3 %')
    expect(pct(6, true)).toBe('+6 %')
    expect(pct(-3.4, true)).toBe('-3.4 %')
    expect(pct(null)).toBe('-')
    expect(stampText('2026-12-10 12:05:00')).toBe('10-Dec-2026 12:05')
    expect(stampText('2026-12-10T08:30:00')).toBe('10-Dec-2026 08:30')
    expect(stampText(null)).toBe('-')
    expect(fullPath(['FG1', 'SA-1'], 'RM-1')).toEqual(['FG1', 'SA-1', 'RM-1'])
    expect(fullPath(['FG1', 'RM-1'], 'RM-1')).toEqual(['FG1', 'RM-1'])
  })

  it('filters by status and by item type, keeping the order; "Input missing" is offered only when an item has it', () => {
    expect(itemTypes(PLAN.items)).toEqual(['Raw stock', 'Purchased part', 'Consumable', 'Machined component'])
    expect(filterItems(PLAN.items, '', '').map((i) => i.item_code)).toEqual(['RM-0001', 'PP-0002', 'ITM0003', 'MC-0021'])
    expect(filterItems(PLAN.items, 'Order now', '').map((i) => i.item_code)).toEqual(['PP-0002'])
    expect(filterItems(PLAN.items, '', 'Consumable').map((i) => i.item_code)).toEqual(['ITM0003'])
    expect(filterItems(PLAN.items, 'Shortage', 'Consumable')).toEqual([])
    expect(statusesOf(PLAN.items)).toEqual(['Shortage', 'Order now', 'OK'])
    expect(statusesOf([{ ...BAR, status: 'Input missing' }])).toEqual(['Input missing', 'Shortage', 'Order now', 'OK'])
  })

  it("shows the model's final test, in a fixed order, with only the families planned", () => {
    const shown = accuracyRows(ACCURACY, ['Pumps'])
    expect(shown.map((r) => `${r.segment_type}:${r.segment}`)).toEqual(['OVERALL:all products', 'VOLUME_CLASS:high-volume', 'HORIZON:2', 'FAMILY:Pumps'])
    expect(shown.map(segmentText)).toEqual(['All products', 'Class: high-volume', 'Months ahead: 2', 'Family: Pumps'])
    // a table without a final test: every row
    expect(accuracyRows([ACCURACY[0]])).toHaveLength(1)
    expect(accuracyRows(null)).toEqual([])
  })

  it('the scenario sentence says the cases are not a range of the component (the same words as the server)', () => {
    expect(SCENARIO_NOTE).toBe(NOTE_TEXT)
  })
})

describe('Material planning: the plan', () => {
  it('says the BOM is synthetic, what the demand cases are and that the switch changes only the demand', async () => {
    await openPage()
    expect(notice()).toHaveTextContent('SYNTHETIC BOM')
    expect(notice()).toHaveTextContent('The bill of materials on this page is synthetic demonstration data.')
    expect(notice()).toHaveTextContent("Its components and quantities are project assumptions, not any real company's engineering data.")
    expect(notice()).toHaveTextContent('Items marked Synthetic were generated for this demo; items without the mark are existing stock items.')
    const scenario = screen.getByRole('region', { name: 'Demand scenario' })
    expect(scenario.querySelector('[data-materials-scenario-note]')).toHaveTextContent(NOTE_TEXT)
    expect(scenario).toHaveTextContent("They are not an 80 % range of a component's requirement")
    expect(scenario.querySelector('[data-materials-bom-note]')).toHaveTextContent(
      "The scenario changes only the demand. The BOM quantities are the same assumptions in all three, so the switch shows the demand forecast's uncertainty, not how sure the BOM is.")
    expect(scenario.querySelector('[data-materials-scenario-now]')).toHaveTextContent('Expected demand: Every product at its forecast.')
    expect(scenario).toHaveTextContent('Stock as of 31-Oct-2026 · demand forecast from data to 31-Oct-2026 · 2 calendar months (Nov 2026 – Dec 2026)')
    const buttons = within(screen.getByRole('group', { name: 'Demand scenario' })).getAllByRole('button')
    expect(buttons.map((b) => [b.textContent, b.getAttribute('aria-pressed')])).toEqual([['Lower demand', 'false'], ['Expected', 'true'], ['Higher demand', 'false']])
    expect(buttons[0]).toHaveAttribute('title', 'Every product at the lower bound of its own 80 % forecast range, all at the same time')
  })

  it('asks for the expected demand first and shows the summary tiles', async () => {
    const fetch = await openPage()
    expect(callsTo(fetch, '/api/materials?scenario=expected', 'GET')).toHaveLength(1)
    const tiles = [...screen.getByRole('list', { name: 'Plan summary' }).querySelectorAll('[data-tile]')].map((t) => t.getAttribute('data-tile'))
    expect(tiles).toEqual(['Products planned', 'Planned production', 'Components', 'Shortages', 'To order now', 'Overdue orders', 'Suggested purchase value'])
    expect(tile('Products planned')).toHaveTextContent('2')
    expect(tile('Planned production')).toHaveTextContent('1,440')
    expect(tile('Planned production')).toHaveTextContent('units to build, of 1,550 units of demand (after finished stock)')
    expect(tile('Components')).toHaveTextContent('4')
    expect(tile('Shortages')).toHaveTextContent('1')
    expect(tile('To order now')).toHaveTextContent('1')
    expect(tile('Overdue orders')).toHaveTextContent('1')
    expect(tile('Overdue orders')).toHaveTextContent('order-by date before the stock date')
    expect(tile('Suggested purchase value')).toHaveTextContent('INR 1,19,400')
    expect(document.querySelector('[data-materials-no-shortage]')).toBeNull()
  })

  it('says every input is there, how old the stock report is and what finished-goods stock exists', async () => {
    await openPage()
    const inputs = screen.getByRole('region', { name: 'Input checks' })
    expect(inputs.querySelector('[data-materials-inputs-ok]')).toHaveTextContent('Every required input is there.')
    expect(inputs.querySelector('[data-issue]')).toBeNull()
    expect(inputs.querySelector('[data-materials-stock-age]')).toHaveTextContent(
      'Stock date 31-Oct-2026 (the newest stock report): 0 days older than the data of the demand forecast (31-Oct-2026). A stock report more than 45 days older is treated as out of date.')
    expect(inputs.querySelector('[data-materials-finished-stock]')).toHaveTextContent('Finished-goods stock is in the stock report: 2 of the 2 products planned have a closing balance')
    expect(inputs.querySelector('[data-materials-skipped]')).toBeNull()
  })

  it('lists the products with their forecast, finished stock and planned production, and the forecast run', async () => {
    await openPage()
    const section = screen.getByRole('region', { name: 'Product demand and planned production' })
    expect(section).toHaveTextContent('Units per calendar month from the product demand forecast (Expected demand). Planned production = demand - finished stock - scheduled receipts.')
    const fact = (label: string) => section.querySelector(`[data-demand-fact="${label}"] dd`)
    expect(fact('Source')).toHaveTextContent('ml_demand_forecast (calendar months)')
    expect(fact('Model version')).toHaveTextContent('demand-1.0/2026-10')
    expect(fact('Trained on data to')).toHaveTextContent('31-Oct-2026')
    expect(fact('Newest data')).toHaveTextContent('31-Oct-2026')
    expect(fact('Forecast run')).toHaveTextContent('10-Dec-2026 12:05')
    expect(fact('Fallback rows')).toHaveTextContent('2 of 4')
    expect(section.querySelector('[data-materials-methods]')).toHaveTextContent(
      'Forecast methods of the rows used: Average of the last 6 months (2 rows); New product: shrunk to its family (2 rows).')
    const table = screen.getByRole('table', { name: 'Products planned' })
    expect(headsOf(table)).toEqual(['Finished product', 'Forecast method', 'Expected forecast', 'Demand planned', 'Finished stock',
      'Scheduled receipts', 'Stock used', 'Planned production', 'Months'])
    const [pump, motor] = cellsOf(table)
    expect(pump[0]).toContain('Gear pump GP-120')
    expect(pump[0]).toContain('SAP code FG01484 · Pumps')
    expect(pump[1]).toBe('Average of the last 6 monthsClass: high-volume')
    expect(pump.slice(2, 8)).toEqual(['1,240', '1,240', '100', '0', '100', '1,140'])
    expect(motor[1]).toBe('New product: shrunk to its familyFallback ruleClass: new')
    expect(motor.slice(2, 8)).toEqual(['310', '310', '5', '5', '10', '300'])
    expect(table.querySelectorAll('[data-fallback]')).toHaveLength(1)
  })

  it("a product's months show its forecast with the 80 % and 95 % range and the BOM revision", async () => {
    await openPage()
    expect(screen.queryByRole('table', { name: 'Months of FG01484' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show the months of FG01484' }))
    const months = screen.getByRole('table', { name: 'Months of FG01484' })
    expect(headsOf(months)).toEqual(['Month', 'Forecast', '80 % range', '95 % range', 'Demand planned', 'Scheduled receipts', 'Stock used', 'Planned production', 'BOM revision'])
    expect(cellsOf(months)).toEqual([
      ['Nov 2026', '500', '380 – 640', '300 – 720', '500', '0', '100', '400', 'A'],
      ['Dec 2026', '740', '590 – 910', '-', '740', '0', '0', '740', 'B'],
    ])
    expect(document.querySelector('[data-product-months="FG01484"]')).toHaveTextContent(
      "The ranges are this product's own forecast ranges for one month. They are targets, not guarantees, and they are never added up over products or months.")
    fireEvent.click(screen.getByRole('button', { name: 'Hide the months of FG01484' }))
    expect(screen.queryByRole('table', { name: 'Months of FG01484' })).not.toBeInTheDocument()
  })

  it("shows the demand model's final test and how often its ranges held", async () => {
    await openPage()
    const section = screen.getByRole('region', { name: 'How the demand model did in past tests' })
    expect(section).toHaveTextContent("A track record of past months, never a guarantee for a future month. It is about the product forecast, not about a component's requirement.")
    expect(section.querySelector('[data-materials-accuracy-note]')).toHaveTextContent('Final test: months that took no part in choosing the method (May 2026 – Oct 2026).')
    const accuracy = screen.getByRole('table', { name: 'Forecast accuracy' })
    expect(headsOf(accuracy)).toEqual(['Segment', 'Method', 'Values compared', 'Months', 'WAPE', 'Bias', 'MAE (units)'])
    expect(cellsOf(accuracy)).toEqual([
      ['All products', 'Selected system', '600', '6', '41.3 %', '-3.4 %', '3.88'],
      ['Class: high-volume', 'Average of the last 6 months', '300', '6', '28 %', '+2.5 %', '6.5'],
      ['Months ahead: 2', 'Selected system', '120', '5', '44.4 %', '+6 %', '4.2'],
      ['Family: Pumps', 'Selected system', '200', '6', '39 %', '0 %', '3'],
    ])
    const coverage = screen.getByRole('table', { name: 'Range coverage' })
    expect(headsOf(coverage)).toEqual(['Segment', 'Range target', 'Observed coverage', 'Where something sold', 'Tested', 'Months'])
    expect(cellsOf(coverage)).toEqual([
      ['All products', '80 %', '85 %', '71.5 %', '600', '6'],
      ['Class: new', '95 %', 'Too few tested', '-', '10', '3'],
    ])
  })

  it('without an evaluation of the model it says so instead of showing numbers', async () => {
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: { ...PLAN, model_performance: null } } })
    expect(document.querySelector('[data-materials-no-performance]')).toHaveTextContent(
      'No evaluation of the demand model is available, so its past accuracy cannot be shown here.')
    expect(screen.queryByRole('table', { name: 'Forecast accuracy' })).not.toBeInTheDocument()
  })

  it('lists the components in the order sent (most urgent first) with Buy / Make, reserved stock and overdue orders', async () => {
    await openPage()
    expect(codes()).toEqual(['RM-0001', 'PP-0002', 'ITM0003', 'MC-0021'])
    expect(rows().map((r) => r.querySelector('[data-status]')?.textContent)).toEqual(['Shortage', 'Order now', 'OK', 'OK'])
    expect(rows().map((r) => r.querySelector('[data-action]')?.textContent)).toEqual(['Buy', 'Buy', 'Buy', 'Make'])
    expect(headsOf(screen.getByRole('table', { name: 'Components' }))).toEqual([
      'Component', 'Status', 'Buy / Make', 'On hand', 'Reserved', 'Incoming', 'Requirement', 'Shortage', 'Suggested order', 'Order by', 'Supplier', 'Lead time',
    ])
    const bar = [...row('RM-0001').querySelectorAll('td')].map((td) => td.textContent)
    expect(bar[0]).toContain('Steel bar 40 mm')
    expect(bar[0]).toContain('Raw stock')
    expect(bar[0]).toContain('Substitute: RM-0009')
    expect(bar.slice(1)).toEqual(['Shortage', 'Buy', '250 kg', '20 kg', '50 kg', '1,109 kg', '829 kg', '950 kg', '10-Oct-2026Overdue', 'Synthetic Supplier 01', '21 days'])
    expect(row('RM-0001').querySelector('[data-overdue]')).toHaveTextContent('Overdue')
    const oil = [...row('ITM0003').querySelectorAll('td')].map((td) => td.textContent)
    expect(oil.slice(1)).toEqual(['OK', 'Buy', '500 L', '30 L', '100 L', '90 L', '-', '-', '-', '-', '7 days'])
    expect(row('PP-0002')).toHaveTextContent('1 day')
    expect(row('PP-0002').querySelector('[data-overdue]')).toBeNull()
    const rotor = [...row('MC-0021').querySelectorAll('td')].map((td) => td.textContent)
    expect(rotor.slice(1)).toEqual(['OK', 'Make', '10 pcs', '-', '0 pcs', '1,440 pcs', '-', 'Make 1,430 pcs', '-', '-', '-'])
    expect(within(row('RM-0001')).getByRole('link', { name: 'RM-0001 Steel bar 40 mm' })).toHaveAttribute('href', '/production?tab=materials&item=RM-0001')
  })

  it('marks the generated items "Synthetic", not the existing stock items', async () => {
    await openPage()
    expect(row('RM-0001').querySelector('[data-synthetic]')).toHaveTextContent('Synthetic')
    expect(row('PP-0002').querySelector('[data-synthetic]')).not.toBeNull()
    expect(row('ITM0003').querySelector('[data-synthetic]')).toBeNull()
  })

  it('filters the components by status', async () => {
    await openPage()
    const status = within(screen.getByRole('group', { name: 'Filter by status' }))
    expect(status.getAllByRole('button').map((b) => b.textContent)).toEqual(['All (4)', 'Shortage (1)', 'Order now (1)', 'OK (2)'])
    fireEvent.click(status.getByRole('button', { name: /Order now/ }))
    expect(codes()).toEqual(['PP-0002'])
    expect(status.getByRole('button', { name: /Order now/ })).toHaveAttribute('aria-pressed', 'true')
    expect(document.querySelector('[data-materials-count]')).toHaveTextContent('1 of 4 components')
    fireEvent.click(status.getByRole('button', { name: /All/ }))
    expect(codes()).toEqual(['RM-0001', 'PP-0002', 'ITM0003', 'MC-0021'])
    expect(document.querySelector('[data-materials-count]')).toHaveTextContent('4 components')
  })

  it('filters the components by item type, and with both filters; no match offers "Clear filters"', async () => {
    await openPage()
    const type = screen.getByRole('combobox', { name: 'Filter by item type' })
    expect(within(type).getAllByRole('option').map((o) => o.textContent)).toEqual(['All item types', 'Raw stock', 'Purchased part', 'Consumable', 'Machined component'])
    fireEvent.change(type, { target: { value: 'Consumable' } })
    expect(codes()).toEqual(['ITM0003'])
    const status = within(screen.getByRole('group', { name: 'Filter by status' }))
    expect(status.getAllByRole('button').map((b) => b.textContent)).toEqual(['All (1)', 'Shortage (0)', 'Order now (0)', 'OK (1)'])
    fireEvent.click(status.getByRole('button', { name: /Shortage/ }))
    expect(screen.queryByRole('table', { name: 'Components' })).not.toBeInTheDocument()
    expect(screen.getByText('No component matches these filters.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(codes()).toEqual(['RM-0001', 'PP-0002', 'ITM0003', 'MC-0021'])
  })

  it("lists the server's planning rules", async () => {
    await openPage()
    const rules = within(screen.getByRole('list', { name: 'Planning rules' })).getAllByRole('listitem')
    expect(rules.map((li) => li.textContent)).toEqual(PLAN.rules)
  })

  it('has no ready-made questions', async () => {
    await openPage()
    expect(screen.getByRole('region', { name: 'Material planning' }).textContent).not.toMatch(/\?/)
  })

  it('still shows a plan of the first contract (without the added fields)', async () => {
    const old = {
      ready: true, synthetic: true, error: null, scenario: 'expected', as_of: '2026-10-31', forecast_to: '2026-12-31', months: MONTHS,
      summary: { products: 1, components: 1, shortages: 0, order_now: 0, purchase_value_inr: 0 },
      products: [{ product_code: 'FG01484', description: 'Gear pump GP-120', family: 'Pumps', forecast_units: 1240 }],
      items: [{
        item_code: 'ITM0003', description: 'Cutting oil', item_type: 'Consumable', uom: 'L', supplier: null, lead_time_days: 7, safety_stock: 20,
        on_hand: 500, incoming: 100, requirement: 90, per_month: [], shortage_qty: 0, suggested_order_qty: 0, order_by_date: null,
        need_by_date: null, order_value_inr: 0, status: 'OK', synthetic: false,
      }],
    }
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: old } })
    expect(codes()).toEqual(['ITM0003'])
    expect(document.querySelectorAll('[data-tile]')).toHaveLength(5)
    expect(screen.queryByRole('region', { name: 'Input checks' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'How the demand model did in past tests' })).not.toBeInTheDocument()
    expect(cellsOf(screen.getByRole('table', { name: 'Products planned' }))[0].slice(2, 8)).toEqual(['-', '1,240', '-', '-', '-', '-'])
  })
})

describe('Material planning: the demand switch', () => {
  it('Higher demand asks again with ?scenario=high, the address follows and the plan changes', async () => {
    const fetch = openApp('/materials')
    await screen.findByRole('table', { name: 'Components' })
    fireEvent.click(screen.getByRole('button', { name: 'Higher demand' }))
    expect(where()).toBe('/production?tab=materials&scenario=high')
    await waitFor(() => expect(tile('Shortages')).toHaveTextContent('2'))
    expect(callsTo(fetch, '/api/materials?scenario=expected', 'GET')).toHaveLength(1)
    expect(callsTo(fetch, '/api/materials?scenario=high', 'GET')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Higher demand' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.querySelector('[data-materials-plan]')).toHaveAttribute('data-materials-plan', 'high')
    expect(document.querySelector('[data-materials-plan]')).not.toHaveAttribute('aria-busy')
    expect(cellsOf(screen.getByRole('table', { name: 'Products planned' }))[0].slice(2, 4)).toEqual(['1,240', '1,550'])
    expect(screen.getByRole('region', { name: 'Product demand and planned production' })).toHaveTextContent('(Higher demand)')
    expect(document.querySelector('[data-materials-scenario-now]')).toHaveTextContent(
      'Higher demand: Every product at the upper bound of its own 80 % forecast range, all at the same time.')
    expect(row('RM-0001')).toHaveTextContent('1,625 kg')
    expect(row('PP-0002').querySelector('[data-status]')).toHaveTextContent('Shortage')
    // the notes stay, and a component's link keeps the scenario
    expect(notice()).toBeInTheDocument()
    expect(document.querySelector('[data-materials-scenario-note]')).toHaveTextContent("They are not an 80 % range of a component's requirement")
    expect(within(row('RM-0001')).getByRole('link', { name: /RM-0001/ })).toHaveAttribute('href', '/production?tab=materials&item=RM-0001&scenario=high')
  })

  it('opens on the scenario of the address; Lower demand with nothing short says so', async () => {
    const fetch = openApp('/materials?scenario=low')
    expect(await screen.findByText(/No shortages in the Lower demand case/)).toBeInTheDocument()
    expect(callsTo(fetch, '/api/materials?scenario=low', 'GET')).toHaveLength(1)
    expect(callsTo(fetch, '/api/materials?scenario=expected', 'GET')).toHaveLength(0)
    expect(screen.getByRole('button', { name: 'Lower demand' })).toHaveAttribute('aria-pressed', 'true')
    expect(tile('Shortages')).toHaveTextContent('0')
    expect(rows().map((r) => r.querySelector('[data-status]')?.textContent)).toEqual(['OK', 'OK', 'OK', 'OK'])
    fireEvent.click(screen.getByRole('button', { name: 'Expected' }))
    expect(where()).toBe('/production?tab=materials')
    await waitFor(() => expect(tile('Shortages')).toHaveTextContent('1'))
    expect(screen.queryByText(/No shortages in the/)).not.toBeInTheDocument()
  })
})

describe('Material planning: one component', () => {
  it('a click opens its numbers, with reserved and usable stock and the overdue order', async () => {
    const fetch = openApp('/materials')
    fireEvent.click(await screen.findByRole('link', { name: 'RM-0001 Steel bar 40 mm' }))
    expect(where()).toBe('/production?tab=materials&item=RM-0001')
    const item = await screen.findByRole('region', { name: 'Component' })
    expect(callsTo(fetch, '/api/materials?item=RM-0001&scenario=expected', 'GET')).toHaveLength(1)
    expect(notice()).toBeInTheDocument()
    expect(within(item).getByRole('heading', { level: 2, name: 'Steel bar 40 mm' })).toBeInTheDocument()
    expect(item).toHaveTextContent('RM-0001 · Raw stock · unit kg · Expected demand')
    expect(item.querySelector('[data-status]')).toHaveTextContent('Shortage')
    expect(item.querySelector('[data-action]')).toHaveTextContent('Buy')
    expect(item.querySelector('[data-synthetic]')).toHaveTextContent('Synthetic')
    expect(item.querySelector('[data-item-blocked]')).toBeNull()
    const fact = (label: string) => item.querySelector(`[data-fact="${label}"] dd`)
    expect(fact('On hand')).toHaveTextContent('250 kg')
    expect(fact('Reserved')).toHaveTextContent('20 kg')
    expect(fact('Usable')).toHaveTextContent('230 kg')
    expect(fact('Incoming')).toHaveTextContent('50 kg')
    expect(fact('Safety stock')).toHaveTextContent('100 kg')
    expect(fact('Requirement')).toHaveTextContent('1,109 kg')
    expect(fact('Shortage')).toHaveTextContent('829 kg')
    expect(fact('Suggested order')).toHaveTextContent('950 kg')
    expect(fact('Order by')).toHaveTextContent('10-Oct-2026Overdue')
    expect(fact('Needed by')).toHaveTextContent('31-Oct-2026')
    expect(fact('Lead time')).toHaveTextContent('21 days')
    expect(fact('Supplier')).toHaveTextContent('Synthetic Supplier 01')
    expect(fact('Unit cost')).toHaveTextContent('INR 120')
    expect(fact('Order value')).toHaveTextContent('INR 1,14,000')
    expect(item.querySelector('[data-item-orders-note]')).toHaveTextContent(
      'The suggested order is the sum of 2 orders, one per month; Order by and Needed by are those of the first one.')

    const months = screen.getByRole('table', { name: 'Month by month' })
    expect(headsOf(months)).toEqual(['Month', 'Requirement', 'Incoming', 'Projected stock', 'Shortage'])
    expect(cellsOf(months)).toEqual([
      ['Nov 2026', '400 kg', '50 kg', '0 kg', '120 kg'],
      ['Dec 2026', '709 kg', '0 kg', '0 kg', '709 kg'],
    ])

    const subs = screen.getByRole('table', { name: 'Substitutes' })
    expect(cellsOf(subs)).toEqual([['RM-0009Steel bar 42 mm', '300 kg', '1', '180 kg', '180 kg']])
    expect(screen.getByRole('region', { name: 'Substitutes' })).toHaveTextContent('The plan does not switch to a substitute by itself - that is a decision for a person.')
    expect(within(subs).getByRole('link', { name: 'RM-0009' })).toHaveAttribute('href', '/production?tab=materials&item=RM-0009')

    const used = within(screen.getByRole('table', { name: 'Used in' })).getAllByRole('row').slice(1)
    expect(headsOf(screen.getByRole('table', { name: 'Used in' }))).toEqual(['Finished product', 'Qty per unit', 'Demand planned', 'Planned production', 'Requirement', 'BOM path'])
    expect(used).toHaveLength(2)
    const cells = [...used[0].querySelectorAll('td')]
    expect(cells[0]).toHaveTextContent('Gear pump GP-120')
    expect(cells[0]).toHaveTextContent('SAP code FG01484')
    expect(cells.slice(1, 5).map((td) => td.textContent)).toEqual(['0.85 kg', '1,240', '1,140', '969 kg'])
    expect(within(cells[5]).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['FG01484', 'SA-0010', 'MC-0021', 'RM-0001'])
    expect(within(used[1]).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['FG00006', 'MC-0033', 'RM-0001'])
    expect(used[1].querySelector('[data-qty-change]')).toHaveTextContent('0.52 per unit from Dec 2026')
    expect(screen.getByRole('region', { name: 'Used in' })).toHaveTextContent('come from the synthetic bill of materials')

    // the switch works here too; "Components" goes back to the list, keeping the scenario
    fireEvent.click(screen.getByRole('button', { name: 'Higher demand' }))
    expect(where()).toBe('/production?tab=materials&item=RM-0001&scenario=high')
    await waitFor(() => expect(document.querySelector('[data-fact="Requirement"] dd')).toHaveTextContent('1,625 kg'))
    expect(callsTo(fetch, '/api/materials?item=RM-0001&scenario=high', 'GET')).toHaveLength(1)
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Material planning path' })).getByRole('link', { name: 'Components' }))
    expect(where()).toBe('/production?tab=materials&scenario=high')
    expect(await screen.findByRole('table', { name: 'Components' })).toBeInTheDocument()
  })

  it('explains the recommendation step by step: demand, finished stock, production, BOM, stock, net requirement, orders', async () => {
    openApp('/production?tab=materials&item=RM-0001')
    const steps = await screen.findByRole('region', { name: 'Step by step' })
    expect(within(steps).getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual([
      '1. Product demand, finished stock and planned production',
      '2. Bill of materials: quantity per product unit',
      '3. Stock, reserved stock and incoming supply',
      '4. Net requirement, month by month',
      '5. Suggested orders and order-by dates',
    ])

    // 1: the forecast row and its range -> finished stock -> planned production
    const motor = steps.querySelector('[data-demand-product="FG00006"]') as HTMLElement
    expect(motor).toHaveTextContent('Hydraulic motor HM-346-1B · SAP code FG00006 · method: New product: shrunk to its family (fallback rule) · model version demand-1.0/2026-10')
    expect(motor).toHaveTextContent('finished stock 5 · scheduled receipts 5 · open customer orders 0 (already part of the forecast, not taken off again)')
    const demand = screen.getByRole('table', { name: 'Demand of FG01484' })
    expect(headsOf(demand)).toEqual(['Month', 'Forecast', '80 % range', 'Demand planned', 'Scheduled receipts', 'Finished stock used', 'Planned production', 'BOM revision', 'Forecast row'])
    expect(cellsOf(demand)).toEqual([
      ['Nov 2026', '500', '380 – 640', '500', '0', '100', '400', 'A', '11'],
      ['Dec 2026', '740', '590 – 910', '740', '0', '0', '740', 'B', '12'],
    ])

    // 2: the path, the revision and scrap of every level, and planned production x quantity = requirement
    const pump = steps.querySelector('[data-bom-path="FG01484"]') as HTMLElement
    expect(within(pump).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['FG01484', 'SA-0010', 'MC-0021', 'RM-0001'])
    expect(pump.querySelector('[data-qty-per-unit]')).toHaveTextContent('Quantity per product unit: 0.85 kg')
    expect(pump.querySelector('[data-qty-change]')).toBeNull()
    expect(cellsOf(screen.getByRole('table', { name: 'BOM levels from FG01484' }))).toEqual([
      ['FG01484', 'SA-0010', 'A', '1', '0 %', '1'],
      ['SA-0010', 'MC-0021', 'A', '1', '0 %', '1'],
      ['MC-0021', 'RM-0001', 'A', '0.8173', '4 %', '0.85'],
    ])
    expect(cellsOf(screen.getByRole('table', { name: 'Requirement from FG01484' }))).toEqual([
      ['Nov 2026', '400', '0.85', '340 kg', '0 kg', '340 kg', 'A › A › A'],
      ['Dec 2026', '740', '0.85', '629 kg', '0 kg', '629 kg', 'B › A › A'],
    ])
    expect(cellsOf(screen.getByRole('table', { name: 'Requirement from FG00006' }))[0]).toEqual(['Nov 2026', '140', '0.5', '70 kg', '10 kg', '60 kg', 'A › A'])
    expect(steps.querySelector('[data-bom-path="FG00006"] [data-qty-change]')).toHaveTextContent('Changes with a later BOM revision: 0.52 per unit from Dec 2026')

    // 3: stock on hand - reserved = usable, and the planning data
    const fact = (label: string) => steps.querySelector(`[data-fact="${label}"] dd`)
    expect(fact('Stock on hand')).toHaveTextContent('250 kg')
    expect(fact('Reserved stock')).toHaveTextContent('20 kg')
    expect(fact('Usable stock')).toHaveTextContent('230 kg')
    expect(fact('Incoming supply')).toHaveTextContent('50 kg')
    expect(fact('Safety stock level')).toHaveTextContent('100 kg')
    expect(fact('Minimum order')).toHaveTextContent('100 kg')
    expect(fact('Order multiple')).toHaveTextContent('50 kg')
    expect(fact('Supplier lead time')).toHaveTextContent('21 days')
    expect(fact('Make time above')).toHaveTextContent('10 days')
    expect(fact('Stock date')).toHaveTextContent('31-Oct-2026')

    // 4: month by month; the two requirements of step 2 (340 + 60, 629 + 80) are the requirement here
    const net = screen.getByRole('table', { name: 'Net requirement' })
    expect(headsOf(net)).toEqual(['Month', 'Stock at start', 'Incoming', 'Requirement', 'Safety stock', 'Net requirement', 'Suggested order', 'Stock at end', 'Short without an order'])
    expect(cellsOf(net)).toEqual([
      ['Nov 2026', '230 kg', '50 kg', '400 kg', '100 kg', '220 kg', '250 kg', '130 kg', '120 kg'],
      ['Dec 2026', '130 kg', '0 kg', '709 kg', '100 kg', '679 kg', '700 kg', '121 kg', '709 kg'],
    ])

    // 5: one order per month with its dates
    const orders = screen.getByRole('table', { name: 'Suggested orders' })
    expect(headsOf(orders)).toEqual(['For month', 'Quantity', 'Needed by', 'Order by', 'Value'])
    expect(cellsOf(orders)).toEqual([
      ['Nov 2026', '250 kg', '31-Oct-2026', '10-Oct-2026Overdue', 'INR 30,000'],
      ['Dec 2026', '700 kg', '21-Nov-2026', '31-Oct-2026', 'INR 84,000'],
    ])

    const checks = within(screen.getByRole('list', { name: 'The numbers add up' })).getAllByRole('listitem')
    expect(checks.map((li) => li.getAttribute('data-check'))).toEqual(['ok', 'ok', 'ok'])
    expect(checks[0]).toHaveTextContent('Adds up: For every product and month: demand - finished stock used = planned production.')
  })

  it('a check that fails is said, not hidden', async () => {
    const broken = { ...DETAIL, drilldown: { ...DETAIL.drilldown!, checks: [{ text: 'The suggested orders of the months add up to the suggested order quantity.', ok: false }] } }
    openApp('/materials?item=RM-0001', { ...REPLIES, '/api/materials?item=RM-0001&scenario=expected': { body: broken } })
    const checks = await screen.findByRole('list', { name: 'The numbers add up' })
    expect(within(checks).getByRole('listitem')).toHaveAttribute('data-check', 'failed')
    expect(checks).toHaveTextContent('Does not add up: The suggested orders of the months add up to the suggested order quantity.')
  })

  it('a made item shows the quantity to make and no purchase', async () => {
    openApp('/materials?item=MC-0021')
    const item = await screen.findByRole('region', { name: 'Component' })
    expect(item.querySelector('[data-action]')).toHaveTextContent('Make')
    expect(item.querySelector('[data-fact="To make"] dd')).toHaveTextContent('1,430 pcs')
    expect(item.querySelector('[data-fact="Suggested order"]')).toBeNull()
    expect(item.querySelector('[data-fact="Order by"]')).toBeNull()
    expect(cellsOf(screen.getByRole('table', { name: 'Month by month' }))).toEqual([
      ['Nov 2026', '540 pcs', '0 pcs', '0 pcs', '530 pcs'],
      ['Dec 2026', '900 pcs', '0 pcs', '0 pcs', '900 pcs'],
    ])
    const steps = screen.getByRole('region', { name: 'Step by step' })
    expect(steps).toHaveTextContent('A made item is built lot for lot in the month it is needed')
    expect(steps.querySelector('[data-step="orders"]')).toBeNull()
    expect(screen.queryByRole('table', { name: 'Net requirement' })).not.toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'The numbers add up' })).getByRole('listitem')).toHaveAttribute('data-check', 'not-applicable')
  })

  it('an existing stock item has no Synthetic mark; one that nothing uses says so; no drilldown in the reply is no crash', async () => {
    openApp('/materials?item=ITM0003')
    const item = await screen.findByRole('region', { name: 'Component' })
    expect(item.querySelector('[data-synthetic]')).toBeNull()
    expect(item).toHaveTextContent('Existing stock item')
    expect(item.querySelector('[data-fact="Shortage"] dd')).toHaveTextContent('None')
    expect(item.querySelector('[data-fact="Supplier"] dd')).toHaveTextContent('-')
    expect(item.querySelector('[data-fact="Order by"] dd')).toHaveTextContent('-')
    expect(screen.getByText('No finished product in the plan uses this component.')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Step by step' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Substitutes' })).not.toBeInTheDocument()
  })

  it('an unknown component shows the server message', async () => {
    openApp('/materials?item=NOPE', { ...REPLIES, '/api/materials?item=NOPE&scenario=expected': { status: 404, body: { detail: 'NOPE is not a component of the material plan.' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('NOPE is not a component of the material plan.')
    expect(screen.queryByRole('region', { name: 'Component' })).not.toBeInTheDocument()
  })

  it('a component reply with an error sentence shows it', async () => {
    openApp('/materials?item=RM-0001', { ...REPLIES, '/api/materials?item=RM-0001&scenario=expected': { body: { item: null, used_in: [], error: 'The bill of materials cannot be read right now.' } } })
    expect(await screen.findByRole('alert')).toHaveTextContent('The bill of materials cannot be read right now.')
  })
})

describe('Material planning: missing inputs', () => {
  const EMPTY: MaterialPlan = {
    ready: false, synthetic: true, error: null, scenario: 'expected', as_of: null, forecast_to: null, months: [],
    summary: { products: 0, components: 0, shortages: 0, order_now: 0, purchase_value_inr: 0 }, products: [], items: [],
  }
  const NO_FORECAST = 'The product demand forecast (ml_demand_forecast, units per calendar month) is not there yet. Without it there is no demand '
    + 'to plan for, so no requirement and no order is shown. The sales-month forecast (21st to 20th) is not used in its place.'
  const STALE = 'The stock report (2026-07-31) is 92 days older than the data of the demand forecast (2026-10-31); over 45 days it is treated '
    + 'as out of date. Requirements are shown, but no shortage and no order is suggested until a newer stock report is loaded.'
  const noOrder = (i: MaterialItem, code: string, text: string): MaterialItem => ({
    ...i, status: 'Input missing', shortage_qty: 0, suggested_order_qty: 0, order_by_date: null, need_by_date: null, order_value_inr: 0,
    order_overdue: false, orders: [], blocked: [{ code, text }],
    per_month: i.per_month.map((m) => ({ ...m, shortage: 0, net_requirement: 0, planned_order: 0 })),
  })

  it('no demand forecast: says so in the server\'s words and shows no plan at all', async () => {
    const reply = { ...EMPTY, inputs: { ok: false, issues: [{ code: 'missing_forecast', severity: 'blocking', text: NO_FORECAST }], stock: null, finished_stock: null } }
    fakeFetch({ '/api/materials?scenario=expected': { body: reply } })
    renderAt('/materials', <MaterialsPage />)
    expect(await screen.findByRole('heading', { level: 2, name: 'No material plan yet' })).toBeInTheDocument()
    const card = document.querySelector('[data-materials-empty]') as HTMLElement
    expect(card).toHaveTextContent('A required input is missing, so no requirement and no purchase recommendation is shown.')
    const issue = within(screen.getByRole('list', { name: 'Missing inputs' })).getByRole('listitem')
    expect(issue).toHaveAttribute('data-issue', 'missing_forecast')
    expect(issue).toHaveTextContent(`Input missing${NO_FORECAST}`)
    expect(notice()).toBeInTheDocument()
    expect(document.querySelector('[data-tile]')).toBeNull()
    expect(document.querySelector('[data-materials-no-shortage]')).toBeNull()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Components' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Product demand and planned production' })).not.toBeInTheDocument()
  })

  it('no demand forecast: a component address shows the same state, never a recommendation', async () => {
    const reply = { ...EMPTY, inputs: { ok: false, issues: [{ code: 'missing_forecast', severity: 'blocking', text: NO_FORECAST }], stock: null, finished_stock: null } }
    const fetch = openApp('/materials?item=RM-0001', { '/api/me': { body: ASHA }, '/api/materials?scenario=expected': { body: reply } })
    expect(await screen.findByText(NO_FORECAST)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Component' })).not.toBeInTheDocument()
    expect(callsTo(fetch, '/api/materials?item=RM-0001&scenario=expected', 'GET')).toHaveLength(0)
  })

  it('ready false without a reason: says the pilot data has not been generated yet, with no numbers', async () => {
    fakeFetch({ '/api/materials?scenario=expected': { body: EMPTY } })
    renderAt('/materials', <MaterialsPage />)
    expect(await screen.findByText(/The pilot data has not been generated yet/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'No material plan yet' })).toBeInTheDocument()
    expect(document.querySelector('[data-tile]')).toBeNull()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect((document.querySelector('[data-materials-empty]') as HTMLElement).textContent).not.toMatch(/\d/)
  })

  it('ready false with a summary left out still shows the note, not a crash', async () => {
    fakeFetch({ '/api/materials?scenario=expected': { body: { ready: false, synthetic: true, error: null } } })
    renderAt('/materials', <MaterialsPage />)
    expect(await screen.findByText(/The pilot data has not been generated yet/)).toBeInTheDocument()
  })

  it('a stale stock report: requirements stay, but no shortage, no order and no "nothing is short" claim', async () => {
    const stale: MaterialPlan = {
      ...PLAN,
      summary: { ...PLAN.summary!, shortages: 0, order_now: 0, overdue: 0, blocked: 3, purchase_value_inr: 0 },
      inputs: {
        ok: false, issues: [{ code: 'stale_stock', severity: 'blocking', text: STALE }],
        stock: { as_of: '2026-07-31', from_stock_report: true, forecast_date: '2026-10-31', days_older_than_forecast: 92, stale: true, stale_after_days: 45, age_days_today: 132 },
        finished_stock: PLAN.inputs!.finished_stock,
      },
      items: [...[BAR, SEAL, OIL].map((i) => noOrder(i, 'stale_stock', 'The stock report is too old for this forecast.')), ROTOR],
    }
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: stale } })
    const inputs = screen.getByRole('region', { name: 'Input checks' })
    expect(inputs.querySelector('[data-materials-inputs-blocking]')).toHaveTextContent(
      'A required input is missing. No purchase recommendation is shown where it is needed.')
    expect(inputs.querySelector('[data-issue="stale_stock"]')).toHaveTextContent(`Input missing${STALE}`)
    expect(inputs.querySelector('[data-materials-inputs-ok]')).toBeNull()
    expect(inputs.querySelector('[data-materials-stock-age]')).toHaveTextContent('92 days older than the data of the demand forecast (31-Oct-2026)')
    expect(tile('Input missing')).toHaveTextContent('3')
    expect(tile('Input missing')).toHaveTextContent('components with no recommendation shown')
    expect(tile('Suggested purchase value')).toHaveTextContent('INR 0')
    expect(document.querySelector('[data-materials-no-shortage]')).toBeNull()
    const bar = [...row('RM-0001').querySelectorAll('td')].map((td) => td.textContent)
    expect(bar[1]).toBe('Input missingThe stock report is too old for this forecast.')
    expect(bar.slice(6, 10)).toEqual(['1,109 kg', '-', 'None - input missing', '-'])
    expect(row('RM-0001').querySelector('[data-overdue]')).toBeNull()
    expect(row('MC-0021').querySelector('[data-status]')).toHaveTextContent('OK')
    const status = within(screen.getByRole('group', { name: 'Filter by status' }))
    expect(status.getAllByRole('button').map((b) => b.textContent)).toEqual(['All (4)', 'Input missing (3)', 'Shortage (0)', 'Order now (0)', 'OK (1)'])
    fireEvent.click(status.getByRole('button', { name: /Input missing/ }))
    expect(codes()).toEqual(['RM-0001', 'PP-0002', 'ITM0003'])
  })

  it('a product without a BOM and a component missing from the item master are named', async () => {
    const NO_BOM = 'No bill of materials is effective for this product in a month it must be built, so its components are not in the plan. '
      + 'Components it shares with other products are understated.'
    const NO_ITEM = 'This component is in a bill of materials but not in the item master, so its unit, supplier and lead time are unknown.'
    const plan: MaterialPlan = {
      ...PLAN,
      summary: { ...PLAN.summary!, blocked: 1 },
      inputs: {
        ...PLAN.inputs!, ok: false,
        issues: [
          { code: 'product_missing_bom', severity: 'blocking', text: NO_BOM, products: ['FG00006'] },
          { code: 'missing_item', severity: 'blocking', text: NO_ITEM, items: ['PP-0002'] },
          { code: 'product_no_range', severity: 'warning', text: 'No forecast range for this product in some months: the expected forecast is used there in the lower and the higher demand case.', products: ['FG01484'] },
          { code: 'outside_scope', severity: 'info', text: 'Only the products with a bill of materials are planned.' },
        ],
      },
      months_skipped: ['Oct 2026'],
      products: [PLAN.products[0], { ...PLAN.products[1], issues: [{ code: 'product_missing_bom', text: NO_BOM }] }],
      items: [BAR, noOrder(SEAL, 'missing_item', NO_ITEM), OIL, ROTOR],
    }
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: plan } })
    const issues = within(screen.getByRole('list', { name: 'Input checks' })).getAllByRole('listitem')
    expect(issues.map((li) => [li.getAttribute('data-issue'), li.getAttribute('data-severity')])).toEqual([
      ['product_missing_bom', 'blocking'], ['missing_item', 'blocking'], ['product_no_range', 'warning'], ['outside_scope', 'info']])
    expect(issues[0]).toHaveTextContent(`Input missing${NO_BOM}`)
    expect(issues[0].querySelector('[data-issue-products]')).toHaveTextContent('Products: FG00006')
    expect(issues[1].querySelector('[data-issue-items]')).toHaveTextContent('Items: PP-0002')
    expect(issues[2]).toHaveTextContent('Check')
    expect(issues[3]).toHaveTextContent('Note')
    expect(document.querySelector('[data-materials-skipped]')).toHaveTextContent('Not planned again, because the month ended on or before the stock date: Oct 2026.')
    expect(document.querySelector('tr[data-product="FG00006"] [data-product-issue="product_missing_bom"]')).toHaveTextContent(NO_BOM)
    expect(row('PP-0002').querySelector('[data-status]')).toHaveTextContent('Input missing')
    expect(row('PP-0002').querySelector('[data-suggested]')).toHaveTextContent('None - input missing')
    expect(row('RM-0001').querySelector('[data-suggested]')).toHaveTextContent('950 kg')
  })

  it('a component with a missing input shows why and no recommendation', async () => {
    const NO_PLANNING = 'No planning data (supplier lead time, safety stock, lot size) for this item.'
    const blocked = noOrder(SEAL, 'missing_planning', NO_PLANNING)
    const detail: MaterialItemDetail = {
      item: blocked, used_in: [], error: null,
      drilldown: { ...ROTOR_DETAIL.drilldown!, stock: { ...DETAIL.drilldown!.stock, lead_time_days: null } },
    }
    openApp('/materials?item=PP-0002', { ...REPLIES, '/api/materials?item=PP-0002&scenario=expected': { body: detail } })
    const item = await screen.findByRole('region', { name: 'Component' })
    expect(item.querySelector('[data-status]')).toHaveTextContent('Input missing')
    const box = item.querySelector('[data-item-blocked]') as HTMLElement
    expect(box).toHaveTextContent('No recommendation is shown for this item: a required input is missing.')
    expect(within(box).getByRole('listitem')).toHaveTextContent(NO_PLANNING)
    expect(item.querySelector('[data-fact="Suggested order"] dd')).toHaveTextContent('None')
    expect(item.querySelector('[data-fact="Shortage"] dd')).toHaveTextContent('None')
    expect(item.querySelector('[data-fact="Order by"] dd')).toHaveTextContent('-')
    const steps = screen.getByRole('region', { name: 'Step by step' })
    expect(steps.querySelector('[data-step="netting"]')).toHaveTextContent('No net requirement is worked out: a required input is missing.')
    expect(steps.querySelector('[data-step="orders"]')).toHaveTextContent('No order is suggested: a required input is missing.')
    expect(screen.queryByRole('table', { name: 'Suggested orders' })).not.toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Net requirement' })).not.toBeInTheDocument()
  })
})

describe('Material planning: failures', () => {
  it("the reply's error sentence is shown in the red box", async () => {
    const body = { ready: false, synthetic: true, error: 'The material planning tables cannot be read right now.', scenario: 'expected', months: [], products: [], items: [], summary: null }
    fakeFetch({ '/api/materials?scenario=expected': { body } })
    renderAt('/materials', <MaterialsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The material planning tables cannot be read right now.')
    expect(screen.queryByText(/has not been generated yet/)).not.toBeInTheDocument()
    expect(document.querySelector('[data-tile]')).toBeNull()
  })

  it('a failed call shows the red box, and Try again asks again', async () => {
    const fetch = fakeFetch({ '/api/materials?scenario=expected': { status: 503, body: { detail: 'The material plan is not available right now.' } } })
    renderAt('/materials', <MaterialsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('The material plan is not available right now.')
    expect(notice()).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(callsTo(fetch, '/api/materials?scenario=expected', 'GET')).toHaveLength(2))
  })

  it('shows "Loading…" until the plan comes', async () => {
    fakeFetch(REPLIES)
    renderAt('/materials', <MaterialsPage />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading…')
    expect(notice()).toBeInTheDocument()
    await screen.findByRole('table', { name: 'Components' })
    expect(screen.queryByText('Loading…')).not.toBeInTheDocument()
  })
})

// 14-Dec: Material planning is the Production page's Material plan tab - no menu item of its own; the old address
// goes on there (in place of it: Back does not come back to /materials)
describe('Material planning: the Production page', () => {
  it('has no menu item of its own: /materials opens the Material plan tab of Production, lit in the menu', async () => {
    openApp('/materials?item=RM-0001&scenario=high')
    await waitFor(() => expect(where()).toBe('/production?tab=materials&item=RM-0001&scenario=high'))
    const link = await screen.findByRole('link', { name: 'Production' }, { timeout: 4000 })
    expect(link).toHaveAttribute('href', '/production')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(screen.queryByRole('link', { name: 'Material planning' })).not.toBeInTheDocument()
    expect(within(screen.getByRole('group', { name: 'Intelligence' })).getByRole('link', { name: 'Production' })).toBe(link)
    expect(screen.getByRole('heading', { level: 1, name: 'Production' })).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('Production · SS Manufacturing'))
    expect(screen.getByRole('link', { name: 'Material plan' })).toHaveAttribute('aria-current', 'page')
    expect(await screen.findByRole('region', { name: 'Component' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Higher demand' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('/materials alone opens the plan', async () => {
    openApp('/materials')
    await waitFor(() => expect(where()).toBe('/production?tab=materials'))
    expect(await screen.findByRole('table', { name: 'Components' })).toBeInTheDocument()
    expect(notice()).toBeInTheDocument()
  })
})

describe('Material planning: long lists (14-Dec, about 1,100 products)', () => {
  const many = <T,>(n: number, make: (i: number) => T) => Array.from({ length: n }, (_, i) => make(i + 1))
  const BIG: MaterialPlan = {
    ...PLAN,
    products: many(60, (i) => ({ ...PLAN.products[0], product_code: `FG${String(i).padStart(5, '0')}`, description: `Trochoid pump ${i}` })),
    items: many(130, (i) => ({ ...BAR, item_code: `RM${String(i).padStart(4, '0')}`, description: `Rotor ${i}` })),
  }
  const productRows = () => document.querySelectorAll('table[aria-label="Products planned"] > tbody > tr[data-product]').length

  it('shows the first rows, more on request, and a search box for each list', async () => {
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: BIG } })
    expect(productRows()).toBe(50)
    expect(rows()).toHaveLength(100)
    expect(document.querySelector('[data-show-more="products"]')).toHaveTextContent('Showing 50 of 60 products.')
    fireEvent.click(screen.getByRole('button', { name: 'Show 10 more' }))
    expect(productRows()).toBe(60)
    expect(document.querySelector('[data-show-more="products"]')).toBeNull()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search products (code or name)' }), { target: { value: 'pump 1' } })
    expect(productRows()).toBe(11)                                    // pump 1, 10 - 19
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search products (code or name)' }), { target: { value: 'nothing like it' } })
    expect(screen.getByText('No product matches this search.')).toBeInTheDocument()
    expect(document.querySelector('[data-show-more="components"]')).toHaveTextContent('Showing 100 of 130 components.')
    fireEvent.click(screen.getByRole('button', { name: 'Show 30 more' }))
    expect(rows()).toHaveLength(130)
    const search = screen.getByRole('searchbox', { name: 'Search components (code or name)' })
    fireEvent.change(search, { target: { value: 'rm0007' } })
    expect(codes()).toEqual(['RM0007'])
    fireEvent.change(search, { target: { value: 'zzz' } })
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(rows()).toHaveLength(100)
  })

  it('a short list has no search box and no button', async () => {
    await openPage()
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument()
    expect(document.querySelector('[data-show-more]')).toBeNull()
  })
})

describe('Material planning: a product that never sold (14-Dec)', () => {
  it('shows its note in the muted colour, not as a warning', async () => {
    const text = 'Never sold (no invoice line in the data), so the demand forecast has no row for it and no demand is planned for it. Nothing is missing: there is no demand to plan.'
    const plan: MaterialPlan = {
      ...PLAN,
      products: [PLAN.products[0], { ...PLAN.products[1], issues: [{ code: 'product_never_sold', text }], per_month: [] }],
      inputs: { ...PLAN.inputs!, issues: [{ code: 'product_never_sold', severity: 'info', text, products: ['FG00006'] }] },
    }
    await openPage({ ...REPLIES, '/api/materials?scenario=expected': { body: plan } })
    const note = document.querySelector('[data-product-issue="product_never_sold"]') as HTMLElement
    expect(note).toHaveTextContent('Never sold (no invoice line in the data)')
    expect(note).toHaveClass('text-muted-foreground')
    expect(note).not.toHaveClass('text-warning')
    expect(document.querySelector('[data-materials-inputs-blocking]')).toBeNull()
  })
})
