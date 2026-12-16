// 14-Dec: the Traceability tab of the Production page (/production?tab=trace[&lot=FL-TP-0001]). Pick a finished lot
// or a supplier's material lot (a list from GET /api/production/lots, searched by part of the lot number or item code,
// or a lot number typed in full), then its digital thread from GET /api/production/trace:
//   a finished (or made) lot, top-down: its order, the BOM and route revisions it was built to (a later revision is
//     named as not used), the operations in time order with work centre, machine and times, the material lots issued
//     with their suppliers, the inspections, the non-conformances, the receipt - then the orders that fed it, the same
//     way, as a tree;
//   a material lot, backwards: where it was used - each order up the chain to the finished lot it ended in.
// At every step the documents the registry links to it (drawings, work instructions, material certificates ...): open
// (the browser shows a PDF) or download. The records are simulated; a finished lot's receipt line (SI) is real.
// 15-Dec: a material lot also shows "Affected serials" (GET /api/production/affected: forwards to the made lots, the
// finished lots and the pumps it reached); every order number opens the Orders tab (that order's BOM).
import { ArrowRight, Download, ExternalLink, FileText, GitBranch, PackageOpen, Search, ShieldAlert, Truck } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Segmented, SegmentedItem } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { productionApi } from '../productionApi'
import type {
  AffectedCounts, LotKind, ProductionLots, TraceDocuments, TraceLot, TraceMaterial, TraceNc, TraceOrder, WhereUsed,
} from '../productionTypes'
import { registryApi } from '../registryApi'
import type { RegistryTargetDocument, RegistryTargetKind } from '../registryTypes'
import { Link, useRouter } from '../router'
import { CAPTION, ErrorBox, NOTE, num } from './costShared'
import { stampText } from './materialsData'
import {
  LOT_PATTERN, documentIndex, minutes, orderPath, percent, productionPath, serialPath, serialVariant, versionOf,
} from './productionData'
import { Nothing, Panel, RealMark, ReplyState, RowsTable, SimulatedMark, TILES, Tile, useReply } from './productionParts'

type Docs = ReturnType<typeof documentIndex>
const count = (n: number | null | undefined) => num(n, 0)
export const LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
const traceLink = (lot: string) => productionPath({ tab: 'trace', lot })

/** A lot number that opens that lot's thread. */
export function LotLink({ lot }: { lot: string | null | undefined }) {
  if (!lot) return <span className="text-muted-foreground">-</span>
  return <Link to={traceLink(lot)} className={LINK}>{lot}</Link>
}

/** 15-Dec: an order number that opens that order's BOM (the Orders tab). */
export function OrderLink({ order }: { order: string | null | undefined }) {
  if (!order) return <span className="text-muted-foreground">-</span>
  return <Link to={orderPath(order)} className={LINK}>{order}</Link>
}

/** 15-Dec: a serial number that opens that pump (the Serials tab). */
export function SerialLink({ serial }: { serial: string | null | undefined }) {
  if (!serial) return <span className="text-muted-foreground">-</span>
  return <Link to={serialPath(serial)} className={LINK}>{serial}</Link>
}

// ------------------------------------------------------------------------------------------------ documents

