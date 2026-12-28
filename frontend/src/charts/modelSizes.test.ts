// The sizes on the 3D model: the texts, the places of the lines for a real three.js camera, and both ways they are drawn.
import { PerspectiveCamera, Vector3 } from 'three'
import { describe, expect, it, vi } from 'vitest'
import type { Size3, ViewDims } from '../components/costDims'
import { type SizeAxis, type SizeLine, layoutSizes, paintSizes, roundAlong, sizeLabels, sizeOverlay, sizeShapes, sizesInWords, sizesRoom } from './modelSizes'
import { boxDistance } from './pumpScene'

const [W, H, FOV] = [640, 420, 35]
const FRONT: Size3 = [0, -1, 0]
const TOP: Size3 = [0, -0.0001, 1]
const SIDE: Size3 = [1, 0, 0]
const ISO: Size3 = [1, -1, 1]

/** A camera as MeshViewer places it, with room for the sizes. */
function cameraAt(size: Size3, from: Size3, closer = 1, width = W, height = H) {
  const camera = new PerspectiveCamera(FOV, width / height, 0.01, 1e6)
  camera.up.set(0, 0, 1)
  const room = sizesRoom(FOV, width, height)
  const way = new Vector3(...from).normalize()
  camera.position.copy(way.clone().multiplyScalar(boxDistance(size, way, room.fov, room.aspect) * closer))
  camera.lookAt(0, 0, 0)
  camera.updateMatrixWorld()
  camera.updateProjectionMatrix()
  return camera
}
const lay = (size: Size3, from: Size3, more: { closer?: number; round?: SizeAxis; width?: number; height?: number } = {}) => {
  const { closer, round, width = W, height = H } = more
  return layoutSizes({ labels: sizeLabels(size, { round })!, size, camera: cameraAt(size, from, closer, width, height), width, height })
}
const axes = (lines: SizeLine[]) => lines.map((l) => l.axis).sort()
const corners = (size: Size3, camera: PerspectiveCamera, width = W, height = H) => Array.from({ length: 8 }, (_, i) => {
  const at = new Vector3(...([0, 1, 2].map((k) => (i & (1 << k) ? 0.5 : -0.5) * size[k]) as Size3)).project(camera)
  return { x: ((at.x + 1) / 2) * width, y: ((1 - at.y) / 2) * height }
})
const inPicture = ({ label: { x, y, w, h } }: SizeLine, width = W, height = H) =>
  x - w / 2 >= 0 && x + w / 2 <= width && y - h / 2 >= 0 && y + h / 2 <= height
const SHAPES: Size3[] = [[245, 120, 90], [100, 100, 100], [1245.5, 310, 420], [300, 320, 1480], [200, 200, 6], [900, 20, 20]]
const TURNS: Size3[] = Array.from({ length: 72 }, (_, i) => {
  const [round, up] = [(i * 25 * Math.PI) / 180, ((i % 9) - 4) * 0.33]
  return [Math.cos(round) * Math.cos(up), Math.sin(round) * Math.cos(up), Math.sin(up)]
})

