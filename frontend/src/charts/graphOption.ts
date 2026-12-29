// 28-Dec: the page now draws view.around (planAround): the middle card, one card for each group beside it; no bands, no "+N more".
// The ECharts option of the Knowledge graph (pure: no React). 09-Dec (the manager's redesign): a tree from top to
// bottom instead of the rings around a middle node - graphLayout.ts gives the places:
//  - the selected node is a big card at the TOP, in ITS OWN type's colour (a product at the top is green, never the
//    brand blue), marked by a thicker border in that colour and a soft ring around it;
//  - under it one band per kind of link (graphData.BAND_ORDER per type of the top card), each with a small caption
//    ("Customers · 24") and its cards in rows: the biggest by net sales first, at most BAND_LIMIT (a phone:
//    BAND_LIMIT_NARROW) - then a "+N more" card that shows the rest of the band here (and "Show fewer" after it),
//    and, for a list the Browse page can open within the top node (a customer's products, a product's
//    customers ...), a "See all 105" card that opens that list;
//  - every node is a rounded card: a coloured strip and an icon tile of its type, its name (cut with …, the full
//    name in the tooltip) and one fact line - the numbers of its link to the top card ('INR 12.5 L · 3 invoices'),
//    else its own (graphLook.linkFact). A clicked card gets the same border and ring in its own colour;
//  - 10-Dec (the path as a filter): the top card of a path that ended says "End of this path" (with its last invoice
//    date and quantity), of a combination with no sales "No sales for this combination"; "See all" is offered for
//    every band the path allows (view.pathTypes: the list then follows the whole path);
//  - the lines are an org chart in the theme's muted colour: down from the top card, along a gutter on the left,
//    a bus over each row and a short drop to each card (a document's or a "buys like" drop is dashed); a link
//    between two cards under the top one is a faint dashed curve. A drop's tooltip is its link's numbers.
// A card is one small SVG picture (its box, strip, icon and texts, in the theme's colours), so it scales with the
// zoom as one piece and Download PNG takes it as it is. The legend shows only the types on the screen, each in its
// one colour (graphData.TYPE_COLOURS). nodeSize / edgeWidth / nodeTip / edgeTip are the 3D view's too.
// 17-Dec (the simulated BOM): a BOM band is keyed by its link (Made of, Used in, Supplied by, Supplies, Shares parts
// with - graphData.BOM_BANDS), after the sales bands (18-Dec: no "simulated" badge on its caption or
// on the top card any more); the top card of an item / supplier (whose fact line is its BOM facts, never INR); a card's fact line and a drop's
// tooltip say '2 per' / '3 shared parts'. A BOM band never offers "See all" (its lists are short).
// 17-Dec (the customer lifecycle): the lifecycle bands (RFQs, Planned builds, Shipped, Service tickets, Warranty claims,
// Built, Carried, Built by, Shipped in - graphData.LIFECYCLE_BANDS) are keyed by their link like the BOM's, after
// them; their captions and a lifecycle top card carry the badge, never "See all"; a planned build's top card says
// planned vs actual ('Planned 120 · made 118 · finish 10-Nov-2026 / 12-Nov-2026').
import {
  type GraphData, BAND_ORDER, BOM_BANDS, EDGE_NAMES, type GraphLook, LIFECYCLE_BANDS, LOOK_COLOURS,
  LOOK_NAMES, LOOK_ORDER, TYPE_ORDER, bandName, canBrowseInPath, canBrowseWithin, isLinkBand, isSimulatedType, lookOf,
  nameOf, planVsActual, subOf,
} from '../components/graphData'
import type { GraphEdge, GraphNode, GraphNodeType } from '../types'
import { type Colours, FONT, cutText, escapeHtml } from './chartOption'
import type { EChartsCoreOption } from './echarts'
import { type BandIn, type Rect, type Size, type Spot, SPACING, SPACING_NARROW, treeLayout } from './graphLayout'
import { acrossPlan } from './acrossLayout'
import { BOX_EDGE, BOX_ROUND, TILE_ROUND, boxNeed, boxShadow, drawBox } from './connectionBox'
import type { Line2D } from './connectionLines2d'
import { ICON_BOX, LOOK_ICONS, bomWords, cutName, factLine, linkFact, linkWords } from './graphLook'

export const MIN_SIZE = 12
export const MAX_SIZE = 48
export const DOCUMENT_SIZE = 18
export const MONEY_EDGES = new Set(['BOUGHT', 'HANDLED_BY', 'IN_STATE', 'BUYS_AS', 'IN_CATEGORY'])
export const LINK_OPACITY = 0.45 // a link's strength (2D and 3D)
export const LINK_OPACITY_DARK = 0.65
export const BAND_LIMIT = 12 // cards of one band before "+N more" (a band of 13 shows all 13)
export const BAND_LIMIT_NARROW = 8
export const CARD: Size = { width: 196, height: 66 }
export const CARD_NARROW: Size = { width: 150, height: 62 }
export const TOP_CARD: Size = { width: 340, height: 96 }
export const TOP_CARD_NARROW: Size = { width: 272, height: 92 }
const ABOUT_HIGH = 15 // px: its line more, what the numbers are for
const MIDDLE_CARD: Size = { width: 236, height: 92 } // the card in the middle, when the others stand around it
const MOST_SCALE = 1.2 // ... and how much bigger the picture is drawn at most, with room to spare
export const MIN_SCALE = 0.3 // Fit draws a big tree at least this big (zoom in for more)
const TIP_IN = 11 // px: how far the whole name of a cut one reaches into its own box
const RING = 5 // px around a card's picture for its soft ring (the top card's, a selected one's)
const ZOOM_ROOM = 44 // px kept free at both sides of a card with its connections: the zoom buttons stand at the right
const EDGE_ROOM = 12 // px kept free at the box's sides and bottom

export interface GraphView {
  center?: string | null
  selected?: string | null // its card is marked (border and ring in its own colour)
  narrow?: boolean
  width?: number // the drawing box in px (0 / none: not known yet)
  height?: number
  zoom?: number // the zoom and the middle of the view to keep (a rebuild that is not a new graph)
  at?: number[]
  expanded?: Iterable<string> // the bands whose "+N more" was opened
  totals?: Record<string, number> // how many links each band has in all (the top node's reply: groups)
  pathTypes?: GraphNodeType[] // 10-Dec: the types of the path's steps ("See all" follows the path); none: the old rule
  // 28-Dec: one card in the middle, the others in columns beside it (acrossLayout: the same places as in 3D), no bands
  around?: boolean
}

