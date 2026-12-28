// 24-Dec (owner): one view of a 2D drawing with its overall sizes in mm, as an engineering drawing shows them: thin
// extension lines, a dimension line with arrowheads and the number beside it (costDims.ts says which and where). The
// drawing itself stays an <img> (its SVG is never put into the page); the lines and numbers are drawn over the empty
// room beside it, in px, so the text has the same size for every part. The paper is white in both themes, so are the
// colours fixed. A view without known sizes (and the 3D view) is shown by its parent as before.
// 28-Dec: FullDrawing is one view as large as its box allows, for the full screen (FullScreenFrame.tsx): larger numbers and
// arrows, and the drawing's own lines kept thin (they would grow with the picture). FullView is that full screen with the
// views before and after it, FullViewButton opens it: for the 2D drawing's box and for the small views of "View design".
import { ChevronLeft, ChevronRight, Maximize2 } from 'lucide-react'
import { type RefObject, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { CostView } from '../costTypes'
import { ARROW, FONT, TAIL, type ViewDims, dimsInWords, layoutDims, readView } from './costDims'
import { svgSource } from './costShared'
import { FRAME_BUTTON, FullScreenFrame } from './FullScreenFrame'

const INK = '#1f4e79'
const FALLBACK = { width: 240, height: 240 } // before the box is measured
const LINE = 1.6 // px: the thickest line of a drawing that is shown much larger than it was written

/** The size of an element, followed as it changes. */
function useBox(box: RefObject<HTMLElement | null>) {
  const [size, setSize] = useState(FALLBACK)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const fit = () => setSize({ width: el.clientWidth || FALLBACK.width, height: el.clientHeight || FALLBACK.height })
    fit()
    if (typeof ResizeObserver === 'undefined') return // jsdom (the tests)
    const watch = new ResizeObserver(fit)
    watch.observe(el)
    return () => watch.disconnect()
  }, [box])
  return size
}

/** The picture's source when it is shown zoom times as large: its lines (1 px as written) stay at most LINE px. */
function useSource(svg: string, zoom: number) {
  const steps = Math.max(1, Math.round((zoom / LINE) * 4) / 4) // in steps: a new size does not always mean a new picture
  return useMemo(() => svgSource(steps === 1 ? svg
    : svg.replace(/stroke-width="([\d.]+)"/g, (_, width) => `stroke-width="${Number(width) / steps}"`)), [svg, steps])
}

/** An arrowhead with its point at x, y; it points to the angle (degrees, 0 = right, 90 = down). */
function Arrow({ x, y, angle }: { x: number; y: number; angle: number }) {
  return <path d={`M0,0 L${-ARROW},${-ARROW / 3} L${-ARROW},${ARROW / 3} Z`} fill={INK} stroke="none" transform={`translate(${x},${y}) rotate(${angle})`} />
}

/** textScale: how much larger than usual the numbers and arrows are. */
export function DimensionedView({ svg, label, code, dims, maxHeight, textScale = 1 }: {
  svg: string; label: string; code: string; dims: ViewDims; maxHeight: number; textScale?: number
}) {
  const box = useRef<HTMLSpanElement>(null)
  const [width, height] = [useBox(box).width / textScale, maxHeight / textScale] // laid out small, then drawn textScale as large
  const { part, image, across, up } = layoutDims(dims, width, height)
  const source = useSource(svg, (image.w * textScale) / dims.read.image.width)
  const [right, bottom] = [part.x + part.w, part.y + part.h]
  return (
    <span ref={box} className="relative block w-full overflow-hidden" style={{ height: maxHeight }} data-dims="">
      <img src={source} alt={`${label} view of ${code}, ${dimsInWords(dims)}`} draggable={false}
        className="absolute block max-w-none" style={{ left: image.x * textScale, top: image.y * textScale, width: image.w * textScale, height: image.h * textScale }} />
      <svg aria-hidden="true" width="100%" height={maxHeight} viewBox={`0 0 ${width} ${height}`} className="absolute inset-0 block" stroke={INK} strokeWidth={0.75}
        fontSize={FONT} style={{ fontVariantNumeric: 'tabular-nums' }}>
        <g data-dim="across">
          <path d={`M${part.x},${bottom + 3} V${across.y + 4} M${right},${bottom + 3} V${across.y + 4}`} />
          {across.outside ? <path d={`M${part.x - TAIL},${across.y} H${right + TAIL}`} /> : <path d={`M${part.x},${across.y} H${right}`} />}
          <Arrow x={part.x} y={across.y} angle={across.outside ? 0 : 180} />
          <Arrow x={right} y={across.y} angle={across.outside ? 180 : 0} />
          <text x={across.textX} y={across.textY} textAnchor="middle" fill={INK} stroke="none">{dims.across.text}</text>
        </g>
        {up && dims.up && (
          <g data-dim="up">
            <path d={`M${right + 3},${part.y} H${up.x + 4} M${right + 3},${bottom} H${up.x + 4}`} />
            {up.outside ? <path d={`M${up.x},${part.y - TAIL} V${bottom + TAIL}`} /> : <path d={`M${up.x},${part.y} V${bottom}`} />}
            <Arrow x={up.x} y={part.y} angle={up.outside ? 90 : -90} />
            <Arrow x={up.x} y={bottom} angle={up.outside ? -90 : 90} />
            <text x={up.textX} y={up.textY} fill={INK} stroke="none">{dims.up.text}</text>
          </g>
        )}
      </svg>
    </span>
  )
}

