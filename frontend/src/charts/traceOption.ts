// 19-Dec (trace step 3): the ECharts option of the Knowledge graph's TRACE (pure: no React). The places come from
// components/traceData.traceLayout: the start on the left, one column per depth of the hops, each hop one card (its
// group "84 pumps", or the one record of a hop of one), an open group's records under its card and "+N more" after
// them. Every card is a rounded box on the chart's surface with a border in its type's colour and a small coloured
// square before its first line (the type's name or the hop's title) - the text is in the theme's text colours, so a
// colour is never the only sign (17 record types cannot all be told apart by colour). A group is on the soft box
// colour, a hop that found nothing is dashed and muted, the selected card has a thicker border. The tree is drawn at
// 1 px = 1 px when it fits the box's width, else smaller (not under MIN_SCALE; drag and zoom to read it).
import type { TraceCard, TraceLayout } from '../components/traceData'
import { colourOf } from '../components/traceData'
import { type Colours, FONT, cutText, escapeHtml } from './chartOption'
import type { EChartsCoreOption } from './echarts'

export const MIN_SCALE = 0.55
const EDGE = 14 // px kept free round the tree

export interface TraceView {
  width?: number // the box's width (px)
  selected?: string | null // the selected card's id
}

/** How much smaller the tree is drawn to fit the box's width (1 = its own size). */
export function traceScale(layout: TraceLayout, width = 0): number {
  if (!width) return 1
  return Math.max(MIN_SCALE, Math.min(1, (width - 2 * EDGE) / Math.max(1, layout.width)))
}

/** The box's height for this tree at that scale. */
export function traceHeight(layout: TraceLayout, width = 0): number {
  return Math.round(Math.max(320, layout.height * traceScale(layout, width) + 2 * EDGE))
}

/** A text inside ECharts' rich-text formatter: its own marks ({ } |) left out. */
const rich = (text: string) => text.replace(/[{}|]/g, '')

function tip(card: TraceCard): string {
  const rows = [
    card.caption && `<div class="chart-tip-name">${escapeHtml(card.caption)}</div>`,
    `<b>${escapeHtml(card.node ? card.node.label : card.label)}</b>`,
    card.node?.sub && `<div>${escapeHtml(cutText(card.node.sub, 120))}</div>`,
    card.kind === 'group' && `<div>${card.empty ? 'Nothing found on this step' : card.open ? 'Click for its list in the details' : 'Click to open the group'}</div>`,
    card.kind === 'more' && '<div>Click to read more of them</div>',
  ]
  return rows.filter(Boolean).join('')
}

export function buildTraceOption(layout: TraceLayout, colours: Colours, view: TraceView = {}): EChartsCoreOption {
  const scale = traceScale(layout, view.width)
  const round = (n: number) => Math.round(n * 10) / 10
  const xs = layout.cards.map((card) => card.x)
  const ys = layout.cards.map((card) => card.y)
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const byId = new Map(layout.cards.map((card) => [card.id, card]))
  const room = (view.width || layout.width * scale + 2 * EDGE) - 2 * EDGE
  // ECharts fits the box round the cards' middles into the frame: the half cards round it are added, scaled too
  const frame = {
    left: round(EDGE + Math.max(0, (room - layout.width * scale) / 2) + (minX - 0) * scale),
    top: round(EDGE + minY * scale),
    width: round(Math.max(1, (maxX - minX) * scale)),
    height: round(Math.max(1, (maxY - minY) * scale)),
  }
  const data = layout.cards.map((card) => {
    const colour = colourOf(card.type)
    const selected = card.id === view.selected
    const big = card.kind === 'start' || card.kind === 'group' || (card.kind === 'item' && card.h > 40)
    const fill = card.kind === 'group' || card.kind === 'more' ? colours.box : colours.surface
    const chars = Math.floor((card.w - 22) / (big ? 7.4 : 6.8))
    const caption = rich(cutText(card.caption, Math.floor((card.w - 30) / 5.6)))
    const label = rich(cutText(card.label, chars))
    return {
      id: card.id, name: card.label, x: card.x, y: card.y,
      symbol: 'roundRect', symbolSize: [round(card.w * scale), round(card.h * scale)],
      itemStyle: {
        color: fill, borderColor: card.kind === 'more' || card.empty ? colours.muted : colour,
        borderWidth: selected ? 3 : card.kind === 'start' ? 2.5 : 1.5,
        borderType: card.kind === 'more' || card.empty ? 'dashed' : 'solid',
        opacity: card.empty ? 0.75 : 1,
        shadowBlur: selected ? 10 : 0, shadowColor: colour,
      },
      label: {
        show: true, position: 'inside', align: 'left', offset: [round((-card.w / 2 + 10) * scale), 0],
        formatter: card.kind === 'more' ? `{l|${label}}`
          : big ? `{d|■} {c|${caption}}\n{b|${label}}` : `{d|■} {l|${label}}`,
        rich: {
          d: { color: colour, fontSize: round(10 * scale) },
          c: { color: colours.muted, fontSize: round(9.5 * scale), fontWeight: 600, lineHeight: round(15 * scale) },
          b: { color: card.empty ? colours.muted : colours.head, fontSize: round(12.5 * scale), fontWeight: 700, lineHeight: round(19 * scale) },
          l: { color: card.kind === 'more' ? colours.muted : colours.ink, fontSize: round(11.5 * scale), fontWeight: card.kind === 'more' ? 600 : 500 },
        },
        fontFamily: FONT,
      },
    }
  })
  const links = layout.links.map(([source, target]) => ({
    source, target,
    lineStyle: byId.get(target)?.kind === 'item' || byId.get(target)?.kind === 'more'
      ? { width: 1, opacity: colours.dark ? 0.55 : 0.4 } : { width: 1.6, opacity: colours.dark ? 0.8 : 0.65 },
  }))
  return {
    animationDurationUpdate: 250,
    textStyle: { fontFamily: FONT },
    tooltip: {
      trigger: 'item', confine: true,
      backgroundColor: colours.surface, borderColor: colours.line, textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
      formatter: (params: { dataType?: string; data?: { id?: string } }) => {
        if (params.dataType !== 'node') return ''
        const card = byId.get(params.data?.id ?? '')
        return card ? tip(card) : ''
      },
    },
    series: [{
      type: 'graph', layout: 'none', roam: true, roamTrigger: 'global', draggable: false, nodeScaleRatio: 1, ...frame,
      scaleLimit: { min: 0.3, max: 4 },
      symbolKeepAspect: false,
      emphasis: { focus: 'none', scale: false, itemStyle: { shadowBlur: 12 } },
      lineStyle: { color: colours.muted, curveness: 0 },
      edgeSymbol: ['none', 'none'],
      data,
      links,
    }],
  }
}
