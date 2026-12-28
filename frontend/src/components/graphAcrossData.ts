// 22-Dec (Vishnu: "drill down is the only option - add a drill across button with an animation: a product is shown,
// a click on across shows the list of customers who bought this product, as we had before; the same for all";
// first only in 3D). 28-Dec: this is the page's one picture (GraphConnections), in 2D and 3D: everything linked to
// one card - GET /api/graph/node for it: its top neighbours of every link type (a product: the
// customers who bought it, its category, its document pages; a customer: its products, sales person, state, sale
// type; a BOM / lifecycle card: its one-step bands). The 3D view draws them beside the card, the side panel lists
// them per band. 23-Dec: a card across shows the amount of its LINK to the anchor (never its own total); a band
// starts with its 5 biggest, "+5 more" adds the next 5 up to ACROSS_MOST (the rest: by the search), and a card found
// by the panel's search joins its band (shownAcross; a full band gives up its smallest card: makeRoom).
// 23-Dec: more than 25 products (the reply's group has `categories`): the band shows CATEGORY CARDS first
// (byCategory) - "Trochoid pumps, 210 products, INR 8 Cr" - and one of them opened shows its products in the same
// band. Such a card is a summary of THIS card's products, not the category itself: its id starts with CATEGORY_CARD
// ('within|...', never 'category:...'), so no details and no connections can be asked for it.
// 28-Dec (owner: "how we show product categories inside products, the same for RFQs, shipments ... they can go any place"):
// ANY group with many cards may come as such lists - RFQs: Won, Lost, Open; Shipments: Delivered, In transit; Service ... -
// each with its own open list (AcrossPicks.open); a card may stand in two groups (all parts used, and what it is made of).
// Pure (no React): the request, the bands and the drawn links.
import type { GraphCategorySum, GraphEdge, GraphNode, GraphNodeReply, GraphNodeType } from '../types'
import {
  EDGE_NAMES, type GraphLook, LOOK_NAMES, LOOK_ORDER, TYPE_NAMES, TYPE_PLURALS, bandName, graphReplies, isLinkBand, lookOf, splitId,
} from './graphData'

/** The id start of a link drawn from the card to a card across it (Graph3D colours those links). */
export const ACROSS_EDGE = 'across|'

/** The card types GET /api/graph/node answers for. */
export const ACROSS_TYPES: GraphNodeType[] = ['customer', 'product', 'category', 'sales_person', 'state', 'sale_type', 'document',
  'item', 'supplier', 'rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim', 'visit']

/** May this card become the middle card, with its connections? (A list card may not: it opens in place.) */
export function canDrillAcross(node: GraphNode): boolean {
  return ACROSS_TYPES.includes(node.type) && !isCategoryCard(node.id) && Boolean(acrossKey(node))
}

/** 23-Dec: the id start of a list card: a summary of the anchor's products of one category, its won RFQs ... (see the top). */
export const CATEGORY_CARD = 'within|'

export function isCategoryCard(id: string): boolean {
  return id.startsWith(CATEGORY_CARD)
}

/** The band (its key) a list card stands in: 'within|RFQS||won' -> 'RFQS|'. */
export function listBase(id: string, groups: AcrossGroup[]): string {
  return groups.find((group) => group.within && id.startsWith(`${CATEGORY_CARD}${group.within.base}|`))?.within?.base ?? ''
}

/** The key GET /api/graph/node is asked with: the card's own key, else the part of its id after the type. */
export function acrossKey(node: GraphNode): string {
  if (node.key) return node.key
  return node.id.includes(':') ? splitId(node.id)[1] : ''
}

/** Where a reply is kept for this session (graphData.graphReplies): a card's connections, or one list of a group. */
const cacheKey = (id: string, list?: { band: string; key: string }) => `|across|${id}${list ? `|${list.band}|in|${list.key}` : ''}`

/** The reply kept for this card ('customer:14'; list: the one with the cards of that list of a group). */
export function keptAcross(id: string, list?: { band: string; key: string }): GraphNodeReply | undefined {
  return graphReplies.get(cacheKey(id, list))
}

export function keepAcross(id: string, reply: GraphNodeReply, list?: { band: string; key: string }): void {
  graphReplies.set(cacheKey(id, list), reply)
}

