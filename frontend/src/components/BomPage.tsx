// 15-Dec: the Bill of materials page (/bom, every user) - the SYNTHETIC BOM demo of one finished product, read-only,
// no AI call (bomApi.ts). From top to bottom:
//   the "Simulated / synthetic demo data" notice with the reply's note;
//   the product picker (search by code, description or family; a family button searches that family), the date and
//     the quantity the BOM is worked out for - or a finished-product order number (its product, planned qty and order
//     date are used). They go into the address (?product= &date= &qty= or ?order=), so Back / Forward and a shared
//     link work; the server checks them (a 400 says what is wrong);
//   THE THREE COUNTS, apart: BOM structures (headers by level, approved / proposed), the six stage views (each a link
//     to its section, with has data and its rows) and the instances (production orders, frozen lines, serials,
//     as-built lines), with their definitions;
//   the sections (BomSections.tsx): Design BOM, Manufacturing BOM, EBOM -> MBOM map, Raw-material requirements,
//     Sourcing requirements, Production-order BOM, As-built BOM, Revisions & engineering changes, Checks, Explosion.
// Theme colour names only, so the page follows the light and the dark theme.
import { BookOpen, Boxes, ClipboardList, Search } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { bomApi } from '../bomApi'
import type { BomCounts, BomProducts, BomReply } from '../bomTypes'
import { Link, useRouter } from '../router'
import { bomPath } from './bomData'
import {
  AsBuilt, BomMap, Checks, DesignBom, Explosion, LINK, ManufacturingBom, OrderBom, RawMaterials, Revisions, SECTION, Sourcing,
} from './BomSections'
import { CAPTION, LABEL, NOTE, WARN_BOX, num } from './costShared'
import { DemoReplyState, SyntheticNotice, goToSection } from './demoParts'
import { useReply } from './productionParts'

export interface BomPageProps {
  product?: string
  date?: string
  qty?: string
  order?: string
}

const FALLBACK_NOTE = 'The bill of materials on this page is generated demo data: items, BOMs, revisions, engineering '
  + 'changes, suppliers, lead times and quantities are project assumptions, not the engineering data of any real company.'
const count = (n: number | null | undefined) => num(n, 0)
const PRODUCT_STEP = 8

// ------------------------------------------------------------------------------------------------ picking a product

