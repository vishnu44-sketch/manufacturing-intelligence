// 24-Dec: the overall sizes on the 2D drawings: the axis of each view, the rounding, round against square, long thin and
// flat parts, unknown sizes; none on the 3D view and the small pictures; a whole pump shows only its own size.
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { CostView } from '../costTypes'
import { fakeFetch } from '../test/fakeFetch'
import { PUMP, partReply, replies } from '../test/pumpReplies'
import { renderAt } from '../test/render'
import { DesignPopup } from './CostDesignView'
import { type Size3, dimsInWords, isCircle, layoutDims, readView, sizeFrom, sizeOf, textWidth, viewSizes } from './costDims'
import { DrawingBox } from './costInsights'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

type Point = [number, number]
const ring = (r: number, from = 0, to = 360, steps = 720): Point[] =>
  Array.from({ length: steps + 1 }, (_, i) => {
    const a = ((from + ((to - from) * i) / steps) * Math.PI) / 180
    return [r * Math.cos(a), r * Math.sin(a)]
  })
const box = (w: number, h: number): Point[] => [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2], [-w / 2, -h / 2]]

/** A view as the STEP reader writes it: mm under one scale / translate, 30 px margins. */
function svg(...lines: Point[][]): string {
  const xs = lines.flat().map((p) => p[0])
  const ys = lines.flat().map((p) => p[1])
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const scale = 260 / Math.max(maxX - minX, maxY - minY)
  const d = lines.map((line) => `<path d="${line.map(([x, y], i) => `${i ? 'L' : 'M'}${+x.toFixed(2)},${+y.toFixed(2)} `).join('')}" />`)
  return `<?xml version="1.0"?><svg\n xmlns="http://www.w3.org/2000/svg"\n   width="${(maxX - minX) * scale + 60}"\n   height="${(maxY - minY) * scale + 60}"\n>
    <g transform="scale(${scale}, -${scale})   translate(${30 / scale - minX},${-30 / scale - maxY})" stroke-width="1" fill="none">${d.join('\n')}</g></svg>`
}
const LABELS = { front: 'Front', top: 'Top', side: 'Side', iso: '3D' }
const view = (key: CostView['key'], ...lines: Point[][]): CostView => ({ key, label: LABELS[key], svg: svg(...lines) })
/** Front, top, side and 3D of a block, or with another outline in one view. */
const block = ([l, w, h]: Size3, other: Partial<Record<CostView['key'], Point[][]>> = {}): CostView[] => [
  view('front', ...(other.front ?? [box(l, h)])), view('top', ...(other.top ?? [box(l, w)])),
  view('side', ...(other.side ?? [box(w, h)])), view('iso', box(l, w)),
]
const words = (views: CostView[], size: Size3 | null, options = {}) =>
  Object.fromEntries(Object.entries(viewSizes(views, size, options)).map(([key, dims]) => [key, dimsInWords(dims)]))

