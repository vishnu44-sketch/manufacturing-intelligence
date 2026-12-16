// 16-Dec: the Cost tab of the Manufacturing insights page (GET /api/thread/cost?product= | ?order= | ?serial=): the
// planned (standard) and actual production cost of the finished pumps by element - a table and simple bars, per unit
// and in total. BESIDE the split, never mixed into it: the calibration (simulated against calibrated - a project
// assumption) and the REAL invoice freight with its coverage. Below: the three-way match of the lots used (purchase
// order, goods receipt, supplier invoice) and the material usage of the work orders (issued against the frozen
// requirement). The cost version says which records were used. The pick is in the address (?tab=cost&product=..).
import { Boxes, ClipboardCheck, Factory, ListTree, Scale, Search, Truck, Wallet } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { insightsApi } from '../insightsApi'
import type { CostElement, CostReconciliation, ThreadCost } from '../insightsTypes'
import { Link, useRouter } from '../router'
import { LABEL, NOTE, SELECT, num } from './costShared'
import { MATCH_STATES, USAGE_NAMES, insightsPath, matchName } from './insightsData'
import { BasisBadge, Facts, HowWorkedOut, InsightsState, PairBars, ShareBar } from './insightsParts'
import { CalibratedMark } from './orderToSaleParts'
import { inr, percent, serialPath } from './productionData'
import { LINK, OrderLink } from './ProductionTrace'
import { Nothing, Panel, RowsTable, Signed, TILES, Tile, useReply } from './productionParts'

export interface CostPick {
  product: string
  order: string
  serial: string
}

type Kind = 'all' | 'product' | 'order' | 'serial'

const KINDS: { value: Kind; name: string; placeholder: string }[] = [
  { value: 'all', name: 'Every product', placeholder: '' },
  { value: 'product', name: 'A product', placeholder: 'FG00849' },
  { value: 'order', name: 'A production order', placeholder: 'PO-TP-0015' },
  { value: 'serial', name: 'A pump (serial number)', placeholder: 'SN-TP-0015-001' },
]

const kindOfPick = (p: CostPick): Kind => (p.serial ? 'serial' : p.order ? 'order' : p.product ? 'product' : 'all')
const codeOfPick = (p: CostPick) => p.serial || p.order || p.product

export const costPath = (kind: Kind, code: string) =>
  insightsPath({ tab: 'cost', ...(kind === 'all' || !code ? {} : { [kind]: code.trim().toUpperCase() }) })

function Picker({ pick }: { pick: CostPick }) {
  const { navigate } = useRouter()
  const [kind, setKind] = useState<Kind>(kindOfPick(pick))
  const [code, setCode] = useState(codeOfPick(pick))
  const look = KINDS.find((k) => k.value === kind) ?? KINDS[0]

  function submit(event: FormEvent) {
    event.preventDefault()
    navigate(costPath(kind, code), { replace: true })
  }

  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Cost of" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[220px]')}>
        Cost of
        <select className={SELECT} value={kind}
          onChange={(e) => {
            const next = e.target.value as Kind
            setKind(next)
            if (next === 'all') { setCode(''); navigate(costPath('all', ''), { replace: true }) }
          }}>
          {KINDS.map((k) => <option key={k.value} value={k.value}>{k.name}</option>)}
        </select>
      </label>
      {kind !== 'all' && (
        <label className={cn(LABEL, 'w-[200px]')}>
          Code
          <Input className="h-9" value={code} onChange={(e) => setCode(e.target.value)} placeholder={look.placeholder} maxLength={44} />
        </label>
      )}
      {kind !== 'all' && <Button type="submit" size="sm" disabled={!code.trim()}><Search aria-hidden="true" />Show</Button>}
    </form>
  )
}

// ---------------------------------------------------------------------------------------------- the element split

