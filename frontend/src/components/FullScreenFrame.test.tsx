// 28-Dec: the full-screen frame (the browser's own full screen, or a layer when it is refused), and the 2D drawings in it.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CostView } from '../costTypes'
import { PictureAndCost } from './CostPumpViews'
import { FullScreenFrame } from './FullScreenFrame'
import { DrawingBox } from './costInsights'

vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))

const LABELS = { front: 'Front', top: 'Top', side: 'Side', iso: '3D' }
const VIEWS = (Object.keys(LABELS) as CostView['key'][]).map((key) => ({ key, label: LABELS[key], svg: `<svg xmlns="x" width="9" height="9"><desc>${key}</desc></svg>` }))
const box = () => render(<DrawingBox views={VIEWS} code="GX pump" loading={false} reason="" size={null} large />)
const full = () => screen.queryByRole('dialog')
const press = (key: string, target: Element | Window = window) => fireEvent.keyDown(target, { key })

let shown: Element | null = null
const exit = vi.fn(() => { shown = null; document.dispatchEvent(new Event('fullscreenchange')); return Promise.resolve() })
/** jsdom has no full screen: one that is allowed, or refused. */
function browserFullScreen(allowed: boolean) {
  Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => shown })
  document.exitFullscreen = exit
  const enter = vi.fn(function (this: HTMLElement) {
    if (!allowed) return Promise.reject(new TypeError('not allowed'))
    shown = this
    document.dispatchEvent(new Event('fullscreenchange'))
    return Promise.resolve()
  })
  HTMLElement.prototype.requestFullscreen = enter
  return enter
}
afterEach(() => {
  shown = null
  exit.mockClear()
  for (const [on, name] of [[document, 'fullscreenElement'], [document, 'exitFullscreen'], [HTMLElement.prototype, 'requestFullscreen'],
    [HTMLElement.prototype, 'showPopover']] as const) delete (on as unknown as Record<string, unknown>)[name]
})

describe('a 2D drawing full screen', () => {
  it('every view has its button; Esc closes and the focus goes back to it; the page behind does not scroll meanwhile', () => {
    box()
    for (const label of Object.values(LABELS)) {
      const button = screen.getByRole('button', { name: `Full screen: ${label} view` })
      fireEvent.click(button)
      expect(full()).toHaveAccessibleName(`${label} view · GX pump`)
      expect(within(full()!).getByRole('button', { name: 'Close full screen' })).toHaveFocus()
      expect(document.documentElement.style.overflow).toBe('hidden')
      press('Escape')
      expect(full()).toBeNull()
      expect(button).toHaveFocus()
      expect(document.documentElement.style.overflow).toBe('')
    }
  })

  it('a click on the drawing opens it too, and leaves the page as it was', () => {
    box()
    const drawing = screen.getByRole('button', { name: 'Top view (open full screen)' })
    fireEvent.click(drawing)
    expect(full()).toHaveAccessibleName('Top view · GX pump')
    fireEvent.click(within(full()!).getByRole('button', { name: 'Close full screen' }))
    expect(drawing).toHaveFocus()
    expect(document.querySelectorAll('[data-view]')).toHaveLength(4)
  })

  it('goes to the view before and after, with the buttons and the arrow keys, round and round', () => {
    box()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: Top view' }))
    fireEvent.click(screen.getByRole('button', { name: 'Next: Side view' }))
    expect(full()).toHaveAccessibleName('Side view · GX pump')
    expect(full()).toHaveTextContent('3 of 4')
    press('ArrowRight')
    press('ArrowRight')
    expect(full()).toHaveAccessibleName('Front view · GX pump')
    press('ArrowLeft')
    expect(full()).toHaveAccessibleName('3D view · GX pump')
    fireEvent.click(screen.getByRole('button', { name: 'Previous: Side view' }))
    expect(within(full()!).getByRole('img', { name: 'Side view of GX pump' })).toBeInTheDocument()
  })

  it('Tab stays inside', () => {
    box()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: Front view' }))
    const close = screen.getByRole('button', { name: 'Close full screen' })
    press('Tab', close)
    const first = screen.getByRole('button', { name: 'Previous: 3D view' })
    expect(first).toHaveFocus()
    fireEvent.keyDown(first, { key: 'Tab', shiftKey: true })
    expect(close).toHaveFocus()
  })
})

