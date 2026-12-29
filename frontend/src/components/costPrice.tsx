// 23-Dec (owner: "a price people can trust"), 28-Dec (owner: no labels beside a price, "it is confusing"): a price of the
// Cost Estimator is only its number. What stands beside it:
//   PriceNotes      an assumption that changes what the number means ("nearest size: 6206", "4-pole assumed")
//   PriceLine       a part's material price per kg, "Trial price" while one is tried, and the notes
//   PriceUnderField under a price field: the notes, the way back to the found price and the staff's way to the Part prices
//   MachineRatesLink  the same way for the machine rates of a route
// Where a price came from and its earlier prices are on the Part prices page (PriceListPage.tsx, staff).
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { CostPrice, CostPumpPart, CostRouteOperation } from '../costTypes'
import { priceListPath, priceRowPath } from '../priceListApi'
import { Link } from '../router'
import { useStaff } from '../staff'
import { TrialMark } from './CostTrial'
import { cameFrom } from './costPumpShared'
import { LABEL, paise } from './costShared'

const OpenInList = ({ to }: { to: string }) => (
  <Link to={to} state={cameFrom()} data-open-price-list=""
    className="text-xs font-medium text-primary! focus-visible:outline-2 focus-visible:outline-ring">Open in Part prices</Link>
)

/** Staff only: to the rows of a route's machine rates (one of them: to that row). */
export function MachineRatesLink({ operations }: { operations: Pick<CostRouteOperation, 'rate_list'>[] }) {
  const staff = useStaff()
  const rows = operations.flatMap((op) => op.rate_list ?? [])
  if (!staff || !rows.length) return null
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      Machine rates per hour <OpenInList to={rows.length === 1 ? priceRowPath(rows[0]) : priceListPath('', 'machine_rate')} />
    </span>
  )
}

/** What must be read beside the price: another size, an assumption. */
export function PriceNotes({ price, className }: { price: CostPrice; className?: string }) {
  if (!price.notes.length) return null
  return <span className={cn('text-xs leading-snug text-muted-foreground [overflow-wrap:anywhere]', className)} data-price-notes="">{price.notes.join('; ')}</span>
}

/** Beside a part's cost; nothing for a bought part whose price is just its cost. */
export function PriceLine({ part, className }: { part: CostPumpPart; className?: string }) {
  const { price } = part
  const made = part.make_or_buy === 'make'
  if (!price || !(made || part.trial || price.notes.length)) return null
  return (
    <span className={cn('flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground', className)} data-part-price="">
      {made && <span className="tabular-nums">Material {paise(price.inr)}/kg</span>}
      {part.trial && <TrialMark />}
      <PriceNotes price={price} />
    </span>
  )
}

/** Under a price field: its notes, the way back from a typed price to the found one, and for staff its row in the Part prices. */
export function PriceUnderField({ price, auto, disabled, onReset }: {
  price: CostPrice | null | undefined; auto?: CostPrice | null; disabled?: boolean; onReset: () => void
}) {
  const row = useStaff() ? price?.list : null // a typed price has no row
  const other = auto && (!price || price.kind !== auto.kind || price.inr !== auto.inr) ? auto : null
  if (!price?.notes.length && !other && !row) return null
  return (
    <div className="flex min-w-0 flex-col items-start gap-1.5" data-price-line="">
      {price && <PriceNotes price={price} />}
      {other && (
        <Button type="button" variant="outline" size="xs" disabled={disabled} onClick={onReset} data-price-reset="">
          {price ? 'Go back to' : 'Use'} {paise(other.inr)}
        </Button>
      )}
      {row && <OpenInList to={priceRowPath(row)} />}
    </div>
  )
}

/** The poles of a motor whose records do not say them: 4 is assumed (the price's note says so) until one is chosen. */
export function PoleChoice({ value, disabled, onChoose }: { value: 2 | 4 | null; disabled?: boolean; onChoose: (poles: 2 | 4) => void }) {
  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-1 border-0 p-0" data-pole-choice="">
      <legend className={cn(LABEL, 'mb-1 p-0')}>Motor poles</legend>
      <div className="flex flex-wrap gap-2">
        {([2, 4] as const).map((n) => (
          <Button key={n} type="button" variant={value === n ? 'default' : 'outline'} aria-pressed={value === n} disabled={disabled}
            onClick={() => { if (value !== n) onChoose(n) }}>{n}-pole</Button>
        ))}
      </div>
    </fieldset>
  )
}
