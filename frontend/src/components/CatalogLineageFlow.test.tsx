// 22-Dec owner: the Data Catalog lineage in the shared React Flow diagram - under a chat answer (compact, "Open full
// size") and full size on /catalog/lineage. Cards, start, red counts, amber "Affected", Backward / Forward / Both, the
// side panel with columns and rules, "more" loading the next steps, re-centre, states and the UI wording rule.
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { CatalogColumnLineage } from '../catalogTypes'
import { parseRoute } from '../router'
import { COLUMN_LINEAGE, CATALOG_REPLIES, columnLineageUrl, fqn } from '../test/catalogReplies'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { useFakeReactFlow } from '../test/fakeReactFlow'
import { renderAt } from '../test/render'
import CatalogLineageFlow from './CatalogLineageFlow'
import CatalogLineagePage from './CatalogLineagePage'

useFakeReactFlow()

const BANNED = /\b(demo|simulated|synthetic|sample data|generated|real data)\b/i
const FILE = 'consumer_goods_files.sales_2026.xlsx'
const PAGE = 'powerbi_pbit_consumer_goods.Sales Overview'
const card = (id: string) => document.querySelector(`[data-flow-card="${CSS.escape(id)}"]`) as HTMLElement | null
const nodeOf = (id: string) => card(id)!.closest('.react-flow__node') as HTMLElement

function show(replies: Replies = {}, props: Partial<Parameters<typeof CatalogLineageFlow>[0]> = {}) {
  const fetch = fakeFetch({ ...CATALOG_REPLIES, ...replies })
  renderAt('/catalog?view=chat', <CatalogLineageFlow fqn={fqn('FCT_SALES')} compact {...props} />)
  return fetch
}

