// 19-Dec: the lifecycle flow of the Product Lifecycle page's main screen: the 8 main stages RFQ -> To Be Costing ->
// Order -> Procurement -> Planning -> Production -> Shipment -> Delivery as compact clickable nodes in two rows of
// four, and the post-sale loop Invoice -> Support -> Warranty under them, joined to Delivery (Invoice right under it,
// the loop running back to the left). Each node shows only its name, its status, ONE KPI with its basis badge, a tiny
// visual and an alert dot when the API sends one. A narrow box: two columns, then one (the page may scroll there).
import { ArrowDown, ChevronLeft, ChevronRight, Repeat } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { LifecycleBasis, LifecycleNode, LifecycleStageKey } from '../lifecycleTypes'
import { FallbackNote } from './LifecycleFallback'
import { AlertDot, BasisBadge, CAPTION, MissingNote, StatusChip, TinyVisual } from './LifecycleParts'
import { MAIN_KEYS, POST_KEYS, kpiText } from './lifecycleData'

type Labels = Partial<Record<LifecycleBasis, string>>

const STATUS_EDGE: Record<string, string> = {
  ok: 'border-l-success', watch: 'border-l-warning', act: 'border-l-destructive', no_data: 'border-l-muted-foreground/40 border-dashed',
  open: 'border-l-primary/50', // 22-Dec: a stage the open order line has not reached (the product's history)
}

const CONNECTOR = 'pointer-events-none absolute z-10 hidden size-5 items-center justify-center rounded-full border border-border bg-card text-muted-foreground @min-[600px]:inline-flex'

export function StageNode({ node, number, labels, onOpen }:
  { node: LifecycleNode; number: string; labels?: Labels; onOpen: (key: LifecycleStageKey) => void }) {
  const kpi = node.kpi
  const missing = kpi.value == null || kpi.basis === 'missing'
  const showVisualBasis = node.visual && node.visual.basis !== kpi.basis
  return (
    <button type="button" onClick={() => onOpen(node.key)} data-stage={node.key} data-stage-status={node.status}
      data-availability={node.availability}
      className={cn(
        'flex h-full min-h-0 w-full min-w-0 flex-col gap-1 overflow-hidden rounded-xl border border-l-[3px] border-border bg-card px-3 py-2 text-left text-foreground',
        'shadow-[0_8px_20px_-18px_color-mix(in_srgb,var(--shadow-c)_45%,transparent)] transition-[border-color,box-shadow,transform]',
        'hover:-translate-y-px hover:border-primary/50 hover:shadow-[0_12px_26px_-16px_color-mix(in_srgb,var(--shadow-c)_55%,transparent)]',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
        STATUS_EDGE[node.status] ?? STATUS_EDGE.no_data)}>
      <span className="flex min-w-0 items-center gap-1.5">
        <span className="text-[10.5px] font-semibold text-muted-foreground tabular-nums" aria-hidden="true">{number}</span>
        <span className="min-w-0 truncate text-[13px] font-semibold text-heading" data-stage-title="">{node.title}</span>
        <AlertDot alert={node.alert} />
      </span>
      <span className="truncate text-[11px] leading-tight text-muted-foreground" title={kpi.label}>{kpi.label}</span>
      <span className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span className={cn('min-w-0 truncate font-semibold', missing ? 'text-[13px] text-muted-foreground' : 'text-[18px] leading-tight text-heading')}
          data-kpi-value="">{kpiText(kpi)}</span>
        <BasisBadge basis={kpi.basis} labels={labels} />
      </span>
      {missing ? (
        <MissingNote missing={kpi.missing} className="line-clamp-2 text-[10.5px]" />
      ) : (
        <span className="flex min-w-0 items-center gap-1.5">
          <TinyVisual visual={node.visual} className="min-w-0 flex-1" />
          {showVisualBasis && <BasisBadge basis={node.visual!.basis} labels={labels} />}
        </span>
      )}
      <FallbackNote fallback={node.fallback} compact className="text-[10.5px]" />
      <span className="mt-auto flex min-w-0 items-center gap-1.5 pt-0.5">
        <StatusChip status={node.status} />
        <span className="min-w-0 truncate text-[11px] text-muted-foreground" title={node.status_text}>{node.status_text}</span>
      </span>
      <span className="sr-only">Open the analysis</span>
    </button>
  )
}

