// 28-Dec (owner: "that line is not good"): the lines of the Knowledge graph's connections in 3D (Graph3D), as acrossLayout.ts
// bends them, in the plane of the cards. Each is one flat band drawn as wide as asked on the screen whichever way the graph is
// turned (its corners are moved apart in the shader), with smooth edges and its colour going from light to the card's own; a
// small dot (a sprite) at its card. The cards always face the viewer: as the graph is turned, the end of a line goes along with the
// side of its card. No loop of their own: `frame` runs before every picture the library draws and moves what is
// growing or getting stronger. Never picked by the mouse (they are not the library's), never in the way of a card (no depth).
import {
  BufferAttribute, BufferGeometry, CanvasTexture, Color, DoubleSide, Group, Mesh, type PerspectiveCamera, type Scene, ShaderMaterial, Sprite, SpriteMaterial,
  SRGBColorSpace, Vector2, Vector3, type WebGLRenderer,
} from 'three'
import type { Colours } from './chartOption'
import { DOT_PX, FAINT, GROW_MS, LINE_LEAST, LINE_MOST, LINE_PX, STRONG, TURN_MS, easeOut, lineColours } from './connectionLook'

export interface Line3D {
  id: string // its card's
  colour: string
  points: { x: number; y: number; z: number }[]
  card: number // the x of its card's middle
  delay: number // ms after the others (it grows as its card comes out)
}

interface Drawn {
  colour: string
  half: number // from the card's middle to where the line ends (x)
  points: Vector3[]
  before: Vector3[] | null // moving over: where it was
  band: Mesh<BufferGeometry, ShaderMaterial>
  dot: Sprite | null
  begin: number // ms: when it grows (or moves over)
  grown: number // 0 to 1
  wide: number // now, as a share of LINE_PX
  strength: number
}

const VERTEX = `
#define STEP 0.01
attribute vec3 dir;
attribute vec2 side;
uniform vec2 uSize;
uniform float uWide;
uniform vec3 uShift;
varying float vAway;
varying float vAlong;
vec4 at(vec3 place, float along) {
  return projectionMatrix * modelViewMatrix * vec4(place + uShift * smoothstep(0.3, 1.0, along), 1.0);
}
void main() {
  vec4 here = at(position - dir * 0.5, side.y - STEP);
  vec4 next = at(position + dir * 0.5, side.y + STEP);
  vec2 way = (next.xy / next.w - here.xy / here.w) * uSize;
  way = length(way) > 1e-5 ? normalize(way) : vec2(1.0, 0.0);
  vAway = side.x * (uWide * 0.5 + 1.0);
  vAlong = side.y;
  vec4 middle = at(position, side.y);
  middle.xy += vec2(-way.y, way.x) * vAway * 2.0 / uSize * middle.w;
  gl_Position = middle;
}`
const FRAGMENT = `
uniform vec3 uFrom;
uniform vec3 uTo;
uniform float uWide;
uniform float uGrown;
uniform float uStrength;
varying float vAway;
varying float vAlong;
void main() {
  if (vAlong > uGrown) discard;
  float edge = clamp(uWide * 0.5 + 0.5 - abs(vAway), 0.0, 1.0);
  gl_FragColor = vec4(mix(uFrom, uTo, smoothstep(0.0, 0.9, vAlong)), edge * uStrength);
  #include <colorspace_fragment>
}`

/** A small round dot with a thin rim in the card's background, as a picture; null where the browser has no canvas. */
function dotPicture(colour: string, rim: string): CanvasTexture | null {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  for (const [radius, fill] of [[31, rim], [24, colour]] as const) {
    ctx.fillStyle = fill
    ctx.beginPath()
    ctx.arc(32, 32, radius, 0, Math.PI * 2)
    ctx.fill()
  }
  const texture = new CanvasTexture(canvas)
  texture.colorSpace = SRGBColorSpace
  return texture
}

const vector = ({ x, y, z }: { x: number; y: number; z: number }) => new Vector3(x, y, z)

export default class ConnectionLines {
  readonly drawn = new Map<string, Drawn>()
  readonly bands = new Group() // after the library's links, under the cards
  readonly dots = new Group() // over the cards' borders
  private shown = false
  private marked: string | null = null
  private last = 0 // when the last picture was drawn
  private leaving = 0 // ms: since when they go back into the middle card (0: they do not)
  private readonly size = new Vector2(1, 1)
  private readonly eye = new Vector3()
  private readonly right = new Vector3(1, 0, 0) // the viewer's right

  constructor(private readonly scene: Scene) {
    this.bands.renderOrder = 15
    this.dots.renderOrder = 22
  }

