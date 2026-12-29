// 22-Dec: the Cost Estimator's 3D design view (owner: "show that STEP file as the design") - the part's triangles from
// /api/cost/mesh drawn with three.js. Loaded lazily by CostDesignView.tsx, so three.js is not in the Cost page's chunk.
// Mouse / touch: drag turns, the wheel or a pinch zooms, a right-drag or two fingers pan (three's OrbitControls; the
// arrow keys pan once the drawing has the focus). The parent's buttons call the handle: show('front' | 'top' | 'side' |
// 'iso'), reset(), snapshot() (a PNG of the current view on the card colour). Z is up, as in the STEP file: front is
// seen from -Y, top from +Z, side from +X, 3D from (1, -1, 1). Drawn only when something changes (no animation loop,
// never an auto-turn). Light and dark theme: the part, its thin edge outline and the PNG's paper follow the theme.
// Everything (renderer, geometry, materials, controls) is freed on close.
// 22-Dec (owner: "Front after Top looks the same, as if the button did nothing"):
//   - a view button / reset turns the camera smoothly (TURN_MS, ease in-out) from where it is to the new view, on the
//     sphere around the target: the angle round Z and the height angle are eased (never a roll or a flip, Z stays up,
//     also near the top), the distance and the target too. Frames are drawn only during the turn; another button or a
//     drag / wheel (OrbitControls 'start') stops it. Less motion asked for (prefers-reduced-motion): an instant jump.
//     snapshot() during a turn first finishes the turn, so the PNG is the view of the pressed button.
//   - a small X / Y / Z axis sign (SVG over the drawing, bottom-left; X red, Y green, Z blue) turns with the camera; it
//     is not in the PNG (only the canvas is saved).
//   - onFree() is called once the user has turned the model away from the named view (a zoom or pan keeps the name).
// 23-Dec: a whole pump (`pump` instead of `mesh`; pumpLayout.ts + pumpScene.ts) has a colour per part. A part can be
// picked - by the parent or by a click on it (a press that moved is a turn, never a pick) - then the others are see-through
// and an arrow with its name points at it, following every turn; the parts move apart and together (APART_MS, at once with
// less motion). The pump always fits its picture, also after the picture's size changed. A single part follows the theme.
// 28-Dec: metal that reflects soft light, colours that stay the parts' own (modelLook.ts). And three things the parent
// switches on (all off at first, all of them in the PNG too; without them the PNG is the canvas as before):
//   - `sizes` (modelSizes.ts): length, width and height with lines round the model put together, never while it is apart;
//   - `pump.numbers` (partNumbers.ts): a circle with its number for every part of a pump, a click picks the part;
//     with `pump.prices` its label is number and price (the picture then leaves room for the wider labels). Other prices
//     only change the labels: nothing is built again and the camera stays;
//   - `cut` (cutView.ts): the model cut open. The arrow, the numbers and a click then only see what is left of it.
//   - `pump.taken`: what the parent lays over the picture; the arrow's name, the sizes and the numbers keep off it. A
//     click on a label with a price is `pump.onPrice`.
// No WebGL: onError('off'). The graphics stopped while the model was shown and did not come back within LOST_MS:
// onError('stopped'); the parent then shows ModelFault (CostDesignView.tsx) with "Try again", which mounts a new viewer.
//   Who gives way: the arrow's name is placed first, the sizes keep off it, the numbers keep off both. While sizes or
//   numbers are on the model stands a little smaller, so they have room beside it.
import { type RefObject, useEffect, useRef } from 'react'
import {
  BufferAttribute, BufferGeometry, Color, EdgesGeometry, LineBasicMaterial,
  LineSegments, Mesh, MeshStandardMaterial, type Object3D, PerspectiveCamera, Quaternion, Scene, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { CostMesh } from '../costTypes'
import { wantsMotion } from './chartOption'
import type { CutState } from './cutState'
import { createCutView } from './cutView'
import { METAL, OUTLINE, freeSharedTable, lightModel, smoothNormals } from './modelLook'
import { type SizeLabel, type SizeLine, layoutSizes, paintSizes, sizeOverlay, sizesRoom } from './modelSizes'
import { type PartPrices, createPartNumbers, stageCorners } from './partNumbers'
import type { PumpLayout } from './pumpLayout'
import { type Aim, type Rect, boxDistance, buildPump } from './pumpScene'
import useThemeName from './useThemeName'

export type DesignView = 'front' | 'top' | 'side' | 'iso'

/** Why there is no picture: this browser cannot start 3D, or it stopped. */
export type ModelFaultKind = 'off' | 'stopped'
/** How long lost graphics may take to come back by themselves (the PC slept). */
export const LOST_MS = 1500

export interface MeshViewerHandle {
  show: (view: DesignView) => void
  reset: () => void
  snapshot: () => string | null
}

/** Where the camera looks from for each view (Z up). */
export const VIEW_DIRECTIONS: Record<DesignView, [number, number, number]> = {
  front: [0, -1, 0], top: [0, -0.0001, 1], side: [1, 0, 0], iso: [1, -1, 1],
}

const FOV = 35
const HEX = /^#[0-9a-f]{6}$/i
/** How long a view button's turn takes. */
export const TURN_MS = 500
/** The camera counts as turned away from a named view past this angle (a zoom or pan keeps the view's name). */
const FREE_COS = Math.cos((0.5 * Math.PI) / 180)

/** Ease in-out (cubic): slow start, slow end. */
export function easeInOut(t: number): number {
  const k = Math.min(Math.max(t, 0), 1)
  return k < 0.5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2
}

/** Where the camera stands round a target, Z up: distance, height angle from +Z (polar) and angle round Z. */
interface Orbit { target: Vector3; radius: number; polar: number; azimuth: number }

function orbitOf(position: Vector3, target: Vector3): Orbit {
  const offset = position.clone().sub(target)
  const radius = Math.max(offset.length(), 1e-9)
  return {
    target: target.clone(), radius,
    polar: Math.acos(Math.min(Math.max(offset.z / radius, -1), 1)),
    azimuth: Math.atan2(offset.y, offset.x),
  }
}

/** The camera's place a share k (0..1) of the way from one orbit to the other (the shorter way round Z). */
function orbitAt(from: Orbit, to: Orbit, k: number): { position: Vector3; target: Vector3 } {
  const round = ((to.azimuth - from.azimuth + 3 * Math.PI) % (2 * Math.PI)) - Math.PI
  const azimuth = from.azimuth + round * k
  const polar = from.polar + (to.polar - from.polar) * k
  const radius = from.radius * (to.radius / from.radius) ** k // even zoom steps
  const target = from.target.clone().lerp(to.target, k)
  const position = new Vector3(Math.sin(polar) * Math.cos(azimuth), Math.sin(polar) * Math.sin(azimuth), Math.cos(polar))
    .multiplyScalar(radius).add(target)
  return { position, target }
}

export type Axis = 'x' | 'y' | 'z'
export const AXES: Axis[] = ['x', 'y', 'z']
const AXIS_SIZE = 64
const AXIS_LENGTH = 19
const AXIS_LABEL = 27

/** The axis sign's colours (X red, Y green, Z blue), a little lighter on the dark theme. */
export function axisColours(dark: boolean): Record<Axis, string> {
  return dark ? { x: '#FF7A70', y: '#5FD47F', z: '#7AB2FF' } : { x: '#D93025', y: '#188038', z: '#1A73E8' }
}

/** Where each world axis points on the screen for a camera turned by `quaternion` (x right, y down; depth > 0 = towards
 *  the viewer), in the axis sign's own 64 px box. */
export function axisEnds(quaternion: Quaternion): Record<Axis, { x: number; y: number; lx: number; ly: number; depth: number }> {
  const inverse = quaternion.clone().invert()
  const centre = AXIS_SIZE / 2
  const ends = {} as Record<Axis, { x: number; y: number; lx: number; ly: number; depth: number }>
  AXES.forEach((axis, i) => {
    const v = new Vector3(i === 0 ? 1 : 0, i === 1 ? 1 : 0, i === 2 ? 1 : 0).applyQuaternion(inverse)
    ends[axis] = {
      x: centre + v.x * AXIS_LENGTH, y: centre - v.y * AXIS_LENGTH,
      lx: centre + v.x * AXIS_LABEL, ly: centre - v.y * AXIS_LABEL, depth: v.z,
    }
  })
  return ends
}

/** The theme's colours: the part, its edges and the PNG's paper (the app's variables when they are #rrggbb). */
export function designColours(dark: boolean): { part: string; edge: string; paper: string; trial: string } {
  const css = typeof window === 'undefined' ? null : getComputedStyle(document.documentElement)
  const token = (name: string, fallback: string) => {
    const value = css?.getPropertyValue(name).trim() ?? ''
    return HEX.test(value) ? value : fallback
  }
  return dark
    ? { part: '#8C9AB0', edge: token('--ink', '#E6EAF2'), paper: token('--surface', '#171D2B'), trial: token('--amber', '#F5C04A') }
    : { part: '#B4BFCC', edge: token('--head', '#32353A'), paper: token('--surface', '#FFFFFF'), trial: token('--amber', '#946200') }
}

/** How far the camera stands so the whole part fits (its bounding sphere in the view's narrower angle). */
export function fitDistance(size: [number, number, number], aspect: number): number {
  const radius = Math.max(Math.hypot(...size) / 2, 1)
  const half = (FOV / 2) * (Math.PI / 180)
  const narrow = aspect < 1 ? Math.atan(Math.tan(half) * aspect) : half
  return (radius / Math.sin(narrow)) * 1.08
}

/** A single part, centred on the origin, in the theme's colour. */
function buildPart(mesh: CostMesh) {
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(mesh.vertices), 3))
  const count = mesh.vertices.length / 3
  geometry.setIndex(new BufferAttribute(count < 65535 ? new Uint16Array(mesh.indices) : new Uint32Array(mesh.indices), 1))
  const [min, max] = [mesh.bbox.min, mesh.bbox.max]
  geometry.translate(-(min[0] + max[0]) / 2, -(min[1] + max[1]) / 2, -(min[2] + max[2]) / 2)
  smoothNormals(geometry)
  const surface = new MeshStandardMaterial(METAL)
  const edges = new EdgesGeometry(geometry, 28)
  const outline = new LineBasicMaterial({ transparent: true, opacity: OUTLINE, toneMapped: false })
  const body = new Mesh(geometry, surface)
  const lines = new LineSegments(edges, outline)
  return {
    objects: [body, lines] as Object3D[],
    pieces: [{ mesh: body, also: [lines] }],
    paint: (colours: { part: string; edge: string }) => {
      surface.color = new Color(colours.part)
      outline.color = new Color(colours.edge)
    },
    dispose: () => { for (const one of [geometry, edges, surface, outline]) one.dispose() },
  }
}

