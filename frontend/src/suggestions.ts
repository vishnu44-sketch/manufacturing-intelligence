// 10-Dec: the AI's questions of the day (GET /api/suggestions, portal/suggestions.py) - the Assistant's starter cards
// and ML questions and the ML Dashboard's "Ask about this". None is written in the code: before the AI made any
// the places that show them stay empty. Read once per page load; when today's are still being made (making) it asks
// once more a little later.
import { useEffect, useState } from 'react'

import { AuthError, api } from './api'
import type { Suggestions } from './types'

export const AGAIN_MS = 12_000 // today's are made in the background: ask again once after this

let once: Promise<Suggestions | null> | null = null
export function forgetSuggestions() { once = null } // tests

function read(): Promise<Suggestions | null> {
  once ??= api.suggestions().catch((err) => {
    once = null
    if (err instanceof AuthError) throw err
    return null
  })
  return once
}

/** The day's questions (null while reading, or when they cannot be read). */
export function useSuggestions(): Suggestions | null {
  const [data, setData] = useState<Suggestions | null>(null)
  useEffect(() => {
    let live = true
    let timer = 0
    read().then((reply) => {
      if (!live) return
      setData(reply)
      if (reply?.making && !reply.fresh) {
        timer = window.setTimeout(() => {
          once = null
          read().then((later) => { if (live && later) setData(later) }).catch(() => {})
        }, AGAIN_MS)
      }
    }).catch(() => {})
    return () => { live = false; window.clearTimeout(timer) }
  }, [])
  return data
}
