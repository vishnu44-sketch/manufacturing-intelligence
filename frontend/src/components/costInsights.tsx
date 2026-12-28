// 22-Dec: the Cost Estimator's drawing and operations insights (owner: "present a 2d diagram with the step file" and
// "mention which part can manufacture which operation or machining"):
//   PartDrawing         the chosen part's 2D drawing - front, top, side (and 3D) views from its STEP file
//                       (/api/cost/step for an upload, /api/cost/drawing for its SAP item); "2D view unavailable"
//                       with the reason when it can't be drawn - never an error box; its "View design" button opens
//                       the interactive 3D model (CostDesignView.tsx)
//   PartOperations      the chosen part's operations in shop order (a numbered strip: operation, machine, run minutes)
//                       and 3 tiles (operations, machines, run time per part)
//   OperationsOverview  every part: tiles, "Parts per operation" (a bar's click filters the list = drill down) and
//                       "Average run minutes per operation", and the parts with their operations - the top 3, the rest
//                       behind "Show N more"; the SAP item of the upload is listed first.
//                       23-Dec (owner): a raw material shows only its own code and name, never the part made from it
// Every chart has a "Details" toggle by its title (closed by default). Names only: no routing or work-centre codes; a
// CNC lathe is a "Turning centre". The operations come from /api/cost/operations; an uploaded file brings its own
// (its SAP item's and what its shape says); typed geometry without an item falls back to what its size says.
import { Cog, PenTool, Wrench } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { askAbout } from '../pageHelpClick'
import { costApi } from '../costApi'
import type { CostDrawing, CostGeometry, CostOperationsReply, CostPart, CostPartOperation, CostView } from '../costTypes'
import { CAPTION, type CostChartSpec, ChartCard, DetailsToggle, KpiTile, NOTE, Section, TILE_GRID, num, svgSource } from './costShared'
import { DesignViewButton } from './CostDesignView'
import { DimensionedView, FullView, FullViewButton } from './CostDimView'
import { type Size3, type ViewDims, dimsInWords, sizeOf, viewSizes } from './costDims'
import { type Subject, geometryOf, partOf } from './CostPartPicker'

export const TOP_PARTS = 3

// ------------------------------------------------------------------------------------------------ operations

/** The shop operations and their machines (the same words as the server's cost_operations.OPERATIONS). */
const SHOP: Record<string, [string, string]> = {
  turning: ['Turning', 'Turning centre'], facing: ['Facing', 'Turning centre'], milling: ['Milling', 'Machining centre'],
  drilling: ['Drilling', 'Drilling machine'], grinding: ['Grinding', 'Cylindrical grinder'],
  deburring: ['Deburring', 'Deburr bench'], inspection: ['Inspection', 'Inspection bench'],
}

const close = (a: number, b: number) => a > 0 && b > 0 && Math.abs(a - b) / Math.max(a, b) <= 0.03

/** What the size alone says (typed geometry without an item): two equal sides = a turned part, else a milled one. */
export function sizeOperations(geometry: CostGeometry | null | undefined): CostPartOperation[] {
  const sides = [geometry?.length_mm, geometry?.width_mm, geometry?.height_mm].map((v) => Number(v ?? 0)).sort((a, b) => b - a)
  if (sides.some((s) => !(s > 0))) return []
  const turned = close(sides[0], sides[1]) || close(sides[1], sides[2])
  const keys = turned
    ? ['turning', 'facing', ...(close(sides[1], sides[2]) && sides[0] / sides[1] >= 4 ? ['grinding'] : [])]
    : ['milling', 'drilling']
  return [...keys, 'deburring', 'inspection'].map((key) => ({
    key, name: SHOP[key][0], machine: SHOP[key][1], setup_min: null, run_min: null, work_centres: 0, source: 'shape' as const,
  }))
}