/** How long the parts take to move apart or together. */
export const APART_MS = 700
/** A press that moved less than this (pixels) is a click. */
export const CLICK_PX = 5

/** A whole pump to draw. `layout` and `colourOf` stay the same while the pump does (else it is built again). */
export interface PumpView {
  layout: PumpLayout
  colourOf: (part: number) => string
  /** The picked part's number and its words beside the arrow. */
  selected: number | null
  name: string
  apart: boolean
  /** A numbered circle for every part. */
  numbers: boolean
  /** What every part costs in one pump, shown with its number (also without `numbers`); null or left out: not shown. */
  prices?: PartPrices | null
  nameOf: (part: number) => string
  onPick: (part: number) => void
  /** A label with a price was clicked; left out: onPick. */
  onPrice?: (part: number) => void
  /** Places of the picture (pixels) the parent covers; the same list between renders while they stay. */
  taken?: Rect[]
}

interface Actions {
  select: (part: number | null) => void
  spread: (apart: boolean) => void
  /** The sizes or the numbers were switched on or off. */
  marks: () => void
  cut: () => void
  /** Other places of the picture are covered. */
  redraw: () => void
}
const NUMBERS_OFF = 48 // between the pump and the circles while the sizes stand there
const NUMBERS_ROOM = 34 // pixels kept free on every side for the circles
/** Pixels kept free for the labels with prices: beside the pump, or above and below it - where it stays larger. */
const PRICES_ROOM = [{ x: 150, y: 24 }, { x: 24, y: 84 }]
/** The picture never gets smaller than this for the labels. */
const LEAST = 0.55
/** What is switched on over the model. */
const marksOf = (sizes: SizeLabel[] | null, pump: PumpView | undefined) =>
  ({ sizes, numbers: !!pump?.numbers || !!pump?.prices, prices: pump?.prices ?? null })