/** One linked document: number, title, type, version - open it or download it. */
function DocumentRow({ link }: { link: RegistryTargetDocument }) {
  const [problem, setProblem] = useState('')
  const doc = link.document
  const version = versionOf(link)
  return (
    <li className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border bg-card px-2.5 py-1.5 text-[12.5px]"
      data-document={doc.doc_no}>
      <FileText aria-hidden="true" className="size-4 flex-none text-primary" />
      <span className="font-semibold text-heading">{doc.doc_no}</span>
      <span className="min-w-0 text-foreground">{doc.title}</span>
      <span className="text-muted-foreground">{doc.doc_type_label}{version ? ` · v${version.version_no} ${version.status}` : ' · no version yet'}</span>
      {doc.synthetic && <Badge variant="warning">Demo placeholder</Badge>}
      {version && (
        <span className="ml-auto flex items-center gap-1">
          <a href={version.download_url} target="_blank" rel="noreferrer" className={cn(LINK, 'inline-flex items-center gap-1 px-1')}
            aria-label={`Open ${doc.doc_no}`}>
            <ExternalLink aria-hidden="true" className="size-3.5" />Open
          </a>
          <Button type="button" variant="ghost" size="xs" aria-label={`Download ${doc.doc_no}`}
            onClick={() => {
              setProblem('')
              registryApi.download(version).catch((err) => {
                if (!(err instanceof AuthError)) setProblem(problemText(err, "The file can't be downloaded right now."))
              })
            }}>
            <Download aria-hidden="true" />Download
          </Button>
        </span>
      )}
      {problem && <span className="w-full text-destructive" role="alert">{problem}</span>}
    </li>
  )
}

/** The documents of one step (nothing when it has none). */
export function DocumentList({ label, links }: { label: string; links: RegistryTargetDocument[] }) {
  if (!links.length) return null
  return (
    <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label={`Documents of ${label}`}>
      {links.map((link) => <DocumentRow key={link.id} link={link} />)}
    </ul>
  )
}

function docsOf(docs: Docs, kind: RegistryTargetKind, key: string | null | undefined, opNo?: number | null) {
  return docs(kind, key, opNo)
}

// ------------------------------------------------------------------------------------------------ picking a lot

function LotPicker({ current }: { current: string }) {
  const { navigate } = useRouter()
  const [kind, setKind] = useState<LotKind>(current.startsWith('LOT-') ? 'material' : 'finished')
  const [text, setText] = useState('')
  const [search, setSearch] = useState('')
  const [reply, setReply] = useState<ProductionLots | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let gone = false
    setError('')
    productionApi.lots(kind, search)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The lots can't be read right now.")) })
    return () => { gone = true }
  }, [kind, search])

  function submit(event: FormEvent) {
    event.preventDefault()
    const typed = text.trim().toUpperCase()
    if (LOT_PATTERN.test(typed)) navigate(traceLink(typed))
    else setSearch(typed)
  }

  const finished = reply?.finished_lots ?? []
  const material = reply?.material_lots ?? []
  const shown = kind === 'finished' ? finished : material
  return (
    <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-lot-picker="">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="m-0 text-[15px] font-semibold text-heading">Trace a lot</h2>
        <Segmented aria-label="Kind of lot">
          <SegmentedItem pressed={kind === 'finished'} onClick={() => { setKind('finished'); setSearch('') }}>Finished lot</SegmentedItem>
          <SegmentedItem pressed={kind === 'material'} onClick={() => { setKind('material'); setSearch('') }}>Material lot</SegmentedItem>
        </Segmented>
      </div>
      <form className="flex flex-wrap items-center gap-2" onSubmit={submit} role="search" aria-label="Find a lot">
        <Input aria-label="Lot number or item code" className="max-w-[320px]" value={text} onChange={(e) => setText(e.target.value)}
          placeholder={kind === 'finished' ? 'FL-TP-0001 or FG00849' : 'LOT-RM0008-003 or RM0008'} maxLength={40} />
        <Button type="submit" size="sm"><Search aria-hidden="true" />Find</Button>
        {search && <Button type="button" variant="ghost" size="sm" onClick={() => { setSearch(''); setText('') }}>Show all</Button>}
      </form>
      <p className={NOTE}>A full lot number opens its thread; anything else searches the lots (part of a lot number or item code).</p>
      {error ? <ErrorBox>{error}</ErrorBox> : reply && !reply.ready ? (
        <p className={NOTE}>{reply.not_ready?.text || 'The production records are not generated yet.'}</p>
      ) : reply && (
        !shown.length ? <Nothing>No {kind} lot matches {search ? `"${search}"` : 'yet'}.</Nothing> : (
          <ul className="m-0 grid max-h-[260px] list-none grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-2 overflow-auto p-0"
            aria-label={kind === 'finished' ? 'Finished lots' : 'Material lots'}>
            {kind === 'finished' ? finished.map((l) => (
              <li key={l.lot_no}>
                <Link to={traceLink(l.lot_no)} aria-current={l.lot_no === current ? 'true' : undefined}
                  className={cn('flex flex-col rounded-lg border border-border bg-card px-3 py-2 text-[12.5px] no-underline hover:border-primary/50',
                    l.lot_no === current && 'border-primary bg-primary-soft')}>
                  <span className="font-semibold text-heading">{l.lot_no}</span>
                  <span className="text-muted-foreground">{l.item_code} · {count(l.qty)} pumps · {stampText(l.received_at)} · {l.receipt_doc_no}</span>
                </Link>
              </li>
            )) : material.map((l) => (
              <li key={l.lot_no}>
                <Link to={traceLink(l.lot_no)} aria-current={l.lot_no === current ? 'true' : undefined}
                  className={cn('flex flex-col rounded-lg border border-border bg-card px-3 py-2 text-[12.5px] no-underline hover:border-primary/50',
                    l.lot_no === current && 'border-primary bg-primary-soft')}>
                  <span className="font-semibold text-heading">{l.lot_no}</span>
                  <span className="text-muted-foreground">{l.supplier_name || l.supplier_id || '-'} · {stampText(l.received_at)} · used in {count(l.used_in_orders)} orders</span>
                </Link>
              </li>
            ))}
          </ul>
        )
      )}
      {reply?.truncated && <p className={NOTE}>Only the first lots are listed - search to narrow them down.</p>}
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ one order of the tree

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className={CAPTION}>{label}</dt>
      <dd className="m-0 text-[12.5px] font-medium break-words text-heading">{children}</dd>
    </div>
  )
}

