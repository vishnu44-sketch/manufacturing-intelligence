// 10-Dec: the Knowledge graph draws every tree with GET /api/graph/path (the path's steps as filters). The graph
// tests keep their one-node replies (GET /api/graph/node, still asked for a card's own details in the panel) and
// serve each one as its one-step path too - the node on its own, the same tree; a longer path is given by the test.
import type { Replies } from './fakeFetch'

/** The address the page asks for the tree of these steps ('customer:3680', ...) in a period. */
export function pathUrl(steps: string[], fy = ''): string {
  const search = new URLSearchParams()
  if (fy) search.set('fy', fy)
  search.set('limit', '25')
  for (const step of steps) search.append('step', step)
  return `/api/graph/path?${search.toString()}`
}

const NODE_URL = /^\/api\/graph\/node\?type=(\w+)&id=([^&]+)(?:&fy=(\d+))?&limit=25$/

/** The replies with every one-node reply also as its one-step path (a path reply given already is kept). */
export function withPaths(replies: Replies): Replies {
  const all: Replies = { ...replies }
  for (const [url, reply] of Object.entries(replies)) {
    const found = NODE_URL.exec(url)
    if (!found) continue
    const path = pathUrl([`${found[1]}:${decodeURIComponent(found[2])}`], found[3] ?? '')
    if (!(path in all)) all[path] = reply
  }
  return all
}

/** 17-Dec: the address the page asks for the guided chain of these steps (GET /api/graph/lifecycle). */
export function lifecycleUrl(steps: string[]): string {
  const search = new URLSearchParams()
  for (const step of steps) search.append('step', step)
  return `/api/graph/lifecycle?${search.toString()}`
}

/** 17-Dec: the page draws every card's chain with GET /api/graph/lifecycle. The tests of the drawing itself (the 3D
 *  view's discs, cards, layout, zoom ...) keep their replies: each path reply of no FY is served for the same steps
 *  as a chain reply in the shape of a document page's own links (mode 'document': every link drawn as it is, a
 *  click on a card a new chain from it) - the drawing is the same as before. */
export function withChains(replies: Replies): Replies {
  const all: Replies = { ...replies }
  for (const [url, reply] of Object.entries(withPaths(replies))) {
    if (!url.startsWith('/api/graph/path?') || typeof reply === 'function') continue
    const search = new URLSearchParams(url.slice(url.indexOf('?')))
    if (search.get('fy')) continue
    const chain = lifecycleUrl(search.getAll('step'))
    if (chain in all) continue
    const body = reply.body as Record<string, unknown>
    all[chain] = { ...reply, body: { ...body, mode: 'document', stages: [], stage_index: 0, next_band: null, reason: null, top_facts: [] } }
  }
  return all
}