describe('sizeLabels', () => {
  it('writes the known sizes as the 2D drawing does', () => {
    expect(sizeLabels([1245.52, 120, 89.96], { known: [1245.5, 120, 90] })?.map((l) => l.text)).toEqual(['1,245.5 mm', '120 mm', '90 mm'])
    expect(sizeLabels([245.4, 120, 90], { places: 0 })?.map((l) => l.text)).toEqual(['245 mm', '120 mm', '90 mm'])
  })
  it('shows nothing that is not certain', () => {
    expect(sizeLabels([245, 120, 90], { boxInMm: false })).toBeNull()
    expect(sizeLabels([245, 120, 90], { known: [120, 245, 90] })).toBeNull() // not this model's size
    expect(sizeLabels([245, 120, 0])).toBeNull()
    expect(sizeLabels([9.6, 4.7, 3.5], { known: [245, 120, 90], boxInMm: false })).toHaveLength(3)
  })
  it('gives a diameter only when told that the part is round, and both sizes agree', () => {
    expect(sizeLabels([200, 56, 56])?.some((l) => l.round)).toBe(false)
    expect(sizeLabels([200, 56, 56], { round: 0 })?.map((l) => l.text)).toEqual(['200 mm', 'Ø 56 mm', 'Ø 56 mm'])
    expect(sizeLabels([200, 56, 50], { round: 0 })?.some((l) => l.round)).toBe(false)
  })
  it('takes the round axis from the 2D drawing', () => {
    const dim = (round: boolean) => ({ text: '', mm: 1, round })
    const view = (across: boolean, up: boolean | null) => ({ across: dim(across), up: up == null ? null : dim(up) }) as ViewDims
    expect(roundAlong({ front: view(false, true), side: view(true, null) })).toBe(0)
    expect(roundAlong({ top: view(true, null) })).toBe(2)
    expect(roundAlong({ front: view(false, true) })).toBeNull()
  })
  it('says the sizes in words', () => {
    expect(sizesInWords(sizeLabels([245, 120, 90])!)).toBe('Length 245 mm, width 120 mm, height 90 mm')
    expect(sizesInWords(sizeLabels([200, 56, 56], { round: 0 })!)).toBe('Length 200 mm, diameter 56 mm')
  })
})

describe('layoutSizes', () => {
  it('leaves out the axis seen end-on', () => {
    for (const size of SHAPES) {
      expect(axes(lay(size, FRONT))).toEqual([0, 2])
      expect(axes(lay(size, TOP))).toEqual([0, 1])
      expect(axes(lay(size, SIDE))).toEqual([1, 2])
      expect(axes(lay(size, ISO))).toEqual([0, 1, 2])
    }
  })
  it('puts the length below and the height at the right in the front view', () => {
    const lines = lay([245, 120, 90], FRONT)
    const [length, height] = [lines.find((l) => l.axis === 0)!, lines.find((l) => l.axis === 2)!]
    expect(length.from.y).toBeCloseTo(length.to.y, 3)
    expect(length.from.y).toBeGreaterThan(H / 2)
    expect(height.from.x).toBeCloseTo(height.to.x, 3)
    expect(height.from.x).toBeGreaterThan(W / 2)
  })
  it('keeps lines off the model, labels in the picture and apart from each other in every turn', () => {
    for (const size of SHAPES) {
      for (const from of TURNS) {
        const at = corners(size, cameraAt(size, from))
        const lines = lay(size, from)
        expect(lines.length).toBeGreaterThanOrEqual(1)
        for (const line of lines) {
          expect(inPicture(line)).toBe(true)
          const long = Math.hypot(line.to.x - line.from.x, line.to.y - line.from.y)
          const sides = at.map((c) => ((c.x - line.from.x) * (line.to.y - line.from.y) - (c.y - line.from.y) * (line.to.x - line.from.x)) / long)
          // the whole box is on one side of the line, some way off
          expect(Math.min(...sides) > 15 || Math.max(...sides) < -15).toBe(true)
        }
        lines.forEach((a, i) => lines.slice(i + 1).forEach((b) => {
          const [p, q] = [a.label, b.label]
          expect(Math.abs(p.x - q.x) >= (p.w + q.w) / 2 || Math.abs(p.y - q.y) >= (p.h + q.h) / 2).toBe(true)
        }))
      }
    }
  })
  it('fits a phone too', () => {
    const lines = lay([245, 120, 90], ISO, { width: 320, height: 300 })
    expect(axes(lines)).toEqual([0, 1, 2])
    expect(lines.every((l) => inPicture(l, 320, 300))).toBe(true)
  })
  it('gives a diameter once', () => {
    expect(lay([200, 56, 56], ISO, { round: 0 }).map((l) => l.text).sort()).toEqual(['200 mm', 'Ø 56 mm'])
    expect(lay([200, 56, 56], SIDE, { round: 0 }).map((l) => l.text)).toEqual(['Ø 56 mm'])
    expect(axes(lay([200, 56, 56], FRONT, { round: 0 }))).toEqual([0, 2])
  })
  it('puts the arrows outside a size too short for them', () => {
    const lines = lay([200, 200, 6], FRONT)
    expect(lines.find((l) => l.axis === 2)?.outside).toBe(true)
    expect(lines.find((l) => l.axis === 0)?.outside).toBe(false)
  })
  it('keeps a label off what stands over the picture when it can', () => {
    const size: Size3 = [245, 120, 90]
    const input = { labels: sizeLabels(size)!, size, camera: cameraAt(size, FRONT), width: W, height: H }
    const free = layoutSizes(input).find((l) => l.axis === 0)!
    const moved = layoutSizes({ ...input, keepOut: [{ left: 0, top: H / 2, right: W, bottom: H }] }).find((l) => l.axis === 0)!
    expect(free.label.y).toBeGreaterThan(H / 2)
    expect(moved.label.y).toBeLessThan(H / 2)
  })
  it('draws nothing out of the picture or from inside the model', () => {
    expect(lay([245, 120, 90], FRONT, { closer: 0.5 })).toEqual([])
    expect(lay([245, 120, 90], ISO, { closer: 0.1 })).toEqual([])
    const size: Size3 = [245, 120, 90]
    expect(layoutSizes({ labels: sizeLabels(size)!, size, camera: cameraAt(size, ISO), width: 0, height: 0 })).toEqual([])
  })
  it('follows a model that is not in the middle', () => {
    const size: Size3 = [245, 120, 90]
    const camera = cameraAt(size, FRONT)
    camera.position.x += 500
    camera.updateMatrixWorld()
    const [moved, plain] = [layoutSizes({ labels: sizeLabels(size)!, size, centre: [500, 0, 0], camera, width: W, height: H }), lay(size, FRONT)]
    expect(moved.map((l) => Math.round(l.label.x))).toEqual(plain.map((l) => Math.round(l.label.x)))
  })
})

