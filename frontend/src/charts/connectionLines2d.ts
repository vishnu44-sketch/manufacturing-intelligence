// 28-Dec (owner: "that line is not good"): the lines of the Knowledge graph's connections in 2D (GraphChart `around`), as
// acrossLayout.ts bends them. ECharts' own graph lines cannot be S-shaped, so they are drawn on the chart's own canvas, under the
// cards (Download PNG has them too), and follow the graph as it is moved and zoomed.
import { graphic } from 'echarts/core'
import type { Colours } from './chartOption'
import { DOT_PX, FAINT, GROW_MS, LINE_LEAST, LINE_MOST, LINE_PX, STRONG, TURN_MS, lineColours } from './connectionLook'
import type { EChartsType } from './echarts'

export interface Line2D {
  id: string // its card's
  colour: string
  points: [number, number][] // in the graph's own px, y down
}

/** A line through its points, as far as `grown` (0 to 1). */
const Curve = graphic.extendShape({
  shape: { points: [] as [number, number][], grown: 1 },
  buildPath(ctx: CanvasRenderingContext2D, { points, grown }: { points: [number, number][]; grown: number }) {
    if (!points.length || grown <= 0) return
    const far = (points.length - 1) * Math.min(1, grown)
    ctx.moveTo(points[0][0], points[0][1])
    for (let i = 1; i <= Math.floor(far); i += 1) ctx.lineTo(points[i][0], points[i][1])
    const i = Math.floor(far)
    if (i < points.length - 1 && far > i) {
      const [a, b] = [points[i], points[i + 1]]
      ctx.lineTo(a[0] + (b[0] - a[0]) * (far - i), a[1] + (b[1] - a[1]) * (far - i))
    }
  },
})

interface Drawn { curve: any; dot: any; line: Line2D }

export default class ConnectionLines2D {
  readonly drawn = new Map<string, Drawn>()
  readonly group = new graphic.Group()
  private marked: string | null = null
  private scale = 0

  constructor(private readonly chart: EChartsType) {
    this.group.silent = true
    chart.getZr().add(this.group)
    chart.on('graphRoam', this.follow)
    chart.on('rendered', this.follow)
  }

  /** The lines to draw now; grow: another view, they grow out of the middle card. */
  set(lines: Line2D[], colours: Colours, grow: boolean) {
    this.group.removeAll()
    this.drawn.clear()
    for (const line of lines) {
      const { from, to } = lineColours(line.colour, colours)
      const [[x, y], [x2, y2]] = [line.points[0], line.points[line.points.length - 1]]
      const stroke = new graphic.LinearGradient(x, y, x2, y2, [{ offset: 0, color: from }, { offset: 0.9, color: to }], true)
      const curve = new Curve({ shape: { points: line.points, grown: grow ? 0 : 1 }, z: 1, silent: true,
        style: { stroke, fill: null, lineCap: 'round', lineJoin: 'round' } } as never) as any
      const dot = new graphic.Circle({ shape: { cx: x2, cy: y2, r: DOT_PX / 2 }, z: 3, silent: true, scaleX: grow ? 0 : 1, scaleY: grow ? 0 : 1,
        originX: x2, originY: y2, style: { fill: to, stroke: colours.surface, lineWidth: 1 } }) as any
      this.group.add(curve)
      this.group.add(dot)
      this.drawn.set(line.id, { curve, dot, line })
      if (!grow) continue
      curve.animate('shape').when(GROW_MS, { grown: 1 }).start('cubicOut')
      dot.animate('').delay(GROW_MS * 0.5).when(GROW_MS / 2, { scaleX: 1, scaleY: 1 }).start('cubicOut')
    }
    this.scale = 0
    this.follow()
    this.look(false)
  }

  /** The line of this card stronger, the others lighter; null: all as usual. */
  mark(id: string | null, motion: boolean) {
    const next = id && this.drawn.has(id) ? id : null
    if (next === this.marked) return
    this.marked = next
    this.look(motion)
  }

  dispose() {
    this.chart.off?.('graphRoam', this.follow)
    this.chart.off?.('rendered', this.follow)
    this.chart.getZr()?.remove(this.group)
  }

  private look(motion: boolean) {
    for (const [id, { curve, dot }] of this.drawn) {
      const style = { lineWidth: this.wide() * (id === this.marked ? STRONG : 1), opacity: this.marked === null || id === this.marked ? 1 : FAINT }
      const soft = { style: { opacity: style.opacity } }
      if (motion) {
        curve.animateTo({ style }, { duration: TURN_MS })
        dot.animateTo(soft, { duration: TURN_MS })
      } else {
        curve.attr({ style })
        dot.attr(soft)
      }
      curve.z2 = id === this.marked ? 1 : 0
    }
  }

  /** A line's width in the graph's px, for its width on the screen. */
  private wide() {
    const scale = this.scale || 1
    return Math.min(LINE_MOST, Math.max(LINE_LEAST, LINE_PX * scale)) / scale
  }

  /** Where the graph is on the canvas now. */
  private readonly follow = () => {
    if (!this.drawn.size) return
    let at: number[][]
    try {
      at = [[0, 0], [100, 0]].map((point) => this.chart.convertToPixel({ seriesIndex: 0 }, point) as number[])
    } catch {
      return
    }
    const [[x, y], [x2]] = at
    const scale = (x2 - x) / 100
    if (!Number.isFinite(scale) || !Number.isFinite(y) || scale <= 0) return
    if (this.group.x === x && this.group.y === y && this.group.scaleX === scale) return
    const zoomed = scale !== this.scale
    this.scale = scale
    this.group.attr({ x, y, scaleX: scale, scaleY: scale })
    if (zoomed) this.look(false)
  }
}