function ElementTable({ elements }: { elements: CostElement[] }) {
  return (
    <RowsTable label="Planned and actual cost by element" rows={elements} rowKey={(e) => e.key} limit={20}
      rowProps={(e) => ({ 'data-element': e.key })}
      columns={[
        {
          head: 'Element',
          cell: (e) => (
            <span className="flex flex-col gap-0.5">
              <span className="flex flex-wrap items-center gap-1.5 font-medium text-heading">
                {e.label}{e.key === 'freight' && <BasisBadge basis="real" />}
              </span>
              {e.note && <span className="text-[11.5px] text-muted-foreground">{e.note}</span>}
            </span>
          ),
        },
        { head: 'Planned', num: true, cell: (e) => inr(e.planned_inr) },
        { head: 'Actual', num: true, cell: (e) => inr(e.actual_inr) },
        { head: 'Variance', num: true, cell: (e) => <Signed value={e.variance_inr} places={2} /> },
        { head: 'Variance %', num: true, cell: (e) => percent(e.variance_pct, true) },
        { head: 'Planned a unit', num: true, cell: (e) => inr(e.planned_per_unit_inr) },
        { head: 'Actual a unit', num: true, cell: (e) => inr(e.actual_per_unit_inr) },
      ]} />
  )
}

function ElementSplit({ reply }: { reply: ThreadCost }) {
  const t = reply.totals
  const production = reply.elements.filter((e) => e.key !== 'freight')
  const definitions = Object.entries(reply.definitions ?? {}).filter(([key]) => key.startsWith('cost_') && key !== 'cost_version')
  return (
    <Panel id="insights-cost-split" icon={Wallet} title="Planned and actual cost by element"
      note="Planned = the standard cost (BOM and route); actual = what the simulated records used. The elements add up to the total; freight is outside it."
      aside={<BasisBadge basis="synthetic" />}>
      {t && (
        <ul className={TILES} aria-label="Cost totals">
          <Tile label="Planned total" value={inr(t.planned_inr)} sub={`${inr(t.planned_per_unit_inr)} a unit`} />
          <Tile label="Actual total" value={inr(t.actual_inr)} sub={`${inr(t.actual_per_unit_inr)} a unit`} />
          <Tile label="Variance" value={`${inr(t.variance_inr)}`} sub={percent(t.variance_pct, true)}
            tone={(t.variance_inr ?? 0) > 0 ? 'over' : (t.variance_inr ?? 0) < 0 ? 'under' : 'even'} />
          <Tile label="Actual a unit with freight" value={inr(t.actual_with_freight_per_unit_inr)}
            sub={`freight ${inr(t.freight_per_unit_inr)} a unit (real)`} />
        </ul>
      )}
      {production.length > 0 && (
        <PairBars label="Planned and actual cost by element (bars)" aName="Planned" bName="Actual"
          rows={production.map((e) => ({ key: e.key, label: e.label, a: e.planned_inr, b: e.actual_inr }))} />
      )}
      {reply.elements.length ? <ElementTable elements={reply.elements} /> : <Nothing>No cost in this scope.</Nothing>}
      {definitions.length > 0 && (
        <details className="rounded-lg border border-border px-3 py-2 text-[12.5px]" data-element-definitions="">
          <summary className="cursor-pointer font-medium text-primary select-none">How each element is worked out</summary>
          <div className="mt-2 flex flex-col gap-2">
            {definitions.map(([key, d]) => (
              <HowWorkedOut key={key} title={d.label} formula={d.formula} sourceTables={d.source_tables}
                refreshPoint={d.refresh_point} basis={d.real_or_synthetic} />
            ))}
          </div>
        </details>
      )}
    </Panel>
  )
}

// ------------------------------------------------------------------------------------- beside it: calibration, freight

function Calibration({ reply }: { reply: ThreadCost }) {
  const c = reply.calibration
  return (
    <Panel id="insights-cost-calibration" icon={Scale} title="Calibration (beside the split)"
      note="Shown beside the element split, never mixed into it." aside={<CalibratedMark />}>
      {c ? (
        <div className="flex flex-col gap-3" data-calibration="">
          <Facts label="Simulated against calibrated" items={[
            ['Simulated planned a unit', inr(c.planned_per_unit_inr)],
            ['Simulated actual a unit', inr(c.actual_per_unit_inr)],
            ['Calibrated planned a unit', inr(c.calibrated_planned_per_unit_inr)],
            ['Calibrated actual a unit', inr(c.calibrated_actual_per_unit_inr)],
            ['Factor', num(c.factor, 4)],
            ['Target share of the real price', Number.isFinite(c.target_share) ? percent((c.target_share as number) * 100) : '-'],
            ['Calibrated on', c.calibrated_on ?? '-'],
          ]} />
          {c.note && <p className={cn(NOTE, 'm-0')}>{c.note}</p>}
        </div>
      ) : (
        <Nothing>
          No single calibration for this view{reply.scope === 'all' ? ': each product has its own factor (see the products table).' : '.'}
        </Nothing>
      )}
    </Panel>
  )
}

