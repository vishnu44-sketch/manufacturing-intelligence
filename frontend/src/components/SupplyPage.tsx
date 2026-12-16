// 15-Dec: the Supply page (/supply, every user) - the SIMULATED purchasing and subcontracting records behind the
// supplier lots, read-only, no AI call (supplyApi.ts). From top to bottom:
//   the "Simulated / synthetic demo data" notice with the reply's note;
//   a box to open one supplier lot (LOT-..) or outside-processing order (OSP-..);
//   with ?lot= or ?osp=: that chain (SupplyLot.tsx) - steps with owner and location after each, current state, checks;
//   else the overview: one card per supply path (lots, POs, receipts, rejections, outside processing sent / returned /
//     loss / held, invoices), vendor-held stock (open OSP orders, overdue marked), the reconciliation checks, the
//     invoices and their three-way-match differences, the orders list (filters ?path= &status= &q= in the address)
//     and the examples - one complete transaction per path, and the open orders at a vendor.
// Theme colour names only, so the page follows the light and the dark theme.
import { ArrowLeft, FileSpreadsheet, ListChecks, Receipt, Route, Search, Warehouse } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { supplyApi } from '../supplyApi'
import type {
  MatchException, OspOrderRow, PoLineRow, SupplyExample, SupplyOverview, SupplyPathSummary, VendorHeld,
} from '../supplyTypes'
import { Link, useRouter } from '../router'
import { type SupplyTo, supplyPath } from './bomData'
import { CAPTION, LABEL, NOTE, SELECT, money, num } from './costShared'
import { CheckList, DemoPanel, DemoReplyState, PATHS, PolicyBadge, type ReplyStateOf, SyntheticNotice, pathName, when } from './demoParts'
import { type Column, Nothing, RowsTable, TILES, Tile, useReply } from './productionParts'
import { ChainHeader, CurrentState, LINK, LotLink, LotView, OspLink, StepsTimeline, useLot } from './SupplyLot'

export interface SupplyPageProps {
  path?: string
  status?: string
  q?: string
  lot?: string
  osp?: string
}

const FALLBACK_NOTE = 'The purchase orders, receipts, inspections, outside processing, vendor stock moves and invoices '
  + 'on this page are generated demo records. Suppliers and subcontractors are fictional.'
const count = (n: number | null | undefined) => num(n, 0)
const qty = (n: number | null | undefined) => num(n, 3)

// ------------------------------------------------------------------------------------------------ open one chain

