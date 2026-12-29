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

/** The replies with every one-node reply also as its one-step path and as its connections (one given already is kept). */
export function withPaths(replies: Replies): Replies {
  const all: Replies = { ...replies }
  for (const [url, reply] of Object.entries(replies)) {
    const found = NODE_URL.exec(url)
    if (!found) continue
    const path = pathUrl([`${found[1]}:${decodeURIComponent(found[2])}`], found[3] ?? '')
    if (!(path in all)) all[path] = reply
    if (!found[3] && !(`${url}&connections=1` in all)) all[`${url}&connections=1`] = reply
  }
  return all
}

/** 28-Dec: the address the page asks for a card's connections (GET /api/graph/node?connections=1); only: of these cards. */
export function connectionsUrl(id: string, only: string[] = []): string {
  const [type, ...key] = id.split(':')
  return `/api/graph/node?${new URLSearchParams({ type, id: key.join(':'), limit: '25', connections: '1' }).toString()}${only.map((one) => `&${new URLSearchParams({ only: one })}`).join('')}`
}
