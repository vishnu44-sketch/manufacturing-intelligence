// 10-Dec: the Cost Estimator's product link of a part: its item master row (description, item group, category, HSN)
// and "Used in" - the finished products whose bill of materials contains it, with their family / category. The
// products come from the SYNTHETIC demo BOM (the Material planning demo): always marked "Simulated", never shown as
// engineering data. A part in no demo BOM says "Not in the demo BOM"; when the demo BOM can't be read the page says
// the product link is not available (the rest of the page works as before).
//   usedInSummary(part)  the card's one line: "Coolant pump CP-166-3A +2 more · Coolant pumps"
//   UsedInLine           that line with its label (the part cards, the cost breakdown)
//   ProductLinkDetails   everything, for the chosen part
import { Factory } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import type { CostPart, CostUsedInProduct } from '../costTypes'
import { CAPTION, NOTE, num } from './costShared'

/** A product's name without its rating: "Coolant pump CP-166-3A 7.5kW (415V 50Hz)" -> "Coolant pump CP-166-3A". */
export function shortProductName(description: string): string {
  const short = description.replace(/\s+\d+(?:\.\d+)?\s*kW\b.*$/i, '').trim()
  return short || description
}

/** The categories (else families) of the products, each once, in their order. */
function categoriesOf(products: CostUsedInProduct[]): string[] {
  return [...new Set(products.map((p) => p.category || p.family || '').filter(Boolean))]
}

/** The card's line about the products, or '' when there is nothing to say (no item code). */
export function usedInSummary(part: CostPart): string {
  const used = part.used_in
  if (!used || used.status === 'none') return ''
  if (used.status === 'not_in_bom') return 'Not in the demo BOM'
  if (used.status === 'unavailable') return 'Product link not available right now'
  const [first, ...rest] = used.products
  if (!first) return 'Not in the demo BOM'
  const more = rest.length ? ` +${rest.length} more` : ''
  const categories = categoriesOf(used.products)
  return `${shortProductName(first.description)}${more}${categories.length ? ` · ${categories.join(', ')}` : ''}`
}

/** Words of the link for the part search (product codes, names, families, categories, item group). */
export function productLinkText(part: CostPart): string {
  const products = part.used_in?.status === 'linked' ? part.used_in.products : []
  return [
    part.item_master?.item_group ?? '',
    ...products.map((p) => `${p.product_code} ${p.description} ${p.family ?? ''} ${p.category ?? ''}`),
  ].join(' ')
}

/** "Used in: …" in one line (with a small "Simulated" mark when it names products). */
export function UsedInLine({ part, className }: { part: CostPart; className?: string }) {
  const text = usedInSummary(part)
  if (!text) return null
  const linked = part.used_in?.status === 'linked'
  return (
    <span className={cn('flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs', className)} data-used-in={part.used_in?.status}
      title={linked ? part.used_in?.text : undefined}>
      <span className={linked ? 'text-foreground' : 'text-muted-foreground'}>
        {linked && <span className="font-medium text-heading">Used in: </span>}{text}
      </span>
      {linked && <Badge variant="warning" className="px-1.5 py-0 text-[10.5px]">Simulated</Badge>}
    </span>
  )
}

function ItemMaster({ part }: { part: CostPart }) {
  const master = part.item_master
  if (!master) {
    return (
      <p className={cn(NOTE, 'm-0')} data-item-master="none">
        {part.item_master_read === false
          ? "The item master can't be read right now."
          : `${part.product_code} is not in the item master.`}
      </p>
    )
  }
  const facts = [
    master.item_group,
    master.category ? `category ${master.category}` : 'no product category',
    master.hsn_code ? `HSN ${master.hsn_code}` : '',
  ].filter(Boolean)
  return (
    <p className="m-0 text-[12.5px] text-foreground" data-item-master="">
      <span className="font-semibold text-heading">Item master:</span> {master.description || part.product_code}
      {facts.length > 0 && <span className="text-muted-foreground"> · {facts.join(' · ')}</span>}
    </p>
  )
}

/** The chosen part's product link in full: the item master row and every product that uses it. */
export function ProductLinkDetails({ part }: { part: CostPart }) {
  const used = part.used_in
  if (!used && part.item_master === undefined) return null // an older server: no link at all
  const products = used?.status === 'linked' ? used.products : []
  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-border bg-muted/40 px-3.5 py-3" data-product-link="">
      <ItemMaster part={part} />
      {used && used.status !== 'none' && (
        <div className="flex min-w-0 flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <Factory aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
            <span className={CAPTION}>Used in</span>
            <Badge variant="warning" className="text-[11px]">Simulated · {used.source || 'synthetic demo BOM'}</Badge>
          </div>
          {products.length > 0 ? (
            <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={`Products that use ${part.product_code}`}>
              {products.map((p) => (
                <li key={p.product_code} className="min-w-0 text-[12.5px] leading-snug" data-used-in-product={p.product_code}>
                  <span className="font-semibold text-heading tabular-nums">{p.product_code}</span>{' '}
                  <span className="text-foreground [overflow-wrap:anywhere]">{p.description}</span>
                  <span className="text-muted-foreground">
                    {' · '}{[p.family, p.category].filter(Boolean).join(' / ') || 'no family'}
                    {' · '}{num(p.qty_per_unit, 3)}{p.uom ? ` ${p.uom}` : ''} per unit (with scrap)
                    {p.path.length > 0 && <> · via {p.path.join(' › ')}</>}
                    {p.from_date && <> · from {p.from_date}</>}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
          <p className={cn(NOTE, 'm-0')} data-used-in-note="">{used.text}</p>
        </div>
      )}
    </div>
  )
}