/** The operations of what is costed: an upload's own, else its item's (from /api/cost/operations), else its size's. */
export function operationsOf(subject: Subject | null, parts: CostPart[], data: CostOperationsReply | null):
  CostPartOperation[] {
  if (!subject) return []
  if (subject.kind === 'step' && subject.operations?.operations.length) {
    return subject.operations.operations
  }
  if (subject.kind === 'step' && subject.suggested?.length) return subject.suggested
  const part = partOf(subject, parts)
  const row = part ? data?.parts.find((p) => p.product_code === part.product_code) : undefined
  return row?.operations.length ? row.operations : sizeOperations(geometryOf(subject))
}

const minutes = (v: number | null | undefined) => (v == null ? '' : `${num(v, 1)} min`)

/** The chosen part's operations: 3 tiles and the numbered strip in shop order. */
export function PartOperations({ operations }: { operations: CostPartOperation[] }) {
  if (!operations.length) {
    return <KpiTile label="Operations" missing="the part's size is needed to say how it is machined" />
  }
  const machines = [...new Set(operations.map((op) => op.machine))]
  const timed = operations.filter((op) => op.run_min != null)
  const run = timed.reduce((s, op) => s + (op.run_min ?? 0), 0)
  const suggested = operations.every((op) => op.source === 'shape') // no record says so, only the shape
  return (
    <div className="flex min-w-0 flex-col gap-3 rounded-lg border border-border px-3.5 py-3" data-part-operations="">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <Wrench aria-hidden="true" className="size-4 text-primary" />
        <span className="text-[13px] font-semibold text-heading">Operations</span>
        {suggested && <Badge variant="secondary" className="font-normal" data-operations-suggested="">Suggested from the shape</Badge>}
        <DetailsToggle what="the operations"
          text="The machining steps this part needs, in shop order, each on its machine, with the run minutes per part where they are timed." />
      </div>
      <div className="grid grid-cols-1 gap-3 @min-[520px]:grid-cols-3">
        <KpiTile label="Operations" value={num(operations.length, 0)} sub="in shop order" />
        <KpiTile label="Machines" value={num(machines.length, 0)}
          sub={machines.includes('Turning centre') ? 'incl. a Turning centre' : machines[0]} />
        <KpiTile label="Run time per part" value={timed.length ? minutes(run) : undefined}
          sub={`${num(timed.length, 0)} of ${num(operations.length, 0)} operations timed`}
          missing={timed.length ? undefined : 'no operation of this part is timed yet'} />
      </div>
      <ol className="m-0 flex list-none flex-wrap items-stretch gap-2 p-0" aria-label="Operations in shop order">
        {operations.map((op, i) => (
          <li key={op.key} data-operation-step={op.key}
            {...askAbout(op.run_min != null ? { name: `${op.name} run time`, value: `${minutes(op.run_min)} per part (${op.machine})` } : { card: `the operation ${op.name}`, value: op.machine })}
            className="flex min-w-[120px] flex-col gap-0.5 rounded-lg border border-border border-l-4 border-l-primary bg-muted px-2.5 py-1.5">
            <span className="flex items-center gap-1.5 text-[12.5px] font-semibold text-heading">
              <span aria-hidden="true" className="flex size-4.5 flex-none items-center justify-center rounded-full bg-primary text-[10px] text-primary-foreground tabular-nums">{i + 1}</span>
              {op.name}
            </span>
            <span className="text-[11.5px] text-muted-foreground">{op.machine}</span>
            {op.run_min != null && <span className="text-[11.5px] font-medium text-foreground tabular-nums">{minutes(op.run_min)} / part</span>}
          </li>
        ))}
      </ol>
    </div>
  )
}

/** "Parts per operation": how many parts need each operation. */
export function partsPerOperationChart(data: CostOperationsReply): CostChartSpec | null {
  const rows = data.summary.by_operation.filter((x) => x.parts > 0)
  if (!rows.length) return null
  return {
    key: 'parts-per-operation', type: 'bars', title: 'Parts per operation', unit: 'count', basis: 'estimated',
    horizontal: true, stacked: false, categories: rows.map((x) => x.name), keys: rows.map((x) => x.key),
    series: [{ name: 'Parts', basis: 'estimated', values: rows.map((x) => x.parts) }],
  }
}

