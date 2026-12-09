// Where the Knowledge graph's cards sit in 2D (pure: no React, no ECharts). 09-Dec (the manager: "a tree, top to
// bottom, not rings"): the selected node is a big card at the TOP; under it one band (a few rows) per kind of link,
// in the order graphData.BAND_ORDER gives - each band a small caption ("Customers · 24") and its cards in a grid,
// left-aligned, as many columns as the box is wide (at most MAX_COLUMNS), wrapping onto more rows.
// The lines are an org chart that never crosses a card: from the top card down and to the left into a "gutter"
// that runs down the left of the bands; from the gutter a bus line above each row of cards, and a short drop from
// the bus to each card. Each corner of these lines is a "joint" (an invisible point the option draws the lines
// through). Positions are in px at normal size, the top card's middle at x = 0 and its top at y = 0; the option
// scales them down when the tree does not fit its box.

/** A card's size in px. */
export interface Size { width: number; height: number }
/** A place in px: [x, y]. */
export type Spot = [number, number]
/** A box in px: [left, top, right, bottom]. */
export type Rect = [number, number, number, number]

/** One band to lay out: its key, how many cards it has, and how many of them (the first ones) are linked to the
 *  top card - the others ("+N more", "See all") get no line. */
export interface BandIn { key: string; cards: number; linked: number }

/** One band laid out: where its caption starts (its left end, the middle of its line) and each card's middle. */
export interface BandOut { key: string; caption: Spot; cards: Spot[]; rows: number }

/** The tree: the top card's middle, the bands, the joints the lines go through and the lines (from, to: 'top', a
 *  joint's id, or a card as `${band}#${index}`). */
export interface TreeLayout {
  top: Spot
  bands: BandOut[]
  joints: { id: string; at: Spot }[]
  lines: [string, string][]
  columns: number
  rect: Rect // the box around everything at normal size (the cards' edges, the gutter)
}

export const MAX_COLUMNS = 6
export interface Spacing {
  gapX: number // px between two cards of a row
  gutter: number // from the gutter line to the cards' left edge
  trunk: number // from the top card's bottom to the line that goes to the gutter
  caption: number // a band's caption line
  bus: number // from a row's bus line to its cards' top (the bus sits BUS_AT under the row's start)
  rowGap: number // under a row of cards
  bandGap: number // under a band
}
export const SPACING: Spacing = { gapX: 14, gutter: 26, trunk: 22, caption: 24, bus: 16, rowGap: 10, bandGap: 16 }
export const SPACING_NARROW: Spacing = { gapX: 10, gutter: 16, trunk: 18, caption: 22, bus: 14, rowGap: 8, bandGap: 12 }
const BUS_AT = 6 // px under a row's start: its bus line

/** How many cards go in a row: as many as `room` px holds (with the gutter), 1 to MAX_COLUMNS. */
export function columnsFor(room: number, card: Size, space: Spacing = SPACING): number {
  const fit = Math.floor((room - space.gutter + space.gapX) / (card.width + space.gapX))
  return Math.max(1, Math.min(MAX_COLUMNS, Number.isFinite(fit) ? fit : 1))
}

/** The tree: the top card (size `top`), under it the bands in the order given, each wrapped into rows of
 *  `columns` cards (fewer when no band has that many). room = the px the box is wide (sets the columns). */
export function treeLayout(top: Size, card: Size, bands: BandIn[], room: number, space: Spacing = SPACING): TreeLayout {
  const most = Math.max(0, ...bands.map((band) => band.cards))
  const columns = Math.max(1, Math.min(columnsFor(room, card, space), most || 1))
  const gridWidth = columns * card.width + (columns - 1) * space.gapX
  // the grid is centred under the top card; the gutter runs down its left
  const gridLeft = -gridWidth / 2
  const gutterX = gridLeft - space.gutter
  const joints: { id: string; at: Spot }[] = []
  const lines: [string, string][] = []
  const out: BandOut[] = []
  const round = (n: number) => Math.round(n * 10) / 10 + 0 // (never -0)
  const joint = (id: string, x: number, y: number) => {
    joints.push({ id, at: [round(x), round(y)] })
    return id
  }

  let y = top.height + space.trunk
  let gutter = ''
  if (bands.some((band) => band.linked > 0)) {
    // the trunk: down from the top card, then left to the gutter
    const under = joint('j:top', 0, y)
    lines.push(['top', under])
    gutter = joint('j:gutter', gutterX, y)
    lines.push([under, gutter])
  }
  y += space.trunk / 2
  for (const band of bands) {
    const caption: Spot = [round(gutterX + space.gutter / 2), round(y + space.caption / 2)]
    y += space.caption
    const cards: Spot[] = []
    const rows = Math.ceil(band.cards / columns)
    for (let row = 0; row < rows; row += 1) {
      const busY = y + BUS_AT
      const cardY = y + space.bus + card.height / 2
      const first = row * columns
      const count = Math.min(columns, band.cards - first)
      let bus = ''
      for (let i = 0; i < count; i += 1) {
        const index = first + i
        const x = gridLeft + i * (card.width + space.gapX) + card.width / 2
        cards.push([round(x), round(cardY)])
        if (index >= band.linked) continue
        if (!bus) {
          // the gutter comes down to this row's bus line
          bus = joint(`j:${band.key}:${row}`, gutterX, busY)
          if (gutter) lines.push([gutter, bus])
          gutter = bus
        }
        const drop = joint(`j:${band.key}:${row}:${i}`, x, busY)
        lines.push([bus, drop], [drop, `${band.key}#${index}`])
        bus = drop
      }
      y += space.bus + card.height + space.rowGap
    }
    out.push({ key: band.key, caption, cards, rows })
    y += space.bandGap - space.rowGap
  }
  const bottom = bands.length ? y - (space.bandGap - space.rowGap) - space.rowGap : top.height
  const left = Math.min(-top.width / 2, bands.length ? gutterX : 0)
  const right = Math.max(top.width / 2, bands.length ? gridLeft + gridWidth : 0)
  return { top: [0, round(top.height / 2)], bands: out, joints, lines, columns, rect: [round(left), 0, round(right), round(bottom)] }
}

/** Whether two boxes lie on each other (touching edges do not count). */
export function overlaps(a: Rect, b: Rect): boolean {
  return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]
}

/** The box of a card of this size with its middle at `at`. */
export function cardRect(size: Size, at: Spot): Rect {
  return [at[0] - size.width / 2, at[1] - size.height / 2, at[0] + size.width / 2, at[1] + size.height / 2]
}