  /** The lines to draw now. fresh: another view, none of the old ones stays; motion: new ones grow, the others move over.
   *  unit: the graph's units per px of the first picture. */
  set(lines: Line3D[], how: { fresh: boolean; motion: boolean; unit: number; colours: Colours }) {
    const wanted = new Set(lines.map((one) => one.id))
    for (const id of [...this.drawn.keys()]) if (how.fresh || !wanted.has(id)) this.drop(id)
    this.leaving = 0
    // (in the scene only while there are lines)
    if (lines.length && !this.shown) for (const group of [this.bands, this.dots]) this.scene.add(group)
    if (!lines.length && this.shown) for (const group of [this.bands, this.dots]) this.scene.remove(group)
    this.shown = lines.length > 0
    const now = performance.now()
    for (const line of lines) {
      const points = line.points.map(vector)
      const old = this.drawn.get(line.id)
      if (old && old.colour === line.colour) {
        if (old.points.length === points.length && old.points.every((p, i) => p.distanceToSquared(points[i]) < 1e-6)) continue
        old.before = how.motion ? this.now(old, now) : null
        old.points = points
        old.half = points[points.length - 1].x - line.card
        old.begin = now
        old.grown = 1
        this.shape(old, now)
        continue
      }
      if (old) this.drop(line.id)
      const material = new ShaderMaterial({
        vertexShader: VERTEX, fragmentShader: FRAGMENT, transparent: true, depthTest: false, depthWrite: false, side: DoubleSide,
        uniforms: { uSize: { value: new Vector2(1, 1) }, uWide: { value: LINE_PX }, uGrown: { value: 0 }, uShift: { value: new Vector3() }, uStrength: { value: 1 },
          uFrom: { value: new Color() }, uTo: { value: new Color() } },
      })
      const band = new Mesh(new BufferGeometry(), material)
      band.frustumCulled = false
      const dot = new Sprite(new SpriteMaterial({ transparent: true, depthTest: false, depthWrite: false }))
      const made: Drawn = { colour: line.colour, half: points[points.length - 1].x - line.card, points, before: null, band, dot, begin: now + (how.motion ? line.delay : 0),
        grown: how.motion ? 0 : 1, wide: 1, strength: 1 }
      this.drawn.set(line.id, made)
      this.bands.add(band)
      this.dots.add(dot)
      dot.userData.px = DOT_PX * how.unit
      this.paint(made, how.colours)
      this.shape(made, now)
      this.show(made)
    }
  }

  /** The line of this card stronger, the others lighter; null: all as usual. */
  mark(id: string | null, motion: boolean) {
    this.marked = id && this.drawn.has(id) ? id : null
    if (!motion) for (const [key, one] of this.drawn) this.turn(key, one, 1)
  }

  /** Another theme: the same lines in its colours. */
  recolour(colours: Colours) {
    for (const one of this.drawn.values()) this.paint(one, colours)
  }

  /** The cards go into the middle one: the lines go first. undo: they stay after all. */
  leave(undo = false) {
    this.leaving = undo ? 0 : performance.now()
  }

  /** All of them grown, at their places. */
  finish() {
    for (const one of this.drawn.values()) {
      one.grown = 1
      if (one.before) {
        one.before = null
        this.shape(one, 0)
      }
      this.show(one)
    }
  }

  /** Before each picture: a step of what grows, moves over or gets stronger, and the widths on this screen. */
  frame(now: number, renderer?: WebGLRenderer, camera?: PerspectiveCamera, unit = 1) {
    const passed = this.last ? Math.min(100, now - this.last) : 0
    this.last = now
    let height = 0
    let ratio = 1
    if (renderer?.getDrawingBufferSize) {
      renderer.getDrawingBufferSize(this.size)
      ratio = renderer.getPixelRatio()
      height = this.size.y / ratio
    }
    if (camera?.matrixWorld) this.right.setFromMatrixColumn(camera.matrixWorld, 0)
    // (seen from the side the end goes behind its card, then comes out on its other side)
    const turned = Math.max(-1, Math.min(1, this.right.x * 4))
    for (const [id, one] of this.drawn) {
      if (one.before) this.shape(one, now)
      else if (one.grown < 1) one.grown = easeOut((now - one.begin) / GROW_MS)
      this.turn(id, one, passed / TURN_MS)
      this.show(one)
      const shift: Vector3 = one.band.material.uniforms.uShift.value.copy(this.right).multiplyScalar(one.half * turned)
      shift.x -= one.half
      one.dot?.position.copy(this.now(one, now)[one.points.length - 1]).add(shift)
      if (!height || !camera) continue
      const depth = this.eye.copy(one.points[0]).applyMatrix4(camera.matrixWorldInverse).z * -1
      const zoom = (unit * height) / (2 * Math.tan((camera.fov * Math.PI) / 360) * Math.max(1e-3, depth))
      const { uniforms } = one.band.material
      uniforms.uWide.value = Math.min(LINE_MOST, Math.max(LINE_LEAST, LINE_PX * zoom)) * one.wide * ratio
      uniforms.uSize.value.copy(this.size)
      one.band.material.uniformsNeedUpdate = true
    }
  }

