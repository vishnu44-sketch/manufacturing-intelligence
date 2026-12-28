// The Knowledge graph in 3D: the "3D view" switch of GraphPage. It loads lazily with 3d-force-graph and three.js,
// only when the user picks 3D, so the 2D page stays as small as before. The same nodes, colours, sizes and legend
// as the 2D graph (graphOption.ts), with the look both share (graphLook.ts): every node is a round disc in its
// type's colour with the type's white icon, always facing the camera; the node in the middle is bigger, sits at the
// centre and has a soft light ring; the selected one has a dark ring (a light one on the dark theme). 09-Dec: the
// middle node keeps its own type's colour (its disc and its soft ring) - never the brand blue, as in the 2D tree.
// The other discs are all one size, chosen by how many there are (discSize: fewer nodes, bigger discs) - not by
// their amount, which their cards, the tooltip and the details panel give.
// Under every node a label card: up to FULL_CARDS nodes around the middle one, its name in bold and one small fact
// line; more (or when the full cards do not all fit clear of each other in the drawing: a small screen, long names),
// a short card with the name only (SHORT_NAME letters), and the full card on hover or when selected (made the first
// time it is needed, then kept). The node in the middle always has the full card.
// Where the nodes start (placeNodes): around the middle node on the screen as the camera first sees them, each disc
// with its card kept clear of the others (a card never covers another in that first picture), at different depths
// (so turning the graph shows it is 3D). The layout then only holds them there: a soft pull to each ball's own
// place (the 'home' force), links as long as those places ask, a short-range push that keeps two balls apart when
// one is dragged near another. The links are thin, light lines; the links of the hovered node, and of the
// selected one (not the middle node: that would be nearly all of them), carry a small pill that names them in
// plain words ('Bought', 'Handled by'), at most PILLS for one node.
// Three small buttons at the top right of the drawing: zoom in, zoom out, and reset (the same as Fit).
// A click selects a node (on the node in the middle: goes back); two clicks on the same node within DOUBLE ms go
// into it (the library has no double-click). A ball can be dragged to another place; a drag on the space around
// them turns the graph, a right-drag moves it. The mouse wheel zooms only on the balls (the box around them on the
// screen, NEAR px wider): on the empty space around them the page scrolls, as in 2D - in full screen too. A ball
// dropped somewhere stays there (its place moves with it). The first
// picture of a new middle node (where every ball is once the layout first settles) is kept, and Fit brings it back
// at once: every ball glides back to its place there (the middle one pinned at the centre again, the layout not run
// again) and the camera goes back straight in front. Download PNG saves the picture with the legend and the title,
// like the 2D one. Leaving 3D (or the page) stops the drawing loop and frees the WebGL context.
// The theme (light / dark): the scene's background, the discs, cards, pills, rings and the links follow it.
// A change of theme only repaints those - the data is not given again, so every ball stays where it is and the
// first picture kept for Fit stays too.
// How it is drawn: the discs, cards, rings and pills are sprites that skip the depth test, in groups drawn after
// the links (renderOrder), far ones first - so a link never crosses a disc, and a card is never behind a disc.
// 17-Dec: a graph with the simulated BOM (a MADE_OF / USED_IN / SUPPLIED_BY / SUPPLIES / SHARES_PARTS link) is
// drawn in horizontal layers instead (graphLayers.ts): customers and sales on top, then the finished products,
// subassemblies, machined and purchased parts, raw materials and consumables, suppliers and subcontractors at the
// bottom - only the layers with cards. Each layer's cards in a row (or a few) across the drawing, clear of each
// other, the row bowed back at its ends; a small caption at the left of each layer (a sprite, in the theme's
// colours); the camera looks slightly down on them. The node in the middle stays at the centre, in its own layer.
// The forces, drag, zoom, Fit (back to that layered first picture), the theme and the PNG work as for any graph.
// A graph without a BOM link keeps the ring layout above (placeNodes), as before.
// 17-Dec (the customer lifecycle): a graph with an RFQ, planned build, shipment, serial, service ticket or warranty
// claim is layered the same way in the lifecycle's order (graphLayers.layersOf): customers & sales people, RFQs,
// categories & products, the BOM's layers, planned builds, shipments, serials, service tickets, warranty claims.
// 28-Dec: the page always draws a card with its connections (GraphConnections, `across`); the layers and rings above are only for
// a graph without `across` (`guided` is not used by a page any more).
// 22-Dec: Show connections (`across`): the cards linked to one card (its anchor) are left out of the
// layers. Every other card (the band, the BOM parts) HIDES: first it shrinks and flies into the anchor and fades
// out (with its links and the layers' captions), then the connections come out of the anchor and spread to their
// places, band by band (Products, then Sales people ...). They stand around the anchor (acrossLayout): each band a
// block of cards (columns and rows, spaced by the real card width) with its heading ("Products · 25") above it, the
// blocks stacked right of the anchor (and left of it when one side does not fit the drawing). Each band has one
// thick "trunk" line in its colour from the anchor to a small junction dot just before its heading (the junction is
// no card: never picked, not in the legend or the PNG's). (Until 24-Dec thin lines ran from there to each of its cards.)
// While shown, the hidden cards stay where they were (held there, not drawn, never hovered or clicked, their links
// and the captions not drawn either). `across` taken away plays it in reverse: the connections fly back into the anchor,
// then the hidden cards come out of it to exactly their places again. About a second each way; at once for people
// who asked for less motion. The camera shows the anchor and its connections (Fit brings that picture back).
// 23-Dec: each of these cards is a chip, and the drawing is as tall as they need (acrossLayout.ts): none covers another.
// 24-Dec (owner: "I cannot see the bubbles clearly"): the chips have a border in their colour, a soft shadow and
// bigger words; with room to spare the camera comes nearer (ZOOM_IN). NO line runs from a band's junction to a card
// any more (they ran behind the cards of the same row). (A coloured box around each band was tried and taken out
// again the same day - the owner wants the plain heading over its cards.) The button beside a card (Show connections)
// never stands on the anchor, its card or a trunk (besideCard.ts `lines`).
// 24-Dec (owner: the details panel hid the graph's left and right): Show / Hide details, full screen and the window change
// the drawing's size, never the chain's places: the camera moves (graphFit.ts) so that every card with its label is in the
// drawing - one short move once the size stands still (SIZE_WAIT), at once for less motion. A view the user turned,
// moved or zoomed is kept; it only steps back as far as it must to keep what it showed, and comes back with the
// room. Labels that would cover each other in a small drawing get a little smaller (LABEL_SIZES, never less).
import ForceGraph3D, { type ForceGraph3DInstance } from '3d-force-graph'
import { Download, Maximize, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { type Camera, CanvasTexture, Group, LinearFilter, type PerspectiveCamera, SRGBColorSpace, Sprite, SpriteMaterial } from 'three'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Spinner } from '@/components/ui/spinner'
import { cn } from '@/lib/utils'
import { ACROSS_EDGE, isCategoryCard } from '../components/graphAcrossData'
import { type GraphData, type GraphLook, LOOK_COLOURS, LOOK_NAMES, LOOK_ORDER, TYPE_NAMES, lookOf } from '../components/graphData'
import LookDot from '../components/LookDot'
import type { GraphEdge, GraphNode, GraphNodeType } from '../types'
import { type Colours, FONT, NARROW, type Paper, downloadImage, fade, pngName, pngPaper, readColours, wantsMotion } from './chartOption'
import {
  ACROSS_HEAD, type Across3D, type AcrossGroup3D, BACK_SIZE, FIT_PAD, MORE_SIZE, type Room, ZOOM_IN, ZOOM_ROOM, acrossCaption, acrossPicture, backId, moreId,
  wrapName,
} from './acrossLayout'
import { type Box, type Line, besidePlace } from './besideCard'
import { type CameraView, type DrawSize, type Reach, coverEachOther, fitView, focalOf, sameView, screenBoxes, shiftView, wholeInView } from './graphFit'
import { type LayerCaption, type LayerPlan, guidedLayers, layerPlan, layersOf } from './graphLayers'
import { ICON_BOX, LOOK_ICONS, cutName, factLine, linkPill } from './graphLook'
import { LINK_OPACITY, LINK_OPACITY_DARK, MONEY_EDGES, describeGraph, edgeTip, edgeWidth, nodeTip } from './graphOption'
import { shortIndian } from './pickChart'
import useThemeName from './useThemeName'
import './chart.css'
import './graph3d.css'

export { type AcrossCard, BACK, MORE, type Room, acrossLayout } from './acrossLayout'
export { ACROSS_HEAD }

export interface Graph3DProps {
  data: GraphData
  center: string | null
  selected: string | null
  title: string // above the graph and in the PNG
  subtitle?: string // the period's dates, in the PNG
  onSelect: (id: string) => void
  onOpen: (id: string) => void
  height?: number // full screen: the graph as tall as the screen
  onNoWebGL?: () => void // the browser could not start WebGL: GraphPage goes back to 2D
  onLost?: () => void // 24-Dec: the browser took the WebGL context away while the picture was shown (never on leaving)
  guided?: boolean // 17-Dec: the guided Lifecycle mode - always the lifecycle's layers (graphLayers.guidedLayers)
  // 22-Dec: Drill across - the cards of `data` across the anchor card (drawn beside it, not in the layers); null: none
  across?: Across3D | null
  onMore?: (group: string) => void // 23-Dec: a click on a band's "+5 more" tile (its key)
  onBack?: (group: string) => void // ... on the "All categories" tile of an open category
  panelRoom?: number // 24-Dec: px the drawing loses when the details panel opens (0: it is open, or under the graph)
  // 24-Dec: a small HTML button standing beside this card in the picture (besideCard.ts): it follows the card as the
  // camera moves, stays inside the picture, and is not shown while that card is hidden or out of the picture
  beside?: { id: string; content: ReactNode } | null
}

const GATHER_MS = 280 // ms: one card flies into the anchor (it shrinks and fades out)
const GATHER_LATE = 100 // ms: the last of them starts this much after the first
export const GATHER_TOTAL = GATHER_MS + GATHER_LATE // ms: the longest the cards take to go into the anchor
const SPREAD_MS = 340 // ms: one card comes out of the anchor to its place (it grows a little past its size, fades in)
const SPREAD_LATE = 360 // ms: the last one starts this much after the first (band by band)
const SPREAD_BAND = 90 // ms: the most one band waits for the one before it (within SPREAD_LATE)
export const ACROSS_MS = SPREAD_MS + SPREAD_LATE // ms: the longest the cards take to come out to their places
const ACROSS_SMALL = 0.3 // a card going into the anchor ends (and one coming out starts) this small
const TRUNK_WIDTH = 1.3 // the width of a band's trunk (thicker than every other link)
const JUNCTION_PX = 8 // px: a band's junction dot (the end of its trunk, just before its heading)
/** The id start of a band's junction (a dot in the 3D drawing, no card: never picked, never in the legend). */
export const JUNCTION = 'junction|'
const MORE_WAIT = 300 // ms: the 2nd click of a double-click on the tile adds nothing more
const HEAD_FONT = `700 ${12.5 * 2}px ${FONT}` // a band's heading (captionSprite, head)

/** A band's heading width in px (as captionSprite draws it, head). */
function headWidth(caption: string): number {
  const probe = drawing(1, 1)
  if (!probe) return caption.length * 7
  probe.ctx.font = HEAD_FONT
  return Math.ceil(probe.ctx.measureText(caption).width) / 2 + 4
}

/** The bands of the cards across: as given (only the ids drawn across, each once), any id in none of them at the
 *  end by its type; none given: one band per card type, in the order of the ids. */
export function acrossGroups(ids: string[], typeOf: (id: string) => GraphNodeType | undefined, given?: AcrossGroup3D[]): AcrossGroup3D[] {
  const wanted = new Set(ids)
  const used = new Set<string>()
  const groups: AcrossGroup3D[] = []
  for (const group of given ?? []) {
    const mine = group.ids.filter((id) => wanted.has(id) && !used.has(id))
    mine.forEach((id) => used.add(id))
    if (mine.length) groups.push({ ...group, ids: mine })
  }
  const byType = new Map<string, AcrossGroup3D>()
  for (const id of ids) {
    if (used.has(id)) continue
    const type = typeOf(id)
    const key = type ?? 'other'
    let group = byType.get(key)
    if (!group) {
      group = { title: type ? TYPE_NAMES[type] : 'Other', ids: [] }
      byType.set(key, group)
      groups.push(group)
    }
    group.ids.push(id)
  }
  return groups
}

export const DOUBLE = 300 // ms: two clicks on the same node within this go into it
export const FULL_CARDS = 15 // up to this many nodes around the middle one, every card has the name and the fact line
export const SHORT_NAME = 14 // more: a short card, the name cut to this many letters (hover / select: the full card)
export const MIDDLE_DISC = 56 // px: the disc of the node in the middle, in the first picture
export const PILLS = 12 // the most link pills one node shows (its biggest links first)
export const ZOOM_STEP = 0.22 // a click on + / - moves the camera this share of its distance to the centre
export const ZOOM_NEAR = 30 // the closest and the furthest the buttons bring the camera
export const ZOOM_FAR = 3000
const ZOOM_MS = 250
const ICON_WHITE = '#fff' // the icon inside a disc
const NEAR = 40 // px around the balls where the mouse wheel still zooms
const LEGEND = 28 // px: the legend row above the drawing
const EDGE = 0.07 // a link's width per px of the 2D line (thin), on top of EDGE_MIN; documents and "buys like"
const EDGE_MIN = 0.25 // are the thinnest lines
const MOVE_MS = 800 // camera moves: slow and gentle
const SIZE_WAIT = 120 // ms: the camera moves once the drawing's size stands still this long (a window being resized)
const SIZE_MS = 400 // ... in one short move
const LABEL_SIZES = [1, 0.9, 0.8] // the labels' sizes tried when they cover each other (0.8: 9.6 px letters)
const CARD_GAP = 5 // px between a disc and the card under it
const MIDDLE_BELOW = 1.4 // the middle node's card starts this many radii under its middle (under its soft ring)
const HALO = 1.22 // the middle node's soft ring, in radii of its disc
const ROOM_X = 6 // px kept free between two nodes (their discs and cards) in the first picture, side by side ...
const ROOM_Y = 4 // ... and one above the other
const PLACE_STEP = 8 // px: the grid the places are looked for on
const PLACE_MS = 60 // no other way round the rings is tried once the places took this long (many nodes, little room)
const DEPTH = 0.3 // the nodes lie this share of the camera's first distance in front of or behind the middle one
const HOME = 0.3 // how strongly the layout pulls each ball back to its own place
const PUSH_REACH = 1.5 // the push between balls reaches this many disc sizes (only a ball dragged near another)
const MIDDLE = { x: 0, y: 0, z: 0 } // where the node in the middle sits, and where the camera looks

/** The size of every disc around the middle node, in px in the first picture, by how many there are: up to 10
 *  big, up to 25 medium, more smaller - all the same size, so none looks more important than the others. */
export function discSize(outer: number): number {
  return outer <= 10 ? 40 : outer <= 25 ? 32 : 26
}

/** The graph's units per px of the first picture: a little more for more nodes, so the links grow longer (and the
 *  camera starts further away) as their number grows. */
export function layoutUnit(outer: number): number {
  return 0.25 + 0.006 * outer
}

/** How far the camera starts in front of the middle node: 1 px of the first picture is layoutUnit there. */
export function startDistance(outer: number, height: number, fov = 50): number {
  return (layoutUnit(outer) * height) / (2 * Math.tan((fov * Math.PI) / 360))
}

interface Spot {
  x: number
  y: number
  z: number
}

/** A card's size on the screen, in px. */
interface CardSize {
  w: number
  h: number
}

/** A node as the library holds it (it adds x, y, z and its speed). r: its disc's radius; card: the size of the card
 *  it shows when not hovered (the first picture keeps those clear of each other). */
interface Node3D {
  id: string
  node: GraphNode
  r: number
  card: CardSize
  junction?: string // 22-Dec: a band's junction (its heading): no card, never picked, not in nodes.current
  colour?: string // ... in its band's colour
  more?: { group: string; count: number; back?: string } // 23-Dec: a band's "+N more" (back: "All categories") tile (kept with the junctions: no card either)
  x?: number
  y?: number
  z?: number
  fx?: number
  fy?: number
  fz?: number
  vx?: number
  vy?: number
  vz?: number
}

/** The library's layout engine (three-forcegraph, a group in the scene). It moves the balls and links on the
 *  screen only while it runs, so Fit keeps it running (resetCountdown, as the library's own node drag does)
 *  without heating the layout up again. */
interface Engine {
  resetCountdown: () => unknown
}