describe('Data Catalog lineage diagram', () => {
  it('draws every item as a card in its stage, the start highlighted, problems red and amber', async () => {
    show()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    for (const n of COLUMN_LINEAGE.nodes) expect(card(n.fqn)).not.toBeNull()
    expect(card(fqn('FCT_SALES'))).toHaveAttribute('data-flow-start', 'true')
    expect(card(fqn('FCT_SALES'))).toHaveAttribute('data-flow-status', 'failed')
    expect(within(card(fqn('FCT_SALES'))!).getByText('2 failed rules')).toHaveAttribute('data-flow-count', '2')
    expect(card(PAGE)).toHaveAttribute('data-flow-status', 'warning')
    expect(within(card(PAGE)!).getByText('Affected')).toBeInTheDocument()
    expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-status', 'normal')
    const stages = [...document.querySelectorAll('[data-flow-stage]')].map((s) => s.getAttribute('data-flow-stage'))
    expect(stages).toEqual(['Files', 'Bronze', 'Pipelines', 'Silver', 'Gold', 'Power BI'])
    const legend = screen.getByRole('list', { name: 'Legend' })
    expect(legend).toHaveTextContent('OpenMetadata link')
    expect(legend).toHaveTextContent('Matched by column name only')
    expect(legend).toHaveTextContent('Affected - gets data from a failed item')
    expect(screen.getByRole('link', { name: 'Open full size' })).toHaveAttribute('href', `/catalog/lineage?fqn=${encodeURIComponent(fqn('FCT_SALES'))}`)
    expect(document.body.textContent).not.toMatch(BANNED)
  })

  it('Backward shows where it came from, Forward where it went', async () => {
    show()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Backward' }))
    await waitFor(() => expect(card(PAGE)).toBeNull())
    expect(card(FILE)).not.toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Forward' }))
    await waitFor(() => expect(card(FILE)).toBeNull())
    expect(card(PAGE)).not.toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Both' }))
    await waitFor(() => expect(card(FILE)).not.toBeNull())
  })

  it('a click opens the side panel and the card with its columns; a rule opens its failed records', async () => {
    show()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    fireEvent.click(nodeOf(fqn('FCT_SALES')))
    const panel = await screen.findByRole('complementary', { name: 'Details of FCT_SALES' })
    expect(within(panel).getByText('Failed rules')).toBeInTheDocument()
    expect(panel.querySelector('[data-panel-column="QUANTITY"]')).toHaveTextContent('R003')
    await waitFor(() => expect(card(fqn('FCT_SALES'))).toHaveAttribute('data-flow-open', 'true'))
    expect(card(fqn('FCT_SALES'))!.querySelector('[data-flow-port="QUANTITY"]')).toHaveAttribute('data-flow-status', 'failed')
    fireEvent.click(within(panel).getAllByRole('button').find((b) => b.textContent?.includes('R003'))!)
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('re-centres on a table (double-click or the panel button)', async () => {
    const fetch = show()
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).not.toBeNull())
    fireEvent.doubleClick(nodeOf(fqn('SLV_SALES_CLEAN')))
    await waitFor(() => expect(callsTo(fetch, columnLineageUrl(fqn('SLV_SALES_CLEAN')), 'GET')).toHaveLength(1))
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-start', 'true'))
    fireEvent.click(nodeOf(fqn('BRZ_SALES')))
    fireEvent.click(await screen.findByRole('button', { name: 'Centre the lineage here' }))
    await waitFor(() => expect(callsTo(fetch, columnLineageUrl(fqn('BRZ_SALES')), 'GET')).toHaveLength(1))
  })

  it('"more" on an edge card loads the next steps', async () => {
    const withMore: CatalogColumnLineage = { ...COLUMN_LINEAGE, nodes: COLUMN_LINEAGE.nodes.map((n) => (n.fqn === FILE ? { ...n, more_upstream: true } : n)) }
    const next: CatalogColumnLineage = {
      ...COLUMN_LINEAGE, center: FILE,
      nodes: [{ ...COLUMN_LINEAGE.nodes.find((n) => n.fqn === FILE)! },
        { id: 'src.drop', fqn: 'src.drop', name: 'sftp drop', type: 'container', layer: 'files', service: 'src', centrable: false, failed: false, table_rules: [], columns: [] }],
      node_edges: [{ from: 'src.drop', to: FILE, failed: false }], column_edges: [], notes: [],
    }
    const fetch = show({
      [columnLineageUrl(fqn('FCT_SALES'))]: { body: withMore },
      [`/api/catalog/column-lineage/${encodeURIComponent(FILE)}?type=container`]: { body: next },
    })
    const more = await screen.findByRole('button', { name: 'Load the steps before sales_2026.xlsx' })
    fireEvent.click(more)
    await waitFor(() => expect(card('src.drop')).not.toBeNull())
    expect(callsTo(fetch, `/api/catalog/column-lineage/${encodeURIComponent(FILE)}?type=container`, 'GET')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Load the steps before sales_2026.xlsx' })).toBeNull()
  })

  it('says when a link is missing, and when the catalog cannot be read', async () => {
    const alone: CatalogColumnLineage = { ...COLUMN_LINEAGE, nodes: COLUMN_LINEAGE.nodes.filter((n) => n.fqn === fqn('FCT_SALES')), node_edges: [], column_edges: [] }
    show({ [columnLineageUrl(fqn('FCT_SALES'))]: { body: alone } })
    expect(await screen.findByText('The catalog has no link for FCT_SALES.')).toBeInTheDocument()
  })

  it('not connected and errors are "Data unavailable" with the reason', async () => {
    show({ [columnLineageUrl(fqn('FCT_SALES'))]: { body: { connected: false, state: 'not_connected', error: 'The data catalog is not connected yet.', center: null, nodes: [], node_edges: [], column_edges: [] } } })
    expect(await screen.findByText(/Data unavailable - The data catalog is not connected yet\./)).toBeInTheDocument()
  })
})

describe('Data Catalog lineage full size', () => {
  it('has its own address and page', async () => {
    expect(parseRoute('/catalog/lineage', `?fqn=${encodeURIComponent(fqn('FCT_SALES'))}`)).toEqual({ kind: 'catalogLineage', fqn: fqn('FCT_SALES'), type: 'table' })
    fakeFetch(CATALOG_REPLIES)
    renderAt(`/catalog/lineage?fqn=${encodeURIComponent(fqn('FCT_SALES'))}`, <CatalogLineagePage fqn={fqn('FCT_SALES')} type="table" />)
    expect(screen.getByRole('heading', { name: 'Lineage of FCT_SALES' })).toBeInTheDocument()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    expect(screen.queryByRole('link', { name: 'Open full size' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Fit to screen' })).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(BANNED)
  })
})
