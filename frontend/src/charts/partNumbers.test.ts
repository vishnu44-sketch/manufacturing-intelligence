// The numbers on the parts of the whole pump (partNumbers.ts): one circle per part, in the picture, never on each other,
// lines that do not cross, steady while the pump turns; which point of a part a line ends at; the buttons and the PNG.
import { PerspectiveCamera } from 'three'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { inkOn } from './ink'
import {
  type Balloon, type Kept, SETTLE_MS, SIZES, type Spot, coverOf, createPartNumbers, crosses, findAnchors, placeNumbers,
  spotsOf, spreadOut, stageCorners, viewOf,
} from './partNumbers'
import { type Triple, pumpLayout } from './pumpLayout'

/** A box of the given size round its own middle. */
function box([x, y, z]: Triple) {
  const vertices = Array.from({ length: 8 }, (_, i) => [i & 1 ? x / 2 : -x / 2, i & 2 ? y / 2 : -y / 2, i & 4 ? z / 2 : -z / 2]).flat()
  return { vertices, indices: [0, 2, 1, 1, 2, 3, 4, 5, 6, 5, 7, 6, 0, 1, 4, 1, 5, 4, 2, 6, 3, 3, 6, 7, 0, 4, 2, 2, 4, 6, 1, 3, 5, 3, 7, 5] }
}
const put = (part: number, mesh: number, x: number, y = 0, z = 0) => ({ part, mesh, matrix: [1, 0, 0, x, 0, 1, 0, y, 0, 0, 1, z] })
const layoutOf = (meshes: ReturnType<typeof box>[], placements: ReturnType<typeof put>[]) =>
  pumpLayout({ status: 'ok', reason: '', meshes, placements })!

/** A casing (1), a shaft that sticks out of it (2), a ring wholly inside (3) and four screws on the right (4). */
const PUMP = layoutOf([box([100, 80, 80]), box([200, 10, 10]), box([20, 30, 30]), box([14, 8, 8])], [
  put(1, 0, 0), put(2, 1, 40), put(3, 2, 0), put(4, 3, 57, -30, -30), put(4, 3, 57, -30, 30), put(4, 3, 57, 30, -30), put(4, 3, 57, 30, 30),
])
const W = 900
const H = 520

function look(degrees: number, distance = 420, tilt = 0.5) {
  const camera = new PerspectiveCamera(35, W / H, 1, 5000)
  camera.up.set(0, 0, 1)
  const a = (degrees * Math.PI) / 180
  camera.position.set(Math.sin(a) * distance, -Math.cos(a) * distance, distance * tilt)
  camera.lookAt(0, 0, 0)
  const eye = camera.position.toArray() as Triple
  return { camera, eye, view: viewOf(camera) }
}
const picture = { width: W, height: H, share: 0 }

function expectTidy(balloons: Balloon[], spots: Spot[], width = W, height = H, keepOut = stageCorners(width, height)) {
  const spotOf = new Map(spots.map((s) => [s.part, s]))
  balloons.forEach((a, i) => {
    const r = a.size / 2
    expect(a.x - r).toBeGreaterThanOrEqual(0)
    expect(a.y - r).toBeGreaterThanOrEqual(0)
    expect(a.x + r).toBeLessThanOrEqual(width)
    expect(a.y + r).toBeLessThanOrEqual(height)
    for (const k of keepOut) expect(a.x + r > k.left && a.x - r < k.right && a.y + r > k.top && a.y - r < k.bottom).toBe(false)
    for (const b of balloons.slice(i + 1)) {
      expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThanOrEqual(a.size)
      expect(crosses(a, spotOf.get(a.part)!, b, spotOf.get(b.part)!)).toBe(false)
    }
  })
}

/** The same "random" numbers every time. */
function dice(seed: number) {
  let s = seed
  return () => { s = (s * 16807) % 2147483647; return s / 2147483647 }
}
const scatter = (count: number, seed: number, cover: { left: number; top: number; right: number; bottom: number }): Spot[] => {
  const roll = dice(seed)
  return Array.from({ length: count }, (_, i) => ({
    part: i + 1, x: cover.left + roll() * (cover.right - cover.left), y: cover.top + roll() * (cover.bottom - cover.top),
    seen: i % 3 !== 0, cells: i % 3 ? 10 + i : 0,
  }))
}

