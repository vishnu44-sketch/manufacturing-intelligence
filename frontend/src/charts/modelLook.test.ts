// 28-Dec: the 3D model's look (modelLook.ts): shading without seams, and plain lights where no reflections can be made.
import { BufferAttribute, BufferGeometry, MeshStandardMaterial, NeutralToneMapping, PerspectiveCamera, Scene, Texture, type WebGLRenderer } from 'three'
import { describe, expect, it, vi } from 'vitest'
import { freeSharedTable, lightModel, smoothNormals } from './modelLook'

/** Strips of 1 mm along Y through the points [x, z]; every strip list is one face with its own corners. */
function strips(faces: [number, number][][]) {
  const vertices: number[] = []
  const indices: number[] = []
  for (const line of faces) {
    const first = vertices.length / 3
    for (const [x, z] of line) vertices.push(x, 0, z, x, 1, z)
    for (let i = 0; i < line.length - 1; i += 1) {
      const a = first + 2 * i
      indices.push(a, a + 1, a + 2, a + 1, a + 3, a + 2)
    }
  }
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(vertices), 3))
  geometry.setIndex(indices)
  smoothNormals(geometry)
  const normal = geometry.getAttribute('normal')
  return { geometry, at: (i: number) => [normal.getX(i), normal.getY(i), normal.getZ(i)] }
}
const arc = (from: number, to: number, steps = 6): [number, number][] => Array.from({ length: steps + 1 }, (_, i) => {
  const a = ((from + ((to - from) * i) / steps) * Math.PI) / 180
  return [Number((10 * Math.cos(a)).toFixed(2)), Number((10 * Math.sin(a)).toFixed(2))]
})
const angle = (a: number[], b: number[]) => (Math.acos(Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2])) * 180) / Math.PI

describe('smoothNormals', () => {
  it('leaves no seam between two halves of a cylinder', () => {
    const { at } = strips([arc(0, 90), arc(90, 180)]) // 14 corners each; they meet at (0, 10)
    expect(angle(at(12), at(14))).toBeLessThan(0.1)
    expect(angle(at(12), [0, 0, 1])).toBeLessThan(0.5) // straight out of the cylinder
  })

  it('keeps a flat face evenly lit where a rounding runs into it', () => {
    const { at } = strips([arc(0, 90), [[0, 10], [-20, 10]]])
    for (const i of [12, 14, 15, 16, 17]) expect(angle(at(i), [0, 0, 1])).toBeLessThan(0.1) // 12: the rounding's last corner
    expect(angle(at(8), [0, 0, 1])).toBeGreaterThan(20)
  })

  it('keeps a sharp edge sharp, and the corners and triangles as they were', () => {
    const { geometry, at } = strips([[[-20, 0], [0, 0]], [[0, 0], [0, -20]]])
    expect(angle(at(2), at(4))).toBeCloseTo(90, 1)
    expect(geometry.getAttribute('position').count).toBe(8)
    expect(geometry.getIndex()!.count).toBe(12)
  })
})

it('uses plain lights when the browser cannot make the reflections', () => {
  const scene = new Scene()
  const camera = new PerspectiveCamera()
  const renderer = {} as WebGLRenderer
  const light = lightModel(renderer, scene, camera)
  expect(scene.environment).toBeNull()
  expect(scene.children.some((one) => (one as { isAmbientLight?: boolean }).isAmbientLight && one.visible)).toBe(true)
  expect(renderer.toneMapping).toBe(NeutralToneMapping)
  expect(() => light.dispose()).not.toThrow()
})

it('a closed viewer lets go of the table three shares between its renderers', () => {
  const [used, unused] = [new MeshStandardMaterial(), new MeshStandardMaterial()]
  const table = new Texture()
  const freed = vi.fn()
  table.addEventListener('dispose', freed)
  const renderer = { properties: { get: (one: unknown) => (one === used ? { uniforms: { dfgLUT: { value: table } } } : {}) } }
  freeSharedTable(renderer as unknown as WebGLRenderer, [unused, used, used])
  expect(freed).toHaveBeenCalledTimes(1)
  expect(() => freeSharedTable({} as WebGLRenderer, [used])).not.toThrow()
})
