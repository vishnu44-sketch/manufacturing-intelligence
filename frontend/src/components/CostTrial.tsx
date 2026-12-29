// 28-Dec: "Try a price" on the Cost Estimator's whole pump (useTrialPrices.ts holds the prices, nothing is saved):
//   TryPrice    the button at a part's cost; it opens one field (a bought part: per piece, a made part: material per kg)
//   TrialBar    one line above the page while a trial price is on: how many, "Reset all", what was dropped, a problem
//   TrialMark   the small label "Trial price"; lessOrMore, trialSub  the words of the difference
//   perPump     the words of the pump's total and of its trial, for every box that shows them
// 28-Dec (owner: "see the estimated price without going to another page"): FullTotal, the total in the 3D model's full screen:
// a small box, or one line on a phone. There the page (CostPumpStage.tsx) opens and closes the field itself, for a click on
// a price label and for Escape, and the field lies over the picture's edge, so the picture keeps its size.
import { FlaskConical, RotateCcw } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, type Ref, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import type { CostPump, CostPumpPart } from '../costTypes'
import { CostBox } from './CostPumpViews'
import { CAPTION, ErrorBox, LABEL, NOTE, num, paise } from './costShared'
import { type Trials, useTrials } from './useTrialPrices'

export const TrialMark = () => (
  <span className="inline-flex w-fit items-center rounded-full border border-primary/30 bg-primary-soft px-2 py-0.5 text-[11px] leading-snug font-medium whitespace-nowrap text-primary"
    data-trial-mark="">Trial price</span>
)

/** "INR 2,754.39 less" / "... more" / "no change"; '' when one of the two is not known. */
export function lessOrMore(now: number | null | undefined, was: number | null | undefined): string {
  if (now == null || was == null) return ''
  const by = Math.round((now - was) * 100) / 100
  return by === 0 ? 'no change' : `${paise(Math.abs(by))} ${by < 0 ? 'less' : 'more'}`
}

/** What stands under a trial amount: the estimate and the difference. A part that had no cost before says so instead. */
export function trialSub(now: number | null | undefined, was: number | null | undefined, newParts = 0): string {
  const estimate = was == null ? 'No estimate before' : `Estimated ${paise(was)}`
  return [`${estimate}${newParts && was != null ? ' so far' : ''}`, trialDifference(now, was, newParts)].filter(Boolean).join(' · ')
}
export const trialDifference = (now: number | null | undefined, was: number | null | undefined, newParts = 0) =>
  (newParts ? `${num(newParts, 0)} more part${newParts === 1 ? '' : 's'} costed` : lessOrMore(now, was))
/** The tried parts that had no cost with the saved prices: the totals then differ by a whole part. */
export const newlyCosted = (pump: CostPump) => pump.parts.filter((p) => p.trial && p.saved_unit_cost == null && p.unit_cost != null).length

export const NO_COST = 'no part has a cost yet'
/** The cost of one pump in words: before = the estimate beside a trial (null without one); value left out: no cost yet. */
export function perPump(pump: CostPump) {
  const { totals: t, trial } = pump
  const more = newlyCosted(pump)
  const value = (cost: number | null) => (cost == null ? undefined : paise(cost))
  return {
    before: trial ? { label: `Estimated cost per pump${t.complete && !more ? '' : ' so far'}`, value: value(trial.saved_per_pump) } : null,
    now: { label: `${trial ? 'Your trial' : 'Estimated cost'} per pump${t.complete ? '' : ' so far'}`, value: value(t.per_pump) },
    difference: trial ? trialDifference(t.per_pump, trial.saved_per_pump, more) : '',
    partly: t.complete ? '' : `Not complete: ${num(t.costed, 0)} of ${num(t.parts, 0)} parts costed.`,
  }
}

// ------------------------------------------------------------------------------------------------ the field

export const canTry = (part: CostPumpPart) => part.make_or_buy === 'buy' || (part.make_or_buy === 'make' && !!part.price && part.unit_cost != null)

/** asked = the page opens the field: above 0 it is open, another number puts the cursor in it again (onAsk: the button);
 *  left out, the button alone does. fieldClass, fieldRef: for a page that lays the field somewhere else. */
