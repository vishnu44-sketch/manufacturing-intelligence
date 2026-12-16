// 15-Dec: the Serials tab of the Production page (/production?tab=serials). Two views:
//   the list (GET /api/production/serials, at most 500 rows - the counts are of all that match): the filters product,
//     order, status and a search go into the address (?product= &order= &status= &q=); each pump with its status, its
//     checks and whether its test report is in the document registry;
//   one pump (&serial=SN-TP-0001-001, GET /api/production/serial): the release check - the generator's status against
//     the gate (every check AND every required document approved in the registry), the as-built lines (motor serial,
//     lots), the backward trace down to the supplier lots and their supply records (purchase order lines, goods
//     receipts, incoming inspections, outside processing, invoices), the inspections with their instruments and
//     calibration, the non-conformances, the deviations and the documents.
// The records are simulated (the banner above the tab says so).
import {
  ArrowLeft, Boxes, CircleCheck, CircleX, ClipboardCheck, Download, FileText, FileWarning, Gauge, GitBranch, Ruler, Search,
} from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { productionApi } from '../productionApi'
import type {
  InstrumentUse, LotNode, LotSupply, ProductionChoices, ProductionSerial, RequiredDocument, SupplyRow,
} from '../productionTypes'
import { registryApi } from '../registryApi'
import type { RegistryTargetKind } from '../registryTypes'
import { Link, useRouter } from '../router'
import { CAPTION, LABEL, NOTE, SELECT, num } from './costShared'
import { stampText } from './materialsData'
import { SERIAL_PATTERN, productionPath, serialPath, serialVariant } from './productionData'
import { Nothing, Panel, ReplyState, RowsTable, SimulatedMark, TILES, Tile, useReply } from './productionParts'
import { DocumentList, Fact, LINK, LotLink, OrderLink, SerialLink } from './ProductionTrace'

const count = (n: number | null | undefined) => num(n, 0)

export interface SerialFilter {
  product: string
  order: string
  status: string
  q: string
}

const STATUSES = [
  { value: 'released', name: 'Released' },
  { value: 'held', name: 'Held' },
  { value: 'scrapped', name: 'Scrapped' },
]

// ------------------------------------------------------------------------------------------------ the list

