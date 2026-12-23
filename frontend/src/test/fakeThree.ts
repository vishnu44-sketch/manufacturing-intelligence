// A stand-in for three's WebGLRenderer and OrbitControls in the tests (jsdom has no WebGL): the rest of three (scene,
// geometry, materials, EdgesGeometry ...) is the real one. Every renderer / controls made is kept, with what was done
// to it (render, dispose, the camera's place at each render). A test can make the next renderer fail (no WebGL).
// Use it with
//   vi.mock('three', async (importOriginal) => ({ ...(await importOriginal<typeof import('three')>()),
//     WebGLRenderer: (await import('../test/fakeThree')).FakeWebGLRenderer }))
//   vi.mock('three/examples/jsm/controls/OrbitControls.js', () => import('../test/fakeThree'))
import { vi } from 'vitest'

type Point = { x: number; y: number; z: number }

export const renderers: FakeWebGLRenderer[] = []
export const controlsMade: OrbitControls[] = []
export const noWebGL = { next: false }

export function resetThree(): void {
  renderers.length = 0
  controlsMade.length = 0
  noWebGL.next = false
}

export class FakeWebGLRenderer {
  domElement: HTMLCanvasElement
  disposed = false
  cameraAt: Point[] = [] // where the camera was at each render
  backgrounds: unknown[] = [] // the scene's background at each render (a PNG is drawn on paper)
  setPixelRatio = vi.fn()
  setSize = vi.fn()
  forceContextLoss = vi.fn()
  dispose = vi.fn(() => { this.disposed = true })
  render = vi.fn((scene: { background: unknown }, camera: { position: Point }) => {
    this.cameraAt.push({ x: camera.position.x, y: camera.position.y, z: camera.position.z })
    this.backgrounds.push(scene.background)
  })

  constructor() {
    if (noWebGL.next) {
      noWebGL.next = false
      throw new Error('Error creating WebGL context.')
    }
    this.domElement = document.createElement('canvas')
    this.domElement.toDataURL = () => 'data:image/png;base64,RkFLRQ=='
    renderers.push(this)
  }
}

export class OrbitControls {
  object: unknown
  domElement: HTMLElement
  target = { x: 0, y: 0, z: 0, set(x: number, y: number, z: number) { Object.assign(this, { x, y, z }); return this } }
  enableDamping = true
  autoRotate = false
  screenSpacePanning = false
  minDistance = 0
  maxDistance = Infinity
  disposed = false
  listeners: Record<string, Array<() => void>> = {}
  update = vi.fn()
  listenToKeyEvents = vi.fn()
  dispose = vi.fn(() => { this.disposed = true })

  constructor(object: unknown, domElement: HTMLElement) {
    this.object = object
    this.domElement = domElement
    controlsMade.push(this)
  }

  addEventListener(name: string, listener: () => void) {
    ;(this.listeners[name] ??= []).push(listener)
  }

  removeEventListener(name: string, listener: () => void) {
    this.listeners[name] = (this.listeners[name] ?? []).filter((l) => l !== listener)
  }

  /** The user turned the view with the mouse (the library sends 'change'). */
  turn() {
    this.fire('change')
  }

  /** A whole drag as the library sends it: 'start', the camera moved (move), 'change', 'end'. */
  drag(move: (camera: { position: { x: number; y: number; z: number } }) => void) {
    this.fire('start')
    move(this.object as { position: { x: number; y: number; z: number } })
    this.fire('change')
    this.fire('end')
  }

  fire(name: string) {
    for (const listener of [...(this.listeners[name] ?? [])]) listener()
  }
}
