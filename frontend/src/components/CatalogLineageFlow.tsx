// 22-Dec owner: the Data Catalog lineage in the shared diagram (flow/LineageFlow.tsx) - under a chat answer (compact,
// with "Open full size") and on its own page (/catalog/lineage, CatalogLineagePage.tsx). Reads the column lineage of the
// start (/api/catalog/column-lineage/<fqn>); "more" on an edge card reads that card's lineage and adds the next steps;
// double-click starts again from that table; a failed rule's code on a column (R003) opens its details and
// failed records (RuleDrawer). 22-Dec owner: no side panel.
import { useEffect, useMemo, useState } from 'react'
import { Skeleton } from '@/components/ui/skeleton'
import { AuthError, problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type { CatalogColumnLineage } from '../catalogTypes'
import { Link } from '../router'
import { RuleDrawer } from './CatalogDrawer'
import { CATALOG_LINE_LEGEND, CATALOG_RED_TEXT, CATALOG_TYPES, catalogGraph, failedRules, mergeLineage } from './catalogFlow'
import LineageFlow from './flow/LineageFlow'
import type { FlowItem } from './flow/flowModel'
import { Empty, ErrorBox } from './maintenanceParts'

export const lineagePageUrl = (fqn: string, type = 'table') =>
  `/catalog/lineage?fqn=${encodeURIComponent(fqn)}${type !== 'table' ? `&type=${encodeURIComponent(type)}` : ''}`

export default function CatalogLineageFlow({ fqn, type = 'table', compact = false, height, onStart, foldLegend = false, fullLink = compact }:
  { fqn: string; type?: string; compact?: boolean; height?: number; onStart?: (fqn: string, type: string) => void; foldLegend?: boolean
    fullLink?: boolean /* the "Open full size" link (the chat and the Overview) */ }) {
  const [start, setStart] = useState({ fqn, type })
  const [reply, setReply] = useState<CatalogColumnLineage | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  const [busy, setBusy] = useState<string | null>(null)
  const [moreError, setMoreError] = useState('')
  const [rule, setRule] = useState<{ fqn: string; title: string } | null>(null)

  useEffect(() => { setStart((now) => (now.fqn === fqn && now.type === type ? now : { fqn, type })) }, [fqn, type])
  useEffect(() => {
    let gone = false
    setReply(null)
    setError('')
    setMoreError('')
    catalogApi.columnLineage(start.fqn, start.type)
      .then((r) => { if (!gone) setReply(r) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(`Data unavailable - ${problemText(err, 'the lineage could not be read.')}`) })
    return () => { gone = true }
  }, [start, tries])

  const graph = useMemo(() => (reply?.connected && reply.nodes.length ? catalogGraph(reply) : null), [reply])

  function recentre(item: FlowItem) {
    const next = { fqn: item.id, type: item.meta?.type || 'table' }
    setStart(next)
    onStart?.(next.fqn, next.type)
  }

  async function more(item: FlowItem, way: 'before' | 'after') {
    if (!reply || busy) return
    setBusy(item.id)
    setMoreError('')
    try {
      const extra = await catalogApi.columnLineage(item.id, item.meta?.type || 'table')
      if (extra.connected) setReply((now) => (now ? mergeLineage(now, extra, item.id, way) : now))
      else setMoreError(`The next steps of ${item.label} could not be read - ${extra.error || 'the data catalog is not connected.'}`)
    } catch (err) {
      if (!(err instanceof AuthError)) setMoreError(`The next steps of ${item.label} could not be read - ${problemText(err, 'try again.')}`)
    } finally {
      setBusy(null)
    }
  }

  if (error) return <ErrorBox onRetry={() => setTries((n) => n + 1)}>{error}</ErrorBox>
  if (!reply) {
    return (
      <div data-catalog-flow-loading="" className="flex flex-col gap-2">
        <span className="sr-only" role="status">Loading the lineage…</span>
        <div className="flex gap-6 overflow-hidden rounded-xl border p-4" aria-hidden="true" style={{ height: height ?? (compact ? 400 : 640) }}>
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="flex w-[200px] flex-none flex-col justify-center gap-3">
              <Skeleton className="h-3 w-16 rounded" />
              <Skeleton className="h-16 w-full rounded-xl" />
              {i % 2 === 0 && <Skeleton className="h-16 w-full rounded-xl" />}
            </div>
          ))}
        </div>
      </div>
    )
  }
  if (!reply.connected) return <div data-catalog-flow-state={reply.state}><Empty>Data unavailable - {reply.error || 'the data catalog is not connected.'}</Empty></div>
  if (!graph) return <div data-catalog-flow-state="empty"><Empty>Data unavailable - the catalog has no lineage for this item yet.</Empty></div>

  const byFqn = new Map(reply.nodes.map((n) => [n.fqn, n]))
  return (
    <div className="flex flex-col gap-2" data-catalog-flow={graph.start}>
      {moreError && <p className="m-0 text-[12.5px] text-destructive" role="alert">{moreError}</p>}
      <LineageFlow key={graph.start} graph={graph} types={CATALOG_TYPES} compact={compact} height={height} foldLegend={foldLegend}
        statusText={{ failed: 'Failed rule (count in red)', warning: 'Affected - gets data from a failed item' }}
        lineLegend={CATALOG_LINE_LEGEND} redText={CATALOG_RED_TEXT} moreText="Load the steps" notes={reply.notes} busy={busy}
        onRecentre={recentre} onMore={(item, way) => void more(item, way)}
        toolbar={fullLink ? (
          <Link to={lineagePageUrl(start.fqn, start.type)} data-flow-full=""
            className="inline-flex h-8 items-center rounded-lg border bg-card px-2.5 text-xs font-semibold text-primary! hover:bg-accent">
            Open full size
          </Link>
        ) : null}
        onBadge={(item, _port, code) => {
          // 22-Dec owner: no side panel - a failed rule's code on a column opens its failed records
          const node = byFqn.get(item.id)
          const found = node ? failedRules(node).find((r) => r.code === code) : undefined
          if (found) setRule({ fqn: found.fqn, title: found.title })
        }}
        onCount={(item) => {
          // the card's "1 failed rule" chip: the whole-table rule first, else the first column rule
          const node = byFqn.get(item.id)
          const rules = node ? failedRules(node) : []
          const found = rules.find((r) => !r.column) ?? rules[0]
          if (found) setRule({ fqn: found.fqn, title: found.title })
        }} />
      {rule && (
        <RuleDrawer key={rule.fqn} fqn={rule.fqn} title={rule.title} onClose={() => setRule(null)}
          onLineage={(table) => { setRule(null); setStart({ fqn: table, type: 'table' }) }} />
      )}
    </div>
  )
}