describe('where the lines end', () => {
  it('a visible part: a point of its surface in view; a part inside: still one, marked hidden', () => {
    const { view, eye } = look(30)
    const anchors = findAnchors(PUMP, view, eye, picture)
    expect([...anchors.keys()].sort()).toEqual([1, 2, 3, 4])
    const spots = new Map(spotsOf(PUMP, anchors, view, eye, picture).map((s) => [s.part, s]))
    expect([1, 2, 3, 4].map((p) => spots.get(p)!.seen)).toEqual([true, true, false, true])
    expect(anchors.get(3)!.cells).toBe(0)
    const [x, y, z] = anchors.get(1)!.point // on a face of the casing
    expect(Math.max(Math.abs(x) / 50, Math.abs(y) / 40, Math.abs(z) / 40)).toBeCloseTo(1, 4)
    expect(anchors.get(2)!.point[0]).toBeGreaterThan(50) // the shaft: where it sticks out
  })

  it('a point stays while it can be seen, and moves to another side when it is turned away', () => {
    const first = look(30)
    const anchors = findAnchors(PUMP, first.view, first.eye, picture)
    const little = look(36)
    expect(findAnchors(PUMP, little.view, little.eye, picture, anchors).get(1)!.point).toEqual(anchors.get(1)!.point)
    const behind = look(210, 420, -0.5)
    expect(spotsOf(PUMP, anchors, behind.view, behind.eye, picture).find((s) => s.part === 1)!.seen).toBe(false) // known at once
    const again = findAnchors(PUMP, behind.view, behind.eye, picture, anchors)
    expect(again.get(1)!.point).not.toEqual(anchors.get(1)!.point)
    expect(spotsOf(PUMP, again, behind.view, behind.eye, picture).find((s) => s.part === 1)!.seen).toBe(true)
  })

  it('the parts apart: the ring inside comes into view, and the points go along with their parts', () => {
    const { view, eye } = look(0, 1100)
    const apart = { ...picture, share: 1 }
    const anchors = findAnchors(PUMP, view, eye, apart)
    const spots = spotsOf(PUMP, anchors, view, eye, apart)
    expect(spots.every((s) => s.seen)).toBe(true)
    const cover = coverOf(PUMP, view, W, H, 1)!
    for (const s of spots) expect(s.x > cover.left && s.x < cover.right && s.y > cover.top && s.y < cover.bottom).toBe(true)
  })

  it('a part outside the picture has no spot', () => {
    const { camera, eye } = look(0)
    camera.setViewOffset(W, H, 2 * W, 0, W, H)
    const view = viewOf(camera)
    expect(spotsOf(PUMP, findAnchors(PUMP, view, eye, picture), view, eye, picture)).toEqual([])
  })
})

