// 22-Dec owner: the Data Catalog lineage in the shared React Flow diagram - under a chat answer (compact, "Open full
// size") and full size on /catalog/lineage. Cards, start, red counts, amber "Affected", Backward / Forward / Both, the
// rule codes on the cards opening the failed records, the full-screen page, "more" loading the next steps, re-centre, states and the UI wording rule.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { CatalogColumnLineage } from '../catalogTypes'
import { parseRoute } from '../router'
import { COLUMN_LINEAGE, CATALOG_REPLIES, R003, columnLineageUrl, fqn } from '../test/catalogReplies'
import { type Replies, callsTo, fakeFetch } from '../test/fakeFetch'
import { useFakeReactFlow } from '../test/fakeReactFlow'
import { ASHA, renderAt } from '../test/render'
import App from '../App'
import CatalogLineageFlow from './CatalogLineageFlow'
import CatalogLineagePage from './CatalogLineagePage'

useFakeReactFlow()

const BANNED = /\b(demo|simulated|synthetic|sample data|generated|real data)\b/i
const FILE = 'consumer_goods_files.sales_2026.xlsx'
const PAGE = 'powerbi_pbit_consumer_goods.Sales Overview'
const PIPE = 'airflow_consumer_goods.consumer_goods_pipeline'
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

  it('a click opens or closes the card\'s columns (no side panel); the rule code and the count open the failed records', async () => {
    show()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    const wasOpen = card(fqn('FCT_SALES'))!.getAttribute('data-flow-open') === 'true'
    if (wasOpen) { fireEvent.click(nodeOf(fqn('FCT_SALES'))); await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toHaveAttribute('data-flow-open')) }
    fireEvent.click(nodeOf(fqn('FCT_SALES')))
    await waitFor(() => expect(card(fqn('FCT_SALES'))).toHaveAttribute('data-flow-open', 'true'))
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(document.querySelector('[data-flow-panel]')).toBeNull()
    expect(card(fqn('FCT_SALES'))!.querySelector('[data-flow-port="QUANTITY"]')).toHaveAttribute('data-flow-status', 'failed')
    fireEvent.click(within(card(fqn('FCT_SALES'))!).getByRole('button', { name: 'R003 on QUANTITY: show the failed records' }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(card(fqn('FCT_SALES'))!.querySelector('button[data-flow-count]')!)
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    fireEvent.click(nodeOf(fqn('FCT_SALES')))
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toHaveAttribute('data-flow-open'))
  })

  it('re-centres on a table with a double-click', async () => {
    const fetch = show()
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).not.toBeNull())
    fireEvent.doubleClick(nodeOf(fqn('SLV_SALES_CLEAN')))
    await waitFor(() => expect(callsTo(fetch, columnLineageUrl(fqn('SLV_SALES_CLEAN')), 'GET')).toHaveLength(1))
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-start', 'true'))
    fireEvent.doubleClick(nodeOf(fqn('BRZ_SALES')))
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
    // 22-Dec owner (2): the legend waits behind a "Legend" button
    expect(screen.queryByRole('list', { name: 'Legend' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Legend' }))
    expect(screen.getByRole('list', { name: 'Legend' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Legend' }))
    expect(screen.queryByRole('list', { name: 'Legend' })).toBeNull()
  })

  it('fills the whole screen: no sidebar, top bar or page robot around it', async () => {
    fakeFetch({ ...CATALOG_REPLIES, '/api/me': { body: ASHA } })
    window.history.pushState(null, '', `/catalog/lineage?fqn=${encodeURIComponent(fqn('FCT_SALES'))}`)
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Lineage of FCT_SALES' })).toBeInTheDocument()
    expect(document.querySelector('[data-full-screen]')).not.toBeNull()
    expect(screen.queryByRole('navigation', { name: 'Main menu' })).toBeNull()
    expect(document.querySelector('.mi-shell')).toBeNull()
    expect(document.querySelector('[data-page-help-panel]')).toBeNull()
    await waitFor(() => expect(card(fqn('FCT_SALES'))).not.toBeNull())
    window.history.pushState(null, '', '/')
  })
})

// 22-Dec owner (2): the failed column is followed downstream in red through every table; cards drag on their own;
// hovering a column lights its whole lineage.
// The rule failed on BRZ_SALES.QTY: it goes on to SLV_SALES_CLEAN.QUANTITY -> FCT_SALES.QUANTITY -> the page's Total Quantity.
const RED: CatalogColumnLineage = {
  ...COLUMN_LINEAGE,
  nodes: COLUMN_LINEAGE.nodes.map((n) => {
    if (n.fqn === fqn('BRZ_SALES')) return { ...n, failed: true, columns: n.columns.map((c) => (c.name === 'QTY' ? { ...c, failed: true, rules: [R003] } : c)) }
    if (n.fqn === fqn('FCT_SALES')) return { ...n, failed: false, affected: true, table_rules: [], columns: n.columns.map((c) => ({ ...c, failed: false, rules: [] })) }
    if (n.fqn === fqn('SLV_SALES_CLEAN')) return { ...n, affected: true }
    return n
  }),
}
/** A mouse event the drag code can follow (d3-drag reads event.view, which jsdom leaves empty from fireEvent). */
function mouse(target: EventTarget, type: string, x: number, y: number) {
  const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0 })
  Object.defineProperty(e, 'view', { value: window })
  act(() => { target.dispatchEvent(e) })
}
const edge = (id: string) => [...document.querySelectorAll('[data-flow-edge]')].find((e) => e.getAttribute('data-flow-edge') === id) ?? null
const port = (id: string, name: string) => card(id)?.querySelector(`[data-flow-port="${CSS.escape(name)}"]`) as HTMLElement | null