function Materials({ materials, docs }: { materials: TraceMaterial[]; docs: Docs }) {
  const lots = [...new Set(materials.map((m) => m.lot_no))]
  return (
    <>
      <RowsTable label="Material issued" rows={materials} rowKey={(m) => m.issue_id} limit={20}
        columns={[
          { head: 'Item', cell: (m) => <span className="block min-w-[140px]"><span className="font-medium text-heading">{m.item_code}</span><span className="block text-[11.5px] text-muted-foreground">{m.description}</span></span> },
          { head: 'Lot', cell: (m) => <LotLink lot={m.lot_no} /> },
          { head: 'From', cell: (m) => (m.source_order_no ? `made by ${m.source_order_no}` : <span>{m.supplier_name || m.supplier_id || '-'}{m.supplier_batch ? <span className="block text-[11.5px] text-muted-foreground">batch {m.supplier_batch}</span> : null}</span>) },
          { head: 'Qty', num: true, cell: (m) => `${num(m.qty, 3)} ${m.uom}` },
          { head: 'Reason', cell: (m) => <span>{m.reason}{m.substitute_used && <Badge variant="info" className="ml-1">Substitute</Badge>}{m.nc_no ? ` (${m.nc_no})` : ''}</span> },
          { head: 'Op', num: true, cell: (m) => m.op_no },
          { head: 'Cost', num: true, cell: (m) => `INR ${num(m.cost_inr, 2)}` },
        ]} />
      {lots.map((lot) => <DocumentList key={lot} label={`lot ${lot}`} links={docsOf(docs, 'material_lot', lot)} />)}
    </>
  )
}

export function NcList({ ncs }: { ncs: TraceNc[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px]" aria-label="Non-conformances">
      {ncs.map((n) => (
        <li key={n.nc_no} data-nc={n.nc_no}>
          <span className="font-semibold text-heading">{n.nc_no}</span> op {n.op_no}: {n.defect_code} {n.defect_description} - {count(n.qty_affected)} {n.disposition.toLowerCase()}
          {n.lot_no && <> · lot <LotLink lot={n.lot_no} /></>}
          {' '}<Badge variant={n.status === 'Open' ? 'warning' : 'outline'}>{n.status}</Badge>
        </li>
      ))}
    </ul>
  )
}

