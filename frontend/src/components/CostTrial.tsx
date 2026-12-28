// 28-Dec: "Try a price" on the Cost Estimator's whole pump (useTrialPrices.ts holds the prices, nothing is saved):
//   TryPrice    the button at a part's cost; it opens one field (a bought part: per piece, a made part: material per kg)
//   TrialBar    one line above the page while a trial price is on: how many, "Reset all", what was dropped, a problem
//   TrialMark   the small label "Trial price"; lessOrMore, trialSub  the words of the difference
import { FlaskConical, RotateCcw } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useId, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import type { CostPump, CostPumpPart } from '../costTypes'
import { PRICE_PILL, PRICE_TONE } from './costPrice'
import { ErrorBox, LABEL, NOTE, num, paise } from './costShared'
import { useTrials } from './useTrialPrices'

export const TrialMark = () => <span className={cn(PRICE_PILL, PRICE_TONE.own)} data-trial-mark="">Trial price</span>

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

// ------------------------------------------------------------------------------------------------ the field

const canTry = (part: CostPumpPart) => part.make_or_buy === 'buy' || (part.make_or_buy === 'make' && !!part.price && part.unit_cost != null)

export function TryPrice({ part }: { part: CostPumpPart }) {
  const trials = useTrials()
  const [text, setText] = useState<string | null>(null) // null = closed
  const [wrong, setWrong] = useState('')
  const id = useId()
  const button = useRef<HTMLButtonElement>(null)
  if (!trials || !canTry(part)) return null
  const bought = part.make_or_buy === 'buy'
  const close = () => { setText(null); setWrong(''); requestAnimationFrame(() => button.current?.focus()) }
  const apply = async (event: FormEvent) => {
    event.preventDefault()
    const price = text?.trim() ? Number(text) : NaN
    const bad = !Number.isFinite(price) || price < 0 || (!bought && price === 0)
    setWrong(!bad ? '' : bought ? 'Type a price of 0 or more' : 'Type a price above 0')
    if (!bad && !trials.busy && await trials.setTrial(part.seq, bought ? { unit_price: price } : { own_rate_inr_kg: price })) close()
  }
  const remove = async () => { if (await trials.removeTrial(part.seq)) close() }
  return (
    <div className="flex min-w-0 flex-col gap-2" data-try-price={part.seq}>
      <div className="flex flex-wrap items-center gap-2">
        <Button ref={button} type="button" variant="outline" size="sm" aria-expanded={text != null} aria-controls={text != null ? id : undefined}
          onClick={() => (text != null ? close() : setText(part.price ? String(part.price.inr) : ''))}>
          <FlaskConical aria-hidden="true" />Try a price
        </Button>
        {part.trial && (
          <Button type="button" variant="ghost" size="sm" disabled={trials.busy} onClick={() => void remove()} data-remove-trial="">Remove trial</Button>
        )}
      </div>
      {text != null && (
        <form id={id} noValidate onSubmit={(event) => void apply(event)} className="flex min-w-0 flex-col gap-1.5"
          onKeyDown={(event: KeyboardEvent) => { if (event.key === 'Escape') { event.preventDefault(); close() } }}>
          <label className={LABEL} htmlFor={`${id}-price`}>{bought ? 'Trial price per piece (INR)' : 'Trial material price (INR/kg)'}</label>
          <div className="flex items-center gap-2">
            <Input id={`${id}-price`} type="number" min={0} step="any" inputMode="decimal" autoFocus value={text} className="w-[150px]"
              aria-invalid={!!wrong || undefined} aria-describedby={`${id}-note`} onFocus={(event) => event.target.select()}
              onChange={(event) => setText(event.target.value)} />
            <Button type="submit" size="sm" disabled={trials.busy}>Apply</Button>
          </div>
          <span id={`${id}-note`} className={wrong ? 'text-xs text-destructive' : NOTE}>{wrong || 'Only for you, in this tab. It is not saved.'}</span>
          {trials.error?.seq === part.seq && <ErrorBox>{trials.error.text}</ErrorBox>}
        </form>
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------------------ the line above the page

export function TrialBar() {
  const trials = useTrials()
  const box = useRef<HTMLDivElement>(null)
  const [said, setSaid] = useState('')
  if (!trials) return null
  const { count, busy, error, dropped } = trials
  const reset = () => { trials.reset(); setSaid('The estimated prices are back'); box.current?.focus() }
  return (
    <div ref={box} tabIndex={-1} className={cn('flex min-w-0 flex-col gap-2 outline-none', !count && !dropped && 'sr-only')} data-trial-bar={count}>
      {count > 0 && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg border border-primary/30 bg-primary-soft px-3.5 py-2 text-[13px]">
          <TrialMark />
          <span className="text-heading">on {num(count, 0)} part{count === 1 ? '' : 's'}</span>
          <span className={cn(NOTE, 'min-w-0 flex-[1_1_210px]')}>Only for you, in this tab. It is not saved.</span>
          {busy && <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><Spinner className="text-primary" />Working it out…</span>}
          <Button type="button" variant="outline" size="sm" onClick={reset} data-trial-reset=""><RotateCcw aria-hidden="true" />Reset all</Button>
        </div>
      )}
      {dropped && <p className={cn(NOTE, 'm-0')} role="status" data-trial-dropped="">{dropped}</p>}
      {error && error.seq == null && count > 0 && (
        <ErrorBox action={<Button type="button" variant="outline" size="xs" disabled={busy} onClick={trials.retry}>Try again</Button>}>{error.text}</ErrorBox>
      )}
      <span className="sr-only" role="status">{count ? '' : said}</span>
    </div>
  )
}
