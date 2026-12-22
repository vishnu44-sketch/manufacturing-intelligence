// 21-Dec: the Data Catalog page's saved replies (/api/catalog/..., the shapes of portal/catalog_om.py). Only the office
// service names (oracle_consumer_goods, airflow_consumer_goods, consumer_goods_files, powerbi_pbit_consumer_goods)
// are real names; the tables, rules and files are made up.
import type {
  CatalogColumnLineage, CatalogLineage, ColumnLineageColumn, ColumnLineageNode, ColumnRuleRef, CatalogOverview, CatalogQuality, CatalogRule, CatalogRuleDetail, CatalogTableDetail, CatalogTableSummary,
  CatalogTables,
} from '../catalogTypes'
import type { Replies } from './fakeFetch'

export const SCHEMA = 'oracle_consumer_goods.default.VISHNU_AROHA26'
export const fqn = (name: string) => `${SCHEMA}.${name}`
const OK = { connected: true, state: 'connected' as const, error: null }

export const OVERVIEW: CatalogOverview = {
  ...OK,
  services: [
    { name: 'oracle_consumer_goods', kind: 'database', service_type: 'Oracle', description: '', assets: 6 },
    { name: 'airflow_consumer_goods', kind: 'pipeline', service_type: 'Airflow', description: '', assets: 1 },
    { name: 'consumer_goods_files', kind: 'storage', service_type: 'CustomStorage', description: '', assets: 5 },
    { name: 'powerbi_pbit_consumer_goods', kind: 'dashboard', service_type: 'PowerBI', description: '', assets: 2 },
  ],
  tables: { total: 6, bronze: 1, silver: 2, gold: 3, other: 0 },
  rules: { total: 3, passed: 1, failed: 1, other: 1 },
  last_run: { pipeline: 'consumer_goods_pipeline', status: 'Successful', at: '2026-12-20T08:00:00+00:00' },
  pipelines: [{ fqn: 'airflow_consumer_goods.consumer_goods_pipeline', name: 'consumer_goods_pipeline', service: 'airflow_consumer_goods', status: 'Successful', at: '2026-12-20T08:00:00+00:00', tasks: 3 }],
  dashboards: [{ fqn: 'powerbi_pbit_consumer_goods.Sales Overview', name: 'Sales Overview', service: 'powerbi_pbit_consumer_goods', charts: 3 }],
  notes: [],
  as_of: '2026-12-21T10:00:00+00:00',
}

const rule = (name: string, table: string, column: string, status: CatalogRule['status'], message = '', failed: number | null = null): CatalogRule => ({
  id: `tc-${name}`, fqn: `${fqn(table)}.${column ? `${column}.` : ''}${name}`, name, title: name.replace(/_/g, ' '),
  description: '', table: fqn(table), table_name: table, column, test_type: 'columnValuesToBeBetween', status,
  last_run: status === 'not_run' ? null : '2026-12-20T08:05:00+00:00', message, failed_rows: failed, passed_rows: 100, failed_pct: null,
})

export const FAILED_RULE = rule('quantity_between', 'FCT_SALES', 'QUANTITY', 'failed', 'Found 7 values outside 1..1000.', 7)
export const PASSED_RULE = rule('order_id_not_null', 'SLV_SALES_CLEAN', 'ORDER_ID', 'passed', 'Found 0 null values.')
export const NOT_RUN_RULE = rule('row_count_check', 'DIM_PRODUCT', '', 'not_run')

export const QUALITY: CatalogQuality = { ...OK, status: 'all', rules: [FAILED_RULE, NOT_RUN_RULE, PASSED_RULE], counts: { total: 3, passed: 1, failed: 1, other: 1 } }

export const RULE_DETAIL: CatalogRuleDetail = {
  ...OK,
  rule: FAILED_RULE,
  history: [
    { at: '2026-12-20T08:05:00+00:00', status: 'failed', message: 'Found 7 values outside 1..1000.', failed_rows: 7, passed_rows: 100 },
    { at: '2026-12-19T08:05:00+00:00', status: 'failed', message: 'Found 3 values outside 1..1000.', failed_rows: 3, passed_rows: 104 },
    { at: '2026-12-18T08:05:00+00:00', status: 'passed', message: 'All values in range.', failed_rows: 0, passed_rows: 107 },
  ],
  failed_records: { columns: ['ORDER_ID', 'QUANTITY'], rows: [['A-1', '0'], ['A-2', '5000']], note: null },
}

