// 10-Dec: the Cost Estimator's product link of a part: "Used in" - the finished products whose bill of materials
// contains it, with their family / category (18-Dec owner rule: no demo words).
// 22-Dec redesign (owner: "no walls of text"): the old item-master line and the long dot-separated product list are
// gone. Now:
//   usedInSummary(part)  the card's short line: "Used in 3 products · 2 families"
//   UsedInLine           that line (the part cards)
//   ProductUsage         the chosen part's "Where this part is used": KPI tiles (products, families, quantity per
//                        unit), a bar chart of the products by family (a bar's click filters the table = drill down)
//                        and, only behind "Show the N products", a compact paged table (no routing codes).
// A part in no BOM says so; when the BOM can't be read: "Data unavailable - <reason>" (the rest of the page works).
import { Factory } from 'lucide-react'
import { useId, useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import type { CostPart, CostUsedInProduct } from '../costTypes'
import { type CostChartSpec, ChartCard, FoldButton, KpiTile, NUM, Section, TILE_GRID, num } from './costShared'

/** A product's name without its rating: "Coolant pump CP-166-3A 7.5kW (415V 50Hz)" -> "Coolant pump CP-166-3A". */
export function shortProductName(description: string): string {
  const short = description.replace(/\s+\d+(?:\.\d+)?\s*kW\b.*$/i, '').trim()
  return short || description
}

/** The family a product is counted under: its category, else its family. */
const familyOf = (p: CostUsedInProduct) => p.category || p.family || 'No family'

/** The families of the products, each once, in their order. */
function familiesOf(products: CostUsedInProduct[]): string[] {
  return [...new Set(products.map(familyOf))]
}

const plural = (n: number, one: string, many: string) => `${num(n, 0)} ${n === 1 ? one : many}`

/** The card's line about the products, or '' when there is nothing to say (no item code). */
export function usedInSummary(part: CostPart): string {
  const used = part.used_in
  if (!used || used.status === 'none') return ''
  if (used.status === 'not_in_bom' || (used.status === 'linked' && !used.products.length)) return 'Not in the BOM'
  if (used.status === 'unavailable') return 'Product link not available right now'
  const families = familiesOf(used.products)
  const family = families.length === 1 ? families[0] : plural(families.length, 'family', 'families')
  return `Used in ${plural(used.products.length, 'product', 'products')} · ${family}`
}

/** Words of the link for the part search (product codes, names, families, categories, item group). */
export function productLinkText(part: CostPart): string {
  const products = part.used_in?.status === 'linked' ? part.used_in.products : []
  return [
    part.item_master?.item_group ?? '',
    ...products.map((p) => `${p.product_code} ${p.description} ${p.family ?? ''} ${p.category ?? ''}`),
  ].join(' ')
}

/** "Used in 3 products · 2 families" in one line. */
export function UsedInLine({ part, className }: { part: CostPart; className?: string }) {
  const text = usedInSummary(part)
  if (!text) return null
  const linked = part.used_in?.status === 'linked' && part.used_in.products.length > 0
  return (
    <span className={cn('flex min-w-0 items-center gap-1.5 text-xs', linked ? 'text-foreground' : 'text-muted-foreground', className)}
      data-used-in={part.used_in?.status}>
      <Factory aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
      <span className="truncate">{text}</span>
    </span>
  )
}

const TOP_FAMILIES = 8
const OTHER = '__other__'
const PAGE = 10

/** The products per family, biggest first; past the top 8 the rest fold into "Other". */
export function familyChart(products: CostUsedInProduct[]): CostChartSpec {
  const counts = new Map<string, number>()
  for (const p of products) counts.set(familyOf(p), (counts.get(familyOf(p)) ?? 0) + 1)
  const sorted = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const top = sorted.slice(0, TOP_FAMILIES)
  const rest = sorted.slice(TOP_FAMILIES).reduce((s, [, n]) => s + n, 0)
  const rows = rest ? [...top, ['Other families', rest] as [string, number]] : top
  return {
    key: 'families', type: 'bars', title: 'Products by family', unit: 'count', basis: 'estimated', horizontal: true, stacked: false,
    categories: rows.map(([name]) => name), keys: rows.map(([name], i) => (rest && i === rows.length - 1 ? OTHER : name)),
    series: [{ name: 'Products', basis: 'estimated', values: rows.map(([, n]) => n) }],
  }
}

/** The quantity per product unit as "1.04 EA" or "1.04 – 2.08 EA". */
function qtyRange(products: CostUsedInProduct[]): string {
  const qty = products.map((p) => p.qty_per_unit).filter((q) => Number.isFinite(q))
  if (!qty.length) return ''
  const units = [...new Set(products.map((p) => p.uom).filter(Boolean))]
  const unit = units.length === 1 ? ` ${units[0]}` : ''
  const low = Math.min(...qty)
  const high = Math.max(...qty)
  return low === high ? `${num(low, 3)}${unit}` : `${num(low, 3)} – ${num(high, 3)}${unit}`
}

function ProductTable({ products, code }: { products: CostUsedInProduct[]; code: string }) {
  const [page, setPage] = useState(0)
  const pages = Math.max(1, Math.ceil(products.length / PAGE))
  const at = Math.min(page, pages - 1)
  const shown = products.slice(at * PAGE, at * PAGE + PAGE)
  const later = products.some((p) => p.from_date)
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="overflow-x-auto rounded-lg border border-border">
        <Table aria-label={`Products that use ${code}`} className="text-[12.5px]">
          <TableHeader>
            <TableRow>
              <TableHead>Product</TableHead>
              <TableHead>Name</TableHead>
              <TableHead>Family</TableHead>
              <TableHead className="text-right">Qty / unit</TableHead>
              {later && <TableHead>Used from</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((p) => (
              <TableRow key={p.product_code} data-used-in-product={p.product_code}>
                <TableCell className="font-medium whitespace-nowrap text-heading tabular-nums">{p.product_code}</TableCell>
                <TableCell title={p.description}>{shortProductName(p.description)}</TableCell>
                <TableCell>{familyOf(p)}</TableCell>
                <TableCell className={NUM}>{num(p.qty_per_unit, 3)}{p.uom ? ` ${p.uom}` : ''}</TableCell>
                {later && <TableCell className="whitespace-nowrap">{p.from_date ?? 'now'}</TableCell>}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {pages > 1 && (
        <div className="flex items-center gap-2 text-xs text-muted-foreground" data-used-in-pages="">
          <Button type="button" variant="outline" size="xs" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</Button>
          <span className="tabular-nums">Page {at + 1} of {pages}</span>
          <Button type="button" variant="outline" size="xs" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</Button>
        </div>
      )}
    </div>
  )
}

/** The chosen part's "Where this part is used" section (null for a part without an item code / an older server). */
export function ProductUsage({ part }: { part: CostPart }) {
  const used = part.used_in
  const products = useMemo(() => (used?.status === 'linked' ? used.products : []), [used])
  const chart = useMemo(() => (products.length ? familyChart(products) : null), [products])
  const [open, setOpen] = useState(false)
  const [family, setFamily] = useState('') // '' = every family; else the family picked on the chart
  const id = useId()
  if (!used || used.status === 'none') return null

  const note = `The finished products whose bill of materials contains ${part.product_code}`
  if (used.status === 'unavailable') {
    return (
      <Section id="usage" icon={Factory} title="Where this part is used" note={note}>
        <KpiTile label="Used in" missing="the bill of materials can't be read right now" />
      </Section>
    )
  }
  if (!products.length) {
    return (
      <Section id="usage" icon={Factory} title="Where this part is used" note={note}>
        <div className={TILE_GRID}>
          <KpiTile label="Used in" value="0 products" sub="Not in the BOM of any finished product" />
        </div>
      </Section>
    )
  }

  const families = familiesOf(products)
  const later = products.filter((p) => p.from_date).length
  const top = chart?.type === 'bars' ? chart : null
  const inFamily = family === OTHER
    ? products.filter((p) => !(top?.keys ?? []).slice(0, TOP_FAMILIES).includes(familyOf(p)))
    : family ? products.filter((p) => familyOf(p) === family) : products
  const familyName = family === OTHER ? 'other families' : family

  function pick(key: string) {
    setFamily(key)
    setOpen(true)
  }

  return (
    <Section id="usage" icon={Factory} title="Where this part is used" note={note}>
      <div className={TILE_GRID}>
        <KpiTile label="Used in" value={plural(products.length, 'product', 'products')}
          sub={later ? `${num(later, 0)} from a later BOM revision` : 'finished products'} />
        <KpiTile label="Product families" value={num(families.length, 0)}
          sub={families.length === 1 ? families[0] : `largest: ${top?.categories[0] ?? families[0]}`} />
        <KpiTile label="Quantity per unit" value={qtyRange(products) || '-'} sub="per product unit, with scrap" />
      </div>
      <ChartCard title="Products by family" chart={chart} height={Math.max(140, Math.min(9, top?.categories.length ?? 1) * 30 + 30)}
        onPick={pick} />
      <span className="-mt-2 text-xs text-muted-foreground">Click a bar to see that family's products.</span>
      <div className="flex flex-wrap items-center gap-2">
        <FoldButton open={open} controls={`${id}-products`} onToggle={() => setOpen(!open)}
          what={`the ${plural(inFamily.length, 'product', 'products')}${family ? ` of ${familyName}` : ''}`} />
        {family && (
          <Button type="button" variant="ghost" size="sm" onClick={() => setFamily('')} data-used-in-clear="">
            Show every family
          </Button>
        )}
      </div>
      {open && (
        <div id={`${id}-products`}>
          <ProductTable key={family} products={inFamily} code={part.product_code} />
        </div>
      )}
    </Section>
  )
}