describe('drawing', () => {
  const lines = lay([245, 120, 90], ISO)

  it('has two arrowheads with their tips on the ends', () => {
    const { strokes, heads } = sizeShapes(lines[0])
    expect(strokes).toHaveLength(3)
    expect(heads.map((h) => h.slice(0, 2))).toEqual([[lines[0].from.x, lines[0].from.y], [lines[0].to.x, lines[0].to.y]])
  })
  it('fills the svg, hides what is not shown and clears up', () => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    const overlay = sizeOverlay(svg)
    const texts = () => [...svg.querySelectorAll('text')].filter((t) => t.parentElement?.getAttribute('visibility') === 'visible').map((t) => t.textContent)
    expect(texts()).toEqual([])
    overlay.update(lines)
    expect(texts().sort()).toEqual(['120 mm', '245 mm', '90 mm'])
    const nodes = svg.querySelectorAll('*').length
    overlay.update(lay([245, 120, 90], FRONT))
    expect(texts().sort()).toEqual(['245 mm', '90 mm'])
    expect(svg.querySelectorAll('*').length).toBe(nodes) // the same nodes are moved
    overlay.update(null)
    expect(texts()).toEqual([])
    overlay.dispose()
    expect(svg.childNodes).toHaveLength(0)
    expect(() => sizeOverlay(null).update(lines)).not.toThrow()
  })
  it('paints the same on a canvas, at its pixel ratio', () => {
    const ctx = Object.fromEntries(['save', 'restore', 'scale', 'beginPath', 'closePath', 'moveTo', 'lineTo', 'stroke', 'fill', 'fillRect', 'fillText']
      .map((name) => [name, vi.fn()])) as unknown as CanvasRenderingContext2D
    paintSizes(ctx, lines, { line: '#000000', paper: '#FFFFFF' }, 2)
    expect(ctx.scale).toHaveBeenCalledWith(2, 2)
    expect(vi.mocked(ctx.fillText).mock.calls).toEqual(lines.map((l) => [l.text, l.label.x, l.label.y]))
    expect(ctx.restore).toHaveBeenCalledTimes(1)
    vi.mocked(ctx.save).mockClear()
    paintSizes(ctx, null, { line: '#000000', paper: '#FFFFFF' })
    expect(ctx.save).not.toHaveBeenCalled()
  })
})