describe('Data Catalog lineage: the failed column in red, drag, column hover', () => {
  function showFull(body: CatalogColumnLineage = RED) {
    fakeFetch({ ...CATALOG_REPLIES, [columnLineageUrl(fqn('FCT_SALES'))]: { body } })
    renderAt('/catalog/lineage', <CatalogLineageFlow fqn={fqn('FCT_SALES')} />)
  }

  it('the failed column is red in every table downstream; the cards keep "Affected"; the legend says so', async () => {
    showFull()
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-open', 'true'))
    expect(port(fqn('BRZ_SALES'), 'QTY')).toHaveAttribute('data-flow-status', 'failed')
    expect(port(fqn('SLV_SALES_CLEAN'), 'QUANTITY')).toHaveAttribute('data-flow-red', 'true')
    expect(port(fqn('FCT_SALES'), 'QUANTITY')).toHaveAttribute('data-flow-red', 'true')
    expect(port(PAGE, 'Total Quantity')).toHaveAttribute('data-flow-red', 'true')
    expect(port(fqn('SLV_SALES_CLEAN'), 'ORDER_ID')).not.toHaveAttribute('data-flow-red')
    expect(port(fqn('FCT_SALES'), 'QUANTITY')).toHaveAttribute('data-flow-status', 'normal') // carries it, did not fail
    expect(card(FILE)).not.toHaveAttribute('data-flow-open') // upstream of the failed column: not red
    expect(within(card(fqn('SLV_SALES_CLEAN'))!).getByText('Affected')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Legend' })).toHaveTextContent('Red: carries a column that failed a rule')
    // the lines: table to table and column to column on the red path are red (and flow), the others keep their colour
    await waitFor(() => expect(edge(`${fqn('SLV_SALES_CLEAN')}>${fqn('FCT_SALES')}`)).not.toBeNull())
    expect(edge(`${fqn('SLV_SALES_CLEAN')}>${fqn('FCT_SALES')}`)).toHaveAttribute('data-flow-red', 'true')
    expect(edge(`${fqn('FCT_SALES')}>${PAGE}`)).toHaveAttribute('data-flow-red', 'true')
    expect(edge(`${FILE}>${fqn('BRZ_SALES')}`)).not.toHaveAttribute('data-flow-red')
    expect(edge(`${fqn('BRZ_SALES')}|QTY>${fqn('SLV_SALES_CLEAN')}|QUANTITY`)).toHaveAttribute('data-flow-red', 'true')
    expect(edge(`${fqn('BRZ_SALES')}|QTY>${fqn('SLV_SALES_CLEAN')}|QUANTITY`)!.querySelector('.lineage-flow-dash')).not.toBeNull()
    expect(edge(`${fqn('SLV_SALES_CLEAN')}|REGION>${fqn('FCT_SALES')}|REGION`)).not.toHaveAttribute('data-flow-red')
    expect(document.body.textContent).not.toMatch(BANNED)
  })

  it('compact: a folded card names its red column', async () => {
    show({ [columnLineageUrl(fqn('FCT_SALES'))]: { body: RED } })
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).not.toBeNull())
    expect(card(fqn('SLV_SALES_CLEAN'))).not.toHaveAttribute('data-flow-open')
    expect(card(fqn('SLV_SALES_CLEAN'))!.querySelector('[data-flow-red-columns]')).toHaveTextContent('QUANTITY')
    expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-red', 'true')
    expect(card(FILE)).not.toHaveAttribute('data-flow-red')
  })

  it('hovering a column lights its lineage in every table, the rest dimmed; leaving it restores the view', async () => {
    showFull()
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).toHaveAttribute('data-flow-open', 'true'))
    fireEvent.mouseEnter(port(fqn('SLV_SALES_CLEAN'), 'REGION')!)
    await waitFor(() => expect(port(fqn('SLV_SALES_CLEAN'), 'REGION')).toHaveAttribute('data-flow-on', 'true'))
    expect(port(fqn('BRZ_SALES'), 'REGION')).toHaveAttribute('data-flow-on', 'true')
    expect(port(fqn('FCT_SALES'), 'REGION')).toHaveAttribute('data-flow-on', 'true')
    expect(port(PAGE, 'Region')).toHaveAttribute('data-flow-on', 'true')
    expect(port(fqn('FCT_SALES'), 'QUANTITY')).toHaveAttribute('data-flow-on', 'false')
    expect(card(FILE)).not.toHaveAttribute('data-flow-dim') // its Region feeds BRZ_SALES.REGION
    expect(card(PIPE)).toHaveAttribute('data-flow-dim', 'true')
    expect(edge(`${fqn('SLV_SALES_CLEAN')}|REGION>${fqn('FCT_SALES')}|REGION`)).toHaveAttribute('data-flow-on', 'true')
    expect(edge(`${fqn('SLV_SALES_CLEAN')}|QUANTITY>${fqn('FCT_SALES')}|QUANTITY`)).toHaveAttribute('data-flow-on', 'false')
    expect(edge(`${fqn('SLV_SALES_CLEAN')}|REGION>${fqn('FCT_SALES')}|REGION`)!.querySelector('.lineage-flow-dash')).not.toBeNull()
    fireEvent.mouseLeave(port(fqn('SLV_SALES_CLEAN'), 'REGION')!)
    await waitFor(() => expect(port(fqn('FCT_SALES'), 'REGION')).not.toHaveAttribute('data-flow-on'))
    expect(card(PIPE)).not.toHaveAttribute('data-flow-dim')
  })

  it('a card drags on its own and keeps its place; Reset layout puts it back', async () => {
    showFull()
    await waitFor(() => expect(card(fqn('SLV_SALES_CLEAN'))).not.toBeNull())
    const reset = screen.getByRole('button', { name: 'Reset layout' })
    expect(reset).toBeDisabled()
    const node = nodeOf(fqn('SLV_SALES_CLEAN'))
    const other = nodeOf(fqn('BRZ_SALES'))
    const before = node.style.transform
    const otherBefore = other.style.transform
    mouse(node, 'mousedown', 10, 10)
    mouse(window, 'mousemove', 60, 90)
    mouse(window, 'mousemove', 110, 170)
    mouse(window, 'mouseup', 110, 170)
    await waitFor(() => expect(nodeOf(fqn('SLV_SALES_CLEAN')).style.transform).not.toBe(before))
    expect(nodeOf(fqn('BRZ_SALES')).style.transform).toBe(otherBefore)
    expect(screen.queryByRole('complementary')).toBeNull() // a drag is not a click
    expect(reset).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Show columns' })) // the cards change, the dragged place stays
    const moved = nodeOf(fqn('SLV_SALES_CLEAN')).style.transform
    await waitFor(() => expect(screen.getByRole('button', { name: 'Hide columns' })).toBeInTheDocument())
    expect(nodeOf(fqn('SLV_SALES_CLEAN')).style.transform).toBe(moved)
    fireEvent.click(reset)
    await waitFor(() => expect(nodeOf(fqn('SLV_SALES_CLEAN')).style.transform).toBe(before))
    expect(reset).toBeDisabled()
  })
})
