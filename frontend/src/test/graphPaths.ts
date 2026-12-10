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
