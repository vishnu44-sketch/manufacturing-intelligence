// 09-Dec: the animated card ("like animation, should impress"). It wraps a page's own card (a button or a link -
// they stay as they are, so clicks, keyboard and screen readers work the same) and adds, with Motion:
//  - the cards come in one after another (fade + rise), a list that changes moves its cards into place
//  - on hover the card lifts and tilts a little towards the mouse, a glow in the card's colour follows the mouse,
//    a light shine sweeps across it and the icon pops (ICON_POP); pressed, it gives a little
//  - CountText counts a number in a text up from 0 when it first shows; ShareBar fills a thin bar to a share
// Nothing moves for people who asked for less motion (prefers-reduced-motion) or where the browser cannot say.
import { useEffect, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from 'react'
import { motion, useMotionValue, useSpring } from 'motion/react'

import { wantsMotion } from '../charts/chartOption'
import { cn } from '@/lib/utils'

/** True when cards may move (read once per card: the setting rarely changes while a page is open). */
function useMotionOk(): boolean {
  const [ok] = useState(wantsMotion)
  return ok
}

const TILT = 7 // degrees at the card's edge
const SPRING = { stiffness: 260, damping: 22, mass: 0.6 }
const EASE_OUT: [number, number, number, number] = [0.22, 1, 0.36, 1]

/** Classes for a card's icon tile: it pops (bigger, turned a little) when the card is hovered. */
export const ICON_POP = 'transition-transform duration-300 ease-[cubic-bezier(.34,1.56,.64,1)] '
  + 'group-hover/mc:scale-110 group-hover/mc:-rotate-6'

interface MotionCardProps {
  colour: string // the card's colour: a CSS colour or var(--color-...)
  index?: number // its place in the list: the later, the later it comes in (capped)
  className?: string
  children: ReactNode // the card itself (a button or a link)
}

export function MotionCard({ colour, index = 0, className, children }: MotionCardProps) {
  const ok = useMotionOk()
  const box = useRef<HTMLDivElement>(null)
  const tiltX = useMotionValue(0)
  const tiltY = useMotionValue(0)
  const rotateX = useSpring(tiltX, SPRING)
  const rotateY = useSpring(tiltY, SPRING)

  const move = (event: PointerEvent<HTMLDivElement>) => {
    const el = box.current
    if (!ok || !el || event.pointerType === 'touch') return
    const rect = el.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const x = (event.clientX - rect.left) / rect.width
    const y = (event.clientY - rect.top) / rect.height
    tiltY.set((x - 0.5) * TILT)
    tiltX.set((0.5 - y) * TILT)
    el.style.setProperty('--mx', `${(x * 100).toFixed(1)}%`)
    el.style.setProperty('--my', `${(y * 100).toFixed(1)}%`)
  }
  const leave = () => { tiltX.set(0); tiltY.set(0) }

  const style = { '--card': colour, ...(ok ? { rotateX, rotateY, transformPerspective: 900 } : {}) } as CSSProperties
  return (
    <motion.div ref={box} data-motion-card=""
      className={cn('group/mc relative h-full rounded-xl transition-shadow duration-300 will-change-transform '
        + 'hover:shadow-[0_22px_42px_-24px_var(--card)]', className)}
      style={style}
      initial={ok ? { opacity: 0, y: 18, scale: 0.97 } : false}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.5, ease: EASE_OUT, delay: ok ? Math.min(index, 14) * 0.045 : 0 }}
      whileHover={ok ? { y: -4, transition: { type: 'spring', stiffness: 320, damping: 20 } } : undefined}
      whileTap={ok ? { scale: 0.97 } : undefined}
      onPointerMove={move} onPointerLeave={leave}>
      {children}
      {/* above the card, never in the way of a click: the glow that follows the mouse and the shine */}
      <span aria-hidden="true" className="pointer-events-none absolute inset-0 z-[2] overflow-hidden rounded-xl">
        <span className="absolute inset-0 opacity-0 transition-opacity duration-300 group-hover/mc:opacity-100"
          style={{ background: 'radial-gradient(240px circle at var(--mx, 50%) var(--my, 50%), '
            + 'color-mix(in srgb, var(--card) 18%, transparent), transparent 70%)' }} />
        {ok && (
          <span className="absolute inset-y-0 -left-[60%] w-[45%] -skew-x-12 bg-gradient-to-r from-transparent via-white/45 to-transparent opacity-0 group-hover/mc:left-[130%] group-hover/mc:opacity-100 group-hover/mc:transition-[left,opacity] group-hover/mc:duration-[900ms] dark:via-white/10" />
        )}
      </span>
    </motion.div>
  )
}

/** A thin bar that fills (once) to pct of its width in the card's colour - e.g. a card's sales against the top one. */
export function ShareBar({ pct, colour, label }: { pct: number; colour: string; label?: string }) {
  const ok = useMotionOk()
  const width = `${Math.max(2, Math.min(100, Number.isFinite(pct) ? pct : 0)).toFixed(1)}%`
  return (
    <span className="mt-2 block h-1.5 w-full overflow-hidden rounded-full bg-muted" title={label}>
      <motion.span className="block h-full rounded-full" style={{ background: colour }}
        initial={ok ? { width: 0 } : false} animate={{ width }}
        transition={{ duration: 0.9, ease: EASE_OUT, delay: ok ? 0.15 : 0 }} />
    </span>
  )
}

const COUNT_MS = 1100
const NUMBER = /^(.*?)(\d[\d,]*(?:\.\d+)?)(.*)$/s

/** A text whose (first) number counts up from 0 when it first shows: 'INR 1,293 Cr', '4,074 with sales'. The
 *  final text is always the exact one given; screen readers get only that. */
export function CountText({ text, className }: { text: string; className?: string }) {
  const ok = useMotionOk()
  const parts = NUMBER.exec(text)
  const target = parts ? Number(parts[2].replace(/,/g, '')) : NaN
  const places = parts?.[2].split('.')[1]?.length ?? 0
  const [run] = useState(() => ok && Number.isFinite(target) && target > 0 && typeof window.requestAnimationFrame === 'function')
  const [value, setValue] = useState<number | null>(run ? 0 : null)

  useEffect(() => {
    if (!run) return
    let frame = 0
    let start = -1
    const step = (now: number) => {
      if (start < 0) start = now
      const t = Math.min(1, (now - start) / COUNT_MS)
      if (t >= 1) { setValue(null); return }
      setValue(target * (1 - (1 - t) ** 3)) // fast first, slow at the end
      frame = window.requestAnimationFrame(step)
    }
    frame = window.requestAnimationFrame(step)
    return () => { window.cancelAnimationFrame(frame); setValue(null) }
  }, [run, target])

  if (value === null || !parts) return <span className={className}>{text}</span>
  const shown = value.toLocaleString('en-IN', { minimumFractionDigits: places, maximumFractionDigits: places })
  return (
    <span className={className}>
      <span aria-hidden="true">{parts[1]}{shown}{parts[3]}</span>
      <span className="sr-only">{text}</span>
    </span>
  )
}
