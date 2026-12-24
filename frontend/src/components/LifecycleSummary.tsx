// 19-Dec: the decision summary of the Product Lifecycle page's main screen - three short areas, no table:
//   WHAT WE HAVE      the verified orders, materials, production and fulfilment evidence (each with its basis);
//   WHAT IS HAPPENING the one most important shortage / bottleneck / quality / delivery signal;
//   WHAT TO DO NEXT   the top 1-3 actions, ranked by the server (severity, then impact in INR), with their evidence.
// Every item opens its stage's popup (an action with a drill target opens it at that record).
import { ArrowRight, ClipboardCheck, Radar, Rocket } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import type { LifecycleAction, LifecycleBasis, LifecycleEvidence, LifecycleOverview, LifecycleSignal, LifecycleStageKey } from '../lifecycleTypes'
import { askAbout } from '../pageHelpClick'
import { BasisBadge, CAPTION, NOTE, StatusChip } from './LifecycleParts'
import { STAGE_TITLE, kpiText, plainText } from './lifecycleData'

type Labels = Partial<Record<LifecycleBasis, string>>

const ITEM = 'w-full min-w-0 rounded-lg text-left transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring'

function Area({ id, icon, title, children, className }: { id: string; icon: ReactNode; title: string; children: ReactNode; className?: string }) {
  return (
    <section aria-labelledby={id} className={cn('flex min-h-0 min-w-0 flex-col gap-1.5', className)} data-summary={id}>
      <h2 id={id} className={cn(CAPTION, 'm-0 flex items-center gap-1.5')}>{icon}{title}</h2>
      {children}
    </section>
  )
}

function Evidence({ item, labels, onOpen }: { item: LifecycleEvidence; labels?: Labels; onOpen: (stage: LifecycleStageKey) => void }) {
  return (
    <li className="min-w-0">
      <button type="button" className={cn(ITEM, 'flex flex-col gap-0.5 px-1.5 py-1')} onClick={() => onOpen(item.stage)} data-evidence={item.key}
        {...askAbout({ name: plainText(item.label), value: kpiText(item), missing: item.value == null || item.basis === 'missing' })}>
        <span className="truncate text-[11px] leading-tight text-muted-foreground" title={plainText(item.label)}>{plainText(item.label)}</span>
        <span className="flex min-w-0 items-center gap-1">
          <span className="min-w-0 truncate text-[13.5px] font-semibold text-heading">{kpiText(item)}</span>
          <BasisBadge basis={item.basis} labels={labels} />
        </span>
      </button>
    </li>
  )
}

function Signal({ signal, labels, onOpen }: { signal: LifecycleSignal; labels?: Labels; onOpen: (stage: LifecycleStageKey) => void }) {
  return (
    <button type="button" className={cn(ITEM, 'flex flex-col gap-1 border border-border px-2.5 py-2', signal.severity === 'act' ? 'bg-danger-soft/60' : 'bg-warning-soft/60')}
      onClick={() => onOpen(signal.stage)} data-signal={signal.kind} {...askAbout({ text: plainText(signal.headline) })}>
      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
        <StatusChip status={signal.severity} />
        <span className="text-[11px] font-medium text-muted-foreground">{STAGE_TITLE[signal.stage] ?? signal.stage}</span>
        <BasisBadge basis={signal.basis} labels={labels} className="ml-auto" />
      </span>
      <span className="line-clamp-2 text-[13px] leading-snug font-semibold text-heading" title={plainText(signal.headline)}>{plainText(signal.headline)}</span>
      <span className="line-clamp-2 text-[12px] leading-snug text-foreground" title={plainText(signal.text)}>{plainText(signal.text)}</span>
      {signal.impact?.text && <span className="truncate text-[11px] text-muted-foreground">Impact: <b className="font-semibold text-foreground">{signal.impact.text}</b></span>}
    </button>
  )
}

function Action({ action, labels, onAction }: { action: LifecycleAction; labels?: Labels; onAction: (action: LifecycleAction) => void }) {
  const evidence = action.evidence?.[0]
  return (
    <li className="min-w-0">
      <button type="button" className={cn(ITEM, 'flex gap-2 px-1.5 py-1.5')} onClick={() => onAction(action)} data-action={action.rank}
        {...askAbout({ text: plainText(action.text) })}>
        <span className="mt-px inline-flex size-5 flex-none items-center justify-center rounded-full bg-primary text-[11px] font-bold text-primary-foreground">{action.rank}</span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="line-clamp-2 text-[12.5px] leading-snug font-semibold text-heading" title={plainText(action.text)}>{plainText(action.text)}</span>
          <span className="line-clamp-1 text-[11px] leading-snug text-muted-foreground" title={plainText(action.why)}>{plainText(action.why)}</span>
          <span className="flex min-w-0 items-center gap-1.5 text-[11px] text-muted-foreground">
            <BasisBadge basis={action.basis} labels={labels} />
            {action.impact?.text && <span className="truncate">Impact {action.impact.text}</span>}
            {!action.impact?.text && evidence && <span className="truncate">{evidence.label}: {kpiText(evidence)}</span>}
          </span>
        </span>
        <ArrowRight aria-hidden="true" className="mt-0.5 size-3.5 flex-none text-muted-foreground" />
      </button>
    </li>
  )
}

export default function LifecycleSummary({ overview, onOpen, onAction }:
  { overview: LifecycleOverview; onOpen: (stage: LifecycleStageKey) => void; onAction: (action: LifecycleAction) => void }) {
  const labels = overview.basis_labels
  const { have, happening, next } = overview.summary ?? { have: [], happening: null, next: [] }
  return (
    <aside id="lifecycle-summary" aria-label="Decision summary" data-lifecycle-summary=""
      className="flex h-full min-h-0 min-w-0 flex-col gap-3 rounded-xl border border-border bg-card px-3 py-3 shadow-[0_10px_26px_-24px_color-mix(in_srgb,var(--shadow-c)_35%,transparent)]">
      <Area id="summary-have" title="What we have" icon={<ClipboardCheck aria-hidden="true" className="size-3.5 text-primary" />}>
        {have.length ? (
          <ul className="m-0 grid list-none grid-cols-2 gap-x-1 gap-y-0.5 p-0" aria-label="What we have">
            {have.slice(0, 6).map((e) => <Evidence key={e.key} item={e} labels={labels} onOpen={onOpen} />)}
          </ul>
        ) : <p className={cn(NOTE, 'm-0')}>No verified records in this scope.</p>}
      </Area>
      <Area id="summary-happening" title="What is happening" icon={<Radar aria-hidden="true" className="size-3.5 text-primary" />}>
        {happening
          ? <Signal signal={happening} labels={labels} onOpen={onOpen} />
          : <p className={cn(NOTE, 'm-0')} data-no-signal="">No stage rule fires on the records in this scope.</p>}
      </Area>
      <Area id="summary-next" title="What to do next" icon={<Rocket aria-hidden="true" className="size-3.5 text-primary" />} className="flex-1">
        {next.length ? (
          <ol className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="What to do next">
            {[...next].sort((a, b) => a.rank - b.rank).slice(0, 3).map((a) => <Action key={a.rank} action={a} labels={labels} onAction={onAction} />)}
          </ol>
        ) : <p className={cn(NOTE, 'm-0')}>Nothing to act on in this scope.</p>}
      </Area>
    </aside>
  )
}