function ChainFinder({ filters }: { filters: SupplyTo }) {
  const { navigate } = useRouter()
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')
  function open(event: FormEvent) {
    event.preventDefault()
    const value = text.trim().toUpperCase()
    if (/^OSP-\d{1,8}$/.test(value)) navigate(supplyPath({ ...filters, osp: value }))
    else if (/^LOT-[A-Z0-9][A-Z0-9._-]{0,39}$/.test(value)) navigate(supplyPath({ ...filters, lot: value }))
    else { setProblem('Type a supplier lot like LOT-RM0011-004, or an outside-processing order like OSP-00012.'); return }
    setProblem('')
    setText('')
  }
  return (
    <form aria-label="Open a lot or order" className="flex flex-wrap items-end gap-2" onSubmit={open}>
      <label className={cn(LABEL, 'w-[300px] max-[520px]:w-full')}>
        Supplier lot or outside-processing order
        <Input className="h-9" placeholder="LOT-RM0011-004 or OSP-00012" value={text} maxLength={48} onChange={(e) => setText(e.target.value)} />
      </label>
      <Button type="submit" variant="outline" size="sm"><Search aria-hidden="true" />Open</Button>
      {problem && <p className="m-0 w-full text-[12.5px] text-destructive" role="alert">{problem}</p>}
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ the overview

function Figure({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-[11.5px] text-muted-foreground">{label}</dt>
      <dd className="m-0 text-[14px] font-semibold text-heading tabular-nums">{value}</dd>
      {sub && <dd className="m-0 text-[11.5px] text-muted-foreground">{sub}</dd>}
    </div>
  )
}

function PathCard({ p, active, filters }: { p: SupplyPathSummary; active: boolean; filters: SupplyTo }) {
  const osp = p.osp
  return (
    <Card className={cn('flex min-w-0 flex-col gap-3 px-4 py-4', active && 'ring-2 ring-primary')} data-path-card={p.key}>
      <section aria-labelledby={`supply-path-${p.key}`} className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h3 id={`supply-path-${p.key}`} className="m-0 text-[15px] font-semibold text-heading">{pathName(p.key)}</h3>
          <span><PolicyBadge policy={p.path} /></span>
          <p className={cn(NOTE, 'm-0')}>{p.description}</p>
          <p className="m-0 text-[12px] text-muted-foreground">
            Suppliers: {p.suppliers.join(', ') || '-'}
            {p.subcontractor && <> · {p.subcontractor.vendor_name} ({p.subcontractor.service}, {count(p.subcontractor.turnaround_days_min)}-{count(p.subcontractor.turnaround_days_max)} days)</>}
          </p>
        </div>
        <dl className="m-0 grid grid-cols-2 gap-x-3 gap-y-2">
          <Figure label="Lots" value={count(p.lots)} sub={p.open_material_lines ? `${count(p.open_material_lines)} lines with no lot yet` : undefined} />
          <Figure label="Purchase orders" value={count(p.material_pos)} sub={`${count(p.material_po_lines)} material lines${p.service_po_lines ? `, ${count(p.service_po_lines)} service` : ''}`} />
          <Figure label="Receipts" value={count(p.receipts)} sub={p.returns ? `${count(p.returns)} returns from the vendor` : undefined} />
          <Figure label="Rejections" value={count(p.rejections.receipts)} sub={`${qty(p.rejections.qty)} pcs · ${num(p.rejections.pct_of_receipts, 2)} % of receipts`} />
          {osp.orders > 0 && (
            <>
              <Figure label="Outside processing sent" value={qty(osp.sent_qty)} sub={`${count(osp.orders)} orders`} />
              <Figure label="Returned" value={qty(osp.returned_qty)} sub={`${count(osp.returned)} orders back`} />
              <Figure label="Loss at vendor" value={qty(osp.loss_qty)} sub={osp.loss_pct == null ? undefined : `${num(osp.loss_pct, 3)} %`} />
              <Figure label="Held at vendor" value={qty(osp.held_qty)} sub={`${count(osp.open)} open orders`} />
            </>
          )}
          <Figure label="Invoices" value={count(p.invoices.material + p.invoices.service)}
            sub={`${count(p.invoices.material)} material, ${count(p.invoices.service)} service`} />
          <Figure label="Invoiced" value={money(p.invoices.amount_inr)}
            sub={p.invoices.explained_differences ? `${count(p.invoices.explained_differences)} explained differences` : undefined} />
        </dl>
        <div>
          <Link to={supplyPath({ ...filters, path: active ? '' : p.key })} aria-pressed={active} className={cn(LINK, 'text-[13px]')}>
            {active ? 'Show the orders of every path' : 'Show the orders of this path'}
          </Link>
        </div>
      </section>
    </Card>
  )
}

function VendorHeldTable({ rows }: { rows: VendorHeld[] }) {
  const columns: Column<VendorHeld>[] = [
    { head: 'Vendor', cell: (r) => <><span className="font-semibold text-heading">{r.vendor_id}</span><span className="block text-[11.5px] text-muted-foreground">{r.vendor_name}</span></> },
    { head: 'Item', cell: (r) => <>{r.item_code}<span className="block text-[11.5px] text-muted-foreground">{r.description}</span></> },
    { head: 'Held (moves)', num: true, cell: (r) => qty(r.held_from_moves) },
    { head: 'Held (open orders)', num: true, cell: (r) => qty(r.held_on_orders) },
    { head: 'Agree', cell: (r) => (r.agrees ? <Badge variant="success">Yes</Badge> : <Badge variant="destructive">No</Badge>) },
    {
      head: 'Open orders',
      cell: (r) => (
        <ul className="m-0 flex list-none flex-col gap-1 p-0">
          {r.open_orders.map((o) => (
            <li key={o.osp_no} className="flex flex-wrap items-center gap-1.5" data-open-order={o.osp_no}>
              <OspLink osp={o.osp_no} />
              <span className="tabular-nums">{qty(o.held_qty)}</span>
              <span className="text-muted-foreground">expected back {when(o.expected_return_at)}</span>
              {o.overdue && <Badge variant="destructive" data-overdue="">Overdue</Badge>}
            </li>
          ))}
        </ul>
      ),
    },
  ]
  return (
    <DemoPanel id="supply-vendor-held" icon={Warehouse} title="Vendor-held stock"
      note="Our material at a subcontractor now: from the stock moves and from the open outside-processing orders (the two must agree). It is not a lot yet.">
      {!rows.length ? <Nothing>No material is at a vendor now.</Nothing> : (
        <RowsTable label="Vendor-held stock" columns={columns} rows={rows} rowKey={(r) => `${r.vendor_id}-${r.item_code}`}
          rowProps={(r) => ({ 'data-held': `${r.vendor_id}-${r.item_code}` })} />
      )}
    </DemoPanel>
  )
}

function Invoices({ reply }: { reply: SupplyOverview }) {
  const inv = reply.invoices
  const ex = reply.match_exceptions
  const columns: Column<MatchException>[] = [
    { head: 'Invoice', cell: (r) => <><span className="font-semibold text-heading">{r.invoice_no}</span><span className="block text-[11.5px] text-muted-foreground">{r.vendor_invoice_ref}</span></> },
    { head: 'Kind', cell: (r) => r.invoice_kind },
    { head: 'Vendor', cell: (r) => r.vendor_id },
    { head: 'PO', cell: (r) => `${r.po_no}/${r.po_line_no}` },
    { head: 'Lot / order', cell: (r) => (r.osp_no ? <OspLink osp={r.osp_no} /> : <LotLink lot={r.lot_no} />) },
    { head: 'PO qty', num: true, cell: (r) => qty(r.po_qty) },
    { head: 'Received', num: true, cell: (r) => qty(r.received_qty) },
    { head: 'Accepted', num: true, cell: (r) => qty(r.accepted_qty) },
    { head: 'Billed', num: true, cell: (r) => qty(r.billed_qty) },
    { head: 'Amount', num: true, cell: (r) => money(r.amount_inr) },
    { head: 'Match', cell: (r) => <>{r.match_status}<span className="block text-[11.5px] text-muted-foreground">{r.match_note}</span></> },
  ]
  return (
    <DemoPanel id="supply-invoices" icon={Receipt} title="Invoices and three-way match"
      note="Three-way match: the purchase order, the goods receipt and the invoice. A difference must be explained (for example a rejection or a loss that was not billed).">
      {inv && (
        <ul className={TILES}>
          <Tile label="Invoices" value={count(inv.count)} sub={`${count(inv.material)} material · ${count(inv.service)} service`} />
          <Tile label="Amount" value={money(inv.amount_inr)} />
          <Tile label="Matched" value={count(inv.matched)} sub={`${count(inv.explained)} with an explained difference`} />
        </ul>
      )}
      <h3 className={cn(CAPTION, 'm-0')}>Differences ({count(ex.count)}{ex.shown < ex.count ? `, the first ${count(ex.shown)} shown` : ''})</h3>
      {!ex.rows.length ? <Nothing>Every invoice matches its order and receipt exactly.</Nothing> : (
        <RowsTable label="Three-way match differences" columns={columns} rows={ex.rows} rowKey={(r) => r.invoice_no} limit={8} />
      )}
      {!!inv?.by_vendor.length && (
        <>
          <h3 className={cn(CAPTION, 'm-0')}>Per vendor</h3>
          <RowsTable label="Invoices per vendor" rows={inv.by_vendor} rowKey={(r) => r.vendor_id} limit={8} columns={[
            { head: 'Vendor', cell: (r) => <>{r.vendor_id} <span className="text-muted-foreground">{r.vendor_name}</span></> },
            { head: 'Kind', cell: (r) => r.vendor_kind },
            { head: 'Invoices', num: true, cell: (r) => count(r.invoices) },
            { head: 'Amount', num: true, cell: (r) => money(r.amount_inr) },
          ]} />
        </>
      )}
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ the orders

function OrderFilters({ filters }: { filters: SupplyTo }) {
  const { navigate } = useRouter()
  const [text, setText] = useState(filters.q ?? '')
  useEffect(() => setText(filters.q ?? ''), [filters.q])
  const go = (change: SupplyTo) => navigate(supplyPath({ ...filters, ...change }), { replace: true })
  return (
    <form aria-label="Order filters" className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); go({ q: text.trim().toUpperCase() }) }}>
      <label className={cn(LABEL, 'w-[260px] max-[520px]:w-full')}>
        Path
        <select className={SELECT} value={filters.path ?? ''} onChange={(e) => go({ path: e.target.value })}>
          <option value="">Every path</option>
          {PATHS.map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        Status
        <select className={SELECT} value={filters.status ?? ''} onChange={(e) => go({ status: e.target.value })}>
          <option value="">Open and closed</option>
          <option value="open">Open</option>
          <option value="closed">Closed</option>
        </select>
      </label>
      <label className={cn(LABEL, 'w-[220px]')}>
        Search
        <Input type="search" className="h-9" placeholder="PO, item, lot, vendor" value={text} maxLength={40} onChange={(e) => setText(e.target.value)} />
      </label>
      <Button type="submit" variant="outline" size="sm"><Search aria-hidden="true" />Search</Button>
      {(filters.path || filters.status || filters.q) && (
        <Button type="button" variant="ghost" size="sm" onClick={() => navigate(supplyPath({}), { replace: true })}>Clear filters</Button>
      )}
    </form>
  )
}

function Orders({ filters }: { filters: SupplyTo }) {
  const key = `${filters.path}|${filters.status}|${filters.q}`
  const state = useReply(() => supplyApi.orders(filters), key, "The orders can't be read right now.")
  const poColumns: Column<PoLineRow>[] = [
    { head: 'PO', cell: (r) => <><span className="font-semibold text-heading">{r.po_no}/{r.line_no}</span><span className="block text-[11.5px] text-muted-foreground">{r.po_kind}</span></> },
    { head: 'Path', cell: (r) => <PolicyBadge policy={r.supply_policy} /> },
    { head: 'Vendor', cell: (r) => r.vendor_id },
    { head: 'Item', cell: (r) => <>{r.item_code}<span className="block text-[11.5px] text-muted-foreground">{r.description}</span></> },
    { head: 'Ordered', num: true, cell: (r) => `${qty(r.ordered_qty)} ${r.uom || ''}` },
    { head: 'Received', num: true, cell: (r) => qty(r.received_qty) },
    { head: 'Amount', num: true, cell: (r) => money(r.line_amount_inr) },
    { head: 'Dates', cell: (r) => `${r.order_date || '-'} due ${r.due_date || '-'}` },
    { head: 'Lot', cell: (r) => <LotLink lot={r.lot_no} /> },
    { head: 'OSP', cell: (r) => <OspLink osp={r.osp_no} /> },
    { head: 'Status', cell: (r) => <>{r.line_status}{r.osp_status && <span className="block text-[11.5px] text-muted-foreground">{r.osp_status}</span>}</> },
  ]
  const ospColumns: Column<OspOrderRow>[] = [
    { head: 'Order', cell: (r) => <OspLink osp={r.osp_no} /> },
    { head: 'Path', cell: (r) => pathName(r.path_key) },
    { head: 'Vendor', cell: (r) => r.vendor_id },
    { head: 'Item', cell: (r) => r.item_code },
    { head: 'Operation', cell: (r) => r.operation || '-' },
    { head: 'Sent', num: true, cell: (r) => qty(r.sent_qty) },
    { head: 'Returned', num: true, cell: (r) => qty(r.returned_qty) },
    { head: 'Loss', num: true, cell: (r) => qty(r.loss_qty) },
    { head: 'Held', num: true, cell: (r) => qty(r.held_qty) },
    { head: 'Status', cell: (r) => r.status },
    { head: 'Where now', cell: (r) => `${r.owner || '-'} @ ${r.current_location || '-'}` },
    { head: 'Lot', cell: (r) => <LotLink lot={r.lot_no} /> },
  ]
  return (
    <DemoPanel id="supply-orders" icon={FileSpreadsheet} title="Orders" note="Purchase order lines and outside-processing orders, newest first.">
      <OrderFilters filters={filters} />
      <DemoReplyState state={state} label="the orders" notReadyTitle="The supply records are not generated yet">
        {(r) => (
          <>
            <h3 className={cn(CAPTION, 'm-0')} data-po-count="">
              Purchase order lines: {count(r.po_lines.total)}{r.po_lines.truncated ? ` (the newest ${count(r.po_lines.shown)} shown)` : ''}
            </h3>
            {!r.po_lines.rows.length ? <Nothing>No purchase order line matches.</Nothing> : (
              <RowsTable label="Purchase order lines" columns={poColumns} rows={r.po_lines.rows} rowKey={(x) => `${x.po_no}-${x.line_no}`} limit={10} />
            )}
            <h3 className={cn(CAPTION, 'm-0')} data-osp-count="">
              Outside-processing orders: {count(r.osp_orders.total)}{r.osp_orders.truncated ? ` (the newest ${count(r.osp_orders.shown)} shown)` : ''}
            </h3>
            {!r.osp_orders.rows.length ? <Nothing>No outside-processing order matches.</Nothing> : (
              <RowsTable label="Outside-processing orders" columns={ospColumns} rows={r.osp_orders.rows} rowKey={(x) => x.osp_no} limit={10} />
            )}
          </>
        )}
      </DemoReplyState>
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ the examples

function ExampleCard({ example, open }: { example: SupplyExample; open?: boolean }) {
  const chain = example.chain
  const target = chain.lot?.lot_no ? supplyPath({ lot: chain.lot.lot_no }) : supplyPath({ osp: chain.request?.osp ?? '' })
  return (
    <li className="flex min-w-0 flex-col gap-3 rounded-xl border border-border bg-card px-4 py-3" data-example={`${open ? 'open-' : ''}${example.key}`}>
      <div className="flex flex-col gap-1">
        <h3 className="m-0 text-[14px] font-semibold text-heading">{pathName(example.key)}{open ? ' - still at the vendor' : ''}</h3>
        <p className={cn(NOTE, 'm-0')}>Example {example.why}.</p>
        <ChainHeader chain={chain} />
      </div>
      <CurrentState chain={chain} />
      <details open={!open}>
        <summary className="cursor-pointer text-[13px] font-medium text-heading">The {chain.steps.length} steps</summary>
        <div className="mt-2"><StepsTimeline steps={chain.steps} label={`Steps of ${pathName(example.key)}${open ? ' (open)' : ''}`} /></div>
      </details>
      <Link to={target} className={cn(LINK, 'text-[13px]')}>Open the whole chain with its checks and records</Link>
    </li>
  )
}

function Examples() {
  const state = useReply(() => supplyApi.examples(), 'examples', "The examples can't be read right now.")
  return (
    <DemoPanel id="supply-examples" icon={Route} title="Examples"
      note="One complete transaction per path, from the purchase order to the invoices - and orders whose material is still at the vendor.">
      <DemoReplyState state={state} label="the examples" notReadyTitle="The supply records are not generated yet">
        {(r) => (
          <>
            {!r.examples.length ? <Nothing>No complete transaction yet.</Nothing> : (
              <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0" aria-label="Complete transactions">
                {r.examples.map((x) => <ExampleCard key={x.key} example={x} />)}
              </ul>
            )}
            {!!r.open_examples.length && (
              <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 @min-[1100px]:grid-cols-2" aria-label="Open orders at a vendor">
                {r.open_examples.map((x) => <ExampleCard key={x.key} example={x} open />)}
              </ul>
            )}
          </>
        )}
      </DemoReplyState>
    </DemoPanel>
  )
}

// ------------------------------------------------------------------------------------------------ the page

function Overview({ state, filters }: { state: ReplyStateOf<SupplyOverview>; filters: SupplyTo }) {
  return (
    <DemoReplyState state={state} label="the supply overview" notReadyTitle="The supply records are not generated yet">
      {(r) => (
        <>
          {r.totals && (
            <ul className={TILES} aria-label="Totals">
              <Tile label="Supplier lots" value={count(r.totals.lots)} sub={r.as_of ? `as of ${r.as_of}` : undefined} />
              <Tile label="Purchase orders" value={count(r.totals.purchase_orders)} sub={`${count(r.totals.po_lines)} lines`} />
              <Tile label="Outside-processing orders" value={count(r.totals.osp_orders)} sub={`${count(r.totals.open_osp_orders)} open`} />
              <Tile label="Invoices" value={count(r.totals.invoices)} sub={money(r.totals.invoice_amount_inr)} />
            </ul>
          )}
          {!r.lots_table && <p className={NOTE}>The supplier lots table is not generated yet, so the lot checks are not made.</p>}
          <section aria-label="Supply paths" className="grid min-w-0 grid-cols-1 gap-3 @min-[1100px]:grid-cols-3">
            {r.paths.map((p) => <PathCard key={p.key} p={p} active={filters.path === p.key} filters={filters} />)}
          </section>
          <VendorHeldTable rows={r.vendor_held} />
          <DemoPanel id="supply-checks" icon={ListChecks} title="Reconciliation checks" note="Do the records add up across purchase orders, receipts, moves, outside processing and invoices?">
            <CheckList label="Supply checks" checks={r.checks} />
          </DemoPanel>
          <Invoices reply={r} />
        </>
      )}
    </DemoReplyState>
  )
}

/** One chain (?lot= or ?osp=): read only while it is open; its note goes up to the page's notice. */
function ChainSection({ lot, osp, onNote }: { lot: string; osp: string; onNote: (note: string) => void }) {
  const chain = useLot(lot, osp)
  const note = (chain.value ?? chain.last)?.note
  useEffect(() => { if (note) onNote(note) }, [note, onNote])
  return <LotView state={chain} />
}

export default function SupplyPage({ path = '', status = '', q = '', lot = '', osp = '' }: SupplyPageProps) {
  const filters: SupplyTo = { path, status, q }
  const chainOpen = !!(lot || osp)
  const overview = useReply(() => supplyApi.overview(), 'overview', "The supply records can't be read right now.")
  const [chainNote, setChainNote] = useState('')
  const note = (chainOpen && chainNote) || (overview.value ?? overview.last)?.note
  return (
    <section aria-label="Supply" className="ui-scope @container flex min-w-0 flex-col gap-4" data-supply-page={chainOpen ? 'chain' : 'overview'}>
      <SyntheticNotice note={note} fallback={FALLBACK_NOTE} />
      <Card className="flex min-w-0 flex-col gap-3 px-5 py-4 max-[760px]:px-3.5">
        <ChainFinder filters={filters} />
        {chainOpen && (
          <Link to={supplyPath(filters)} className={cn(LINK, 'inline-flex w-fit items-center gap-1 text-[13px]')}>
            <ArrowLeft aria-hidden="true" className="size-3.5" />Back to the supply overview
          </Link>
        )}
      </Card>
      {chainOpen ? <ChainSection lot={lot} osp={osp} onNote={setChainNote} /> : (
        <>
          <Overview state={overview} filters={filters} />
          <Orders filters={filters} />
          <Examples />
        </>
      )}
    </section>
  )
}