/** A node's size on a log scale between the smallest and the biggest amount drawn (the 3D view's balls). */
export function nodeSize(node: GraphNode, biggest: number, smallest = 1): number {
  if (node.type === 'document') return DOCUMENT_SIZE
  const amount = node.amount ?? 0
  if (amount <= 0 || biggest <= 0) return MIN_SIZE
  const low = Math.log10(Math.max(1, Math.min(smallest, biggest)))
  const high = Math.log10(Math.max(1, biggest))
  const share = high > low ? (Math.log10(Math.max(1, Math.min(amount, biggest))) - low) / (high - low) : 1
  return Math.round(MIN_SIZE + (MAX_SIZE - MIN_SIZE) * Math.max(0, share))
}

/** An edge's width: 1 to 8 px by its amount; a document or "buys like" link is a thin dashed line. */
export function edgeWidth(edge: GraphEdge, biggest: number): number {
  if (!MONEY_EDGES.has(edge.type) || edge.amount === undefined || biggest <= 0) return 1.2
  return Math.round((1 + 7 * Math.sqrt(Math.min(1, Math.abs(edge.amount) / biggest))) * 10) / 10
}

/** One sentence for screen readers. */
export function describeGraph(data: GraphData, centerLabel: string): string {
  const types = LOOK_ORDER.map((look) => [look, data.nodes.filter((n) => lookOf(n) === look).length] as const)
    .filter(([, n]) => n > 0).map(([look, n]) => `${n} ${LOOK_NAMES[look].toLowerCase()}`)
  return `Knowledge graph around ${centerLabel}: ${data.nodes.length} nodes (${types.join(', ')}) and ${data.edges.length} links.`
}

/** The middle card's hover box: whom its numbers are for, only when the line under its name shortens that. */
export const aboutTip = (node: GraphNode) => (node.about?.full ? `<div class="chart-tip-label">${escapeHtml(node.about.full)}</div>` : '')

export function nodeTip(node: GraphNode): string {
  const rows = [`<div class="chart-tip-label">${escapeHtml(node.label)}</div>`,
    `<div class="chart-tip-row"><span class="chart-key" style="background:${LOOK_COLOURS[lookOf(node)]}"></span>` +
    `<span class="chart-tip-name">${escapeHtml(nameOf(node))}</span>` +
    (node.amount_text ? `<b>${escapeHtml(node.amount_text)}</b>` : '') + '</div>']
  const sub = subOf(node)
  if (sub) rows.push(`<div class="chart-tip-row"><span class="chart-tip-name">${escapeHtml(sub)}</span></div>`)
  return rows.join('')
}

export function edgeTip(edge: GraphEdge, byId: Map<string, GraphNode>): string {
  const name = (id: string) => escapeHtml(cutText(byId.get(id)?.label ?? id, 40))
  // 23-Dec: a customer or state 'Bought' a product; a sales person or sale type 'Sold' it
  const sold = edge.type === 'BOUGHT' && ['sales_person', 'sale_type'].includes(byId.get(edge.source)?.type ?? '')
  const facts: [string, string | undefined][] = [
    ['Net sales', edge.amount_text], ['Quantity', edge.quantity_text], ['Invoices', edge.invoices_text],
    ['Mentions', edge.mentions === undefined ? undefined : String(edge.mentions)], ['Model', edge.model],
    ['Through its category', edge.through], ['Shared products', edge.shared_products === undefined ? undefined : String(edge.shared_products)],
    ['Overlap', edge.score_text],
    ['Quantity per', edge.qty_text], ['Shared parts', edge.shared_text], // 17-Dec: the BOM's
  ]
  return `<div class="chart-tip-label">${name(edge.source)} → ${name(edge.target)}</div>` +
    `<div class="chart-tip-row"><span class="chart-tip-name">${escapeHtml(sold ? 'Sold' : EDGE_NAMES[edge.type] ?? edge.type)}</span></div>` +
    facts.filter(([, value]) => value).map(([label, value]) =>
      `<div class="chart-tip-row"><span class="chart-tip-name">${label}</span><b>${escapeHtml(String(value))}</b></div>`).join('')
}

/** About how wide a text is drawn, in px (the canvas is not asked: the option stays pure). Capitals and digits are
 *  wide, thin letters and spaces narrow; a little too wide rather than too narrow. */
