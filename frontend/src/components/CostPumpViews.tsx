// 28-Dec (owner: "show 2D and 3D as options; a click opens a new page with the image and its sizes; the spares the same"):
// what the full pump and each of its parts share on the Cost Estimator:
//   ViewChoice    the small page with two big cards, "2D drawing" and "3D model"
//   ViewSwitch    2D / 3D at the top of those pages; it takes the place of the page shown, so Back needs one press
//   PictureAndCost  the picture with the cost box beside it (below it on a narrow screen)
//   CostBox       the estimated cost in short: tiles, then plain lines
//   Fold          a closed box for what is longer ("Cost details", "Change material or price")
import { Box, ChevronDown, type LucideIcon, PenTool } from 'lucide-react'
import { type ReactNode, useId, useState } from 'react'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { CostView } from '../costTypes'
import { askAbout } from '../pageHelpClick'
import { Link, type PumpDraw, useRouter } from '../router'
import { BIG_BUTTON, PICTURE, cameFrom } from './costPumpShared'
import { NOTE, svgSource } from './costShared'

const DRAWS: { draw: PumpDraw; name: string; note: string; icon: LucideIcon; view: CostView['key'] }[] = [
  { draw: '2d', name: '2D drawing', note: 'Front, top and side views with the sizes in mm', icon: PenTool, view: 'front' },
  { draw: '3d', name: '3D model', note: 'Turn it and zoom in to see it from every side', icon: Box, view: 'iso' },
]
/** The name of a 2D or 3D page, as its card, its switch and the path say it. */
export const drawName = (draw: PumpDraw) => DRAWS.find((d) => d.draw === draw)!.name

/** views = null: still being read; a drawing without the view shows the card's sign instead. */
export function ViewChoice({ views, to }: { views: CostView[] | null; to: (draw: PumpDraw) => string }) {
  return (
    <div className="grid grid-cols-1 gap-4 @min-[640px]:grid-cols-2" data-view-choice="">
      {DRAWS.map(({ draw, name, note, icon: Icon, view }) => {
        const picture = views?.find((v) => v.key === view)
        return (
          <Link key={draw} to={to(draw)} state={cameFrom()} className={BIG_BUTTON} data-view-go={draw}>
            <span className="flex items-center gap-2 text-[17px] font-semibold text-heading"><Icon aria-hidden="true" className="size-5 text-primary" />{name}</span>
            <span className={NOTE}>{note}</span>
            {picture ? <img src={svgSource(picture.svg)} alt="" className={cn(PICTURE, 'h-[240px]')} />
              : views ? <span className="flex h-[240px] items-center justify-center rounded-lg border border-dashed border-border"><Icon aria-hidden="true" className="size-14 text-faint" /></span>
                : <Skeleton className="h-[240px] w-full rounded-lg" />}
          </Link>
        )
      })}
    </div>
  )
}

/** What stands right of a page's title; on a narrow screen it has its own line under it. */
export const ASIDE = 'flex basis-full flex-wrap items-center gap-x-3 gap-y-2 @min-[640px]:basis-auto'

export function ViewSwitch({ draw, to }: { draw: PumpDraw; to: (draw: PumpDraw) => string }) {
  const { state } = useRouter() // the page keeps what lies behind it
  return (
    <nav aria-label="2D or 3D" className="flex rounded-lg border border-border bg-muted p-1" data-view-switch={draw}>
      {DRAWS.map(({ draw: key, name, icon: Icon }) => (
        <Link key={key} to={to(key)} replace state={state} aria-current={key === draw ? 'page' : undefined}
          className={cn('inline-flex min-h-9 items-center gap-1.5 rounded-md px-3 text-[13px] font-medium no-underline! focus-visible:outline-2 focus-visible:outline-ring',
            key === draw ? 'bg-card text-primary! shadow-sm' : 'text-muted-foreground! hover:text-foreground!')}>
          <Icon aria-hidden="true" className="size-4" />{name}
        </Link>
      ))}
    </nav>
  )
}

/** The picture's column must never be a container of its own (@container): beside the cost box, Chrome and Edge then do not
 *  make this row taller when the picture grows, and what is under it lies across the picture (28-Dec). So everything in
 *  it asks for the room of the whole page. roomy = the picture needs a wide column (the 3D model with its parts list
 *  beside it): the cost box goes under it sooner. */
export function PictureAndCost({ children, cost, roomy = false }: { children: ReactNode; cost: ReactNode; roomy?: boolean }) {
  return (
    <div className={cn('grid min-w-0 grid-cols-1 items-start gap-4',
      roomy ? '@min-[1000px]:grid-cols-[minmax(0,1fr)_270px]' : '@min-[820px]:grid-cols-[minmax(0,1fr)_270px]')}>
      <div className="flex min-w-0 flex-col gap-3">{children}</div>
      {cost}
    </div>
  )
}

export function CostBox({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <aside aria-label="Estimated cost" data-cost-box="" className={cn('flex min-w-0 flex-col gap-3 rounded-lg border border-border px-3.5 py-3', className)}>
      {children}
    </aside>
  )
}

export function CostLines({ lines }: { lines: [string, string][] }) {
  return (
    <dl className="m-0 flex flex-col gap-1.5 text-[13px]">
      {lines.map(([label, value]) => (
        <div key={label} className="flex flex-wrap items-baseline justify-between gap-x-3" {...askAbout({ name: label, value })}>
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="m-0 font-semibold text-heading tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Closed until it is clicked; startOpen only for something the person has to fill in. */
export function Fold({ id, icon: Icon, title, note, startOpen = false, children }: {
  id: string; icon: LucideIcon; title: string; note: string; startOpen?: boolean; children: ReactNode
}) {
  const [open, setOpen] = useState(startOpen)
  const boxId = useId()
  return (
    <Card className="flex min-w-0 flex-col gap-4 px-5 py-3 max-[760px]:px-3.5" data-fold={id}>
      <button type="button" aria-expanded={open} aria-controls={open ? boxId : undefined} onClick={() => setOpen(!open)}
        className="flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-md border-0 bg-transparent p-0 text-left text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
        <Icon aria-hidden="true" className="size-[18px] flex-none text-primary" />
        <span className="min-w-0 flex-1">
          <span className="block text-[14px] font-semibold text-heading">{title}</span>
          <span className={cn(NOTE, 'block')}>{note}</span>
        </span>
        <ChevronDown aria-hidden="true" className={cn('size-5 flex-none text-muted-foreground transition-transform', open && 'rotate-180')} />
      </button>
      {open && <div id={boxId} className="flex min-w-0 flex-col gap-4 pb-1.5">{children}</div>}
    </Card>
  )
}
