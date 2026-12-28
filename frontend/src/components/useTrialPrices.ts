// 28-Dec (owner: "edit a price and see the estimate change, it must not be stored"): the trial prices of a whole pump.
// useTrialPrices() gives the pump to show: the saved one, or the server's reply worked out with the prices the person
// tries (POST /api/cost/pumps/<id>/trial, which stores nothing). The prices live in this browser tab only: sessionStorage,
// a key per user and pump, {seq: {unit_price} | {own_rate_inr_kg}}; blocked storage = kept in memory while the app is open.
// A price is kept only once the server took it. A saved change works the trial out again; a trial that no longer fits the
// part (Make / Buy, item or material changed, part gone) is dropped and the page says so. The newest call wins.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { ApiError, AuthError, problemText } from '../api'
import { costApi } from '../costApi'
import type { CostPump, CostPumpPart, CostPumpPartReply, CostTrialPrice } from '../costTypes'

export type TrialPrices = Record<string, CostTrialPrice>

// ------------------------------------------------------------------------------------------------ kept in this tab

const memory = new Map<string, TrialPrices>() // only what sessionStorage would not take
export const trialKey = (user: string, id: number) => `mi.trialPrices.${user}.${id}`

function readPrices(key: string): TrialPrices {
  const kept = memory.get(key)
  if (kept) return kept
  try {
    const raw: unknown = JSON.parse(window.sessionStorage.getItem(key) ?? '{}')
    const found: TrialPrices = {}
    for (const [seq, price] of Object.entries(raw ?? {}) as [string, CostTrialPrice | null][]) {
      const field = (['unit_price', 'own_rate_inr_kg'] as const).find((f) => Number.isFinite(price?.[f]))
      if (/^\d+$/.test(seq) && field) found[seq] = { [field]: price![field] }
    }
    return found
  } catch {
    return {}
  }
}

function keepPrices(key: string, prices: TrialPrices): void {
  memory.delete(key)
  try {
    if (Object.keys(prices).length) window.sessionStorage.setItem(key, JSON.stringify(prices))
    else window.sessionStorage.removeItem(key)
  } catch {
    memory.set(key, prices)
  }
}

// ------------------------------------------------------------------------------------------------ which trials still fit

/** Why a trial price is not right for the part any more; '' = it still fits. `was` = the part before the saved change. */
function misfit(price: CostTrialPrice, part: CostPumpPart | undefined, was: CostPumpPart | undefined): string {
  if (!part) return 'the part is not in this pump any more'
  if (price.unit_price != null && part.make_or_buy !== 'buy') return 'it is not a bought part any more'
  if (price.own_rate_inr_kg != null && part.make_or_buy !== 'make') return 'it is not a made part any more'
  if (was && (was.item?.code ?? '') !== (part.item?.code ?? '')) return 'it is another item now'
  if (was && price.own_rate_inr_kg != null && was.material_grade !== part.material_grade) return 'it has another material now'
  return ''
}

function fitting(prices: TrialPrices, before: CostPump | null, now: CostPump) {
  const next: TrialPrices = {}
  const dropped: string[] = []
  for (const [seq, price] of Object.entries(prices)) {
    const find = (pump: CostPump | null) => pump?.parts.find((p) => p.seq === Number(seq))
    const why = misfit(price, find(now), find(before))
    if (why) dropped.push(`Trial price of ${find(now)?.name ?? find(before)?.name ?? `part ${seq}`} removed: ${why}.`)
    else next[seq] = price
  }
  return { next, dropped: dropped.join(' ') }
}

// ------------------------------------------------------------------------------------------------ the hook

interface Good { saved: CostPump; pump: CostPump; part: CostPumpPartReply | null }

export interface Trials {
  pump: CostPump | null // the pump to show
  part: CostPumpPartReply | null // the open part's page with its trial price; null = it has none (or is being read)
  count: number // parts with a trial price
  busy: boolean
  error: { seq: number | null; text: string } | null // seq = the part whose new price was not taken; null = working it out again failed
  dropped: string // what a saved change removed, in one line
  setTrial: (seq: number, price: CostTrialPrice) => Promise<boolean> // true = taken
  removeTrial: (seq: number) => Promise<boolean>
  reset: () => void
  retry: () => void
}