function OrderNode({ order, docs, depth }: { order: TraceOrder; docs: Docs; depth: number }) {
  const bomDocs = docsOf(docs, 'bom_revision', order.bom?.bom_id)
  const routeDocs = docsOf(docs, 'route_operation', order.route?.routing_id, null)
  return (
    <li className={cn('min-w-0', depth > 0 && 'border-l-2 border-border pl-4 max-[520px]:pl-2.5')} data-order={order.order_no}>
      <details open={depth < 2} className="group">
        <summary className="flex cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 rounded-lg py-1.5 text-[13.5px] marker:text-muted-foreground">
          <GitBranch aria-hidden="true" className="size-4 flex-none text-primary" />
          <span className="font-semibold text-heading">{order.order_no}</span>
          <span className="text-muted-foreground">{order.level_label} · {order.item_code} {order.description}</span>
          <span className="text-foreground">{count(order.good_qty)} good of {count(order.started_qty)} started</span>
          {!!order.scrap_qty && <Badge variant="destructive">{count(order.scrap_qty)} scrapped</Badge>}
          {!!order.rework_qty && <Badge variant="warning">{count(order.rework_qty)} reworked</Badge>}
          <Badge variant="outline">{order.status}</Badge>
        </summary>
        <div className="flex min-w-0 flex-col gap-3 pt-1 pb-3">
          <p className="m-0 text-[12.5px]">
            <Link to={orderPath(order.order_no)} className={LINK} aria-label={`BOM of order ${order.order_no}`}>Planned against issued (order BOM)</Link>
          </p>
          <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">
            <Fact label="Planned">{count(order.planned_qty)} units, {stampText(order.planned_start)} – {stampText(order.planned_finish)}</Fact>
            <Fact label="Actual">{stampText(order.actual_start)} – {stampText(order.actual_finish)}</Fact>
            <Fact label="Material cost">INR {num(order.costs.actual_material_inr, 0)} (plan {num(order.costs.planned_material_inr, 0)})</Fact>
            <Fact label="Operation cost">INR {num(order.costs.actual_operation_inr, 0)} (plan {num(order.costs.planned_operation_inr, 0)})</Fact>
          </dl>
          {order.source_document_no && (
            <p className="m-0 flex flex-wrap items-center gap-2 text-[12.5px] text-foreground" data-real-anchor="">
              <RealMark /> Quantity and date from the real finished-goods receipt {order.source_document_no} row {order.source_doc_row}.
            </p>
          )}
          <DocumentList label={`item ${order.item_code}`} links={docsOf(docs, 'item', order.item_code)} />
          <DocumentList label={`order ${order.order_no}`} links={docsOf(docs, 'production_order', order.order_no)} />
          {order.bom && (
            <div className="flex flex-col gap-1.5" data-bom={order.bom.bom_id}>
              <p className="m-0 text-[12.5px] text-foreground">
                <span className="font-semibold text-heading">BOM {order.bom.bom_id}</span> revision {order.bom.revision}, effective {stampText(order.bom.effective_from)}
                {order.bom.effective_to ? ` – ${stampText(order.bom.effective_to)}` : ''} ({order.bom.status})
              </p>
              {order.bom.later_revisions.map((b) => (
                <p key={b.bom_id} className={NOTE} data-later-revision={b.bom_id}>
                  Later revision {b.revision} ({b.bom_id}, effective {stampText(b.effective_from)}, {b.status}) - not used by this order{b.change_note ? `: ${b.change_note}` : ''}.
                </p>
              ))}
              <DocumentList label={`BOM ${order.bom.bom_id}`} links={bomDocs} />
            </div>
          )}
          {order.route && (
            <div className="flex flex-col gap-1.5" data-route={order.route.routing_id}>
              <p className="m-0 text-[12.5px] text-foreground">
                <span className="font-semibold text-heading">Route {order.route.routing_id}</span> revision {order.route.revision}, effective {stampText(order.route.effective_from)}
                {order.route.description ? ` - ${order.route.description}` : ''}
              </p>
              <DocumentList label={`route ${order.route.routing_id}`} links={routeDocs} />
            </div>
          )}
          {!!order.operations.length && (
            <div className="flex flex-col gap-1.5">
              <h4 className={CAPTION}>Operations</h4>
              <ol className="m-0 flex list-none flex-col gap-2 border-l border-dashed border-border p-0 pl-3" aria-label={`Operations of ${order.order_no}`}>
                {order.operations.map((op) => (
                  <li key={op.log_id} className="flex min-w-0 flex-col gap-1 text-[12.5px]" data-operation={op.op_no}>
                    <span>
                      <span className="font-semibold text-heading">Op {op.op_no} {op.description}</span>
                      <span className="text-muted-foreground"> · {op.work_centre_code}{op.work_centre_name ? ` ${op.work_centre_name}` : ''}{op.machine_id ? ` · machine ${op.machine_id}` : ''}{op.operator_code ? ` · ${op.operator_code}` : ''}</span>
                    </span>
                    <span className="text-foreground">
                      {stampText(op.setup_start)} – {stampText(op.run_end)} · {minutes(op.actual_min)} against {minutes(op.planned_min)} planned
                      {op.variance_pct != null ? ` (${percent(op.variance_pct, true)})` : ''}
                      {op.downtime_min ? ` · ${minutes(op.downtime_min)} stopped${op.downtime_reason ? `: ${op.downtime_reason}` : ''}` : ''}
                    </span>
                    <span className="text-muted-foreground">
                      {count(op.input_qty)} in, {count(op.good_qty)} good, {count(op.scrap_qty)} scrapped, {count(op.rework_qty)} reworked{op.scrap_reason ? ` · ${op.scrap_reason}` : ''}
                    </span>
                    <DocumentList label={`op ${op.op_no} of ${order.route?.routing_id ?? order.order_no}`}
                      links={docsOf(docs, 'route_operation', order.route?.routing_id, op.op_no)} />
                  </li>
                ))}
              </ol>
            </div>
          )}
          {!!order.materials.length && (
            <div className="flex flex-col gap-1.5">
              <h4 className={CAPTION}>Material lots issued</h4>
              <Materials materials={order.materials} docs={docs} />
            </div>
          )}
          {!!order.inspections.length && (
            <div className="flex flex-col gap-1.5">
              <h4 className={CAPTION}>Inspections</h4>
              <RowsTable label={`Inspections of ${order.order_no}`} rows={order.inspections} rowKey={(i) => i.plan_id}
                columns={[
                  { head: 'Characteristic', cell: (i) => `op ${i.op_no} ${i.characteristic}` },
                  { head: 'Limits', cell: (i) => `${num(i.lower_limit, 4)} – ${num(i.upper_limit, 4)} ${i.unit}` },
                  { head: 'Measured', num: true, cell: (i) => count(i.measured) },
                  { head: 'Passed', num: true, cell: (i) => count(i.passed) },
                  { head: 'Failed', num: true, cell: (i) => count(i.failed) },
                  { head: 'Retests passed', num: true, cell: (i) => `${count(i.retest_passed)} of ${count(i.retests)}` },
                  { head: 'Range seen', num: true, cell: (i) => `${num(i.min_value, 4)} – ${num(i.max_value, 4)}` },
                ]} />
            </div>
          )}
          {!!order.ncs.length && (
            <div className="flex flex-col gap-1.5">
              <h4 className={CAPTION}>Non-conformances</h4>
              <NcList ncs={order.ncs} />
            </div>
          )}
          {order.receipt && (
            <div className="flex flex-col gap-1.5" data-receipt={order.receipt.finished_lot_no}>
              <p className="m-0 text-[12.5px] text-foreground">
                <PackageOpen aria-hidden="true" className="mr-1 inline size-4 align-text-bottom text-primary" />
                Received {count(order.receipt.qty_received)} as lot <span className="font-semibold text-heading">{order.receipt.finished_lot_no}</span> on {stampText(order.receipt.received_at)}
                {' '}({order.receipt.receipt_doc_no} row {order.receipt.receipt_doc_row}, store {order.receipt.warehouse_code}), material INR {num(order.receipt.unit_material_cost_inr, 2)} per unit
              </p>
              <DocumentList label={`lot ${order.receipt.finished_lot_no}`} links={docsOf(docs, 'finished_lot', order.receipt.finished_lot_no)} />
            </div>
          )}
          {!!order.children.length && (
            <div className="flex flex-col gap-1">
              <h4 className={CAPTION}>Fed by</h4>
              <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={`Orders that fed ${order.order_no}`}>
                {order.children.map((child) => <OrderNode key={child.order_no} order={child} docs={docs} depth={depth + 1} />)}
              </ul>
            </div>
          )}
        </div>
      </details>
    </li>
  )
}