function engineOf(graph: ForceGraph3DInstance): Engine | null {
  const children = (graph.scene() as { children?: unknown[] }).children ?? []
  const found = children.find((child) => typeof (child as Partial<Engine>)?.resetCountdown === 'function')
  return (found as Engine | undefined) ?? null
}

interface Link3D {
  source: string | Node3D
  target: string | Node3D
  edge: GraphEdge
  width: number
  colour?: string // 22-Dec: a line of the connections (a band's trunk) - in the band's colour
  trunk?: string // 22-Dec: a band's trunk (anchor to junction): the band's heading is its tooltip; no pill
}

/** 22-Dec: a link's end's id (the library swaps the ids for the node objects). */
function endId(end: string | Node3D): string {
  return typeof end === 'object' ? end.id : end
}

/** 22-Dec: the cards drawn now: every card, or - while the connections are shown (the anchor and at least one card
 *  across it in the data) - only the anchor and the cards across. */
export function visibleNodes(data: GraphData, across: Across3D | null | undefined): GraphNode[] {
  if (!across || !data.nodes.some((node) => node.id === across.anchor)) return data.nodes
  const ids = new Set(across.ids.filter((id) => id !== across.anchor))
  if (!data.nodes.some((node) => ids.has(node.id))) return data.nodes
  return data.nodes.filter((node) => node.id === across.anchor || ids.has(node.id))
}

/** 22-Dec: a link's colour: a line of the connections in its band's colour, the others in the muted colour. */
function linkColour(link: Link3D, muted: string): string {
  return link.colour ?? muted
}

/** 22-Dec: a card (or junction) as its move has it now: its whole group this size, every picture of it this opaque. */
function popLook(group: Group, size: number, opacity: number) {
  group.scale.set(size, size, size)
  for (const sprite of group.children as Sprite[]) sprite.material.opacity = opacity
}

/** 22-Dec: one card (or junction) moving while the connections come or go: from, to, when it starts (ms after the
 *  first) and how long it takes. pin: it stays held at its end (the middle node, a junction). */
interface Move {
  item: Node3D
  from: Spot
  to: Spot
  delay: number
  ms: number
  pin: boolean
  glide?: boolean // 23-Dec: a card shown already that only moves over ("+5 more"): full size and strength all the way
}

/** 22-Dec: a band's junction dot - a small disc in the band's colour; never picked (another layer: no hover, no
 *  click, no drag). */
function junctionSprite(colour: string): Sprite | null {
  const made = drawing(32, 32)
  if (!made) return null
  made.ctx.fillStyle = colour
  made.ctx.beginPath()
  made.ctx.arc(16, 16, 14, 0, Math.PI * 2)
  made.ctx.fill()
  const sprite = spriteOf(made.canvas, 2, false)
  sprite.userData = { kind: 'junction', colour }
  sprite.layers.set(1)
  return sprite
}

/** 23-Dec: a band's "+5 more" (or "All categories") tile: a dashed box in the band's colour with the words in it, no
 *  disc - clearly not a card. */
function moreSprite(more: { count: number; back?: string }, colour: string, colours: Colours): Sprite | null {
  const scale = CARD_SCALE
  const size = more.back ? BACK_SIZE : MORE_SIZE
  const made = drawing(size.w * scale, size.h * scale)
  if (!made) return null
  const { canvas, ctx } = made
  const text = more.back ? `‹ ${more.back}` : `+${more.count} more`
  ctx.fillStyle = colours.surface
  ctx.strokeStyle = colour
  ctx.lineWidth = 1.5 * scale
  ctx.setLineDash?.([5 * scale, 4 * scale])
  ctx.beginPath()
  ctx.roundRect?.(scale, scale, canvas.width - 2 * scale, canvas.height - 2 * scale, 10 * scale)
  ctx.fill()
  ctx.stroke()
  ctx.font = NAME_FONT
  ctx.fillStyle = colours.ink
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, canvas.width / 2, canvas.height / 2 + scale / 2)
  const sprite = spriteOf(canvas, 3, true)
  sprite.userData = { kind: 'more', width: size.w, height: size.h, text, colour }
  return sprite
}

/** What is drawn for one node: its disc with the icon, its label card, its full card (only a node with a short
 *  card: made the first time it is hovered or selected, then kept), the soft ring of the middle node, the
 *  selected node's ring. */
interface Marks {
  group: Group
  icon: Sprite | null
  label: Sprite | null
  full: Sprite | null
  middle: Sprite | null
  ring: Sprite | null
}

const MARK_KEYS = ['icon', 'label', 'full', 'middle', 'ring'] as const

/** The texts of a node's card: short = the name only, cut to SHORT_NAME letters; else the name (cut shorter on a
 *  narrow screen) and the fact line (its amount, when it has one). */
function cardText(node: GraphNode, short: boolean, narrow: boolean): { name: string; fact: string; short: boolean } {
  if (short) return { name: cutName(node.label, SHORT_NAME), fact: '', short }
  return { name: cutName(node.label, narrow ? 18 : 26), fact: factLine(node), short }
}

/** A small canvas to draw a sprite's picture on; null where the browser has none. */
function drawing(width: number, height: number): { canvas: HTMLCanvasElement; ctx: CanvasRenderingContext2D } | null {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  let ctx: CanvasRenderingContext2D | null = null
  try {
    ctx = canvas.getContext('2d')
  } catch {
    ctx = null
  }
  return ctx ? { canvas, ctx } : null
}

/** The sprite of a drawn canvas. It skips the depth test (see the top of the file); order = which sprites are
 *  drawn over which: rings 1, discs 2, cards 3. fixed: it keeps its size on the screen (scaled in px). */
function spriteOf(canvas: HTMLCanvasElement, order: number, fixed: boolean): Sprite {
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  if (fixed) texture.minFilter = LinearFilter
  const sprite = new Sprite(new SpriteMaterial({ map: texture, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: !fixed }))
  sprite.renderOrder = order
  return sprite
}

const SHARPER = -1 // steps of the picture's smaller copies (each half the size): one finer than the usual

/** 28-Dec: a picture drawn much bigger than it is shown gets blurred, thin letters from its smaller copies (mipmaps):
 *  the next bigger copy is read instead, so the words stay sharp at every zoom. */
function sharpen(sprite: Sprite) {
  sprite.material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <map_fragment>',
      `diffuseColor *= texture2D( map, vMapUv, ${SHARPER.toFixed(1)} );`)
  }
}

/** A node's disc: a circle in its colour with a thin rim in the card's colour (so two discs that overlap can be
 *  told apart) and its type's icon in white, as a sprite - it always faces the camera. */
function iconSprite(type: GraphLook, colour: string, colours: Colours): Sprite | null {
  const size = 128
  const made = drawing(size, size)
  if (!made) return null
  const { canvas, ctx } = made
  const rim = 4
  ctx.fillStyle = colour
  ctx.beginPath()
  ctx.arc(size / 2, size / 2, size / 2 - rim, 0, Math.PI * 2)
  ctx.fill()
  ctx.strokeStyle = colours.surface
  ctx.lineWidth = rim
  ctx.stroke()
  if (typeof Path2D !== 'undefined') {
    const scale = (size * 0.5) / ICON_BOX // the icon fills half the disc
    ctx.save()
    ctx.translate((size - ICON_BOX * scale) / 2, (size - ICON_BOX * scale) / 2)
    ctx.scale(scale, scale)
    ctx.fillStyle = ICON_WHITE
    ctx.fill(new Path2D(LOOK_ICONS[type]))
    ctx.restore()
  }
  const sprite = spriteOf(canvas, 2, false)
  sprite.userData = { kind: 'icon', type, colour }
  return sprite
}

const UP = { x: 0, y: 1, z: 0 }

const CARD_SCALE = 2 // the cards are drawn at twice their size: sharp on every screen
const NAME_FONT = `600 ${12 * CARD_SCALE}px ${FONT}`
const FACT_FONT = `400 ${10.5 * CARD_SCALE}px ${FONT}`
// 28-Dec: the card of the item whose connections are shown (strong): as bold and dark as the cards beside it
const STRONG_NAME_FONT = `700 ${12 * CARD_SCALE}px ${FONT}`
const STRONG_FACT_FONT = `600 ${10.5 * CARD_SCALE}px ${FONT}`

/** A card's size on the screen (px): as wide as its longest line and a margin; a short card (the name only) is a
 *  little slimmer. null where the browser has no canvas. */
function cardSize(name: string, fact: string, short: boolean, strong = false): CardSize | null {
  const probe = drawing(1, 1)
  if (!probe) return null
  probe.ctx.font = strong ? STRONG_NAME_FONT : NAME_FONT
  let wide = probe.ctx.measureText(name).width
  if (fact) {
    probe.ctx.font = strong ? STRONG_FACT_FONT : FACT_FONT
    wide = Math.max(wide, probe.ctx.measureText(fact).width)
  }
  return { w: (Math.ceil(wide) + (short ? 14 : 20) * CARD_SCALE) / CARD_SCALE, h: fact ? 40 : short ? 24 : 26 }
}

/** A label card: the name in bold and the fact line under it (muted), on a rounded box in the card's colour with a
 *  thin border; a short card has the name only. A sprite that keeps its size on the screen (scaled in `mark`) and
 *  sits just under its disc, also when the graph is turned (userData.below = how far under the node's middle, set
 *  in `mark`). strong: bolder and darker (the item whose connections are shown). */
function cardSprite(name: string, fact: string, short: boolean, colours: Colours, strong = false): Sprite | null {
  const scale = CARD_SCALE
  const size = cardSize(name, fact, short, strong)
  if (!size) return null
  const width = Math.round(size.w * scale)
  const height = size.h * scale
  const made = drawing(width, height)
  if (!made) return null
  const { canvas, ctx } = made
  ctx.fillStyle = colours.surface
  ctx.strokeStyle = colours.line
  ctx.lineWidth = scale
  ctx.beginPath()
  ctx.roundRect?.(scale / 2, scale / 2, width - scale, height - scale, 8 * scale)
  ctx.fill()
  ctx.stroke()
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = strong ? STRONG_NAME_FONT : NAME_FONT
  ctx.fillStyle = colours.ink
  ctx.fillText(name, width / 2, (fact ? 14 : height / scale / 2 + 0.5) * scale)
  if (fact) {
    ctx.font = strong ? STRONG_FACT_FONT : FACT_FONT
    ctx.fillStyle = strong ? colours.head : colours.muted
    ctx.fillText(fact, width / 2, 28.5 * scale)
  }
  const sprite = spriteOf(canvas, 3, true)
  sprite.center.set(0.5, 1 + (CARD_GAP * scale) / height) // under the disc, a small gap above the card
  sprite.userData = { kind: 'card', width: width / scale, height: height / scale, text: `${name}\n${fact}`, name, fact, short, strong, below: 0 }
  // "under" is down on the screen: when the graph is turned, the card moves with the camera's own up
  sprite.onBeforeRender = (_renderer, _scene, camera: Camera) => {
    sprite.position.set(UP.x, UP.y, UP.z).applyQuaternion(camera.quaternion).multiplyScalar(-Number(sprite.userData.below))
  }
  return sprite
}

const CHIP_SCALE = 3 // a chip is drawn at three times its size: sharp also when zoomed in
const CHIP_DISC = 28 // px: its disc
const CHIP_PAD = 8 // px: around the disc and the words
const CHIP_SHADE = 3 // px kept free under the box (2 at its sides, 1 above): its soft shadow
// 28-Dec (owner: "the letters are not bold, they show in a light colour"): the name bold and as dark as the anchor's, the
// numbers semibold and dark too
const CHIP_NAME_FONT = `700 ${12.5 * CHIP_SCALE}px ${FONT}`
const CHIP_FACT_FONT = `600 ${11 * CHIP_SCALE}px ${FONT}`

/** 23-Dec: the numbers of a chip, the longest first (the first that fits is shown): a category card's products and
 *  their net sales; any other card's amount with its invoices, or its second line. */
function chipFacts(node: GraphNode): string[] {
  const money = node.amount ? `INR ${shortIndian(node.amount)}` : ''
  if (isCategoryCard(node.id)) return [[node.sub, money].filter(Boolean).join(' · '), node.sub]
  return [factLine(node), money].filter(Boolean)
}

/** 23-Dec: a card of the connections: a rounded box with the disc (its type's colour and icon) on the left, the name on
 *  up to two lines and its numbers beside it; selected: a strong border. One sprite, the node at its middle. */
function chipSprite(node: GraphNode, size: CardSize, chosen: boolean, colours: Colours): Sprite | null {
  const scale = CHIP_SCALE
  const made = drawing(size.w * scale, size.h * scale)
  if (!made) return null
  const { canvas, ctx } = made
  const at = 2 + 2 * CHIP_PAD + CHIP_DISC // where the words start
  const room = (size.w - at - CHIP_PAD - 2) * scale
  const fits = (text: string) => ctx.measureText(text).width <= room
  // 24-Dec: a white box with a border in its own colour and a soft shadow under it
  const line = chosen ? 2.5 : 1.25
  const colour = LOOK_COLOURS[lookOf(node)]
  const box = () => {
    ctx.beginPath()
    ctx.roundRect?.((2 + line / 2) * scale, (1 + line / 2) * scale, (size.w - 4 - line) * scale, (size.h - 1 - CHIP_SHADE - line) * scale, 9 * scale)
  }
  const mid = (size.h - CHIP_SHADE + 1) / 2 // the box's middle line
  ctx.save()
  ctx.shadowColor = colours.dark ? 'rgba(0,0,0,.55)' : 'rgba(23,32,51,.22)'
  ctx.shadowBlur = 3 * scale
  ctx.shadowOffsetY = 1.5 * scale
  ctx.fillStyle = colours.surface
  box()
  ctx.fill()
  ctx.restore()
  ctx.strokeStyle = chosen ? colours.ink : fade(colour, colours.dark ? 0.75 : 0.6)
  ctx.lineWidth = line * scale
  box()
  ctx.stroke()
  ctx.fillStyle = colour
  ctx.beginPath()
  ctx.arc((2 + CHIP_PAD + CHIP_DISC / 2) * scale, mid * scale, (CHIP_DISC / 2) * scale, 0, Math.PI * 2)
  ctx.fill()
  if (typeof Path2D !== 'undefined') {
    const icon = (CHIP_DISC * 0.54 * scale) / ICON_BOX
    ctx.save()
    ctx.translate((2 + CHIP_PAD + CHIP_DISC / 2) * scale - (ICON_BOX * icon) / 2, mid * scale - (ICON_BOX * icon) / 2)
    ctx.scale(icon, icon)
    ctx.fillStyle = ICON_WHITE
    ctx.fill(new Path2D(LOOK_ICONS[lookOf(node)]))
    ctx.restore()
  }
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  ctx.font = CHIP_NAME_FONT
  const name = wrapName(node.label, fits)
  ctx.font = CHIP_FACT_FONT
  const facts = chipFacts(node)
  const fact = facts.find(fits) ?? wrapName(facts[facts.length - 1] ?? '', fits, 1)[0] ?? ''
  const rows = [...name, ...(fact ? [fact] : [])]
  const pitch = 15
  rows.forEach((text, i) => {
    const small = i >= name.length
    ctx.font = small ? CHIP_FACT_FONT : CHIP_NAME_FONT
    ctx.fillStyle = small ? colours.head : colours.ink
    ctx.fillText(text, at * scale, (mid + (i - (rows.length - 1) / 2) * pitch) * scale)
  })
  const sprite = spriteOf(canvas, 3, false)
  sharpen(sprite)
  sprite.userData = { kind: 'chip', width: size.w, height: size.h, text: `${name.join(' ')}\n${fact}`, name: node.label, fact, chosen,
    key: chipKey(node, size, chosen) }
  return sprite
}

/** What a chip's picture is made of: another key, another picture. */
function chipKey(node: GraphNode, size: CardSize, chosen: boolean): string {
  return [lookOf(node), node.label, ...chipFacts(node), size.w, size.h, chosen].join('|')
}

/** A link's pill: its plain words on a small rounded box, a sprite that keeps its size on the screen. */
function pillSprite(text: string, colours: Colours): Sprite | null {
  const scale = 2
  const font = `500 ${10 * scale}px ${FONT}`
  const probe = drawing(1, 1)
  if (!probe) return null
  probe.ctx.font = font
  const width = Math.ceil(probe.ctx.measureText(text).width) + 16 * scale
  const height = 18 * scale
  const made = drawing(width, height)
  if (!made) return null
  const { canvas, ctx } = made
  ctx.fillStyle = colours.surface
  ctx.strokeStyle = colours.line
  ctx.lineWidth = scale
  ctx.beginPath()
  ctx.roundRect?.(scale / 2, scale / 2, width - scale, height - scale, height / 2)
  ctx.fill()
  ctx.stroke()
  ctx.font = font
  ctx.fillStyle = colours.muted
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, width / 2, height / 2 + scale / 2)
  const sprite = spriteOf(canvas, 1, true)
  sprite.userData = { kind: 'pill', width: width / scale, height: height / scale, text }
  return sprite
}