function ProductPicker({ current, settings, onNote }:
  { current: string; settings: { date: string; qty: string }; onNote: (note: string) => void }) {
  const [text, setText] = useState('')
  const [search, setSearch] = useState('')
  const [reply, setReply] = useState<BomProducts | null>(null)
  const [error, setError] = useState('')
  const [shown, setShown] = useState(PRODUCT_STEP)

  // the list follows the box a moment after the typing stops
  useEffect(() => {
    const wait = window.setTimeout(() => setSearch(text.trim()), 250)
    return () => window.clearTimeout(wait)
  }, [text])
  useEffect(() => {
    let gone = false
    setError('')
    bomApi.products(search)
      .then((r) => {
        if (gone) return
        setReply(r)
        setShown(PRODUCT_STEP)
        if (r.note) onNote(r.note)
      })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "The products can't be read right now.")) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- onNote only passes the note up
  }, [search])

  const products = reply?.products ?? []
  const families = reply?.families ?? []
  const pressed = (name: string) => search.toLowerCase() === name.toLowerCase()
  return (
    <section aria-labelledby="bom-picker-title" className="flex min-w-0 flex-col gap-3">
      <h2 id="bom-picker-title" className={cn(CAPTION, 'm-0')}>Product</h2>
      <form role="search" aria-label="Find a product" className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); setSearch(text.trim()) }}>
        <Input type="search" aria-label="Search products" placeholder="Code, name or family (e.g. FG00849, trochoid)"
          className="h-9 w-[320px] max-[520px]:w-full" value={text} maxLength={40} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" variant="outline" size="sm"><Search aria-hidden="true" />Search</Button>
      </form>
      {!!families.length && (
        <div role="group" aria-label="Families" className="flex flex-wrap gap-1.5">
          <Button type="button" size="xs" variant={search ? 'ghost' : 'secondary'} aria-pressed={!search} onClick={() => { setText(''); setSearch('') }}>
            All families
          </Button>
          {families.map((f) => (
            <Button key={f.family_code} type="button" size="xs" variant={pressed(f.family_name) ? 'secondary' : 'ghost'} aria-pressed={pressed(f.family_name)}
              data-family={f.family_code} onClick={() => { setText(f.family_name); setSearch(f.family_name) }}>
              {f.family_name} <span className="text-muted-foreground tabular-nums">{count(f.products)}</span>
            </Button>
          ))}
        </div>
      )}
      {error && <p className="m-0 text-[13px] text-destructive" role="alert">{error}</p>}
      {reply && !reply.ready && <p className={NOTE}>{reply.not_ready?.text || 'The BOM demo is not generated yet.'}</p>}
      {reply?.ready && (
        <>
          <p className={cn(NOTE, 'm-0')} data-product-count="">
            {reply.truncated
              ? `Showing the first ${count(reply.shown)} of ${count(reply.total)} products - type to narrow the list.`
              : `${count(reply.total)} product${reply.total === 1 ? '' : 's'}${reply.q ? ` match "${reply.q}"` : ''}.`}
          </p>
          {!products.length ? <p className={NOTE}>No product matches.</p> : (
            <ul className="m-0 grid list-none grid-cols-1 gap-1.5 p-0 @min-[760px]:grid-cols-2" aria-label="Products">
              {products.slice(0, shown).map((p) => {
                const on = p.product_code === current
                return (
                  <li key={p.product_code} data-product={p.product_code}>
                    <Link to={bomPath({ product: p.product_code, date: settings.date, qty: settings.qty })} aria-current={on ? 'true' : undefined}
                      className={cn('flex min-w-0 flex-col gap-0.5 rounded-lg border px-3 py-2 text-[13px] no-underline transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring',
                        on ? 'border-primary bg-primary-soft' : 'border-border bg-card')}>
                      <span className="flex flex-wrap items-center gap-1.5">
                        <span className="font-semibold text-heading">{p.product_code}</span>
                        <span className="text-muted-foreground">{p.family_name}</span>
                        {p.released_revision && <Badge variant="outline">Rev {p.released_revision}</Badge>}
                        {p.has_proposed && <Badge variant="warning">Change waiting for approval</Badge>}
                      </span>
                      <span className="min-w-0 truncate text-foreground">{p.description}</span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
          {products.length > PRODUCT_STEP && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12.5px] text-muted-foreground tabular-nums">Showing {Math.min(shown, products.length)} of {products.length}</span>
              {shown < products.length && (
                <Button type="button" variant="outline" size="xs" onClick={() => setShown((n) => n + 20)}>Show more</Button>
              )}
              {shown > PRODUCT_STEP && <Button type="button" variant="ghost" size="xs" onClick={() => setShown(PRODUCT_STEP)}>Show fewer</Button>}
            </div>
          )}
        </>
      )}
    </section>
  )
}

/** The date, the quantity - or an order number - the BOM is worked out for. Applied with "Show". */
function Settings({ product, date, qty, order }: Required<BomPageProps>) {
  const { navigate } = useRouter()
  const [form, setForm] = useState({ date, qty, order })
  useEffect(() => setForm({ date, qty, order }), [date, qty, order])
  const byOrder = !!form.order.trim()
  function apply(event: FormEvent) {
    event.preventDefault()
    const o = form.order.trim().toUpperCase()
    navigate(bomPath(o ? { product, order: o } : { product, date: form.date, qty: form.qty.trim() }), { replace: true })
  }
  return (
    <form aria-label="BOM settings" className="flex flex-wrap items-end gap-3" onSubmit={apply}>
      <label className={cn(LABEL, 'w-[170px]')}>
        Date
        <Input type="date" className="h-9" value={form.date} disabled={byOrder} onChange={(e) => setForm({ ...form, date: e.target.value })} />
      </label>
      <label className={cn(LABEL, 'w-[130px]')}>
        Quantity
        <Input type="number" inputMode="decimal" min="0" step="any" className="h-9" placeholder="1" value={form.qty} disabled={byOrder}
          onChange={(e) => setForm({ ...form, qty: e.target.value })} />
      </label>
      <span className="pb-2 text-[12.5px] text-muted-foreground">or</span>
      <label className={cn(LABEL, 'w-[180px]')}>
        Order number
        <Input className="h-9" placeholder="PO-TP-0001" value={form.order} maxLength={30} onChange={(e) => setForm({ ...form, order: e.target.value })} />
      </label>
      <Button type="submit" size="sm">Show</Button>
      {order && (
        <Button type="button" variant="ghost" size="sm" onClick={() => navigate(bomPath({ product }), { replace: true })}>Clear order</Button>
      )}
      {byOrder && <p className={cn(NOTE, 'm-0 w-full')}>An order uses its own product, planned quantity and order date.</p>}
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ the three counts

function CountCard({ id, step, title, big, children }:
  { id: string; step: number; title: string; big: string; children: ReactNode }) {
  return (
    <Card className="flex min-w-0 flex-col gap-3 px-4 py-4" data-count={id}>
      <section aria-labelledby={`bom-count-${id}`} className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-col gap-0.5">
          <h2 id={`bom-count-${id}`} className={cn(CAPTION, 'm-0')}>{step}. {title}</h2>
          <span className="text-[24px] leading-tight font-semibold text-heading tabular-nums" data-count-total="">{big}</span>
        </div>
        {children}
      </section>
    </Card>
  )
}

function ThreeCounts({ counts, definitions }: { counts: BomCounts; definitions: Record<string, string> }) {
  const s = counts.bom_structures
  const inst = counts.instances
  const statuses = Object.entries(inst.serials_by_status)
  return (
    <div className="grid min-w-0 grid-cols-1 gap-3 @min-[1100px]:grid-cols-3" data-three-counts="">
      <CountCard id="bom_structures" step={1} title="BOM structures" big={count(s.total)}>
        <p className="m-0 text-[13px] text-foreground">
          {count(s.ebom)} design (EBOM) · {count(s.mbom)} manufacturing (MBOM)
          <span className="block">
            <span className="text-success">{count(s.approved)} approved</span> · <span className={s.proposed ? 'text-warning' : ''}>{count(s.proposed)} proposed</span>
          </span>
        </p>
        <table aria-label="BOM structures by level" className="w-full border-collapse text-[12px]">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 font-medium">Level</th>
              <th className="py-1 text-right font-medium">Items</th>
              <th className="py-1 text-right font-medium">EBOM</th>
              <th className="py-1 text-right font-medium">MBOM</th>
              <th className="py-1 text-right font-medium">Approved</th>
              <th className="py-1 text-right font-medium">Proposed</th>
            </tr>
          </thead>
          <tbody>
            {s.by_level.map((l) => (
              <tr key={l.level} className="border-t border-border" data-level={l.level}>
                <td className="py-1">{l.label}</td>
                <td className="py-1 text-right tabular-nums">{count(l.items)}</td>
                <td className="py-1 text-right tabular-nums">{count(l.ebom)}</td>
                <td className="py-1 text-right tabular-nums">{count(l.mbom)}</td>
                <td className="py-1 text-right tabular-nums">{count(l.approved)}</td>
                <td className="py-1 text-right tabular-nums">{count(l.proposed)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className={cn(NOTE, 'm-0')}>{s.note}</p>
      </CountCard>

      <CountCard id="stage_views" step={2} title="Stage views" big={`${counts.stage_views.filter((v) => v.has_data).length} of ${counts.stage_views.length} with data`}>
        <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Stage views">
          {counts.stage_views.map((v) => (
            <li key={v.key} data-stage-view={v.key} data-has-data={v.has_data ? 'yes' : 'no'}>
              <a href={`#${SECTION(v.key)}`} title={v.note}
                onClick={(e) => { e.preventDefault(); goToSection(SECTION(v.key)) }}
                className="flex min-w-0 items-center gap-2 rounded-md px-1.5 py-1 text-[13px] no-underline hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
                <span className="min-w-0 flex-1 font-medium text-primary">{v.name}</span>
                <Badge variant={v.kind === 'Recorded' ? 'secondary' : v.kind === 'Calculated' ? 'info' : 'outline'}>{v.kind}</Badge>
                <span className={cn('w-[86px] text-right text-[12px] tabular-nums', v.has_data ? 'text-foreground' : 'text-muted-foreground')}>
                  {v.has_data ? `${count(v.rows)} rows` : 'No data'}
                </span>
              </a>
            </li>
          ))}
        </ul>
        <p className={cn(NOTE, 'm-0')}>{definitions.stage_views || 'Defined = stored BOM data; Calculated = worked out from the MBOM; Recorded = production records.'}</p>
      </CountCard>

      <CountCard id="instances" step={3} title="Instances" big={`${count(inst.production_orders)} orders`}>
        <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-[13px]">
          <dt className="text-muted-foreground">Production orders</dt>
          <dd className="m-0 text-right tabular-nums" data-instance="production_orders">{count(inst.production_orders)}</dd>
          <dt className="text-muted-foreground">Frozen requirement lines</dt>
          <dd className="m-0 text-right tabular-nums" data-instance="requirement_lines">{count(inst.requirement_lines)}</dd>
          <dt className="text-muted-foreground">Serials</dt>
          <dd className="m-0 text-right tabular-nums" data-instance="serials">{count(inst.serials)}</dd>
          <dt className="text-muted-foreground">As-built lines</dt>
          <dd className="m-0 text-right tabular-nums" data-instance="as_built_lines">{count(inst.as_built_lines)}</dd>
        </dl>
        <p className="m-0 text-[12px] text-muted-foreground">
          {count(inst.orders_by_level.finished)} finished · {count(inst.orders_by_level.subassembly)} subassembly · {count(inst.orders_by_level.machined)} machined orders
          {inst.first_order_date && ` · ${inst.first_order_date}${inst.last_order_date && inst.last_order_date !== inst.first_order_date ? ` to ${inst.last_order_date}` : ''}`}
          {!!statuses.length && <span className="block">Serials: {statuses.map(([st, n]) => `${count(n)} ${st}`).join(' · ')}</span>}
        </p>
        {!!inst.missing_tables.length && <p className={cn(NOTE, 'm-0')}>Not generated yet: {inst.missing_tables.join(', ')}</p>}
        <p className={cn(NOTE, 'm-0')}>{inst.note}</p>
      </CountCard>
    </div>
  )
}

function Definitions({ definitions }: { definitions: Record<string, string> }) {
  const entries = Object.entries(definitions)
  if (!entries.length) return null
  return (
    <details className="rounded-xl border border-border bg-card px-4 py-3 text-[13px]" data-definitions="">
      <summary className="flex cursor-pointer items-center gap-2 font-medium text-heading">
        <BookOpen aria-hidden="true" className="size-4 text-primary" />How the numbers are worked out
      </summary>
      <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0 text-muted-foreground">
        {entries.map(([key, text]) => <li key={key}>{text}</li>)}
      </ul>
    </details>
  )
}

// ------------------------------------------------------------------------------------------------ one product

function BomView({ reply }: { reply: BomReply }) {
  const p = reply.product
  const r = reply.request
  return (
    <>
      <Card className="flex min-w-0 flex-col gap-1 px-5 py-4 max-[760px]:px-3.5" data-bom-product={p?.product_code}>
        <div className="flex flex-wrap items-center gap-2">
          <Boxes aria-hidden="true" className="size-5 text-primary" />
          <h2 className="m-0 text-[17px] font-semibold text-heading">{p?.product_code} · {p?.description}</h2>
        </div>
        <p className="m-0 text-[13px] text-muted-foreground">
          {p?.family_name} family · quantity {num(r?.qty, 4)} on {r?.date || '-'}
          {r?.order && <> · order <Link to={`/production?tab=orders&order=${encodeURIComponent(r.order)}`} className={LINK}>{r.order}</Link></>}
          {reply.mbom?.bom_id && <> · manufacturing BOM {reply.mbom.bom_id} (rev {reply.mbom.revision})</>}
          {reply.ebom?.bom_id && <> · design BOM {reply.ebom.bom_id} (rev {reply.ebom.revision})</>}
        </p>
      </Card>
      {!!reply.issues.length && (
        <div className={WARN_BOX} role="alert" data-bom-issues="">
          <ClipboardList aria-hidden="true" className="mt-px size-4 flex-none text-warning" />
          <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
            {reply.issues.map((i, n) => <li key={`${i.code}-${n}`}>{i.text}</li>)}
          </ul>
        </div>
      )}
      {reply.counts && <ThreeCounts counts={reply.counts} definitions={reply.definitions} />}
      <Definitions definitions={reply.definitions} />
      <DesignBom reply={reply} />
      <ManufacturingBom reply={reply} />
      <BomMap rows={reply.map} />
      <RawMaterials reply={reply} />
      <Sourcing reply={reply} />
      <OrderBom reply={reply} />
      <AsBuilt reply={reply} />
      <Revisions reply={reply} />
      <Checks reply={reply} />
      <Explosion reply={reply} />
    </>
  )
}

export default function BomPage({ product = '', date = '', qty = '', order = '' }: BomPageProps) {
  const [listNote, setListNote] = useState('')
  const chosen = !!(product || order)
  const key = order ? `order:${order}` : `product:${product}|${date}|${qty}`
  const state = useReply(() => (chosen ? bomApi.bom({ product, date, qty, order }) : Promise.resolve(null as unknown as BomReply)), key,
    "The bill of materials can't be read right now.")
  const reply = chosen ? (state.value ?? state.last) : null
  return (
    <section aria-label="Bill of materials" className="ui-scope @container flex min-w-0 flex-col gap-4" data-bom-page="">
      <SyntheticNotice note={reply?.note || listNote} fallback={FALLBACK_NOTE} />
      <Card className="flex min-w-0 flex-col gap-4 px-5 py-4.5 max-[760px]:px-3.5">
        <ProductPicker current={reply?.product?.product_code || product} settings={{ date, qty }} onNote={setListNote} />
        <Settings product={product || reply?.product?.product_code || ''} date={date} qty={qty} order={order} />
      </Card>
      {chosen ? (
        <DemoReplyState state={state} label="the bill of materials" notReadyTitle="The BOM demo is not generated yet">
          {(r) => <BomView reply={r} />}
        </DemoReplyState>
      ) : (
        <Card className="px-5 py-5 text-[13px] text-muted-foreground" data-bom-choose="">
          Choose a product above (or type an order number) to see its bill of materials: the three counts, the design and
          manufacturing BOM, the requirements, the revisions and the checks.
        </Card>
      )}
    </section>
  )
}
