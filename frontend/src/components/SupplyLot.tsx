// 15-Dec: one supplier lot or one outside-processing order on the Supply page (/supply?lot=LOT-.. or ?osp=OSP-..):
// the whole chain from GET /api/supply/lot - the header (item, path, open or not), where the material is now (owner,
// location, quantity, status), the steps in time order with the owner and the location AFTER each step, the checks
// (sent = returned + loss + held, accepted = lot, billed = accepted, amounts) and the records behind it (PO lines,
// receipts, inspections, the outside-processing order, the stock moves, the invoices). The examples section uses the
// same timeline. Simulated records; theme colour names only (light + dark).
import { ArrowRight, MapPin, PackageSearch, Route, User } from 'lucide-react'
import type { ReactNode } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { supplyApi } from '../supplyApi'
import type { SupplyChain, SupplyLot as SupplyLotReply, SupplyRecord, SupplyStep } from '../supplyTypes'
import { Link } from '../router'
import { supplyPath } from './bomData'
import { CAPTION, NOTE, money, num } from './costShared'
import { CheckList, DemoPanel, DemoReplyState, type ReplyStateOf, pathName, PolicyBadge, when } from './demoParts'
import { type Column, Nothing, RowsTable, useReply } from './productionParts'

export const LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
const qty = (n: number | null | undefined) => num(n, 3)

/** A supplier lot number that opens its chain. */
export function LotLink({ lot }: { lot: string | null | undefined }) {
  if (!lot) return <span className="text-muted-foreground">-</span>
  return <Link to={supplyPath({ lot })} className={LINK}>{lot}</Link>
}

/** An outside-processing order number that opens its chain. */
export function OspLink({ osp }: { osp: string | null | undefined }) {
  if (!osp) return <span className="text-muted-foreground">-</span>
  return <Link to={supplyPath({ osp })} className={LINK}>{osp}</Link>
}

// ------------------------------------------------------------------------------------------------ the timeline

function OwnerAfter({ step }: { step: SupplyStep }) {
  if (!step.owner && !step.location) {
    return <span className="text-muted-foreground" data-after="">Owner and location do not change</span>
  }
  const changed = step.owner_before && step.owner && step.owner_before !== step.owner
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-0.5" data-after="">
      <span className="text-muted-foreground">After this step:</span>
      <span className="inline-flex items-center gap-1" data-owner={step.owner ?? ''}>
        <User aria-hidden="true" className="size-3.5 text-muted-foreground" />Owner {step.owner || '-'}
        {changed && <span className="text-muted-foreground">(was {step.owner_before})</span>}
      </span>
      <span className="inline-flex items-center gap-1" data-location={step.location ?? ''}>
        <MapPin aria-hidden="true" className="size-3.5 text-muted-foreground" />Location {step.location || '-'}
      </span>
    </span>
  )
}

/** The steps in time order: what happened, its document, when, how much, from - to, owner and location after it. */
export function StepsTimeline({ steps, label = 'Steps' }: { steps: SupplyStep[]; label?: string }) {
  if (!steps.length) return <Nothing>No steps recorded.</Nothing>
  return (
    <ol className="m-0 flex list-none flex-col p-0" aria-label={label}>
      {steps.map((s, i) => (
        <li key={`${s.step}-${s.document}-${i}`} data-step={s.step} className="relative flex gap-3 pb-3 last:pb-0">
          <span aria-hidden="true" className="relative flex w-5 flex-none justify-center">
            <span className="mt-1.5 size-2.5 rounded-full bg-primary" />
            {i < steps.length - 1 && <span className="absolute top-4 bottom-0 w-px bg-border" />}
          </span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5 text-[13px]">
            <span className="flex flex-wrap items-baseline gap-x-2">
              <span className="font-semibold text-heading">{s.step}</span>
              {s.document && <span className="text-foreground">{s.document}</span>}
              <span className="text-[12px] text-muted-foreground tabular-nums">{when(s.at)}</span>
            </span>
            {(s.qty != null || s.from_location || s.to_location) && (
              <span className="flex flex-wrap items-center gap-x-2 text-[12.5px] text-foreground">
                {s.qty != null && <span className="tabular-nums">{qty(s.qty)} {s.uom || ''}</span>}
                {(s.from_location || s.to_location) && (
                  <span className="inline-flex items-center gap-1 text-muted-foreground">
                    {s.from_location || '-'}<ArrowRight aria-hidden="true" className="size-3" />{s.to_location || '-'}
                  </span>
                )}
              </span>
            )}
            <span className="text-[12.5px]"><OwnerAfter step={s} /></span>
            {s.note && <span className={NOTE}>{s.note}</span>}
          </div>
        </li>
      ))}
    </ol>
  )
}

/** Where the material is now. */
export function CurrentState({ chain }: { chain: SupplyChain }) {
  const c = chain.current
  if (!c) return null
  return (
    <dl className="m-0 grid grid-cols-2 gap-3 @min-[760px]:grid-cols-4" aria-label="Current state" data-current="">
      {([['Owner', c.owner], ['Location', c.location], ['Quantity', c.qty == null ? '-' : `${qty(c.qty)} ${chain.item?.uom || ''}`], ['Status', c.status]] as const).map(([k, v]) => (
        <div key={k} className="flex min-w-0 flex-col rounded-xl border border-border bg-card px-3 py-2">
          <dt className={CAPTION}>{k}</dt>
          <dd className="m-0 text-[14px] font-semibold text-heading">{v || '-'}</dd>
        </div>
      ))}
    </dl>
  )
}

// ------------------------------------------------------------------------------------------------ the records

const cell = (row: SupplyRecord, key: string): ReactNode => {
  const v = row[key]
  if (v === null || v === undefined || v === '') return '-'
  if (typeof v === 'number') return /_inr$/.test(key) ? money(v) : qty(v)
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return when(v)
  return String(v)
}

