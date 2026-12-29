// The connections of one card (GET /api/graph/node?connections=1), in 2D and 3D (GraphConnections): everything linked to it, in
// groups - a product: the customers who bought it, its RFQs, parts, shipments ... 28-Dec (owner: "too many, not able to
// see"): the drawing and the panel show ONE CARD for each group (groupCard): its name and how many ("RFQs", "301"); a click
// opens all of them in a popup (GraphListPopup, listOf), where the group's lists (won, lost ...; products by category) are the
// filters. A group of one record: that record's own card. A list card's id starts with LIST_CARD: it is no record - no
// details, no connections of its own. Amounts beside a record are those of its LINK to the card in the middle, never its own
// total. Pure (no React).
import type { GraphCategorySum, GraphEdge, GraphNode, GraphNodeReply, GraphNodeType } from '../types'
import { invoiceWords } from '../charts/graphLook'
import { shortIndian } from '../charts/pickChart'
import {
  type GraphLook, LOOK_NAMES, LOOK_ORDER, TYPE_NAMES, TYPE_PLURALS, bandName, graphReplies, isLinkBand, lookOf, splitId,
} from './graphData'

/** The id start of a link drawn from the card to a card across it (Graph3D colours those links). */
export const ACROSS_EDGE = 'across|'

/** The card types GET /api/graph/node answers for. */
export const ACROSS_TYPES: GraphNodeType[] = ['customer', 'product', 'category', 'sales_person', 'state', 'sale_type', 'document',
  'item', 'supplier', 'rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim', 'visit']

/** May this card become the middle card, with its connections? (A list card may not: it opens as a list.) */
export function canDrillAcross(node: GraphNode): boolean {
  return ACROSS_TYPES.includes(node.type) && !isListCard(node.id) && Boolean(acrossKey(node))
}

/** The id start of a list card: a group of the card in the middle, or (found by the search) one of its lists. */
export const LIST_CARD = 'within|'
export const isListCard = (id: string): boolean => id.startsWith(LIST_CARD)

/** base: the group (AcrossGroup.key: always one '|' in it), key: one of its lists ('': all of the group). */
const listId = (base: string, key = '') => `${LIST_CARD}${base}|${key}`
export function listOfId(id: string): { base: string; key: string } {
  const [edge, type, ...key] = id.slice(LIST_CARD.length).split('|')
  return { base: `${edge}|${type}`, key: key.join('|') }
}

/** The key GET /api/graph/node is asked with: the card's own key, else the part of its id after the type. */
export function acrossKey(node: GraphNode): string {
  if (node.key) return node.key
  return node.id.includes(':') ? splitId(node.id)[1] : ''
}

// 28-Dec (owner: "when I select related it shows only related; when I click then only it shows whole"): a card is seen INSIDE
// the cards the user came through - only what is related to all of them - or whole, for everyone (ACROSS: Show connections).
/** One name for a card seen only for these cards (none: the whole card): its replies are kept under it. */
export const viewKey = (id: string, only: string[] = []): string => [id, ...only].join('\n')
export function splitView(view: string): { id: string; only: string[] } {
  const [id, ...only] = view.split('\n')
  return { id, only }
}

const ONLY_MOST = 6 // cards a view may be narrowed to (the server's limit): the last ones
/** The cards that narrow the next one, when the user goes inside from this card: those before it, and this card. */
export const insideOf = (id: string, only: string[], next: string): string[] =>
  [...only.filter((one) => one !== id), id].filter((one) => one !== next).slice(-ONLY_MOST)

/** One page of a list: its group's band, the list's key ('': the whole group), the text looked for in it, from which card on. */
export interface AcrossPage { band: string; key: string; q: string; offset: number }

/** Where a reply is kept for this session (graphData.graphReplies): a card's connections, or one page of a list of them.
 *  id: the card, or its viewKey. */
const cacheKey = (id: string, page?: AcrossPage) =>
  `|across|${id}${page ? `|${JSON.stringify([page.band, page.key, page.q.toLowerCase(), page.offset])}` : ''}`

/** The reply kept for this card ('customer:14'; page: that page of a list of it). */
export function keptAcross(id: string, page?: AcrossPage): GraphNodeReply | undefined {
  return graphReplies.get(cacheKey(id, page))
}

export function keepAcross(id: string, reply: GraphNodeReply, page?: AcrossPage): void {
  graphReplies.set(cacheKey(id, page), reply)
}