const failure = (err: unknown) => (err instanceof ApiError && (err.status === 404 || err.status === 405)
  ? 'Trying a price does not work on this server yet.' : problemText(err, 'The trial price could not be worked out - please try again.'))

/** saved = the pump as the server has it (null while it is read); seq = the part whose page is open. */
export function useTrialPrices(user: string, id: number, saved: CostPump | null, seq?: number): Trials {
  const key = trialKey(user, id)
  const [prices, setPrices] = useState(() => readPrices(key))
  const [good, setGood] = useState<Good | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Trials['error']>(null)
  const [dropped, setDropped] = useState('')
  const kept = useRef(prices) // the prices the server took
  const wanted = useRef(prices) // with the one being asked
  const last = useRef<Good | null>(null)
  const before = useRef<CostPump | null>(null)
  const turn = useRef(0)

  const keep = useCallback((next: TrialPrices) => { kept.current = next; keepPrices(key, next); setPrices(next) }, [key])
  const show = useCallback((next: Good | null) => { last.current = next; setGood(next) }, [])

  const ask = useCallback(async (next: TrialPrices, base: CostPump, part?: number, trying: number | null = null): Promise<boolean> => {
    const mine = ++turn.current
    wanted.current = next
    if (!Object.keys(next).length) {
      keep(next)
      show(null)
      setBusy(false)
      return true
    }
    setBusy(true)
    let taken = false
    try {
      const reply = await costApi.tryPrices(id, Object.entries(next).map(([n, price]) => ({ seq: Number(n), ...price })), part)
      if (mine !== turn.current) return false // a newer one is on its way
      const { part: page, ...pump } = reply
      keep(next)
      // the same size and items as before, so nothing that depends on them alone is drawn again
      show({ saved: base, pump: { ...pump, size_mm: base.size_mm, items: base.items }, part: page ?? null })
      taken = true
    } catch (err) {
      if (mine !== turn.current) return false
      wanted.current = kept.current
      if (!(err instanceof AuthError)) setError({ seq: trying, text: failure(err) })
      if (last.current && last.current.saved !== base) { // worked out from a pump that has changed since
        show(null)
        if (next !== kept.current) return ask(kept.current, base, part).then(() => false)
      }
    }
    setBusy(false)
    return taken
  }, [id, keep, show])

  // the first reading, a saved change, or another part's page
  const tried = seq != null && !!prices[seq]
  useEffect(() => {
    if (!saved) return
    const was = before.current
    before.current = saved
    const now = fitting(wanted.current, was, saved)
    if (now.dropped) {
      setDropped(now.dropped)
      keep(fitting(kept.current, was, saved).next)
    }
    const page = seq != null && now.next[seq] ? seq : undefined
    const current = last.current?.saved === saved && !now.dropped && (page == null || last.current.part?.part.seq === page)
    if (current || (!now.dropped && !Object.keys(now.next).length)) return
    setError(null)
    void ask(now.next, saved, page)
  }, [saved, seq, tried, ask, keep])
  useEffect(() => () => { turn.current += 1 }, []) // a reply after the page is gone changes nothing

  const change = (next: TrialPrices, trying: number | null = null) => {
    if (!saved) return Promise.resolve(false)
    setError(null)
    setDropped('')
    return ask(next, saved, seq != null && next[seq] ? seq : undefined, trying)
  }
  return {
    pump: good?.pump ?? saved,
    part: tried && good?.part?.part.seq === seq ? good!.part : null,
    count: Object.keys(prices).length, busy, error, dropped,
    setTrial: (n, price) => change({ ...wanted.current, [n]: price }, n),
    removeTrial: (n) => change(Object.fromEntries(Object.entries(wanted.current).filter(([one]) => one !== String(n)))),
    reset: () => { void change({}) },
    retry: () => { void change(wanted.current) },
  }
}

// ------------------------------------------------------------------------------------------------ for the page's pieces

export const TrialContext = createContext<Trials | null>(null)
/** The open pump's trial prices; null outside a pump's page. */
export const useTrials = () => useContext(TrialContext)
