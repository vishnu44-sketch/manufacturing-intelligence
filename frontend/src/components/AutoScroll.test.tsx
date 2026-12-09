// Following the answer while it is written (AskThread.tsx, useFollow / JumpButton / AutoScrollSwitch): the thread
// follows the bottom while the answer streams, stops when the user scrolls up ("Jump to latest" shows and brings
// it back), the "Auto-scroll" switch turns it off and is kept in this browser, less motion = no smooth scroll.
// jsdom has no layout: the scroll box gets a made-up size (400 px high, the content `height` px).
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fakeFetch } from '../test/fakeFetch'
import { ASHA, renderAt } from '../test/render'
import AskPage from './AskPage'
import { AutoScrollSwitch, JumpButton, useFollow } from './AskThread'
import InsightsPage from './InsightsPage'

const place = { top: 0, height: 1000, view: 400 }

function Harness({ busy, lines, chat = 1 }: { busy: boolean; lines: number; chat?: number }) {
  const follow = useFollow(busy, lines, chat)
  return (
    <>
      <div data-testid="box" style={{ overflowY: 'auto' }}>
        <div className="thread" ref={follow.threadRef}>
          {Array.from({ length: lines }, (_, i) => <p key={i}>line {i}</p>)}
        </div>
      </div>
      <JumpButton follow={follow} />
      <AutoScrollSwitch on={follow.autoScroll} onChange={follow.setAutoScroll} />
    </>
  )
}

/** Gives the scroll box its made-up size; its scrollTo moves it at once and says so (a 'scroll' event), as a browser. */
function wire(box: HTMLElement) {
  Object.defineProperty(box, 'scrollTop', { configurable: true, get: () => place.top, set: (v: number) => { place.top = v } })
  Object.defineProperty(box, 'scrollHeight', { configurable: true, get: () => place.height })
  Object.defineProperty(box, 'clientHeight', { configurable: true, get: () => place.view })
  const scrollTo = vi.fn((options: ScrollToOptions) => {
    place.top = options.top ?? 0
    box.dispatchEvent(new Event('scroll'))
  })
  box.scrollTo = scrollTo as unknown as typeof box.scrollTo
  return scrollTo
}

/** The user scrolls the box by hand to `top`. */
function userScroll(top: number) {
  place.top = top
  fireEvent.scroll(screen.getByTestId('box'))
}

/** Renders the harness (nothing asked yet), wires the box, then sends a question (`busy`). */
function start() {
  const view = render(<Harness busy={false} lines={1} />)
  const scrollTo = wire(screen.getByTestId('box'))
  view.rerender(<Harness busy lines={1} />)
  return { ...view, scrollTo }
}

const jumpButton = () => screen.queryByRole('button', { name: 'Jump to latest' })
const autoSwitch = () => screen.getByRole('switch', { name: 'Auto-scroll' })

const realFrame = window.requestAnimationFrame
let observers: ResizeObserverCallback[] = []

beforeEach(() => {
  Object.assign(place, { top: 0, height: 1000, view: 400 })
  // the scroll to the bottom waits for the next frame: at once in the tests
  window.requestAnimationFrame = ((go: FrameRequestCallback) => { go(0); return 0 }) as typeof window.requestAnimationFrame
  observers = []
})

afterEach(() => {
  window.requestAnimationFrame = realFrame
  delete (window as { matchMedia?: unknown }).matchMedia
  delete (globalThis as { ResizeObserver?: unknown }).ResizeObserver
})

describe('auto-scroll while the answer is written', () => {
  it('scrolls to the question sent and follows the answer as it grows', () => {
    const { rerender, scrollTo } = start()
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 600, behavior: 'smooth' })

    place.height = 1500
    rerender(<Harness busy lines={2} />)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1100, behavior: 'smooth' })
    place.height = 1900
    rerender(<Harness busy lines={3} />)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1500, behavior: 'smooth' })
    expect(jumpButton()).toBeNull()
  })

  it('stops following when the user scrolls up; "Jump to latest" shows, scrolls down and follows again', () => {
    const { rerender, scrollTo } = start()
    userScroll(300) // 300 px from the bottom
    expect(jumpButton()).toBeInTheDocument()

    const calls = scrollTo.mock.calls.length
    place.height = 1600
    rerender(<Harness busy lines={2} />)
    expect(scrollTo).toHaveBeenCalledTimes(calls) // never against the user
    expect(place.top).toBe(300)

    fireEvent.click(jumpButton()!)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1200, behavior: 'smooth' })
    expect(jumpButton()).toBeNull()

    place.height = 2000
    rerender(<Harness busy lines={3} />)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1600, behavior: 'smooth' }) // following again
  })

  it('a small scroll up (less than 80 px) keeps following; back at the bottom by hand it follows again', () => {
    const { rerender, scrollTo } = start()
    userScroll(550) // 50 px up: still "at the bottom"
    expect(jumpButton()).toBeNull()

    userScroll(100)
    expect(jumpButton()).toBeInTheDocument()
    place.height = 1400
    rerender(<Harness busy lines={2} />)
    expect(place.top).toBe(100)

    userScroll(950) // the user scrolls down to the bottom himself
    expect(jumpButton()).toBeNull()
    place.height = 1800
    rerender(<Harness busy lines={3} />)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1400, behavior: 'smooth' })
  })

  it('after the answer came, the card still growing (rows, chart) is followed; a chat just opened is not', () => {
    class FakeObserver {
      constructor(go: ResizeObserverCallback) { observers.push(go) }
      observe() {}
      disconnect() {}
    }
    ;(globalThis as { ResizeObserver?: unknown }).ResizeObserver = FakeObserver
    const grow = () => observers.forEach((go) => go([], {} as ResizeObserver))

    // opening a chat: no question asked - its growth is not followed
    const view = render(<Harness busy={false} lines={1} />)
    const scrollTo = wire(screen.getByTestId('box'))
    place.height = 1400
    grow()
    expect(scrollTo).not.toHaveBeenCalled()

    // a question sent, the answer came, then the chart draws: followed
    view.rerender(<Harness busy lines={1} />)
    view.rerender(<Harness busy={false} lines={2} />)
    place.height = 1900
    grow()
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1500, behavior: 'smooth' })
  })

  it('with less motion asked for, it scrolls at once (not smoothly)', () => {
    window.matchMedia = vi.fn((query: string) => ({ matches: query.includes('reduce'), media: query })) as unknown as typeof window.matchMedia
    const { scrollTo } = start()
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 600, behavior: 'auto' })
  })
})