/** One view as large as its box (the caller gives the box its size), with its sizes when they are known. */
export function FullDrawing({ view, code, dims }: { view: CostView; code: string; dims?: ViewDims }) {
  const box = useRef<HTMLDivElement>(null)
  const { width, height } = useBox(box)
  const read = useMemo(() => (dims ? null : readView(view.svg)), [view, dims])
  // without sizes: the drawn part fills the box, the image's own margins may lie outside it
  const zoom = read ? Math.min(width / (read.w * read.scale), height / (read.h * read.scale)) * 0.96 : 1
  const source = useSource(view.svg, zoom)
  const alt = `${view.label} view of ${code}`
  return (
    <div ref={box} className="relative size-full overflow-hidden" data-full-drawing={view.key}>
      {dims ? (
        <DimensionedView svg={view.svg} label={view.label} code={code} dims={dims} maxHeight={height}
          textScale={Math.min(1.75, Math.max(1.15, Math.min(width, height) / 400))} />
      ) : read ? (
        <img src={source} alt={alt} draggable={false} className="absolute block max-w-none" style={{
          left: width / 2 - (read.left + (read.w * read.scale) / 2) * zoom, top: height / 2 - (read.top + (read.h * read.scale) / 2) * zoom,
          width: read.image.width * zoom, height: read.image.height * zoom,
        }} />
      ) : <img src={source} alt={alt} draggable={false} className="block size-full object-contain" />}
    </div>
  )
}

/** The small button over a view. */
export function FullViewButton({ view, onOpen }: { view: CostView; onOpen: (from: HTMLElement) => void }) {
  return (
    <button type="button" onClick={(e) => onOpen(e.currentTarget)} aria-label={`Full screen: ${view.label} view`} title="Full screen" data-view-full=""
      className="inline-flex size-9 flex-none items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
      <Maximize2 aria-hidden="true" className="size-4" />
    </button>
  )
}

const isTyping = (target: EventTarget | null) => target instanceof Element && !!target.closest('input, textarea, select, [contenteditable]')

/** The drawing over the whole window, with the views before and after it (the buttons, or the arrow keys). */
export function FullView({ views, shown, code, sizes, returnFocus, onShow, onClose }: {
  views: CostView[]; shown: CostView; code: string; sizes: Partial<Record<CostView['key'], ViewDims>>
  returnFocus: HTMLElement | null; onShow: (key: string) => void; onClose: () => void
}) {
  const at = views.indexOf(shown)
  const [before, after] = [views.at(at - 1)!, views[(at + 1) % views.length]]
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || isTyping(event.target)) return
      const next = event.key === 'ArrowLeft' ? before : event.key === 'ArrowRight' ? after : null
      if (!next) return
      event.preventDefault()
      onShow(next.key)
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [before, after, onShow])
  return (
    <FullScreenFrame open title={`${shown.label} view · ${code}`} onClose={onClose} returnFocus={returnFocus} actions={views.length > 1 && (
      <>
        <button type="button" className={FRAME_BUTTON} aria-label={`Previous: ${before.label} view`} title={`${before.label} view (left arrow)`} onClick={() => onShow(before.key)}>
          <ChevronLeft aria-hidden="true" className="size-5" />
        </button>
        <span className="flex-none text-[13px] whitespace-nowrap text-muted-foreground tabular-nums" aria-live="polite">
          <span className="sr-only">{shown.label} view, </span>{at + 1} of {views.length}
        </span>
        <button type="button" className={FRAME_BUTTON} aria-label={`Next: ${after.label} view`} title={`${after.label} view (right arrow)`} onClick={() => onShow(after.key)}>
          <ChevronRight aria-hidden="true" className="size-5" />
        </button>
      </>
    )}>
      <div className="size-full rounded-lg border border-border bg-white p-3">
        <FullDrawing view={shown} code={code} dims={sizes[shown.key]} />
      </div>
    </FullScreenFrame>
  )
}