const summary = (name: string, layer: CatalogTableSummary['layer'], description: string, columns: number, rules = { passed: 0, failed: 0 }): CatalogTableSummary => ({
  fqn: fqn(name), name, title: name, layer, description, service: 'oracle_consumer_goods', schema: 'VISHNU_AROHA26', columns, table_type: 'Regular', rules,
})

export const TABLE_LIST: CatalogTableSummary[] = [
  summary('BRZ_SALES', 'bronze', 'Raw sales lines.', 8),
  summary('SLV_SALES_REJECTED', 'silver', 'Rows that failed the checks.', 9),
  summary('SLV_SALES_CLEAN', 'silver', 'Clean sales lines from the bronze load.', 3, { passed: 1, failed: 0 }),
  summary('DIM_PRODUCT', 'gold', 'Products.', 5),
  summary('FCT_SALES', 'gold', 'Sales facts.', 6, { passed: 0, failed: 1 }),
  summary('RPT_MONTHLY_SALES', 'gold', 'Monthly report table.', 4),
]
const counts = { total: 6, bronze: 1, silver: 2, gold: 3, other: 0 }
export const TABLES: CatalogTables = { ...OK, q: '', layer: 'all', tables: TABLE_LIST, counts }

export const TABLE_DETAIL: CatalogTableDetail = {
  ...OK,
  table: {
    fqn: fqn('SLV_SALES_CLEAN'), name: 'SLV_SALES_CLEAN', title: 'SLV_SALES_CLEAN', layer: 'silver',
    description: 'Clean sales lines from the bronze load.', service: 'oracle_consumer_goods', database: 'default', schema: 'VISHNU_AROHA26',
    table_type: 'Regular', owners: ['Data team'], tags: [],
    columns: [
      { name: 'ORDER_ID', data_type: 'number', description: 'Order number', tags: [], constraint: '' },
      { name: 'QUANTITY', data_type: 'number', description: 'Units sold', tags: [], constraint: '' },
      { name: 'REGION', data_type: 'varchar', description: '', tags: [], constraint: '' },
    ],
    sql: { model_type: 'DBT', sql: 'select order_id, quantity, region from brz_sales where quantity > 0', raw_sql: '', path: 'models/silver/slv_sales_clean.sql' },
    rules: [PASSED_RULE],
  },
}

const node = (name: string, type: string, layer: CatalogLineage['nodes'][number]['layer'], full = fqn(name)) =>
  ({ id: `id-${name}`, fqn: full, name, title: name, type, layer, service: full.split('.')[0], centrable: true })

export const LINEAGE: CatalogLineage = {
  ...OK,
  center: fqn('SLV_SALES_CLEAN'),
  nodes: [
    node('SLV_SALES_CLEAN', 'table', 'silver'),
    node('sales_2026.xlsx', 'container', 'files', 'consumer_goods_files.sales_2026.xlsx'),
    node('BRZ_SALES', 'table', 'bronze'),
    node('FCT_SALES', 'table', 'gold'),
    node('Sales Overview', 'dashboard', 'report', 'powerbi_pbit_consumer_goods.Sales Overview'),
  ],
  edges: [
    { from: 'consumer_goods_files.sales_2026.xlsx', to: fqn('BRZ_SALES'), columns: [], pipeline: null },
    { from: fqn('BRZ_SALES'), to: fqn('SLV_SALES_CLEAN'), columns: [{ from: ['ORDER_ID'], to: 'ORDER_ID' }, { from: ['QTY'], to: 'QUANTITY' }], pipeline: 'consumer_goods_pipeline' },
    { from: fqn('SLV_SALES_CLEAN'), to: fqn('FCT_SALES'), columns: [{ from: ['QUANTITY'], to: 'QUANTITY' }], pipeline: null },
    { from: fqn('FCT_SALES'), to: 'powerbi_pbit_consumer_goods.Sales Overview', columns: [], pipeline: null },
  ],
}