export function textWidth(text: string, size: number, bold = false): number {
  let em = 0
  for (const letter of text) em += /[A-Z0-9MWmw@&%…]/.test(letter) ? 0.7 : /[\s.,:;'|!iljtf·()-]/.test(letter) ? 0.34 : 0.58
  return Math.ceil(em * size * (bold ? 1.05 : 1))
}

// textWidth is a little too wide for a card's text (a picture's text is drawn in the browser's own sans-serif, which
// is narrower than the app's font): measured on Segoe UI, 0.9 of it still fits with room to spare
const CARD_TEXT = 0.9
const cardWidth = (text: string, size: number, bold: boolean) => textWidth(text, size, bold) * CARD_TEXT

/** The text cut with … until it fits `room` px on a card (at least a few letters). */
export function fitText(text: string, room: number, size: number, bold = false): string {
  const clean = (text ?? '').trim().replace(/\s+/g, ' ')
  if (cardWidth(clean, size, bold) <= room) return clean
  let most = clean.length
  while (most > 4 && cardWidth(cutName(clean, most), size, bold) > room) most -= 1
  return cutName(clean, most)
}

/** The text on up to `most` lines of `room` px (broken between words; the last line cut with … when it is
 *  still too long). */
export function wrapText(text: string, room: number, size: number, bold = false, most = 2): string[] {
  const words = (text ?? '').trim().split(/\s+/).filter(Boolean)
  const lines: string[] = []
  while (words.length && lines.length < most - 1) {
    let line = words.shift() as string
    while (words.length && cardWidth(`${line} ${words[0]}`, size, bold) <= room) line += ` ${words.shift()}`
    if (cardWidth(line, size, bold) > room) {
      // one word longer than the line: cut it here, the rest goes on
      words.unshift(line)
      break
    }
    lines.push(line)
  }
  if (words.length) lines.push(fitText(words.join(' '), room, size, bold))
  return lines
}

// ---------------------------------------------------------------- the bands under the top card

/** One band of the tree: the neighbours of one kind, the biggest first, with each one's link to the top card. */
export interface Band {
  key: string // a node type, 'similar', 'other' or (17-Dec) a BOM band: its link's type (MADE_OF ...)
  type: GraphNodeType // the type its cards are drawn in
  nodes: GraphNode[]
  links: Map<string, GraphEdge> // node id -> its link to the top card (none for 'other')
  total: number // how many there are in all (more than nodes when the server sent only the top ones)
}

/** The bands under the top node: every other node in the band of its kind, the bands in BAND_ORDER for the top
 *  node's type (then any other, in TYPE_ORDER), each band's nodes by the amount of their link to the top node
 *  (else their own), biggest first. totals: how many links each band has in all ({} : as many as are drawn). */
export function bandsOf(data: GraphData, top: GraphNode | undefined, totals: Record<string, number> = {}): Band[] {
  if (!top) return []
  const linkOf = new Map<string, GraphEdge>()
  for (const edge of data.edges) {
    const other = edge.source === top.id ? edge.target : edge.target === top.id ? edge.source : ''
    if (other && other !== top.id && !linkOf.has(other)) linkOf.set(other, edge)
  }
  const likes = new Set(data.edges.filter((edge) => edge.type === 'BUYS_LIKE').flatMap((edge) => [edge.source, edge.target]))
  const byKey = new Map<string, Band>()
  for (const node of data.nodes) {
    if (node.id === top.id) continue
    const link = linkOf.get(node.id)
    const key = link ? (link.type === 'BUYS_LIKE' ? 'similar' : isLinkBand(link.type) ? link.type : node.type)
      : likes.has(node.id) ? 'similar' : 'other'
    let band = byKey.get(key)
    if (!band) {
      band = { key, type: key === 'similar' ? 'customer' : node.type, nodes: [], links: new Map(), total: 0 }
      byKey.set(key, band)
    }
    band.nodes.push(node)
    if (link) band.links.set(node.id, link)
  }
  const order = [...(BAND_ORDER[top.type] ?? []), ...TYPE_ORDER, ...BOM_BANDS, ...LIFECYCLE_BANDS, 'similar', 'other']
  const rank = (key: string) => {
    const at = order.indexOf(key)
    return at < 0 ? order.length : at
  }
  const size = (band: Band, node: GraphNode) => {
    const link = band.links.get(node.id)
    return Math.abs(link?.amount ?? node.amount ?? 0)
  }
  return [...byKey.values()].sort((a, b) => rank(a.key) - rank(b.key)).map((band) => {
    // the biggest first; the server's order where there are no amounts (documents)
    const nodes = band.nodes.map((node, i) => ({ node, i }))
      .sort((a, b) => size(band, b.node) - size(band, a.node) || a.i - b.i).map(({ node }) => node)
    return { ...band, nodes, total: Math.max(nodes.length, totals[band.key] ?? 0) }
  })
}

/** What a band shows: its first cards (all of them once opened), and the extra cards after them. */
export interface ShownBand extends Band {
  shown: GraphNode[]
  hidden: number // nodes of this band not drawn ("+N more")
  extra: ('more' | 'less' | 'all')[]
}

export function shownBands(bands: Band[], top: GraphNode | undefined, expanded: Set<string>, narrow = false,
  pathTypes?: GraphNodeType[]): ShownBand[] {
  // 17-Dec: never a BOM or lifecycle band (its key is not a type: neither rule takes it)
  const browsable = (key: string) => (top && !isLinkBand(key)
    ? pathTypes?.length ? canBrowseInPath(key, pathTypes) : canBrowseWithin(key, top.type) : false)
  const limit = narrow ? BAND_LIMIT_NARROW : BAND_LIMIT
  return bands.map((band) => {
    const fits = band.nodes.length <= limit + 1 // a band of 13: all 13, not 12 and "+1 more"
    const open = !fits && expanded.has(band.key)
    const shown = fits || open ? band.nodes : band.nodes.slice(0, limit)
    const hidden = band.nodes.length - shown.length
    const extra: ShownBand['extra'] = []
    if (hidden > 0) extra.push('more')
    if (open) extra.push('less')
    if (browsable(band.key) && (band.total > band.nodes.length || hidden > 0)) extra.push('all')
    return { ...band, shown, hidden, extra }
  })
}

/** The words on an extra card: [its line, its small line]. */
export function extraWords(kind: 'more' | 'less' | 'all', band: ShownBand): [string, string] {
  const plural = bandName(band.key).toLowerCase()
  if (kind === 'more') return [`+${band.hidden.toLocaleString('en-IN')} more`, 'Show them here']
  if (kind === 'less') return ['Show fewer', 'Only the biggest ones']
  return [`See all ${band.total.toLocaleString('en-IN')}`, `Open the list of ${plural}`]
}

// ---------------------------------------------------------------- the pictures of the cards

const pictures = new Map<string, string>()

function picture(svg: string): string {
  let made = pictures.get(svg)
  if (!made) {
    if (pictures.size > 3000) pictures.clear()
    made = `image://data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
    pictures.set(svg, made)
  }
  return made
}

const fontAttr = `font-family="${FONT.replace(/"/g, "'")}"`
const xml = (text: string) => escapeHtml(text)

export type CardKind = 'top' | 'card' | 'more' | 'less' | 'all'

/** One card as an SVG picture ('image://…'), RING px wider on each side for its soft ring. kind 'top': the big
 *  top card (name, a line with its type and place, its numbers); 'card': a node under it (name and fact line);
 *  'more' / 'less' / 'all': a dashed card with two lines of words. marked: the border and ring of a chosen card.
 *  badge (17-Dec): a small muted pill at the top card's top right corner (none drawn since 18-Dec: no simulated /
 *  demo words in the UI). */
export function cardPicture(kind: CardKind, size: Size, look: GraphLook, lines: string[], colours: Colours,
  marked = false, badge = ''): string {
  const colour = LOOK_COLOURS[look]
  const [w, h] = [size.width, size.height]
  const full = [w + 2 * RING, h + 2 * RING]
  const radius = kind === 'top' ? 14 : 11
  const parts: string[] = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${full[0] * 2}" height="${full[1] * 2}" viewBox="${-RING} ${-RING} ${full[0]} ${full[1]}">`,
  ]
  const ring = kind === 'top' || marked
  if (ring) {
    parts.push(`<rect x="-3" y="-3" width="${w + 6}" height="${h + 6}" rx="${radius + 3}" fill="none" stroke="${colour}" stroke-opacity="${colours.dark ? 0.4 : 0.22}" stroke-width="5"/>`)
  }
  if (kind === 'more' || kind === 'less' || kind === 'all') {
    parts.push(`<rect x="0.75" y="0.75" width="${w - 1.5}" height="${h - 1.5}" rx="${radius}" fill="${colours.surface}" stroke="${colour}" stroke-opacity="0.7" stroke-width="1.5" stroke-dasharray="5 4"/>`)
    const big = narrowText(w) ? 12 : 13
    parts.push(`<text x="${w / 2}" y="${h / 2 - 2}" text-anchor="middle" ${fontAttr} font-size="${big}" font-weight="700" fill="${colour}">${xml(fitText(lines[0] ?? '', w - 20, big, true))}</text>`)
    parts.push(`<text x="${w / 2}" y="${h / 2 + 14}" text-anchor="middle" ${fontAttr} font-size="10.5" fill="${colours.muted}">${xml(fitText(lines[1] ?? '', w - 20, 10.5))}</text>`)
    parts.push('</svg>')
    return picture(parts.join(''))
  }
  // the card, its strip on the left (cut to the card's round corners) and its icon tile
  parts.push(`<clipPath id="c"><rect width="${w}" height="${h}" rx="${radius}"/></clipPath>`)
  parts.push(`<rect x="0.5" y="0.5" width="${w - 1}" height="${h - 1}" rx="${radius}" fill="${colours.surface}" stroke="${ring ? colour : colours.line}" stroke-width="${ring ? 2 : 1}"/>`)
  parts.push(`<rect width="${kind === 'top' ? 6 : 4}" height="${h}" fill="${colour}" clip-path="url(#c)"/>`)
  const tile = kind === 'top' ? Math.min(48, h - 28) : Math.min(narrowText(w) ? 28 : 34, h - 22)
  const tileX = kind === 'top' ? 18 : 12
  const tileY = (h - tile) / 2
  const icon = tile * 0.62
  parts.push(`<rect x="${tileX}" y="${tileY}" width="${tile}" height="${tile}" rx="${kind === 'top' ? 12 : 9}" fill="${colour}"/>`)
  parts.push(`<path transform="translate(${tileX + (tile - icon) / 2} ${tileY + (tile - icon) / 2}) scale(${icon / ICON_BOX})" fill="#fff" d="${LOOK_ICONS[look]}"/>`)
  const textX = tileX + tile + (kind === 'top' ? 14 : 10)
  const room = w - textX - 10
  const text = (x: number, y: number, size: number, weight: number, fill: string, words: string) =>
    `<text x="${x}" y="${y}" ${fontAttr} font-size="${size}"${weight > 400 ? ` font-weight="${weight}"` : ''} fill="${fill}">${xml(words)}</text>`
  if (kind === 'top') {
    // its name (up to two lines), its type and place, its numbers - the block in the middle of the card's height
    const [name, second, fact, about] = lines
    const pill = badge ? badgeSvg(badge, w - 10, 8, colours) : null
    if (pill) parts.push(pill.svg)
    const names = wrapText(name ?? '', room - (pill ? pill.width + 6 : 0), 15, true)
    const rows: [number, string, number, number, string][] = [
      ...names.map((line): [number, string, number, number, string] => [19, line, 15, 700, colours.head]),
      ...(second ? [[16, fitText(second, room, 11), 11, 400, colours.muted] as [number, string, number, number, string]] : []),
      ...(fact ? [[17, fitText(fact, room, 12, true), 12, 600, colours.ink] as [number, string, number, number, string]] : []),
      ...(about ? [[ABOUT_HIGH, fitText(about, room, 11), 11, 500, colours.muted] as [number, string, number, number, string]] : []),
    ]
    let y = (h - rows.reduce((sum, row) => sum + row[0], 0)) / 2
    for (const [high, words, size, weight, fill] of rows) {
      y += high
      parts.push(text(textX, Math.round(y - high * 0.27), size, weight, fill, words))
    }
  } else {
    // its name (up to two lines) and its fact line
    const [name, fact] = lines
    const size = narrowText(w) ? 11.5 : 12.5
    const small = 10.5
    const names = wrapText(name ?? '', room, size, true)
    const high = size + 3.5
    const block = names.length * high + (fact ? 15 : 0)
    let y = (h - block) / 2
    for (const line of names) {
      y += high
      parts.push(text(textX, Math.round(y - high * 0.25), size, 600, colours.head, line))
    }
    // a fact line too long for a narrow card: its first part ('INR 20 L', without '· 30 invoices') rather than cut
    const short = fact && cardWidth(fact, small, false) > room && fact.includes(' · ') ? fact.split(' · ')[0] : fact
    if (short) parts.push(text(textX, Math.round(y + 15 - 3.5), small, 400, colours.muted, fitText(short, room, small)))
  }
  parts.push('</svg>')
  return picture(parts.join(''))
}

