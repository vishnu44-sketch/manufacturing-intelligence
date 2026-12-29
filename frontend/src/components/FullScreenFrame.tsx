// 28-Dec (owner: "add a full screen button; when I click it, it should open full screen, same for all"): the full-screen
// frame of a picture: a title, the caller's own buttons, Close, and the picture as large as the window.
//   - The browser's own full screen where it allows it (requestFullscreen), else a layer over the whole window (iPhone, a
//     locked-down browser): a popover, so no box around it can clip it or lie on top of it; a fixed layer without popovers.
//   - Esc, Close and the browser's own way out all call onClose; Tab stays inside; the page behind does not scroll; the
//     focus goes back to returnFocus (or to what had it before). The page assistant is drawn inside it.
//
// 1. A picture that is only drawn while it is open (the 2D drawings, costInsights.tsx): mount it when it is needed.
//      {shown && <FullScreenFrame open title="Top view" onClose={close}><Drawing /></FullScreenFrame>}
//
// 2. An interactive 3D canvas (it must keep its view, its cut and its WebGL context): keep the frame around it ALWAYS and
//    only change `open`. Nothing is moved in the page or made again: the same element becomes the full screen, a
//    placeholder keeps its room in the page, and the canvas gets its new size (MeshViewer follows its own box with a
//    ResizeObserver).
//      const [full, setFull] = useState(false)
//      <FullScreenFrame open={full} title={`3D model · ${name}`} onClose={() => setFull(false)}>
//        <div className={cn('flex min-w-0 flex-col gap-3', full && 'h-full')}>
//          <DesignToolbar ... />                                       // stays usable in full screen
//          <div className={full ? 'relative min-h-0 flex-1' : 'relative h-[min(60vh,520px)]'}><MeshViewer ... /></div>
//        </div>
//      </FullScreenFrame>
//      <Button aria-label="Full screen: 3D model" title="Full screen" onClick={() => setFull(true)}>...</Button>
//    - Never put the canvas under {full ? a : b} or give it another key or another parent: React would make a new one.
//    - Open it straight from the click (setState in onClick): browsers allow full screen only then.
//    - Do not listen for Esc for "leave full screen": the frame does, before the page's own Esc (clear the picked part).
//    - onEscape: something open in the picture that Esc closes first (it closes it and says true). The browser's own full
//      screen cannot be kept from ending on Esc: the picture then stays as the layer, and the next Esc leaves it.
import { X } from 'lucide-react'
import { type KeyboardEvent as ReactKeyboardEvent, type ReactNode, useLayoutEffect, useRef } from 'react'
import { cn } from '@/lib/utils'
import { usePageHelpHost } from '../pageHelp'

const FOCUSABLE = 'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]'

/** A round button of the frame's top row (44 px). */
export const FRAME_BUTTON = 'inline-flex size-11 flex-none items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring'

/** Leaves the browser's full screen when el is in it; then() once it is left. */
const leaveBrowser = (el: Element, then = () => {}) => {
  if (document.fullscreenElement === el) document.exitFullscreen?.()?.then(then, then)
}

export function FullScreenFrame({ open, title, onClose, onEscape, actions, returnFocus, children }: {
  open: boolean
  title: string
  onClose: () => void
  /** Esc: true = it closed something in the picture, which stays open. */
  onEscape?: () => boolean
  /** The caller's own buttons, left of Close. */
  actions?: ReactNode
  returnFocus?: HTMLElement | null
  children: ReactNode
}) {
  const slot = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  const latest = useRef({ onClose, onEscape, returnFocus })
  useLayoutEffect(() => { latest.current = { onClose, onEscape, returnFocus } })
  usePageHelpHost(frame, open)

  // the room the picture takes in the page, kept for it while it is away
  const height = useRef(0)
  useLayoutEffect(() => {
    const el = frame.current
    if (open || !el || typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(() => { height.current = el.offsetHeight })
    watch.observe(el)
    return () => watch.disconnect()
  }, [open])

  useLayoutEffect(() => {
    const [el, room] = [frame.current, slot.current]
    if (!open || !el || !room) return
    const before = document.activeElement
    const page = document.documentElement
    const overflow = page.style.overflow
    page.style.overflow = 'hidden'
    if (height.current) room.style.height = `${height.current}px`

    let gone = false
    let entered = false
    const layer = () => {
      if (gone || !el.showPopover) return
      el.setAttribute('popover', 'manual')
      try { el.showPopover() } catch { el.removeAttribute('popover') }
    }
    const refused = () => { // the browser refuses its full screen
      layer()
      if (!gone) closeButton.current?.focus()
    }
    const changed = () => {
      if (document.fullscreenElement === el) entered = true
      else if (entered) {
        entered = false
        if (latest.current.onEscape?.()) layer()
        else latest.current.onClose()
      }
    }
    const keys = (event: KeyboardEvent) => {
      const target = event.target instanceof Element ? event.target : null
      if (event.key !== 'Escape' || target?.closest('[data-page-help-panel]')) return // the assistant closes its own panel
      event.preventDefault()
      event.stopPropagation() // not also the page's own Esc, nor a popup's around it
      if (!latest.current.onEscape?.()) latest.current.onClose()
    }
    document.addEventListener('fullscreenchange', changed)
    window.addEventListener('keydown', keys, true)
    if (el.requestFullscreen) {
      Promise.resolve(el.requestFullscreen()).then(() => { if (gone) leaveBrowser(el) }, refused)
    } else refused()
    closeButton.current?.focus()

    return () => {
      gone = true
      document.removeEventListener('fullscreenchange', changed)
      window.removeEventListener('keydown', keys, true)
      const back = latest.current.returnFocus ?? before
      const refocus = () => { if (back instanceof HTMLElement && back.isConnected) back.focus({ preventScroll: true }) }
      leaveBrowser(el, refocus) // until it is left, nothing outside it takes the focus
      el.removeAttribute('popover') // also hides it
      page.style.overflow = overflow
      room.style.height = ''
      refocus()
      queueMicrotask(refocus) // React has given the focus back to a button in the picture that had it
    }
  }, [open])

  const keepInside = (event: ReactKeyboardEvent) => {
    if (!open || event.key !== 'Tab') return
    const all = [...frame.current!.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((x) => x.tabIndex >= 0 && (x.checkVisibility?.() ?? true))
    const [first, last] = [all[0], all[all.length - 1]]
    if (document.activeElement !== (event.shiftKey ? first : last)) return
    event.preventDefault()
    ;(event.shiftKey ? last : first)?.focus()
  }

  return (
    <div ref={slot} className="min-w-0">
      <div ref={frame} onKeyDown={keepInside} data-full-screen={open ? 'open' : 'closed'}
        {...(open ? { role: 'dialog', 'aria-modal': true, 'aria-label': title } : {})}
        className={cn('min-w-0', open && 'ui-scope fixed inset-0 z-[1000] m-0 flex h-dvh max-h-none w-full max-w-none flex-col gap-2 overflow-hidden overscroll-contain bg-background p-3 text-foreground')}>
        {open && (
          <header className="flex flex-none items-center gap-1">
            <h2 className="m-0 min-w-0 flex-1 truncate text-[15px] font-semibold text-heading" title={title}>{title}</h2>
            {actions}
            <button ref={closeButton} type="button" aria-label="Close full screen" title="Close (Esc)" onClick={onClose} className={FRAME_BUTTON} data-full-screen-close="">
              <X aria-hidden="true" className="size-5" />
            </button>
          </header>
        )}
        <div className={cn('min-w-0', open && 'min-h-0 flex-1')}>{children}</div>
      </div>
    </div>
  )
}