describe('where the circles go', () => {
  it('spreadOut keeps the order, the distance and the ends', () => {
    expect(spreadOut([10, 50, 90], 20, 100)).toEqual([10, 50, 90])
    expect(spreadOut([50, 50, 50], 20, 100)).toEqual([30, 50, 70])
    expect(spreadOut([0, 0, 99, 99], 20, 100)).toEqual([0, 20, 80, 100])
  })

  const COVER = { left: 120, top: 90, right: 780, bottom: 430 }
  it.each([1, 4, 12, 25, 40])('%i parts: one circle each, in the picture, apart, no lines crossing', (count) => {
    for (let seed = 1; seed <= 12; seed += 1) {
      const spots = scatter(count, seed, COVER)
      const { balloons, left } = placeNumbers(spots, COVER, { width: W, height: H, keepOut: stageCorners(W, H) })
      expect(left).toEqual([])
      expect(balloons.map((b) => b.part)).toEqual(spots.map((s) => s.part))
      expectTidy(balloons, spots)
      expect(balloons.every((b) => b.touch >= 24 && b.thin === count > 24)).toBe(true)
      expect(balloons.map((b) => b.dashed)).toEqual(spots.map((s) => !s.seen))
      if (count <= 12) for (const b of balloons) expect(b.x < COVER.left || b.x > COVER.right || b.y < COVER.top || b.y > COVER.bottom).toBe(true)
      if (count <= 12) expect(balloons.every((b) => b.touch === 44)).toBe(true)
    }
  })

  it('zoomed in or on a phone they stay tidy and shrink; with no room the hidden ones go first, the picked one never', () => {
    const cover = { left: -400, top: -300, right: 1300, bottom: 900 }
    const spots = scatter(30, 5, { left: 5, top: 5, right: 335, bottom: 395 })
    const phone = { width: 340, height: 400, keepOut: stageCorners(340, 400) }
    const { balloons, left } = placeNumbers(spots, cover, phone)
    expectTidy(balloons, spots, 340, 400)
    expect(balloons[0].size).toBeLessThan(SIZES[0])
    expect(left).toEqual([])
    const crowd = scatter(80, 5, { left: 5, top: 5, right: 335, bottom: 395 })
    const full = placeNumbers(crowd, cover, { ...phone, picked: 1 }) // part 1 is a hidden one
    expectTidy(full.balloons, crowd, 340, 400)
    expect(full.balloons.length + full.left.length).toBe(80)
    expect(full.left.length).toBeGreaterThan(0)
    expect(full.balloons[0]).toMatchObject({ part: 1, dashed: false, size: SIZES[2] })
    const cells = (part: number) => crowd[part - 1].cells
    expect(Math.max(...full.left.map(cells))).toBeLessThanOrEqual(Math.min(...full.balloons.slice(1).map((b) => cells(b.part))))
  })

  it('a slow turn moves every circle a little at a time', () => {
    let kept: Kept = new Map()
    let before = new Map<number, Balloon>()
    let jumps = 0
    const { view, eye } = look(20)
    const anchors = findAnchors(PUMP, view, eye, picture)
    for (let degrees = 20; degrees <= 50; degrees += 0.5) {
      const at = look(degrees)
      const spots = spotsOf(PUMP, anchors, at.view, at.eye, picture)
      const placed = placeNumbers(spots, coverOf(PUMP, at.view, W, H, 0)!, { width: W, height: H, keepOut: stageCorners(W, H) }, kept)
      expectTidy(placed.balloons, spots)
      for (const b of placed.balloons) {
        const was = before.get(b.part)
        if (was && Math.hypot(b.x - was.x, b.y - was.y) > 12) jumps += 1
      }
      kept = placed.kept
      before = new Map(placed.balloons.map((b) => [b.part, b]))
    }
    expect(jumps).toBeLessThanOrEqual(2) // a change of places, once
  })

  it('two parts nearly level, one behind the other, do not make the circles swap to and fro', () => {
    const cover = { left: 200, top: 100, right: 700, bottom: 420 }
    let kept: Kept = new Map()
    const orders = new Set<boolean>()
    for (let i = 0; i < 10; i += 1) {
      const by = i % 2 ? 2 : -2
      const spots = [{ part: 1, x: 400 + by, y: 140, seen: true, cells: 9 }, { part: 2, x: 400 - by, y: 200, seen: true, cells: 9 }]
      const placed = placeNumbers(spots, cover, { width: W, height: H }, kept)
      kept = placed.kept
      expectTidy(placed.balloons, spots, W, H, [])
      orders.add(placed.balloons[0].x < placed.balloons[1].x)
    }
    expect(orders.size).toBe(1)
  })
})

describe('a pump cut open', () => {
  const HALF = [0, 1, 0, 0] as const // the front half (y < 0) is cut away
  it('a part inside is seen on its cut face, a part cut away has no number, a hidden one stays dashed', () => {
    const { view, eye } = look(10)
    const before = findAnchors(PUMP, view, eye, picture)
    expect(before.get(3)!.normal).toBeNull() // the ring is hidden in the casing
    const cut = findAnchors(PUMP, view, eye, { ...picture, cut: HALF }, before)
    for (const part of [1, 2, 3]) {
      const { cells, normal, point } = cut.get(part)!
      expect(cells).toBeGreaterThan(0)
      expect(normal!.map((v) => v + 0)).toEqual([0, -1, 0]) // the cut face looks at the viewer
      expect(point[1]).toBeCloseTo(0, 3)
    }
    expect(spotsOf(PUMP, cut, view, eye, { ...picture, cut: HALF }).every((s) => s.seen)).toBe(true)
    // a screw behind stays; with only the front half left of the casing the ring is inside again
    const back = findAnchors(PUMP, view, eye, { ...picture, cut: [0, -1, 0, 20] }, cut)
    expect(back.get(3)!.normal).toBeNull()
    // everything right of the casing gone (the pump's middle, x = 40, is drawn at 0): no screws, so no number 4
    const left = findAnchors(PUMP, view, eye, { ...picture, cut: [-1, 0, 0, 5] }, before)
    expect([...left.keys()].sort()).toEqual([1, 2, 3])
  })
})

