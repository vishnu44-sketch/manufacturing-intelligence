// 22-Dec (owner's request items 2, 4, 5): the customer ML popups of the Product Lifecycle page, opened from the ML
// blocks of a stage popup (lifecycle_v2.ML_AT) - a second dialog on top of the stage popup, on the same page:
//   segments  Customers by segment: the 5 groups (click one) -> its customers (click one) -> the customer;
//   buyers    Who will buy what next: the ML demand forecast vs history, likely buyers, the customer x product matrix,
//             each customer-product pair's repeat interval (a rule, labelled Predicted with its method);
//   basket    Buy-together offers: the cross-sell rules (lift, support / confidence, a network) -> the customers who
//             bought A but not B -> the customer and the products to offer.
// Drills: DOWN = a bar / bubble / matrix row / arrow or a list row; UP = a crumb or Back; ACROSS = another segment /
// product / rule and the same customer in the other two popups (the tabs); THROUGH = Knowledge graph / Assistant /
// ML Dashboard only (safeThrough). KPI tiles + charts first, one line of method; every KPI / chart has its badge.
// Key presses stay inside this dialog (the stage popup's Left / Right arrows do not switch the stage under it).
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { ArrowLeft, ChevronRight, ExternalLink, Network, ShoppingBasket, Sparkles, TrendingUp, Users, X } from 'lucide-react'
import { type KeyboardEvent, type ReactNode, Suspense, lazy, useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { customerMlApi } from '../customerMlApi'
import type { CustomerMlChart, CustomerMlModel, CustomerMlParams, CustomerMlReply } from '../customerMlTypes'
import type { LifecycleBasis, LifecycleMl } from '../lifecycleTypes'
import { Link } from '../router'
import { BasisBadge, CAPTION, KpiTile, NOTE, chartBases } from './LifecycleParts'
import { type LifecycleScope, dayOf, kpiText, plainText, safeThrough } from './lifecycleData'
import { DetailsProvider, PopupDetailsToggle, useDetails } from './lifecycleDetails'

const CustomerMlChartBox = lazy(() => import('../charts/CustomerMlChart'))

type Labels = Partial<Record<LifecycleBasis, string>>

/** The popups and the ML block each one opens from. */
export const CUSTOMER_ML: { model: CustomerMlModel; ml: string; label: string; hint: string; icon: ReactNode }[] = [
  { model: 'segments', ml: 'segments', label: 'Customers by segment', hint: 'The customers in every segment, their sales and buying pattern',
    icon: <Users aria-hidden="true" className="size-3.5" /> },
  { model: 'buyers', ml: 'demand_forecast', label: 'Who will buy what next', hint: 'Likely buyers and the machines they are likely to buy in the coming months',
    icon: <TrendingUp aria-hidden="true" className="size-3.5" /> },
  { model: 'basket', ml: 'cross_sell', label: 'Buy-together offers', hint: 'Products bought together and the customers to offer the second one',
    icon: <ShoppingBasket aria-hidden="true" className="size-3.5" /> },
]
export const MODEL_TITLE: Record<CustomerMlModel, string> = {
  segments: 'Customers by segment', buyers: 'Who will buy what next', basket: 'Buy-together offers',
}

// ------------------------------------------------------------------------------------------------ the launcher

/** The buttons under a stage's ML blocks (and a segment chip per segment value): each opens its popup. */
export function CustomerMlLaunch({ ml, scope, labels }: { ml: LifecycleMl[]; scope: LifecycleScope; labels?: Labels }) {
  const [open, setOpen] = useState<{ model: CustomerMlModel; params: CustomerMlParams } | null>(null)
  const keys = new Set(ml.map((m) => m.key))
  const shown = CUSTOMER_ML.filter((c) => keys.has(c.ml))
  if (!shown.length) return null
  const segments = ml.find((m) => m.key === 'segments')
  return (
    <div className="flex min-w-0 flex-col gap-1.5 rounded-lg border border-dashed border-info/40 px-3 py-2" data-customer-ml-launch="">
      <span className="flex items-center gap-1.5"><Sparkles aria-hidden="true" className="size-3.5 text-info" /><span className={CAPTION}>Explore the customers</span></span>
      <div className="flex min-w-0 flex-wrap gap-1.5">
        {shown.map((c) => (
          <Button key={c.model} type="button" variant="outline" size="xs" title={c.hint} aria-description={c.hint}
            data-open-customer-ml={c.model} onClick={() => setOpen({ model: c.model, params: {} })}>
            {c.icon}{c.label}
          </Button>
        ))}
      </div>
      {segments && !!segments.values?.length && (
        <div className="flex min-w-0 flex-wrap items-center gap-1" data-segment-chips="">
          <span className="text-[11px] text-muted-foreground">Segments:</span>
          {segments.values.map((v) => (
            <button key={v.key} type="button" data-open-segment={v.label}
              className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5 text-[11.5px] transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring"
              title={`The customers in '${v.label}'`} onClick={() => setOpen({ model: 'segments', params: { segment: v.label } })}>
              {v.label}<b className="font-semibold text-heading">{kpiText(v)}</b><ChevronRight aria-hidden="true" className="size-3" />
            </button>
          ))}
        </div>
      )}
      {open && <CustomerMlPopup model={open.model} start={open.params} scope={scope} labels={labels} onClose={() => setOpen(null)} />}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the parts

function ChartCard({ chart, labels, onPick }: { chart: CustomerMlChart; labels?: Labels; onPick: (p: CustomerMlParams) => void }) {
  const series = chart.type === 'bars' || chart.type === 'trend' ? chart.series : []
  const { shown } = useDetails()
  const tall = chart.type === 'heatmap' || chart.type === 'network'
  return (
    <section className="flex min-w-0 flex-col gap-1 rounded-lg border border-border px-3 py-2" aria-label={chart.title} data-chart-card={chart.key}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <h3 className="m-0 min-w-0 text-[12.5px] leading-snug font-semibold text-heading">{plainText(chart.title)}</h3>
        {chartBases(chart.basis, series).map((b) => <BasisBadge key={b} basis={b} labels={labels} />)}
      </span>
      <Suspense fallback={<Skeleton className="h-[220px] w-full rounded-lg" />}>
        <CustomerMlChartBox chart={chart} height={tall ? 280 : 220} onPick={onPick} />
      </Suspense>
      {shown && chart.note && <p className={cn(NOTE, 'm-0')} data-chart-note="">{plainText(chart.note)}</p>}
    </section>
  )
}

const ROW = 'flex w-full min-w-0 items-center gap-2 rounded-lg border border-border px-2.5 py-1.5 text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring'

// ------------------------------------------------------------------------------------------------ the popup

export interface CustomerMlPopupProps {
  model: CustomerMlModel
  scope: LifecycleScope
  start?: CustomerMlParams
  labels?: Labels
  onClose: () => void
}

export function CustomerMlPopup({ model: first, scope, start, labels, onClose }: CustomerMlPopupProps) {
  const [at, setAt] = useState<{ model: CustomerMlModel; params: CustomerMlParams }>({ model: first, params: start ?? {} })
  const [back, setBack] = useState<{ model: CustomerMlModel; params: CustomerMlParams }[]>([])
  const [reply, setReply] = useState<CustomerMlReply | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const closeButton = useRef<HTMLButtonElement>(null)
  const detailsState = useDetails() // 22-Dec: the sentences only with "Show details" (shared with the page's popups)
  const details = detailsState.shown
  const key = JSON.stringify([at, scope, tries])

  useEffect(() => {
    let gone = false
    setReply(null)
    setError('')
    customerMlApi.view(at.model, scope, at.params)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, 'This view cannot be read right now.')) })
    return () => { gone = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key holds the model, the params, the scope and the retries
  }, [key])

  function go(model: CustomerMlModel, params: CustomerMlParams) {
    setBack((b) => [...b, at])
    setAt({ model, params })
  }
  const drill = (params: CustomerMlParams) => go(at.model, params)
  function goBack() {
    const prev = back[back.length - 1]
    if (!prev) return
    setBack(back.slice(0, -1))
    setAt(prev)
  }
  function onKeys(event: KeyboardEvent<HTMLDivElement>) {
    event.stopPropagation() // the stage popup underneath must not switch its stage on Left / Right
  }

  const view = reply?.view ?? null
  const ready = !!reply && reply.ready !== false && !!view
  const shownLabels = reply?.basis_labels ?? labels
  const across = (reply?.across ?? []).filter((a) => !a.model || a.model === at.model)
  const toModels = (reply?.across ?? []).filter((a) => a.model && a.model !== at.model)
  const through = (reply?.through ?? []).map((l) => ({ ...l, href: safeThrough(l.href) })).filter((l) => l.href)

  return (
    <DetailsProvider value={detailsState}>
    <AlertDialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[90] bg-overlay" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-customer-ml={at.model}
          onOpenAutoFocus={(e) => { e.preventDefault(); closeButton.current?.focus() }}
          onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
          onKeyDown={onKeys}
          className="ui-scope fixed inset-0 z-[91] flex items-center justify-center p-2 sm:p-4">
          <div className="relative grid h-[min(820px,100%)] w-[min(1280px,100%)] grid-rows-[auto_minmax(0,1fr)] overflow-hidden rounded-2xl border border-border bg-card text-card-foreground shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)]">
            <header className="flex min-w-0 flex-col gap-1.5 border-b border-border px-4 py-2.5">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <Button type="button" variant="ghost" size="xs" disabled={!back.length} onClick={goBack} aria-label="Back" data-customer-ml-back="">
                  <ArrowLeft aria-hidden="true" />Back
                </Button>
                <AlertDialogPrimitive.Title className="m-0 min-w-0 flex-1 truncate text-[16px] leading-tight font-semibold text-heading">
                  {MODEL_TITLE[at.model]}{view && view.level !== 'overview' ? ` · ${view.title}` : ''}
                </AlertDialogPrimitive.Title>
                <div role="tablist" aria-label="Customer views" className="flex flex-wrap gap-1">
                  {CUSTOMER_ML.map((c) => {
                    const same = toModels.find((a) => a.model === c.model)
                    return (
                      <button key={c.model} type="button" role="tab" aria-selected={c.model === at.model} title={c.hint}
                        data-customer-ml-tab={c.model}
                        onClick={() => { if (c.model !== at.model) go(c.model, same ? same.params : {}) }}
                        className={cn('inline-flex h-7 items-center gap-1 rounded-md px-2 text-[12px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-ring',
                          c.model === at.model ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:bg-accent hover:text-foreground')}>
                        {c.icon}{c.label}{same && reply?.customer ? ` (${reply.customer.code})` : ''}
                      </button>
                    )
                  })}
                </div>
                <PopupDetailsToggle />
                <AlertDialogPrimitive.Cancel asChild>
                  <button ref={closeButton} type="button" aria-label="Close" title="Close (Esc)"
                    className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                    <X aria-hidden="true" className="size-4" />
                  </button>
                </AlertDialogPrimitive.Cancel>
              </div>
              {view && (
                <nav aria-label="Drill path" className="min-w-0">
                  <ol className="m-0 flex min-w-0 list-none flex-wrap items-center gap-1 p-0 text-[11.5px] text-muted-foreground" data-customer-ml-crumbs="">
                    {view.crumbs.map((c, i) => (
                      <li key={`${i}-${c.label}`} className="flex items-center gap-1">
                        {i > 0 && <ChevronRight aria-hidden="true" className="size-3" />}
                        {i === view.crumbs.length - 1
                          ? <span aria-current="location" className="font-semibold text-foreground">{c.label}</span>
                          : <button type="button" className="rounded hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                            title={`Zoom out to ${c.label}`} data-crumb="" onClick={() => drill(c.params)}>{c.label}</button>}
                      </li>
                    ))}
                    {reply?.as_of && <li className="ml-1">· Data to {dayOf(reply.as_of)}</li>}
                  </ol>
                </nav>
              )}
            </header>

            {error ? (
              <div className="flex flex-col items-start gap-2 p-5 text-[13px] text-destructive" role="alert" data-customer-ml-error="">
                {error}
                <Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>
              </div>
            ) : !ready ? (
              <div className="flex flex-col gap-3 p-4">
                <span className="sr-only" role="status">Loading…</span>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-hidden="true">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16 rounded-lg" />)}</div>
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2" aria-hidden="true"><Skeleton className="h-60 rounded-lg" /><Skeleton className="h-60 rounded-lg" /></div>
              </div>
            ) : (
              <div className="grid min-h-0 grid-cols-1 gap-4 overflow-y-auto p-4 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]" data-customer-ml-body={view!.level}>
                <div className="flex min-w-0 flex-col gap-3">
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5" role="group" aria-label="Key figures">
                    {reply!.kpis.slice(0, 5).map((k) => <KpiTile key={k.key} kpi={k} labels={shownLabels} />)}
                  </div>
                  {details && reply!.run && (
                    <p className={cn(NOTE, 'm-0 flex flex-wrap items-center gap-1.5')} data-customer-ml-method="">
                      <BasisBadge basis="predicted" labels={shownLabels} />
                      <span className="min-w-0">How: {plainText(reply!.run.method)}</span>
                      {reply!.run.run_at && <span>· Model run {dayOf(reply!.run.run_at)}</span>}
                      {reply!.run.validation && <span>· {plainText(reply!.run.validation)}</span>}
                    </p>
                  )}
                  {details && [...(reply!.missing ?? []), ...(reply!.notes ?? [])].map((m) => (
                    <p key={m} className={cn(NOTE, 'm-0')} data-customer-ml-note="">{plainText(m)}</p>
                  ))}
                  <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                    {reply!.charts.map((c) => <ChartCard key={c.key} chart={c} labels={shownLabels} onPick={drill} />)}
                  </div>
                  {!reply!.charts.length && (
                    <div className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-[13px] text-muted-foreground" data-customer-ml-empty="">
                      Data unavailable - {plainText((reply!.missing ?? [])[0]) || 'no records for this scope.'}
                    </div>
                  )}
                </div>
                <div className="flex min-w-0 flex-col gap-3">
                  {reply!.focus && (
                    <Button type="button" variant="outline" size="xs" className="self-start" data-customer-ml-focus="" onClick={() => drill(reply!.focus!.params)}>
                      <Users aria-hidden="true" />{reply!.focus.label}
                    </Button>
                  )}
                  {reply!.items && (
                    <section className="flex min-w-0 flex-col gap-1.5" aria-label={reply!.items.title} data-customer-ml-items={reply!.items.kind}>
                      <span className={CAPTION}>{reply!.items.title} · {reply!.items.rows.length} of {reply!.items.total.toLocaleString('en-IN')}</span>
                      {reply!.items.rows.map((r) => {
                        const body = (
                          <>
                            <span className="flex min-w-0 flex-1 flex-col">
                              <span className="truncate text-[12.5px] font-semibold text-heading">{plainText(r.label)}</span>
                              {details && r.sub && <span className="line-clamp-2 text-[11px] leading-snug text-muted-foreground">{plainText(r.sub)}</span>}
                            </span>
                            {r.badges.map((b) => <span key={b} className="flex-none rounded border border-warning/40 px-1 text-[10.5px] text-warning">{b}</span>)}
                            {r.kpi && (
                              <span className="flex flex-none items-center gap-1 text-[12px] font-semibold text-heading">
                                {kpiText(r.kpi)}<BasisBadge basis={r.kpi.basis} labels={shownLabels} />
                              </span>
                            )}
                          </>
                        )
                        return r.params
                          ? <button key={r.key} type="button" className={ROW} data-item={r.key} onClick={() => drill(r.params!)}>{body}<ChevronRight aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" /></button>
                          : <div key={r.key} className={cn(ROW, 'hover:bg-transparent')} data-item={r.key}>{body}</div>
                      })}
                    </section>
                  )}
                  {!!across.length && (
                    <section className="flex min-w-0 flex-col gap-1" aria-label="Compare" data-customer-ml-across="">
                      <span className={CAPTION}>Compare with</span>
                      <div className="flex flex-wrap gap-1">
                        {across.map((a) => (
                          <button key={JSON.stringify(a.params)} type="button" disabled={a.current} aria-current={a.current || undefined}
                            data-across={a.label} onClick={() => drill(a.params)}
                            className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11.5px] transition-colors focus-visible:outline-2 focus-visible:outline-ring',
                              a.current ? 'border-primary bg-primary/10 font-semibold text-primary' : 'border-border hover:bg-accent')}>
                            {a.label}{a.kpi && <b className="font-semibold text-heading">{kpiText(a.kpi)}</b>}
                          </button>
                        ))}
                      </div>
                    </section>
                  )}
                  {!!through.length && (
                    <section className="flex min-w-0 flex-col gap-1" aria-label="Open on another page" data-customer-ml-through="">
                      <span className={CAPTION}>Open on another page</span>
                      {through.map((l) => (
                        <Link key={l.href} to={l.href} className={cn(ROW, 'text-foreground! no-underline')} data-through={l.page}>
                          {l.page === 'graph' ? <Network aria-hidden="true" className="size-3.5 flex-none text-primary" /> : <ExternalLink aria-hidden="true" className="size-3.5 flex-none text-primary" />}
                          <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-heading">{l.label}</span>
                        </Link>
                      ))}
                    </section>
                  )}
                  {details && reply!.source?.tables?.length ? (
                    <p className={cn(NOTE, 'm-0 truncate')} title={reply!.source.tables.join(', ')} data-customer-ml-source="">Source: {reply!.source.tables.join(', ')}</p>
                  ) : null}
                </div>
              </div>
            )}
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
    </DetailsProvider>
  )
}
