// 19-Dec: the lifecycle flow of the Product Lifecycle page's main screen: the 8 main stages RFQ -> To Be Costing ->
// Order -> Procurement -> Planning -> Production -> Shipment -> Delivery as compact clickable nodes in two rows of
// four, and the post-sale loop Invoice -> Support -> Warranty under them, joined to Delivery (Invoice right under it,
// the loop running back to the left). A narrow box: two columns, then one (the page may scroll there).
// 22-Dec (owner: "numbers, not text"): a card shows its number and name, a 2-3 word label, the big number (it counts
// up when the page opens) with its basis badge, the visual and a status colour (the status words are the card's tooltip and
// screen-reader text). A line joins the cards 1 -> 11 in order along the grid's real path (measured from the cards,
// so it follows the wrap when the window is resized) with soft moving dots; static with reduced motion.
// 22-Dec (owner: "these look like boxes - make them impress, simply"): softer designed cards - a large radius, a very
// light surface tint and a thin top accent in the status colour, the stage icon in a tinted circle, the number as the
// hero, a smooth area sparkline that runs to the card's bottom edge; the line has
// rounded corners, a small node where it leaves a card, and the post-sale row sits in a soft lane that ends in its
// "Post-sale loop" pill (lifecycle.css). A card lifts on hover / focus.
// 23-Dec (owner): no red glow on "Act now" cards and no progress rings - a share stage shows its number only.
// 23-Dec (owner): no status dot on any card and nothing blinks for an alert - the thin strip on top is the status.
import {
  Boxes, Calculator, CalendarClock, Factory, FileText, Headset, type LucideIcon, PackageCheck, ReceiptText, Repeat, ShieldCheck,
  ShoppingCart, Truck,
} from 'lucide-react'
import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import type { LifecycleBasis, LifecycleNode, LifecycleStageKey } from '../lifecycleTypes'
import { askAbout } from '../pageHelpClick'
import { BasisBadge, CountUp, MissingNote, TinyVisual, statusWords } from './LifecycleParts'
import { MAIN_KEYS, POST_KEYS, askName, kpiText, plainText, shortLabel } from './lifecycleData'

type Labels = Partial<Record<LifecycleBasis, string>>

/** 22-Dec: the icon of each stage (in a tinted circle on its card). */
export const STAGE_ICON: Record<LifecycleStageKey, LucideIcon> = {
  rfq: FileText, costing: Calculator, order: ShoppingCart, procurement: Boxes, planning: CalendarClock, production: Factory,
  shipment: Truck, delivery: PackageCheck, invoice: ReceiptText, support: Headset, warranty: ShieldCheck,
}