const narrowText = (width: number) => width < 170

/** 28-Dec: a card around the middle one, as connectionBox.ts draws it. */
function boxPicture(node: GraphNode, size: Size, colours: Colours, chosen: boolean): { symbol: string; cut: boolean } {
  const [w, h] = [size.width, size.height]
  const { fill, edge, edgeWidth, tile, texts, chevron, cut } = drawBox(node, { w, h }, colours, chosen, cardWidth)
  const [full, inset, icon] = [[w + 2 * RING, h + 2 * RING], BOX_EDGE + edgeWidth / 2, tile.size * 0.6]
  const parts = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${full[0] * 2}" height="${full[1] * 2}" viewBox="${-RING} ${-RING} ${full[0]} ${full[1]}">`,
    `<rect x="${inset}" y="${inset}" width="${w - 2 * inset}" height="${h - 2 * inset}" rx="${BOX_ROUND}" fill="${fill}" stroke="${edge}" stroke-width="${edgeWidth}"/>`,
    `<rect x="${tile.x}" y="${tile.y}" width="${tile.size}" height="${tile.size}" rx="${TILE_ROUND}" fill="${tile.fill}"/>`,
    `<path transform="translate(${tile.x + (tile.size - icon) / 2} ${tile.y + (tile.size - icon) / 2}) scale(${icon / ICON_BOX})" fill="${tile.icon}" d="${LOOK_ICONS[lookOf(node)]}"/>`,
    ...texts.map((one) => `<text x="${one.x}" y="${one.y + one.size * 0.35}" ${fontAttr} font-size="${one.size}" font-weight="${one.weight}"${one.right ? ' text-anchor="end"' : ''} fill="${one.colour}">${xml(one.text)}</text>`),
    ...(chevron ? [`<path d="M${chevron.x} ${chevron.y}l${chevron.w} ${chevron.h / 2}l${-chevron.w} ${chevron.h / 2}" fill="none" stroke="${chevron.colour}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>`] : []),
    '</svg>',
  ]
  return { symbol: picture(parts.join('')), cut }
}