export default function LifecycleFlow({ stages, labels, onOpen }:
  { stages: LifecycleNode[]; labels?: Labels; onOpen: (key: LifecycleStageKey) => void }) {
  const byKey = new Map(stages.map((s) => [s.key, s]))
  const main = MAIN_KEYS.map((k) => byKey.get(k)).filter((n): n is LifecycleNode => !!n)
  const post = POST_KEYS.map((k) => byKey.get(k)).filter((n): n is LifecycleNode => !!n)
  // the post-sale loop runs back to the left under Delivery: Invoice in the last column, Warranty in the first of three
  const postPlace = ['@min-[600px]:col-start-3', '@min-[600px]:col-start-2', '@min-[600px]:col-start-1']
  return (
    <section aria-labelledby="lifecycle-flow-title" className="@container flex h-full min-h-0 min-w-0 flex-col gap-3" data-lifecycle-flow="">
      <h2 id="lifecycle-flow-title" className="sr-only">The lifecycle, stage by stage</h2>
      <ol aria-label="Lifecycle stages" className="m-0 grid min-h-0 flex-[2] list-none grid-cols-1 gap-3 p-0 @min-[420px]:grid-cols-2 @min-[600px]:grid-cols-4 @min-[600px]:grid-rows-2">
        {main.map((node, i) => (
          <li key={node.key} className="relative min-h-0 min-w-0">
            <StageNode node={node} number={String(i + 1)} labels={labels} onOpen={onOpen} />
            {i !== 3 && i !== main.length - 1 && (
              <span aria-hidden="true" className={cn(CONNECTOR, 'top-1/2 -right-3.5 -translate-y-1/2')}><ChevronRight className="size-3.5" /></span>
            )}
            {node.key === 'delivery' && !!post.length && (
              <span aria-hidden="true" className={cn(CONNECTOR, '-bottom-3.5 left-1/2 -translate-x-1/2')}><ArrowDown className="size-3.5" /></span>
            )}
          </li>
        ))}
      </ol>
      {!!post.length && (
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 @min-[600px]:grid-cols-4 @min-[600px]:grid-rows-1" data-post-sale="">
          <div className="flex min-h-0 min-w-0 flex-col justify-center gap-1 rounded-xl border border-dashed border-border bg-muted/30 px-3 py-2">
            <h3 id="lifecycle-post-title" className={cn(CAPTION, 'm-0 flex items-center gap-1.5')}>
              <Repeat aria-hidden="true" className="size-3.5 text-primary" />Post-sale loop
            </h3>
            <p className="m-0 text-[11.5px] leading-snug text-muted-foreground">After delivery: invoice, support and warranty.</p>
          </div>
          <ol aria-labelledby="lifecycle-post-title" className="m-0 grid min-h-0 list-none grid-cols-1 gap-3 p-0 @min-[420px]:grid-cols-3 @min-[600px]:col-span-3 @min-[600px]:grid-rows-1">
            {post.map((node, i) => (
              <li key={node.key} className={cn('relative min-h-0 min-w-0 @min-[600px]:row-start-1', postPlace[i])}>
                <StageNode node={node} number={`${main.length + i + 1}`} labels={labels} onOpen={onOpen} />
                {i < post.length - 1 && (
                  <span aria-hidden="true" className={cn(CONNECTOR, 'top-1/2 -left-3.5 -translate-y-1/2')}><ChevronLeft className="size-3.5" /></span>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}