export function StageNode({ node, number, labels, onOpen, cardRef }: {
  node: LifecycleNode; number: string; labels?: Labels; onOpen: (key: LifecycleStageKey) => void
  cardRef?: (el: HTMLButtonElement | null) => void
}) {
  const kpi = node.kpi
  const missing = kpi.value == null || kpi.basis === 'missing'
  // a share (progress) has no graphic: its number says it (owner, 23-Dec)
  const visual = missing || node.visual?.kind === 'progress' ? null : node.visual
  const showVisualBasis = visual && visual.basis !== kpi.basis
  const label = shortLabel(kpi)
  const fallback = node.fallback?.note ? plainText(`${node.fallback.note} ${node.fallback.reason ?? ''}`) : ''
  const Icon = STAGE_ICON[node.key] ?? FileText
  const status = statusWords(node.status, node.status_text, node.alert)
  return (
    <button ref={cardRef} type="button" onClick={() => onOpen(node.key)} data-stage={node.key} data-stage-status={node.status}
      data-availability={node.availability} {...askAbout({ name: askName(node.title, plainText(kpi.label)), value: kpiText(kpi), missing })}
      title={`${node.title} - ${plainText(kpi.label)}: ${kpiText(kpi)}. ${status}`}
      className={cn(
        'lc-card flex h-full min-h-0 w-full min-w-0 flex-col gap-2 text-left text-foreground',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring')}>
      <span className="flex min-w-0 items-center gap-2.5">
        <span className="lc-icon" aria-hidden="true" data-stage-icon={node.key}><Icon className="size-4" strokeWidth={1.9} /></span>
        <span className="flex min-w-0 flex-col">
          <span className="text-[10px] leading-none font-semibold tracking-[.1em] text-faint tabular-nums" aria-hidden="true">{number.padStart(2, '0')}</span>
          <span className="mt-0.5 min-w-0 truncate text-[13.5px] leading-tight font-semibold text-heading" data-stage-title="">{node.title}</span>
        </span>
        {fallback && (
          // an open order line's stage shows its product's history: a small mark, the words in its tooltip
          <span className="inline-flex size-2 flex-none rounded-full border border-primary" title={fallback} data-fallback-note={node.fallback!.product}>
            <span className="sr-only">{plainText(node.fallback!.note)}</span>
          </span>
        )}
      </span>
      <span className="flex min-w-0 items-center gap-3">
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="truncate text-[11.5px] leading-tight font-medium text-muted-foreground" data-kpi-label="">{label}</span>
          <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <CountUp text={kpiText(kpi)} className={cn('min-w-0 truncate tabular-nums', missing ? 'lc-num-missing' : 'lc-num')} />
            <span className="flex flex-none items-center gap-1">
              <BasisBadge basis={kpi.basis} labels={labels} />
              {showVisualBasis && <BasisBadge basis={visual.basis} labels={labels} />}
            </span>
          </span>
        </span>
      </span>
      {missing ? (
        <>
          {/* the reason a value is missing: its tooltip and screen-reader words (the card shows "No verified data") */}
          <MissingNote missing={kpi.missing} className="sr-only" />
          <span aria-hidden="true" className="lc-empty" />
        </>
      ) : visual?.kind === 'trend' ? (
        <TinyVisual visual={visual} className="lc-card-foot" />
      ) : visual?.kind === 'variance' ? (
        <span className="mt-auto block pb-1.5"><TinyVisual visual={visual} bare /></span>
      ) : null}
      <span className="sr-only" data-status={node.status} data-alert={node.alert?.level}>{status}.</span>
      <span className="sr-only">Open the analysis</span>
    </button>
  )
}

interface Box { x: number; y: number; w: number; h: number }

const rd = (v: number) => Math.round(v * 10) / 10

/** The path of the line from one card to the next: along a row edge to edge, or down through the gap between rows
 *  (straight down, or down - across - down at a wrap, with rounded corners). Exported for the tests. */
export function linkPath(a: Box, b: Box): string {
  const acx = a.x + a.w / 2
  const acy = a.y + a.h / 2
  const bcx = b.x + b.w / 2
  const bcy = b.y + b.h / 2
  if (Math.abs(acy - bcy) < Math.min(a.h, b.h) / 2) {
    return bcx >= acx ? `M${rd(a.x + a.w)},${rd(acy)} H${rd(b.x)}` : `M${rd(a.x)},${rd(acy)} H${rd(b.x + b.w)}`
  }
  const down = bcy > acy
  const y1 = down ? a.y + a.h : a.y
  const y2 = down ? b.y : b.y + b.h
  if (Math.abs(acx - bcx) < 2) return `M${rd(acx)},${rd(y1)} V${rd(y2)}`
  const mid = (y1 + y2) / 2
  const v = down ? 1 : -1 // the way the line runs up or down
  const s = bcx > acx ? 1 : -1 // the way it runs across
  const k = Math.max(0, Math.min(12, Math.abs(y2 - y1) / 2, Math.abs(bcx - acx) / 2)) // the corner radius
  return `M${rd(acx)},${rd(y1)} V${rd(mid - v * k)} Q${rd(acx)},${rd(mid)} ${rd(acx + s * k)},${rd(mid)}` +
    ` H${rd(bcx - s * k)} Q${rd(bcx)},${rd(mid)} ${rd(bcx)},${rd(mid + v * k)} V${rd(y2)}`
}

/** 22-Dec: the loop's return from the last card (Warranty) into the "Post-sale loop" pill on its left: a soft curve
 *  that dips under the row (null when they are not side by side, e.g. one column). Exported for the tests. */
export function loopPath(last: Box, pill: Box): string | null {
  const x1 = last.x
  const y1 = last.y + last.h / 2
  const x2 = pill.x + pill.w
  const y2 = pill.y + pill.h / 2
  if (x2 >= x1 || Math.abs(y1 - y2) > last.h / 2) return null
  const reach = (x1 - x2) / 3
  const dip = Math.min(18, last.h / 4)
  return `M${rd(x1)},${rd(y1)} C${rd(x1 - reach)},${rd(y1 + dip)} ${rd(x2 + reach)},${rd(y2 + dip)} ${rd(x2)},${rd(y2)}`
}

const startOf = (d: string): [number, number] | null => {
  const m = /^M(-?[\d.]+),(-?[\d.]+)/.exec(d)
  return m ? [Number(m[1]), Number(m[2])] : null
}

const LOOP = '__loop'

export default function LifecycleFlow({ stages, labels, onOpen }:
  { stages: LifecycleNode[]; labels?: Labels; onOpen: (key: LifecycleStageKey) => void }) {
  const byKey = new Map(stages.map((s) => [s.key, s]))
  const main = MAIN_KEYS.map((k) => byKey.get(k)).filter((n): n is LifecycleNode => !!n)
  const post = POST_KEYS.map((k) => byKey.get(k)).filter((n): n is LifecycleNode => !!n)
  const order = [...main, ...post].map((n) => n.key)
  const orderKey = order.join('|')
  const lastPost = post.length ? post[post.length - 1].key : ''
  // the post-sale loop runs back to the left under Delivery: Invoice in the last column, Warranty in the first of three
  const postPlace = ['@min-[600px]:col-start-3', '@min-[600px]:col-start-2', '@min-[600px]:col-start-1']

  const box = useRef<HTMLElement>(null)
  const cards = useRef(new Map<string, HTMLElement>())
  const cardRef = (key: string) => (el: HTMLElement | null) => { if (el) cards.current.set(key, el); else cards.current.delete(key) }
  const [lines, setLines] = useState<{ links: { from: string; to: string; d: string }[]; loop: string | null }>({ links: [], loop: null })

  const measure = useCallback(() => {
    const root = box.current
    if (!root) return
    const base = root.getBoundingClientRect()
    const rect = (key: string): Box | null => {
      const el = cards.current.get(key)
      if (!el) return null
      const r = el.getBoundingClientRect()
      return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height }
    }
    const keys = orderKey ? orderKey.split('|') : []
    const links: { from: string; to: string; d: string }[] = []
    for (let i = 0; i < keys.length - 1; i++) {
      const a = rect(keys[i])
      const b = rect(keys[i + 1])
      if (a && b) links.push({ from: keys[i], to: keys[i + 1], d: linkPath(a, b) })
    }
    const last = lastPost ? rect(lastPost) : null
    const pill = rect(LOOP)
    const next = { links, loop: last && pill && last.w > 0 ? loopPath(last, pill) : null }
    setLines((now) => (JSON.stringify(now) === JSON.stringify(next) ? now : next))
  }, [orderKey, lastPost])

  useLayoutEffect(() => {
    measure()
    const root = box.current
    window.addEventListener('resize', measure)
    let watch: ResizeObserver | null = null
    if (root && typeof ResizeObserver !== 'undefined') {
      watch = new ResizeObserver(() => measure())
      watch.observe(root)
      for (const el of cards.current.values()) watch.observe(el)
    }
    return () => { window.removeEventListener('resize', measure); watch?.disconnect() }
  }, [measure])

  return (
    <section ref={box} aria-labelledby="lifecycle-flow-title" className="@container relative flex h-full min-h-0 min-w-0 flex-col gap-5" data-lifecycle-flow="">
      <h2 id="lifecycle-flow-title" className="sr-only">The lifecycle, stage by stage</h2>
      <svg aria-hidden="true" className="pointer-events-none absolute inset-0 z-0 h-full w-full overflow-visible text-primary" data-flow-line="">
        <defs>
          <marker id="lc-flow-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse"
            orient="auto-start-reverse">
            <path d="M2,1.5 L8,5 L2,8.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </marker>
        </defs>
        {lines.links.map((l) => {
          const start = startOf(l.d)
          return (
            <g key={`${l.from}-${l.to}`} data-flow-step={`${l.from}>${l.to}`}>
              <path d={l.d} className="lc-flow-base" />
              <path d={l.d} className="lc-flow-run" markerEnd="url(#lc-flow-arrow)" />
              {start && <circle cx={start[0]} cy={start[1]} r="3.5" className="lc-flow-node" />}
            </g>
          )
        })}
        {lines.loop && (
          <g data-flow-loop="">
            <path d={lines.loop} className="lc-flow-base" />
            <path d={lines.loop} className="lc-flow-run" markerEnd="url(#lc-flow-arrow)" />
          </g>
        )}
      </svg>
      <ol aria-label="Lifecycle stages" className="relative z-[1] m-0 grid min-h-0 flex-[2] list-none grid-cols-1 gap-x-6 gap-y-5 p-0 @min-[420px]:grid-cols-2 @min-[600px]:grid-cols-4 @min-[600px]:grid-rows-2">
        {main.map((node, i) => (
          <li key={node.key} className="relative min-h-0 min-w-0">
            <StageNode node={node} number={String(i + 1)} labels={labels} onOpen={onOpen} cardRef={cardRef(node.key)} />
          </li>
        ))}
      </ol>
      {!!post.length && (
        <div className="lc-post-lane relative z-[1] grid min-h-0 flex-1 grid-cols-1 gap-x-6 gap-y-4 @min-[600px]:grid-cols-4 @min-[600px]:grid-rows-1" data-post-sale="">
          <h3 id="lifecycle-post-title" ref={cardRef(LOOP)} className="lc-loop-pill m-0 self-center justify-self-center" data-loop-pill="">
            <Repeat aria-hidden="true" className="size-3.5" />Post-sale loop
          </h3>
          <ol aria-labelledby="lifecycle-post-title" className="m-0 grid min-h-0 list-none grid-cols-1 gap-x-6 gap-y-4 p-0 @min-[420px]:grid-cols-3 @min-[600px]:col-span-3 @min-[600px]:grid-rows-1">
            {post.map((node, i) => (
              <li key={node.key} className={cn('relative min-h-0 min-w-0 @min-[600px]:row-start-1', postPlace[i])}>
                <StageNode node={node} number={`${main.length + i + 1}`} labels={labels} onOpen={onOpen} cardRef={cardRef(node.key)} />
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}
