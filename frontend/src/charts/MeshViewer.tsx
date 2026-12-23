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
// 23-Dec: a whole pump has a colour per part (runs: one per body); a single part follows the theme.
import { type RefObject, useEffect, useRef } from 'react'
import {
  AmbientLight, BufferAttribute, BufferGeometry, Color, DirectionalLight, DoubleSide, EdgesGeometry, LineBasicMaterial,
  LineSegments, Mesh, MeshStandardMaterial, PerspectiveCamera, Quaternion, Scene, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import type { CostMesh } from '../costTypes'
import { wantsMotion } from './chartOption'
import useThemeName from './useThemeName'

export type DesignView = 'front' | 'top' | 'side' | 'iso'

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
export function designColours(dark: boolean): { part: string; edge: string; paper: string } {
  const css = typeof window === 'undefined' ? null : getComputedStyle(document.documentElement)
  const token = (name: string, fallback: string) => {
    const value = css?.getPropertyValue(name).trim() ?? ''
    return HEX.test(value) ? value : fallback
  }
  return dark
    ? { part: '#8C9AB0', edge: token('--ink', '#E6EAF2'), paper: token('--surface', '#171D2B') }
    : { part: '#B4BFCC', edge: token('--head', '#32353A'), paper: token('--surface', '#FFFFFF') }
}

/** How far the camera stands so the whole part fits (its bounding sphere in the view's narrower angle). */
export function fitDistance(size: [number, number, number], aspect: number): number {
  const radius = Math.max(Math.hypot(...size) / 2, 1)
  const half = (FOV / 2) * (Math.PI / 180)
  const narrow = aspect < 1 ? Math.atan(Math.tan(half) * aspect) : half
  return (radius / Math.sin(narrow)) * 1.08
}

/** A run of the mesh's indices in one colour (a body of a pump). */
export interface ColourRun { start: number; count: number; colour: string }

export default function MeshViewer({ mesh, label, handle, onError, onFree, runs }: {
  mesh: CostMesh
  /** The colour of each body; must be the same array while the mesh is (else the model is built again). */
  runs?: ColourRun[]
  label: string
  handle: RefObject<MeshViewerHandle | null>
  onError?: (reason: string) => void
  /** The user turned the model away from the named view (it is a free view now). */
  onFree?: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const axesBox = useRef<SVGSVGElement>(null)
  const theme = useThemeName()
  const paint = useRef<((dark: boolean) => void) | null>(null)
  const errorRef = useRef(onError)
  const freeRef = useRef(onFree)
  useEffect(() => { errorRef.current = onError; freeRef.current = onFree })

  useEffect(() => {
    const element = box.current
    if (!element) return
    let renderer: WebGLRenderer
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: false })
    } catch {
      errorRef.current?.('this browser cannot draw 3D models')
      return
    }
    const width = () => element.clientWidth || 640
    const height = () => element.clientHeight || 380
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(width(), height())
    const canvas = renderer.domElement
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', `3D model of ${label} - drag to turn, scroll to zoom`)
    canvas.tabIndex = 0
    canvas.style.display = 'block'
    canvas.style.outline = 'none'
    element.appendChild(canvas)

    // the part, centred on the origin
    const geometry = new BufferGeometry()
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(mesh.vertices), 3))
    const count = mesh.vertices.length / 3
    geometry.setIndex(new BufferAttribute(count < 65535 ? new Uint16Array(mesh.indices) : new Uint32Array(mesh.indices), 1))
    const [min, max] = [mesh.bbox.min, mesh.bbox.max]
    geometry.translate(-(min[0] + max[0]) / 2, -(min[1] + max[1]) / 2, -(min[2] + max[2]) / 2)
    geometry.computeVertexNormals()
    const shine = {
      metalness: 0.35, roughness: 0.5, side: DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
    }
    const surface = new MeshStandardMaterial(shine)
    const colourList = [...new Set(runs?.map((run) => run.colour) ?? [])]
    const surfaces = colourList.map((colour) => new MeshStandardMaterial({ ...shine, metalness: 0, roughness: 0.7, color: new Color(colour) }))
    for (const run of runs ?? []) geometry.addGroup(run.start, run.count, colourList.indexOf(run.colour))
    const edges = new EdgesGeometry(geometry, 28)
    const outline = new LineBasicMaterial({ transparent: true, opacity: 0.45 })
    const scene = new Scene()
    scene.add(new Mesh(geometry, surfaces.length ? surfaces : surface), new LineSegments(edges, outline))

    const camera = new PerspectiveCamera(FOV, width() / height(), 1, 10)
    camera.up.set(0, 0, 1) // before the controls are made: they keep this "up"
    scene.add(camera, new AmbientLight(0xffffff, 0.75))
    const key = new DirectionalLight(0xffffff, 1.6) // follows the camera: the side turned to the viewer is lit
    key.position.set(0.6, 0.8, 1)
    camera.add(key)
    const fill = new DirectionalLight(0xffffff, 0.35)
    fill.position.set(-1, 1, -0.6)
    scene.add(fill)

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
    const render = () => {
      renderer.render(scene, camera)
      drawAxes()
    }

    let named: DesignView | null = 'iso' // the view the camera is in (null: turned freely by the user)
    let ours = false // true while this code moves the controls (their 'change' is then not the user's)
    let turn: { frame: number; view: DesignView } | null = null
    const stopTurn = () => {
      if (turn && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(turn.frame)
      turn = null
    }
    const fit = () => {
      const distance = fitDistance(mesh.bbox.size, camera.aspect)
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
      const distance = fit()
      camera.position.copy(endOf(view, distance))
      controls.target.set(0, 0, 0)
      camera.lookAt(0, 0, 0)
      ours = true
      controls.update()
      ours = false
      render()
    }
    const goTo = (view: DesignView) => {
      stopTurn()
      named = view
      if (!wantsMotion() || typeof requestAnimationFrame !== 'function') { place(view); return }
      const target = new Vector3(controls.target.x, controls.target.y, controls.target.z)
      const from = orbitOf(camera.position, target)
      const distance = fit()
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
      surface.color = new Color(colours.part)
      outline.color = new Color(colours.edge)
      render()
    }
    controls.addEventListener('change', changed)
    controls.addEventListener('start', userMoved)
    handle.current = {
      show: goTo,
      reset: () => goTo('iso'),
      snapshot: () => {
        if (turn) place(turn.view) // a turn is finished first: the PNG is the pressed button's view
        scene.background = new Color(designColours(dark).paper) // a PNG on paper, not see-through
        render()
        let url: string | null = null
        try {
          url = canvas.toDataURL('image/png')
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

    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      camera.aspect = width() / height()
      camera.updateProjectionMatrix()
      renderer.setSize(width(), height())
      render()
    })
    resize?.observe(element)
    return () => {
      stopTurn()
      resize?.disconnect()
      handle.current = null
      paint.current = null
      controls.removeEventListener('change', changed)
      controls.removeEventListener('start', userMoved)
      controls.dispose()
      geometry.dispose()
      edges.dispose()
      surface.dispose()
      for (const one of surfaces) one.dispose()
      outline.dispose()
      renderer.dispose()
      renderer.forceContextLoss?.()
      canvas.remove()
    }
  }, [mesh, label, handle, runs])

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
    </div>
  )
}
