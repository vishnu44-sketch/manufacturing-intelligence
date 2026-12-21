// 21-Dec: the picture behind the brand side of the sign-in card (only for the eye, hidden from screen readers):
//  - the blue panel with a bowed, organic right edge (inline SVG, stretched to the side; on a phone the same panel is
//    a band with a bowed bottom edge - login.css shows one of the two shapes)
//  - 3 soft glossy spheres (CSS radial gradients) in the brand blue
// With Motion (moving = true): the panel sweeps in from the left and its edge settles into the final bow, the spheres
// pop in one after another and then drift very slowly (a transform-only loop, run by the browser's compositor).
// moving = false (the person asked for less motion): everything is drawn in its final place, nothing moves.
import { useId } from 'react'
import { motion } from 'motion/react'

const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1]

// viewBox 0 0 100 100, stretched (preserveAspectRatio="none"). START and END of a shape have the same commands, so
// Motion can morph one into the other.
const SIDE_START = 'M0 0 H58 C78 18 90 40 84 58 C78 74 68 90 54 100 H0 Z'
const SIDE_END = 'M0 0 H84 C96 14 99 34 92 52 C86 68 90 86 80 100 H0 Z'
const SIDE_GLOSS = 'M0 0 H66 C78 16 82 36 76 54 C70 72 74 88 64 100 H0 Z'
const BAND_START = 'M0 0 H100 V48 C84 62 64 70 44 64 C28 58 12 64 0 70 Z'
const BAND_END = 'M0 0 H100 V80 C84 94 64 100 44 93 C28 88 12 94 0 100 Z'

// each sphere: its slow drift (px), how long one drift takes (s) and when it pops in (s)
const SPHERES = [
  { key: 1, drift: [5, -12], seconds: 11, delay: 0.25 },
  { key: 2, drift: [-6, -9], seconds: 8.5, delay: 0.35 },
  { key: 3, drift: [4, 8], seconds: 13, delay: 0.45 },
] as const

function Shape({ moving, start, end, gloss, className, fillId }: {
  moving: boolean; start: string; end: string; gloss?: string; className: string; fillId: string
}) {
  return (
    <motion.svg className={`sl-curve ${className}`} viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false"
                initial={moving ? { x: '-28%', opacity: 0 } : false} animate={{ x: 0, opacity: 1 }}
                transition={{ duration: 0.7, ease: EASE }}>
      <motion.path d={end} fill={`url(#${fillId})`} initial={moving ? { d: start } : false} animate={{ d: end }}
                   transition={{ duration: 0.85, ease: EASE }} />
      {gloss && (
        <motion.path d={gloss} className="sl-gloss" initial={moving ? { opacity: 0 } : false} animate={{ opacity: 1 }}
                     transition={{ duration: 0.6, delay: 0.3 }} />
      )}
    </motion.svg>
  )
}

export default function LoginArt({ moving }: { moving: boolean }) {
  const fillId = `sl-fill-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  return (
    <div className="sl-art" aria-hidden="true" data-slot="login-art">
      <svg className="sl-defs" width="0" height="0" focusable="false">
        <defs>
          <linearGradient id={fillId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" className="sl-stop-a" />
            <stop offset="55%" className="sl-stop-b" />
            <stop offset="100%" className="sl-stop-c" />
          </linearGradient>
        </defs>
      </svg>
      <Shape moving={moving} start={SIDE_START} end={SIDE_END} gloss={SIDE_GLOSS} className="sl-curve-side"
             fillId={fillId} />
      <Shape moving={moving} start={BAND_START} end={BAND_END} className="sl-curve-band" fillId={fillId} />
      {SPHERES.map((s) => (
        <motion.span key={s.key} className={`sl-sphere sl-sphere-${s.key}`} data-part="sphere"
                     initial={moving ? { opacity: 0, scale: 0.6 } : false} animate={{ opacity: 1, scale: 1 }}
                     transition={{ duration: 0.55, delay: s.delay, ease: EASE }}>
          {moving ? (
            <motion.span className="sl-ball"
                         animate={{ transform: ['translate3d(0px, 0px, 0)',
                           `translate3d(${s.drift[0]}px, ${s.drift[1]}px, 0)`, 'translate3d(0px, 0px, 0)'] }}
                         transition={{ duration: s.seconds, ease: 'easeInOut', repeat: Infinity, delay: 1 }} />
          ) : (
            <span className="sl-ball" />
          )}
        </motion.span>
      ))}
    </div>
  )
}