describe('auto-scroll on the Assistant page', () => {
  it('follows the streamed steps and text (the page scrolls when the conversation has no scroll bar of its own)', async () => {
    let feed!: ReadableStreamDefaultController<Uint8Array>
    const stream = new ReadableStream<Uint8Array>({ start(c) { feed = c } })
    const send = (event: object) => feed.enqueue(new TextEncoder().encode(`${JSON.stringify(event)}\n`))
    fakeFetch({
      '/api/chats': { body: { chats: [], removed: [] } },
      '/api/ask/stream': { body: stream, headers: { 'Content-Type': 'application/x-ndjson' } },
    })
    const pageScroll = vi.spyOn(window, 'scrollTo')
    renderAt('/new', <AskPage me={ASHA} />)
    fireEvent.change(await screen.findByLabelText('Your question'), { target: { value: 'Top 3 customers?' } })
    fireEvent.click(screen.getByRole('button', { name: /^Ask/ }))

    await waitFor(() => expect(pageScroll).toHaveBeenCalled()) // the question sent comes into view
    const before = pageScroll.mock.calls.length
    send({ type: 'step', label: 'Write the SQL (AI)' })
    await screen.findByText(/Write the SQL \(AI\)/)
    send({ type: 'token', text: 'Neptune Tech ' })
    await waitFor(() => expect(document.querySelector('.live-answer')).not.toBeNull())
    expect(pageScroll.mock.calls.length).toBeGreaterThan(before)
    expect(pageScroll).toHaveBeenLastCalledWith(expect.objectContaining({ behavior: 'smooth' }))
    feed.close()
  })
})

describe('the Auto-scroll switch', () => {
  it('is on by default; off = no following, "Jump to latest" when something new came below; kept in this browser', () => {
    const view = render(<Harness busy={false} lines={1} />)
    const scrollTo = wire(screen.getByTestId('box'))
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'true')

    fireEvent.click(autoSwitch())
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'false')
    expect(window.localStorage.getItem('askAutoScroll')).toBe('off')

    view.rerender(<Harness busy lines={1} />)
    expect(scrollTo).toHaveBeenCalledTimes(1) // the question sent comes into view (the user's own action)
    expect(jumpButton()).toBeNull()

    place.height = 1600
    view.rerender(<Harness busy lines={2} />)
    expect(scrollTo).toHaveBeenCalledTimes(1) // not followed
    expect(jumpButton()).toBeInTheDocument() // something new below

    fireEvent.click(jumpButton()!)
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 1200, behavior: 'smooth' })
    expect(jumpButton()).toBeNull()

    // remembered: a new page starts with the switch off; turned on again, nothing is kept (the default)
    view.unmount()
    render(<Harness busy={false} lines={1} />)
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'false')
    fireEvent.click(autoSwitch())
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'true')
    expect(window.localStorage.getItem('askAutoScroll')).toBeNull()
  })

  it('works without storage (a private window): on by default, the switch still turns it off', () => {
    const fail = () => { throw new Error('no storage') }
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(fail)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(fail)
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(fail)
    const view = render(<Harness busy={false} lines={1} />)
    const scrollTo = wire(screen.getByTestId('box'))
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'true')

    fireEvent.click(autoSwitch())
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'false')
    view.rerender(<Harness busy lines={1} />)
    place.height = 1600
    view.rerender(<Harness busy lines={2} />)
    expect(scrollTo).toHaveBeenCalledTimes(1)
    fireEvent.click(autoSwitch())
    expect(autoSwitch()).toHaveAttribute('aria-checked', 'true')
  })

  it('is a keyboard-usable switch in the question box of the Assistant and of ML Insights', async () => {
    fakeFetch({ '/api/chats': { body: { chats: [], removed: [] } } })
    const assistant = renderAt('/new', <AskPage me={ASHA} />)
    const inBox = await screen.findByRole('switch', { name: 'Auto-scroll' })
    expect(inBox.closest('[data-question-box]')).not.toBeNull()
    expect(inBox.tagName).toBe('BUTTON') // Space / Enter toggle it
    assistant.unmount()

    renderAt('/insights?new=1', <InsightsPage me={ASHA} />)
    const ml = await screen.findByRole('switch', { name: 'Auto-scroll' })
    expect(ml.closest('#ml-composer')).not.toBeNull()
  })
})