export function TryPrice({ part, asked, onAsk, fieldClass, fieldRef }: {
  part: CostPumpPart; asked?: number; onAsk?: (open: boolean) => void; fieldClass?: string; fieldRef?: Ref<HTMLFormElement>
}) {
  const trials = useTrials()
  const [own, setOwn] = useState(false)
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  const open = asked == null ? own : asked > 0
  const was = useRef(open)
  useEffect(() => {
    if (was.current && !open) button.current?.focus()
    was.current = open
  }, [open])
  if (!trials || !canTry(part)) return null
  const setOpen = onAsk ?? setOwn
  const remove = async () => { if (await trials.removeTrial(part.seq)) { setOpen(false); button.current?.focus() } }
  return (
    <div className="flex min-w-0 flex-col gap-2" data-try-price={part.seq}>
      <div className="flex flex-wrap items-center gap-2">
        <Button ref={button} type="button" variant="outline" size="sm" aria-expanded={open} aria-controls={open ? id : undefined}
          onClick={() => setOpen(!open)}>
          <FlaskConical aria-hidden="true" />Try a price
        </Button>
        {part.trial && (
          <Button type="button" variant="ghost" size="sm" disabled={trials.busy} onClick={() => void remove()} data-remove-trial="">Remove trial</Button>
        )}
      </div>
      {open && <TryField id={id} part={part} trials={trials} asked={asked ?? 1} className={fieldClass} ref={fieldRef} onClose={() => setOpen(false)} />}
    </div>
  )
}