function Freight({ reply }: { reply: ThreadCost }) {
  const f = reply.freight
  return (
    <Panel id="insights-cost-freight" icon={Truck} title="Freight" note="From the real invoices; outside the production total."
      aside={<BasisBadge basis="real" />}>
      {f && f.known ? (
        <div className="flex flex-col gap-3" data-freight="">
          <Facts label="Freight" items={[
            ['A unit', inr(f.per_unit_inr)],
            ['Total', inr(f.total_inr)],
            ['Pumps on an invoice', num(f.units_allocated, 0)],
            ['Pumps with freight', num(f.units_with_freight, 0)],
            ['Invoice lines', num(f.invoice_lines, 0)],
          ]} />
          <div className="flex flex-col gap-1">
            <span className="text-[12.5px] text-foreground" data-coverage="">Coverage: {percent(f.coverage_pct)} of the pumps</span>
            <ShareBar pct={f.coverage_pct} label="Freight coverage" />
          </div>
          {f.note && <p className={cn(NOTE, 'm-0')}>{f.note}</p>}
        </div>
      ) : (
        <Nothing>{f?.note || 'No freight is known for these pumps yet (none is on an invoice).'}</Nothing>
      )}
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------- products, orders, tree

function Products({ reply }: { reply: ThreadCost }) {
  if (!reply.products.length) return null
  return (
    <Panel id="insights-cost-products" icon={Boxes} title="Products" note="Open a product for its orders and the reconciliation.">
      <RowsTable label="Cost per product" rows={reply.products} rowKey={(p) => p.product_code} limit={12}
        columns={[
          { head: 'Product', cell: (p) => <Link to={costPath('product', p.product_code)} className={LINK}>{p.product_code}</Link> },
          { head: 'Description', cell: (p) => p.description ?? '-' },
          { head: 'Orders', num: true, cell: (p) => num(p.orders, 0) },
          { head: 'Units', num: true, cell: (p) => num(p.units, 0) },
          { head: 'Planned a unit', num: true, cell: (p) => inr(p.planned_per_unit_inr) },
          { head: 'Actual a unit', num: true, cell: (p) => inr(p.actual_per_unit_inr) },
          { head: 'Variance %', num: true, cell: (p) => percent(p.variance_pct, true) },
          { head: 'Calibration factor', num: true, cell: (p) => num(p.calibration_factor, 4) },
        ]} />
    </Panel>
  )
}

function Orders({ reply }: { reply: ThreadCost }) {
  if (!reply.per_order.length) return null
  return (
    <Panel id="insights-cost-orders" icon={Factory} title="Orders of this product"
      note={reply.per_order_total > reply.per_order.length
        ? `Newest ${reply.per_order.length} of ${num(reply.per_order_total, 0)} orders.` : 'Newest first.'}>
      <RowsTable label="Cost per order" rows={reply.per_order} rowKey={(o) => o.order_no} limit={10}
        columns={[
          { head: 'Order', cell: (o) => <Link to={costPath('order', o.order_no)} className={LINK}>{o.order_no}</Link> },
          { head: 'Date', cell: (o) => o.order_date ?? '-' },
          { head: 'Good units', num: true, cell: (o) => num(o.good_qty, 0) },
          { head: 'Planned', num: true, cell: (o) => inr(o.planned_inr) },
          { head: 'Actual', num: true, cell: (o) => inr(o.actual_inr) },
          { head: 'Variance %', num: true, cell: (o) => percent(o.variance_pct, true) },
          { head: 'Actual a unit', num: true, cell: (o) => inr(o.actual_per_unit_inr) },
        ]} />
    </Panel>
  )
}

function Tree({ reply }: { reply: ThreadCost }) {
  if (!reply.tree.length) return null
  return (
    <Panel id="insights-cost-tree" icon={ListTree} title="The order tree" note="Every order that made this pump: material and operations, planned and actual.">
      <RowsTable label="Order tree cost" rows={reply.tree} rowKey={(o) => o.order_no} limit={12}
        columns={[
          { head: 'Order', cell: (o) => <OrderLink order={o.order_no} /> },
          { head: 'Level', cell: (o) => o.order_level },
          { head: 'Item', cell: (o) => o.item_code },
          { head: 'Good / scrap / rework', num: true, cell: (o) => `${num(o.good_qty, 0)} / ${num(o.scrap_qty, 0)} / ${num(o.rework_qty, 0)}` },
          { head: 'Material planned', num: true, cell: (o) => inr(o.planned_material_inr) },
          { head: 'Material actual', num: true, cell: (o) => inr(o.actual_material_inr) },
          { head: 'Operations planned', num: true, cell: (o) => inr(o.planned_operation_inr) },
          { head: 'Operations actual', num: true, cell: (o) => inr(o.actual_operation_inr) },
        ]} />
    </Panel>
  )
}

function Serial({ reply }: { reply: ThreadCost }) {
  const s = reply.serial
  if (!s) return null
  return (
    <Panel id="insights-cost-serial" icon={Boxes} title={`Pump ${s.serial_no}`} note={s.note ?? undefined}
      aside={<Link to={serialPath(s.serial_no)} className={cn(LINK, 'text-[12.5px]')}>Open on the Production page</Link>}>
      <Facts items={[['Order', <OrderLink key="o" order={s.order_no} />], ['Status', s.status ?? '-'], ['Released', (s.released_at ?? '-').replace('T', ' ')]]} />
      {s.own_lots.length > 0 && (
        <RowsTable label="The pump's own lots" rows={s.own_lots} rowKey={(l) => l.lot_no} limit={10}
          columns={[
            { head: 'Lot', cell: (l) => l.lot_no },
            { head: 'Item', cell: (l) => l.item_code },
            { head: 'Qty', num: true, cell: (l) => num(l.qty, 2) },
            { head: 'This pump', num: true, cell: (l) => inr(l.actual_inr) },
            { head: 'Order average', num: true, cell: (l) => inr(l.order_average_inr) },
            { head: 'Difference', num: true, cell: (l) => <Signed value={l.difference_inr} places={2} /> },
          ]} />
      )}
    </Panel>
  )
}

// --------------------------------------------------------------------------------------------- the reconciliation

const TONE_VARIANT = { success: 'success', info: 'info', warning: 'warning', destructive: 'destructive' } as const

function MatchBadge({ status }: { status: string }) {
  const look = MATCH_STATES.find((s) => s.key === status)
  return <Badge variant={look ? TONE_VARIANT[look.tone] : 'outline'} data-match={status}>{matchName(status)}</Badge>
}

function ThreeWayMatch({ lots, scope }: { lots: CostReconciliation['lots']; scope: ThreadCost['scope'] }) {
  if (!lots) return <Nothing>{scope === 'all' ? 'Pick a product, an order or a pump to check the lots it used.' : 'Not checked.'}</Nothing>
  if (!lots.checked) return <Nothing>Not checked: the supply records are not generated yet.</Nothing>
  const counts = MATCH_STATES.map((s) => ({ ...s, count: lots.rows.filter((r) => r.status === s.key).length })).filter((s) => s.count > 0)
  return (
    <div className="flex min-w-0 flex-col gap-3" data-three-way="">
      <p className="m-0 text-[13px] text-foreground" data-match-summary="">
        {num(lots.total, 0)} lots: {num(lots.matched, 0)} matched · {num(lots.explained, 0)} explained · {num(lots.problems, 0)} with a problem
        {lots.shown < lots.total ? ` (the first ${num(lots.shown, 0)} shown)` : ''}
      </p>
      <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label="Lots by match status">
        {counts.map((s) => (
          <li key={s.key} data-match-count={s.key}><MatchBadge status={s.key} /> <span className="text-[12.5px] tabular-nums">{s.count}</span></li>
        ))}
      </ul>
      {lots.note && <p className={cn(NOTE, 'm-0')}>{lots.note}</p>}
      <RowsTable label="Three-way match of the lots" rows={lots.rows} rowKey={(r) => r.lot_no} limit={10}
        rowProps={(r) => ({ 'data-lot': r.lot_no })}
        columns={[
          { head: 'Lot', cell: (r) => r.lot_no },
          { head: 'Item', cell: (r) => r.item_code },
          { head: 'Supplier', cell: (r) => r.supplier_id ?? '-' },
          { head: 'Purchase order', cell: (r) => (r.po_no ? `${r.po_no}/${r.po_line_no ?? ''}` : '-') },
          { head: 'Ordered', num: true, cell: (r) => num(r.ordered_qty, 2) },
          { head: 'Received', num: true, cell: (r) => num(r.accepted_qty, 2) },
          { head: 'Billed', num: true, cell: (r) => num(r.billed_qty, 2) },
          { head: 'Invoices', cell: (r) => (r.invoices.length ? r.invoices.join(', ') : '-') },
          { head: 'Status', cell: (r) => <span className="flex flex-col gap-0.5"><MatchBadge status={r.status} />{r.note && <span className="text-[11.5px] text-muted-foreground">{r.note}</span>}</span> },
        ]} />
    </div>
  )
}

function MaterialUsage({ usage, scope }: { usage: CostReconciliation['material_usage']; scope: ThreadCost['scope'] }) {
  if (!usage) return <Nothing>{scope === 'all' ? 'Pick a product, an order or a pump to compare issues with the requirement.' : 'Not checked.'}</Nothing>
  if (!usage.checked) return <Nothing>Not checked: the frozen order requirements are not generated yet.</Nothing>
  return (
    <div className="flex min-w-0 flex-col gap-3" data-material-usage="">
      <p className="m-0 text-[13px] text-foreground" data-usage-summary="">
        {num(usage.orders, 0)} orders, {num(usage.lines, 0)} lines: {num(usage.lines_over, 0)} over the requirement · {num(usage.lines_under, 0)} under
      </p>
      {usage.note && <p className={cn(NOTE, 'm-0')}>{usage.note}</p>}
      <RowsTable label="Material usage per order" rows={usage.orders_rows} rowKey={(o) => o.order_no} limit={10}
        columns={[
          { head: 'Order', cell: (o) => <OrderLink order={o.order_no} /> },
          { head: 'Level', cell: (o) => o.order_level },
          { head: 'Item', cell: (o) => o.item_code },
          { head: 'Lines', num: true, cell: (o) => num(o.lines, 0) },
          { head: 'Over', num: true, cell: (o) => num(o.lines_over, 0) },
          { head: 'Under', num: true, cell: (o) => num(o.lines_under, 0) },
          { head: 'Required', num: true, cell: (o) => num(o.required_qty, 2) },
          { head: 'Issued', num: true, cell: (o) => num(o.issued_qty, 2) },
        ]} />
      {!!usage.lines_rows?.length && (
        <RowsTable label="Material usage per line" rows={usage.lines_rows} rowKey={(l) => `${l.order_no}|${l.line_no}`} limit={10}
          rowProps={(l) => ({ 'data-usage': l.status })}
          columns={[
            { head: 'Order', cell: (l) => l.order_no },
            { head: 'Line', num: true, cell: (l) => num(l.line_no, 0) },
            { head: 'Component', cell: (l) => `${l.component_item_code}${l.role ? ` (${l.role})` : ''}` },
            { head: 'Required', num: true, cell: (l) => `${num(l.required_qty, 2)} ${l.uom ?? ''}`.trim() },
            { head: 'Issued', num: true, cell: (l) => num(l.issued_qty, 2) },
            { head: 'Variance', num: true, cell: (l) => <Signed value={l.variance_qty} places={2} /> },
            {
              head: 'Status',
              cell: (l) => <Badge variant={l.status === 'as_required' ? 'success' : 'warning'}>{USAGE_NAMES[l.status] ?? l.status}</Badge>,
            },
          ]} />
      )}
    </div>
  )
}

function Reconciliation({ reply }: { reply: ThreadCost }) {
  const r = reply.reconciliation
  const d = reply.definitions ?? {}
  return (
    <div className="grid min-w-0 grid-cols-1 gap-4 @min-[1100px]:grid-cols-2">
      <Panel id="insights-cost-match" icon={ClipboardCheck} title="Three-way match of the lots used"
        note="Purchase order, goods receipt and supplier invoice of every bought lot." aside={<BasisBadge basis="synthetic" />}>
        <ThreeWayMatch lots={r?.lots ?? null} scope={reply.scope} />
        {d.reconciliation_three_way && (
          <HowWorkedOut formula={d.reconciliation_three_way.formula} sourceTables={d.reconciliation_three_way.source_tables}
            refreshPoint={d.reconciliation_three_way.refresh_point} basis={d.reconciliation_three_way.real_or_synthetic} />
        )}
      </Panel>
      <Panel id="insights-cost-usage" icon={Boxes} title="Material usage"
        note="Issued to the work orders against the frozen requirement." aside={<BasisBadge basis="synthetic" />}>
        <MaterialUsage usage={r?.material_usage ?? null} scope={reply.scope} />
        {d.reconciliation_material_usage && (
          <HowWorkedOut formula={d.reconciliation_material_usage.formula} sourceTables={d.reconciliation_material_usage.source_tables}
            refreshPoint={d.reconciliation_material_usage.refresh_point} basis={d.reconciliation_material_usage.real_or_synthetic} />
        )}
      </Panel>
    </div>
  )
}

const SCOPE_TEXT: Record<string, string> = { all: 'Every product', product: 'Product', order: 'Production order', serial: 'Pump' }

function CostBody({ reply }: { reply: ThreadCost }) {
  const req = reply.request
  const code = req?.serial || req?.order || req?.product || ''
  const version = reply.definitions?.cost_version
  return (
    <>
      <div className="flex flex-col gap-1.5" data-cost-scope={reply.scope ?? ''}>
        <p className="m-0 text-[13.5px] text-foreground">
          <span className="font-semibold text-heading">{SCOPE_TEXT[reply.scope ?? 'all'] ?? 'Scope'}{code ? ` ${code}` : ''}</span>
          {reply.product_code && reply.scope !== 'product' && <> · product {reply.product_code}</>}
          {reply.description && <> · {reply.description}</>}
          {' · '}{num(reply.orders, 0)} {reply.orders === 1 ? 'order' : 'orders'} · {num(reply.units, 0)} good {reply.units === 1 ? 'unit' : 'units'}
        </p>
        <p className={cn(NOTE, 'm-0')}>
          Cost version: <code className="text-[11.5px]" data-cost-version="">{reply.cost_version ?? 'not known'}</code>
        </p>
        {version && (
          <HowWorkedOut title="What the cost version means" formula={version.formula} sourceTables={version.source_tables}
            refreshPoint={version.refresh_point} basis={version.real_or_synthetic} />
        )}
        {reply.missing_optional.length > 0 && (
          <p className={cn(NOTE, 'm-0')}>Not generated yet, so not counted: {reply.missing_optional.join(', ')}.</p>
        )}
        {reply.notes.map((note) => <p key={note} className={cn(NOTE, 'm-0')} data-cost-note="">{note}</p>)}
      </div>
      <div className="grid min-w-0 grid-cols-1 gap-4 @min-[1100px]:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <ElementSplit reply={reply} />
        <div className="flex min-w-0 flex-col gap-4" data-cost-beside="">
          <Calibration reply={reply} />
          <Freight reply={reply} />
        </div>
      </div>
      <Serial reply={reply} />
      <Products reply={reply} />
      <Orders reply={reply} />
      <Tree reply={reply} />
      <Reconciliation reply={reply} />
    </>
  )
}

export function CostTab({ pick }: { pick: CostPick }) {
  const key = `cost|${pick.product}|${pick.order}|${pick.serial}`
  const state = useReply(() => insightsApi.cost(pick), key, "The cost can't be read right now.")
  return (
    <>
      <Picker key={key} pick={pick} />
      <InsightsState state={state} label="the cost" notReadyTitle="The production records are not generated yet">
        {(reply) => <CostBody reply={reply} />}
      </InsightsState>
    </>
  )
}