// ------------------------------------------------------------------------------------------------ the lot and where it went

function LotHeader({ lot, docs }: { lot: TraceLot; docs: Docs }) {
  const material = lot.kind === 'material'
  const kindText = lot.kind === 'finished' ? 'Finished lot' : lot.kind === 'made' ? 'Lot made in the plant' : 'Material lot (supplier delivery)'
  return (
    <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-trace-lot={lot.lot_no}>
      <div className="flex flex-wrap items-center gap-2">
        {material ? <Truck aria-hidden="true" className="size-5 text-primary" /> : <PackageOpen aria-hidden="true" className="size-5 text-primary" />}
        <h2 className="m-0 text-[16px] font-semibold text-heading">{lot.lot_no}</h2>
        <span className="text-[13px] text-muted-foreground">{kindText}</span>
        <SimulatedMark />
      </div>
      <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">
        <Fact label="Item">{lot.item_code} {lot.description}</Fact>
        {material ? (
          <>
            <Fact label="Supplier">{lot.supplier_name || lot.supplier_id || '-'}{lot.supplier_batch ? ` · batch ${lot.supplier_batch}` : ''}</Fact>
            <Fact label="Received">{num(lot.received_qty, 3)} {lot.uom} on {stampText(lot.received_at)}</Fact>
            <Fact label="Price">INR {num(lot.unit_price_inr, 2)} per {lot.uom}</Fact>
          </>
        ) : (
          <>
            <Fact label="Order">{lot.order_no}</Fact>
            <Fact label="Received">{count(lot.qty)} on {stampText(lot.received_at)}</Fact>
            <Fact label="Receipt">{lot.receipt_doc_no} row {lot.receipt_doc_row}{lot.warehouse_code ? ` · store ${lot.warehouse_code}` : ''}</Fact>
          </>
        )}
      </dl>
      {lot.real_anchor && (
        <p className="m-0 flex flex-wrap items-center gap-2 text-[12.5px] text-foreground" data-real-anchor="">
          <RealMark /> The receipt {lot.receipt_doc_no} row {lot.receipt_doc_row} is a real finished-goods receipt line of the stock ledger (its quantity and date); everything inside the order is simulated.
        </p>
      )}
      <DocumentList label={`lot ${lot.lot_no}`} links={docsOf(docs, material ? 'material_lot' : 'finished_lot', lot.lot_no)} />
    </Card>
  )
}

