// 23-Dec (owner): a single part that is bought (a bearing, a seal, a motor ...) on the Cost Estimator: its unit price x
// the quantity, and nothing about machining. The market price for its size is filled in (else the item's recorded price
// per piece), with its label and sources beside it; a typed price goes over it. Nothing here is saved.
import { ShoppingCart } from 'lucide-react'
import { useId } from 'react'
import { Input } from '@/components/ui/input'
import type { CostPrice, CostPumpItem, CostStepReply } from '../costTypes'
import { OWN_PRICE } from './CostEstimatePanel'
import { PoleChoice, PriceUnderField } from './costPrice'
import { itemText } from './costPumpShared'
import { KpiTile, LABEL, Section, num, paise } from './costShared'

/** poles: chosen for a motor whose records do not say them (null = 4 assumed). */
export interface BoughtInputs { price: string; quantity: string; poles?: 2 | 4 | null }

/** The price, quantity and total of what is typed; null = not a usable number. */
export function boughtCost({ price, quantity }: BoughtInputs) {
  const p = price.trim() ? Number(price) : NaN
  const q = /^\s*\d+\s*$/.test(quantity) ? Number(quantity) : 0
  const unit = Number.isFinite(p) && p >= 0 ? Math.round(p * 100) / 100 : null
  return { unit, quantity: q > 0 ? q : null, total: unit != null && q > 0 ? Math.round(unit * 100) * q / 100 : null }
}

export default function CostBoughtPart({ item, price = null, polePrices = null, inputs, onInputs }: {
  item: CostPumpItem | null; price?: CostPrice | null; polePrices?: CostStepReply['pole_prices']
  inputs: BoughtInputs; onInputs: (inputs: BoughtInputs) => void
}) {
  const id = useId()
  const cost = boughtCost(inputs)
  const found = (inputs.poles && polePrices?.[inputs.poles]) || price
  const used = cost.unit == null ? null : found && cost.unit === found.inr ? found : OWN_PRICE(cost.unit)
  const hint = found ? 'Type your own price over it' : 'No price is known: type yours'
  return (
    <Section id="bought" step={2} icon={ShoppingCart} title="Bought part" note={item ? itemText(item) : 'The price you pay for one piece'}>
      <div className="grid grid-cols-1 items-start gap-3 @min-[520px]:grid-cols-2 @min-[900px]:grid-cols-4" data-bought-part="">
        <div className="flex min-w-0 flex-col gap-1.5">
          <label className={LABEL} htmlFor={`${id}-price`}>Unit price (INR)</label>
          <Input id={`${id}-price`} type="number" min="0" step="any" inputMode="decimal" value={inputs.price}
            aria-describedby={`${id}-hint`} onChange={(event) => onInputs({ ...inputs, price: event.target.value })} />
          <span id={`${id}-hint`} className="text-xs font-normal text-muted-foreground">{hint}</span>
          <PriceUnderField price={used} auto={found} what={item?.name ?? 'this part'}
            onReset={() => onInputs({ ...inputs, price: String(found?.inr ?? '') })} />
        </div>
        <label className={LABEL} htmlFor={`${id}-quantity`}>
          Quantity
          <Input id={`${id}-quantity`} type="number" min="1" step="1" inputMode="numeric" value={inputs.quantity}
            onChange={(event) => onInputs({ ...inputs, quantity: event.target.value })} />
        </label>
        <div className="flex flex-col gap-3 @min-[900px]:col-span-2">
          <KpiTile label="Total" strong value={paise(cost.total)}
            sub={cost.total == null ? undefined : `${paise(cost.unit)} × ${num(cost.quantity, 0)}`}
            missing={cost.unit == null ? 'type the unit price' : cost.quantity == null ? 'type a whole number of pieces' : undefined} />
          {polePrices && <PoleChoice value={inputs.poles ?? null} onChoose={(poles) => onInputs({ ...inputs, poles, price: String(polePrices[poles].inr) })} />}
        </div>
      </div>
    </Section>
  )
}