describe('the sizes of the views', () => {
  it('front shows L and H, top L and W, side W and H; the 3D view none', () => {
    expect(words(block([200, 90, 56]), [200, 90, 56])).toEqual({ front: '200 by 56 mm', top: '200 by 90 mm', side: '90 by 56 mm' })
  })

  it('leaves out the margins of the image and reads where the drawing lies', () => {
    const read = readView(svg(box(200, 50)))!
    expect([read.w, read.h]).toEqual([200, 50])
    expect(read.left).toBeCloseTo(30)
    expect(read.top).toBeCloseTo(30)
  })

  it('rounds as the page does: one decimal when it matters, whole mm for a whole pump', () => {
    const size: Size3 = [95.211, 56.02, 24.96]
    expect(words(block(size), size).front).toBe('95.2 by 25 mm')
    expect(words(block(size), size, { whole: true, places: 0 }).front).toBe('95 by 25 mm')
  })

  it('a turned part: one diameter where it is a circle, Ø on its cross size in the other views', () => {
    const size: Size3 = [56, 56, 200]
    const dims = viewSizes(block(size, { top: [ring(28), ring(12)] }), size)
    expect(dims.top).toMatchObject({ across: { text: 'Ø 56' }, up: null })
    expect(dims.front).toMatchObject({ across: { text: 'Ø 56' }, up: { text: '200' } })
    expect(dims.side).toMatchObject({ across: { text: 'Ø 56' }, up: { text: '200' } })
    // lying along X the circle is in the side view, the Ø on the upright size
    const lying: Size3 = [180, 32, 32]
    expect(words(block(lying, { side: [ring(16)] }), lying)).toEqual({ front: '180 by 32 mm diameter', top: '180 by 32 mm diameter', side: '32 mm diameter' })
  })

  it('equal sizes alone are no circle: a square flange, also with a circle that touches its sides', () => {
    const size: Size3 = [80, 80, 10]
    expect(words(block(size), size).top).toBe('80 by 80 mm')
    expect(words(block(size, { top: [box(80, 80), ring(40)] }), size)).toEqual({ front: '80 by 10 mm', top: '80 by 80 mm', side: '80 by 10 mm' })
  })

  it('a circle must be closed and a real curve', () => {
    const circle = (...lines: Point[][]) => isCircle(readView(svg(...lines))!)
    expect(circle(ring(40))).toBe(true)
    expect(circle(ring(40, 0, 180), ring(40, 360, 180))).toBe(true) // two halves, drawn either way round
    expect(circle(ring(40, 5, 355), ring(20))).toBe(false) // a slot in the rim
    expect(circle(ring(40, 0, 360, 12))).toBe(false) // twelve sides
    expect(circle(ring(40), box(60, 60))).toBe(false) // corners outside it
  })

  it('a whole pump never shows a diameter', () => {
    const size: Size3 = [300, 300, 500]
    expect(words(block(size, { top: [ring(150)] }), size, { whole: true, places: 0 }).top).toBe('300 by 300 mm')
  })

  it('shows nothing it does not know: no size, a drawing of another size, another kind of SVG', () => {
    const size: Size3 = [200, 90, 56]
    expect(viewSizes(block(size), null)).toEqual({})
    expect(words(block(size), [90, 200, 56])).toEqual({}) // the axes do not agree
    expect(words(block(size), [200, 90, 70])).toEqual({ top: '200 by 90 mm' })
    expect(readView('<svg xmlns="x" viewBox="0 0 10 10"><rect width="8" height="8"/></svg>')).toBeNull()
    expect(readView(svg(box(5, 5)).replace('L', 'C'))).toBeNull()
    expect(words(block([20, 10, 0.03]), [20, 10, 0.03])).toEqual({ top: '20 by 10 mm' }) // never "0"
    expect(sizeFrom([])).toBeNull()
    expect(sizeFrom([1, 2, 0])).toBeNull()
    expect(sizeOf({ length_mm: 1, width_mm: null, height_mm: 2 })).toBeNull()
  })
})

describe('the places of the lines and numbers', () => {
  it.each<[string, Size3]>([['long and thin', [2000, 3, 3]], ['upright and thin', [3, 3, 2000]], ['very flat', [70, 32, 0.5]],
    ['a cube', [50, 50, 50]], ['long numbers', [1234.5, 1111.1, 999.9]]])('%s: all inside the box, none over the drawing', (_, size) => {
    for (const width of [118, 240, 1200]) {
      for (const height of [150, 420, 900]) {
        for (const dims of Object.values(viewSizes(block(size), size))) {
          const at = layoutDims(dims, width, height)
          const half = Math.max(textWidth(dims.across.text) / 2, at.across.outside ? at.part.w / 2 + 14 : at.part.w / 2)
          expect(at.part.x).toBeGreaterThanOrEqual(0)
          expect(at.part.y - (at.up!.outside ? 14 : 0)).toBeGreaterThanOrEqual(0)
          expect(at.across.textX - half).toBeGreaterThanOrEqual(0)
          expect(at.across.textX + half).toBeLessThanOrEqual(width)
          expect(at.up!.x).toBeGreaterThan(at.part.x + at.part.w)
          expect(at.up!.textX + textWidth(dims.up!.text)).toBeLessThanOrEqual(width)
          expect(at.across.y).toBeGreaterThan(at.part.y + at.part.h)
          expect(at.across.textY).toBeLessThan(height)
          expect(at.part.w / at.part.h).toBeCloseTo(dims.read.w / dims.read.h, 3)
        }
      }
    }
  })
})

