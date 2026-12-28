// 22-Dec: the Cost Estimator's "View design" (owner: "a button to show that STEP file as the design - the design comes
// from the STEP file, so show the STEP file again as the design"). The button sits in the 2D drawing box of the chosen
// part or upload; it opens a popup with the part's 3D model that turns, zooms and pans with the mouse or a finger
// (charts/MeshViewer.tsx, three.js, loaded only when the popup opens):
//   - Front / Top / Side / 3D / Reset view buttons and "Download image" (a PNG of the view as it is now); a button turns
//     the model smoothly to its view (instant with less motion); the view's name sits top-left in the drawing ("Front
//     view" ..., "Free view" once the model is turned by hand; read out by screen readers), an X / Y / Z sign bottom-left;
//   - the part's size (L x W x H mm) and its faces (all, flat, round) as small tiles; a "Details" toggle (closed).
//   - 28-Dec: "Show sizes" (length, width and height in mm on the model) and "Cut view" (the part cut open; how deep and
//     from which side under the picture), both off at first and both in the PNG. "Reset view" also puts the cut back to
//     where it started, but leaves it on. DesignMarks holds these buttons; the full pump's page has them too.
//   - 28-Dec (owner: "add a full screen button"): the button beside "Download image" opens the model with all its buttons
//     full screen (FullScreenFrame.tsx); it stays the same canvas, turned, cut and marked as it was. The popup's small 2D
//     views have the button too.
// An upload's file is sent again (POST /api/cost/mesh). When no 3D
// model can be shown, the popup shows the 2D drawing's views when there are any (with the reason), else "Design view
// unavailable - <reason>". A shadcn-style dialog (Radix): Esc, the X or a click outside closes it; every button is
// focusable and at least 44 px high.
import * as AlertDialogPrimitive from '@radix-ui/react-alert-dialog'
import { Box, Download, Maximize2, RotateCcw, RulerDimensionLine, X } from 'lucide-react'
import { type ReactNode, Suspense, lazy, useEffect, useCallback, useMemo, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import type { DesignView, MeshViewerHandle, ModelFaultKind } from '../charts/MeshViewer'
import { partCut } from '../charts/cutState'
import { roundAlong, sizeLabels, sizesInWords } from '../charts/modelSizes'
import { costApi } from '../costApi'
import type { CostMesh, CostMeshReply, CostView } from '../costTypes'
import { DimensionedView, FullView, FullViewButton } from './CostDimView'
import { type Size3, viewSizes } from './costDims'
import { CAPTION, DetailsToggle, KpiTile, num, svgSource } from './costShared'
import type { Subject } from './CostPartPicker'
import { CutButton, CutControl } from './CutControl'
import { FullScreenFrame } from './FullScreenFrame'

export const MeshViewer = lazy(() => import('../charts/MeshViewer'))

const VIEWS: [DesignView, string][] = [['front', 'Front'], ['top', 'Top'], ['side', 'Side'], ['iso', '3D']]
type ShownView = DesignView | 'free'
const VIEW_NAMES: Record<ShownView, string> = {
  front: 'Front view', top: 'Top view', side: 'Side view', iso: '3D view', free: 'Free view',
}
export const TARGET = 'h-11 min-w-11'
/** The column round a model's buttons and picture in full screen: it asks for its own room, no longer for the page's, and
 *  scrolls when the window is too low for all of it (a phone on its side). */
export const FULL_COLUMN = '@container h-full overflow-y-auto max-sm:pb-[72px]'
/** The picture's height there: what the buttons leave. */
export const FULL_PICTURE = 'min-h-[260px] flex-1'
/** What stands under it leaves the corner to the page assistant's round button (on a phone the column's end does). */
export const FULL_UNDER = 'sm:pr-[72px]'

/** How the design of a subject is asked for: an uploaded file is sent again; null without a file (typed geometry). */
export function designSource(subject: Subject): { load: () => Promise<CostMeshReply>; code: string } | null {
  if (subject.kind !== 'step' || !subject.file) return null
  const file = subject.file
  return { load: () => costApi.meshOfFile(file, subject.productCode || undefined), code: subject.productCode || file.name }
}

const lower = (text: string) => text.replace(/\.$/, '').replace(/^./, (c) => c.toLowerCase())

/** The "View design" button and its popup (nothing when the subject has no STEP file). */
export function DesignViewButton({ subject, views, size }: { subject: Subject; views: CostView[]; size: Size3 | null }) {
  const [open, setOpen] = useState(false)
  const source = designSource(subject)
  if (!source) return null
  return (
    <>
      <Button type="button" variant="outline" className={cn(TARGET, 'self-start gap-2')} onClick={() => setOpen(true)}
        data-design-open="">
        <Box aria-hidden="true" className="size-4" />View design
      </Button>
      {open && <DesignPopup code={source.code} load={source.load} views={views} size={size} onClose={() => setOpen(false)} />}
    </>
  )
}

/** The view a model is shown in, its buttons' actions and the PNG (the popup's, and the full pump's page). */
export function useDesignViews(code: string) {
  const viewer = useRef<MeshViewerHandle | null>(null)
  const [view, setView] = useState<ShownView>('iso')
  const show = (key: DesignView) => { setView(key); viewer.current?.show(key) }
  const reset = () => { setView('iso'); viewer.current?.reset() }
  const free = () => setView('free')
  const download = () => {
    const url = viewer.current?.snapshot()
    if (!url) return
    const link = document.createElement('a')
    link.href = url
    link.download = `${code.replace(/[^A-Za-z0-9._-]+/g, '_')}-design-${view}.png`
    document.body.appendChild(link)
    link.click()
    link.remove()
  }
  return { viewer, view, show, reset, free, download }
}

/** Front / Top / Side / 3D / Reset view, then the page's own buttons, then Download image. */
export function DesignToolbar({ views, onReset, full, onFull, children }: {
  views: ReturnType<typeof useDesignViews>
  /** What else goes back to its start with "Reset view". */
  onReset?: () => void
  /** The model is full screen: its button is away until it is back. */
  full: boolean
  onFull: () => void
  children?: ReactNode
}) {
  const { view, show, reset, download } = views
  return (
    <div className="flex flex-none flex-wrap items-center gap-1.5" role="toolbar" aria-label="Views">
      {VIEWS.map(([key, name]) => (
        <Button key={key} type="button" variant={view === key ? 'secondary' : 'outline'} className={TARGET}
          aria-pressed={view === key} onClick={() => show(key)} data-design-view={key}>{name}</Button>
      ))}
      <Button type="button" variant="outline" className={cn(TARGET, 'gap-1.5')} onClick={() => { reset(); onReset?.() }} data-design-reset="">
        <RotateCcw aria-hidden="true" className="size-4" />Reset view
      </Button>
      {children}
      <span className="ml-auto flex items-center gap-1.5">
        <Button type="button" variant="outline" className={cn(TARGET, 'gap-1.5')} onClick={download} data-design-download="">
          <Download aria-hidden="true" className="size-4" />Download image
        </Button>
        <Button type="button" variant="outline" className={cn(TARGET, 'px-0', full && 'hidden')} onClick={onFull} aria-label="Full screen: 3D model"
          title="Full screen" data-design-full="">
          <Maximize2 aria-hidden="true" className="size-4" />
        </Button>
      </span>
    </div>
  )
}

/** What can be shown on the model, kept together when the buttons wrap (on a phone they fill the rows with the others). */
export function DesignMarks({ children }: { children: ReactNode }) {
  return <div role="group" aria-label="Show on the model" className="contents flex-wrap items-center gap-1.5 sm:flex">{children}</div>
}

export function SizesButton({ on, disabled, onClick }: { on: boolean; disabled?: boolean; onClick: () => void }) {
  return (
    <Button type="button" variant={on ? 'secondary' : 'outline'} className={cn(TARGET, 'w-[128px] gap-1.5')} disabled={disabled} onClick={onClick}
      data-sizes-toggle={on ? 'on' : 'off'}>
      <RulerDimensionLine aria-hidden="true" className="size-4" />{on ? 'Hide sizes' : 'Show sizes'}
    </Button>
  )
}

/** In the picture's place when the browser cannot draw it; "Try again" lets the page start the 3D picture anew. */
export function ModelFault({ fault, onRetry }: { fault: ModelFaultKind; onRetry: () => void }) {
  return (
    <div data-model-fault={fault}
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg border border-dashed border-border px-3.5 py-3 text-[13px] text-foreground">
      <span role="status">
        {fault === 'off' ? '3D is switched off in this browser. Restart the browser to turn it on.' : 'The 3D picture stopped.'}
      </span>
      <Button type="button" variant="outline" className={cn(TARGET, 'gap-1.5')} onClick={onRetry} data-model-retry="">
        <RotateCcw aria-hidden="true" className="size-4" />Try again
      </Button>
    </div>
  )
}

/** The view's name in the drawing's corner. */
export function ViewName({ view }: { view: ShownView }) {
  return (
    <div aria-live="polite" data-design-view-name={view}
      className="pointer-events-none absolute top-2 left-2 rounded-md bg-card/85 px-2 py-1 text-[12px] leading-none font-semibold text-heading shadow-sm">
      {VIEW_NAMES[view]}
    </div>
  )
}

/** A single part's model with its view buttons (the popup's, and the 3D page of a pump's part). */
export function DesignStage({ mesh, code, drawing, size, onError, className = 'h-[min(56vh,460px)]' }: {
  mesh: CostMesh
  code: string
  /** The part's 2D views and its known size: the sizes on the model are then the 2D drawing's. */
  drawing: CostView[]
  size: Size3 | null
  onError: (fault: ModelFaultKind) => void
  className?: string
}) {
  const views = useDesignViews(code)
  const [sizesOn, setSizesOn] = useState(false)
  const [cut, setCut] = useState(() => partCut(mesh.bbox.size))
  const [said, setSaid] = useState('')
  const [full, setFull] = useState(false)
  const labels = useMemo(() => sizeLabels(mesh.bbox.size, { known: size, round: roundAlong(viewSizes(drawing, size)) }),
    [mesh, drawing, size?.join()]) // eslint-disable-line react-hooks/exhaustive-deps
  const showSizes = () => {
    setSizesOn(!sizesOn)
    setSaid(sizesOn || !labels ? 'The sizes are hidden' : sizesInWords(labels))
  }
  return (
    <FullScreenFrame open={full} title={`3D model · ${code}`} onClose={() => setFull(false)}>
      <div className={cn('flex min-w-0 flex-col gap-3', full && FULL_COLUMN)}>
        <DesignToolbar views={views} full={full} onFull={() => setFull(true)}
          onReset={() => setCut((now) => ({ ...partCut(mesh.bbox.size), on: now.on }))}>
          <DesignMarks>
            {labels && <SizesButton on={sizesOn} onClick={showSizes} />}
            <CutButton cut={cut} onChange={setCut} />
          </DesignMarks>
        </DesignToolbar>
        <div className={cn('relative w-full overflow-hidden rounded-xl border border-border bg-muted', full ? FULL_PICTURE : className)}>
          <div className="absolute inset-0">
            <Suspense fallback={<Skeleton className="size-full rounded-none" />}>
              <MeshViewer mesh={mesh} label={code} handle={views.viewer} sizes={sizesOn ? labels : null} cut={cut} onError={onError}
                onFree={views.free} />
            </Suspense>
          </div>
          <ViewName view={views.view} />
        </div>
        <CutControl cut={cut} onChange={setCut} className={cn('flex-none', full && FULL_UNDER)} />
        <span className="sr-only" aria-live="polite" data-design-said="">{said}</span>
      </div>
    </FullScreenFrame>
  )
}

type Asked = { reply: CostMeshReply | null; reason: string }

export function DesignPopup({ code, load, views, size, onClose }: {
  code: string
  load: () => Promise<CostMeshReply>
  views: CostView[]
  size: Size3 | null // for the 2D drawing's sizes
  onClose: () => void
}) {
  const closeButton = useRef<HTMLButtonElement>(null)
  const loadRef = useRef(load)
  const closeRef = useRef(onClose)
  useEffect(() => { closeRef.current = onClose })
  const [asked, setAsked] = useState<Asked | null>(null)
  const [fault, setFault] = useState<ModelFaultKind | null>(null)
  const [full, setFull] = useState<{ key: string; from: HTMLElement } | null>(null) // the 2D view that is open full screen
  const showFull = useCallback((key: string) => setFull((now) => now && { ...now, key }), [])

  useEffect(() => {
    let gone = false
    loadRef.current()
      .then((reply) => { if (!gone) setAsked({ reply, reason: reply.reason }) })
      .catch((err) => {
        if (gone) return
        if (err instanceof AuthError) { closeRef.current(); return }
        setAsked({ reply: null, reason: problemText(err, 'the 3D model can\'t be read right now') })
      })
    return () => { gone = true }
  }, [])

  const mesh = asked?.reply?.status === 'ok' && !fault ? asked.reply.mesh : null
  const reason = asked?.reason || ''
  const faces = asked?.reply?.faces ?? null
  const flat = asked != null && !mesh // the 2D drawing is shown
  const fullView = flat ? views.find((v) => v.key === full?.key) : undefined
  const sizes = useMemo(() => (flat ? viewSizes(views, size) : {}), [flat, views, size?.join()]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <AlertDialogPrimitive.Root open onOpenChange={(isOpen) => { if (!isOpen) onClose() }}>
      <AlertDialogPrimitive.Portal>
        <AlertDialogPrimitive.Overlay className="ui-scope fixed inset-0 z-[80] bg-overlay data-[state=open]:animate-in data-[state=open]:fade-in-0" />
        <AlertDialogPrimitive.Content role="dialog" aria-describedby={undefined} data-design-popup=""
          onOpenAutoFocus={(e) => { e.preventDefault(); closeButton.current?.focus() }}
          onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
          className="ui-scope fixed inset-0 z-[81] flex items-center justify-center p-3 sm:p-4">
          <div className={cn('flex max-h-[calc(100dvh-24px)] w-[min(880px,100%)] flex-col gap-3 overflow-y-auto rounded-2xl border border-border bg-card p-4 text-card-foreground',
            'shadow-[0_30px_70px_-30px_color-mix(in_srgb,var(--shadow-c)_60%,transparent)] motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95')}>
            <header className="flex flex-wrap items-center gap-2">
              <Box aria-hidden="true" className="size-5 text-primary" />
              <AlertDialogPrimitive.Title className="m-0 min-w-0 flex-1 text-[17px] leading-tight font-semibold text-heading [overflow-wrap:anywhere]">
                Design · {code}
              </AlertDialogPrimitive.Title>
              <AlertDialogPrimitive.Cancel asChild>
                <button ref={closeButton} type="button" aria-label="Close" title="Close (Esc)"
                  className="inline-flex size-11 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                  <X aria-hidden="true" className="size-4" />
                </button>
              </AlertDialogPrimitive.Cancel>
            </header>

            {asked == null ? (
              <Skeleton className="h-[min(56vh,460px)] w-full rounded-xl" data-design-loading="" />
            ) : mesh ? (
              <>
                <DesignStage mesh={mesh} code={code} drawing={views} size={size} onError={setFault} />
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <KpiTile label="Size (L × W × H)" value={`${mesh.bbox.size.map((v) => num(v, 1)).join(' × ')} mm`} />
                  {faces ? (
                    <>
                      <KpiTile label="Faces" value={num(faces.total, 0)} />
                      <KpiTile label="Flat faces" value={num(faces.planar, 0)} />
                      <KpiTile label="Round faces" value={num(faces.cylindrical, 0)} />
                    </>
                  ) : (
                    <KpiTile label="Faces" missing="the face counts are not known" />
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                  <span className={CAPTION}>{num(mesh.triangles, 0)} triangles</span>
                  <DetailsToggle what="the design view"
                    text="Drag to turn, scroll or pinch to zoom, right-drag or two fingers to pan. Built from the STEP file." />
                </div>
              </>
            ) : views.length || fault ? (
              <>
                {fault ? <ModelFault fault={fault} onRetry={() => setFault(null)} /> : <div className="rounded-lg border border-dashed border-border px-3.5 py-2.5 text-[13px] text-muted-foreground" role="status"
                  data-design-unavailable="3d">
                  3D model unavailable{reason ? ` - ${lower(reason)}` : ''}. The 2D drawing is shown instead.
                </div>}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {views.map((v) => {
                    const dims = sizes[v.key]
                    return (
                    <figure key={v.key} className="m-0 flex min-w-0 flex-col gap-1" data-design-2d={v.key}>
                      <div className="flex items-center justify-between gap-2">
                        <figcaption className={CAPTION}>{v.label}</figcaption>
                        <FullViewButton view={v} onOpen={(from) => setFull({ key: v.key, from })} />
                      </div>
                      {dims ? (
                        <div className="rounded-lg border border-border bg-white p-2">
                          <DimensionedView svg={v.svg} label={v.label} code={code} dims={dims} maxHeight={162} />
                        </div>
                      ) : (
                        <img src={svgSource(v.svg)} alt={`${v.label} view of ${code}`}
                          draggable={false} className="block h-[180px] w-full rounded-lg border border-border bg-white object-contain p-2" />
                      )}
                    </figure>
                    )
                  })}
                </div>
                {fullView && full && (
                  <FullView views={views} shown={fullView} code={code} sizes={sizes} returnFocus={full.from} onShow={showFull} onClose={() => setFull(null)} />
                )}
              </>
            ) : (
              <div className="flex items-center rounded-lg border border-dashed border-border px-3.5 py-6 text-[13px] text-muted-foreground"
                role="status" data-design-unavailable="all">
                Design view unavailable{reason ? ` - ${lower(reason)}` : ''}
              </div>
            )}
          </div>
        </AlertDialogPrimitive.Content>
      </AlertDialogPrimitive.Portal>
    </AlertDialogPrimitive.Root>
  )
}