const CAPTION_FONT = `600 ${10.5 * 2}px ${FONT}` // a layer's caption, drawn at twice its size

/** A caption's words on one line when they fit in `most`, else on two (as even as the words allow). */
function captionLines(text: string, most: number, wide: (line: string) => number): string[] {
  const words = text.split(' ')
  if (wide(text) <= most || words.length < 2) return [text]
  const long = (pair: string[]) => Math.max(...pair.map(wide))
  return words.slice(1).map((_, i) => [words.slice(0, i + 1).join(' '), words.slice(i + 1).join(' ')])
    .reduce((best, two) => (long(two) < long(best) ? two : best))
}

/** 24-Dec: how wide a layer's caption is drawn, in px (at most `most` px may be less than its longest word). */
function captionWide(text: string, most: number): number {
  const probe = drawing(1, 1)
  if (!probe) return most
  probe.ctx.font = CAPTION_FONT
  const wide = (line: string) => probe.ctx.measureText(line).width / 2
  return Math.ceil(Math.max(...captionLines(text, most, wide).map(wide))) + 4
}

/** 17-Dec: a layer's caption ('Subassemblies'): small semibold words in the muted colour, on up to two lines as
 *  wide as `most` px, no box. A sprite that keeps its size on the screen, its left end at its place. */
function captionSprite(text: string, most: number, colours: Colours, head = false): Sprite | null {
  const scale = 2
  // 22-Dec: a band's heading across (head): a little bigger, in the ink colour
  const font = head ? HEAD_FONT : CAPTION_FONT
  const probe = drawing(1, 1)
  if (!probe) return null
  probe.ctx.font = font
  const lines = captionLines(text, most * scale, (line) => probe.ctx.measureText(line).width)
  const width = Math.ceil(Math.max(...lines.map((line) => probe.ctx.measureText(line).width))) + 4 * scale
  const line = 14 * scale
  const height = line * lines.length + 4 * scale
  const made = drawing(Math.max(1, width), height)
  if (!made) return null
  const { canvas, ctx } = made
  ctx.font = font
  ctx.fillStyle = head ? colours.ink : colours.muted
  ctx.textAlign = 'left'
  ctx.textBaseline = 'middle'
  lines.forEach((one, i) => ctx.fillText(one, 2 * scale, 2 * scale + line * (i + 0.5)))
  const sprite = spriteOf(canvas, 1, true)
  sprite.center.set(0, 0.5) // its left end at its place, on the layer's line
  sprite.userData = { kind: 'caption', width: Math.max(1, width) / scale, height: height / scale, text, lines, head }
  return sprite
}

/** A ring around a ball (a sprite always faces the camera, like the 2D dot's border). at = the ring's radius
 *  as a share of the sprite's size, to size it from the ball's radius. glow = the colour of a soft glow around it. */
function ringSprite(colour: string, line: number, glow = ''): Sprite | null {
  const made = drawing(128, 128)
  if (!made) return null
  const { canvas, ctx } = made
  const radius = 64 - line / 2 - (glow ? 12 : 2)
  if (glow) {
    ctx.shadowBlur = 10
    ctx.shadowColor = glow
  }
  ctx.strokeStyle = colour
  ctx.lineWidth = line
  ctx.beginPath()
  ctx.arc(64, 64, radius, 0, Math.PI * 2)
  ctx.stroke()
  const sprite = spriteOf(canvas, 1, false)
  sprite.userData = { kind: 'ring', at: radius / 128 }
  return sprite
}

/** Takes a sprite (a disc, card, ring or pill) out of its group and frees its picture. */
function drop(group: Group, sprite: Sprite) {
  group.remove(sprite)
  sprite.material.map?.dispose()
  sprite.material.dispose()
}

/** Shows or hides a card or ring. A hidden one moves to another layer too: the library's hover and click
 *  (three.js' raycaster) skip only other layers, not hidden objects, and an empty spot must not pick a node. */
function show(sprite: Sprite, on: boolean) {
  sprite.visible = on
  sprite.layers.set(on ? 0 : 1)
}

/** The box around the nodes on the screen now, in px of the drawing (after any turn and zoom); null when unknown. */
function nodesBox(graph: ForceGraph3DInstance, nodes: Iterable<Node3D>) {
  let box: { left: number; top: number; right: number; bottom: number } | null = null
  for (const node of nodes) {
    if (![node.x, node.y, node.z].every(Number.isFinite)) continue
    const at = graph.graph2ScreenCoords(node.x as number, node.y as number, node.z as number)
    if (!Number.isFinite(at.x) || !Number.isFinite(at.y)) continue
    box = box ? { left: Math.min(box.left, at.x), top: Math.min(box.top, at.y), right: Math.max(box.right, at.x), bottom: Math.max(box.bottom, at.y) }
      : { left: at.x, top: at.y, right: at.x, bottom: at.y }
  }
  return box
}

/** A node to place: its room and its place (px from the middle of the first picture, y up). fixed: it has its
 *  place already (the middle node; the nodes drawn before, when the same middle node gets more). */
export interface Placing {
  room: Room
  fixed: boolean
  x: number
  y: number
}

/** Every step from a wanted place to look for a free one, nearest first (on the drawing's own proportions), kept
 *  for the last drawing size. */
let stepsKept = { key: '', list: [] as [number, number][] }

function stepsFor(width: number, height: number): [number, number][] {
  const key = `${width}x${height}`
  if (stepsKept.key === key) return stepsKept.list
  // each step as one number (how far, then its number), so the browser's own fast sort of numbers orders them
  const steps: [number, number][] = []
  for (let dx = -width; dx <= width; dx += PLACE_STEP) {
    for (let dy = -height; dy <= height; dy += PLACE_STEP) steps.push([dx, dy])
  }
  const order = new Float64Array(steps.length)
  steps.forEach(([dx, dy], i) => { order[i] = Math.floor(((dx / width) ** 2 + (dy / height) ** 2) * 2 ** 20) * 2 ** 21 + i })
  order.sort()
  stepsKept = { key, list: Array.from(order, (value) => steps[value % 2 ** 21]) }
  return stepsKept.list
}

/** The box a node takes at (x, y), with half the free room kept around it. */
function taken(room: Room, x: number, y: number) {
  return { left: x - room.side - ROOM_X / 2, right: x + room.side + ROOM_X / 2, top: y + room.up + ROOM_Y / 2, bottom: y - room.down - ROOM_Y / 2 }
}

type Taken = ReturnType<typeof taken>

/** Where the nodes would like to be: one ring around the middle (up to 8 nodes) or a few (more), ellipses as wide
 *  and as high as the drawing allows; the nodes of the next ring sit between those of the one before. turn moves
 *  every node that share of the gap between two along its ring; extra: one ring more (or less). */
function ringSpots(count: number, wide: number, high: number, turn: number, extra: number): { x: number; y: number }[] {
  const rings = Math.max(1, (count <= 8 ? 1 : count <= 20 ? 2 : count <= 36 ? 3 : 4) + (count > 8 ? extra : 0))
  const radii = rings === 1 ? [Math.min(1, 0.6 + 0.05 * count)]
    : Array.from({ length: rings }, (_, k) => 0.45 + (0.55 * k) / (rings - 1))
  const total = radii.reduce((sum, r) => sum + r, 0)
  const counts = radii.map((r) => Math.floor((count * r) / total)) // more on the longer rings
  let left = count - counts.reduce((sum, n) => sum + n, 0)
  for (let k = rings - 1; left > 0; left--, k = k > 0 ? k - 1 : rings - 1) counts[k]++
  const spots: { x: number; y: number }[] = []
  radii.forEach((r, k) => {
    for (let j = 0; j < counts[k]; j++) {
      const angle = Math.PI / 2 + (2 * Math.PI * (j + turn + (k % 2) * 0.5)) / counts[k]
      spots.push({ x: wide * r * Math.cos(angle), y: high * r * Math.sin(angle) })
    }
  })
  return spots
}

/** The free place nearest to `wanted` (on a PLACE_STEP grid) where a node's box covers none of `boxes` and stays
 *  inside the drawing (less FIT_PAD); hit 0. When there is none, the place where it covers the least of them (hit:
 *  by how much, in px²). */
function freeSpot(room: Room, wanted: { x: number; y: number }, boxes: Taken[], width: number, height: number) {
  const most = Math.max(0, width / 2 - FIT_PAD - room.side - 0.5)
  let top = height / 2 - FIT_PAD - room.up - 0.5
  let bottom = -(height / 2 - FIT_PAD - room.down - 0.5)
  if (bottom > top) top = bottom = (top + bottom) / 2 // no room up and down: on one line
  let least: { x: number; y: number; hit: number } | null = null
  for (const [dx, dy] of stepsFor(width, height)) {
    const x = wanted.x + dx
    const y = wanted.y + dy
    if (x < -most || x > most || y < bottom || y > top) continue
    const box = taken(room, x, y)
    let hit = 0
    for (const other of boxes) {
      const wide = Math.min(box.right, other.right) - Math.max(box.left, other.left)
      if (wide <= 0) continue
      const high = Math.min(box.top, other.top) - Math.max(box.bottom, other.bottom)
      if (high > 0) hit += wide * high
      if (least && hit >= least.hit) break // no better than the best one yet (fast in a crowded drawing)
    }
    if (!hit) return { x, y, hit }
    if (!least || hit < least.hit) least = { x, y, hit }
  }
  return least ?? { x: Math.max(-most, Math.min(most, wanted.x)), y: Math.max(bottom, Math.min(top, wanted.y)), hit: 0 }
}

/** Places the nodes that are not fixed, for the first picture (a drawing width x height px): each as near to its
 *  place on the rings as it can be with its disc and card clear of every node placed before it (ROOM_X / ROOM_Y px
 *  between them), inside the drawing. A few ways round the rings are tried: the first where no card covers another
 *  is kept (else the one where they cover the least). The nodes are taken in their order: the first ones get the
 *  inner ring. Gives back how much they still cover of each other (px², with the free room): 0 = all clear. */
export function placeNodes(items: Placing[], width: number, height: number): number {
  const open = items.filter((item) => !item.fixed)
  if (!open.length) return 0
  const side = Math.max(...open.map((item) => item.room.side))
  const upDown = open.reduce((sum, item) => sum + item.room.up + item.room.down, 0) / open.length
  const wide = Math.max(0, width / 2 - FIT_PAD - side)
  const high = Math.max(0, height / 2 - FIT_PAD - upDown / 2)
  let best: { hit: number; spots: [number, number][] } | null = null
  const began = performance.now()
  for (const [turn, extra] of [[0, 0], [0.5, 0], [0.25, 1], [0.75, -1]]) {
    if (best && performance.now() - began > PLACE_MS) break // a crowded drawing: the best way found so far
    const wanted = ringSpots(open.length, wide, high, turn, extra)
    const boxes = items.filter((item) => item.fixed).map((item) => taken(item.room, item.x, item.y))
    let hit = 0
    open.forEach((item, i) => {
      const spot = freeSpot(item.room, wanted[i], boxes, width, height)
      item.x = spot.x
      item.y = spot.y
      hit += spot.hit
      boxes.push(taken(item.room, item.x, item.y))
    })
    if (!best || hit < best.hit) best = { hit, spots: open.map((item) => [item.x, item.y]) }
    if (!hit) break
  }
  const spots = best?.spots ?? []
  open.forEach((item, i) => {
    item.x = spots[i][0]
    item.y = spots[i][1]
  })
  return best?.hit ?? 0
}

/** The camera back to the starting view, in one smooth move: straight in front of the node in the middle, looking
 *  at it (the target a right-drag moved goes back to the centre too), at the first picture's distance (1 px there
 *  is `unit`) - or further, when a node or its card would be outside the view from there (FIT_PAD px kept around
 *  them). The controls are OrbitControls: they never roll the camera, so its "up" is still straight up. The nodes
 *  do not move. */
function startView(graph: ForceGraph3DInstance, nodes: Node3D[], unit: number, middle: string | null): CameraView {
  const camera = graph.camera() as PerspectiveCamera
  const height = Math.max(1, graph.height() || 1)
  const width = graph.width() || height
  const up = Math.tan(((camera.fov || 50) * Math.PI) / 360) // how far the view reaches up and down, per unit of distance
  const side = (up * width) / height // and to the sides
  // how far the camera must be for `world` units from the middle (and `px` more on the screen) to stay in view
  const needs = (world: number, px: number, half: number, reach: number) => (world > 0 ? world / (reach * Math.max(0.05, 1 - (FIT_PAD + px) / half)) : 0)
  let distance = (unit * height) / (2 * up)
  for (const node of nodes) {
    if (![node.x, node.y, node.z].every(Number.isFinite)) continue // not placed (yet)
    const x = Math.abs(node.x as number)
    const y = node.y as number
    const z = node.z as number
    const below = node.id === middle ? MIDDLE_BELOW : 1
    distance = Math.max(distance, z + needs(y + node.r, 0, height / 2, up),
      z + needs(node.r * below - y, CARD_GAP + node.card.h, height / 2, up),
      z + needs(x + node.r, 0, width / 2, side), z + needs(x, node.card.w / 2, width / 2, side))
  }
  return { camera: { x: 0, y: 0, z: distance }, target: { ...MIDDLE } }
}

function loadImage(url: string): Promise<HTMLImageElement> {
  const image = new Image()
  return new Promise((resolve, reject) => {
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('the picture could not be read'))
    image.src = url
  })
}

/** The picture with the legend over it (the marks and names of what is drawn: graphData.lookOf), on the PNG's paper (white;
 *  the dark card on the dark theme). */
async function withLegend(url: string, looks: GraphLook[], paper: Paper): Promise<string> {
  const image = await loadImage(url)
  const scale = 2
  const row = LEGEND * scale
  const gap = 14 * scale
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('no canvas')
  // as many rows as the marks need (28-Dec: a card may have up to 15 kinds around it)
  ctx.font = `${11 * scale}px ${FONT}`
  const rows: { look: GraphLook; width: number }[][] = [[]]
  const wide = (items: { width: number }[]) => items.reduce((sum, item) => sum + item.width + gap, -gap)
  for (const look of looks) {
    const item = { look, width: 20 * scale + ctx.measureText(LOOK_NAMES[look]).width }
    const last = rows[rows.length - 1]
    if (last.length && wide([...last, item]) > image.width - 2 * gap) rows.push([item])
    else last.push(item)
  }
  const band = row * rows.length
  canvas.width = image.width
  canvas.height = image.height + band
  ctx.fillStyle = paper.background
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.font = `${11 * scale}px ${FONT}`
  ctx.textBaseline = 'middle'
  for (const [at, items] of rows.entries()) {
    const mid = row * at + row / 2
    let x = (canvas.width - wide(items)) / 2
    for (const item of items) {
      ctx.fillStyle = LOOK_COLOURS[item.look]
      ctx.beginPath()
      ctx.arc(x + 8 * scale, mid, 8 * scale, 0, Math.PI * 2)
      ctx.fill()
      if (typeof Path2D !== 'undefined') {
        const icon = (10 * scale) / ICON_BOX
        ctx.save()
        ctx.translate(x + 3 * scale, mid - 5 * scale)
        ctx.scale(icon, icon)
        ctx.fillStyle = ICON_WHITE
        ctx.fill(new Path2D(LOOK_ICONS[item.look]))
        ctx.restore()
      }
      ctx.fillStyle = paper.muted
      ctx.fillText(LOOK_NAMES[item.look], x + 20 * scale, mid)
      x += item.width + gap
    }
  }
  ctx.drawImage(image, 0, band)
  return canvas.toDataURL('image/png')
}