function RecordTable({ label, rows, keys }: { label: string; rows: SupplyRecord[]; keys: [string, string][] }) {
  if (!rows.length) return null
  const columns: Column<SupplyRecord>[] = keys.map(([key, head]) => ({
    head, num: rows.some((r) => typeof r[key] === 'number'),
    cell: (r) => (key === 'lot_no' ? <LotLink lot={r.lot_no as string} /> : key === 'osp_no' ? <OspLink osp={r.osp_no as string} /> : cell(r, key)),
  }))
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <h3 className={cn(CAPTION, 'm-0')}>{label}</h3>
      <RowsTable label={label} columns={columns} rows={rows} rowKey={(r) => keys.map(([k]) => String(r[k] ?? '')).join('|')} limit={6} />
    </div>
  )
}

function Records({ chain }: { chain: SupplyChain }) {
  const poLines = [chain.po_line, chain.service_po_line].filter((r): r is SupplyRecord => !!r)
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <RecordTable label="Purchase order lines" rows={poLines} keys={[
        ['po_no', 'PO'], ['line_no', 'Line'], ['po_kind', 'Kind'], ['vendor_id', 'Vendor'], ['ordered_qty', 'Ordered'],
        ['unit_price_inr', 'Price'], ['order_date', 'Ordered on'], ['due_date', 'Due'], ['ship_to', 'Ship to'], ['line_status', 'Status'],
      ]} />
      <RecordTable label="Goods receipts" rows={chain.receipts} keys={[
        ['grn_no', 'Receipt'], ['grn_kind', 'Kind'], ['received_at', 'Received'], ['received_at_location', 'At'],
        ['delivered_qty', 'Delivered'], ['accepted_qty', 'Accepted'], ['rejected_qty', 'Rejected'], ['supplier_batch', 'Supplier batch'],
        ['certificate_doc', 'Certificate'],
      ]} />
      <RecordTable label="Incoming inspections" rows={chain.inspections} keys={[
        ['inspection_no', 'Inspection'], ['inspected_at', 'When'], ['inspection_location', 'At'], ['result', 'Result'],
        ['sample_size', 'Sample'], ['rejected_qty', 'Rejected'], ['reason', 'Reason'], ['return_doc', 'Returned on'],
      ]} />
      {chain.osp && <RecordTable label="Outside-processing order" rows={[chain.osp]} keys={[
        ['osp_no', 'Order'], ['vendor_id', 'Vendor'], ['operation', 'Operation'], ['sent_qty', 'Sent'], ['returned_qty', 'Returned'],
        ['loss_qty', 'Loss'], ['held_qty', 'Held'], ['loss_reason', 'Loss reason'], ['dispatched_at', 'Sent on'],
        ['expected_return_at', 'Expected back'], ['returned_at', 'Back on'], ['status', 'Status'],
      ]} />}
      <RecordTable label="Stock moves" rows={chain.moves} keys={[
        ['move_no', 'Move'], ['move_type', 'Type'], ['moved_at', 'When'], ['from_location', 'From'], ['to_location', 'To'],
        ['qty', 'Qty'], ['owner_before', 'Owner before'], ['owner', 'Owner after'], ['document_no', 'Document'],
      ]} />
      <RecordTable label="Invoices" rows={chain.invoices} keys={[
        ['invoice_no', 'Invoice'], ['invoice_kind', 'Kind'], ['vendor_id', 'Vendor'], ['invoice_date', 'Date'], ['billed_qty', 'Billed'],
        ['unit_price_inr', 'Price'], ['amount_inr', 'Amount'], ['match_status', 'Match'], ['match_note', 'Note'],
      ]} />
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the view

export function ChainHeader({ chain }: { chain: SupplyChain }) {
  const name = chain.lot?.lot_no || chain.request?.lot || chain.request?.osp || '-'
  return (
    <div className="flex flex-wrap items-center gap-2" data-chain={name}>
      <span className="text-[16px] font-semibold text-heading">{name}</span>
      {chain.item && <span className="text-[13px] text-foreground">{chain.item.item_code} · {chain.item.description}</span>}
      {chain.path_key && <Badge variant="outline">{pathName(chain.path_key)}</Badge>}
      <PolicyBadge policy={chain.path} />
      {chain.open
        ? <Badge variant="warning" data-open="">Open - material still at the vendor</Badge>
        : chain.lot && <Badge variant="success">Received as a lot</Badge>}
    </div>
  )
}

export function LotView({ state }: { state: ReplyStateOf<SupplyLotReply> }) {
  return (
    <DemoReplyState state={state} label="the supply chain" notReadyTitle="The supply records are not generated yet">
      {(chain) => (
        <>
          <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5">
            <ChainHeader chain={chain} />
            <CurrentState chain={chain} />
          </Card>
          <DemoPanel id="supply-steps" icon={Route} title="Steps" note="In time order. Owner and location are shown as they are AFTER each step.">
            <StepsTimeline steps={chain.steps} />
          </DemoPanel>
          <DemoPanel id="supply-lot-checks" icon={PackageSearch} title="Checks" note="Do the quantities and amounts of this chain add up?">
            <CheckList label="Chain checks" checks={chain.checks} />
          </DemoPanel>
          <DemoPanel id="supply-records" icon={PackageSearch} title="Records" note="The table rows behind the steps, as they are.">
            <Records chain={chain} />
          </DemoPanel>
        </>
      )}
    </DemoReplyState>
  )
}

/** Reads one lot or one OSP order (the address names it). */
export function useLot(lot: string, osp: string) {
  return useReply(() => supplyApi.lot(osp ? { osp } : { lot }), `${lot}|${osp}`, "This supply chain can't be read right now.")
}