  dispose() {
    for (const id of [...this.drawn.keys()]) this.drop(id)
    this.scene.remove(this.bands)
    this.scene.remove(this.dots)
  }

  private drop(id: string) {
    const one = this.drawn.get(id)
    if (!one) return
    this.bands.remove(one.band)
    one.band.geometry.dispose()
    one.band.material.dispose()
    if (one.dot) {
      this.dots.remove(one.dot)
      one.dot.material.map?.dispose()
      one.dot.material.dispose()
    }
    this.drawn.delete(id)
  }

  /** Where a line is now. */
  private now(one: Drawn, now: number): Vector3[] {
    const { before, points } = one
    if (!before) return points
    const share = easeOut((now - one.begin) / GROW_MS)
    return points.map((p, i) => before[i].clone().lerp(p, share))
  }

  /** The band of a line where it is now, its dot at its end. */
  private shape(one: Drawn, now: number) {
    const points = this.now(one, now)
    if (now - one.begin >= GROW_MS) one.before = null
    const n = points.length
    const { geometry } = one.band
    if (geometry.getAttribute('position')?.count !== n * 2) {
      const side = new Float32Array(n * 4)
      const index: number[] = []
      for (let i = 0; i < n; i += 1) {
        side.set([-1, i / (n - 1), 1, i / (n - 1)], i * 4)
        if (i) index.push(i * 2 - 2, i * 2 - 1, i * 2, i * 2, i * 2 - 1, i * 2 + 1)
      }
      geometry.setAttribute('position', new BufferAttribute(new Float32Array(n * 6), 3))
      geometry.setAttribute('dir', new BufferAttribute(new Float32Array(n * 6), 3))
      geometry.setAttribute('side', new BufferAttribute(side, 2))
      geometry.setIndex(index)
    }
    const [place, dir] = [geometry.getAttribute('position'), geometry.getAttribute('dir')]
    points.forEach((p, i) => {
      const [a, b] = [points[Math.max(0, i - 1)], points[Math.min(n - 1, i + 1)]]
      for (const k of [i * 2, i * 2 + 1]) {
        place.setXYZ(k, p.x, p.y, p.z)
        dir.setXYZ(k, b.x - a.x, b.y - a.y, b.z - a.z)
      }
    })
    place.needsUpdate = dir.needsUpdate = true
    one.dot?.position.copy(points[n - 1])
  }

  private paint(one: Drawn, colours: Colours) {
    const { from, to } = lineColours(one.colour, colours)
    one.band.material.uniforms.uFrom.value.set(from)
    one.band.material.uniforms.uTo.value.set(to)
    if (!one.dot) return
    one.dot.material.map?.dispose()
    one.dot.material.map = dotPicture(to, colours.surface)
    one.dot.material.needsUpdate = true
  }

  /** `share` of the way to how strong this line is wanted. */
  private turn(id: string, one: Drawn, share: number) {
    const [wide, strength] = this.marked === null ? [1, 1] : this.marked === id ? [STRONG, 1] : [1, FAINT]
    const by = Math.min(1, share)
    one.wide += (wide - one.wide) * by
    one.strength += (strength - one.strength) * by
    if (Math.abs(wide - one.wide) < 0.01) one.wide = wide
    if (Math.abs(strength - one.strength) < 0.01) one.strength = strength
    one.band.renderOrder = this.marked === id ? 1 : 0
  }

  private show(one: Drawn) {
    const left = this.leaving ? 1 - easeOut((performance.now() - this.leaving) / (GROW_MS / 2)) : 1
    const { uniforms } = one.band.material
    uniforms.uGrown.value = one.grown * left
    uniforms.uStrength.value = one.strength
    if (!one.dot) return
    const dot = Math.max(0, (one.grown * left - 0.8) / 0.2)
    one.dot.visible = dot > 0
    const px = one.dot.userData.px * dot * (1 + (one.wide - 1) * 0.4)
    one.dot.scale.set(px || 1e-6, px || 1e-6, 1)
    one.dot.material.opacity = one.strength
  }
}