describe('the frame', () => {
  it('takes the browser\'s own full screen, stays in it from view to view, and closes when the browser leaves it', () => {
    const enter = browserFullScreen(true)
    box()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: Top view' }))
    expect(shown).toBe(full())
    press('ArrowRight')
    expect(enter).toHaveBeenCalledTimes(1)
    expect(shown).toBe(full())
    act(() => { shown = null; document.dispatchEvent(new Event('fullscreenchange')) }) // the browser's own Esc
    expect(full()).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: Top view' }))
    fireEvent.click(screen.getByRole('button', { name: 'Close full screen' }))
    expect(exit).toHaveBeenCalledTimes(1)
    expect(shown).toBeNull()
  })

  it('is a layer over the whole window when the browser refuses', async () => {
    browserFullScreen(false)
    const show = vi.fn()
    HTMLElement.prototype.showPopover = show
    box()
    fireEvent.click(screen.getByRole('button', { name: 'Full screen: Top view' }))
    await waitFor(() => expect(show).toHaveBeenCalledTimes(1))
    const layer = screen.getByRole('dialog', { hidden: true }) // jsdom does not know that the popover is shown
    expect(layer).toHaveAttribute('popover', 'manual')
    press('Escape')
    expect(layer).not.toBeInTheDocument()
  })

  it('Esc closes what is open in the picture first; when the browser ends its full screen all the same, the picture stays as a layer', () => {
    browserFullScreen(true)
    const show = vi.fn()
    HTMLElement.prototype.showPopover = show
    let inner = true
    const [onClose, onEscape] = [vi.fn(), vi.fn(() => { const was = inner; inner = false; return was })]
    render(<FullScreenFrame open title="3D model" onClose={onClose} onEscape={onEscape}><i /></FullScreenFrame>)
    press('Escape')
    expect([onEscape.mock.calls.length, onClose.mock.calls.length]).toEqual([1, 0])
    inner = true
    const leaves = () => act(() => { shown = null; document.dispatchEvent(new Event('fullscreenchange')) })
    leaves()
    expect(onClose).not.toHaveBeenCalled()
    expect(show).toHaveBeenCalledTimes(1)
    press('Escape')
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('a picture that is always there is not made again (the 3D canvas), and gives its Esc to the frame first', () => {
    const pageEsc = vi.fn()
    function Stage() {
      const [open, setOpen] = useState(false)
      return (
        <div onKeyDown={pageEsc}>
          <FullScreenFrame open={open} title="3D model" onClose={() => setOpen(false)}><canvas data-testid="canvas" tabIndex={0} /></FullScreenFrame>
          <button type="button" onClick={() => setOpen(true)}>Open</button>
        </div>
      )
    }
    render(<Stage />)
    const canvas = screen.getByTestId('canvas')
    const parent = canvas.parentElement
    expect(full()).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Open' }))
    expect(full()).toContainElement(canvas)
    press('Escape', canvas)
    expect(full()).toBeNull()
    expect(pageEsc).not.toHaveBeenCalled()
    expect(screen.getByTestId('canvas')).toBe(canvas)
    expect(canvas.parentElement).toBe(parent)
  })
})

it('the picture beside the cost box is no container of its own: the row would not grow with it in Chrome and Edge', () => {
  const { container } = render(<PictureAndCost cost={<aside>Cost</aside>}><i>picture</i></PictureAndCost>)
  expect(container.querySelector('[class*="@container"]')).toBeNull()
})
