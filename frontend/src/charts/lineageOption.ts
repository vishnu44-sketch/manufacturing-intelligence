// 21-Dec: the ECharts option of the Data Catalog's lineage flow chart (pure: no React). The places come from
// components/catalogData.flowLayout: one column per layer (Files, Bronze, Silver, Gold, Power BI) with its name on top,
// each entity a rounded card with a border in its layer's colour and a small square before its name (the column name
// says the layer too, so a colour is never the only sign). The centre card has a thick border; arrows run left to
// right; a link with column links is drawn a little thicker and its tooltip says how many.
import type { FlowLayout } from '../components/catalogData'
import { CARD_H, CARD_W } from '../components/catalogData'
import type { LineageLayer } from '../catalogTypes'
import { type Colours, FONT, cutText, escapeHtml } from './chartOption'
import type { EChartsCoreOption } from './echarts'

const LAYER_COLOUR: Record<LineageLayer, string> = {
  files: '#0f9d8a', bronze: '#b0723a', silver: '#7d8797', gold: '#c49a12', report: '#7c5cd6', pipeline: '#2f6fde', other: '#8a8f98',
}
export const layerColour = (layer: LineageLayer) => LAYER_COLOUR[layer] ?? LAYER_COLOUR.other

const rich = (text: string) => text.replace(/[{}|]/g, '')

export function buildLineageOption(layout: FlowLayout, colours: Colours, selected: string | null = null): EChartsCoreOption {
  const byId = new Map(layout.cards.map((card) => [card.id, card]))
  const heads = layout.heads.map((head) => ({
    id: `head:${head.column}`, name: head.name, x: head.x, y: head.y, symbol: 'none', symbolSize: 1, silent: true,
    label: { show: true, position: 'inside', color: colours.muted, fontSize: 11, fontWeight: 700, fontFamily: FONT, formatter: head.name.toUpperCase() },
    tooltip: { show: false },
  }))
  const cards = layout.cards.map((card) => {
    const colour = layerColour(card.node.layer)
    const picked = card.id === selected
    return {
      id: card.id, name: card.node.title, x: card.x, y: card.y,
      symbol: 'roundRect', symbolSize: [CARD_W, CARD_H],
      itemStyle: {
        color: colours.surface, borderColor: colour, borderWidth: card.center ? 3 : picked ? 2.5 : 1.5,
        shadowBlur: card.center ? 10 : 0, shadowColor: colour,
      },
      label: {
        show: true, position: 'inside', fontFamily: FONT,
        formatter: `{d|■} {b|${rich(cutText(card.node.title, 20))}}\n{s|${rich(cutText(card.node.type || card.node.layer, 24))}}`,
        rich: {
          d: { color: colour, fontSize: 10 },
          b: { color: colours.head, fontSize: 12, fontWeight: 700, lineHeight: 17 },
          s: { color: colours.muted, fontSize: 10, lineHeight: 14 },
        },
      },
    }
  })
  const links = layout.links.filter((l) => byId.has(l.source) && byId.has(l.target)).map((l) => ({
    source: l.source, target: l.target, columns: l.columns, pipeline: l.pipeline,
    lineStyle: { width: l.columns ? 2 : 1.3, opacity: colours.dark ? 0.8 : 0.6 },
  }))
  return {
    animationDurationUpdate: 250,
    textStyle: { fontFamily: FONT },
    tooltip: {
      trigger: 'item', confine: true,
      backgroundColor: colours.surface, borderColor: colours.line, textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
      formatter: (params: { dataType?: string; data?: { id?: string; source?: string; target?: string; columns?: number; pipeline?: string | null } }) => {
        if (params.dataType === 'node') {
          const card = byId.get(params.data?.id ?? '')
          if (!card) return ''
          return [`<b>${escapeHtml(card.node.title)}</b>`, `<div>${escapeHtml(cutText(card.node.fqn, 120))}</div>`,
            card.node.centrable && !card.center ? '<div>Click to centre the lineage on it</div>' : ''].join('')
        }
        if (params.dataType === 'edge') {
          const from = byId.get(params.data?.source ?? '')?.node.title ?? ''
          const to = byId.get(params.data?.target ?? '')?.node.title ?? ''
          const extra = [params.data?.columns ? `${params.data.columns} column link${params.data.columns === 1 ? '' : 's'}` : '',
            params.data?.pipeline ? `by ${escapeHtml(params.data.pipeline)}` : ''].filter(Boolean).join(' · ')
          return `<b>${escapeHtml(from)}</b> → <b>${escapeHtml(to)}</b>${extra ? `<div>${extra}</div>` : ''}`
        }
        return ''
      },
    },
    series: [{
      type: 'graph', layout: 'none', roam: true, draggable: false,
      left: 16, right: 16, top: 12, bottom: 12,
      edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 8,
      emphasis: { focus: 'adjacency', scale: false },
      lineStyle: { color: colours.muted, curveness: 0.12 },
      data: [...heads, ...cards],
      links,
    }],
  }
}

/** The box's height for the chart (taller columns need more room). */
export function lineageHeight(layout: FlowLayout): number {
  return Math.round(Math.max(260, Math.min(720, layout.height + 40)))
}