describe('the buttons and the PNG', () => {
  afterEach(() => { vi.useRealTimers(); document.body.innerHTML = '' })
  const start = () => {
    const [host, canvas, onPick] = [document.createElement('div'), document.createElement('canvas'), vi.fn()]
    document.body.append(canvas, host)
    const names = ['', 'Casing', 'Shaft', 'Ring', 'Screw']
    const numbers = createPartNumbers({ host, canvas, layout: PUMP, colourOf: (p) => ['#7C93B8', '#C98F6B', '#7FA98A', '#9A8BC0'][p - 1], nameOf: (p) => names[p], onPick })
    const button = (part: number) => host.querySelector<HTMLButtonElement>(`[data-part-number="${part}"]`)!
    const view = { width: W, height: H, share: 0, picked: null, shown: true, keepOut: stageCorners(W, H) }
    return { host, canvas, onPick, numbers, button, view }
  }

  it('named buttons pick their part; the picked one is filled in its colour; off hides them all', () => {
    const { host, canvas, onPick, numbers, button, view } = start()
    const layer = host.firstElementChild as HTMLElement
    expect(layer.hidden).toBe(true)
    numbers.update(look(30).camera, view)
    expect(layer.hidden).toBe(false)
    expect(host.querySelectorAll('button')).toHaveLength(4) // four screws, one number
    expect(button(2).getAttribute('aria-label')).toBe('Part 2: Shaft')
    button(2).click()
    expect(onPick).toHaveBeenCalledWith(2)
    numbers.update(look(30).camera, { ...view, picked: 2 })
    expect([1, 2].map((p) => button(p).getAttribute('aria-pressed'))).toEqual(['false', 'true'])
    expect((button(2).firstElementChild as HTMLElement).style.background).toBe('rgb(201, 143, 107)')
    const zoom = vi.fn()
    canvas.addEventListener('wheel', zoom)
    button(1).dispatchEvent(new WheelEvent('wheel', { deltaY: 40, bubbles: true, cancelable: true }))
    expect(zoom.mock.calls[0][0].deltaY).toBe(40)
    numbers.update(look(30).camera, { ...view, shown: false })
    expect(layer.hidden).toBe(true)
    numbers.dispose()
    expect(host.children).toHaveLength(0)
  })

  it('looks for the parts again only once the view stands still', () => {
    vi.useFakeTimers()
    const { host, numbers, view } = start()
    const dash = () => host.querySelectorAll('line')[0].getAttribute('stroke-dasharray')
    numbers.update(look(30).camera, view)
    expect(vi.getTimerCount()).toBe(0)
    for (const degrees of [90, 150, 210]) numbers.update(look(degrees, 420, -0.5).camera, view)
    expect(vi.getTimerCount()).toBe(1)
    expect(dash()).toBe('3 3') // the point is behind now
    vi.advanceTimersByTime(SETTLE_MS)
    expect(dash()).toBe('none')
    numbers.update(look(20).camera, view)
    numbers.dispose()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('paints the same circles on a canvas, in its own scale', () => {
    const { numbers, view } = start()
    numbers.update(look(30).camera, { ...view, picked: 1 })
    const ctx = { save: vi.fn(), restore: vi.fn(), scale: vi.fn(), setLineDash: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn(), arc: vi.fn(), fill: vi.fn(), fillText: vi.fn() }
    numbers.settle()
    numbers.paint(ctx as unknown as CanvasRenderingContext2D, 2, { edge: '#32353A', paper: '#FFFFFF' })
    expect(ctx.scale).toHaveBeenCalledWith(2, 2)
    expect(ctx.fillText.mock.calls.map((c) => c[0])).toEqual(['1', '2', '3', '4'])
    expect(ctx.setLineDash).toHaveBeenCalledWith([3, 3])
    expect(ctx.restore).toHaveBeenCalledTimes(1)
  })

  it('the number on a colour can be read', () => {
    expect([inkOn('#C98F6B'), inkOn('#1A2B4C'), inkOn('#FFFFFF')]).toEqual(['#111111', '#FFFFFF', '#111111'])
  })
})