export const BRZ_LINEAGE: CatalogLineage = {
  ...LINEAGE, center: fqn('BRZ_SALES'),
  nodes: LINEAGE.nodes.filter((n) => n.layer !== 'report'),
  edges: LINEAGE.edges.slice(0, 3),
}

// 21-Dec: the end-to-end column lineage of FCT_SALES: a file -> bronze -> silver -> gold -> a Power BI page. QUANTITY
// of FCT_SALES failed R003 (FAILED_RULE), the page's Total Quantity gets its data from it (affected), FCT_SALES also
// has a failed table rule (R005) and the page gets data from it (affected); the pipeline has no column links (a
// card-to-card line only); SLV_SALES_CLEAN.REGION -> FCT_SALES.REGION was matched by column name (inferred).
const ref = (r: CatalogRule, code: string): ColumnRuleRef => ({ fqn: r.fqn, code, title: r.title, status: r.status })
export const R003 = ref(FAILED_RULE, 'R003')
export const R005: ColumnRuleRef = { fqn: `${fqn('FCT_SALES')}.row_count_between`, code: 'R005', title: 'row count between', status: 'failed' }
const col = (name: string, data_type: string, more: Partial<ColumnLineageColumn> = {}): ColumnLineageColumn =>
  ({ name, data_type, failed: false, affected: false, rules: [], ...more })
const cnode = (name: string, type: string, layer: ColumnLineageNode['layer'], columns: ColumnLineageColumn[], more: Partial<ColumnLineageNode> = {}, full = fqn(name)): ColumnLineageNode =>
  ({ id: `id-${name}`, fqn: full, name, type, layer, service: full.split('.')[0], centrable: true, failed: false, table_rules: [], columns, ...more })
const FILE = 'consumer_goods_files.sales_2026.xlsx'
const PAGE = 'powerbi_pbit_consumer_goods.Sales Overview'
const PIPE = 'airflow_consumer_goods.consumer_goods_pipeline'