/** The name of a card, from any reply kept ('': in none yet) - a card known only by its id: from an address. */
export function knownName(id: string): string {
  for (const reply of graphReplies.values()) {
    const card = [reply.node, ...(reply.neighbours ?? [])].find((one) => one?.id === id) ?? reply.only?.find((one) => one.id === id)
    if (card?.label) return card.label
  }
  return ''
}

// 28-Dec (owner: "when I click Show connections nothing changed, why"): a single record - an RFQ, a shipment ... - often holds no
// more than its related view shows. (The others hold much more, and can be slow to read.)
export const RECORD_TYPES: GraphNodeType[] = ['rfq', 'plan', 'shipment', 'serial', 'ticket', 'claim', 'visit']

/** Do both views of a card - related, and whole - show the same: its groups, how many in each, its own and their amounts? (An amount
 *  only one of them has says nothing: a related view leaves it out where it is not known for these cards.) */
export function sameConnections(a: GraphNodeReply, b: GraphNodeReply, anchor: string): boolean {
  const same = (x?: number | null, y?: number | null) => !x || !y || Math.round(x) === Math.round(y)
  const [one, other] = [a, b].map((reply) => new Map(acrossView(reply, anchor).map((group) => [group.key, group])))
  return one.size === other.size && [...one].every(([key, group]) => group.total === other.get(key)?.total && same(group.amount, other.get(key)?.amount))
    && same(a.node.amount, b.node.amount) && same(a.node.quantity, b.node.quantity) && same(a.node.invoices, b.node.invoices)
}

/** How many cards of a group one reply brings (a page of the list popup). */
export const ACROSS_MOST = 25
/** The id end of a card drawn a second time (it stands in two groups), and the number of that copy. */
export const ACROSS_COPY = '#across'