function WhereUsedList({ uses }: { uses: WhereUsed[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Where used">
      {uses.map((u) => (
        <li key={u.issue_id} className="flex min-w-0 flex-col gap-1 rounded-lg border border-border bg-card px-3 py-2 text-[12.5px]" data-use={u.issue_id}>
          <span className="text-foreground">
            {num(u.qty, 3)} {u.uom} issued to <Link to={orderPath(u.order_no)} className={cn(LINK, 'font-semibold')}>{u.order_no}</Link> ({u.item_code}, op {u.op_no}, {u.reason.toLowerCase()}) on {stampText(u.issued_at)}
          </span>
          <span className="flex flex-wrap items-center gap-1 text-muted-foreground" aria-label="Chain to the finished lot">
            {u.chain.map((c, i) => (
              <span key={c.order_no} className="inline-flex items-center gap-1">
                {i > 0 && <ArrowRight aria-hidden="true" className="size-3.5" />}{c.order_no}
              </span>
            ))}
            {u.finished_lot_no && (
              <span className="inline-flex items-center gap-1">
                <ArrowRight aria-hidden="true" className="size-3.5" />
                <LotLink lot={u.finished_lot_no} /> ({u.product_code}, {count(u.finished_qty)} pumps, {stampText(u.finished_received_at)})
              </span>
            )}
          </span>
        </li>
      ))}
    </ul>
  )
}

// ------------------------------------------------------------------------------------------------ 15-Dec: forwards

/** The counts of the pumps a lot reached (the trace reply has them; the affected reply too). */
function AffectedTiles({ counts }: { counts: AffectedCounts }) {
  return (
    <ul className={TILES} aria-label="Affected counts">
      <Tile label="Pumps reached" value={count(counts.serials)} sub={`${count(counts.products)} products`} />
      <Tile label="Released" value={count(counts.released)} />
      <Tile label="Held" value={count(counts.held)} tone={counts.held ? 'over' : undefined} />
      <Tile label="Scrapped" value={count(counts.scrapped)} />
      <Tile label="Finished-product orders" value={count(counts.finished_orders)} />
      <Tile label="Lots made from it" value={count(counts.made_lots)} />
    </ul>
  )
}

/** A material (or made) lot forwards: the made lots, the finished lots and the pumps it reached. */
function AffectedPanel({ lot }: { lot: string }) {
  const state = useReply(() => productionApi.affected(lot), `affected|${lot}`, "The pumps this lot reached can't be read right now.")
  return (
    <Panel id="affected" icon={ShieldAlert} title="Affected serials" aside={<SimulatedMark />}
      note="Forwards: every lot made from this lot, the finished lots it reached and the pumps (serial numbers) that contain it - the list to check if this lot turns out to be bad.">
      <ReplyState state={state} label={`the pumps lot ${lot} reached`}>
        {(r) => (
          <>
            {r.counts && <AffectedTiles counts={r.counts} />}
            {r.note && <p className={NOTE}>{r.note}</p>}
            {!!r.made_lots?.length && (
              <div className="flex flex-col gap-1.5">
                <h3 className={CAPTION}>Lots made from it</h3>
                <RowsTable label="Lots made from it" rows={r.made_lots} rowKey={(m) => m.lot_no} limit={10}
                  columns={[
                    { head: 'Lot', cell: (m) => <LotLink lot={m.lot_no} /> },
                    { head: 'Item', cell: (m) => <span>{m.item_code}<span className="block text-[11.5px] text-muted-foreground">{m.description}</span></span> },
                    { head: 'Order', cell: (m) => <OrderLink order={m.order_no} /> },
                    { head: 'Made from', cell: (m) => m.via_lot_no },
                    { head: 'Step', num: true, cell: (m) => m.depth },
                  ]} />
              </div>
            )}
            {r.finished_lots?.length ? (
              <div className="flex flex-col gap-1.5">
                <h3 className={CAPTION}>Finished lots reached</h3>
                <RowsTable label="Finished lots reached" rows={r.finished_lots} rowKey={(f) => f.order_no} limit={10}
                  columns={[
                    { head: 'Finished lot', cell: (f) => <LotLink lot={f.finished_lot_no} /> },
                    { head: 'Order', cell: (f) => <OrderLink order={f.order_no} /> },
                    { head: 'Product', cell: (f) => <span>{f.item_code}<span className="block text-[11.5px] text-muted-foreground">{f.description}</span></span> },
                    { head: 'Received', cell: (f) => stampText(f.received_at) },
                    { head: 'Pumps', num: true, cell: (f) => count(f.serials) },
                    { head: 'Released', num: true, cell: (f) => count(f.released) },
                    { head: 'Held', num: true, cell: (f) => count(f.held) },
                    { head: 'Scrapped', num: true, cell: (f) => count(f.scrapped) },
                  ]} />
              </div>
            ) : <Nothing>This lot did not reach any finished product.</Nothing>}
            {!!r.serials?.length && (
              <div className="flex flex-col gap-1.5">
                <h3 className={CAPTION}>Pumps that contain it</h3>
                <RowsTable label="Affected serials" rows={r.serials} rowKey={(s) => s.serial_no} limit={15}
                  columns={[
                    { head: 'Serial', cell: (s) => <SerialLink serial={s.serial_no} /> },
                    { head: 'Status', cell: (s) => <Badge variant={serialVariant(s.status)}>{s.status}</Badge> },
                    { head: 'Product', cell: (s) => s.item_code },
                    { head: 'Order', cell: (s) => <OrderLink order={s.order_no} /> },
                    { head: 'Finished lot', cell: (s) => <LotLink lot={s.finished_lot_no} /> },
                    { head: 'Through', cell: (s) => `${s.via_lot_no}${s.via_role ? ` (${s.via_role.toLowerCase()})` : ''}` },
                  ]} />
                {r.truncated && (
                  <p className={NOTE}>Only the first {count(r.limit)} pumps are listed; the counts above are of all {count(r.counts?.serials)}.</p>
                )}
              </div>
            )}
          </>
        )}
      </ReplyState>
    </Panel>
  )
}

function TraceView({ lot }: { lot: string }) {
  const state = useReply(() => productionApi.trace(lot), `trace|${lot}`, "This lot's thread can't be read right now.")
  return (
    <ReplyState state={state} label={`lot ${lot}`}>
      {(r) => {
        if (!r.lot) return null
        const docs = documentIndex(r.documents as TraceDocuments[] | undefined)
        return (
          <>
            <LotHeader lot={r.lot} docs={docs} />
            {r.documents_problem && <p className={NOTE} role="status">{r.documents_problem}</p>}
            {r.tree && (
              <Panel id="tree" icon={GitBranch} title="Order tree" aside={<SimulatedMark />}
                note="Top-down: the order, the revisions it was built to, its operations, materials, inspections and non-conformances - then the orders that fed it.">
                <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Order tree">
                  <OrderNode order={r.tree} docs={docs} depth={0} />
                </ul>
              </Panel>
            )}
            {(r.direction === 'backwards' || !!r.where_used?.length) && (
              <Panel id="used" icon={ArrowRight} title="Where used" note="Each order the lot went into, up the chain to the finished lot it ended in.">
                {r.where_used?.length ? <WhereUsedList uses={r.where_used} /> : <Nothing>This lot was not issued to any order.</Nothing>}
              </Panel>
            )}
            {(r.direction === 'backwards' || !!r.affected) && <AffectedPanel lot={r.lot.lot_no} />}
            {!!r.lot_ncs?.length && (
              <Panel id="lot-ncs" icon={FileText} title="Non-conformances that name this lot">
                <NcList ncs={r.lot_ncs} />
              </Panel>
            )}
          </>
        )
      }}
    </ReplyState>
  )
}

export function TraceTab({ lot }: { lot: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-production-trace="">
      <LotPicker current={lot} />
      {lot ? <TraceView key={lot} lot={lot} /> : (
        <p className={NOTE}>Pick a finished lot to follow it down to its orders, operations, material lots and documents, or a material lot to see where it was used.</p>
      )}
    </div>
  )
}