/** 17-Dec: a small muted pill with a word or two (UPPER CASE), its right end at x, its top at y. */
function badgeSvg(words: string, right: number, top: number, colours: Colours): { svg: string; width: number } {
  const upper = words.toUpperCase()
  const width = Math.ceil(textWidth(upper, 8.5, true) * 0.95 + upper.length * 0.5) + 12
  const x = right - width
  return {
    width,
    svg: `<rect x="${x}" y="${top}" width="${width}" height="15" rx="7.5" fill="none" stroke="${colours.muted}" stroke-opacity="0.6" stroke-width="1"/>` +
      `<text x="${x + width / 2}" y="${top + 10.5}" text-anchor="middle" ${fontAttr} font-size="8.5" font-weight="600" letter-spacing="0.5" fill="${colours.muted}">${xml(upper)}</text>`,
  }
}

/** A band's caption ('CUSTOMERS · 24') as a picture; [the picture, its width, its height]. badge (17-Dec): a small
 *  muted pill after it (none given since 18-Dec: no simulated / demo words in the UI). */
export function captionPicture(text: string, colours: Colours, badge = ''): [string, number, number] {
  const upper = text.toUpperCase()
  const words = Math.ceil(textWidth(upper, 10.5, true) * 1.08 + upper.length * 0.7) + 4
  const pill = badge ? badgeSvg(badge, 0, 0.5, colours) : null
  const width = words + (pill ? pill.width + 8 : 0)
  const height = 16
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width * 2}" height="${height * 2}" viewBox="0 0 ${width} ${height}">` +
    `<text x="0" y="12" ${fontAttr} font-size="10.5" font-weight="600" letter-spacing="0.7" fill="${colours.muted}">${xml(upper)}</text>` +
    (pill ? badgeSvg(badge, width, 0.5, colours).svg : '') + '</svg>'
  return [picture(svg), width, height]
}

/** 17-Dec: a planned build's planned vs actual in one line ('Planned 120 · made 118 · finish 10-Nov-2026 /
 *  12-Nov-2026'; '' when it has none). */
export function planLine(node: GraphNode): string {
  const rows = planVsActual(node)
  if (!rows.length) return ''
  return rows.map((row) => (row.label === 'Quantity' ? `Planned ${row.planned} · made ${row.actual}`
    : `${row.label.toLowerCase()} ${row.planned} / ${row.actual}`)).join(' · ')
}

/** 17-Dec: the facts of a BOM card in one line, its values only ('Raw material · Buy · INR 120.00'). */
export function bomFactLine(node: GraphNode, most = 3): string {
  return (node.bom_facts ?? []).slice(0, most).map((fact) => fact.value).filter(Boolean).join(' · ')
}

/** The 2nd and 3rd line of the top card: its type and place, and its numbers - 10-Dec: at the end of a path
 *  "End of this path · last invoice 21-Oct-2026" and its net sales, invoices and quantity; for a combination with
 *  no sales "No sales for this combination" and no numbers. */
export function topLines(node: GraphNode): [string, string] {
  // 17-Dec: an item / supplier has no sales: its type and description, and its BOM facts instead of the numbers;
  // a lifecycle card too (a planned build: planned vs actual)
  if (isSimulatedType(node.type)) {
    const plan = node.type === 'plan' ? planLine(node) : ''
    // a planned build's second line already read into its planned vs actual: not written twice
    const sub = plan && !node.plan_facts?.length ? '' : subOf(node)
    const second = [nameOf(node), sub].filter(Boolean).join(' · ')
    const fact = plan || bomFactLine(node) || factLine(node)
    return [node.path_state === 'end' ? `End of this path · ${second}` : second, fact]
  }
  if (node.path_state === 'empty') return ['No sales for this combination', '']
  if (node.path_state === 'end') {
    const last = node.last_invoice ? ` · last invoice ${node.last_invoice}` : ''
    const qty = node.quantity_text ? ` · qty ${node.quantity_text}` : ''
    return [`End of this path${last}`, `${factLine(node)}${qty}`]
  }
  return [[nameOf(node), subOf(node)].filter(Boolean).join(' · '), factLine(node)]
}

/** The words of a band's caption: 'Customers · 24' (the count in all, with Indian commas). */
export function captionOf(band: Band): string {
  return `${bandName(band.key)} · ${band.total.toLocaleString('en-IN')}`
}

// ---------------------------------------------------------------- the plan: bands, places, sizes

export interface TreePlan {
  top: GraphNode | undefined
  bands: ShownBand[]
  cards: { id: string; kind: CardKind; band: ShownBand | null; node: GraphNode | null; at: Spot }[]
  captions: { band: ShownBand; at: Spot }[] // the caption's left end and the middle of its line
  joints: { id: string; at: Spot }[]
  lines: [string, string, GraphEdge | null][] // from, to (node or joint ids) and the link a drop stands for
  card: Size
  topCard: Size
  rect: Rect
  height: number // px the drawing needs at normal size (the legend, the tree, the room under it)
  curves?: Line2D[] // 28-Dec: around a card - its lines (drawn by connectionLines2d, not by ECharts)
}