export default function MeshViewer({ mesh, pump, label, handle, sizes = null, cut = null, onError, onFree }: {
  /** A single part ... */
  mesh?: CostMesh
  /** ... or a whole pump. */
  pump?: PumpView
  label: string
  handle: RefObject<MeshViewerHandle | null>
  /** The sizes to show (the same list between renders); null: none. */
  sizes?: SizeLabel[] | null
  cut?: CutState | null
  onError?: (fault: ModelFaultKind) => void
  /** The user turned the model away from the named view (it is a free view now). */
  onFree?: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const axesBox = useRef<SVGSVGElement>(null)
  const theme = useThemeName()
  const paint = useRef<((dark: boolean) => void) | null>(null)
  const errorRef = useRef(onError)
  const freeRef = useRef(onFree)
  const pumpRef = useRef(pump)
  const sizesRef = useRef(sizes)
  const cutRef = useRef(cut)
  const actions = useRef<Actions | null>(null)
  const sizesBox = useRef<SVGSVGElement>(null)
  const numbersBox = useRef<HTMLDivElement>(null)
  const callout = useRef<HTMLDivElement>(null)
  const leader = useRef<SVGSVGElement>(null)
  useEffect(() => {
    errorRef.current = onError
    freeRef.current = onFree
    pumpRef.current = pump
    sizesRef.current = sizes
    cutRef.current = cut
  })
  const layout = pump?.layout
  const colourOf = pump?.colourOf

  useEffect(() => {
    const element = box.current
    if (!element || !(mesh || (layout && colourOf))) return
    let renderer: WebGLRenderer
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: true, stencil: true, preserveDrawingBuffer: false })
    } catch {
      errorRef.current?.('off')
      return
    }
    const width = () => element.clientWidth || 640
    const height = () => element.clientHeight || 380
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(width(), height())
    const canvas = renderer.domElement
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', `3D model of ${label} - drag to turn, scroll to zoom${layout ? ', click a part to select it' : ''}`)
    canvas.tabIndex = 0
    canvas.style.display = 'block'
    canvas.style.outline = 'none'
    element.appendChild(canvas)

    const whole = layout && colourOf ? buildPump(layout, colourOf) : null
    const single = mesh && !whole ? buildPart(mesh) : null
    const scene = new Scene()
    scene.add(...(whole ? [whole.root] : single?.objects ?? []))
    const cutting = createCutView(renderer, scene, whole?.pieces ?? single?.pieces ?? [])
    whole?.cutBy(cutting)
    const overlay = sizeOverlay(sizesBox.current)
    const numbers = whole && numbersBox.current ? createPartNumbers({
      host: numbersBox.current, canvas, layout: layout!, colourOf: colourOf!,
      nameOf: (part) => pumpRef.current?.nameOf(part) ?? '', onPick: (part) => pumpRef.current?.onPick(part),
      onPrice: (part) => (pumpRef.current?.onPrice ?? pumpRef.current?.onPick)?.(part),
    }) : null

    const camera = new PerspectiveCamera(FOV, width() / height(), 1, 10)
    camera.up.set(0, 0, 1) // before the controls are made: they keep this "up"
    const light = lightModel(renderer, scene, camera)

    const controls = new OrbitControls(camera, canvas)
    controls.enableDamping = false
    controls.autoRotate = false
    controls.screenSpacePanning = true
    controls.listenToKeyEvents?.(canvas)

    // the axis sign: its lines and letters, moved at every drawing
    const axisParts = AXES.map((axis) => ({
      axis,
      line: axesBox.current?.querySelector<SVGLineElement>(`[data-axis="${axis}"]`) ?? null,
      text: axesBox.current?.querySelector<SVGTextElement>(`[data-axis-label="${axis}"]`) ?? null,
    }))
    const drawAxes = () => {
      const ends = axisEnds(camera.quaternion)
      for (const { axis, line, text } of axisParts) {
        const end = ends[axis]
        const away = end.depth < -0.2 ? '0.55' : '1' // pointing away from the viewer: a little fainter
        line?.setAttribute('x2', end.x.toFixed(2))
        line?.setAttribute('y2', end.y.toFixed(2))
        line?.setAttribute('opacity', away)
        text?.setAttribute('x', end.lx.toFixed(2))
        text?.setAttribute('y', end.ly.toFixed(2))
        text?.setAttribute('opacity', away)
      }
    }
    // the picked part's arrow and name (HTML over the drawing), moved at every drawing. The name's side (right of the
    // pump, or above it) and the point it shows are chosen when something is picked or a move ends, not while turning.
    let aim: Aim | null = null
    let aside: number | null = null // the name's left edge right of a tall pump; null: above the pump
    let above = 0 // the name's top then
    let room = { w: 0, h: 0, width: 0, height: 0 } // the name's and the picture's size, read then too (not at every drawing)
    let nameAt: Rect | null = null // where the name is now
    /** Off what the parent covers: above it. */
    const uncovered = (name: { x: number; y: number; w: number; h: number }) => {
      for (const r of pumpRef.current?.taken ?? []) {
        if (name.x < r.right + 6 && name.x + name.w > r.left - 6 && name.y < r.bottom + 6 && name.y + name.h > r.top - 6) name.y = Math.max(8, r.top - name.h - 8)
      }
      return name
    }
    const calloutPlace = (at: { x: number; y: number }) => {
      const { w, h } = room
      const between = (v: number, low: number, high: number) => Math.max(low, Math.min(v, high))
      const top = above
      const [left, right] = top >= 56 ? [8, 8] : [104, 146] // between the view's name and the parts button
      if (aside != null) return uncovered({ x: aside, y: between(at.y - h / 2 - 46, 62, room.height - h - 12), w, h })
      const x = between(at.x - w / 2, left, room.width - w - right)
      return uncovered({ x, y: at.y > top + h + 22 ? top : Math.min(at.y + 56, room.height - h - 8), w, h })
    }
    const drawCallout = () => {
      if (!whole || !callout.current || !leader.current) return
      const shown = aim != null
      callout.current.style.visibility = shown ? 'visible' : 'hidden'
      leader.current.style.visibility = shown ? 'visible' : 'hidden'
      nameAt = null
      if (!aim) return
      const at = whole.whereIs(aim, camera, room.width, room.height)
      const { x, y, w, h } = calloutPlace(at)
      nameAt = { left: x, top: y, right: x + w, bottom: y + h }
      callout.current.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`
      const from = { x: Math.max(x + Math.min(8, w / 2), Math.min(at.x, x + w - Math.min(8, w / 2))), y: Math.max(y, Math.min(at.y, y + h)) }
      if (from.y > y && from.y < y + h) from.x = at.x < x ? x : x + w
      const long = Math.hypot(at.x - from.x, at.y - from.y) || 1
      const [ux, uy] = [(at.x - from.x) / long, (at.y - from.y) / long]
      const neck = Math.max(long - 9, 0)
      for (const one of leader.current.querySelectorAll('line')) {
        one.setAttribute('x1', from.x.toFixed(1))
        one.setAttribute('y1', from.y.toFixed(1))
        one.setAttribute('x2', (from.x + ux * neck).toFixed(1))
        one.setAttribute('y2', (from.y + uy * neck).toFixed(1))
      }
      const tip = [[0, 0], [-11, 5], [-11, -5]].map(([k, side]) => `${(at.x + ux * k - uy * side).toFixed(1)},${(at.y + uy * k + ux * side).toFixed(1)}`)
      leader.current.querySelector('polygon')?.setAttribute('points', tip.join(' '))
    }
    const point = () => {
      if (!whole) return
      scene.updateMatrixWorld()
      const covers = whole.covers(camera, width(), height())
      room = { w: callout.current?.offsetWidth ?? 0, h: callout.current?.offsetHeight ?? 0, width: width(), height: height() }
      const { w, h } = room
      const tall = covers.bottom - covers.top > covers.right - covers.left
      aside = tall && width() - covers.right > w + 48 ? covers.right + 28 : null
      above = Math.max(width() < 560 ? 58 : 12, covers.top - h - 30)
      const middle = (covers.top + covers.bottom) / 2
      aim = whole.aim(camera, width(), height(), aside == null ? { x: (covers.left + covers.right) / 2, y: 0 } : { x: aside, y: middle })
    }
    // the sizes and the numbers, over the drawing
    let picture = { width: width(), height: height() } // from the last change of size
    let marks = marksOf(sizesRef.current, pumpRef.current) // what the camera left room for
    let sized: SizeLine[] | null = null
    const drawMarks = () => {
      const corners = stageCorners(picture.width, picture.height)
      const keepOut = whole ? corners : [corners[0], corners[2]] // a single part has no parts button
      keepOut.push(...(pumpRef.current?.taken ?? []))
      if (nameAt) keepOut.push(nameAt)
      sized = marks.sizes && !whole?.share ? layoutSizes({ labels: marks.sizes, size: layout?.size ?? mesh!.bbox.size, camera, ...picture, keepOut }) : null
      overlay.update(sized)
      if (!numbers || !whole) return
      for (const { label: { x, y, w, h } } of sized ?? []) keepOut.push({ left: x - w / 2, top: y - h / 2, right: x + w / 2, bottom: y + h / 2 })
      const plane = cutting.plane()
      numbers.update(camera, {
        ...picture, share: whole.share, picked: pumpRef.current?.selected ?? null, shown: marks.numbers, prices: marks.prices, keepOut,
        cut: plane && [plane.normal.x, plane.normal.y, plane.normal.z, plane.constant], off: sized ? NUMBERS_OFF : undefined,
      })
    }
    const render = () => {
      renderer.render(scene, camera)
      drawAxes()
      drawCallout()
      drawMarks()
    }

    let named: DesignView | null = 'iso' // the view the camera is in (null: turned freely by the user)
    let ours = false // true while this code moves the controls (their 'change' is then not the user's)
    let turn: { frame: number; view: DesignView } | null = null
    let apart = !!pumpRef.current?.apart // where the parts are, or are moving to
    let moving: { frame: number; camera: { from: Orbit; to: Orbit } | null; finish: () => void } | null = null // the parts on their way
    const stopTurn = () => {
      if (moving) moving.camera = null // the parts go on; the camera is the user's or the button's
      if (turn && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(turn.frame)
      turn = null
    }
    const distanceFrom = (from: Vector3) => {
      const size = layout ? (apart ? layout.apartSize : layout.size) : mesh!.bbox.size
      const bare = layout ? boxDistance(size, from, FOV, camera.aspect) : fitDistance(size, camera.aspect)
      const withSizes = !!marks.sizes && !(layout && apart)
      if (!withSizes && !marks.numbers) return bare
      const inner = sizesRoom(FOV, picture.width, picture.height, marks.numbers ? (withSizes ? NUMBERS_ROOM : NUMBERS_ROOM - 16) : 0)
      const plain = Math.max(bare, boxDistance(size, from, inner.fov, inner.aspect))
      if (!marks.prices) return plain
      const more = withSizes ? NUMBERS_OFF - 16 : 0 // the labels stand outside the sizes
      const priced = PRICES_ROOM.map(({ x, y }) => {
        const [w, h] = [Math.max(picture.width - 2 * (x + more), picture.width * LEAST), Math.max(picture.height - 2 * (y + more), picture.height * LEAST)]
        const fov = (Math.atan(Math.tan((FOV * Math.PI) / 360) * (h / picture.height)) * 360) / Math.PI
        return boxDistance(size, from, fov, w / h)
      })
      return Math.max(plain, Math.min(...priced))
    }
    const fit = (from: Vector3) => {
      const distance = distanceFrom(from)
      camera.near = distance / 100
      camera.far = distance * 20
      camera.zoom = 1
      camera.updateProjectionMatrix()
      controls.minDistance = distance * 0.15
      controls.maxDistance = distance * 8
      return distance
    }
    const endOf = (view: DesignView, distance: number) => new Vector3(...VIEW_DIRECTIONS[view]).normalize().multiplyScalar(distance)
    const place = (view: DesignView) => {
      stopTurn()
      const distance = fit(endOf(view, 1))
      camera.position.copy(endOf(view, distance))
      controls.target.set(0, 0, 0)
      camera.lookAt(0, 0, 0)
      ours = true
      controls.update()
      ours = false
      scene.updateMatrixWorld()
      if (aim) point()
      render()
    }
    const goTo = (view: DesignView) => {
      stopTurn()
      named = view
      if (!wantsMotion() || typeof requestAnimationFrame !== 'function') { place(view); return }
      const target = new Vector3(controls.target.x, controls.target.y, controls.target.z)
      const from = orbitOf(camera.position, target)
      const distance = fit(endOf(view, 1))
      const to = orbitOf(endOf(view, distance), new Vector3(0, 0, 0))
      const near = Math.abs(from.radius - to.radius) < to.radius * 1e-3 && from.target.length() < to.radius * 1e-3
        && camera.position.clone().sub(target).normalize().dot(new Vector3(...VIEW_DIRECTIONS[view]).normalize()) > 0.99999
      if (near) { place(view); return } // there already
      let started: number | null = null
      const step = (time: number) => {
        if (!turn) return
        started ??= time - 16 // the first frame already moves
        const share = (time - started) / TURN_MS
        if (share >= 1) { turn = null; place(view); return } // ends exactly on the view
        const at = orbitAt(from, to, easeInOut(share))
        camera.position.copy(at.position)
        controls.target.set(at.target.x, at.target.y, at.target.z)
        camera.lookAt(at.target)
        render()
        turn.frame = requestAnimationFrame(step)
      }
      turn = { frame: requestAnimationFrame(step), view }
    }
    /** The model needs another distance than `before`: the camera goes along its line, the user's own zoom is kept. */
    const refit = (before: number) => {
      const side = camera.position.clone().sub(new Vector3(controls.target.x, controls.target.y, controls.target.z))
      const now = distanceFrom(side)
      if (moving?.camera) moving.camera = { ...moving.camera, to: { ...moving.camera.to, radius: now } }
      camera.position.sub(side).add(side.multiplyScalar(now / before))
      ours = true
      controls.update()
      ours = false
      if (aim) { scene.updateMatrixWorld(); point() }
    }
    // the parts move apart or together; the camera keeps its side and moves back or closer, so all of the pump is seen
    const aimed = () => { if (pumpRef.current?.selected != null) point() }
    const spread = (next: boolean) => {
      if (!whole || next === apart) return
      if (turn) place(turn.view)
      if (moving) cancelAnimationFrame(moving.frame)
      const start = whole.share
      apart = next
      const target = new Vector3(controls.target.x, controls.target.y, controls.target.z)
      const from = orbitOf(camera.position, target)
      const side = camera.position.clone().sub(target)
      const to = { ...from, target: new Vector3(0, 0, 0), radius: fit(side) }
      const put = (at: { position: Vector3; target: Vector3 }) => {
        camera.position.copy(at.position)
        controls.target.set(at.target.x, at.target.y, at.target.z)
        camera.lookAt(at.target)
      }
      const end = () => {
        const last = moving
        moving = null
        whole.spread(next ? 1 : 0)
        cutting.refresh()
        if (!last || last.camera) {
          put(orbitAt(from, to, 1))
          ours = true
          controls.update()
          ours = false
        }
        aimed()
        render()
      }
      if (!wantsMotion() || typeof requestAnimationFrame !== 'function') { end(); return }
      let started: number | null = null
      const step = (time: number) => {
        if (!moving) return
        started ??= time - 16
        const share = (time - started) / APART_MS
        if (share >= 1) { end(); return }
        const k = easeInOut(share)
        whole.spread(start + ((next ? 1 : 0) - start) * k)
        cutting.refresh()
        if (moving.camera) put(orbitAt(moving.camera.from, moving.camera.to, k))
        render()
        moving.frame = requestAnimationFrame(step)
      }
      moving = { frame: requestAnimationFrame(step), camera: { from, to }, finish: end }
    }
    const select = (part: number | null) => {
      if (!whole) return
      whole.select(part)
      cutting.refresh()
      aim = null
      if (part != null) point()
      render()
    }
    const mark = () => {
      const next = marksOf(sizesRef.current, pumpRef.current)
      if (next.sizes === marks.sizes && next.numbers === marks.numbers && next.prices === marks.prices) return
      if (next.sizes === marks.sizes && next.numbers === marks.numbers && next.prices && marks.prices) { // only other prices
        marks = next
        render()
        return
      }
      if (turn) place(turn.view)
      const before = distanceFrom(camera.position.clone().sub(new Vector3(controls.target.x, controls.target.y, controls.target.z)))
      marks = next
      refit(before)
      render()
    }
    let cutNow: CutState | null = null
    const cutOpen = () => {
      const next = cutRef.current
      if (next === cutNow || (!next?.on && !cutNow?.on)) return
      cutNow = next
      cutting.set(next ?? { on: false, direction: 'front', position: 50, flip: false })
      aimed()
      render()
    }
    // a click on the pump: pressed and let go at (nearly) the same place, with one finger or the main button
    let press: { id: number; x: number; y: number } | null = null
    const down = (event: PointerEvent) => {
      press = event.isPrimary !== false && event.button === 0 && !press ? { id: event.pointerId, x: event.clientX, y: event.clientY } : null
    }
    const move = (event: PointerEvent) => {
      if (press?.id === event.pointerId && Math.hypot(event.clientX - press.x, event.clientY - press.y) >= CLICK_PX) press = null
    }
    const up = (event: PointerEvent) => {
      move(event)
      const clicked = press?.id === event.pointerId
      press = null
      if (!clicked || !whole) return
      const box = canvas.getBoundingClientRect()
      scene.updateMatrixWorld()
      const part = whole.partAt(camera, ((event.clientX - box.left) / width()) * 2 - 1, 1 - ((event.clientY - box.top) / height()) * 2)
      if (part != null) pumpRef.current?.onPick(part)
    }
    const drop = () => { press = null }
    if (whole) {
      canvas.addEventListener('pointerdown', down)
      canvas.addEventListener('pointermove', move)
      canvas.addEventListener('pointerup', up)
      canvas.addEventListener('pointercancel', drop)
      whole.spread(apart ? 1 : 0)
      whole.select(pumpRef.current?.selected ?? null)
    }
    actions.current = { select, spread, marks: mark, cut: cutOpen, redraw: render }
    // the user moved the view (a drag, the wheel, a pinch, the keys): a turn stops where it is; away from the named
    // view -> a free view
    const userMoved = () => {
      stopTurn()
      if (named == null) return
      const looking = camera.position.clone().sub(new Vector3(controls.target.x, controls.target.y, controls.target.z)).normalize()
      if (looking.dot(new Vector3(...VIEW_DIRECTIONS[named]).normalize()) < FREE_COS) {
        named = null
        freeRef.current?.()
      }
    }
    const changed = () => {
      render()
      if (!ours) userMoved()
    }
    let dark = false
    paint.current = (isDark: boolean) => {
      dark = isDark
      const colours = designColours(isDark)
      whole?.paint(colours.edge)
      single?.paint(colours)
      cutting.refresh()
      render()
    }
    /** The canvas, with the sizes and numbers that are shown painted on it (in the same tick as it was drawn). */
    const withMarks = (): HTMLCanvasElement => {
      if (!sized?.length && !marks.numbers) return canvas
      const paper = document.createElement('canvas')
      paper.width = canvas.width
      paper.height = canvas.height
      const ctx = paper.getContext('2d')
      if (!ctx) return canvas
      const colours = designColours(dark)
      ctx.drawImage(canvas, 0, 0)
      const ratio = canvas.width / picture.width
      if (marks.numbers) numbers?.paint(ctx, ratio, colours)
      paintSizes(ctx, sized, { line: colours.edge, paper: colours.paper }, ratio)
      return paper
    }
    // the graphics were reset (the PC slept): three brings back the model, the reflections are made again
    let lost: ReturnType<typeof setTimeout> | null = null
    const notLost = () => {
      if (lost != null) clearTimeout(lost)
      lost = null
    }
    const restored = () => { notLost(); light.restore(); render() }
    const stopped = () => { lost ??= setTimeout(() => errorRef.current?.('stopped'), LOST_MS) }
    canvas.addEventListener('webglcontextlost', stopped)
    canvas.addEventListener('webglcontextrestored', restored)
    controls.addEventListener('change', changed)
    controls.addEventListener('start', userMoved)
    handle.current = {
      show: goTo,
      reset: () => goTo('iso'),
      snapshot: () => {
        if (moving) { cancelAnimationFrame(moving.frame); moving.finish() } // the parts too
        if (turn) place(turn.view) // a turn is finished first: the PNG is the pressed button's view
        scene.background = new Color(designColours(dark).paper) // a PNG on paper, not see-through
        render()
        numbers?.settle()
        let url: string | null = null
        try {
          url = withMarks().toDataURL('image/png')
        } catch {
          url = null
        }
        scene.background = null
        render()
        return url
      },
    }
    paint.current(document.documentElement.getAttribute('data-theme') === 'dark')
    place('iso')
    cutOpen()
    aimed()
    drawCallout()

    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      const before = distanceFrom(camera.position.clone().sub(new Vector3(controls.target.x, controls.target.y, controls.target.z)))
      picture = { width: width(), height: height() }
      camera.aspect = width() / height()
      camera.updateProjectionMatrix()
      renderer.setSize(width(), height())
      refit(before) // the model fits the new picture as it did the old one
      render()
    })
    resize?.observe(element)
    return () => {
      stopTurn()
      if (moving) cancelAnimationFrame(moving.frame)
      moving = null
      actions.current = null
      canvas.removeEventListener('pointerdown', down)
      canvas.removeEventListener('pointermove', move)
      canvas.removeEventListener('pointerup', up)
      canvas.removeEventListener('pointercancel', drop)
      resize?.disconnect()
      handle.current = null
      paint.current = null
      notLost()
      canvas.removeEventListener('webglcontextlost', stopped)
      canvas.removeEventListener('webglcontextrestored', restored)
      controls.removeEventListener('change', changed)
      controls.removeEventListener('start', userMoved)
      // the controls take their key listener off the page the canvas is in; React has taken the canvas out by now, and the
      // listener would keep this whole viewer in the memory: back in for a moment (it is removed for good below)
      if (!canvas.isConnected) document.body.appendChild(canvas)
      controls.dispose()
      numbers?.dispose()
      overlay.dispose()
      cutting.dispose()
      freeSharedTable(renderer, (whole?.pieces ?? single?.pieces ?? []).flatMap(({ mesh: one }) => one.material))
      whole?.dispose()
      single?.dispose()
      light.dispose()
      renderer.dispose()
      renderer.forceContextLoss?.()
      canvas.remove()
    }
  }, [mesh, layout, colourOf, label, handle])

  const selected = pump?.selected ?? null
  const apart = !!pump?.apart
  useEffect(() => { actions.current?.select(selected) }, [selected])
  useEffect(() => { actions.current?.spread(apart) }, [apart])
  useEffect(() => { actions.current?.marks() }, [sizes, pump?.numbers, pump?.prices])
  useEffect(() => { actions.current?.cut() }, [cut])
  useEffect(() => { actions.current?.redraw() }, [pump?.taken])

  useEffect(() => {
    paint.current?.(theme === 'dark')
  }, [theme])

  const colours = axisColours(theme === 'dark')
  const centre = AXIS_SIZE / 2
  return (
    <div className="relative size-full">
      <div ref={box} className="size-full touch-none" data-mesh-viewer="" />
      <svg ref={axesBox} aria-hidden="true" data-design-axes="" width={AXIS_SIZE} height={AXIS_SIZE}
        viewBox={`0 0 ${AXIS_SIZE} ${AXIS_SIZE}`} className="pointer-events-none absolute bottom-1.5 left-1.5 select-none">
        {AXES.map((axis) => (
          <g key={axis}>
            <line data-axis={axis} x1={centre} y1={centre} x2={centre} y2={centre} stroke={colours[axis]} strokeWidth={2.25}
              strokeLinecap="round" />
            <text data-axis-label={axis} x={centre} y={centre} fill={colours[axis]} fontSize={11} fontWeight={700}
              textAnchor="middle" dominantBaseline="central">{axis.toUpperCase()}</text>
          </g>
        ))}
        <circle cx={centre} cy={centre} r={2} className="fill-muted-foreground" />
      </svg>
      {pump && (
        <>
          <svg ref={leader} aria-hidden="true" data-part-leader="" style={{ visibility: 'hidden' }}
            className="pointer-events-none absolute inset-0 size-full overflow-hidden">
            <line className="stroke-card" strokeWidth={4.5} strokeLinecap="round" />
            <line className="stroke-heading" strokeWidth={1.75} strokeLinecap="round" />
            <polygon className="fill-heading stroke-card" strokeWidth={1.25} strokeLinejoin="round" />
          </svg>
          <div ref={callout} aria-hidden="true" data-part-callout={selected ?? ''} style={{ visibility: 'hidden' }}
            className="pointer-events-none absolute top-0 left-0 max-w-[min(240px,70%)] truncate rounded-md border border-border bg-card px-2.5 py-1.5 text-[12.5px] leading-tight font-semibold text-heading shadow-sm">
            {pump.name}
          </div>
          <div ref={numbersBox} className="pointer-events-none absolute inset-0 overflow-hidden" />
        </>
      )}
      {/* over the numbers: their lines do not run through a size */}
      <svg ref={sizesBox} aria-hidden="true" data-model-sizes=""
        className="pointer-events-none absolute inset-0 size-full overflow-hidden select-none" />
    </div>
  )
}
