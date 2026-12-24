// 24-Dec (owner): one view of a 2D drawing with its overall sizes in mm, as an engineering drawing shows them: thin
// extension lines, a dimension line with arrowheads and the number beside it (costDims.ts says which and where). The
// drawing itself stays an <img> (its SVG is never put into the page); the lines and numbers are drawn over the empty
// room beside it, in px, so the text has the same size for every part. The paper is white in both themes, so are the
// colours fixed. A view without known sizes (and the 3D view) is shown by its parent as before.
import { useLayoutEffect, useRef, useState } from 'react'
import { ARROW, FONT, TAIL, type ViewDims, dimsInWords, layoutDims } from './costDims'
import { svgSource } from './costShared'

const INK = '#1f4e79'
const FALLBACK_WIDTH = 240 // before the box is measured

/** An arrowhead with its point at x, y; it points to the angle (degrees, 0 = right, 90 = down). */
function Arrow({ x, y, angle }: { x: number; y: number; angle: number }) {
  return <path d={`M0,0 L${-ARROW},${-ARROW / 3} L${-ARROW},${ARROW / 3} Z`} fill={INK} stroke="none" transform={`translate(${x},${y}) rotate(${angle})`} />
}

export function DimensionedView({ svg, label, code, dims, maxHeight, shrink }: {
  svg: string; label: string; code: string; dims: ViewDims; maxHeight: number; shrink?: boolean
}) {
  const box = useRef<HTMLSpanElement>(null)
  const [width, setWidth] = useState(FALLBACK_WIDTH)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const fit = () => setWidth(el.clientWidth || FALLBACK_WIDTH)
    fit()
    if (typeof ResizeObserver === 'undefined') return // jsdom (the tests)
    const watch = new ResizeObserver(fit)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const { height, part, image, across, up } = layoutDims(dims, width, maxHeight, shrink)
  const [right, bottom] = [part.x + part.w, part.y + part.h]
  return (
    <span ref={box} className="relative block w-full overflow-hidden" style={{ height }} data-dims="">
      <img src={svgSource(svg)} alt={`${label} view of ${code}, ${dimsInWords(dims)}`} draggable={false}
        className="absolute block max-w-none" style={{ left: image.x, top: image.y, width: image.w, height: image.h }} />
      <svg aria-hidden="true" width={width} height={height} className="absolute inset-0 block" stroke={INK} strokeWidth={0.75}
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