const LEGEND_ROOM = 40 // px for the legend over the tree (a phone: LEGEND_ROOM_NARROW)
const LEGEND_ROOM_NARROW = 56
/** 28-Dec: a card can have 15 kinds of cards around it: as many rows as their names need. */
function legendRoom(narrow: boolean, around: boolean, looks: number, width: number): number {
  const plain = narrow ? LEGEND_ROOM_NARROW : LEGEND_ROOM
  if (!around) return plain
  const row = Math.max(1, Math.floor((width - (narrow ? 40 : 180)) / (narrow ? 80 : 88)))
  return Math.max(plain, Math.ceil(looks / row) * 28 + 12)
}
const looksOf = (cards: { node: GraphNode | null }[]) => LOOK_ORDER.filter((look) => cards.some((card) => card.node && lookOf(card.node) === look))

const sideRoom = (view: GraphView) => (view.around && !view.narrow ? ZOOM_ROOM : EDGE_ROOM)

/** 28-Dec: the same for a card with its connections around it (y down here), as tall as its cards need. */
function planAround(data: GraphData, view: GraphView): TreePlan {
  const narrow = Boolean(view.narrow)
  const top = data.nodes.find((node) => node.id === view.center) ?? data.nodes[0]
  const others = data.nodes.filter((node) => node !== top)
  const width = view.width || (narrow ? 360 : 900)
  const topCard = { ...MIDDLE_CARD, height: MIDDLE_CARD.height + (top?.about ? ABOUT_HIGH : 0) }
  const [side, half] = [topCard.width / 2, topCard.height / 2]
  const plan = acrossPlan(others.map((node) => node.id), { side, up: half, down: half }, { width, height: view.height ?? 0, need: boxNeed(others, cardWidth) })
  const at = (spot?: { x: number; y: number }): Spot => [spot?.x ?? 0, -(spot?.y ?? 0)]
  const { box } = plan
  const rect: Rect = [box.left, -box.top, box.right, -box.bottom]
  const scale = Math.min(MOST_SCALE, (width - 2 * sideRoom(view)) / (rect[2] - rect[0] + 2 * RING))
  const height = legendRoom(narrow, true, looksOf(data.nodes.map((node) => ({ node }))).length, width) + (rect[3] - rect[1] + 2 * RING) * scale + 2 * EDGE_ROOM
  return {
    top, bands: [], captions: [], card: { width: plan.chip.w, height: plan.chip.h }, topCard,
    cards: [...(top ? [{ id: top.id, kind: 'top' as const, band: null, node: top, at: [0, 0] as Spot }] : []),
      ...others.map((node) => ({ id: node.id, kind: 'card' as const, band: null, node, at: at(plan.spots.get(node.id)) }))],
    joints: [], lines: [], rect, height,
    curves: others.map((node) => ({ id: node.id, colour: LOOK_COLOURS[lookOf(node)],
      points: (plan.lines.get(node.id) ?? []).map(({ x, y }): Spot => [x, -y]) })),
  }
}

/** Where everything of the tree goes (at normal size). */
export function planTree(data: GraphData, view: GraphView = {}): TreePlan {
  if (view.around) return planAround(data, view)
  const narrow = Boolean(view.narrow)
  const byId = new Map(data.nodes.map((node) => [node.id, node]))
  const top = (view.center && byId.get(view.center)) || data.nodes[0]
  const bands = shownBands(bandsOf(data, top, view.totals), top, new Set(view.expanded ?? []), narrow, view.pathTypes)
  const card = narrow ? CARD_NARROW : CARD
  const topCard = narrow ? TOP_CARD_NARROW : TOP_CARD
  const width = view.width || (narrow ? 360 : 900)
  const input: BandIn[] = bands.map((band) => ({ key: band.key, cards: band.shown.length + band.extra.length, linked: band.shown.length }))
  const layout = treeLayout(topCard, card, input, width - 2 * EDGE_ROOM, narrow ? SPACING_NARROW : SPACING)
  const cards: TreePlan['cards'] = top ? [{ id: top.id, kind: 'top', band: null, node: top, at: layout.top }] : []
  const idOf = new Map<string, string>([['top', top?.id ?? '']])
  const linkOf = new Map<string, GraphEdge | null>()
  bands.forEach((band, b) => {
    const spots = layout.bands[b].cards
    band.shown.forEach((node, i) => {
      cards.push({ id: node.id, kind: 'card', band, node, at: spots[i] })
      idOf.set(`${band.key}#${i}`, node.id)
      linkOf.set(node.id, band.links.get(node.id) ?? null)
    })
    band.extra.forEach((kind, i) => cards.push({ id: `${kind}:${band.key}`, kind, band, node: null, at: spots[band.shown.length + i] }))
  })
  const lines: TreePlan['lines'] = layout.lines.map(([from, to]) => {
    const target = idOf.get(to) ?? to
    return [idOf.get(from) ?? from, target, linkOf.get(target) ?? null]
  })
  const captions = bands.map((band, b) => ({ band, at: layout.bands[b].caption }))
  const height = legendRoom(narrow, false, looksOf(cards).length, width) + (layout.rect[3] - layout.rect[1]) + EDGE_ROOM + 2 * RING
  return { top, bands, cards, captions, joints: layout.joints, lines, card, topCard, rect: layout.rect, height }
}

/** The px the drawing needs to show the whole tree at normal size (GraphChart makes its box that tall, within
 *  its limits). */
export function treeHeight(data: GraphData, view: GraphView = {}): number {
  return Math.ceil(planTree(data, view).height)
}

/** Where the series sits in the box: the tree at its own size (1 px of the layout = 1 px on the screen) in the
 *  middle of the box's width, under the legend; drawn smaller (not under MIN_SCALE) when it does not fit. ECharts
 *  fits the box around the points' centres into the frame, so what sticks out of them (the cards' halves, the
 *  captions) is added round it, scaled too (the cards are drawn at the same scale). side: px kept free at the box's sides; middle:
 *  in the middle of the room's height too. */
