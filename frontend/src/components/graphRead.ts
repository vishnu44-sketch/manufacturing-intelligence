// 28-Dec: reads a card's connections (GET /api/graph/node?connections=1), or one page of a list of them (a group, one of
// its lists, a text to find in it) - of the whole card, or only for the cards the user came through (viewKey) - and keeps the reply for this session (graphAcrossData.keepAcross).
import { api, problemText } from '../api'
import type { GraphNodeReply } from '../types'
import { ACROSS_MOST, type AcrossPage, keepAcross, keptAcross, splitView } from './graphAcrossData'
import { splitId } from './graphData'

export const READ_LIMIT = 60_000 // ms: a read with no answer for this long ends in an error (Try again), never an endless wait
const SLOW_READ = 'This is taking too long - please try again.'
export const NOT_READ = 'The connections of this card could not be read - please try again.'

/** READ_LIMIT without an answer: an error (a late answer is still kept: Try again then has it at once). The same read
 *  asked twice: one request. */
const reading = new Map<string, Promise<GraphNodeReply>>()
export function readAcross(view: string, page?: AcrossPage): Promise<GraphNodeReply> {
  const kept = keptAcross(view, page)
  if (kept) return Promise.resolve(kept)
  const name = JSON.stringify([view, page])
  const now = reading.get(name)
  if (now) return now
  const { id, only } = splitView(view)
  const [type, key] = splitId(id)
  const asked = new Promise<GraphNodeReply>((resolve, reject) => {
    const slow = window.setTimeout(() => reject(new Error(SLOW_READ)), READ_LIMIT)
    api.graphConnections(type, key, ACROSS_MOST, page
      ? { band: page.band, category: page.key || undefined, offset: page.offset || undefined, q: page.q || undefined, only } : { only })
      .then((answer) => {
        keepAcross(view, answer, page)
        resolve(answer)
      }, reject)
      .finally(() => window.clearTimeout(slow))
  }).finally(() => reading.delete(name))
  reading.set(name, asked)
  return asked
}

export const failWords = (err: unknown, words = NOT_READ) => (err instanceof Error && err.message === SLOW_READ ? SLOW_READ : problemText(err, words))
