// 15-Dec: the sections of the Bill of materials page under the three counts, one per stage view and the rest:
//   Design BOM (the EBOM tree), Manufacturing BOM (the MBOM tree with qty, unit, scrap, gross, supply policy, cost),
//   EBOM -> MBOM map, Raw-material requirements (calculated, with whole pieces), Sourcing requirements (grouped by the
//   three supply paths), Production-order BOM and As-built BOM (counts + links to the Production page), Revisions &
//   engineering changes (a proposed revision marked "Not used - waiting for approval"), the checks, the explosion.
// Long lists show their first rows with "Show all" (RowsTable). Theme colour names only (light + dark).
import {
  ChevronDown, ChevronRight, ClipboardCheck, Factory, GitBranch, GitCompareArrows, Hammer, Layers, ListChecks, ListTree,
  PackageCheck, ShoppingCart, Sigma, Truck,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import { AuthError } from '../api'
import { bomApi } from '../bomApi'
import type {
  BomChange, BomComponent, BomExplosionLine, BomMapRow, BomNode, BomReply, BomRevision, BomTree, RawMaterialItem,
  RawMaterialLine, SourcingLine,
} from '../bomTypes'
import { Link } from '../router'
import { productionOrdersLink, productionSerialsLink, openKeys, visibleRows } from './bomData'
import { CAPTION, NOTE, NUM, money, num } from './costShared'
import { CheckList, DemoPanel, PATHS, PolicyBadge } from './demoParts'
import { type Column, Nothing, RowsTable, TILES, Tile } from './productionParts'

export const LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
const qty = (n: number | null | undefined) => num(n, 4)
const count = (n: number | null | undefined) => num(n, 0)
const pct = (n: number | null | undefined) => (Number.isFinite(n) ? `${num(n, 2)} %` : '-')

/** The section ids: the stage views by their key, then the other sections. */
export const SECTION = (key: string) => `bom-${key}`

// ------------------------------------------------------------------------------------------------ the trees

function TreeView({ tree, kind, qtyAsked }: { tree: BomTree | null; kind: 'design' | 'manufacturing'; qtyAsked: number }) {
  const top = tree?.tree ?? null
  const [open, setOpen] = useState(() => openKeys(top, 1))
  useEffect(() => setOpen(openKeys(top, 1)), [top])
  if (!top) return <Nothing>No {kind} BOM is effective for this product on this date.</Nothing>
  const rows = visibleRows(top, open)
  const all = openKeys(top)
  const toggle = (key: string) => setOpen((now) => {
    const next = new Set(now)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    return next
  })
  const label = kind === 'design' ? 'Design BOM tree' : 'Manufacturing BOM tree'
  const design = kind === 'design'
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" size="xs" onClick={() => setOpen(all)} disabled={open.size === all.size}>Expand all</Button>
        <Button type="button" variant="ghost" size="xs" onClick={() => setOpen(new Set())} disabled={!open.size}>Collapse all</Button>
        <span className={NOTE}>{rows.length} of {visibleRows(top, all).length} rows shown</span>
      </div>
      <Table aria-label={label} className="text-[12.5px]" containerClassName="max-h-[640px] rounded-lg border border-border">
        <TableHeader>
          <TableRow>
            <TableHead>Item</TableHead>
            <TableHead>Description</TableHead>
            <TableHead>Role</TableHead>
            <TableHead className="text-right">Qty per parent</TableHead>
            <TableHead>Unit</TableHead>
            {!design && <TableHead className="text-right">Scrap</TableHead>}
            {!design && <TableHead className="text-right">Gross per parent</TableHead>}
            <TableHead className="text-right">{design ? 'Qty' : 'Gross qty'} for {num(qtyAsked, 4)}</TableHead>
            {!design && <TableHead>Supply</TableHead>}
            {!design && <TableHead className="text-right">Std cost</TableHead>}
            <TableHead>{design ? 'Note' : 'BOM / substitutes'}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ node, key, depth }) => (
            <TreeRow key={key} node={node} nodeKey={key} depth={depth} design={design} open={open.has(key)} onToggle={() => toggle(key)} />
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function TreeRow({ node, nodeKey, depth, design, open, onToggle }:
  { node: BomNode; nodeKey: string; depth: number; design: boolean; open: boolean; onToggle: () => void }) {
  const line = node.line
  return (
    <TableRow data-node={nodeKey} data-depth={depth}>
      <TableCell className="whitespace-nowrap">
        <span className="inline-flex items-center gap-1" style={{ paddingLeft: `${depth * 18}px` }}>
          {node.children.length ? (
            <button type="button" onClick={onToggle} aria-expanded={open}
              aria-label={`${open ? 'Collapse' : 'Expand'} ${node.item_code}`}
              className="inline-flex size-5 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
              {open ? <ChevronDown aria-hidden="true" className="size-3.5" /> : <ChevronRight aria-hidden="true" className="size-3.5" />}
            </button>
          ) : <span aria-hidden="true" className="inline-block size-5" />}
          <span className="font-semibold text-heading">{node.item_code}</span>
        </span>
      </TableCell>
      <TableCell className="min-w-[220px]">
        {node.description || '-'}
        <span className="block text-[11.5px] text-muted-foreground">{node.item_type || ''}</span>
      </TableCell>
      <TableCell>{line?.role || (line ? '-' : 'Top')}</TableCell>
      <TableCell className={NUM}>{line ? qty(line.qty_per) : '-'}</TableCell>
      <TableCell>{line?.uom || node.uom || '-'}</TableCell>
      {!design && <TableCell className={NUM}>{line ? pct(line.scrap_pct) : '-'}</TableCell>}
      {!design && <TableCell className={NUM}>{line ? qty(line.gross_qty_per) : '-'}</TableCell>}
      <TableCell className={NUM}>{qty(node.qty)}</TableCell>
      {!design && <TableCell><PolicyBadge policy={node.supply_policy} /></TableCell>}
      {!design && <TableCell className={NUM}>{money(node.std_cost_inr)}</TableCell>}
      <TableCell className="min-w-[160px] text-[12px] text-muted-foreground">
        {node.bom && <span className="block text-foreground">{node.bom.bom_id} (rev {node.bom.revision})</span>}
        {!!line?.substitutes.length && (
          <span className="block">Substitute: {line.substitutes.map((s) => `${s.item_code}${s.ratio !== 1 ? ` x ${num(s.ratio, 4)}` : ''}`).join(', ')}</span>
        )}
        {node.note && <span className="block">{node.note}</span>}
      </TableCell>
    </TableRow>
  )
}

export function DesignBom({ reply }: { reply: BomReply }) {
  return (
    <DemoPanel id={SECTION('design_bom')} icon={ListTree} title="Design BOM"
      note={<>As designed (EBOM) - {reply.ebom?.bom_id ? `${reply.ebom.bom_id}, revision ${reply.ebom.revision}` : 'none effective'}. No raw stock, consumables, packaging or scrap.</>}>
      <TreeView tree={reply.ebom} kind="design" qtyAsked={reply.explosion?.qty ?? reply.request?.qty ?? 1} />
    </DemoPanel>
  )
}

export function ManufacturingBom({ reply }: { reply: BomReply }) {
  return (
    <DemoPanel id={SECTION('manufacturing_bom')} icon={Factory} title="Manufacturing BOM"
      note={<>What production uses (MBOM) - {reply.mbom?.bom_id ? `${reply.mbom.bom_id}, revision ${reply.mbom.revision}` : 'none effective'}: with scrap, raw stock, consumables and packaging. Gross = qty x (1 + scrap %).</>}>
      <TreeView tree={reply.mbom} kind="manufacturing" qtyAsked={reply.explosion?.qty ?? reply.request?.qty ?? 1} />
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ EBOM -> MBOM map

type MapFilter = 'all' | 'same' | 'mfg'

export function BomMap({ rows }: { rows: BomMapRow[] }) {
  const [filter, setFilter] = useState<MapFilter>('all')
  const same = rows.filter((r) => r.relation === 'Same item')
  const mfg = rows.filter((r) => r.relation !== 'Same item')
  const shown = filter === 'same' ? same : filter === 'mfg' ? mfg : rows
  const columns: Column<BomMapRow>[] = [
    { head: 'Parent', cell: (r) => <>{r.parent_item_code} <span className="text-muted-foreground">rev {r.revision}</span></> },
    { head: 'Manufacturing BOM line', cell: (r) => `${r.mbom_bom_id} / ${r.mbom_line_no}` },
    { head: 'Component', cell: (r) => <span className="font-semibold text-heading">{r.component_item_code}</span> },
    {
      head: 'Relation',
      cell: (r) => <Badge variant={r.relation === 'Same item' ? 'success' : 'warning'}>{r.relation === 'Same item' ? 'Same item' : 'Manufacturing only'}</Badge>,
    },
    { head: 'Design BOM line', cell: (r) => (r.ebom_bom_id ? `${r.ebom_bom_id} / ${r.ebom_line_no}` : <span className="text-muted-foreground">none (not in the design)</span>) },
    { head: 'Note', cell: (r) => r.note || '-' },
  ]
  return (
    <DemoPanel id={SECTION('map')} icon={GitCompareArrows} title="EBOM -> MBOM map"
      note="How each manufacturing BOM line links to the design: the same item as designed, or added for manufacturing only (raw stock, consumables, packaging).">
      {!rows.length ? <Nothing>No map lines for the revisions used.</Nothing> : (
        <>
          <Segmented aria-label="Show map lines">
            <SegmentedItem pressed={filter === 'all'} onClick={() => setFilter('all')}>All {rows.length}</SegmentedItem>
            <SegmentedItem pressed={filter === 'same'} onClick={() => setFilter('same')}>Same item {same.length}</SegmentedItem>
            <SegmentedItem pressed={filter === 'mfg'} onClick={() => setFilter('mfg')}>Manufacturing only {mfg.length}</SegmentedItem>
          </Segmented>
          <RowsTable key={filter} label="EBOM to MBOM map" columns={columns} rows={shown} limit={10}
            rowKey={(r) => `${r.mbom_bom_id}-${r.mbom_line_no}`} rowProps={(r) => ({ 'data-relation': r.relation })} />
        </>
      )}
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ raw materials

export function RawMaterials({ reply }: { reply: BomReply }) {
  const raw = reply.raw_materials
  const byItem: Column<RawMaterialItem>[] = [
    { head: 'Raw item', cell: (r) => <span className="font-semibold text-heading">{r.raw_item_code}</span> },
    { head: 'Description', cell: (r) => r.raw_description || '-' },
    { head: 'Material', cell: (r) => r.material || '-' },
    { head: 'Required', num: true, cell: (r) => `${qty(r.required_qty)} ${r.uom || ''}` },
    { head: 'Whole pieces', num: true, cell: (r) => count(r.whole_pieces) },
    { head: 'Supply', cell: (r) => <PolicyBadge policy={r.supply_policy} /> },
    { head: 'For', cell: (r) => r.machined_items.join(', ') || '-' },
  ]
  const lines: Column<RawMaterialLine>[] = [
    { head: 'Machined part', cell: (r) => <><span className="font-semibold text-heading">{r.machined_item_code}</span><span className="block text-[11.5px] text-muted-foreground">{r.machined_description}</span></> },
    { head: 'Machined qty', num: true, cell: (r) => qty(r.machined_qty) },
    { head: 'Raw item', cell: (r) => r.raw_item_code },
    { head: 'Qty per piece', num: true, cell: (r) => `${qty(r.qty_per)} ${r.uom}` },
    { head: 'Scrap', num: true, cell: (r) => pct(r.scrap_pct) },
    { head: 'Gross per piece', num: true, cell: (r) => qty(r.gross_qty_per) },
    { head: 'Required', num: true, cell: (r) => qty(r.required_qty) },
    { head: 'Whole pieces', num: true, cell: (r) => count(r.whole_pieces) },
    { head: 'From BOM', cell: (r) => `${r.bom_id} (rev ${r.revision})` },
  ]
  return (
    <DemoPanel id={SECTION('raw_material_requirements')} icon={Layers} title="Raw-material requirements"
      note={raw?.note || 'Calculated: the raw stock the machined parts need, from their manufacturing BOM lines. Whole pieces = rounded up.'}
      aside={<Badge variant="info">Calculated</Badge>}>
      {!raw?.by_item.length ? <Nothing>No machined part under this product needs raw stock.</Nothing> : (
        <>
          <RowsTable label="Raw-material requirements per raw item" columns={byItem} rows={raw.by_item} rowKey={(r) => r.raw_item_code}
            rowProps={(r) => ({ 'data-raw-item': r.raw_item_code })} />
          <h3 className={cn(CAPTION, 'm-0')}>How each one is worked out</h3>
          <RowsTable label="Raw-material lines" columns={lines} rows={raw.lines} rowKey={(r) => `${r.machined_item_code}-${r.raw_item_code}`} limit={8} />
        </>
      )}
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ sourcing

function leadText(r: SourcingLine): string {
  if (r.total_lead_days == null && r.lead_time_days == null) return '-'
  if (r.turnaround_days_max != null) return `${count(r.lead_time_days)} + ${count(r.turnaround_days_max)} = ${count(r.total_lead_days)} days`
  return `${count(r.total_lead_days ?? r.lead_time_days)} days`
}

export function Sourcing({ reply }: { reply: BomReply }) {
  const sourcing = reply.sourcing
  const columns: Column<SourcingLine>[] = [
    { head: 'Item', cell: (r) => <><span className="font-semibold text-heading">{r.item_code}</span><span className="block text-[11.5px] text-muted-foreground">{r.description}</span></> },
    { head: 'Qty', num: true, cell: (r) => `${qty(r.qty)} ${r.uom || ''}` },
    { head: 'Supplier', cell: (r) => r.supplier_name || r.supplier_id || '-' },
    { head: 'Subcontractor', cell: (r) => r.subcontractor_name || r.subcontractor_id || '-' },
    { head: 'Operation', cell: (r) => r.operation || '-' },
    { head: 'Lead time', num: true, cell: leadText },
    { head: 'Min order', num: true, cell: (r) => (r.min_order_qty == null ? '-' : `${qty(r.min_order_qty)}${r.order_multiple ? ` (x ${qty(r.order_multiple)})` : ''}`) },
    { head: 'Value', num: true, cell: (r) => money(r.value_inr) },
    { head: 'Used in', cell: (r) => r.used_in.join(', ') || '-' },
  ]
  return (
    <DemoPanel id={SECTION('sourcing_requirements')} icon={ShoppingCart} title="Sourcing requirements"
      note={reply.definitions.sourcing || 'Calculated: the bought items of the explosion, grouped by supply path.'}
      aside={<Badge variant="info">Calculated</Badge>}>
      {sourcing && (
        <p className="m-0 text-[13px] text-foreground" data-sourcing-totals="">
          {count(sourcing.totals.items)} bought items · {qty(sourcing.totals.qty)} in all · {money(sourcing.totals.value_inr)}
        </p>
      )}
      <div className="flex min-w-0 flex-col gap-5">
        {PATHS.map((p) => {
          const group = sourcing?.paths.find((g) => g.key === p.key)
          return (
            <section key={p.key} aria-labelledby={`bom-path-${p.key}`} data-sourcing-path={p.key} className="flex min-w-0 flex-col gap-2">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <h3 id={`bom-path-${p.key}`} className="m-0 text-[14px] font-semibold text-heading">{p.name}</h3>
                <PolicyBadge policy={p.policy} />
                <span className="text-[12.5px] text-muted-foreground tabular-nums">
                  {count(group?.items ?? 0)} items · {money(group?.value_inr ?? 0)}
                </span>
              </div>
              {group?.description && <p className={cn(NOTE, 'm-0')}>{group.description}</p>}
              {!group?.lines.length ? <Nothing>No item of this product comes this way.</Nothing> : (
                <RowsTable label={`Sourcing: ${p.name}`} columns={columns} rows={group.lines} rowKey={(r) => r.item_code} limit={8}
                  rowProps={(r) => ({ 'data-sourcing-item': r.item_code })} />
              )}
            </section>
          )
        })}
      </div>
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ the records

export function OrderBom({ reply }: { reply: BomReply }) {
  const view = reply.counts?.stage_views.find((s) => s.key === 'production_order_bom')
  const inst = reply.counts?.instances
  const order = reply.order
  const frozen = order?.frozen_lines ?? []
  type Frozen = (typeof frozen)[number]
  const columns: Column<Frozen>[] = [
    { head: 'Line', num: true, cell: (r) => r.line_no },
    { head: 'Component', cell: (r) => <span className="font-semibold text-heading">{r.component_item_code}</span> },
    { head: 'Qty per', num: true, cell: (r) => `${qty(r.qty_per)} ${r.uom}` },
    { head: 'Scrap', num: true, cell: (r) => pct(r.scrap_pct) },
    { head: 'Required (frozen)', num: true, cell: (r) => qty(r.required_qty) },
    { head: 'Explosion', num: true, cell: (r) => qty(r.explosion_qty) },
    {
      head: 'Difference', num: true,
      cell: (r) => <span className={cn(r.difference ? 'font-semibold text-warning' : 'text-success')}>{r.difference ? qty(r.difference) : 'None'}</span>,
    },
  ]
  return (
    <DemoPanel id={SECTION('production_order_bom')} icon={ClipboardCheck} title="Production-order BOM"
      note={view?.note || 'The manufacturing BOM lines frozen on each production order when it was released.'}
      aside={<Badge variant="secondary">Recorded</Badge>}>
      <ul className={TILES}>
        <Tile label="Production orders" value={count(inst?.production_orders)}
          sub={inst ? `${count(inst.orders_by_level.finished)} finished · ${count(inst.orders_by_level.subassembly)} subassembly · ${count(inst.orders_by_level.machined)} machined` : undefined} />
        <Tile label="Frozen requirement lines" value={count(inst?.requirement_lines)} />
        <Tile label="Order dates" value={inst?.first_order_date ? `${inst.first_order_date}` : '-'}
          sub={inst?.last_order_date && inst.last_order_date !== inst.first_order_date ? `to ${inst.last_order_date}` : undefined} />
      </ul>
      {!!inst?.orders_by_bom.length && (
        <RowsTable label="Orders per BOM revision" rows={inst.orders_by_bom} rowKey={(r) => r.bom_id} limit={8} columns={[
          { head: 'BOM', cell: (r) => r.bom_id },
          { head: 'Revision', cell: (r) => r.revision },
          { head: 'Level', cell: (r) => r.level },
          { head: 'Orders', num: true, cell: (r) => count(r.orders) },
          { head: 'Planned qty', num: true, cell: (r) => qty(r.planned_qty) },
        ]} />
      )}
      {order && (
        <div className="flex min-w-0 flex-col gap-2" data-bom-order={order.order_no}>
          <h3 className="m-0 text-[14px] font-semibold text-heading">
            Order {order.order_no}: {order.bom_id} (rev {order.revision}), {qty(order.planned_qty)} planned on {order.order_date || '-'}
          </h3>
          <RowsTable label="Frozen requirement lines" columns={columns} rows={frozen} rowKey={(r) => String(r.line_no)}
            rowProps={(r) => ({ 'data-difference': r.difference ? 'yes' : 'no' })} />
        </div>
      )}
      {inst?.missing_tables.length ? <p className={NOTE}>Not generated yet: {inst.missing_tables.join(', ')}</p> : null}
      <p className="m-0 text-[13px]">
        <Link to={productionOrdersLink(order?.order_no)} className={LINK}>
          {order ? `Open order ${order.order_no} on the Production page` : 'Open the Orders tab of the Production page'}
        </Link>
      </p>
    </DemoPanel>
  )
}

export function AsBuilt({ reply }: { reply: BomReply }) {
  const view = reply.counts?.stage_views.find((s) => s.key === 'as_built_bom')
  const inst = reply.counts?.instances
  const statuses = Object.entries(inst?.serials_by_status ?? {})
  const product = reply.product?.product_code
  return (
    <DemoPanel id={SECTION('as_built_bom')} icon={PackageCheck} title="As-built BOM"
      note={view?.note || 'What each finished pump serial consumed, lot by lot.'} aside={<Badge variant="secondary">Recorded</Badge>}>
      <ul className={TILES}>
        <Tile label="Serials" value={count(inst?.serials)}
          sub={statuses.length ? statuses.map(([s, n]) => `${count(n)} ${s}`).join(' · ') : undefined} />
        <Tile label="As-built lines" value={count(inst?.as_built_lines)} />
      </ul>
      <p className="m-0 text-[13px]">
        <Link to={productionSerialsLink(product)} className={LINK}>
          {product ? `Open the serials of ${product} on the Production page` : 'Open the Serials tab of the Production page'}
        </Link>
      </p>
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ revisions

/** The use of a revision on the date asked: used, not used (proposed - waiting for approval), or not used then. */
export function RevisionUse({ revision }: { revision: BomRevision }) {
  const proposed = revision.approval_status !== 'Approved' || /proposed/i.test(revision.status)
  if (revision.used) return <Badge variant="success">Used</Badge>
  if (proposed) return <Badge variant="warning" data-not-used="">Not used - waiting for approval</Badge>
  return <Badge variant="outline">Not used on this date</Badge>
}

function ChangeCard({ change }: { change: BomChange }) {
  return (
    <li data-change={change.change_no} className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-card px-3 py-2 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-heading">{change.change_no}</span>
        <span className="min-w-0 text-foreground">{change.title}</span>
        {change.used
          ? <Badge variant="success">Approved</Badge>
          : <Badge variant="warning">{change.approval_status} - waiting for approval, not used</Badge>}
      </div>
      {change.reason && <span className={NOTE}>{change.reason}</span>}
      <span className="text-[12px] text-muted-foreground">
        {change.change_type || 'Change'} · effective from {change.effective_from || '-'} · {count(change.boms_found)} BOM revisions
        ({count(change.by_type.EBOM)} design, {count(change.by_type.MBOM)} manufacturing) · {count(change.products)} products
        {change.approved_by ? ` · approved by ${change.approved_by} on ${change.approved_at || '-'}` : ''}
      </span>
    </li>
  )
}

export function Revisions({ reply }: { reply: BomReply }) {
  const revisions = reply.revisions
  const [changes, setChanges] = useState<BomChange[] | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let gone = false
    bomApi.changes()
      .then((r) => { if (!gone) setChanges(r.ready ? r.changes : []) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setProblem("The engineering changes can't be read right now.") })
    return () => { gone = true }
  }, [])
  const named = new Set(revisions.map((r) => r.change_no).filter(Boolean))
  const mine = (changes ?? []).filter((c) => named.has(c.change_no))
  const approved = revisions.filter((r) => r.approval_status === 'Approved').length
  const columns: Column<BomRevision>[] = [
    { head: 'BOM', cell: (r) => <><span className="font-semibold text-heading">{r.bom_id}</span><span className="block text-[11.5px] text-muted-foreground">{r.parent_item_code} · {r.bom_type === 'EBOM' ? 'design' : 'manufacturing'}</span></> },
    { head: 'Rev', cell: (r) => r.revision },
    { head: 'Effective', cell: (r) => `${r.effective_from || '-'} to ${r.effective_to || 'open'}` },
    { head: 'Approval', cell: (r) => <>{r.approval_status}<span className="block text-[11.5px] text-muted-foreground">{r.status}</span></> },
    { head: 'Change', cell: (r) => (r.change_no ? <>{r.change_no}<span className="block text-[11.5px] text-muted-foreground">{r.change_title}</span></> : '-') },
    { head: 'Use on this date', cell: (r) => <span className="flex flex-col items-start gap-0.5"><RevisionUse revision={r} /><span className="text-[11.5px] text-muted-foreground">{r.use_note}</span></span> },
  ]
  return (
    <DemoPanel id={SECTION('revisions')} icon={GitBranch} title="Revisions & engineering changes"
      note={reply.definitions.revision || 'Only an approved revision effective on the date is used. A proposed revision is shown but never used.'}>
      <p className="m-0 text-[13px] text-foreground" data-revision-summary="">
        {count(revisions.length)} revisions · {count(approved)} approved · {count(revisions.length - approved)} proposed (not used)
      </p>
      <RowsTable label="BOM revisions" columns={columns} rows={revisions} rowKey={(r) => r.bom_id} limit={12}
        rowProps={(r) => ({ 'data-revision': r.bom_id, 'data-used': r.used ? 'yes' : 'no' })} />
      <h3 className={cn(CAPTION, 'm-0')}>Engineering changes</h3>
      {problem ? <p className={NOTE} role="alert">{problem}</p> : changes === null ? (
        <p className={NOTE}>Loading the engineering changes…</p>
      ) : !mine.length ? <Nothing>No engineering change names these revisions.</Nothing> : (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Engineering changes">
          {mine.map((c) => <ChangeCard key={c.change_no} change={c} />)}
        </ul>
      )}
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ checks, explosion

export function Checks({ reply }: { reply: BomReply }) {
  return (
    <DemoPanel id={SECTION('checks')} icon={ListChecks} title="Checks"
      note="Do the numbers reconcile? Each check compares two ways of getting the same number.">
      <CheckList label="BOM checks" checks={reply.checks} />
    </DemoPanel>
  )
}

export function Explosion({ reply }: { reply: BomReply }) {
  const [view, setView] = useState<'lines' | 'components'>('lines')
  const e = reply.explosion
  if (!e) return null
  const lineColumns: Column<BomExplosionLine>[] = [
    { head: 'Level', num: true, cell: (r) => r.level },
    { head: 'Path', cell: (r) => <span className="text-muted-foreground">{r.path.join(' > ')}</span> },
    { head: 'Component', cell: (r) => <><span className="font-semibold text-heading">{r.component_item_code}</span><span className="block text-[11.5px] text-muted-foreground">{r.description}</span></> },
    { head: 'Qty per', num: true, cell: (r) => qty(r.qty_per) },
    { head: 'Unit', cell: (r) => (r.item_uom && r.item_uom !== r.line_uom ? `${r.line_uom} -> ${r.item_uom}` : r.line_uom) },
    { head: 'Unit factor', num: true, cell: (r) => qty(r.unit_factor) },
    { head: 'Scrap', num: true, cell: (r) => pct(r.scrap_pct) },
    { head: 'Gross per', num: true, cell: (r) => qty(r.gross_qty_per) },
    { head: 'Parent qty', num: true, cell: (r) => qty(r.parent_qty) },
    { head: 'Net', num: true, cell: (r) => qty(r.net_qty) },
    { head: 'Scrap qty', num: true, cell: (r) => qty(r.scrap_qty) },
    { head: 'Gross', num: true, cell: (r) => qty(r.gross_qty) },
    { head: 'Supply', cell: (r) => <PolicyBadge policy={r.supply_policy} /> },
    { head: 'Value', num: true, cell: (r) => money(r.value_inr) },
  ]
  const componentColumns: Column<BomComponent>[] = [
    { head: 'Component', cell: (r) => <><span className="font-semibold text-heading">{r.item_code}</span><span className="block text-[11.5px] text-muted-foreground">{r.description}</span></> },
    { head: 'Levels', cell: (r) => r.levels.join(', ') },
    { head: 'Lines', num: true, cell: (r) => count(r.lines) },
    { head: 'Net', num: true, cell: (r) => `${qty(r.net_qty)} ${r.uom || ''}` },
    { head: 'Gross', num: true, cell: (r) => qty(r.gross_qty) },
    { head: 'Supply', cell: (r) => <PolicyBadge policy={r.supply_policy} /> },
    { head: 'Std cost', num: true, cell: (r) => money(r.std_cost_inr) },
    { head: 'Value', num: true, cell: (r) => money(r.value_inr) },
  ]
  return (
    <DemoPanel id={SECTION('explosion')} icon={Sigma} title="Explosion"
      note={`Every manufacturing BOM line under the product for ${num(e.qty, 4)} on ${e.date}, level by level. ${reply.definitions.gross_qty || ''}`}>
      <ul className={TILES}>
        <Tile label="Lines" value={count(e.totals.lines)} sub={e.by_level.map((l) => `level ${l.level}: ${count(l.lines)}`).join(' · ')} />
        <Tile label="Components" value={count(e.totals.components)} sub={`${count(e.totals.made_items)} made · ${count(e.totals.bought_items)} bought`} />
        <Tile label="Material cost" value={money(e.totals.material_cost_inr)} sub={`${money(e.totals.material_cost_per_unit_inr)} per unit`} />
      </ul>
      <dl className="m-0 grid gap-1 text-[12px] text-muted-foreground">
        {(['net_qty', 'unit_factor', 'material_cost'] as const).filter((k) => reply.definitions[k]).map((k) => (
          <div key={k}><dt className="sr-only">{k}</dt><dd className="m-0">{reply.definitions[k]}</dd></div>
        ))}
      </dl>
      <Segmented aria-label="Show the explosion as">
        <SegmentedItem pressed={view === 'lines'} onClick={() => setView('lines')}><Hammer aria-hidden="true" />Lines</SegmentedItem>
        <SegmentedItem pressed={view === 'components'} onClick={() => setView('components')}><Truck aria-hidden="true" />Per component</SegmentedItem>
      </Segmented>
      {view === 'lines' ? (
        <RowsTable label="Explosion lines" columns={lineColumns} rows={e.lines} rowKey={(r) => `${r.path.join('>')}-${r.bom_id}-${r.line_no}`}
          rowProps={(r) => ({ 'data-line': r.component_item_code })} />
      ) : (
        <RowsTable label="Explosion per component" columns={componentColumns} rows={e.components} rowKey={(r) => r.item_code} />
      )}
    </DemoPanel>
  )
}