export function frameOf(points: Spot[], rect: Rect, box: Size, top: number, most = 1, side = EDGE_ROOM, middle = false):
  { left: number; top: number; width: number; height: number; scale: number } {
  let [minX, maxX] = [Math.min(...points.map((p) => p[0])), Math.max(...points.map((p) => p[0]))]
  let [minY, maxY] = [Math.min(...points.map((p) => p[1])), Math.max(...points.map((p) => p[1]))]
  if (!points.length) [minX, maxX, minY, maxY] = [0, 0, 0, 0]
  if (maxX === minX) { minX -= 1; maxX += 1 }
  if (maxY === minY) { minY -= 1; maxY += 1 }
  const all: Rect = [Math.min(rect[0] - RING, minX), Math.min(rect[1] - RING, minY), Math.max(rect[2] + RING, maxX), Math.max(rect[3] + RING, maxY)]
  const room = { width: box.width - 2 * side, height: box.height - top - EDGE_ROOM }
  const scale = Math.max(MIN_SCALE, Math.min(most, room.width / (all[2] - all[0]), room.height / (all[3] - all[1])))
  const round = (n: number) => Math.round(n * 10) / 10
  return {
    left: round(side + Math.max(0, (room.width - (all[2] - all[0]) * scale) / 2) + (minX - all[0]) * scale),
    top: round(top + (middle ? Math.max(0, (room.height - (all[3] - all[1]) * scale) / 2) : 0) + (minY - all[1]) * scale),
    width: round((maxX - minX) * scale), height: round((maxY - minY) * scale), scale,
  }
}