/** How many cards a band shows first, and how many each "+5 more" adds. */
export const ACROSS_STEP = 5
/** The most cards of one band in the drawing (and what one reply brings): the others are found by the search. */
export const ACROSS_MOST = 25
/** The id end of a card drawn a second time (it stands in two groups), and the number of that copy. */
export const ACROSS_COPY = '#across'

/** The card a drawn id stands for (without ACROSS_COPY). */
export function acrossCardId(id: string): string {
  return id.replace(/#across\d+$/, '')
}

/** The ids the cards of these groups are drawn with: their own; a card of an earlier group too: a copy's. */
export function drawnIds(groups: AcrossGroup[]): string[][] {
  const times = new Map<string, number>()
  return groups.map((group) => group.cards.map(({ node: { id } }) => {
    const before = times.get(id) ?? 0
    times.set(id, before + 1)
    return before ? `${id}${ACROSS_COPY}${before}` : id
  }))
}

/** One card across: as it is drawn and listed (node: the amount of its LINK to the anchor - what this customer
 *  bought of this product - or none), the card itself (own: its own total) and the link (edge as
 *  the server sent it; drawn: from the anchor as it is drawn, an ACROSS_EDGE id). */
export interface AcrossCard {
  node: GraphNode
  own: GraphNode
  edge?: GraphEdge
  drawn: GraphEdge
}

/** One band across the card: its name ('Customers'), the link's words ('Bought'), its cards with their link to the
 *  card, how many are listed of how many in all, how many the next "+N more" adds (0: none), the net sales of the
 *  links listed (null: none carries any) and how many of it the server has sent. left: the band is full (ACROSS_MOST)
 *  - this many are only found by the search. within: a band that comes as lists (many products: their categories): the
 *  lists, how many cards they hold in all, and the one that is open ('' none: the cards are the lists). all: the number
 *  in its heading, when it is not that of its cards (RFQs · 900, its cards Won, Lost and Open). */
export interface AcrossGroup {
  key: string
  title: string
  link: string
  type: GraphNodeType
  looks: GraphLook[] // 23-Dec: what its cards are (graphData.lookOf), each once: all of the band's, not only those shown
  cards: AcrossCard[]
  shown: number
  total: number
  fetched: number
  more: number
  left: number
  amount: number | null
  all?: number
  within?: { base: string; band: string; open: string; count: number; words: string; categories: GraphCategorySum[] }
}

/** What is across one card: its bands, the cards across it (each once per band, the card itself never) and the links to
 *  draw (ACROSS_EDGE ids, from the card as it is drawn: anchor). */
export interface AcrossView {
  groups: AcrossGroup[]
  nodes: GraphNode[]
  edges: GraphEdge[]
}

/** A card found by the panel's search and picked: shown in its band also when "+5 more" has not reached it. */
export interface AcrossFound {
  group: string // the key of its band
  card: AcrossCard
}

/** The card with the numbers of its link instead of its own: a card never shows a total that is not of the anchor. */
function linkCard(node: GraphNode, edge?: GraphEdge): GraphNode {
  return { ...node, amount: edge?.amount ?? null, amount_text: edge?.amount_text ?? '', invoices: edge?.invoices,
    invoices_text: edge?.invoices_text, quantity: edge?.quantity, quantity_text: edge?.quantity_text }
}

/** The looks of a band's cards: by the reply's count of all its kinds, else of the cards sent. */
function looksOf(cards: AcrossCard[], kinds?: Record<string, number>): GraphLook[] {
  const found = new Set<string>(kinds ? Object.keys(kinds) : cards.map((card) => lookOf(card.node)))
  return LOOK_ORDER.filter((look) => found.has(look))
}

const sumOf = (cards: AcrossCard[]): number | null => cards.reduce<number | null>((sum, { edge }) =>
  (edge && typeof edge.amount === 'number' && Number.isFinite(edge.amount) ? (sum ?? 0) + edge.amount : sum), null)

function viewOf(groups: AcrossGroup[]): AcrossView {
  const cards = groups.flatMap((group) => group.cards)
  return { groups, nodes: cards.map((card) => card.node), edges: cards.map((card) => card.drawn) }
}

/** The bands of a node reply with every card it has, in the reply's own order of its groups (then any band it did
 *  not name) and cards (the server's: the biggest amount of the link first, by name without amounts). */
export function acrossView(reply: GraphNodeReply, anchor: string): AcrossView {
  const center = reply.node.id
  const own = (id: string) => (id === center ? anchor : id)
  const metas = reply.groups ?? []
  const byKey = new Map<string, AcrossGroup>()
  const seen = new Set<string>([center, anchor])
  // each card once per kind of link (28-Dec: a part a pump is made of is one of all its parts too)
  const linksOf = new Map<string, GraphEdge[]>()
  for (const edge of reply.edges ?? []) {
    const other = edge.source === center ? edge.target : edge.target === center ? edge.source : ''
    const links = linksOf.get(other) ?? []
    if (!links.some((one) => one.type === edge.type)) linksOf.set(other, [...links, edge])
  }
  const pairs = (reply.neighbours ?? []).flatMap((neighbour): [GraphNode, GraphEdge | undefined][] => {
    if (seen.has(neighbour.id)) return []
    seen.add(neighbour.id)
    return linksOf.get(neighbour.id)?.map((link): [GraphNode, GraphEdge] => [neighbour, link]) ?? [[neighbour, undefined]]
  })
  for (const [neighbour, link] of pairs) {
    const type = link?.type ?? 'other'
    const meta = metas.find((g) => (g.band ?? g.edge) === type && g.type === neighbour.type)
      ?? metas.find((g) => (g.band ?? g.edge) === type)
    const key = `${type}|${meta?.band ? '' : neighbour.type}`
    let group = byKey.get(key)
    if (!group) {
      const band = meta?.band
      group = {
        key, type: neighbour.type, looks: [], cards: [], shown: 0, total: meta?.total ?? 0, fetched: meta?.shown ?? 0, more: 0, left: 0, amount: null,
        // 23-Dec: a BOM band's own heading says what its cards are ('Used in assemblies'); no link words beside it
        title: meta?.title || (band && isLinkBand(band) ? bandName(band) : bandName(neighbour.type)),
        // (only a customer 'Bought' its products: a sales person, state or sale type has them without link words)
        link: type === 'other' || band || (neighbour.type === 'product' && type === 'BOUGHT' && reply.node.type !== 'customer') ? '' : EDGE_NAMES[type] ?? '',
      }
      byKey.set(key, group)
    }
    group.cards.push({ node: linkCard(neighbour, link), own: neighbour, edge: link, drawn: link
      ? { ...link, id: `${ACROSS_EDGE}${link.id}`, source: own(link.source), target: own(link.target) }
      : { id: `${ACROSS_EDGE}${anchor}|${neighbour.id}`, source: anchor, target: neighbour.id, type: 'other' } })
  }
  const order = (group: AcrossGroup) => {
    const at = metas.findIndex((g) => group.key.startsWith(`${g.band ?? g.edge}|`))
    return at < 0 ? metas.length : at
  }
  return viewOf([...byKey.values()].map((group) => {
    const count = group.cards.length
    // a card sent for this band but shown in an earlier one is not counted twice
    const kinds = metas.find((g) => g.kinds && group.key.startsWith(`${g.band ?? g.edge}|`))?.kinds
    return { ...group, looks: looksOf(group.cards, kinds), shown: count, total: Math.max(group.total - Math.max(0, group.fetched - count), count), amount: sumOf(group.cards) }
  }).sort((a, b) => order(a) - order(b)))
}

/** What the cards of a list are ('RFQs'): the words of its card and of its group ('900 RFQs in 3 lists'). */
const LIST_TYPES: Record<string, GraphNodeType> = { ticket_open: 'ticket', ticket_closed: 'ticket', claim: 'claim', visit: 'visit' }
const PLURALS: Partial<Record<GraphNodeType, string>> = { item: 'parts', visit: 'records' }
const countWords = (count: number, words: string) => `${count.toLocaleString('en-IN')} ${count === 1 ? words.replace(/s$/, '') : words}`
const sizeOf = (category: GraphCategorySum) => category.count ?? category.products

/** A list card: the anchor's products of one category, its won RFQs ... (its amount: of the anchor's link to them). */
function categoryCard(category: GraphCategorySum, group: AcrossGroup, anchor: string): AcrossCard {
  const id = `${CATEGORY_CARD}${group.key}|${category.key}`
  const { amount, amount_text, quantity, quantity_text, invoices, invoices_text } = category
  // (no sales on such a link: the card says only how many)
  const link: GraphEdge = { id: `${ACROSS_EDGE}${anchor}|${id}`, source: anchor, target: id, type: group.key.split('|')[0],
    amount: amount ?? undefined, amount_text, quantity, quantity_text, invoices, invoices_text }
  // (it looks like the cards it holds; a product category like a category)
  const type: GraphNodeType = group.type === 'product' ? 'category' : LIST_TYPES[category.key] ?? group.type
  const words = group.type === 'product' ? 'products' : type === 'visit' ? TYPE_PLURALS.visit : PLURALS[type] ?? TYPE_PLURALS[type]
  const node: GraphNode = { id, type, type_name: TYPE_NAMES[type], key: category.key, label: category.label,
    sub: countWords(sizeOf(category), words), amount, amount_text, quantity, quantity_text, invoices, invoices_text }
  return { node, own: node, edge: link, drawn: link }
}

/** The key of a band's products of one category (its own: how many are shown and what was found is per category). */
export function categoryKey(group: string, category: string): string {
  return `${group}|in|${category}`
}

const BY_CATEGORY = 'Product categories'

/** The bands with those that come as lists as such: the list cards, or - open (the band's key -> the list's) and its
 *  cards read (listOf) - the cards of the open one. Any other band as it is. */
export function byCategory(view: AcrossView, reply: GraphNodeReply, anchor: string, open: Record<string, string> = {},
  listOf: (list: { band: string; key: string }) => GraphNodeReply | undefined = () => undefined): AcrossView {
  return viewOf(view.groups.map((group) => {
    const meta = reply.groups?.find((one) => one.categories?.length && group.key === `${one.band ?? one.edge}|${one.band ? '' : one.type}`)
    const categories = meta?.categories
    if (!categories) return group
    const band = meta.band ?? meta.type
    const products = meta.type === 'product'
    const words = countWords(meta.total, products ? 'products' : PLURALS[meta.type] ?? TYPE_PLURALS[meta.type])
    const within = { base: group.key, band, open: '', count: meta.total, words, categories }
    const chosen = categories.find((one) => one.key === open[group.key])
    const list = chosen && listOf({ band, key: chosen.key })
    if (chosen && list) {
      const cards = acrossView(list, anchor).groups.find((one) => one.key === group.key)?.cards ?? []
      return { ...group, key: categoryKey(group.key, chosen.key), title: products ? `Products in ${chosen.label}` : `${group.title} · ${chosen.label}`,
        looks: looksOf(cards), cards, shown: cards.length, total: Math.max(sizeOf(chosen), cards.length), fetched: cards.length,
        amount: sumOf(cards), within: { ...within, open: chosen.key } }
    }
    const cards = categories.map((one) => categoryCard(one, group, anchor))
    return { ...group, title: !products ? group.title : meta.band ? `${group.title}, by category` : BY_CATEGORY, type: products ? 'category' : group.type,
      looks: looksOf(cards), cards, shown: cards.length, total: cards.length, fetched: cards.length, amount: sumOf(cards), within,
      ...(products ? {} : { all: meta.total }) }
  }))
}

/** The search's answer with the lists whose name holds the text too (the list cards of `all`'s bands). */
export function withFoundCategories(found: AcrossGroup[], all: AcrossView, anchor: string, q: string): AcrossGroup[] {
  const text = q.trim().toLowerCase()
  const bands = all.groups.flatMap((group) => {
    if (!group.within) return []
    const products = group.type === 'category' || group.type === 'product'
    const base = { ...group, key: group.within.base, title: products ? BY_CATEGORY : group.title, type: products ? 'product' as const : group.type,
      within: undefined, all: undefined }
    const cards = group.within.categories.filter((one) => one.label.toLowerCase().includes(text)).map((one) => categoryCard(one, base, anchor))
    return cards.length ? [{ ...base, key: `${base.key}|categories`, looks: looksOf(cards), cards, shown: cards.length, total: cards.length, amount: sumOf(cards) }] : []
  })
  return [...bands, ...found]
}

const idsOf = (group: AcrossGroup) => new Set(group.cards.map((card) => card.node.id))

/** Is a found card one of this band's? (The band that has it already, else the one it was found in.) */
function foundIn(group: AcrossGroup, found: AcrossFound[], all: AcrossGroup[]): AcrossCard[] {
  const mine = idsOf(group)
  return found.filter(({ group: key, card }) => mine.has(card.node.id)
    || (key === group.key && !all.some((other) => idsOf(other).has(card.node.id)))).map(({ card }) => card)
}

/** What is shown of the bands: the first ACROSS_STEP cards of each and those added since (extra, per band), then
 *  the cards found by the search - each card once, at most ACROSS_MOST of a band; never those that made room (out). */
export function shownAcross(view: AcrossView, extra: Record<string, number> = {}, found: AcrossFound[] = [], out: string[] = []): AcrossView {
  return viewOf(view.groups.map((group) => {
    const picked = foundIn(group, found, view.groups).slice(-ACROSS_MOST)
    const skip = new Set([...picked.map((card) => card.node.id), ...out])
    const open = group.cards.filter((card) => !skip.has(card.node.id)) // (the reply's first ACROSS_MOST)
    const plain = open.slice(0, Math.min(ACROSS_STEP + (extra[group.key] ?? 0), ACROSS_MOST - picked.length))
    const cards = [...plain, ...picked]
    const total = Math.max(group.total, cards.length)
    const rest = total - cards.length
    const more = Math.min(ACROSS_STEP, rest, ACROSS_MOST - cards.length, open.length - plain.length)
    return { ...group, cards, shown: cards.length, total, amount: sumOf(cards), more, left: more > 0 ? 0 : rest }
  }))
}

/** The card a full band gives up for one the search found: the smallest amount (none counts as the smallest; of two
 *  the same, the later one), never the selected card. null: the band has room. */
export function makeRoom(group: AcrossGroup | undefined, selected: string | null): string | null {
  if (!group || group.cards.length < ACROSS_MOST) return null
  const size = (card: AcrossCard) => card.edge?.amount ?? -Infinity
  const open = group.cards.filter((card) => card.node.id !== selected)
  return open.reduce((least, card) => (size(card) <= size(least) ? card : least)).node.id
}

/** What the user did with the connections shown: the cards "+5 more" added per band, the cards the search added, those
 *  that made room for them, the open list per band (its key -> the list's), the text in the search box and the card whose
 *  details are shown ('': the middle one). */
export interface AcrossPicks {
  more: Record<string, number>
  found: AcrossFound[]
  out: string[]
  open: Record<string, string>
  find: string
  selected: string
}

export const NO_PICKS: AcrossPicks = { more: {}, found: [], out: [], open: {}, find: '', selected: '' }

/** The picks with one card the search found added to its band (group: its key in `view`); a full band gives up one. */
export function withFound<T extends AcrossPicks>(picks: T, view: AcrossView, group: string, card: AcrossCard, selected: string | null): T {
  const now = shownAcross(view, picks.more, picks.found, picks.out)
  if (now.nodes.some((one) => one.id === card.node.id)) return picks
  const gone = makeRoom(now.groups.find((one) => one.key === group), selected)
  return { ...picks, found: [...picks.found.filter((one) => one.card.node.id !== gone), { group, card }],
    out: [...picks.out.filter((id) => id !== card.node.id), ...(gone ? [gone] : [])] }
}

/** The way back from an open list to all of them. */
export function backWords(group: AcrossGroup): string {
  return group.type === 'product' ? 'All categories' : 'All lists'
}

/** 'Search to find the other 642': the short line of a full band, in its heading in the drawing and in the panel. */
export function searchWords(left: number): string {
  return `Search to find the other ${left.toLocaleString('en-IN')}`
}

/** The words in the empty search box, by the cards there are: 'Find a customer, sales person…'. */
export function findWords(groups: AcrossGroup[]): string {
  const names = [...new Set(groups.flatMap((group) => (group.type === 'category' && group.within ? ['product' as const] : group.looks)).map((look) => LOOK_NAMES[look]))].slice(0, 2)
    .map((name) => (/^[A-Z]{2}/.test(name) ? name : name.toLowerCase()))
  return `Find ${/^([aeiou]|RFQ)/.test(names[0] ?? '') ? 'an' : 'a'} ${names.join(', ').length > 24 ? names[0] : names.join(', ')}…`
}