/** "Average run minutes per operation" over the parts where it is timed. */
export function runMinutesChart(data: CostOperationsReply): CostChartSpec | null {
  const rows = data.summary.by_operation.filter((x) => x.run_min_avg != null)
  if (!rows.length) return null
  return {
    key: 'operation-minutes', type: 'bars', title: 'Average run minutes per operation', unit: 'min', basis: 'estimated',
    horizontal: true, stacked: false, categories: rows.map((x) => x.name), keys: rows.map((x) => x.key),
    series: [{ name: 'Run min / part', basis: 'estimated', values: rows.map((x) => x.run_min_avg) }],
  }
}

/** Every part's operations: tiles, two charts and the parts (top 3, then "Show N more"). */
export function OperationsOverview({ data, error, chosen, onRetry }: {
  data: CostOperationsReply | null; error: string; chosen: string | null; onRetry: () => void
}) {
  const [more, setMore] = useState(false)
  const [only, setOnly] = useState('') // an operation picked on the chart ('' = every part)
  const rows = useMemo(() => {
    const all = data?.parts.filter((p) => !only || p.operations.some((op) => op.key === only)) ?? []
    return chosen ? [...all.filter((p) => p.product_code === chosen), ...all.filter((p) => p.product_code !== chosen)] : all
  }, [data, only, chosen])
  const title = 'Operations by part'
  const note = 'Which machining each part needs, and on which machine'
  if (error) {
    return (
      <Section id="operations" icon={Cog} title={title} note={note}>
        <div className="flex flex-wrap items-end gap-3">
          <KpiTile label="Parts with operations" missing={error.replace(/\.$/, '')} />
          <Button type="button" variant="outline" size="xs" onClick={onRetry}>Try again</Button>
        </div>
      </Section>
    )
  }
  if (!data) {
    return (
      <Section id="operations" icon={Cog} title={title} note={note}>
        <Skeleton className="h-28 w-full rounded-lg" />
      </Section>
    )
  }
  const s = data.summary
  const busiest = [...s.by_operation].filter((x) => x.run_min_avg != null).sort((a, b) => (b.run_min_avg ?? 0) - (a.run_min_avg ?? 0))[0]
  const shown = more ? rows : rows.slice(0, TOP_PARTS)
  const onlyName = s.by_operation.find((x) => x.key === only)?.name ?? ''
  const bars = partsPerOperationChart(data)
  return (
    <Section id="operations" icon={Cog} title={title} note={note}>
      <div className={TILE_GRID} data-ask-item="">
        <KpiTile label="Parts with operations" value={`${num(s.with_operations, 0)} / ${num(s.parts, 0)}`}
          sub={`${num(s.from_routing, 0)} timed in the shop`} missing={s.parts ? undefined : 'no part is set up for costing yet'} />
        <KpiTile label="Operation kinds" value={num(s.by_operation.length, 0)}
          sub={s.by_operation.slice(0, 3).map((x) => x.name).join(', ')} missing={s.by_operation.length ? undefined : 'no operation is recorded yet'} />
        <KpiTile label="On a turning centre" value={`${num(s.turning_centre_parts, 0)} parts`} sub="turning or facing" />
        <KpiTile label="Longest operation" value={busiest ? `${num(busiest.run_min_avg, 1)} min` : undefined}
          sub={busiest ? `${busiest.name} · ${busiest.machine}, average per part` : undefined}
          missing={busiest ? undefined : 'no operation is timed yet'} />
      </div>
      <div className="grid grid-cols-1 gap-3 @min-[900px]:grid-cols-2" data-ask-item="">
        <ChartCard title="Parts per operation" chart={bars} missing="no part has an operation yet"
          height={Math.max(160, (bars?.type === 'bars' ? bars.categories.length : 1) * 26 + 40)}
          onPick={(key) => { setOnly(key === only ? '' : key); setMore(false) }}
          details="How many of the parts need each operation - a part usually needs several. Click a bar to list only the parts that need it." />
        <ChartCard title="Average run minutes per operation" chart={runMinutesChart(data)} missing="no operation is timed yet"
          height={Math.max(160, s.by_operation.filter((x) => x.run_min_avg != null).length * 26 + 40)}
          details="The average run time per part of each operation, over the parts where it is timed; setup time is not included." />
      </div>
      {only && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground" data-operation-filter={only}>
          <span>Parts that need {onlyName}: {num(rows.length, 0)}</span>
          <Button type="button" variant="ghost" size="xs" onClick={() => setOnly('')}>Show every part</Button>
        </div>
      )}
      <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0" aria-label="Parts and their operations">
        {shown.map((row) => (
          <li key={row.product_code} {...askAbout({ item: '', card: `the operations of ${row.product_code} ${row.description}`, value: row.operations.map((op) => op.name).join(', ') })}
            data-operations-part={row.product_code} data-chosen={row.product_code === chosen ? '' : undefined}
            className={cn('flex w-full min-w-0 flex-col gap-1.5 rounded-lg border border-border border-l-4 bg-card px-3 py-2',
              row.product_code === chosen ? 'border-l-primary bg-primary-soft/40' : 'border-l-border')}>
            <span className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-[13px] font-semibold text-heading tabular-nums">{row.product_code}</span>
              <span className="min-w-0 text-[12.5px] text-foreground">{row.description}</span>
            </span>
            <span className="flex flex-wrap gap-1">
              {row.operations.map((op) => (
                <Badge key={op.key} variant={op.key === only ? 'info' : 'secondary'} className="text-[11px] font-normal"
                  title={`${op.name} · ${op.machine}${op.run_min != null ? ` · ${minutes(op.run_min)} per part` : ''}`}>
                  {op.name}
                </Badge>
              ))}
            </span>
          </li>
        ))}
      </ul>
      {rows.length > TOP_PARTS && (
        <Button type="button" variant="outline" size="sm" className="self-start" aria-expanded={more} onClick={() => setMore(!more)}
          data-operations-more="">
          {more ? 'Show fewer' : `Show ${num(rows.length - TOP_PARTS, 0)} more`}
        </Button>
      )}
    </Section>
  )
}