export const COLUMN_LINEAGE: CatalogColumnLineage = {
  ...OK,
  center: fqn('FCT_SALES'),
  nodes: [
    cnode('Sales Overview', 'dashboard', 'report', [col('Total Quantity', 'measure', { affected: true }), col('Region', 'text')], { affected: true }, PAGE),
    cnode('FCT_SALES', 'table', 'gold', [
      col('ORDER_ID', 'number'), col('QUANTITY', 'number', { failed: true, rules: [R003] }), col('REGION', 'varchar'),
    ], { failed: true, table_rules: [R005] }),
    cnode('sales_2026.xlsx', 'container', 'files', [col('Order', 'text'), col('Qty', 'text'), col('Region', 'text')], {}, FILE),
    cnode('SLV_SALES_CLEAN', 'table', 'silver', [col('ORDER_ID', 'number'), col('QUANTITY', 'number'), col('REGION', 'varchar')]),
    cnode('BRZ_SALES', 'table', 'bronze', [col('ORDER_ID', 'varchar'), col('QTY', 'varchar'), col('REGION', 'varchar'), col('LOADED_AT', 'timestamp')]),
    cnode('consumer_goods_pipeline', 'pipeline', 'pipeline', [], { centrable: false }, PIPE),
  ],
  node_edges: [
    { from: FILE, to: fqn('BRZ_SALES'), failed: false },
    { from: fqn('BRZ_SALES'), to: fqn('SLV_SALES_CLEAN'), failed: false },
    { from: fqn('SLV_SALES_CLEAN'), to: fqn('FCT_SALES'), failed: false },
    { from: fqn('FCT_SALES'), to: PAGE, failed: true },
    { from: fqn('BRZ_SALES'), to: PIPE, failed: false },
    { from: PIPE, to: fqn('SLV_SALES_CLEAN'), failed: false },
  ],
  column_edges: [
    { from_node: FILE, from_column: 'Order', to_node: fqn('BRZ_SALES'), to_column: 'ORDER_ID', failed: false },
    { from_node: FILE, from_column: 'Qty', to_node: fqn('BRZ_SALES'), to_column: 'QTY', failed: false },
    { from_node: FILE, from_column: 'Region', to_node: fqn('BRZ_SALES'), to_column: 'REGION', failed: false },
    { from_node: fqn('BRZ_SALES'), from_column: 'ORDER_ID', to_node: fqn('SLV_SALES_CLEAN'), to_column: 'ORDER_ID', failed: false },
    { from_node: fqn('BRZ_SALES'), from_column: 'QTY', to_node: fqn('SLV_SALES_CLEAN'), to_column: 'QUANTITY', failed: false },
    { from_node: fqn('BRZ_SALES'), from_column: 'REGION', to_node: fqn('SLV_SALES_CLEAN'), to_column: 'REGION', failed: false },
    { from_node: fqn('SLV_SALES_CLEAN'), from_column: 'ORDER_ID', to_node: fqn('FCT_SALES'), to_column: 'ORDER_ID', failed: false },
    { from_node: fqn('SLV_SALES_CLEAN'), from_column: 'QUANTITY', to_node: fqn('FCT_SALES'), to_column: 'QUANTITY', failed: false },
    { from_node: fqn('SLV_SALES_CLEAN'), from_column: 'REGION', to_node: fqn('FCT_SALES'), to_column: 'REGION', failed: false, inferred: true },
    { from_node: fqn('FCT_SALES'), from_column: 'QUANTITY', to_node: PAGE, to_column: 'Total Quantity', failed: true },
    { from_node: fqn('FCT_SALES'), from_column: 'REGION', to_node: PAGE, to_column: 'Region', failed: false },
  ],
  notes: ['1 column link was matched by column name: the catalog has no column details for it.'],
}
/** The same path centred on another table (the centre moves, the cards stay). */
export const columnLineageAt = (name: string): CatalogColumnLineage => ({ ...COLUMN_LINEAGE, center: fqn(name) })
export const columnLineageUrl = (full: string) => `/api/catalog/column-lineage/${encodeURIComponent(full)}?type=table`

const enc = encodeURIComponent

export const CATALOG_REPLIES: Replies = {
  '/api/catalog/overview': { body: OVERVIEW },
  '/api/catalog/quality': { body: QUALITY },
  '/api/catalog/quality?status=failed': { body: { ...QUALITY, status: 'failed', rules: [FAILED_RULE] } },
  '/api/catalog/quality?status=passed': { body: { ...QUALITY, status: 'passed', rules: [PASSED_RULE] } },
  [`/api/catalog/quality/${enc(FAILED_RULE.fqn)}`]: { body: RULE_DETAIL },
  '/api/catalog/tables': { body: TABLES },
  '/api/catalog/tables?layer=gold': { body: { ...TABLES, layer: 'gold', tables: TABLE_LIST.filter((t) => t.layer === 'gold') } },
  '/api/catalog/tables?q=quantity': { body: { ...TABLES, q: 'quantity', tables: [TABLE_LIST[2], TABLE_LIST[4]] } },
  [`/api/catalog/table/${enc(fqn('SLV_SALES_CLEAN'))}`]: { body: TABLE_DETAIL },
  [`/api/catalog/lineage/${enc(fqn('SLV_SALES_CLEAN'))}`]: { body: LINEAGE },
  [`/api/catalog/lineage/${enc(fqn('BRZ_SALES'))}`]: { body: BRZ_LINEAGE },
  [columnLineageUrl(fqn('FCT_SALES'))]: { body: COLUMN_LINEAGE },
  [columnLineageUrl(fqn('SLV_SALES_CLEAN'))]: { body: columnLineageAt('SLV_SALES_CLEAN') },
  [columnLineageUrl(fqn('BRZ_SALES'))]: { body: columnLineageAt('BRZ_SALES') },
}

export const NOT_CONNECTED: CatalogOverview = {
  connected: false, state: 'not_connected', error: 'The data catalog is not connected yet.',
  services: [], tables: null, rules: null, last_run: null, pipelines: [], dashboards: [], notes: [],
}