export default function Graph3D({
  data, center, selected, title, subtitle = '', onSelect, onOpen, height, onNoWebGL, guided = false, across = null, onMore, onBack, panelRoom = 0,
  beside = null, onLost,
}: Graph3DProps) {
  const besideBox = useRef<HTMLDivElement>(null) // 24-Dec: the button beside a card, and whose it is
  const besideId = useRef<string | null>(null)
  besideId.current = beside?.id ?? null
  const box = useRef<HTMLDivElement>(null) // the outer box: the wheel is caught here first
  const mount = useRef<HTMLDivElement>(null) // where the library draws
  const graph = useRef<ForceGraph3DInstance | null>(null)
  const handlers = useRef({ onSelect, onOpen, onNoWebGL, onMore, onBack, onLost })
  handlers.current = { onSelect, onOpen, onNoWebGL, onMore, onBack, onLost }
  const nodes = useRef(new Map<string, Node3D>()) // the node objects the library moves (kept while the centre stays)
  const marks = useRef(new Map<string, Marks>())
  const links = useRef<Link3D[]>([]) // the links drawn now
  const pills = useRef(new Map<string, Sprite>()) // the link pills shown now, by the edge's id
  const pillBox = useRef<Group | null>(null) // the pills' own group in the scene, drawn over everything
  const byId = useRef(new Map<string, GraphNode>())
  const drawnCenter = useRef<string | null | undefined>(undefined)
  // the first picture's scale (graph units per px) and disc size, chosen for a new middle node by how many nodes
  // there are; kept while the middle node stays (the nodes Similar customers adds get the same size). short: the
  // nodes around the middle one show a short card at rest (more than FULL_CARDS, or the full ones did not fit)
  // (own: `short` as the layout of a new middle node chose it - the cards across add to it only while shown)
  const plan = useRef({ unit: layoutUnit(0), disc: discSize(0), short: false, own: false })
  const homes = useRef(new Map<string, Spot>()) // each ball's own place, where the layout holds it (see 'home' below)
  const firstSpots = useRef(new Map<string, Spot>()) // the first picture: where each ball was when the layout first settled
  const keepSpots = useRef(false) // the next settle keeps the places of the balls that have none kept yet
  const glide = useRef({ frame: 0, items: [] as Node3D[] }) // Fit's move back: its next frame (0: none), the balls it moves
  const relink = useRef(() => {}) // gives the link force its lengths again (after the balls' own places changed)
  // 17-Dec: a BOM graph drawn in layers: where the camera of its first picture stands and looks (Fit goes back
  // there; null: not layered), its layers' captions and their group in the scene
  const layered = useRef<{ camera: Spot; target: Spot } | null>(null)
  // 24-Dec: the size the chain was laid out for; the view the camera was last put to by the page (until: its move ends),
  // else the user moved it; the view the user chose and the drawing it was chosen in (null: none, the whole chain is
  // shown); a change of size going on (the view before it, was it the user's, its timer); the room the panel takes
  const laidFor = useRef<DrawSize>({ width: 0, height: 0 })
  const put = useRef<(CameraView & { until: number }) | null>(null)
  const chosenView = useRef<{ view: CameraView; size: DrawSize } | null>(null)
  const sizing = useRef<{ timer: number; view: CameraView; size: DrawSize; moved: boolean } | null>(null)
  const sizeDrawn = useRef<DrawSize>({ width: 0, height: 0 })
  const panelTakes = useRef(panelRoom)
  panelTakes.current = panelRoom
  const captions = useRef<LayerCaption[]>([])
  const captionBox = useRef<Group | null>(null)
  // 22-Dec: Show connections - the cards across drawn now (anchor + ids, '' none), their anchor and ids, the camera
  // that shows them (Fit goes back there while they are shown), the bands' junctions (in the library's data, never
  // in nodes.current) and their dots, the bands' headings (delay: when its band comes out, ms)
  const acrossDrawn = useRef('')
  const acrossSize = useRef('') // 23-Dec: the drawing's size and the chips' they were laid out for
  const acrossAnchor = useRef<string | null>(null)
  const acrossIds = useRef(new Set<string>())
  const acrossCamera = useRef<{ camera: Spot; target: Spot } | null>(null)
  const junctions = useRef(new Map<string, Node3D>())
  const dots = useRef(new Map<string, Group>())
  const heads = useRef<{ caption: string; x: number; y: number; z: number; delay: number }[]>([])
  // the cards moving now (gather: into the anchor, before the next state is drawn; spread: out to their places),
  // its next frame (0: none), the state a gather goes to, what follows it; each moving card's look now
  const moving = useRef({ frame: 0, kind: '' as '' | 'gather' | 'spread', moves: [] as Move[], target: '' })
  const looks = useRef(new Map<string, { size: number; opacity: number }>())
  const gatheredFor = useRef<string | null>(null) // the state the cards were gathered for: draw it now, no gather
  const [gathered, setGathered] = useState(0)
  const lastClick = useRef({ id: '', at: 0 })
  const lastMore = useRef({ tile: '', at: 0 }) // the last click on a tile
  const besideClick = useRef(0) // 24-Dec: when the button beside a card was last clicked
  const [width, setWidth] = useState(0)
  const narrow = width > 0 && width < NARROW
  const total = height ?? (narrow ? 440 : 580)
  const baseHeight = Math.max(200, total - LEGEND)
  // 24-Dec: the size the connections are laid out for: the drawing's once it stands still, so they move over only once
  const screenful = height !== undefined
  const [calm, setCalm] = useState({ width: 0, baseHeight, screen: screenful })
  useEffect(() => {
    const timer = window.setTimeout(() => setCalm((old) => (old.width === width && old.baseHeight === baseHeight && old.screen === screenful
      ? old : { width, baseHeight, screen: screenful })), SIZE_WAIT)
    return () => window.clearTimeout(timer)
  }, [width, baseHeight, screenful])
  const layWidth = calm.width || width
  const layHeight = calm.width ? calm.baseHeight : baseHeight
  const layScreen = calm.width ? calm.screen : screenful
  // 23-Dec: the connections' picture (acrossLayout.ts): their places and how tall the drawing must be for them
  const picture = useMemo(() => {
    const drawn = across ? visibleNodes(data, across) : data.nodes
    const anchor = across ? drawn.find((node) => node.id === across.anchor) : undefined
    if (!across || !anchor || drawn === data.nodes) return null
    const types = new Map(drawn.map((node) => [node.id, node.type]))
    const groups = acrossGroups(drawn.filter((node) => node !== anchor).map((node) => node.id), (id) => types.get(id), across.groups)
    const text = cardText(anchor, false, layWidth > 0 && layWidth < NARROW)
    const card = cardSize(text.name, text.fact, false, true) ?? { w: 0, h: 0 }
    const disc = MIDDLE_DISC / 2 // (a card of the band as the anchor: its disc is smaller)
    const room: Room = { side: Math.max(disc * HALO, card.w / 2), up: disc * HALO, down: disc * MIDDLE_BELOW + CARD_GAP + card.h }
    return { groups, ...acrossPicture(groups, room, { width: layWidth || 800, height: layHeight, screen: layScreen }, headWidth) }
  }, [across, data, layWidth, layHeight, layScreen])
  const drawHeight = picture ? Math.max(baseHeight, picture.height) : baseHeight
  // what the marks show now (read by the library's callbacks, outside React) (short: as plan.short)
  // (22-Dec hidden: the cards hidden while the connections are shown - held at their places, not drawn, never picked)
  const view = useRef({ center, selected, hovered: null as string | null, short: false, height: drawHeight, narrow,
    labels: 1, // 24-Dec: the labels' size (LABEL_SIZES)
    hidden: new Set<string>(), anchor: null as string | null, chips: new Map<string, CardSize>() })
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const theme = useThemeName()
  const colours = useMemo(() => readColours(theme), [theme])
  const tint = useRef(colours) // the colours the scene is drawn with now (read by the library's callbacks)

  /** A sprite's scale for 1 px on the screen (the cards and pills keep their size when the camera moves). */
  const pxScale = useCallback(() => {
    const fov = (graph.current?.camera() as PerspectiveCamera | undefined)?.fov || 50
    return (2 * Math.tan((fov * Math.PI) / 360)) / Math.max(1, view.current.height)
  }, [])

  /** Sizes a sprite of the drawing: on the screen in px, or (world, while the connections are shown) in the graph's own
   *  units, 1 px of the first picture each - then it grows and shrinks with the places as the camera moves. */
  const sizeSprite = useCallback((sprite: Sprite, world: boolean, size = 1) => {
    const per = (world ? plan.current.unit : pxScale()) * size
    if (sprite.material.sizeAttenuation !== world) {
      sprite.material.sizeAttenuation = world
      sprite.material.needsUpdate = true
    }
    sprite.scale.set(sprite.userData.width * per, sprite.userData.height * per, 1)
  }, [pxScale])

  /** Makes (when needed), shows, sizes and places the disc, card and rings of one node, as the view is now. */
  const mark = useCallback((id: string, made: Marks) => {
    const item = nodes.current.get(id)
    if (!item || !graph.current) return
    const { center: middle, selected: chosen, hovered, narrow: small } = view.current
    const chip = view.current.chips.get(id)
    if (chip) { // 23-Dec: a card of the connections: one chip, nothing else
      const isChosen = id === chosen
      if (made.label && made.label.userData.key !== chipKey(item.node, chip, isChosen)) {
        drop(made.group, made.label)
        made.label = null
      }
      if (!made.label) {
        made.label = chipSprite(item.node, chip, isChosen, tint.current)
        if (made.label) made.group.add(made.label)
      }
      if (made.label) {
        show(made.label, true)
        sizeSprite(made.label, true)
      }
      const look = looks.current.get(id)
      popLook(made.group, look?.size ?? 1, look?.opacity ?? 1)
      return
    }
    const isAnchor = id === view.current.anchor
    // the disc: the type's colour and icon (09-Dec: the node in the middle too)
    const kind = lookOf(item.node)
    const colour = LOOK_COLOURS[kind]
    if (made.icon && (made.icon.userData.colour !== colour || made.icon.userData.type !== kind)) {
      drop(made.group, made.icon)
      made.icon = null
    }
    if (!made.icon) {
      made.icon = iconSprite(kind, colour, tint.current)
      if (made.icon) made.group.add(made.icon)
    }
    made.icon?.scale.set(item.r * 2, item.r * 2, 1)
    // the cards: `label` the one it shows at rest (the full card; a short one when there are many nodes - never
    // for the middle node), made with the node; `full` the full card of a node with a short one, made the first
    // time it is hovered or selected and then kept (shown instead of the short one while hovered or selected).
    // Each is made again when its texts changed.
    const short = view.current.short && id !== middle && !isAnchor
    const open = short && (id === chosen || id === hovered)
    const below = item.r * (id === middle ? MIDDLE_BELOW : 1) // the middle node: under its soft ring
    for (const key of ['label', 'full'] as const) {
      const text = cardText(item.node, key === 'label' && short, small)
      const before = made[key]
      if (before && (before.userData.text !== `${text.name}\n${text.fact}` || before.userData.short !== text.short
        || before.userData.strong !== isAnchor)) {
        drop(made.group, before)
        made[key] = null
      }
      if (!made[key] && (key === 'label' || open)) {
        made[key] = cardSprite(text.name, text.fact, text.short, tint.current, isAnchor)
        if (made[key]) made.group.add(made[key])
      }
      const card = made[key]
      if (!card) continue
      show(card, key === 'label' ? !open : open)
      card.userData.below = below
      card.position.set(0, -below, 0)
      sizeSprite(card, isAnchor, key === 'label' && !isAnchor ? view.current.labels : 1)
    }
    if (id === middle && !made.middle) {
      // a wide, soft ring in the disc's own colour, light
      made.middle = ringSprite(fade(colour, tint.current.dark ? 0.38 : 0.24), 16)
      if (made.middle) made.group.add(made.middle)
    }
    if (made.middle) {
      show(made.middle, id === middle)
      const size = (item.r * HALO) / made.middle.userData.at
      made.middle.scale.set(size, size, 1)
    }
    if (id === chosen && !made.ring) {
      made.ring = ringSprite(tint.current.ink, 7)
      if (made.ring) made.group.add(made.ring)
    }
    if (made.ring) {
      show(made.ring, id === chosen)
      const size = (item.r * (id === middle ? 1.6 : 1.3)) / made.ring.userData.at
      made.ring.scale.set(size, size, 1)
    }
    // 22-Dec: the connections shown - every other card hidden: not drawn, and on another layer (the library's hover,
    // click and drag skip only other layers); a card moving into or out of the anchor gets its move's look of now
    const hidden = view.current.hidden.has(id)
    made.group.visible = !hidden
    if (hidden) for (const sprite of made.group.children as Sprite[]) sprite.layers.set(1)
    else made.icon?.layers.set(0)
    const look = looks.current.get(id)
    popLook(made.group, look?.size ?? 1, look?.opacity ?? 1)
  }, [sizeSprite])

  /** 23-Dec: draws a band's "+N more" tile (again: another count, another theme) in its group, its size on the screen. */
  const paintMore = useCallback((item: Node3D, group: Group) => {
    if (!item.more) return
    for (const sprite of [...group.children] as Sprite[]) drop(group, sprite)
    const sprite = moreSprite(item.more, item.colour ?? tint.current.muted, tint.current)
    if (!sprite) return
    sizeSprite(sprite, true)
    group.add(sprite)
    const look = looks.current.get(item.id)
    popLook(group, look?.size ?? 1, look?.opacity ?? 1)
  }, [sizeSprite])
  const paintTiles = useCallback(() => {
    for (const item of junctions.current.values()) {
      const group = dots.current.get(item.id)
      if (group) paintMore(item, group)
    }
  }, [paintMore])

  /** Frees everything drawn for one node. */
  const dropMarks = useCallback((made: Marks) => {
    for (const key of MARK_KEYS) {
      const sprite = made[key]
      if (sprite) drop(made.group, sprite)
      made[key] = null
    }
  }, [])

  const markAll = useCallback(() => {
    for (const [id, made] of marks.current) {
      if (nodes.current.has(id)) mark(id, made)
      else {
        dropMarks(made) // a node no longer drawn: its pictures are freed
        marks.current.delete(id)
      }
    }
  }, [mark, dropMarks])

  /** The link pills as the view is now: on the links of the hovered node and of the selected one (not when that
   *  is the node in the middle - nearly every link is its own), at most PILLS for a node, its biggest links first.
   *  A pill no longer wanted is freed; each one sits in the middle of its link (the library moves it with the link
   *  while the layout runs: linkPositionUpdate). */
  const showPills = useCallback(() => {
    const holder = pillBox.current
    if (!holder || !graph.current) return
    const { center: middle, selected: chosen, hovered, hidden } = view.current
    const wanted = new Map<string, Link3D>()
    for (const id of new Set([hovered, chosen === middle ? null : chosen])) {
      if (!id || !nodes.current.has(id)) continue
      // (23-Dec: none on the lines of the connections - it would cover their cards; the band's heading says it)
      // (nor on a link to a card hidden while the connections are shown: its line is not drawn either)
      links.current.filter((link) => !link.trunk && !link.colour && (link.edge.source === id || link.edge.target === id)
        && !hidden.has(link.edge.source) && !hidden.has(link.edge.target))
        .sort((a, b) => Math.abs(b.edge.amount ?? 0) - Math.abs(a.edge.amount ?? 0)).slice(0, PILLS)
        .forEach((link) => wanted.set(link.edge.id, link))
    }
    for (const [id, pill] of pills.current) {
      if (wanted.has(id)) continue
      drop(holder, pill)
      pills.current.delete(id)
    }
    const perPx = pxScale()
    for (const [id, link] of wanted) {
      let pill = pills.current.get(id)
      if (!pill) {
        const made = pillSprite(linkPill(link.edge), tint.current) // 17-Dec: a BOM link adds '2 per' / '3 shared parts'
        if (!made) continue
        pill = made
        holder.add(pill)
        pills.current.set(id, pill)
        const a = nodes.current.get(link.edge.source)
        const b = nodes.current.get(link.edge.target)
        pill.position.set(((a?.x ?? 0) + (b?.x ?? 0)) / 2, ((a?.y ?? 0) + (b?.y ?? 0)) / 2, ((a?.z ?? 0) + (b?.z ?? 0)) / 2)
      }
      pill.scale.set(pill.userData.width * perPx, pill.userData.height * perPx, 1)
    }
  }, [pxScale])

  /** 23-Dec: is this link drawn now? Not one of a card hidden while the connections are shown. */
  const linkShown = useCallback((link: Link3D) => {
    const { hidden } = view.current
    return !hidden.has(endId(link.source)) && !hidden.has(endId(link.target))
  }, [])

  /** 17-Dec: the layers' captions of a BOM graph as the view is now: made (again when `fresh`: new layers, another
   *  theme) in their own group in the scene, each the same size on the screen. A graph without layers has none
   *  (their group leaves the scene). */
  const showCaptions = useCallback((fresh: boolean) => {
    const made = graph.current
    if (!made) return
    let holder = captionBox.current
    const count = captions.current.length + heads.current.length // 22-Dec: and the bands' headings across
    if (holder && (fresh || !count)) {
      for (const sprite of [...holder.children] as Sprite[]) drop(holder, sprite)
    }
    if (!count) {
      if (holder) made.scene().remove(holder)
      captionBox.current = null
      return
    }
    if (!holder) {
      holder = new Group()
      holder.renderOrder = 25
      captionBox.current = holder
      made.scene().add(holder)
    }
    if (!holder.children.length) {
      for (const one of captions.current) {
        const sprite = captionSprite(one.caption, one.width, tint.current)
        if (!sprite) continue
        sprite.position.set(one.x, one.y, one.z)
        holder.add(sprite)
      }
      for (const one of heads.current) {
        const sprite = captionSprite(one.caption, 1000, tint.current, true) // (one line: acrossLayout made room for it)
        if (!sprite) continue
        sprite.position.set(one.x, one.y, one.z)
        sprite.userData.delay = one.delay
        holder.add(sprite)
      }
    }
    const hide = view.current.hidden.size > 0 // the connections shown: the layers' captions hidden, the headings shown
    for (const sprite of holder.children as Sprite[]) {
      sizeSprite(sprite, Boolean(sprite.userData.head))
      sprite.visible = !(hide && !sprite.userData.head)
      sprite.material.opacity = 1
    }
  }, [sizeSprite])

  /** 22-Dec: the captions while cards move - gather: the ones that go fade out (the headings; the layers' captions
   *  when cards will hide); spread: each band's heading fades in when its band comes out. */
  const fadeWords = useCallback((kind: 'gather' | 'spread', elapsed: number, hiding: boolean) => {
    const holder = captionBox.current
    if (!holder) return
    for (const sprite of holder.children as Sprite[]) {
      if (kind === 'gather') {
        if (sprite.userData.head || hiding) sprite.material.opacity = Math.max(0, 1 - elapsed / GATHER_MS)
      } else if (sprite.userData.head) {
        sprite.material.opacity = Math.max(0, Math.min(1, (elapsed - Number(sprite.userData.delay ?? 0)) / 200))
      }
    }
  }, [])

  /** 24-Dec: puts the button of `beside` next to its card as the picture is now (the camera, the card's place, its
   *  label): right of its disc, else left, over or under it (besideCard.ts). Hidden while its card is hidden, behind
   *  the camera or out of the picture. No animation: it is simply where the card is on every frame drawn. */
  const placeBeside = useCallback(() => {
    const el = besideBox.current
    if (!el) return
    const hide = () => { if (el.style.visibility !== 'hidden') el.style.visibility = 'hidden' }
    const made = graph.current
    const canvas = mount.current
    const item = besideId.current ? nodes.current.get(besideId.current) : undefined
    if (!made || !canvas || !item || view.current.hidden.has(item.id)) return hide()
    const size = { width: made.width() || 800, height: made.height() || view.current.height }
    const eye = made.cameraPosition() as Spot
    const looks = (made.controls() as { target?: Spot } | undefined)?.target ?? MIDDLE
    const far = Math.hypot(looks.x - eye.x, looks.y - eye.y, looks.z - eye.z) || 1
    const focal = focalOf(size.height, (made.camera() as PerspectiveCamera | undefined)?.fov || 50)
    const { center: middle, selected: chosen, anchor, chips, labels } = view.current
    /** What one card takes in the picture, in px (y down): its disc (or chip, or tile) and its label; null: not seen. */
    const taken = (one: Node3D): { disc: Box; all: Box[] } | null => {
      if (![one.x, one.y, one.z].every(Number.isFinite)) return null
      const [x, y, z] = [one.x as number, one.y as number, one.z as number]
      const depth = ((x - eye.x) * (looks.x - eye.x) + (y - eye.y) * (looks.y - eye.y) + (z - eye.z) * (looks.z - eye.z)) / far
      if (depth <= 0) return null
      const per = focal / depth // px per unit of the graph, where this card is
      const at = made.graph2ScreenCoords(x, y, z)
      const around = (w: number, h: number): Box => ({ left: at.x - w / 2, right: at.x + w / 2, top: at.y - h / 2, bottom: at.y + h / 2 })
      const flat = one.more ? (one.more.back ? BACK_SIZE : MORE_SIZE) : chips.get(one.id)
      if (flat) { // a chip or a tile: one box, as big as the places are
        const box = around(flat.w * plan.current.unit * per, flat.h * plan.current.unit * per)
        return { disc: box, all: [box] }
      }
      const centre = one.id === middle
      const ring = one.id === chosen ? (centre ? 1.6 : 1.3) : centre ? HALO : 1
      const disc = around(one.r * 2 * ring * per, one.r * 2 * ring * per)
      const drawn = marks.current.get(one.id)
      const card = drawn?.full?.visible ? drawn.full : drawn?.label?.visible ? drawn.label : null
      if (!card) return { disc, all: [disc] }
      const by = one.id === anchor ? plan.current.unit * per : card === drawn?.label ? labels : 1 // the label's size on the screen
      const top = at.y + one.r * (centre ? MIDDLE_BELOW : 1) * per + CARD_GAP * by
      const half = (Number(card.userData.width) * by) / 2
      return { disc, all: [disc, { left: at.x - half, right: at.x + half, top, bottom: top + Number(card.userData.height) * by }] }
    }
    const mine = taken(item)
    const midX = mine ? (mine.disc.left + mine.disc.right) / 2 : -1
    const midY = mine ? (mine.disc.top + mine.disc.bottom) / 2 : -1
    if (!mine || midX < 0 || midX > size.width || midY < 0 || midY > size.height) return hide()
    const others: Box[] = [{ left: size.width - 48, right: size.width, top: 0, bottom: 128 }] // the zoom buttons
    for (const one of [...nodes.current.values(), ...junctions.current.values()]) {
      if (one === item || view.current.hidden.has(one.id) || (one.junction !== undefined && !one.more)) continue
      others.push(...(taken(one)?.all ?? []))
    }
    // 24-Dec: the connections shown around this card: its trunks (to each band's dot) and the bands' headings are kept
    // clear too - the button never stands on the item, its name or a line to a group
    const lines: Line[] = []
    if (item.id === anchor) {
      const start = made.graph2ScreenCoords(item.x as number, item.y as number, item.z as number)
      const depth = (((item.x as number) - eye.x) * (looks.x - eye.x) + ((item.y as number) - eye.y) * (looks.y - eye.y)
        + ((item.z as number) - eye.z) * (looks.z - eye.z)) / far
      const per = focal / (depth || 1) // px per unit of the graph, where the connections stand
      for (const one of junctions.current.values()) {
        if (one.more || ![one.x, one.y, one.z].every(Number.isFinite)) continue
        const end = made.graph2ScreenCoords(one.x as number, one.y as number, one.z as number)
        lines.push({ x1: start.x, y1: start.y, x2: end.x, y2: end.y })
      }
      for (const head of heads.current) {
        const at = made.graph2ScreenCoords(head.x, head.y, head.z)
        const half = (ACROSS_HEAD * plan.current.unit * per) / 2
        others.push({ left: at.x, right: at.x + headWidth(head.caption) * plan.current.unit * per, top: at.y - half, bottom: at.y + half })
      }
    }
    const place = besidePlace(mine.disc, mine.all, { width: el.offsetWidth || 140, height: el.offsetHeight || 28 },
      { left: 0, right: size.width, top: 0, bottom: size.height }, others, lines, chips.has(item.id))
    if (!place) return hide()
    const move = `translate(${Math.round(place.x + canvas.offsetLeft)}px, ${Math.round(place.y + canvas.offsetTop)}px)`
    if (el.style.transform !== move) el.style.transform = move
    if (el.dataset.side !== place.side) el.dataset.side = place.side
    if (el.style.visibility !== 'visible') el.style.visibility = 'visible'
  }, [])

  /** 24-Dec: a camera move still to come after a change of the drawing's size: not needed any more. */
  const stopSizing = useCallback(() => {
    if (sizing.current) window.clearTimeout(sizing.current.timer)
    sizing.current = null
  }, [])

  /** Stops Fit's move back where it is now: the balls it held are let go (the middle one stays pinned). */
  const stopGlide = useCallback(() => {
    const { frame, items } = glide.current
    if (frame) cancelAnimationFrame(frame)
    for (const item of items) {
      if (item.id === view.current.center) continue
      delete item.fx
      delete item.fy
      delete item.fz
    }
    glide.current = { frame: 0, items: [] }
  }, [])

  /** 22-Dec: gives one moving card (or junction) its look of now. */
  const lookNow = useCallback((id: string, size: number, opacity: number) => {
    looks.current.set(id, { size, opacity })
    const group = marks.current.get(id)?.group ?? dots.current.get(id)
    if (group) popLook(group, size, opacity)
  }, [])

  /** 22-Dec: ends the cards' moves at once. end: a spread - each one at its place, let go (a pinned one held),
   *  fully shown; a gather - each one stays in the anchor, unseen, until the next state is drawn. undo (a gather
   *  only: another state was asked for before it ended): each one back where it was, shown in full. */
  const endMoves = useCallback((how: 'end' | 'undo') => {
    const { frame, kind, moves } = moving.current
    if (frame) cancelAnimationFrame(frame)
    moving.current = { frame: 0, kind: '', moves: [], target: '' }
    if (kind === 'gather' && how === 'end') return
    for (const move of moves) {
      const spot = how === 'undo' ? move.from : move.to
      Object.assign(move.item, spot, { vx: 0, vy: 0, vz: 0 })
      if (move.pin) Object.assign(move.item, { fx: spot.x, fy: spot.y, fz: spot.z })
      else {
        delete move.item.fx
        delete move.item.fy
        delete move.item.fz
      }
      looks.current.delete(move.item.id)
      const group = marks.current.get(move.item.id)?.group ?? dots.current.get(move.item.id)
      if (group) popLook(group, 1, 1)
    }
  }, [])

  /** 22-Dec: moves the cards (held on each frame, so the layout does not pull them elsewhere). gather: each one
   *  into the anchor, shrinking and fading out (eased in and out); spread: each one out of the anchor to its place,
   *  growing a little past its size and settling back, fading in (quickly out, gently into its place). Then `after`. */
  const runMoves = useCallback((kind: 'gather' | 'spread', moves: Move[], target: string, words: (elapsed: number) => void,
    after: () => void) => {
    const made = graph.current
    if (!made || !moves.length) return
    const engine = engineOf(made)
    let begin: number | null = null
    const step = (now: number) => {
      begin ??= now
      let left = false
      for (const move of moves) {
        const done = Math.max(0, Math.min(1, (now - begin - move.delay) / move.ms))
        if (done < 1) left = true
        const eased = kind === 'gather' ? (done < 0.5 ? 4 * done ** 3 : 1 - (-2 * done + 2) ** 3 / 2) : 1 - (1 - done) ** 3
        const { from, to } = move
        const at = { x: from.x + (to.x - from.x) * eased, y: from.y + (to.y - from.y) * eased, z: from.z + (to.z - from.z) * eased }
        Object.assign(move.item, at, { fx: at.x, fy: at.y, fz: at.z, vx: 0, vy: 0, vz: 0 })
        if (move.glide) continue
        if (kind === 'gather') lookNow(move.item.id, 1 - (1 - ACROSS_SMALL) * eased, 1 - eased)
        else {
          const back = done >= 1 ? 1 : 1 + 2.2 * (done - 1) ** 3 + 1.2 * (done - 1) ** 2
          lookNow(move.item.id, ACROSS_SMALL + (1 - ACROSS_SMALL) * back, Math.min(1, done * 1.8))
        }
      }
      words(now - begin)
      engine?.resetCountdown() // the library draws the balls and links where they are now
      if (left) {
        moving.current.frame = requestAnimationFrame(step)
        return
      }
      endMoves('end')
      after()
    }
    moving.current = { frame: requestAnimationFrame(step), kind, moves, target }
  }, [endMoves, lookNow])

  // the library is made once (and taken apart when 3D is left): the drawing loop stops, the WebGL context is freed
  useEffect(() => {
    const el = mount.current
    const outer = box.current
    if (!el || !outer) return
    let made: ForceGraph3DInstance
    try {
      made = new ForceGraph3D(el, { controlType: 'orbit' })
    } catch {
      handlers.current.onNoWebGL?.() // no WebGL after all: back to 2D
      return
    }
    graph.current = made
    nodes.current = new Map()
    marks.current = new Map()
    drawnCenter.current = undefined
    const scene = made.scene()
    // 24-Dec: the browser took the WebGL context away (the graphics card's memory, too many 3D pages, a driver reset):
    // the canvas stays empty from then on - the page shows a message with Try again instead (not when we let it go below)
    let apart = false
    const canvas = made.renderer()?.domElement as HTMLCanvasElement | undefined
    const contextLost = () => { if (!apart) handlers.current.onLost?.() }
    canvas?.addEventListener?.('webglcontextlost', contextLost)
    // the pills' own group, drawn after the links (the library gives them renderOrder 10) and the nodes (20)
    const holder = new Group()
    holder.renderOrder = 30
    pillBox.current = holder
    pills.current = new Map()
    scene.add(holder)

    // 22-Dec: a band's junction or a card hidden while the connections are shown: no tooltip, never picked
    const unseen = (n: object) => (n as Node3D).junction !== undefined || view.current.hidden.has(String((n as Node3D).id))
    // how long the layout wants a link: as far apart as its two ends' own places (see the forces below)
    const ofEnd = (end: string | Node3D) => (typeof end === 'object' ? end : nodes.current.get(end) ?? junctions.current.get(end))
    const linkLength = (l: Link3D) => {
      const [a, b] = [ofEnd(l.source), ofEnd(l.target)]
      const [from, to] = [a && homes.current.get(a.id), b && homes.current.get(b.id)]
      if (from && to) return Math.max(1, Math.hypot(from.x - to.x, from.y - to.y, from.z - to.z))
      return 30 + (a?.r ?? 0) + (b?.r ?? 0)
    }
    const link = made.d3Force('link') as unknown as { distance?: (value: (l: Link3D) => number) => unknown } | undefined

    made.backgroundColor(tint.current.box).showNavInfo(false)
      .enableNodeDrag(true) // a ball can be dragged (read when the data is drawn: set before it)
      .width(el.clientWidth || 800).height(view.current.height)
      .nodeId('id').nodeRelSize(1)
      .nodeVal((n) => (n as Node3D).r ** 3) // the size the library takes a node to have: a link's arrow stops at its edge
      .nodeColor((n) => LOOK_COLOURS[lookOf((n as Node3D).node)])
      .nodeLabel((n) => {
        const { more } = n as Node3D
        if (more) return `<div class="chart-tip-label">${more.back ? `Back: ${more.back.toLowerCase()}` : `Show ${more.count} more`}</div>`
        return unseen(n) ? '' : nodeTip((n as Node3D).node)
      })
      // a node is our own group (the disc, the card, the rings) instead of the library's ball
      .nodeThreeObject((n) => {
        const item = n as Node3D
        if (item.junction !== undefined) {
          // 22-Dec: a band's junction: only its dot (never picked), in the look its move has now
          const group = new Group()
          group.renderOrder = 20
          if (item.more) { // 23-Dec: a band's "+N more" tile (a click: onNodeClick)
            dots.current.set(item.id, group)
            paintMore(item, group)
            return group
          }
          const dot = junctionSprite(item.colour ?? tint.current.muted)
          if (dot) {
            dot.scale.set(item.r * 2, item.r * 2, 1)
            group.add(dot)
          }
          dots.current.set(item.id, group)
          const look = looks.current.get(item.id)
          popLook(group, look?.size ?? 1, look?.opacity ?? 1)
          return group
        }
        const before = marks.current.get(item.id)
        if (before) dropMarks(before) // drawn before (another middle node since): its pictures are freed
        const group = new Group()
        group.renderOrder = 20 // after the links: a line never crosses a disc
        const made3: Marks = { group, icon: null, label: null, full: null, middle: null, ring: null }
        marks.current.set(item.id, made3)
        mark(item.id, made3)
        return group
      })
      // thin, light lines in the theme's muted colour (22-Dec: the lines of the connections in their band's colour,
      // straight, no arrow; a link of a hidden card is not drawn)
      .linkColor((l) => linkColour(l as Link3D, tint.current.muted))
      .linkWidth((l) => (l as Link3D).width)
      .linkVisibility((l) => linkShown(l as Link3D))
      .linkOpacity(tint.current.dark ? LINK_OPACITY_DARK : LINK_OPACITY)
      .linkDirectionalArrowLength((l) => ((l as Link3D).colour ? 0 : 2.5 + (l as Link3D).width * 2))
      .linkDirectionalArrowRelPos(1)
      .linkDirectionalArrowColor((l) => linkColour(l as Link3D, tint.current.muted))
      .linkLabel((l) => (l as Link3D).trunk ?? edgeTip((l as Link3D).edge, byId.current))
      // each time the library moves a link (the layout running, a ball dragged, Fit), its pill moves to its middle
      .linkPositionUpdate((_line, { start, end }, l) => {
        const pill = pills.current.get((l as Link3D).edge.id)
        if (pill) pill.position.set((start.x + end.x) / 2, (start.y + end.y) / 2, (start.z + end.z) / 2)
        return false // the library draws the line itself
      })
      .onNodeClick((n) => {
        const { more } = n as Node3D
        if (more) { // 23-Dec: the next cards of its band; the 2nd click of a double-click adds nothing
          const again = lastMore.current.tile === String((n as Node3D).id) && Date.now() - lastMore.current.at < MORE_WAIT
          lastMore.current = { tile: String((n as Node3D).id), at: Date.now() }
          if (again || moving.current.kind) return
          if (more.back) handlers.current.onBack?.(more.group)
          else handlers.current.onMore?.(more.group)
          return
        }
        if (unseen(n)) return // 22-Dec: a junction, a hidden card (the library never picks them: to be sure)
        const id = String((n as Node3D).id)
        const now = Date.now()
        // 24-Dec: the 2nd click of a double-click on the button beside a card (the button moved away under the mouse)
        if (now - besideClick.current < DOUBLE) return
        const again = lastClick.current.id === id && now - lastClick.current.at < DOUBLE
        if (again) {
          // the 2nd click of a double-click: only "go in" (GraphConnections' QUIET ignores it right after a change of place)
          lastClick.current = { id: '', at: 0 }
          handlers.current.onOpen(id)
          return
        }
        lastClick.current = { id, at: now }
        handlers.current.onSelect(id)
      })
      .onNodeHover((n) => {
        const before = view.current.hovered
        view.current.hovered = n && !unseen(n) ? String((n as Node3D).id) : null
        for (const id of [before, view.current.hovered]) {
          const found = id ? marks.current.get(id) : undefined
          if (id && found) mark(id, found)
        }
        showPills() // the hovered node's links are named
      })
      .onNodeDrag(() => {
        if (glide.current.frame) stopGlide() // a ball dragged during Fit's move: the hand wins
      })
      .onNodeDragEnd((n) => {
        // a ball dropped somewhere: that is its own place now (the layout does not pull it back)
        const item = n as Node3D
        if (item.junction !== undefined || item.id === view.current.center || ![item.x, item.y, item.z].every(Number.isFinite)) return
        homes.current.set(item.id, { x: item.x as number, y: item.y as number, z: item.z as number })
        relink.current() // its links as long as its new place asks
      })
      .warmupTicks(40).cooldownTime(3000)
      .onEngineStop(() => {
        // the layout settled: the first time after a new middle node (or new nodes) their places are the first
        // picture Fit brings back. Later settles (after a drag) leave it as it is. (The camera was put in front
        // when the nodes got their places: their places were known then.)
        if (!keepSpots.current) return
        keepSpots.current = false
        for (const item of nodes.current.values()) {
          if (firstSpots.current.has(item.id)) continue
          if (item.id === view.current.center) firstSpots.current.set(item.id, { ...MIDDLE })
          else if ([item.x, item.y, item.z].every(Number.isFinite)) {
            firstSpots.current.set(item.id, { x: item.x as number, y: item.y as number, z: item.z as number })
          }
        }
      })
    // The layout's forces. The balls start at their places (placeNodes): a link is as long as the places of its
    // two ends ask (else the library's way: a little longer than the two balls), so the links pull no ball away
    // from its place; 'home' pulls every ball softly back to its own place (as d3's forceX does: the further away,
    // the stronger); the push between balls (charge) reaches only PUSH_REACH disc sizes - set for each new middle
    // node, by the number of nodes - so it acts only when a ball is dragged close to another. The library's own
    // 'center' force is not needed: the middle node is pinned at the centre.
    // (the link force reads the lengths only when it is given them or new data: a dropped ball and Fit give them again)
    relink.current = () => link?.distance?.(linkLength)
    relink.current()
    const home = (alpha: number) => {
      for (const item of nodes.current.values()) {
        const spot = homes.current.get(item.id)
        if (!spot || ![item.x, item.y, item.z].every(Number.isFinite)) continue
        item.vx = (item.vx ?? 0) + (spot.x - (item.x as number)) * HOME * alpha
        item.vy = (item.vy ?? 0) + (spot.y - (item.y as number)) * HOME * alpha
        item.vz = (item.vz ?? 0) + (spot.z - (item.z as number)) * HOME * alpha
      }
    }
    made.d3Force('home', home as never).d3Force('center', null)

    // the box's width follows the page (Hide details, the window); jsdom (the tests) has no ResizeObserver
    setWidth(el.clientWidth)
    const watch = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => setWidth(el.clientWidth))
    watch?.observe(el)

    // a wheel away from the balls never reaches the library's controls (they listen on its canvas, inside this
    // box), so the page scrolls instead of the graph zooming. Nothing is prevented here: the browser scrolls as usual.
    const wheel = (event: Event) => {
      const found = nodesBox(made, [...[...nodes.current.values()].filter((item) => !view.current.hidden.has(item.id)),
        ...[...junctions.current.values()].filter((item) => item.more)])
      if (!found) return // where the balls are is not known: the library zooms
      const rect = el.getBoundingClientRect()
      const { clientX, clientY } = event as MouseEvent
      const x = clientX - rect.left
      const y = clientY - rect.top
      const near = x >= found.left - NEAR && x <= found.right + NEAR && y >= found.top - NEAR && y <= found.bottom + NEAR
      if (!near) event.stopPropagation()
    }
    const how = { capture: true, passive: true }
    outer.addEventListener('wheel', wheel, how)

    return () => {
      apart = true
      canvas?.removeEventListener?.('webglcontextlost', contextLost)
      stopGlide()
      endMoves('end')
      stopSizing()
      put.current = null
      chosenView.current = null
      laidFor.current = { width: 0, height: 0 }
      sizeDrawn.current = { width: 0, height: 0 }
      acrossDrawn.current = ''
      acrossAnchor.current = null
      acrossIds.current = new Set()
      acrossCamera.current = null
      heads.current = []
      looks.current = new Map()
      gatheredFor.current = null
      acrossSize.current = ''
      view.current.hidden = new Set()
      view.current.anchor = null
      view.current.chips = new Map()
      for (const group of dots.current.values()) for (const sprite of [...group.children] as Sprite[]) drop(group, sprite)
      dots.current = new Map()
      junctions.current = new Map()
      outer.removeEventListener('wheel', wheel, how)
      watch?.disconnect()
      graph.current = null
      relink.current = () => {}
      // every picture we made is freed: the discs, cards and rings of each node, and the pills
      for (const item of marks.current.values()) dropMarks(item)
      marks.current = new Map()
      for (const pill of pills.current.values()) drop(holder, pill)
      pills.current = new Map()
      pillBox.current = null
      const words = captionBox.current // the layers' captions (a BOM graph)
      if (words) for (const sprite of [...words.children] as Sprite[]) drop(words, sprite)
      captionBox.current = null
      captions.current = []
      layered.current = null
      try {
        scene.remove(holder)
        if (words) scene.remove(words)
      } catch {
        // the scene is gone already
      }
      try {
        made.pauseAnimation()
        made._destructor()
        made.renderer().forceContextLoss()
      } catch {
        // already taken apart
      }
      const global = window as unknown as { scene?: unknown }
      if (global.scene === scene) delete global.scene // the library leaves its scene on window
      el.replaceChildren()
    }
  }, [mark, dropMarks, showPills, stopGlide, endMoves, paintMore, linkShown, stopSizing])

  /** 24-Dec: puts the camera there (ms: in one smooth move) and keeps where it was put. */
  const putCamera = useCallback((to: CameraView, ms: number) => {
    const made = graph.current
    if (!made) return
    if (ms && put.current && performance.now() < put.current.until) {
      // a move still going on: from where the camera is now (the library would first jump to that move's end)
      const { lookAt, ...at } = made.cameraPosition() as Spot & { lookAt: Spot }
      made.cameraPosition(at, { x: lookAt.x, y: lookAt.y, z: lookAt.z } as never, 0)
    }
    made.cameraPosition(to.camera, to.target, ms)
    put.current = { ...to, until: performance.now() + ms }
  }, [])

  /** What the chain's cards take in the picture: each disc (the middle one with its ring) and its label, this big,
   *  and the layers' captions. From each card's own place: a card on its way there counts as there. */
  const chainReach = useCallback((labels: number): Reach[] => {
    const all: Reach[] = []
    for (const item of nodes.current.values()) {
      const middle = item.id === view.current.center
      const at = middle ? MIDDLE : homes.current.get(item.id)
      if (!at || acrossIds.current.has(item.id)) continue
      const { w, h } = item.card
      all.push({ ...at, card: item.id, r: item.r * (middle ? 1.6 : 1) })
      all.push({ ...at, card: item.id, r: 0, drop: item.r * (middle ? MIDDLE_BELOW : 1),
        px: { left: (w / 2) * labels, right: (w / 2) * labels, up: 0, down: (CARD_GAP + h) * labels } })
    }
    for (const one of captions.current) {
      all.push({ x: one.x, y: one.y, z: one.z, card: one.key, r: 0, px: { left: 0, right: captionWide(one.caption, one.width), up: 14, down: 14 } })
    }
    return all
  }, [])

  /** 24-Dec: the camera that shows the whole chain in the drawing as big as it is now, and the labels' size there: the
   *  first picture's in a drawing of that size (when all of it fits), else the nearest from the same direction - the
   *  cards grow at most as much as the drawing did. */
  const chainView = useCallback((): CameraView => {
    const made = graph.current as ForceGraph3DInstance
    const { unit } = plan.current
    const size = { width: made.width() || 800, height: made.height() || view.current.height }
    const fov = (made.camera() as PerspectiveCamera).fov || 50
    const spots = [...nodes.current.values()].map((item) => ({ ...item, ...homes.current.get(item.id) }))
    const home = layered.current ?? startView(made, spots, unit, view.current.center)
    const laid = laidFor.current
    const same = Math.abs(size.width - laid.width) < 2 && Math.abs(size.height - laid.height) < 2
    const grown = Math.max(1, size.width / laid.width, size.height / laid.height)
    let best: { view: CameraView; labels: number } | null = null
    for (const labels of LABEL_SIZES) {
      const reach = chainReach(labels)
      const found = same && wholeInView(reach, home, size, 2, fov) ? home
        : fitView(reach, home, size, { nearest: (focalOf(size.height, fov) * unit) / grown, pad: FIT_PAD, centred: true, fov })
      best = { view: found, labels }
      if (!coverEachOther(reach, found, size, fov)) break
    }
    view.current.labels = best?.labels ?? 1
    markAll()
    return best?.view ?? home
  }, [chainReach, markAll])

  /** The view the user chose, in the drawing as big as it is now: as it was when every card it showed is still whole,
   *  else from the same direction a little further back (and aside), just enough for those cards. */
  const keptView = useCallback(({ view: chosen, size: before }: { view: CameraView; size: DrawSize }): CameraView => {
    const made = graph.current as ForceGraph3DInstance
    const size = { width: made.width() || 800, height: made.height() || view.current.height }
    // as much room as when it was chosen (or more): exactly that view
    if (size.height >= before.height - 1 && size.width / size.height >= before.width / before.height - 0.002) return chosen
    const fov = (made.camera() as PerspectiveCamera).fov || 50
    const reach = chainReach(view.current.labels)
    const boxes = screenBoxes(reach, chosen, before, fov)
    // a card whose disc's middle was in the drawing was shown
    const shown = new Set(reach.filter((_, i) => {
      const at = boxes[i]
      return at && Math.abs(at.left + at.right) <= before.width && Math.abs(at.top + at.bottom) <= before.height && !reach[i].px
    }).map((one) => one.card))
    const mine = reach.filter((one) => shown.has(one.card))
    if (!mine.length || wholeInView(mine, chosen, size, 0, fov)) return chosen
    const { camera, target } = chosen
    return fitView(mine, chosen, size, { nearest: Math.hypot(camera.x - target.x, camera.y - target.y, camera.z - target.z), pad: FIT_PAD / 2, centred: false, fov })
  }, [chainReach])

  /** Where the camera is now, and did the user put it there? */
  const viewNow = useCallback((): { view: CameraView; moved: boolean } => {
    const made = graph.current as ForceGraph3DInstance
    const last = put.current
    if (last && performance.now() < last.until) return { view: { camera: last.camera, target: last.target }, moved: false }
    const { x, y, z } = made.cameraPosition() as Spot
    const looks = (made.controls() as { target?: Spot } | undefined)?.target ?? MIDDLE
    const now = { camera: { x, y, z }, target: { x: looks.x, y: looks.y, z: looks.z } }
    return { view: now, moved: !last || !sameView(last, now) }
  }, [])

  /** 24-Dec: the drawing has another size: until it stands still what is drawn keeps its place on the screen, then the
   *  camera moves once. (The connections shown, or coming or going: they are laid out again for the new size instead.) */
  const followSize = useCallback((size: DrawSize) => {
    const before = sizeDrawn.current
    if (!graph.current || (size.width === before.width && size.height === before.height)) return
    sizeDrawn.current = size
    if (!before.width || !laidFor.current.width) return
    const now = sizing.current ?? { timer: 0, size: before, ...viewNow() }
    window.clearTimeout(now.timer)
    if (wantsMotion() && !acrossDrawn.current && size.height === now.size.height && !(put.current && performance.now() < put.current.until)) {
      const held = shiftView(now.view, (size.width - now.size.width) / 2, size.height)
      graph.current.cameraPosition(held.camera, held.target, 0)
    }
    now.timer = window.setTimeout(() => {
      sizing.current = null
      if (!graph.current || acrossDrawn.current || moving.current.kind === 'gather') return
      if (now.moved) chosenView.current = { view: now.view, size: now.size }
      putCamera(chosenView.current ? keptView(chosenView.current) : chainView(), wantsMotion() ? SIZE_MS : 0)
    }, SIZE_WAIT)
    sizing.current = now
  }, [viewNow, putCamera, keptView, chainView])

  // (23-Dec: the drawing's size lays out only the connections again, never the chain)
  const acrossWidth = picture ? layWidth : 0
  const acrossHeight = picture ? drawHeight : 0

  // new data or another node in the middle: the graph again. Another node in the middle: every node gets a new
  // place (placeNodes: clear of each other's cards in the first picture, at different depths), the middle one
  // pinned at the centre, all discs one size by how many there are, and the camera turns to it (it frames them
  // all at once: their places are known now). With the same node in the middle the nodes already drawn keep their
  // place and size; the new ones (Similar customers) get a free place among them, of the same size.
  useEffect(() => {
    const made = graph.current
    if (!made) return
    view.current.height = drawHeight // (23-Dec: the connections make the drawing taller, or lower again, with the data)
    made.width(width || mount.current?.clientWidth || 800).height(drawHeight)
    // 22-Dec: the cards across an anchor (Show connections) stand around it: left out of the layers and the rings
    // (only the ids drawn: none of them in the data - nothing across, nothing hidden)
    const inData = new Set(data.nodes.map((node) => node.id))
    const aside = new Set(across && inData.has(across.anchor) ? across.ids.filter((id) => inData.has(id) && id !== across.anchor) : [])
    const anchorId = aside.size && across ? across.anchor : null
    const acrossNow = anchorId ? [anchorId, ...aside,
      ...(across?.groups ?? []).map((group) => `${acrossCaption(group)}+${group.more ?? 0}`)].join('\n') : ''
    // (23-Dec: another width or height - Hide details, full screen: laid out again, the cards move over)
    const sizeNow = anchorId && picture ? `${layWidth}x${drawHeight}|${picture.chip.w}` : ''
    const acrossChanged = acrossNow !== acrossDrawn.current || sizeNow !== acrossSize.current
    const base = aside.size ? {
      nodes: data.nodes.filter((node) => !aside.has(node.id)),
      edges: data.edges.filter((edge) => !edge.id.startsWith(ACROSS_EDGE) && !aside.has(edge.source) && !aside.has(edge.target)),
    } : data
    // 17-Dec: a BOM graph is drawn in layers, a lifecycle graph in the lifecycle's layers (null: neither)
    const layers = guided ? guidedLayers(base) : layersOf(base)
    // (the same middle node, but now with layers or without them: laid out afresh)
    const same = drawnCenter.current === center && nodes.current.size > 0 && Boolean(layers) === Boolean(layered.current)
    // 23-Dec: the same anchor, other cards of its connections ("+5 more", a card found, a category opened or closed): the
    // cards that stay move over to their new places and only the new ones come out of the anchor
    const grows = acrossChanged && same && anchorId !== null && acrossAnchor.current === anchorId && acrossIds.current.size > 0
    // 22-Dec: while the connections are shown every card but the anchor and those across is hidden
    const hiddenNext = new Set(anchorId ? data.nodes.map((node) => node.id).filter((id) => !aside.has(id) && id !== anchorId) : [])
    const animate = wantsMotion() && typeof requestAnimationFrame === 'function'
    // where a card is now (else its own place, else the middle)
    const posOf = (item: Node3D | undefined): Spot => (item && [item.x, item.y, item.z].every(Number.isFinite)
      ? { x: item.x as number, y: item.y as number, z: item.z as number } : homes.current.get(item?.id ?? '') ?? { ...MIDDLE })
    // 22-Dec: the connections come or go with motion - first the cards that go fly into their anchor and fade out
    // (the drawing does not change yet); once there, this is drawn again (gathered) and the new cards come out
    if (moving.current.kind === 'gather') {
      if (moving.current.target === acrossNow && same) return // on its way there already
      endMoves('undo') // another state asked for: the cards back where they were, and on from there
      showCaptions(false)
    }
    if (acrossChanged && !grows && same && animate && gatheredFor.current !== acrossNow) {
      // 23-Dec: closed (or opened) while cards still come out: that move ends first, else it would stop the new one
      if (moving.current.kind === 'spread') endMoves('end')
      const oldAnchor = acrossAnchor.current ? nodes.current.get(acrossAnchor.current) : undefined
      const newAnchor = anchorId ? nodes.current.get(anchorId) : undefined
      // the cards that go: shown now, but gone (the cards across, closed) or hidden (the band) in the next state
      const going = [...nodes.current.values()].filter((item) => !view.current.hidden.has(item.id) && item.id !== anchorId
        && (!inData.has(item.id) || hiddenNext.has(item.id)))
      // the band goes first, then the cards across (the last band first), then the junctions
      const leaving = [...going.filter((item) => !acrossIds.current.has(item.id)),
        ...going.filter((item) => acrossIds.current.has(item.id)).reverse(), ...junctions.current.values()]
      if (leaving.length) {
        const moves: Move[] = leaving.map((item, i) => {
          // a card across (or junction) goes into its own anchor, a card of the band into the new one
          const into = acrossIds.current.has(item.id) || item.junction !== undefined ? oldAnchor ?? newAnchor : newAnchor ?? oldAnchor
          return { item, from: posOf(item), to: posOf(into), delay: (GATHER_LATE * i) / Math.max(1, leaving.length - 1), ms: GATHER_MS,
            pin: item.junction !== undefined || item.id === center }
        })
        const hiding = hiddenNext.size > 0 && view.current.hidden.size === 0 // the layers' captions go too
        runMoves('gather', moves, acrossNow, (elapsed) => fadeWords('gather', elapsed, hiding), () => {
          gatheredFor.current = acrossNow
          setGathered((n) => n + 1)
        })
        return
      }
    }
    gatheredFor.current = null
    endMoves('end') // cards still coming out: at their places at once
    if (acrossChanged) stopGlide() // (Fit's move back: the cards it moves change now)
    looks.current = new Map() // (the cards gathered into the anchor are hidden or gone now)
    drawnCenter.current = center
    view.current.center = center
    view.current.anchor = anchorId
    view.current.chips = new Map(picture ? [...aside].map((id) => [id, picture.chip]) : [])
    const outer = data.nodes.filter((node) => node.id !== center).length
    const own = base.nodes.filter((node) => node.id !== center).length // the cards of the drawing without those across
    if (!same) {
      plan.current = { unit: layoutUnit(own), disc: discSize(own), short: own > FULL_CARDS, own: own > FULL_CARDS }
      homes.current = new Map()
    } else plan.current.short = plan.current.own || own > FULL_CARDS // more nodes now (Similar customers): short cards
    const { unit, disc } = plan.current
    const viewWidth = made.width() || mount.current?.clientWidth || 800
    const viewHeight = view.current.height
    const fov = (made.camera() as PerspectiveCamera).fov || 50
    const distance = (unit * viewHeight) / (2 * Math.tan((fov * Math.PI) / 360)) // the camera's, in the first picture
    const next = new Map<string, Node3D>()
    for (const node of data.nodes) {
      const item: Node3D = (same ? nodes.current.get(node.id) : undefined)
        ?? { id: node.id, node, r: ((node.id === center ? MIDDLE_DISC : disc) / 2) * unit, card: { w: 0, h: 0 } }
      item.node = node
      if (node.id === center) Object.assign(item, MIDDLE, { fx: 0, fy: 0, fz: 0 })
      next.set(node.id, item)
    }
    // the places (px of the first picture, y up) of the nodes that have none yet, clear of those that have one; with
    // the cards they show at rest (full or short, see plan.short)
    const placed = (item: Node3D) => [item.x, item.y, item.z].every(Number.isFinite)
    // the room a node takes in the first picture, with the card it shows at rest
    const roomOf = (item: Node3D): Room => {
      const text = cardText(item.node, plan.current.short && item.id !== center, view.current.narrow)
      item.card = cardSize(text.name, text.fact, text.short) ?? { w: 0, h: 0 }
      const px = item.id === center ? MIDDLE_DISC / 2 : disc / 2 // the disc's radius
      return { side: Math.max(px, item.card.w / 2), up: px * (item.id === center ? HALO : 1),
        down: px * (item.id === center ? MIDDLE_BELOW : 1) + CARD_GAP + item.card.h }
    }
    // 17-Dec: a BOM graph - every node's place in its layer (graphLayers.ts); the nodes drawn before (the same
    // middle node) keep theirs. Short cards when the full ones make the layers too big for the drawing.
    const placeLayers = (found: NonNullable<typeof layers>): LayerPlan => {
      const layout = () => {
        view.current.short = plan.current.short
        const rooms = new Map([...next.values()].map((item) => [item.id, roomOf(item)]))
        return layerPlan(found, rooms, center, { width: viewWidth, height: viewHeight, unit, fov, least: viewWidth - panelTakes.current })
      }
      let laid = layout()
      if (laid.overflow > 0 && !plan.current.short) {
        plan.current.short = true
        laid = layout()
      }
      for (const item of next.values()) {
        const spot = laid.spots.get(item.id)
        if (!spot || (same && placed(item) && homes.current.has(item.id))) continue
        if (item.id === center) {
          item.r = (MIDDLE_DISC / 2) * spot.scale
          continue // pinned at the centre
        }
        Object.assign(item, { x: spot.x, y: spot.y, z: spot.z, r: (disc / 2) * spot.scale })
        homes.current.set(item.id, { x: spot.x, y: spot.y, z: spot.z })
      }
      return laid
    }
    const placeAll = () => {
      view.current.short = plan.current.short
      const placing = [...next.values()].filter((item) => !aside.has(item.id)).map((item) => {
        const room = roomOf(item)
        // a node with a place: where the camera of the first picture sees it
        const seen = placed(item) ? distance / Math.max(1, distance - (item.z as number)) / unit : 0
        return { item, room, fixed: item.id === center || placed(item), x: (item.x ?? 0) * seen, y: (item.y ?? 0) * seen }
      })
      return { placing, hit: placeNodes(placing, viewWidth, viewHeight) }
    }
    const laid = layers ? placeLayers(layers) : null
    if (!layers) {
      let { placing, hit } = placeAll()
      if (hit > 0 && !plan.current.short) {
        // the full cards do not all fit clear of each other in this drawing (a small screen, long names): short ones
        plan.current.short = true
        ;({ placing, hit } = placeAll())
      }
      // from px to the graph's units, each at its own depth: a node nearer the camera is drawn a little closer to the
      // middle and a little smaller, so the camera sees every disc the same size and every place as planned
      let depth = 0
      for (const one of placing) {
        if (one.fixed) continue
        depth += 1
        const z = DEPTH * distance * (((depth * 0.618034) % 1) * 2 - 1)
        const near = (distance - z) / distance
        Object.assign(one.item, { x: one.x * unit * near, y: one.y * unit * near, z, r: (disc / 2) * unit * near })
        homes.current.set(one.item.id, { x: one.item.x as number, y: one.item.y as number, z })
      }
    }
    // 22-Dec: the cards across their anchor, around it (picture: px from the anchor, in the graph's units at the anchor's
    // depth). A card across drawn before for the same anchor moves over; the new ones come out of the anchor (see
    // below). Each band gets its junction.
    const acrossPlaces: { item: Node3D; to: Spot; from: Spot | null; glide?: boolean }[] = []
    const junctionsNext = new Map<string, Node3D>()
    const junctionMoves: Move[] = []
    const bandOf = new Map<string, string>() // a card across: its band's junction
    const delays = new Map<string, number>() // a card across: when it comes out (ms), band by band
    const headsBefore = JSON.stringify(heads.current)
    let anchorAt: Spot = { ...MIDDLE }
    let acrossView: { camera: Spot; target: Spot } | null = null
    if (anchorId && picture) {
      const anchorItem = next.get(anchorId) as Node3D
      anchorAt = anchorId === center ? { ...MIDDLE } : homes.current.get(anchorId) ?? posOf(anchorItem)
      const items = [...aside].map((id) => next.get(id)).filter((item): item is Node3D => Boolean(item))
      const { groups, plan: laidOut } = picture
      const world = (spot: { x: number; y: number }): Spot => ({ x: anchorAt.x + spot.x * unit, y: anchorAt.y + spot.y * unit, z: anchorAt.z })
      // band by band: when each band's cards (one after another) and its heading come out
      const pause = Math.min(SPREAD_BAND, SPREAD_LATE / (2 * Math.max(1, groups.length - 1)))
      const late = Math.min(45, (SPREAD_LATE - pause * Math.max(0, groups.length - 1)) / Math.max(1, items.length - 1))
      const starts: number[] = []
      let begin = 0
      const kept = new Set(grows ? acrossIds.current : []) // 23-Dec: shown already: only the new ones come out, one by one
      const fresh = items.filter((item) => !kept.has(item.id))
      if (grows) {
        fresh.forEach((item, i) => delays.set(item.id, Math.min(45 * i, SPREAD_LATE)))
        // (a heading shown already stays; one that moves comes in again once its cards are nearly there, never over them)
        const before = new Map(heads.current.map((head) => [head.caption, `${head.x},${head.y}`]))
        laidOut.heads.forEach((head) => {
          const at = world(head)
          starts[head.band] = before.get(head.caption) === `${at.x},${at.y}` ? -1000 : SPREAD_MS * 0.7
        })
      } else groups.forEach((group, band) => {
        starts[band] = begin
        group.ids.forEach((id, i) => delays.set(id, begin + i * late))
        begin += (group.ids.length - 1) * late + pause
      })
      heads.current = laidOut.heads.map((head) => ({ caption: head.caption, ...world(head), delay: starts[head.band] ?? 0 }))
      for (const spot of laidOut.junctions) {
        const group = groups[spot.band]
        const first = next.get(group.ids[0]) as Node3D
        const id = `${JUNCTION}${spot.band}`
        const caption = acrossCaption(group)
        const colour = LOOK_COLOURS[(group.look as GraphLook | undefined) ?? lookOf(first.node)]
        // (one drawn before stays - of another colour now, a category opened: a new one)
        const kept3d = (one: string) => {
          const old = acrossChanged && !grows ? undefined : junctions.current.get(one)
          return old?.colour === colour ? old : undefined
        }
        const before = kept3d(id)
        const from = before && posOf(before)
        const item: Node3D = before ?? { id, node: { ...first.node, id, label: caption }, r: (JUNCTION_PX / 2) * unit, card: { w: 0, h: 0 } }
        const to = world(spot)
        Object.assign(item, { junction: caption, colour }, to, { fx: to.x, fy: to.y, fz: to.z })
        if (!from) junctionMoves.push({ item, from: { ...anchorAt }, to, delay: starts[spot.band] ?? 0, ms: SPREAD_MS * 0.7, pin: true })
        else if (grows) junctionMoves.push({ item, from, to, delay: 0, ms: SPREAD_MS, pin: true, glide: true })
        junctionsNext.set(id, item)
        for (const card of group.ids) bandOf.set(card, id)
        // 23-Dec: the band's tiles: "All categories" before its cards, "+N more" after the last one
        const name = group.key ?? group.title
        const tiles = [...(group.back ? [{ tile: backId(group), more: { group: name, count: 0, back: group.back } }] : []),
          ...(group.more ? [{ tile: moreId(group), more: { group: name, count: group.more } }] : [])]
        for (const { tile, more } of tiles) {
          const tileAt = laidOut.spots.get(tile)
          if (!tileAt) continue
          const old = kept3d(tile)
          const start = old && posOf(old)
          const one: Node3D = old ?? { id: tile, node: { ...first.node, id: tile, label: '' }, r: (MORE_SIZE.h / 2) * unit, card: { w: 0, h: 0 } }
          const end = world(tileAt)
          Object.assign(one, { junction: '', colour, more }, end, { fx: end.x, fy: end.y, fz: end.z })
          if (!start) junctionMoves.push({ item: one, from: { ...anchorAt }, to: end, delay: more.back ? 0 : delays.get(group.ids[group.ids.length - 1]) ?? 0, ms: SPREAD_MS, pin: true })
          else if (grows) junctionMoves.push({ item: one, from: start, to: end, delay: 0, ms: SPREAD_MS, pin: true, glide: true })
          junctionsNext.set(tile, one)
        }
      }
      for (const item of items) {
        item.r = (picture.chip.h / 2) * unit
        const spot = laidOut.spots.get(item.id)
        if (!spot) continue
        const to = world(spot)
        const drawnBefore = same && placed(item) && acrossIds.current.has(item.id)
        if (drawnBefore && !acrossChanged) continue // the same connections drawn before: it stays
        homes.current.set(item.id, to)
        acrossPlaces.push(drawnBefore ? { item, to, from: grows ? posOf(item) : null, glide: grows } : { item, to, from: { ...anchorAt } })
      }
      // the camera straight in front of them, as far as the first picture's (1 px = unit), further when too big
      const box = laidOut.box
      // (24-Dec: with room to spare a little nearer - the cards bigger, never past 1 / ZOOM_IN)
      const back = Math.max(ZOOM_IN, laidOut.scale) // (a little to the right of them: room for the zoom buttons)
      const target = world({ x: (box.left + box.right + ZOOM_ROOM * back) / 2, y: (box.top + box.bottom) / 2 })
      acrossView = { camera: { x: target.x, y: target.y, z: target.z + distance * back }, target }
    } else heads.current = []
    const headsMoved = JSON.stringify(heads.current) !== headsBefore
    // 22-Dec: the hidden cards - held at their own places (not drawn, never picked); the ones shown again (Back to
    // chain) are let go there (with motion they come out of the anchor first, see below)
    const hiddenBefore = view.current.hidden
    const hidden = new Set([...hiddenNext].filter((id) => next.has(id)))
    view.current.hidden = hidden
    for (const id of hidden) {
      const item = next.get(id) as Node3D
      const home = id === center ? { ...MIDDLE } : homes.current.get(id) ?? posOf(item)
      Object.assign(item, home, { fx: home.x, fy: home.y, fz: home.z, vx: 0, vy: 0, vz: 0 })
    }
    const backFrom = posOf(nodes.current.get(acrossAnchor.current ?? '') ?? next.get(anchorId ?? ''))
    const shownAgain = same ? [...hiddenBefore].filter((id) => next.has(id) && !hidden.has(id)) : []
    const moves: Move[] = []
    shownAgain.forEach((id, i) => {
      const item = next.get(id) as Node3D
      const home = id === center ? { ...MIDDLE } : homes.current.get(id) ?? posOf(item)
      Object.assign(item, home, { vx: 0, vy: 0, vz: 0 })
      if (id === center) Object.assign(item, { fx: home.x, fy: home.y, fz: home.z })
      else {
        delete item.fx
        delete item.fy
        delete item.fz
      }
      // a card shown again comes out of the anchor it went into (a new anchor only fades in at its place)
      moves.push({ item, from: id === anchorId ? { ...home } : { ...backFrom }, to: home,
        delay: (GATHER_LATE * i) / Math.max(1, shownAgain.length - 1), ms: SPREAD_MS, pin: id === center })
    })
    for (const { item, to, from, glide: over } of acrossPlaces) {
      if (from) moves.push({ item, from, to, delay: over ? 0 : delays.get(item.id) ?? 0, ms: SPREAD_MS, pin: false, glide: over })
      Object.assign(item, to, { vx: 0, vy: 0, vz: 0 })
      delete item.fx
      delete item.fy
      delete item.fz
    }
    if (center && next.has(center)) homes.current.set(center, { ...MIDDLE })
    for (const id of homes.current.keys()) if (!next.has(id)) homes.current.delete(id)
    // 22-Dec: a junction's own place too - the link force makes its lines as long as the places of their ends ask
    // (so a trunk or a band's line pulls no card off its place); it is held there, never in nodes.current
    for (const item of junctionsNext.values()) homes.current.set(item.id, { x: item.x as number, y: item.y as number, z: item.z as number })
    nodes.current = next
    byId.current = new Map(data.nodes.map((node) => [node.id, node]))
    const biggestEdge = Math.max(0, ...data.edges.filter((e) => MONEY_EDGES.has(e.type)).map((e) => Math.abs(e.amount ?? 0)))
    // a link with an amount is a thin line, a little wider for more; a document or "buys like" link the thinnest
    // (22-Dec: the connections - a thick trunk in its band's colour from the anchor to each band's junction, just
    // before its heading; 24-Dec: no line from there to the band's cards - they ran behind the cards of their row)
    const drawn: Link3D[] = [...junctionsNext.values()].filter((item) => !item.more).map((item) => ({ source: anchorId as string, target: item.id,
      edge: { id: `${item.id}|trunk`, source: anchorId as string, target: item.id, type: 'other' }, width: TRUNK_WIDTH,
      colour: item.colour, trunk: item.junction }))
    for (const edge of data.edges) {
      if (!next.has(edge.source) || !next.has(edge.target)) continue
      const width = MONEY_EDGES.has(edge.type) ? EDGE_MIN + edgeWidth(edge, biggestEdge) * EDGE : 0
      const other = anchorId && edge.id.startsWith(ACROSS_EDGE)
        ? (edge.source === anchorId ? edge.target : edge.target === anchorId ? edge.source : '') : ''
      if (other && bandOf.has(other)) continue
      drawn.push({ source: edge.source, target: edge.target, edge, width })
    }
    links.current = drawn
    if (view.current.hovered && (!next.has(view.current.hovered) || hidden.has(view.current.hovered))) view.current.hovered = null
    if (!same) {
      // the push between two balls: stronger for more nodes, reaching only a little past a disc (22-Dec: none from a
      // card hidden while the connections are shown, or a junction - read again each time the data is given)
      const charge = made.d3Force('charge') as unknown as
        { strength?: (value: (n: Node3D) => number) => unknown; distanceMax?: (value: number) => unknown } | undefined
      const push = -(30 + 2 * outer)
      charge?.strength?.((n) => (n.junction !== undefined || view.current.hidden.has(n.id) || view.current.chips.has(n.id) ? 0 : push))
      charge?.distanceMax?.(PUSH_REACH * disc * unit)
      stopGlide()
      firstSpots.current = new Map() // a new first picture, kept when this layout settles
      keepSpots.current = true
      // the camera of the first picture: a BOM graph's from a little above its layers, else straight in front
      layered.current = laid ? { camera: laid.camera, target: laid.target } : null
      captions.current = laid?.captions ?? []
      laidFor.current = { width: viewWidth, height: viewHeight }
      chosenView.current = null
      sizeDrawn.current = { width: viewWidth, height: viewHeight }
      stopSizing()
      putCamera(chainView(), MOVE_MS)
    } else {
      // the same middle node (Similar customers): the places kept stay; new nodes get theirs when the layout settles
      for (const id of firstSpots.current.keys()) if (!next.has(id)) firstSpots.current.delete(id)
      if ([...next.keys()].some((id) => !firstSpots.current.has(id) && !aside.has(id))) keepSpots.current = true
    }
    // 22-Dec: the cards across - their places are Fit's too; the camera eases over to show them (and back to the
    // first picture again when they are closed)
    for (const { item, to } of acrossPlaces) firstSpots.current.set(item.id, { ...to })
    if (acrossChanged) {
      const was = acrossDrawn.current
      acrossDrawn.current = acrossNow
      acrossSize.current = sizeNow
      acrossCamera.current = acrossView
      if (acrossView || (was && same)) {
        chosenView.current = null
        sizeDrawn.current = { width: viewWidth, height: viewHeight }
        stopSizing()
        // (another size of the drawing: at once for less motion, as the cards)
        if (acrossView) putCamera(acrossView, animate || !grows ? MOVE_MS : 0)
        else putCamera(chainView(), MOVE_MS) // (the drawing's size may be another one than before)
      }
    } else if (acrossView) acrossCamera.current = acrossView
    acrossAnchor.current = anchorId
    acrossIds.current = new Set(aside)
    // the junctions no longer drawn (or drawn anew): their dots freed
    for (const [id, group] of dots.current) {
      if (junctionsNext.get(id) === junctions.current.get(id) && junctionsNext.has(id)) continue
      for (const sprite of [...group.children] as Sprite[]) drop(group, sprite)
      dots.current.delete(id)
    }
    junctions.current = junctionsNext
    // with motion: the cards come out of the anchor - each one held small and unseen at its start until its move
    // begins (mark() and the junctions' dots give every picture of it, made now or later, its look of the moment)
    const spread = animate ? [...moves, ...junctionMoves] : []
    for (const move of spread) {
      Object.assign(move.item, move.from, { fx: move.from.x, fy: move.from.y, fz: move.from.z, vx: 0, vy: 0, vz: 0 })
      if (!move.glide) looks.current.set(move.item.id, { size: ACROSS_SMALL, opacity: 0 })
    }
    made.graphData({ nodes: [...next.values(), ...junctionsNext.values()], links: drawn })
    markAll()
    paintTiles() // (a tile kept: its number may be another one now)
    showPills()
    showCaptions(!same || acrossChanged || headsMoved) // (22-Dec: the bands' headings come and go with them)
    if (spread.length) {
      fadeWords('spread', 0, false)
      runMoves('spread', spread, acrossNow, (elapsed) => fadeWords('spread', elapsed, false), () => {})
    }
  }, [data, center, guided, across, picture, acrossWidth, acrossHeight, gathered, markAll, showPills, showCaptions, stopGlide, endMoves, runMoves, fadeWords, paintTiles, putCamera, chainView, stopSizing])

  // the panel or a search can select a node too: its ring moves (nothing is laid out again)
  useEffect(() => {
    view.current.selected = selected
    markAll()
    showPills() // the selected node's links are named
  }, [selected, markAll, showPills])

  // another theme: the scene's background, the links' colour and strength, and every disc, card, ring and pill
  // painted again in the new colours. The data is not given again: the layout does not run, the balls and the
  // first picture stay, the camera too.
  useEffect(() => {
    const made = graph.current
    if (!made || tint.current === colours) return
    tint.current = colours
    made.backgroundColor(colours.box).linkOpacity(colours.dark ? LINK_OPACITY_DARK : LINK_OPACITY)
      // given again: the lines are recoloured (a link to a card across keeps that card's colour)
      .linkColor((l) => linkColour(l as Link3D, colours.muted)).linkDirectionalArrowColor((l) => linkColour(l as Link3D, colours.muted))
    for (const [id, item] of marks.current) {
      dropMarks(item) // `mark` makes what is still needed again, in the new colours
      mark(id, item)
    }
    const holder = pillBox.current
    if (holder) for (const pill of pills.current.values()) drop(holder, pill)
    pills.current = new Map()
    showPills()
    showCaptions(true) // the layers' captions in the new colours
    paintTiles()
  }, [colours, mark, dropMarks, showPills, showCaptions, paintTiles])

  // full screen (the height) and Hide details (the width) resize the drawing
  useEffect(() => {
    view.current.height = drawHeight
    view.current.narrow = narrow
    const made = graph.current
    if (!made) return
    const size = { width: width || mount.current?.clientWidth || 800, height: drawHeight }
    made.width(size.width).height(size.height)
    followSize(size)
    markAll() // the cards, pills and captions keep their size on the screen
    showPills()
    showCaptions(false)
    paintTiles()
  }, [width, drawHeight, narrow, markAll, showPills, showCaptions, paintTiles, followSize])

  // 24-Dec: the button beside a card: placed now, and again on every frame the library draws (the camera turning,
  // zooming or refitting, a card dragged, the connections coming and going) - no loop of our own
  useEffect(() => {
    const scene = graph.current?.scene() as { onBeforeRender?: () => void } | undefined
    if (scene) scene.onBeforeRender = placeBeside
    placeBeside()
  })

  // Fit: back to the first picture, as 2D's Fit. Every ball with a kept place glides back to it in MOVE_MS
  // (held there on each frame, so the layout does not pull it elsewhere); at the end the middle node is pinned at
  // the centre again and the others are let go, standing still. The layout is not run again: nothing spreads out
  // afresh. Balls without a kept place (the layout has not settled yet) stay where they are. The camera moves
  // straight in front at the same time, as far away as the first picture asks (zoomToFit alone would keep the
  // angle the graph was turned to). Each ball's own place is its first one again (a ball dropped elsewhere since
  // forgets that place). Pressing it again starts the move again from where the balls are.
  const fit = () => {
    const made = graph.current
    if (!made) return
    stopGlide()
    if (moving.current.kind === 'gather') return // 22-Dec: the connections are coming or going: their picture follows
    endMoves('end')
    const all = [...nodes.current.values()].filter((item) => !view.current.hidden.has(item.id)) // (22-Dec: not the hidden)
    const spots = firstSpots.current
    const items = all.filter((item) => spots.has(item.id))
    for (const item of items) homes.current.set(item.id, { ...(spots.get(item.id) as Spot) })
    // the camera over the whole chain (in a drawing of the first picture's size: that picture's camera; 22-Dec: with the
    // connections shown, the camera over them)
    chosenView.current = null
    stopSizing()
    putCamera(acrossCamera.current ?? chainView(), MOVE_MS)
    if (!items.length) return // no first picture yet: only the camera
    relink.current()
    const from = new Map(items.map((item) => [item.id, { x: item.x ?? 0, y: item.y ?? 0, z: item.z ?? 0 }]))
    const engine = engineOf(made)
    let begin: number | null = null
    const step = (now: number) => {
      begin ??= now
      const done = Math.min(1, (now - begin) / MOVE_MS)
      const eased = 1 - (1 - done) ** 3 // fast at first, gently at the end
      for (const item of items) {
        const a = from.get(item.id)
        const b = spots.get(item.id)
        if (!a || !b) continue // 22-Dec: no longer drawn (the connections closed)
        const at = { x: a.x + (b.x - a.x) * eased, y: a.y + (b.y - a.y) * eased, z: a.z + (b.z - a.z) * eased }
        Object.assign(item, at, { fx: at.x, fy: at.y, fz: at.z, vx: 0, vy: 0, vz: 0 })
      }
      engine?.resetCountdown() // the library draws the balls and links where they are now
      if (done < 1) {
        glide.current.frame = requestAnimationFrame(step)
        return
      }
      for (const item of items) {
        if (item.id === view.current.center) Object.assign(item, MIDDLE, { fx: MIDDLE.x, fy: MIDDLE.y, fz: MIDDLE.z })
        else {
          delete item.fx
          delete item.fy
          delete item.fz
        }
      }
      glide.current = { frame: 0, items: [] }
    }
    glide.current = { frame: requestAnimationFrame(step), items }
  }

  // Zoom in / out: the camera moves ZOOM_STEP of its distance towards (or away from) the point the graph turns
  // around, in one short smooth move; the direction it looks from stays. Never closer than ZOOM_NEAR, never
  // further than ZOOM_FAR.
  const zoom = (closer: boolean) => {
    const made = graph.current
    if (!made) return
    const at = made.cameraPosition() as Spot
    const target = (made.controls() as { target?: Spot } | undefined)?.target
    const to = target ? { x: target.x, y: target.y, z: target.z } : { ...MIDDLE }
    const from = { x: at.x - to.x, y: at.y - to.y, z: at.z - to.z }
    const far = Math.hypot(from.x, from.y, from.z)
    if (!(far > 0)) return
    const next = Math.min(ZOOM_FAR, Math.max(ZOOM_NEAR, far * (closer ? 1 - ZOOM_STEP : 1 / (1 - ZOOM_STEP))))
    const by = next / far
    made.cameraPosition({ x: to.x + from.x * by, y: to.y + from.y * by, z: to.z + from.z * by }, to, ZOOM_MS)
  }

  const save = () => {
    const made = graph.current
    if (!made) return
    setSaving(true)
    setSaveError('')
    const types = present // 22-Dec: only the types drawn now (the connections shown: not the hidden chain's)
    const paper = pngPaper(colours) // white in the light theme, the dark card in the dark one
    new Promise<string>((resolve) => {
      // drawn once more at twice the size, read at once (the canvas keeps no copy of its last picture)
      const renderer = made.renderer()
      const ratio = renderer.getPixelRatio()
      renderer.setPixelRatio(2)
      renderer.render(made.scene(), made.camera())
      const shot = renderer.domElement.toDataURL('image/png')
      renderer.setPixelRatio(ratio)
      renderer.render(made.scene(), made.camera())
      resolve(shot)
    })
      .then((shot) => withLegend(shot, types, paper))
      .then((png) => downloadImage(png, pngName(title || 'knowledge_graph'), title, subtitle, paper))
      .catch(() => setSaveError('The PNG could not be made in this browser.'))
      .finally(() => setSaving(false))
  }

  // 22-Dec (owner): the legend names only the cards drawn now - while the connections are shown, the anchor and the
  // cards across (the hidden chain's types, e.g. Item, are left out)
  const shownNow = visibleNodes(data, across)
  // (the text for screen readers too: the cards and links drawn now, never the "+5 more" tiles)
  const told = shownNow === data.nodes ? data : { nodes: shownNow, edges: data.edges.filter((edge) => edge.id.startsWith(ACROSS_EDGE)) }
  const toldLabel = (shownNow === data.nodes ? null : data.nodes.find((node) => node.id === across?.anchor)?.label)
  const present = LOOK_ORDER.filter((look) => shownNow.some((node) => lookOf(node) === look))
  const centerLabel = data.nodes.find((node) => node.id === center)?.label ?? 'the search'
  const selectedLabel = data.nodes.find((node) => node.id === selected)?.label
  return (
    <Card className="px-4 pt-3 pb-3 max-[700px]:px-2.5">
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 text-[13.5px] font-semibold text-heading [overflow-wrap:anywhere]">{title}</div>
        <span className="ml-auto flex items-center gap-1.5 max-[700px]:ml-0">
          <Button type="button" variant="outline" size="sm" onClick={fit} title="Back to the starting view">
            <Maximize aria-hidden="true" />Fit
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={save} aria-busy={saving || undefined}
            className={cn(saving && 'pointer-events-none opacity-80')}>
            {saving ? <Spinner /> : <Download aria-hidden="true" />}Download PNG
          </Button>
        </span>
      </div>
      <div ref={box} className="graph3d relative w-full min-w-0 overflow-hidden rounded-lg border border-border bg-muted">
        <div role="img" aria-label={`${describeGraph(told, toldLabel ?? centerLabel)} Drawn in 3D.`}>
          <div className="flex min-h-7 flex-wrap items-center justify-center gap-x-3.5 gap-y-1 overflow-hidden px-2 py-1 text-[11px] text-muted-foreground max-[480px]:gap-x-2 max-[480px]:text-[10px]"
            aria-hidden="true">
            {present.map((look) => (
              <span key={look} className="inline-flex items-center gap-1.5">
                <LookDot look={look} />{LOOK_NAMES[look]}
              </span>
            ))}
          </div>
          <div ref={mount} className="graph3d-canvas w-full" style={{ height: drawHeight }} />
        </div>
        {/* over the drawing's top right corner (beside the picture, not inside it: a screen reader finds them) */}
        <div className="graph3d-zoom absolute right-2 flex flex-col gap-1" style={{ top: LEGEND + 8 }}>
          <Button type="button" variant="outline" size="icon-sm" onClick={() => zoom(true)} aria-label="Zoom in" title="Zoom in">
            <ZoomIn aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" onClick={() => zoom(false)} aria-label="Zoom out" title="Zoom out">
            <ZoomOut aria-hidden="true" />
          </Button>
          <Button type="button" variant="outline" size="icon-sm" onClick={fit} aria-label="Reset the view" title="Back to the starting view">
            <RotateCcw aria-hidden="true" />
          </Button>
        </div>
        {/* 24-Dec: the selected card's own button, beside it in the picture (placeBeside moves it with the card) */}
        {beside && (
          <div ref={besideBox} data-beside={beside.id} className="graph3d-beside absolute top-0 left-0 z-[1] flex" style={{ visibility: 'hidden' }}
            onClickCapture={() => { besideClick.current = Date.now() }}>
            {beside.content}
          </div>
        )}
      </div>
      {saveError && (
        <div className="mt-2 rounded-lg border border-destructive/20 bg-danger-soft px-3 py-2 text-[12.5px] text-destructive" role="alert">{saveError}</div>
      )}
      <div className="mt-2 text-xs leading-relaxed text-muted-foreground">
        {selectedLabel ? `Selected: ${selectedLabel}. ` : ''}
        {across?.ids.length ? `The connections of ${data.nodes.find((node) => node.id === across.anchor)?.label ?? 'the card'} stand around it, one line per band in its colour. ${across.groups?.some((group) => group.more) ? 'A dashed "+5 more" card adds the next ones of its band. ' : ''}${shownNow.some((node) => isCategoryCard(node.id)) ? 'A list card opens in its place. ' : ''}` : ''}
        Click a card for its details, double-click it to see its connections. Drag the space to turn the graph,
        right-drag to move it, scroll or pinch to zoom; Fit brings back the first picture.
      </div>
    </Card>
  )
}