// ------------------------------------------------------------------------------------------------ the drawing

function ViewCard({ view, code, dims, large, onOpen }: {
  view: CostView; code: string; dims?: ViewDims; large: boolean; onOpen: (from: HTMLElement) => void
}) {
  return (
    <figure className="m-0 flex min-w-0 flex-col gap-1" data-view={view.key}>
      <div className="flex items-center justify-between gap-2">
        <figcaption className={CAPTION}>{view.label}</figcaption>
        <FullViewButton view={view} onOpen={onOpen} />
      </div>
      <button type="button" onClick={(e) => onOpen(e.currentTarget)} aria-label={`${view.label} view${dims ? `, ${dimsInWords(dims)}` : ''} (open full screen)`}
        className="flex cursor-zoom-in items-center justify-center rounded-lg border border-border bg-white p-2 outline-none focus-visible:ring-3 focus-visible:ring-ring/40">
        {dims ? <DimensionedView svg={view.svg} label={view.label} code={code} dims={dims} maxHeight={large ? 230 : 150} /> : (
          <img src={svgSource(view.svg)} alt={`${view.label} view of ${code}`} draggable={false}
            className={cn('block w-full object-contain', large ? 'h-[230px]' : 'h-[150px]')} />
        )}
      </button>
    </figure>
  )
}