export function buildGraphOption(data: GraphData, colours: Colours, view: GraphView = {}): EChartsCoreOption {
  const narrow = Boolean(view.narrow)
  const byId = new Map(data.nodes.map((node) => [node.id, node]))
  const plan = planTree(data, view)
  const { top } = plan
  const box = { width: view.width || (narrow ? 360 : 900), height: view.height || Math.max(narrow ? 440 : 580, plan.height) }
  const present = looksOf(plan.cards)
  const legendTop = legendRoom(narrow, Boolean(view.around), present.length, box.width)
  const muted = colours.muted
  const shadow = colours.dark ? 'rgba(0,0,0,.5)' : 'rgba(17,16,16,.12)'

  const shade = (over: boolean) => {
    const { blur, down, colour } = boxShadow(colours, over)
    return { shadowBlur: blur, shadowOffsetY: down, shadowColor: colour }
  }

  // every point ECharts places: the cards, the captions (by their middle) and the joints of the lines
  const captionPictures = plan.captions.map(({ band, at }) => {
    const [symbol, width, height] = captionPicture(captionOf(band), colours)
    return { band, symbol, size: [width, height], at: [at[0] + width / 2, at[1]] as Spot }
  })
  const points: Spot[] = [...plan.cards.map((c) => c.at), ...captionPictures.map((c) => c.at), ...plan.joints.map((j) => j.at)]
  const { scale, ...frame } = frameOf(points, plan.rect, box, legendTop, view.around ? MOST_SCALE : 1, sideRoom(view), view.around)
  const sized = (size: Size) => [Math.round((size.width + 2 * RING) * scale * 10) / 10, Math.round((size.height + 2 * RING) * scale * 10) / 10]

  const nodes = [
    ...plan.cards.map((card) => {
      const node = card.node
      // (the '+5 more' card of a band: the look of its cards, a mixed one's neutral grey)
      const looks = new Set(card.band?.nodes.map(lookOf))
      const look = looks.size === 1 ? [...looks][0] : card.band?.type ?? 'customer'
      if (card.kind === 'top' && node) {
        const [second, fact] = topLines(node)
        return {
          id: node.id, name: node.label, category: LOOK_ORDER.indexOf(lookOf(node)), x: card.at[0], y: card.at[1],
          ...(view.around ? { tooltip: { show: Boolean(node.about?.full) } } : {}), // (it covered the card: its details are in the panel)
          symbol: cardPicture('top', plan.topCard, lookOf(node), [node.label, second, fact, node.about?.text ?? ''], colours, true),
          symbolSize: sized(plan.topCard),
        }
      }
      if (card.kind === 'card' && node && view.around) {
        const { symbol, cut } = boxPicture(node, plan.card, colours, node.id === view.selected)
        const wide = plan.card.width * scale
        return {
          id: node.id, name: node.label, category: LOOK_ORDER.indexOf(lookOf(node)), x: card.at[0], y: card.at[1], symbol, symbolSize: sized(plan.card),
          // only a name that is cut: whole, on the lower edge of its own box (never on another name)
          tooltip: cut ? {
            extraCssText: `max-width:${Math.round(wide)}px;white-space:normal;padding:4px 9px;`,
            position: (_at: number[], _of: unknown, _box: unknown, rect: { x: number; y: number; width: number; height: number } | null, size: { contentSize: number[] }) =>
              (rect ? [card.at[0] < 0 ? rect.x + RING * scale : rect.x + rect.width - RING * scale - size.contentSize[0], rect.y + rect.height - (RING + TIP_IN) * scale] : _at),
          } : { show: false },
        }
      }
      if (card.kind === 'card' && node) {
        const link = card.band?.links.get(node.id)
        return {
          id: node.id, name: node.label, category: LOOK_ORDER.indexOf(lookOf(node)), x: card.at[0], y: card.at[1],
          symbol: cardPicture('card', plan.card, lookOf(node), [node.label, linkFact(node, link)], colours, node.id === view.selected),
          symbolSize: sized(plan.card),
        }
      }
      const band = card.band as ShownBand
      return {
        id: card.id, name: extraWords(card.kind as 'more', band)[0], x: card.at[0], y: card.at[1],
        symbol: cardPicture(card.kind, plan.card, look, extraWords(card.kind as 'more', band), colours),
        symbolSize: sized(plan.card), itemStyle: { shadowBlur: 0 },
      }
    }),
    ...captionPictures.map(({ band, symbol, size, at }) => ({
      id: `cap:${band.key}`, name: captionOf(band), x: at[0], y: at[1], symbol,
      symbolSize: [Math.round(size[0] * scale * 10) / 10, Math.round(size[1] * scale * 10) / 10],
      itemStyle: { shadowBlur: 0 }, tooltip: { show: false }, emphasis: { disabled: true },
    })),
    ...plan.joints.map((joint) => ({
      id: joint.id, name: '', x: joint.at[0], y: joint.at[1], symbol: 'circle', symbolSize: 0,
      itemStyle: { opacity: 0, shadowBlur: 0 }, tooltip: { show: false }, emphasis: { disabled: true },
    })),
  ]

  const drawn = new Set(nodes.map((node) => node.id))
  const inTree = new Set(plan.lines.map(([, , link]) => link?.id).filter(Boolean))
  const links = [
    // the org chart: the trunk, the gutter, the buses and the drops (a drop carries its link's tooltip)
    ...plan.lines.map(([source, target, link]) => ({
      source, target, ...(link ? { edgeId: link.id, kind: link.type } : { tooltip: { show: false }, emphasis: { disabled: true } }),
      // a BOM or lifecycle link is a solid line too (a part of what is made / the chain); a document's or a "buys like" one is dashed
      lineStyle: link && !MONEY_EDGES.has(link.type) && !isLinkBand(link.type) ? { type: 'dashed' } : {},
    })),
    // the links between two cards under the top one (a similar customer of a customer under it ...)
    ...(view.around ? [] : data.edges).filter((edge) => !inTree.has(edge.id) && edge.source !== top?.id && edge.target !== top?.id
      && drawn.has(edge.source) && drawn.has(edge.target))
      .map((edge) => ({
        source: edge.source, target: edge.target, edgeId: edge.id, kind: edge.type,
        lineStyle: { type: 'dashed', curveness: 0.3, opacity: colours.dark ? 0.45 : 0.3 },
      })),
  ]

  return {
    animationDurationUpdate: 250,
    textStyle: { fontFamily: FONT },
    tooltip: {
      trigger: 'item', confine: true, enterable: false,
      backgroundColor: colours.surface, borderColor: colours.line, textStyle: { color: colours.ink, fontSize: 12, fontFamily: FONT },
      formatter: (params: { dataType?: string; data?: { id?: string; edgeId?: string } }) => {
        if (params.dataType === 'edge') {
          const edge = data.edges.find((e) => e.id === params.data?.edgeId)
          return edge ? edgeTip(edge, byId) : ''
        }
        const id = params.data?.id ?? ''
        const node = byId.get(id)
        if (node && node === top && view.around) return aboutTip(node)
        if (node && view.around) return `<div class="chart-tip-label">${escapeHtml(node.label)}</div>`
        if (node) {
          const link = plan.cards.find((card) => card.id === id)?.band?.links.get(id)
          const value = link?.amount_text || bomWords(link)
          const pair = link && value
            ? `<div class="chart-tip-row"><span class="chart-tip-name">${escapeHtml(linkWords(link.type))} · ${escapeHtml(cutText(top?.label ?? '', 30))}</span><b>${escapeHtml(value)}</b></div>`
            : ''
          return nodeTip(node) + pair
        }
        const [kind, key] = [id.slice(0, id.indexOf(':')), id.slice(id.indexOf(':') + 1)]
        const band = plan.bands.find((b) => b.key === key)
        if (!band) return ''
        const plural = bandName(band.key).toLowerCase()
        if (kind === 'more') return `Show the other ${band.hidden.toLocaleString('en-IN')} ${plural} here`
        if (kind === 'less') return `Show only the top ${narrow ? BAND_LIMIT_NARROW : BAND_LIMIT} ${plural}`
        if (kind === 'all') return `Open the list of all ${band.total.toLocaleString('en-IN')} ${plural} of ${escapeHtml(top?.label ?? '')}`
        return ''
      },
    },
    legend: [{
      data: present.map((look) => ({ name: LOOK_NAMES[look], icon: `path://${LOOK_ICONS[look]}` })), top: 0, left: 'center', itemWidth: 14, itemHeight: 14,
      itemGap: narrow ? 8 : 14, textStyle: { color: colours.muted, fontSize: narrow ? 10 : 11, fontFamily: FONT },
      selectedMode: false, // a key to the colours only (hiding a type would leave its lines hanging)
      // the zoom buttons sit at the top right of the box: the legend keeps off them
      ...(view.width ? { width: Math.max(140, view.width - 110) } : {}),
    }],
    series: [{
      // layout 'none': the cards sit where graphLayout put them. roamTrigger 'global': drag and zoom anywhere on
      // the chart (GraphChart keeps the wheel off the empty space); nodeScaleRatio 1: the cards grow and shrink
      // with the zoom exactly as the distances do, so the tree keeps its shape
      type: 'graph', layout: 'none', roam: true, roamTrigger: 'global', draggable: false, nodeScaleRatio: 1, ...frame,
      scaleLimit: { min: 0.2, max: 5 },
      ...(view.zoom ? { zoom: view.zoom } : {}), ...(view.at ? { center: view.at } : {}),
      categories: LOOK_ORDER.map((look) => ({ name: LOOK_NAMES[look], itemStyle: { color: LOOK_COLOURS[look] } })),
      symbolKeepAspect: false,
      label: { show: false },
      itemStyle: view.around ? shade(false) : { shadowBlur: 8, shadowOffsetY: 2, shadowColor: shadow },
      // under the pointer: a stronger shadow, nothing else fades
      // 09-Dec: label off under the pointer too - ECharts drew the card's full name over it on hover (the card's
      // picture already has the name; the tooltip has the full one)
      emphasis: { focus: 'none', scale: view.around ? 1.025 : false, label: { show: false },
        itemStyle: view.around ? shade(true) : { shadowBlur: 16, shadowOffsetY: 3, shadowColor: colours.dark ? 'rgba(0,0,0,.7)' : 'rgba(17,16,16,.22)' }, lineStyle: { opacity: 0.95 } },
      select: { label: { show: false } }, blur: { label: { show: false } },
      lineStyle: { color: muted, opacity: colours.dark ? LINK_OPACITY_DARK : LINK_OPACITY, curveness: 0, width: 1.3 },
      edgeSymbol: ['none', 'none'],
      data: nodes,
      links,
    }],
  }
}