function SerialFilters({ filter, choices }: { filter: SerialFilter; choices: ProductionChoices | null }) {
  const { navigate } = useRouter()
  const [order, setOrder] = useState(filter.order)
  const [text, setText] = useState(filter.q)
  const go = (change: Partial<SerialFilter>) => navigate(productionPath({ tab: 'serials', ...filter, ...change }), { replace: true })
  const products = choices?.products ?? []
  const known = !filter.product || products.some((p) => p.product_code === filter.product)
  const any = !!(filter.product || filter.order || filter.status || filter.q)

  function submit(event: FormEvent) {
    event.preventDefault()
    const typed = text.trim().toUpperCase()
    // a full serial number opens that pump
    if (SERIAL_PATTERN.test(typed)) navigate(serialPath(typed))
    else go({ order: order.trim().toUpperCase(), q: typed })
  }

  return (
    <form className="flex flex-wrap items-end gap-3" aria-label="Serial filters" onSubmit={submit}>
      <label className={cn(LABEL, 'w-[240px] max-[520px]:w-full')}>
        Product
        <select className={SELECT} value={filter.product} onChange={(e) => go({ product: e.target.value })}>
          <option value="">All products</option>
          {!known && <option value={filter.product}>{filter.product}</option>}
          {products.map((p) => <option key={p.product_code} value={p.product_code}>{p.product_code} - {p.description}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        Status
        <select className={SELECT} value={filter.status} onChange={(e) => go({ status: e.target.value })}>
          <option value="">All statuses</option>
          {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.name}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[170px]')}>
        Order
        <Input className="h-9" value={order} onChange={(e) => setOrder(e.target.value)} placeholder="PO-TP-0001" maxLength={40} />
      </label>
      <label className={cn(LABEL, 'w-[200px]')}>
        Search
        <Input className="h-9" value={text} onChange={(e) => setText(e.target.value)} placeholder="Serial, order or lot" maxLength={40} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Search</Button>
      {any && (
        <Button type="button" variant="ghost" size="sm"
          onClick={() => { setOrder(''); setText(''); navigate(productionPath({ tab: 'serials' }), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

function reportText(inRegistry: boolean | null, doc: string | null) {
  if (!doc) return <span className="text-muted-foreground">-</span>
  if (inRegistry === null) return <span className="text-muted-foreground">{doc} (not checked)</span>
  return inRegistry
    ? <Badge variant="success" title={doc}>In registry</Badge>
    : <Badge variant="warning" title={doc}>Missing</Badge>
}

function SerialList({ filter, choices }: { filter: SerialFilter; choices: ProductionChoices | null }) {
  const key = `serials|${filter.product}|${filter.order}|${filter.status}|${filter.q}`
  const state = useReply(() => productionApi.serials(filter), key, "The serial numbers can't be read right now.")
  return (
    <div className="flex min-w-0 flex-col gap-4" data-serial-list="">
      <SerialFilters key={key} filter={filter} choices={choices} />
      <ReplyState state={state} label="the serial numbers">
        {(r) => (
          <>
            <ul className={TILES} aria-label="Serial counts">
              <Tile label="Pumps" value={count(r.total)} sub={r.truncated ? `first ${count(r.shown)} listed` : undefined} />
              <Tile label="Released" value={count(r.counts?.released)} />
              <Tile label="Held" value={count(r.counts?.held)} tone={r.counts?.held ? 'over' : undefined} />
              <Tile label="Scrapped" value={count(r.counts?.scrapped)} />
            </ul>
            {r.documents_problem && <p className={NOTE} role="status">{r.documents_problem}</p>}
            {r.serials?.length ? (
              <RowsTable label="Serial numbers" rows={r.serials} rowKey={(s) => s.serial_no} limit={25}
                rowProps={(s) => ({ 'data-serial': s.serial_no })}
                columns={[
                  { head: 'Serial', cell: (s) => <SerialLink serial={s.serial_no} /> },
                  { head: 'Status', cell: (s) => <Badge variant={serialVariant(s.status)}>{s.status}</Badge> },
                  { head: 'Product', cell: (s) => <span className="block min-w-[140px]">{s.item_code}<span className="block text-[11.5px] text-muted-foreground">{s.description}</span></span> },
                  { head: 'Order', cell: (s) => <OrderLink order={s.order_no} /> },
                  { head: 'Finished lot', cell: (s) => <LotLink lot={s.finished_lot_no} /> },
                  { head: 'Assembled', cell: (s) => stampText(s.assembled_at) },
                  { head: 'Checks', cell: (s) => (s.checks_passed ? 'Passed' : <span className="text-warning">Not passed</span>) },
                  { head: 'Test report', cell: (s) => reportText(s.test_report_in_registry, s.test_report_doc) },
                ]} />
            ) : <Nothing>No pump matches these filters.</Nothing>}
            {r.truncated && (
              <p className={NOTE}>Only the first {count(r.shown)} of {count(r.total)} pumps are listed - use the filters to narrow them down.</p>
            )}
          </>
        )}
      </ReplyState>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ one pump

function Mark({ ok, children }: { ok: boolean; children: string }) {
  return ok
    ? <span className="inline-flex items-center gap-1 text-success"><CircleCheck aria-hidden="true" className="size-4" />{children}</span>
    : <span className="inline-flex items-center gap-1 text-warning"><CircleX aria-hidden="true" className="size-4" />{children}</span>
}

function RequiredDocumentRow({ d }: { d: RequiredDocument }) {
  const [problem, setProblem] = useState('')
  return (
    <li className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border bg-card px-2.5 py-1.5 text-[12.5px]"
      data-required-document={d.doc_no} data-present={d.present ? 'yes' : 'no'}>
      <Mark ok={d.present}>{d.present ? 'Present' : d.status === 'not approved' ? 'Not approved' : 'Missing'}</Mark>
      {d.document_id
        ? <Link to={`/registry?doc=${d.document_id}`} className={cn(LINK, 'font-semibold')}>{d.doc_no}</Link>
        : <span className="font-semibold text-heading">{d.doc_no}</span>}
      {d.title && <span className="text-foreground">{d.title}</span>}
      <span className="text-muted-foreground">
        {d.kind ? d.kind.replace(/_/g, ' ') : 'document'}
        {d.approved_version_no ? ` · v${d.approved_version_no} approved` : ''}
        {d.effective_from ? ` · effective ${stampText(d.effective_from)}` : ''}
      </span>
      {d.download_url && (
        <Button type="button" variant="ghost" size="xs" className="ml-auto" aria-label={`Download ${d.doc_no}`}
          onClick={() => {
            setProblem('')
            registryApi.downloadUrl(d.download_url!).catch((err) => {
              if (!(err instanceof AuthError)) setProblem(problemText(err, "The file can't be downloaded right now."))
            })
          }}>
          <Download aria-hidden="true" />Download
        </Button>
      )}
      {problem && <span className="w-full text-destructive" role="alert">{problem}</span>}
    </li>
  )
}

function ReleasePanel({ r }: { r: ProductionSerial }) {
  const rel = r.release!
  return (
    <Panel id="release" icon={ClipboardCheck} title="Release check" note={r.definition}>
      <div className="grid grid-cols-1 gap-3 @min-[760px]:grid-cols-2" data-release={rel.releasable ? 'yes' : 'no'}>
        <div className="flex flex-col gap-1 rounded-lg border border-border px-3 py-2">
          <span className={CAPTION}>Generator status (the records only)</span>
          <span><Badge variant={serialVariant(rel.generator_status)}>{rel.generator_status}</Badge></span>
          {rel.release_note && <span className={NOTE}>{rel.release_note}</span>}
        </div>
        <div className={cn('flex flex-col gap-1 rounded-lg border px-3 py-2', rel.releasable ? 'border-success/40 bg-success-soft' : 'border-warning/40 bg-warning-soft')}>
          <span className={CAPTION}>Release gate (checks and documents)</span>
          <span className="text-[14px] font-semibold text-heading" data-gate="">{rel.releasable ? 'Releasable' : 'Not releasable'}</span>
          <span className="text-[12.5px] text-foreground">
            Checks {rel.checks_ok ? 'all passed' : 'not all passed'} · documents{' '}
            {rel.documents_ok === null ? 'not checked' : `${count(rel.documents_present)} of ${count(rel.documents_required)} present`}
          </span>
        </div>
      </div>
      <p className={cn('m-0 text-[12.5px]', rel.agrees_with_generator ? 'text-foreground' : 'font-medium text-warning')} data-agrees={rel.agrees_with_generator ? 'yes' : 'no'}>
        {rel.agrees_with_generator
          ? "The gate agrees with the generator's status."
          : "The gate does not agree with the generator's status."}
      </p>
      {!!rel.reasons.length && (
        <ul className="m-0 flex list-disc flex-col gap-0.5 pl-5 text-[12.5px] text-foreground" aria-label="Why not releasable">
          {rel.reasons.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
      )}
      <div className="flex flex-col gap-1.5">
        <h3 className={CAPTION}>Checks</h3>
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px]" aria-label="Release checks">
          {(r.checks ?? []).map((c) => (
            <li key={c.key} className="flex flex-wrap items-center gap-x-2" data-check={c.key} data-ok={c.ok ? 'yes' : 'no'}>
              <Mark ok={c.ok}>{c.ok ? 'OK' : 'Failed'}</Mark>
              <span className="font-medium text-heading">{c.label}</span>
              <span className="text-muted-foreground">{c.value ?? '-'} ({c.level})</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-col gap-1.5">
        <h3 className={CAPTION}>Required documents</h3>
        {r.documents_check?.length ? (
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Required documents">
            {r.documents_check.map((d) => <RequiredDocumentRow key={d.doc_no} d={d} />)}
          </ul>
        ) : <Nothing>No required documents are listed for this pump.</Nothing>}
        {r.documents_note && <p className={NOTE}>{r.documents_note}</p>}
      </div>
    </Panel>
  )
}

// the supply records of a supplier lot: the main columns of each kind, in one line
const v = (row: SupplyRow, key: string) => (row[key] === null || row[key] === undefined || row[key] === '' ? null : String(row[key]))
const join = (...parts: (string | null | false)[]) => parts.filter(Boolean).join(' · ')

const SUPPLY: { key: keyof LotSupply; name: string; line: (r: SupplyRow) => string }[] = [
  { key: 'purchase_order_lines', name: 'Purchase order lines', line: (r) => join(`${v(r, 'po_no')} line ${v(r, 'line_no') ?? '-'}`, v(r, 'po_kind'), v(r, 'vendor_id'),
    v(r, 'ordered_qty') && `${v(r, 'ordered_qty')} ${v(r, 'uom') ?? ''} ordered`.trim(), v(r, 'unit_price_inr') && `INR ${v(r, 'unit_price_inr')} each`,
    v(r, 'order_date') && `ordered ${stampText(v(r, 'order_date'))}`, v(r, 'line_status')) },
  { key: 'goods_receipts', name: 'Goods receipts', line: (r) => join(v(r, 'grn_no'), v(r, 'grn_kind'), v(r, 'po_no') && `for ${v(r, 'po_no')}`,
    v(r, 'accepted_qty') && `${v(r, 'accepted_qty')} accepted`, Number(v(r, 'rejected_qty')) > 0 && `${v(r, 'rejected_qty')} rejected`,
    v(r, 'received_at') && `received ${stampText(v(r, 'received_at'))}`, v(r, 'supplier_batch') && `batch ${v(r, 'supplier_batch')}`) },
  { key: 'incoming_inspections', name: 'Incoming inspections', line: (r) => join(v(r, 'inspection_no'), v(r, 'grn_no') && `of ${v(r, 'grn_no')}`,
    v(r, 'sample_size') && `sample ${v(r, 'sample_size')}`, v(r, 'result'), Number(v(r, 'rejected_qty')) > 0 && `${v(r, 'rejected_qty')} rejected`,
    v(r, 'reason'), v(r, 'disposition'), v(r, 'inspected_at') && stampText(v(r, 'inspected_at'))) },
  { key: 'outside_processing', name: 'Outside processing', line: (r) => join(v(r, 'osp_no'), v(r, 'operation'), v(r, 'vendor_name') ?? v(r, 'vendor_id'),
    v(r, 'sent_qty') && `${v(r, 'sent_qty')} sent`, v(r, 'returned_qty') && `${v(r, 'returned_qty')} returned`,
    Number(v(r, 'loss_qty')) > 0 && `${v(r, 'loss_qty')} lost`, v(r, 'status')) },
  { key: 'invoices', name: 'Supplier invoices', line: (r) => join(v(r, 'invoice_no'), v(r, 'invoice_kind'), v(r, 'billed_qty') && `${v(r, 'billed_qty')} billed`,
    v(r, 'amount_inr') && `INR ${v(r, 'amount_inr')}`, v(r, 'invoice_date') && stampText(v(r, 'invoice_date')), v(r, 'match_status'), v(r, 'match_note')) },
]

function SupplyRecords({ lot, supply }: { lot: string; supply: LotSupply }) {
  const kinds = SUPPLY.filter((k) => supply[k.key]?.length)
  if (!kinds.length) return <p className={NOTE}>No supply records for this lot.</p>
  return (
    <div className="flex flex-col gap-1.5" aria-label={`Supply records of ${lot}`} role="group">
      {kinds.map((k) => (
        <div key={k.key} className="flex flex-col gap-0.5" data-supply={k.key}>
          <span className={CAPTION}>{k.name}</span>
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0 text-[12.5px] text-foreground">
            {supply[k.key].map((row, i) => <li key={i}>{k.line(row)}</li>)}
          </ul>
        </div>
      ))}
    </div>
  )
}

function LotTreeNode({ node, depth }: { node: LotNode; depth: number }) {
  return (
    <li className={cn('min-w-0', depth > 0 && 'border-l-2 border-border pl-4 max-[520px]:pl-2.5')} data-lot-node={node.lot_no}>
      <details open={depth < 3}>
        <summary className="flex cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 rounded-lg py-1.5 text-[13px] marker:text-muted-foreground">
          <span className="font-semibold text-heading">{node.lot_no}</span>
          <span className="text-muted-foreground">{node.item_code} {node.description}</span>
          <Badge variant={node.source === 'made' ? 'info' : 'outline'}>{node.source === 'made' ? 'Made in the plant' : node.source === 'supplier' ? 'Supplier lot' : 'Unknown'}</Badge>
        </summary>
        <div className="flex min-w-0 flex-col gap-2 pt-1 pb-2 text-[12.5px]">
          <p className="m-0 flex flex-wrap items-center gap-x-2 text-foreground">
            <LotLink lot={node.lot_no} />
            {node.order_no && <>· made by <OrderLink order={node.order_no} /></>}
            {node.supplier_id && <>· {node.supplier_name || node.supplier_id}{node.supplier_batch ? `, batch ${node.supplier_batch}` : ''}</>}
            {node.received_at && <>· received {stampText(node.received_at)}{node.received_qty != null ? ` (${num(node.received_qty, 3)})` : ''}</>}
            {node.certificate_doc && <>· certificate {node.certificate_doc}</>}
          </p>
          {node.supply && <SupplyRecords lot={node.lot_no} supply={node.supply} />}
          {!!node.children.length && (
            <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={`Lots used for ${node.lot_no}`}>
              {node.children.map((c) => <LotTreeNode key={c.lot_no} node={c} depth={depth + 1} />)}
            </ul>
          )}
        </div>
      </details>
    </li>
  )
}

function InstrumentList({ instruments }: { instruments: InstrumentUse[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[12.5px]" aria-label="Instruments">
      {instruments.map((i) => (
        <li key={i.instrument_id} className="flex min-w-0 flex-col gap-0.5 rounded-lg border border-border px-3 py-2" data-instrument={i.instrument_id}>
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-heading">{i.instrument_id}</span>
            <span className="text-muted-foreground">{join(i.instrument_name, i.work_centre_code, i.status)}</span>
            {i.calibrated_on_result_dates
              ? <Badge variant="success">Calibrated on the result dates</Badge>
              : <Badge variant="warning">Not calibrated on {i.uncovered_dates.map(stampText).join(', ')}</Badge>}
          </span>
          <span className="text-muted-foreground">
            Used {stampText(i.used_from)}{i.used_to && i.used_to !== i.used_from ? ` – ${stampText(i.used_to)}` : ''}
            {i.calibrations.length ? ` · ${i.calibrations.map((c) => `${c.calibration_id} valid ${stampText(c.calibrated_on)} – ${stampText(c.valid_until)}${c.certificate_doc ? ` (${c.certificate_doc})` : ''}`).join('; ')}` : ''}
          </span>
        </li>
      ))}
    </ul>
  )
}

const KIND_NAMES: Partial<Record<RegistryTargetKind, string>> = {
  serial: 'pump', production_order: 'order', finished_lot: 'lot', material_lot: 'lot', item: 'item',
  route_operation: 'route', supplier_part: 'supplier part', instrument: 'instrument', inspection_plan: 'inspection plan',
}

function SerialView({ serial }: { serial: string }) {
  const state = useReply(() => productionApi.serial(serial), `serial|${serial}`, "This pump can't be read right now.")
  return (
    <ReplyState state={state} label={`pump ${serial}`}>
      {(r) => {
        if (!r.serial) return null
        const s = r.serial
        // the documents of each target as the server scoped them (a whole route: also its operations' documents)
        const seen = new Set<string>()
        const linked = (r.documents ?? []).filter((t) => {
          const id = `${t.kind}|${t.key}|${t.op_no ?? ''}`
          if (seen.has(id) || !t.documents.length) return false
          seen.add(id)
          return true
        })
        return (
          <>
            <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-serial-header={s.serial_no}>
              <div className="flex flex-wrap items-center gap-2">
                <Boxes aria-hidden="true" className="size-5 text-primary" />
                <h2 className="m-0 text-[16px] font-semibold text-heading">{s.serial_no}</h2>
                <span className="text-[13px] text-muted-foreground">{s.item_code} {s.description} · unit {s.unit_no}</span>
                <Badge variant={serialVariant(s.status)}>{s.status}</Badge>
                <SimulatedMark />
              </div>
              <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">
                <Fact label="Order"><OrderLink order={s.order_no} /></Fact>
                <Fact label="Finished lot"><LotLink lot={s.finished_lot_no} /></Fact>
                <Fact label="Assembled">{stampText(s.assembled_at)}</Fact>
                <Fact label="Released">{stampText(s.released_at)}{s.location_code ? ` · store ${s.location_code}` : ''}</Fact>
                <Fact label="Motor serial">{s.motor_serial || '-'}</Fact>
                <Fact label="Pump head lot"><LotLink lot={s.pump_head_lot_no} /></Fact>
                <Fact label="Pump head order"><OrderLink order={r.pump_head_order?.order_no} /></Fact>
                <Fact label="Scrapped at">{s.scrap_op_no ? `op ${s.scrap_op_no}${s.nc_no ? ` (${s.nc_no})` : ''}` : '-'}</Fact>
              </dl>
            </Card>
            {r.release && <ReleasePanel r={r} />}
            <Panel id="as-built" icon={Boxes} title="As built" note="What went into this pump: each line with its lot (and the motor's own serial number).">
              {r.as_built?.length ? (
                <RowsTable label="As-built lines" rows={r.as_built} rowKey={(b) => String(b.line)}
                  columns={[
                    { head: 'Line', num: true, cell: (b) => b.line },
                    { head: 'Role', cell: (b) => b.role || '-' },
                    { head: 'Component', cell: (b) => <span className="block min-w-[140px]">{b.component_item_code}<span className="block text-[11.5px] text-muted-foreground">{b.description}</span></span> },
                    { head: 'Lot', cell: (b) => <LotLink lot={b.lot_no} /> },
                    { head: 'Component serial', cell: (b) => b.component_serial || '-' },
                    { head: 'Qty', num: true, cell: (b) => `${num(b.qty, 3)} ${b.uom ?? ''}` },
                    { head: 'From', cell: (b) => (b.source_order_no ? <>made by <OrderLink order={b.source_order_no} /></> : <span>{b.supplier_name || b.supplier_id || '-'}{b.supplier_batch ? <span className="block text-[11.5px] text-muted-foreground">batch {b.supplier_batch}</span> : null}</span>) },
                    { head: 'Deviation', cell: (b) => b.deviation_no || '-' },
                  ]} />
              ) : <Nothing>No as-built lines are recorded for this pump.</Nothing>}
            </Panel>
            <Panel id="backward" icon={GitBranch} title="Backward trace" aside={<SimulatedMark />} note={r.trace_note}>
              {r.backward_trace?.length ? (
                <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Backward trace">
                  {r.backward_trace.map((n) => <LotTreeNode key={n.lot_no} node={n} depth={0} />)}
                </ul>
              ) : <Nothing>No lots are recorded for this pump.</Nothing>}
              {r.supply_available === false && (
                <p className={NOTE}>The supply records (purchase orders, goods receipts, incoming inspections, outside processing, invoices) are not generated yet.</p>
              )}
            </Panel>
            <Panel id="inspections" icon={Ruler} title="Inspections" note="This pump's own results, then the results of its order and its pump head order.">
              {r.inspections?.length ? (
                <RowsTable label="Inspections of this pump" rows={r.inspections} rowKey={(i) => i.result_id}
                  columns={[
                    { head: 'Op', num: true, cell: (i) => i.op_no },
                    { head: 'Characteristic', cell: (i) => i.characteristic || i.plan_id },
                    { head: 'Limits', cell: (i) => `${num(i.lower_limit, 4)} – ${num(i.upper_limit, 4)} ${i.unit ?? ''}` },
                    { head: 'Measured', num: true, cell: (i) => num(i.measured_value, 4) },
                    { head: 'Result', cell: (i) => <Badge variant={i.result === 'Pass' ? 'success' : 'warning'}>{i.result}</Badge> },
                    { head: 'Attempt', num: true, cell: (i) => i.attempt },
                    { head: 'Instrument', cell: (i) => i.instrument_id || '-' },
                    { head: 'At', cell: (i) => stampText(i.measured_at) },
                    { head: 'NC', cell: (i) => i.nc_no || '-' },
                  ]} />
              ) : <Nothing>No results recorded for this pump itself.</Nothing>}
              {!!r.order_inspections?.length && (
                <RowsTable label="Inspections of its orders" rows={r.order_inspections} rowKey={(i) => `${i.order_no}|${i.plan_id}`}
                  columns={[
                    { head: 'Order', cell: (i) => <OrderLink order={i.order_no} /> },
                    { head: 'Op', num: true, cell: (i) => i.op_no },
                    { head: 'Characteristic', cell: (i) => i.characteristic || i.plan_id },
                    { head: 'Measured', num: true, cell: (i) => count(i.measured) },
                    { head: 'Passed', num: true, cell: (i) => count(i.passed) },
                    { head: 'Failed', num: true, cell: (i) => count(i.failed) },
                    { head: 'Instruments', cell: (i) => i.instruments.join(', ') || '-' },
                  ]} />
              )}
            </Panel>
            {!!r.instruments?.length && (
              <Panel id="instruments" icon={Gauge} title="Instruments and calibration" note="Each instrument used, and whether a calibration was valid on the days it measured.">
                <InstrumentList instruments={r.instruments} />
              </Panel>
            )}
            {(!!r.ncs?.length || !!r.deviations?.length) && (
              <Panel id="serial-ncs" icon={FileWarning} title="Non-conformances and deviations">
                {!!r.ncs?.length && (
                  <RowsTable label="Non-conformances" rows={r.ncs} rowKey={(n) => n.nc_no}
                    columns={[
                      { head: 'NC', cell: (n) => <span>{n.nc_no}{n.this_pump && <Badge variant="warning" className="ml-1">This pump</Badge>}</span> },
                      { head: 'Of', cell: (n) => n.scope },
                      { head: 'Order', cell: (n) => <OrderLink order={n.order_no} /> },
                      { head: 'Defect', cell: (n) => `op ${n.op_no} ${n.defect_code} ${n.defect_description}` },
                      { head: 'Disposition', cell: (n) => `${count(n.qty_affected)} ${n.disposition.toLowerCase()}` },
                      { head: 'Status', cell: (n) => <Badge variant={n.status === 'Open' ? 'warning' : 'outline'}>{n.status}</Badge> },
                    ]} />
                )}
                {!!r.deviations?.length && (
                  <RowsTable label="Deviations" rows={r.deviations} rowKey={(d) => d.deviation_no}
                    columns={[
                      { head: 'Deviation', cell: (d) => <span>{d.deviation_no}{d.on_this_pump && <Badge variant="info" className="ml-1">This pump</Badge>}</span> },
                      { head: 'Kind', cell: (d) => d.kind },
                      { head: 'Lot', cell: (d) => (d.lot_no ? <LotLink lot={d.lot_no} /> : '-') },
                      { head: 'Reason', cell: (d) => d.reason || '-' },
                      { head: 'Status', cell: (d) => <Badge variant={d.status === 'Approved' ? 'success' : 'warning'}>{d.status}</Badge> },
                    ]} />
                )}
              </Panel>
            )}
            <Panel id="serial-documents" icon={FileText} title="Documents" note="Everything the document registry links to this pump, its order, lots, instruments and inspection plans.">
              {r.documents_problem && <p className={NOTE} role="status">{r.documents_problem}</p>}
              {linked.length ? linked.map((t) => (
                <DocumentList key={`${t.kind}|${t.key}|${t.op_no ?? ''}`} label={`${KIND_NAMES[t.kind] ?? t.kind} ${t.key}`}
                  links={t.documents} />
              )) : !r.documents_problem && <Nothing>No documents are linked yet.</Nothing>}
            </Panel>
          </>
        )
      }}
    </ReplyState>
  )
}

export function SerialsTab({ serial, filter, choices }: { serial: string; filter: SerialFilter; choices: ProductionChoices | null }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-production-serials="">
      {serial ? (
        <>
          <p className="m-0 text-[13px]">
            <Link to={productionPath({ tab: 'serials' })} className={cn(LINK, 'inline-flex items-center gap-1')}>
              <ArrowLeft aria-hidden="true" className="size-4" />All serial numbers
            </Link>
          </p>
          <SerialView key={serial} serial={serial} />
        </>
      ) : <SerialList filter={filter} choices={choices} />}
    </div>
  )
}