/** The 2D drawing of what is costed: its views, or "2D view unavailable" with the reason. */
export function PartDrawing({ subject, parts }: { subject: Subject; parts: CostPart[] }) {
  const part = partOf(subject, parts)
  const own = subject.kind === 'step' ? subject.drawing : undefined
  const askFor = !own && part ? part.part_id : null
  const [asked, setAsked] = useState<{ id: number; drawing: CostDrawing | null; error: string } | null>(null)
  useEffect(() => {
    if (askFor == null) return
    let gone = false
    costApi.drawing(askFor)
      .then((drawing) => { if (!gone) setAsked({ id: askFor, drawing, error: '' }) })
      .catch((err) => {
        if (!gone && !(err instanceof AuthError)) setAsked({ id: askFor, drawing: null, error: problemText(err, 'the drawing can\'t be read right now') })
      })
    return () => { gone = true }
  }, [askFor])

  const reply = own ?? (asked?.id === askFor ? asked?.drawing : null)
  const loading = !own && askFor != null && asked?.id !== askFor
  const reason = own ? own.reason
    : askFor == null ? (subject.kind === 'step' ? 'the STEP reader gives no 2D views yet' : 'a STEP file is needed for the 2D view')
      : asked?.error || reply?.reason || ''
  const views = reply?.status === 'ok' ? reply.views : []
  // the sizes of what is drawn: the upload's, else the SAP item's own
  const size = sizeOf(own ? subject.geometry : part?.geometry)
  const code = part?.product_code ?? (subject.kind === 'step' ? subject.fileName : 'the part')
  return (
    <DrawingBox views={views} code={code} loading={loading} reason={reason} size={size}>
      {!loading && <DesignViewButton subject={subject} views={views} size={size} />}
    </DrawingBox>
  )
}

/** The 2D drawing's box: the views (a click opens one full screen) or the reason, and what goes under them. 24-Dec: the front,
 *  top and side views show their overall sizes when size (L x W x H, mm) is known; whole = a whole pump, its size in whole
 *  mm as its title says it. 28-Dec: large = a page of its own (a whole pump's and its parts' 2D page): two views in a row. */
export function DrawingBox({ views, code, loading, reason, size, whole = false, large = false, children }: {
  views: CostView[]; code: string; loading: boolean; reason: string; size: Size3 | null; whole?: boolean; large?: boolean; children?: ReactNode
}) {
  const [full, setFull] = useState<{ key: string; from: HTMLElement } | null>(null) // the view that is open full screen, and its button
  const shown = views.find((view) => view.key === full?.key)
  const show = useCallback((key: string) => setFull((now) => now && { ...now, key }), [])
  const sizes = useMemo(() => viewSizes(views, size, { whole, places: whole ? 0 : 1 }), [views, size?.join(), whole]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="flex min-w-0 flex-col gap-2.5 rounded-lg border border-border px-3.5 py-3" data-part-drawing={views.length ? 'ok' : loading ? 'loading' : 'unavailable'}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <PenTool aria-hidden="true" className="size-4 text-primary" />
        <span className="text-[13px] font-semibold text-heading">2D drawing</span>
        {Object.keys(sizes).length > 0 && <span className={NOTE} data-dims-note="">Overall sizes in mm</span>}
        <DetailsToggle what="the 2D drawing"
          text="Front, top and side views projected from the STEP file; grey dashed lines are hidden edges. Click a view to open it full screen." />
      </div>
      {loading ? (
        <Skeleton className="h-[150px] w-full rounded-lg" />
      ) : views.length ? (
        <div className={cn('grid gap-3', large ? 'grid-cols-1 @min-[560px]:grid-cols-2' : 'grid-cols-2 @min-[720px]:grid-cols-4')}>
          {views.map((view) => (
            <ViewCard key={view.key} view={view} code={code} dims={sizes[view.key]} large={large}
              onOpen={(from) => setFull({ key: view.key, from })} />
          ))}
        </div>
      ) : (
        <div className="flex items-center rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-muted-foreground"
          role="status" data-drawing-unavailable="">
          2D view unavailable{reason ? ` - ${reason.replace(/\.$/, '').replace(/^./, (c) => c.toLowerCase())}` : ''}
        </div>
      )}
      {children}
      {shown && full && <FullView views={views} shown={shown} code={code} sizes={sizes} returnFocus={full.from} onShow={show} onClose={() => setFull(null)} />}
    </div>
  )
}