function TryField({ id, part, trials, asked, className, ref, onClose }: {
  id: string; part: CostPumpPart; trials: Trials; asked: number; className?: string; ref?: Ref<HTMLFormElement>; onClose: () => void
}) {
  const [text, setText] = useState(part.price ? String(part.price.inr) : '')
  const [wrong, setWrong] = useState('')
  const input = useRef<HTMLInputElement>(null)
  useLayoutEffect(() => {
    input.current?.focus()
    input.current?.form?.scrollIntoView?.({ block: 'nearest' })
  }, [asked])
  const bought = part.make_or_buy === 'buy'
  const apply = async (event: FormEvent) => {
    event.preventDefault()
    const price = text.trim() ? Number(text) : NaN
    const bad = !Number.isFinite(price) || price < 0 || (!bought && price === 0)
    setWrong(!bad ? '' : bought ? 'Type a price of 0 or more' : 'Type a price above 0')
    if (!bad && !trials.busy && await trials.setTrial(part.seq, bought ? { unit_price: price } : { own_rate_inr_kg: price })) onClose()
  }
  return (
    <form ref={ref} id={id} noValidate onSubmit={(event) => void apply(event)} className={cn('flex min-w-0 flex-col gap-1.5', className)} data-try-field=""
      onKeyDown={(event: KeyboardEvent) => { if (event.key === 'Escape') { event.preventDefault(); onClose() } }}>
      <label className={LABEL} htmlFor={`${id}-price`}>{bought ? 'Trial price per piece (INR)' : 'Trial material price (INR/kg)'}</label>
      <div className="flex items-center gap-2">
        <Input ref={input} id={`${id}-price`} type="number" min={0} step="any" inputMode="decimal" value={text} className="w-[150px]"
          aria-invalid={!!wrong || undefined} aria-describedby={`${id}-note`} onFocus={(event) => event.target.select()}
          onChange={(event) => setText(event.target.value)} />
        <Button type="submit" size="sm" disabled={trials.busy}>Apply</Button>
      </div>
      <span id={`${id}-note`} className={wrong ? 'text-xs text-destructive' : NOTE}>{wrong || 'Only for you, in this tab. It is not saved.'}</span>
      {trials.error?.seq === part.seq && <ErrorBox>{trials.error.text}</ErrorBox>}
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ the line above the page

const BACK = 'The estimated prices are back'
const Busy = ({ trials }: { trials: Trials }) => (trials.busy
  ? <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><Spinner className="text-primary" />Working it out…</span> : null)
const ResetAll = ({ onReset, className }: { onReset: () => void; className?: string }) => (
  <Button type="button" variant="outline" size="sm" className={className} onClick={onReset} data-trial-reset=""><RotateCcw aria-hidden="true" />Reset all</Button>
)
/** The trial could not be worked out again. */
const Problem = ({ trials: { error, count, busy, retry } }: { trials: Trials }) => (error && error.seq == null && count > 0 ? (
  <ErrorBox action={<Button type="button" variant="outline" size="xs" disabled={busy} onClick={retry}>Try again</Button>}>{error.text}</ErrorBox>
) : null)

export function TrialBar() {
  const trials = useTrials()
  const box = useRef<HTMLDivElement>(null)
  const [said, setSaid] = useState('')
  if (!trials) return null
  const { count, dropped } = trials
  const reset = () => { trials.reset(); setSaid(BACK); box.current?.focus() }
  return (
    <div ref={box} tabIndex={-1} className={cn('flex min-w-0 flex-col gap-2 outline-none', !count && !dropped && 'sr-only')} data-trial-bar={count}>
      {count > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg border border-primary/30 bg-primary-soft px-3.5 py-2 text-[13px]">
          <TrialMark />
          <span className="text-heading">on {num(count, 0)} part{count === 1 ? '' : 's'}</span>
          <span className={cn(NOTE, 'min-w-0 flex-[1_1_210px]')}>Only for you, in this tab. It is not saved.</span>
          <Busy trials={trials} />
          <ResetAll onReset={reset} />
        </div>
      )}
      {dropped && <p className={cn(NOTE, 'm-0')} role="status" data-trial-dropped="">{dropped}</p>}
      <Problem trials={trials} />
      <span className="sr-only" role="status">{count ? '' : said}</span>
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the total in full screen

/** line = one row for a phone. onSay: what a screen reader hears after Reset all. */
export function FullTotal({ pump, line = false, className, ref, onSay }: {
  pump: CostPump; line?: boolean; className?: string; ref?: Ref<HTMLDivElement>; onSay: (text: string) => void
}) {
  const trials = useTrials()
  const text = useRef<HTMLDivElement>(null)
  const { before, now, difference, partly } = perPump(pump)
  const reset = () => { trials?.reset(); onSay(BACK); text.current?.focus() } // the button goes: the focus stays in the box
  const cost = (value: string | undefined) => value ?? `N${NO_COST.slice(1)}`
  const again = !!trials?.count && <ResetAll onReset={reset} className={line ? 'flex-none' : 'self-start'} />
  return (
    <div ref={ref} className={cn('min-w-0', className)} data-full-total={line ? 'line' : 'box'}>
      <CostBox className={cn('gap-2 text-[13px]', before ? 'border-primary/30 bg-primary-soft' : 'bg-card', line && 'py-2')}>
        <div className={cn('flex min-w-0', line ? 'items-center gap-3' : 'flex-col gap-2')}>
          <div ref={text} tabIndex={-1} className={cn('flex min-w-0 flex-1 outline-none tabular-nums', line && before ? 'flex-wrap items-baseline gap-x-1.5' : 'flex-col', !line && before && 'gap-1.5')}>
            {before && (
              <span className={cn('flex', !line && 'flex-col')}>
                <span className={line ? 'sr-only' : CAPTION}>{before.label}</span>
                <span className="text-heading">{cost(before.value)}</span>
              </span>
            )}
            {line && before && <span aria-hidden="true">→</span>}
            <span className={cn('flex', (!line || !before) && 'flex-col')}>
              <span className={line && before ? 'sr-only' : CAPTION}>{now.label}</span>
              <b className={cn('leading-tight font-semibold text-heading', line ? 'text-[15px]' : 'text-[19px]')}>{cost(now.value)}</b>
            </span>
            {difference && <span className={cn('text-xs text-muted-foreground', line ? 'basis-full' : '-mt-1')}>{difference}</span>}
            {partly && <span className="basis-full text-xs text-warning" data-cost-incomplete="">{partly}</span>}
            {trials && <Busy trials={trials} />}
          </div>
          {again}
        </div>
        {trials && <Problem trials={trials} />}
      </CostBox>
    </div>
  )
}
