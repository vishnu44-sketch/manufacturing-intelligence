// 16-Dec: one customer order end to end (GET /api/order-to-sale/order?line= | ?so=&fy= | ?invoice=, or the example
// order GET /api/order-to-sale/example): the timeline of the chain steps (the role, the records, the date, the gate
// and REAL vs SIMULATED), then the cards - configuration and BOM revision (used / not used), the pumps (serials, links
// to the Production page), the made part (the in-house casing featured), the bought parts' supply chain and the outside
// processing (links to the Supply page), capacity, shipment, the REAL invoice lines, credit notes and returns, the
// margin (real revenue, simulated cost, factor, calibrated cost) and the maintenance that hit the order. When the
// request names several pump lines, the reply has candidates: pick one.
import {
  ArrowLeft, Boxes, CircleCheck, Cog, Factory, FileText, Gauge, Hammer, PackageCheck, ReceiptText, Scale, Truck, Undo2, Wrench,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { type OtsOrderPick, orderToSaleApi } from '../orderToSaleApi'
import type { OtsMargin, OtsOrderView, OtsRevision, OtsTimelineStep } from '../orderToSaleTypes'
import { Link } from '../router'
import { CAPTION, NOTE, num } from './costShared'
import { stampText } from './materialsData'
import { fyText, gateState, orderLinePath, otsPath, pumpPath, supplyLotPath, supplyOspPath, units } from './orderToSaleData'
import { CalibratedMark, Chips, GateBadge, OtsState } from './orderToSaleParts'
import { DeliveryBadge, ExampleButton } from './OrderToSaleOrders'
import { Fact, LINK, OrderLink } from './ProductionTrace'
import { inr, minutes, percent, serialVariant } from './productionData'
import { Nothing, Panel, RealMark, RowsTable, SimulatedMark, TILES, Tile, useReply } from './productionParts'

const count = (n: number | null | undefined) => num(n, 0)

function Facts({ children }: { children: ReactNode }) {
  return <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">{children}</dl>
}

// ------------------------------------------------------------------------------------------------ timeline

function TimelineStep({ step, last }: { step: OtsTimelineStep; last: boolean }) {
  const state = gateState(step.gate_ok)
  return (
    <li className="relative flex gap-3 pb-3 last:pb-0" data-timeline-step={step.step_no} data-gate={state} data-real={step.real ? 'yes' : 'no'}>
      {!last && <span aria-hidden="true" className="absolute top-8 bottom-0 left-[15px] w-px bg-border" />}
      <span aria-hidden="true"
        className={cn('z-[1] flex size-8 flex-none items-center justify-center rounded-full border text-[12px] font-semibold',
          state === 'ok' ? 'border-success/40 bg-success-soft text-success'
            : state === 'failed' ? 'border-destructive/40 bg-danger-soft text-destructive' : 'border-border bg-card text-muted-foreground')}>
        {step.step_no}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1 rounded-lg border border-border bg-card px-3 py-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[13px] font-semibold text-heading"><span className="sr-only">Step {step.step_no}: </span>{step.step_name}</span>
          <span className="ml-auto flex flex-wrap items-center gap-2">
            {step.real ? <RealMark /> : <SimulatedMark />}
            <GateBadge ok={step.gate_ok} />
          </span>
        </div>
        <span className="text-[12px] text-muted-foreground">
          <span className="font-medium text-foreground">{step.role}</span>
          {' · '}{step.at ? stampText(step.at) : 'not reached'}{step.at_end ? ` - ${stampText(step.at_end)}` : ''}
          {' · '}{step.data_basis}
        </span>
        <Chips items={step.record_ids} label={`Records of step ${step.step_no}`} />
        {step.check && <span className="text-[12px] leading-relaxed text-foreground">{step.check}</span>}
      </div>
    </li>
  )
}

function Timeline({ chain }: { chain: OtsTimelineStep[] }) {
  if (!chain.length) return null
  return (
    <Panel id="timeline" icon={CircleCheck} title="Timeline of this order"
      note="Each step of the chain for this order: who worked it, the records, when, and whether its gate held. REAL steps stand on real rows.">
      <ol className="m-0 flex list-none flex-col p-0" aria-label="Order timeline">
        {chain.map((s, i) => <TimelineStep key={s.step_no} step={s} last={i === chain.length - 1} />)}
      </ol>
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ cards

function Revision({ rev }: { rev: OtsRevision }) {
  return (
    <li className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 rounded-lg border border-border px-2.5 py-1.5 text-[12.5px]"
      data-revision={rev.bom_id} data-used={rev.used ? 'yes' : 'no'}>
      {rev.used ? <Badge variant="success">Used</Badge> : <Badge variant="outline">Not used</Badge>}
      <span className="font-semibold text-heading">{rev.bom_id}</span>
      <span className="text-muted-foreground">{rev.bom_type} rev {rev.revision} · {rev.approval_status} · {rev.effective_from ?? '-'} - {rev.effective_to ?? 'open'}</span>
      <span className="w-full text-[12px] text-muted-foreground">{rev.note}</span>
    </li>
  )
}

function ConfigurationCard({ r }: { r: OtsOrderView }) {
  const c = r.configuration
  const revisions = r.bom ? [r.bom.ebom, r.bom.mbom, ...r.bom.other_revisions, ...r.bom.production_boms].filter((x): x is OtsRevision => !!x) : []
  const seen = new Set<string>()
  const unique = revisions.filter((x) => (seen.has(x.bom_id + x.relation) ? false : (seen.add(x.bom_id + x.relation), true)))
  return (
    <Panel id="configuration" icon={Cog} title="Configuration and BOM revision" aside={<SimulatedMark />}
      note={c?.gate_note ?? undefined}>
      {c ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-semibold text-heading">{c.configuration}</span>
            <GateBadge ok={c.gate_ok} okText={`Gate ${c.gate_status}`} failedText={`Gate ${c.gate_status}`} />
          </div>
          <Facts>
            <Fact label="Series / frame">{c.series}-{c.frame_no}-{c.suffix}</Fact>
            <Fact label="Power">{c.power_kw ?? '-'} kW</Fact>
            <Fact label="Supply">{c.voltage ?? '-'} {c.frequency ?? ''}</Fact>
            <Fact label="Size">{c.size_class ?? '-'}</Fact>
            <Fact label="EBOM">{c.ebom_revision ?? '-'}</Fact>
            <Fact label="MBOM">{c.bom_revision ?? '-'}</Fact>
            <Fact label="Approved by">{c.bom_approved_by ?? '-'}</Fact>
            <Fact label="Approved on">{c.bom_approved_at ?? '-'}</Fact>
          </Facts>
        </>
      ) : <Nothing>No configuration record for this order line.</Nothing>}
      {r.bom?.available === false && <p className={NOTE}>The BOM revisions are not available (the BOM demo is not generated).</p>}
      {!!unique.length && (
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="BOM revisions">
          {unique.map((rev) => <Revision key={rev.bom_id + rev.relation} rev={rev} />)}
        </ul>
      )}
    </Panel>
  )
}

function SerialsCard({ r }: { r: OtsOrderView }) {
  const rel = r.release
  const orders = r.production?.orders ?? []
  return (
    <Panel id="serials" icon={PackageCheck} title="Pumps (serial numbers)" aside={<SimulatedMark />}
      note="The pumps allocated to this order's invoices, first released first allocated. Open one on the Production page.">
      {rel && (
        <ul className={TILES} aria-label="Pump release">
          <Tile label="Pumps" value={count(rel.serials)} />
          <Tile label="Released" value={count(rel.released)} />
          <Tile label="Held" value={count(rel.held)} tone={rel.held ? 'over' : undefined} />
          <Tile label="From older stock" value={units(r.no_serial_units)} sub="units with no serial" />
        </ul>
      )}
      {r.serials.length ? (
        <RowsTable label="Pumps of this order" rows={r.serials} rowKey={(s) => s.serial_no} limit={10}
          rowProps={(s) => ({ 'data-serial': s.serial_no })}
          columns={[
            { head: 'Serial', cell: (s) => <Link to={pumpPath(s.serial_no)} className={LINK}>{s.serial_no}</Link> },
            { head: 'Status', cell: (s) => <Badge variant={serialVariant(s.status)}>{s.status}</Badge> },
            { head: 'Production order', cell: (s) => <OrderLink order={s.order_no} /> },
            { head: 'Released', cell: (s) => stampText(s.released_at) },
            { head: 'Invoice', cell: (s) => s.invoice_number ?? '-' },
            { head: 'Shipment', cell: (s) => s.shipment_no ?? '-' },
            { head: 'Motor serial', cell: (s) => s.motor_serial ?? '-' },
          ]} />
      ) : <Nothing>No pump with a serial number went to this order.</Nothing>}
      {r.serials_truncated && <p className={NOTE}>Only the first {count(r.serials.length)} of {count(r.serials_total)} pumps are listed.</p>}
      {!!r.no_serial_units && r.no_serial_note && <p className={NOTE}>{units(r.no_serial_units)} units without a serial: {r.no_serial_note}</p>}
      {r.production?.note && <p className={NOTE}>{r.production.note}</p>}
      {!!orders.length && (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[12.5px]" aria-label="Production orders">
          {orders.map((o) => (
            <li key={o.order_no} className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <OrderLink order={o.order_no} />
              <span className="text-muted-foreground">{o.status} · {units(o.good_qty)} good of {units(o.planned_qty)} · BOM {o.bom_id ?? '-'}</span>
              {o.source_document_no && (
                <span className="inline-flex items-center gap-1">anchored on <RealMark /> receipt {o.source_document_no}{o.source_doc_row ? ` row ${o.source_doc_row}` : ''}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

function MadePartsCard({ r }: { r: OtsOrderView }) {
  const parts = [...r.made_parts].sort((a, b) => Number(b.featured) - Number(a.featured))
  if (!parts.length) return null
  return (
    <Panel id="made" icon={Hammer} title="Made in house" aside={<SimulatedMark />}
      note="The parts the pumps' production orders made, down to the raw lots and their suppliers.">
      <ul className="m-0 flex list-none flex-col gap-3 p-0" aria-label="Made parts">
        {parts.map((p) => (
          <li key={p.order_no} data-made-part={p.order_no} data-featured={p.featured ? 'yes' : 'no'}
            className={cn('flex min-w-0 flex-col gap-2 rounded-lg border px-3 py-2', p.featured ? 'border-primary/40 bg-primary-soft/40' : 'border-border')}>
            <div className="flex flex-wrap items-center gap-2">
              {p.featured && <Badge variant="default">Featured</Badge>}
              <span className="text-[13px] font-semibold text-heading">{p.description ?? p.item_code}</span>
              <span className="text-[12px] text-muted-foreground">{p.item_code} · {p.level} · lot {p.lot_no ?? '-'}</span>
              <span className="ml-auto"><OrderLink order={p.order_no} /></span>
            </div>
            {p.raw_lots.map((lot) => (
              <p key={lot.lot_no} className="m-0 text-[12.5px] text-foreground">
                Raw lot <Link to={supplyLotPath(lot.lot_no)} className={LINK}>{lot.lot_no}</Link> ({lot.item_code}) from {lot.supplier_name ?? lot.supplier_id ?? '-'}
                {lot.osp_nos.map((osp) => <span key={osp}> · outside processing <Link to={supplyOspPath(osp)} className={LINK}>{osp}</Link></span>)}
                {!!lot.po_nos.length && <span className="text-muted-foreground"> · PO {lot.po_nos.join(', ')}</span>}
              </p>
            ))}
            {!!p.operations.length && (
              <RowsTable label={`Operations of ${p.order_no}`} rows={p.operations} rowKey={(o) => o.log_id} limit={6}
                columns={[
                  { head: 'Op', cell: (o) => o.op_no },
                  { head: 'Work centre', cell: (o) => o.work_centre_code },
                  { head: 'Machine', cell: (o) => o.machine_id ?? '-' },
                  { head: 'Start', cell: (o) => stampText(o.setup_start) },
                  { head: 'End', cell: (o) => stampText(o.run_end) },
                  { head: 'Good', num: true, cell: (o) => units(o.good_qty) },
                  { head: 'Scrap', num: true, cell: (o) => units(o.scrap_qty) },
                  { head: 'Downtime', num: true, cell: (o) => minutes(o.downtime_min) },
                ]} />
            )}
          </li>
        ))}
      </ul>
    </Panel>
  )
}

const firstOf = (rows: Record<string, unknown>[] | undefined, key: string) =>
  (rows ?? []).map((row) => row[key]).filter((v) => v !== null && v !== undefined && v !== '').map(String)

function BoughtPartsCard({ r }: { r: OtsOrderView }) {
  if (!r.bought_parts.length && !r.outside_processing.length) return null
  return (
    <Panel id="bought" icon={Boxes} title="Bought parts and outside processing" aside={<SimulatedMark />}
      note="The supplier lots in the pumps, with their purchase order, goods receipt, incoming inspection and supplier invoice.">
      {!!r.bought_parts.length && (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Bought parts">
          {r.bought_parts.map((b) => (
            <li key={b.lot_no} className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-border px-3 py-2" data-bought-lot={b.lot_no}>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[13px] font-semibold text-heading">{b.role}: {b.description ?? b.item_code}</span>
                <Link to={supplyLotPath(b.lot_no)} className={cn(LINK, 'text-[12.5px]')}>{b.lot_no}</Link>
                <span className="text-[12px] text-muted-foreground">
                  {b.supplier_name ?? b.supplier_id ?? '-'} · received {stampText(b.received_at)} · {count(b.serials)} pumps
                  {b.certificate_doc ? ` · certificate ${b.certificate_doc}` : ''}
                </span>
              </div>
              {b.supply ? (
                <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-1 text-[12px] @min-[760px]:grid-cols-4">
                  <Fact label="Purchase order">{firstOf(b.supply.purchase_order_lines, 'po_no').join(', ') || '-'}</Fact>
                  <Fact label="Goods receipt">{firstOf(b.supply.goods_receipts, 'grn_no').join(', ') || '-'}</Fact>
                  <Fact label="Inspection">{firstOf(b.supply.incoming_inspections, 'inspection_no').map((no, i) =>
                    `${no} ${firstOf(b.supply?.incoming_inspections, 'result')[i] ?? ''}`.trim()).join(', ') || '-'}</Fact>
                  <Fact label="Supplier invoice">{firstOf(b.supply.invoices, 'invoice_no').join(', ') || '-'}</Fact>
                </dl>
              ) : <p className={NOTE}>No supply records for this lot.</p>}
            </li>
          ))}
        </ul>
      )}
      {!!r.outside_processing.length && (
        <RowsTable label="Outside processing" rows={r.outside_processing} rowKey={(o) => o.osp_no}
          columns={[
            { head: 'Order', cell: (o) => <Link to={supplyOspPath(o.osp_no)} className={LINK}>{o.osp_no}</Link> },
            { head: 'Operation', cell: (o) => o.operation ?? '-' },
            { head: 'Vendor', cell: (o) => o.vendor_name ?? o.vendor_id ?? '-' },
            { head: 'Lot', cell: (o) => o.lot_no ?? '-' },
            { head: 'Sent', cell: (o) => stampText(o.dispatched_at) },
            { head: 'Back', cell: (o) => stampText(o.returned_at) },
            { head: 'Status', cell: (o) => o.status ?? '-' },
            { head: 'Used in', cell: (o) => o.used_in_lots.join(', ') || '-' },
          ]} />
      )}
    </Panel>
  )
}

function CapacityCard({ r }: { r: OtsOrderView }) {
  if (!r.capacity.length) return null
  return (
    <Panel id="order-capacity" icon={Gauge} title="Capacity of the work centres it used" aside={<SimulatedMark />}>
      <RowsTable label="Capacity of this order" rows={r.capacity} rowKey={(c) => `${c.work_centre_code}|${c.month}`}
        rowProps={(c) => ({ 'data-over': c.over_capacity ? 'yes' : 'no' })}
        columns={[
          { head: 'Work centre', cell: (c) => c.work_centre_code },
          { head: 'Month', cell: (c) => c.month },
          { head: 'Planned / available', num: true, cell: (c) => `${num(c.planned_load_hours, 1)} h / ${num(c.available_hours, 0)} h` },
          { head: 'Utilisation', num: true, cell: (c) => percent(c.utilisation_pct) },
          { head: 'This order', num: true, cell: (c) => `${count(c.this_order_operations)} of ${count(c.operations)} ops` },
          { head: 'Load', cell: (c) => (c.over_capacity ? <Badge variant="warning">Over capacity</Badge> : <Badge variant="success">Fits</Badge>) },
        ]} />
    </Panel>
  )
}

function ShipmentCard({ r }: { r: OtsOrderView }) {
  return (
    <Panel id="shipment" icon={Truck} title="Shipment and delivery" aside={<SimulatedMark />}
      note="Packing list, dispatch, proof of delivery and the delivery date are simulated; the promised date is real.">
      {r.shipments.length ? (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Shipments">
          {r.shipments.map((s) => {
            const onTime = s.on_time_for_this_line ?? s.on_time
            return (
              <li key={s.shipment_no} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2" data-shipment={s.shipment_no}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[13px] font-semibold text-heading">{s.shipment_no}</span>
                  <span className="text-[12px] text-muted-foreground">invoice {s.invoice_number} · {s.status}</span>
                  <span className="ml-auto">
                    <DeliveryBadge row={{ delivery_status: s.delivered_at ? 'Delivered' : 'In transit', on_time: onTime, days_late: s.days_late }} />
                  </span>
                </div>
                <Facts>
                  <Fact label="Packing list">{s.packing_list_doc ?? '-'}</Fact>
                  <Fact label="Packed">{stampText(s.packed_at)}</Fact>
                  <Fact label="Shipped">{stampText(s.shipped_at)}</Fact>
                  <Fact label="Carrier">{s.carrier ?? '-'}{s.transport_mode ? ` (${s.transport_mode})` : ''}</Fact>
                  <Fact label="Proof of delivery">{s.delivery_proof_doc ?? '-'}</Fact>
                  <Fact label="Delivered">{stampText(s.delivered_at)}</Fact>
                  <Fact label="Promised (real)">{s.line_promised_date ?? s.promised_date ?? '-'}</Fact>
                  <Fact label="Units">{count(s.total_units)} ({count(s.serial_units)} with serial)</Fact>
                </Facts>
              </li>
            )
          })}
        </ul>
      ) : <Nothing>Nothing shipped for this order yet.</Nothing>}
    </Panel>
  )
}

function InvoiceCard({ r }: { r: OtsOrderView }) {
  return (
    <Panel id="invoices" icon={ReceiptText} title="Invoice lines" aside={<RealMark />}
      note="Real invoice lines of this order (value before GST and freight).">
      {r.invoice_lines.length ? (
        <RowsTable label="Invoice lines" rows={r.invoice_lines} rowKey={(i) => String(i.invoice_line_id)}
          rowProps={(i) => ({ 'data-invoice-line': String(i.invoice_line_id), 'data-real': i.real ? 'yes' : 'no' })}
          columns={[
            { head: 'Invoice', cell: (i) => i.invoice_number },
            { head: 'Date', cell: (i) => i.invoice_date },
            { head: 'Line', cell: (i) => i.invoice_line_id },
            { head: 'Qty', num: true, cell: (i) => units(i.qty) },
            { head: 'Revenue', num: true, cell: (i) => inr(i.revenue_inr) },
            { head: 'Sale type', cell: (i) => i.sale_type ?? '-' },
            { head: 'Shipment', cell: (i) => i.shipment_no ?? '-' },
            { head: 'Margin', num: true, cell: (i) => (i.margin?.margin_pct == null ? '-' : percent(i.margin.margin_pct)) },
          ]} />
      ) : <Nothing>Not invoiced yet.</Nothing>}
    </Panel>
  )
}

function ReturnsCard({ r }: { r: OtsOrderView }) {
  if (!r.credit_notes.length && !r.returns.length && !r.field_feedback.length) return null
  return (
    <Panel id="returns" icon={Undo2} title="Credit notes and returns"
      note="The credit notes are real; how a return was handled (its kind and the serial taken back) is simulated.">
      {!!r.credit_notes.length && (
        <div className="flex flex-col gap-1.5">
          <span className="flex items-center gap-2"><RealMark /><span className={CAPTION}>Credit notes</span></span>
          <RowsTable label="Credit notes" rows={r.credit_notes} rowKey={(c) => String(c.invoice_line_id)}
            columns={[
              { head: 'Note', cell: (c) => c.note_number },
              { head: 'Date', cell: (c) => c.note_date },
              { head: 'Original invoice', cell: (c) => c.original_invoice_number ?? '-' },
              { head: 'Qty', num: true, cell: (c) => units(c.qty) },
              { head: 'Value', num: true, cell: (c) => inr(c.value_inr) },
              { head: 'Reason', cell: (c) => c.reason ?? '-' },
            ]} />
        </div>
      )}
      {!!r.returns.length && (
        <div className="flex flex-col gap-1.5">
          <span className="flex items-center gap-2"><SimulatedMark /><span className={CAPTION}>Returns handling</span></span>
          <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[12.5px]" aria-label="Returns">
            {r.returns.map((x) => (
              <li key={x.return_id} className="rounded-lg border border-border px-3 py-2" data-return={x.return_id}>
                <span className="font-semibold text-heading">{x.return_id}</span> · <Badge variant={/quality|warranty/i.test(x.kind) ? 'warning' : 'outline'}>{x.kind}</Badge>
                {' · '}{units(x.qty)} unit{x.serial_no ? <> · serial <Link to={pumpPath(x.serial_no)} className={LINK}>{x.serial_no}</Link></> : ''}
                <span className="block text-muted-foreground">{x.kind_rule}. {x.link_basis}.</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!!r.field_feedback.length && <p className={NOTE}>{count(r.field_feedback.length)} field feedback records (simulated).</p>}
    </Panel>
  )
}

function MarginCard({ m }: { m: OtsMargin | null }) {
  return (
    <Panel id="margin" icon={Scale} title="Margin" aside={<CalibratedMark />}
      note="Real revenue minus the calibrated cost of the pumps with a serial. The calibrated margin is about 30 % by construction - not a business number.">
      {m ? (
        <>
          <dl className="m-0 grid grid-cols-1 gap-2 @min-[760px]:grid-cols-2" aria-label="Margin math">
            <MarginLine label="Revenue" mark={<RealMark />} value={inr(m.revenue_inr)} />
            <MarginLine label="Covered revenue (units with a serial)" value={`${inr(m.covered_revenue_inr)} · ${percent(m.cost_coverage_pct)}`} />
            <MarginLine label="Simulated cost" mark={<SimulatedMark />} value={inr(m.simulated_cost_inr)} />
            <MarginLine label="Calibration factor" value={Number.isFinite(m.calibration_factor) ? num(m.calibration_factor, 3) : '-'} />
            <MarginLine label="Calibrated cost" mark={<CalibratedMark />} value={inr(m.calibrated_cost_inr)} />
            <MarginLine label="Margin (calibrated)" value={`${inr(m.margin_inr)} · ${percent(m.margin_pct)}`} strong />
            <MarginLine label="Margin before calibration" value={`${inr(m.simulated_margin_inr)} · ${percent(m.simulated_margin_pct)}`} />
            <MarginLine label="Credit notes" mark={<RealMark />} value={inr(m.credit_notes_inr)} />
          </dl>
          <p className={NOTE} data-margin-math="">{m.math}</p>
          {m.math_ok === false && (
            <p className="m-0 text-[12.5px] text-destructive" role="alert">The margin does not add up: {m.problems.join('; ')}</p>
          )}
          {m.calibration?.note && <p className={NOTE}>{m.calibration.note}</p>}
        </>
      ) : <Nothing>No margin: nothing invoiced yet.</Nothing>}
    </Panel>
  )
}

function MarginLine({ label, value, mark, strong }: { label: string; value: string; mark?: ReactNode; strong?: boolean }) {
  return (
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-1.5">
      <dt className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">{label}{mark}</dt>
      <dd className={cn('m-0 text-[13px] tabular-nums', strong ? 'font-semibold text-heading' : 'text-foreground')}>{value}</dd>
    </div>
  )
}

function MaintenanceCard({ r }: { r: OtsOrderView }) {
  if (!r.maintenance.length) return null
  return (
    <Panel id="order-maintenance" icon={Wrench} title="Machine faults that hit this order" aside={<SimulatedMark />}>
      <RowsTable label="Maintenance of this order" rows={r.maintenance} rowKey={(w) => w.wo_no}
        columns={[
          { head: 'Work order', cell: (w) => w.wo_no },
          { head: 'Machine', cell: (w) => `${w.machine_id} ${w.machine_name}` },
          { head: 'Fault', cell: (w) => w.fault },
          { head: 'Action', cell: (w) => w.action },
          { head: 'Started', cell: (w) => stampText(w.started_at) },
          { head: 'Downtime', num: true, cell: (w) => minutes(w.downtime_min) },
          { head: 'Spares', num: true, cell: (w) => inr(w.spare_parts_cost_inr) },
          { head: 'Ops of this order', num: true, cell: (w) => count(w.this_order_operations) },
        ]} />
    </Panel>
  )
}

// ------------------------------------------------------------------------------------------------ the view

function Candidates({ r }: { r: OtsOrderView }) {
  return (
    <Card className="flex flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-ots-candidates="">
      <h2 className="m-0 text-[15px] font-semibold text-heading">This request names {r.candidates.length} pump order lines - choose one</h2>
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Order lines to choose from">
        {r.candidates.map((c) => (
          <li key={c.sales_order_line_id} className="flex flex-wrap items-center gap-2 rounded-lg border border-border px-3 py-2 text-[12.5px]">
            <Link to={orderLinePath(c.sales_order_line_id)} className={LINK}>SO {c.so_number} line {c.sales_order_line_id}</Link>
            <span className="text-muted-foreground">FY {fyText(c.so_financial_year)} · {c.order_date} · {c.product_code} · {c.customer_name} · {units(c.ordered_qty)} ordered</span>
            <DeliveryBadge row={c} />
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Header({ r }: { r: OtsOrderView }) {
  const o = r.order!
  const so = r.so_line
  return (
    <Card className="flex flex-col gap-3 px-5 py-4 max-[760px]:px-3.5" data-ots-order={o.sales_order_line_id}>
      <div className="flex flex-wrap items-center gap-2">
        <Factory aria-hidden="true" className="size-5 text-primary" />
        <h2 className="m-0 text-[17px] font-semibold text-heading">SO {o.so_number} line {o.sales_order_line_id}</h2>
        <span className="text-[12.5px] text-muted-foreground">FY {fyText(o.so_financial_year)}</span>
        <RealMark />
        <span className="ml-auto flex flex-wrap items-center gap-2"><DeliveryBadge row={o} /></span>
      </div>
      <Facts>
        <Fact label="Customer">{r.customer ? `${r.customer.customer_name} (${r.customer.customer_code})` : o.customer_name}</Fact>
        <Fact label="Pump">{o.product_code} - {o.description}</Fact>
        <Fact label="Ordered">{units(o.ordered_qty)} on {o.order_date}</Fact>
        <Fact label="Promised">{o.promised_date ?? '-'}</Fact>
        <Fact label="Unit price">{inr(so?.unit_price_inr ?? o.unit_price_inr)}</Fact>
        <Fact label="SO line status">{o.so_line_status}</Fact>
        <Fact label="Invoiced">{units(o.invoiced_qty)} ({o.invoice_numbers.join(', ') || 'none'})</Fact>
        <Fact label="Customer reference">{so?.customer_ref_no ?? '-'}</Fact>
      </Facts>
    </Card>
  )
}

export function OrderView({ pick, example }: { pick: OtsOrderPick; example: boolean }) {
  const key = example ? 'example' : `order|${pick.line ?? ''}|${pick.so ?? ''}|${pick.fy ?? ''}|${pick.invoice ?? ''}`
  const state = useReply(() => (example ? orderToSaleApi.example() : orderToSaleApi.order(pick)), key, "This order can't be read right now.")
  return (
    <div className="flex min-w-0 flex-col gap-4" data-ots-order-view={example ? 'example' : 'order'}>
      <div className="flex flex-wrap items-center gap-3">
        <Link to={otsPath({ tab: 'orders' })} className={cn(LINK, 'inline-flex items-center gap-1 text-[13px]')}>
          <ArrowLeft aria-hidden="true" className="size-4" />All orders
        </Link>
        {!example && <span className="ml-auto"><ExampleButton /></span>}
      </div>
      <OtsState state={state} label="the order">
        {(r) => (
          <>
            {example && r.example && (
              <p className="m-0 flex items-start gap-2 rounded-lg border border-info/30 bg-info-soft px-3.5 py-2.5 text-[13px] leading-relaxed text-foreground" data-example="">
                <FileText aria-hidden="true" className="mt-0.5 size-4 flex-none text-info" />
                <span><span className="font-semibold text-heading">Example order. </span>
                  {r.example.found ? r.example.rule : 'No order meets the example rule yet.'}</span>
              </p>
            )}
            {!r.order && r.candidates.length > 0 && <Candidates r={r} />}
            {!r.order && !r.candidates.length && <Nothing>No order found.</Nothing>}
            {r.order && (
              <>
                <Header r={r} />
                <Timeline chain={r.chain} />
                <div className="grid min-w-0 grid-cols-1 gap-4 @min-[1100px]:grid-cols-2">
                  <ConfigurationCard r={r} />
                  <MarginCard m={r.margin} />
                </div>
                <SerialsCard r={r} />
                <MadePartsCard r={r} />
                <BoughtPartsCard r={r} />
                <div className="grid min-w-0 grid-cols-1 gap-4 @min-[1100px]:grid-cols-2">
                  <ShipmentCard r={r} />
                  <InvoiceCard r={r} />
                </div>
                <ReturnsCard r={r} />
                <CapacityCard r={r} />
                <MaintenanceCard r={r} />
                {!!Object.keys(r.definitions ?? {}).length && (
                  <details className="rounded-xl border border-border bg-card px-4 py-3">
                    <summary className="cursor-pointer text-[13px] font-semibold text-heading">Definitions</summary>
                    <dl className="m-0 mt-2 flex flex-col gap-1.5 text-[12.5px] leading-relaxed">
                      {Object.entries(r.definitions).map(([name, text]) => (
                        <div key={name}><dt className="inline font-semibold text-heading">{name.replace(/_/g, ' ')}: </dt><dd className="m-0 inline">{text}</dd></div>
                      ))}
                    </dl>
                  </details>
                )}
              </>
            )}
          </>
        )}
      </OtsState>
    </div>
  )
}