/** The card a drawn id stands for (without ACROSS_COPY). */
export function acrossCardId(id: string): string {
  return id.replace(/#across\d+$/, '')
}

/** The ids these cards are drawn with: their own; one drawn already (the same record in two groups): a copy's. */
export function drawnIds(cards: AcrossCard[]): string[] {
  const times = new Map<string, number>()
  return cards.map(({ node: { id } }) => {
    const before = times.get(id) ?? 0
    times.set(id, before + 1)
    return before ? `${id}${ACROSS_COPY}${before}` : id
  })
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

/** One group of the connections. band: its name on the server; looks: what its cards are, each once; cards: those the reply
 *  has; total: how many there are; amount: of all of them (null: not known, or none); lists: won, lost ... (many records only). */
export interface AcrossGroup {
  key: string
  band: string
  title: string
  type: GraphNodeType
  looks: GraphLook[]
  cards: AcrossCard[]
  total: number
  amount: number | null
  lists?: GraphCategorySum[]
  same?: boolean // inside a path: the same cards for everyone
}

/** A card found by the panel's search and picked: its details are shown. */
export interface AcrossFound {
  group: string // the key of its group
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

const sumOf = (amounts: (number | null | undefined)[]): number | null => amounts.reduce<number | null>((sum, amount) =>
  (typeof amount === 'number' && Number.isFinite(amount) ? (sum ?? 0) + amount : sum), null)

/** The groups of a node reply with the cards it has, in the reply's own order of its groups (then any it did not name) and
 *  cards. anchor: the id the middle card is drawn with. */
export function acrossView(reply: GraphNodeReply, anchor: string): AcrossGroup[] {
  const center = reply.node.id
  const own = (id: string) => (id === center ? anchor : id)
  const metas = reply.groups ?? []
  const byKey = new Map<string, AcrossGroup & { fetched: number }>()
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
    const band = meta?.band
    const key = `${type}|${band ? '' : neighbour.type}`
    let group = byKey.get(key)
    if (!group) {
      group = {
        key, band: band ?? neighbour.type, type: band ? meta.type : neighbour.type, looks: [], cards: [], total: meta?.total ?? 0, fetched: meta?.shown ?? 0, amount: null,
        ...(meta?.categories?.length ? { lists: meta.categories } : {}), ...(meta?.same_for_all ? { same: true } : {}),
        title: meta?.title || (band && isLinkBand(band) ? bandName(band) : bandName(neighbour.type)),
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
  return [...byKey.values()].map(({ fetched, ...group }): AcrossGroup => {
    const count = group.cards.length
    // a card sent for this group but shown in an earlier one is not counted twice
    const total = Math.max(group.total - Math.max(0, fetched - count), count)
    const kinds = metas.find((g) => g.kinds && group.key.startsWith(`${g.band ?? g.edge}|`))?.kinds
    return { ...group, looks: looksOf(group.cards, kinds), total,
      amount: group.lists ? sumOf(group.lists.map((one) => one.amount)) : total === count ? sumOf(group.cards.map(({ edge }) => edge?.amount)) : null }
  }).sort((a, b) => order(a) - order(b))
}

// the groups whose amount says something (what was bought or quoted); of the others - sales people, states ... - it is the
// middle card's own sales once more
const WITH_AMOUNT: GraphNodeType[] = ['customer', 'product', 'rfq']

const ONE_NAMES: Record<string, string> = { Parts: 'Part', 'Production orders': 'Production order', 'Products quoted': 'Product quoted',
  'Serials built': 'Serial built', 'Serials shipped': 'Serial shipped' }
/** 'Sales people' -> 'Sales person': the name of a group of one record. */
function oneName(title: string): string {
  const type = LOOK_ORDER.find((look) => TYPE_PLURALS[look as GraphNodeType]?.toLowerCase() === title.toLowerCase())
  return ONE_NAMES[title] ?? (type ? TYPE_NAMES[type as GraphNodeType] : title)
}

function listCard(anchor: string, id: string, group: AcrossGroup, label: string, many: number, amount?: number | null): AcrossCard {
  const [count, small] = [many.toLocaleString('en-IN'), amount ? `INR ${shortIndian(amount)}${group.type === 'rfq' ? ' quoted' : ''}` : ''] // (an RFQ's value is no sale)
  const { item_type, item_kind } = group.looks.length === 1 ? group.cards[0]?.own ?? {} : {} // (cards of one kind: its colour and icon)
  const node: GraphNode = { id, type: group.type, type_name: TYPE_NAMES[group.type], key: '', label, sub: '', amount: null, amount_text: '',
    line: small ? `${count} · ${small}` : count, box: { count, small },
    ...(item_type ? { item_type } : {}), ...(item_kind ? { item_kind } : {}) }
  return { node, own: node, drawn: { id: `${ACROSS_EDGE}${anchor}|${id}`, source: anchor, target: id, type: group.key.split('|')[0] } }
}

/** The one card of a group, in the drawing and the panel: its name and how many it has; a group of one record: that record. */
export function groupCard(group: AcrossGroup, anchor: string): AcrossCard {
  const [first] = group.cards
  if (group.total === 1) return { ...first, node: { ...first.node, line: oneName(group.title), box: { small: oneName(group.title) } } }
  return listCard(anchor, listId(group.key), group, group.title, group.total, WITH_AMOUNT.includes(group.type) ? group.amount : null)
}

/** The list popup open on a card, as its place keeps it: its group (AcrossGroup.key), the filter chosen ('': all), the text
 *  looked for, how many pages were read and how far it was scrolled. most: how many rows are shown (none: all of them, page by
 *  page); before: the pages and the scroll place the search will go back to. */
export interface ListPopup { base: string; key: string; q: string; pages: number; top: number; most?: number; before?: { pages: number; top: number } }

/** How many rows a list popup opens with, and how many "Show 10 more" adds. */
export const LIST_FIRST = 5
export const LIST_STEP = 10

/** One group of a card's connections: what the popup shows. */
export interface AcrossList { base: string; band: string; type: GraphNodeType; title: string; count: number; look: GraphLook
  filters: { key: string; label: string; count: number }[]
  products: boolean // its filters are product categories (Show connections opens the one chosen, whole)
}

/** That list of these groups; null: the card has no such list. only: the names of the cards it is narrowed to. */
export function listOf(groups: AcrossGroup[], base: string, middle: GraphNode, only = ''): AcrossList | null {
  const group = groups.find((one) => one.key === base)
  if (!group) return null
  return { base, band: group.band, type: group.type, title: `${group.title} of ${middle.label}${only ? ` for ${only}` : ''}`, count: group.total,
    look: group.looks.length === 1 ? group.looks[0] : group.type, products: group.type === 'product',
    filters: (group.lists ?? []).map(({ key, label, count, products }) => ({ key, label, count: count ?? products })) }
}

/** A product category as a card of its own. */
export const categoryNode = (name: string): GraphNode => ({ id: `category:${name}`, type: 'category', type_name: TYPE_NAMES.category, key: name, label: name,
  sub: '', amount: null, amount_text: '' })

/** The amount of a card's row in the list popup: of its link to the card in the middle. */
const rowAmount = ({ own, edge }: AcrossCard) => edge?.amount ?? (own.type === 'rfq' ? own.amount : null)

// the order the server lists them in (graph_across.py): the biggest amount first, the newest first; of the others nothing is said
const BIGGEST_FIRST: GraphNodeType[] = ['rfq', 'product', 'customer', 'sales_person', 'state', 'sale_type']
const NEWEST_FIRST: GraphNodeType[] = ['shipment', 'plan', 'ticket', 'claim', 'visit']

/** What the rows of a list are: 'Top 5 by amount', 'Latest 5', '5 of 21'; whole (nothing is held back): 'By amount', 'Latest
 *  first' or ''. By amount is only said of rows that have amounts, and in that order. */
export function orderWords(type: GraphNodeType, rows: AcrossCard[], total: number, whole: boolean): string {
  if (rows.length === 0 || total < 2) return ''
  const amounts = rows.map((row) => rowAmount(row) ?? -Infinity)
  const n = rows.length.toLocaleString('en-IN')
  if (BIGGEST_FIRST.includes(type) && amounts[0] > 0 && amounts.every((one, i) => i === 0 || one <= amounts[i - 1])) return whole ? 'By amount' : `Top ${n} by amount`
  if (NEWEST_FIRST.includes(type)) return whole ? 'Latest first' : `Latest ${n}`
  return whole ? '' : `${n} of ${total.toLocaleString('en-IN')}`
}

/** The words of a card's row in the list popup: its short facts, and at the right its amount or quantity (of its link to the
 *  card in the middle). Only what the reply has. */
export function rowWords(row: AcrossCard): { line: string; side: string } {
  const { own, edge } = row
  const fact = (label: string) => own.facts?.find((one) => one.label === label)?.value ?? ''
  const join = (...parts: string[]) => parts.filter(Boolean).join(' · ')
  const amount = rowAmount(row)
  const side = amount ? join(`INR ${shortIndian(amount)}`, invoiceWords(edge?.invoices, edge?.invoices_text)) : edge?.qty_text ?? ''
  if (own.type === 'rfq' && own.facts?.length) {
    const lines = fact('Lines')
    return { side, line: join(fact('Status'), fact('Enquiry') && `enquiry ${fact('Enquiry')}`, lines && `${lines} ${lines === '1' ? 'line' : 'lines'}`) }
  }
  if (own.type === 'plan' && own.facts?.length) {
    const finish = fact('Actual finish') ? `finished ${fact('Actual finish')}` : fact('Planned finish') && `planned finish ${fact('Planned finish')}`
    return { side: fact('Status'), line: join(`planned ${fact('Planned quantity')}`, `made ${fact('Made (good)') || '0'}`, finish) }
  }
  if (own.type === 'claim') return { side, line: join(fact('Claim date'), fact('Failure mode') || own.sub) }
  return { side, line: own.sub || (own.text ?? '') }
}

/** The search's answer, before it the lists (won, lost, a product category ...) whose name holds the text. */
export function withFoundLists(found: AcrossGroup[], all: AcrossGroup[], anchor: string, q: string): AcrossGroup[] {
  const text = q.trim().toLowerCase()
  const lists = all.flatMap((group): AcrossGroup[] => {
    const cards = (group.lists ?? []).filter((one) => one.label.toLowerCase().includes(text))
      .map((one) => listCard(anchor, listId(group.key, one.key), group, one.label, one.count ?? one.products, one.amount))
    return cards.length ? [{ ...group, key: `${group.key}|lists`, title: group.type === 'product' ? 'Product categories' : group.title, cards, total: cards.length }] : []
  })
  return [...lists, ...found]
}

/** What the user did on a place: the card the search found, the text in the search box, the card whose details are shown
 *  ('': the middle one) and the list popup, when one is open. */
export interface AcrossPicks {
  found: AcrossFound[]
  find: string
  selected: string
  popup?: ListPopup
}

export const NO_PICKS: AcrossPicks = { found: [], find: '', selected: '' }

/** The picks with one card the search found, its details shown (group: its group's key). */
export const withFound = (picks: AcrossPicks, group: string, card: AcrossCard): AcrossPicks => ({ ...picks, selected: card.node.id, found: [{ group, card }] })

/** The words in the empty search box, by the cards there are: 'Find a customer, sales person…'. */
export function findWords(groups: AcrossGroup[]): string {
  const names = [...new Set(groups.flatMap((group) => group.looks).map((look) => LOOK_NAMES[look]))].slice(0, 2)
    .map((name) => (/^[A-Z]{2}/.test(name) ? name : name.toLowerCase()))
  return `Find ${/^([aeiou]|RFQ)/.test(names[0] ?? '') ? 'an' : 'a'} ${names.join(', ').length > 24 ? names[0] : names.join(', ')}…`
}