describe('on the page', () => {
  const size: Size3 = [200, 90, 56]
  const cardOf = (key: string) => document.querySelector<HTMLElement>(`[data-view="${key}"]`)!
  const texts = (root: ParentNode) => [...root.querySelectorAll('[data-dims] text')].map((t) => t.textContent)

  it('the front, top and side views have their sizes, small and large, and say them; the 3D view has none', () => {
    render(<DrawingBox views={block(size)} code="RM0002" loading={false} reason="" size={size} />)
    expect(texts(cardOf('front'))).toEqual(['200', '56'])
    expect(texts(cardOf('side'))).toEqual(['90', '56'])
    expect(texts(cardOf('iso'))).toEqual([])
    expect(screen.getByText('Overall sizes in mm')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '3D view (open full screen)' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Front view, 200 by 56 mm (open full screen)' }))
    const full = screen.getByRole('dialog', { name: 'Front view · RM0002' })
    expect(texts(full)).toEqual(['200', '56'])
    expect(within(full).getByRole('img', { name: 'Front view of RM0002, 200 by 56 mm' })).toBeInTheDocument()
    expect(texts(cardOf('front'))).toEqual(['200', '56']) // the page keeps its own, unchanged
    // the drawing itself stays a picture: none of its lines are in the page
    expect(cardOf('front').querySelector('img')?.src).toMatch(/^data:image\/svg\+xml/)
    expect(document.querySelector('g[transform^="scale"]')).toBeNull()
  })

  it('without a known size the drawing is as before', () => {
    render(<DrawingBox views={block(size)} code="RM0002" loading={false} reason="" size={null} />)
    expect(document.querySelector('[data-dims]')).toBeNull()
    expect(screen.queryByText('Overall sizes in mm')).toBeNull()
    expect(screen.getByRole('button', { name: 'Front view (open full screen)' })).toBeInTheDocument()
  })

  it('the design window shows them too when it falls back to the 2D drawing', async () => {
    render(<DesignPopup code="RM0002" views={block(size)} size={size} onClose={() => {}}
      load={() => Promise.resolve({ status: 'unavailable', from: null, reason: 'No model.', mesh: null, faces: null })} />)
    expect(await screen.findByRole('img', { name: 'Front view of RM0002, 200 by 56 mm' })).toBeInTheDocument()
    expect(document.querySelectorAll('[data-dims]')).toHaveLength(3)
  })

  it('an already stored pump: its own size on the full pump, a part its geometry, none on the cards', async () => {
    const pumpSize: Size3 = [548.1, 240, 254]
    const shaft: Size3 = [180, 32, 32]
    const stored = { ...PUMP, size_mm: pumpSize }
    const reply = partReply(PUMP, 1)
    fakeFetch(replies({
      '/api/cost/pumps/5': { body: stored },
      '/api/cost/pumps/5/drawing': { body: { status: 'ok', from: 'step', reason: '', views: block(pumpSize) } },
      '/api/cost/pumps/5/pictures': { body: { pictures: { 1: svg(box(9, 9)), 2: svg(box(9, 9)), 3: svg(box(9, 9)) } } },
      '/api/cost/pumps/5/parts/1': { body: {
        ...reply, part: { ...reply.part, geometry: { ...reply.part.geometry, length_mm: 180, width_mm: 32, height_mm: 32 } },
        drawing: { status: 'ok', from: 'step', reason: '', views: block(shaft, { side: [ring(16)] }) },
      } },
    }))
    renderAt('/cost/pump/5', <App />)
    const full = await screen.findByRole('link', { name: /^Full pump/ })
    await waitFor(() => expect(document.querySelectorAll('[data-pump-go] img').length).toBeGreaterThan(1))
    expect(document.querySelector('[data-dims]')).toBeNull()
    fireEvent.click(full)
    fireEvent.click(await screen.findByRole('link', { name: /^2D drawing/ }))
    await waitFor(() => expect(texts(document)).toEqual(['548', '254', '548', '240', '240', '254']))
    expect(document.body).toHaveTextContent('548 × 240 × 254 mm')
    fireEvent.click(screen.getByRole('link', { name: 'GX pump' }))
    fireEvent.click(await screen.findByRole('link', { name: /^Parts/ }))
    const cards = await screen.findByRole('list', { name: 'Parts of the pump' })
    await waitFor(() => expect(cards.querySelector('img')).not.toBeNull())
    expect(document.querySelector('[data-dims]')).toBeNull()
    fireEvent.click(within(cards).getAllByRole('link')[0])
    fireEvent.click(await screen.findByRole('link', { name: /^2D drawing/ }))
    await waitFor(() => expect(texts(document)).toEqual(['180', 'Ø 32', '180', 'Ø 32', 'Ø 32']))
  })
})
