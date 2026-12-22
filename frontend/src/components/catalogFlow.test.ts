// 22-Dec: the Data Catalog lineage for the shared diagram - stages, card facts, red counts, amber "Affected", solid vs
// dashed column links, "more" and merging the next steps.
import { describe, expect, it } from 'vitest'
import type { CatalogColumnLineage } from '../catalogTypes'
import { COLUMN_LINEAGE, fqn } from '../test/catalogReplies'
import { catalogGraph, mergeLineage } from './catalogFlow'
import { failedPath, portKey } from './flow/flowModel'

const PAGE = 'powerbi_pbit_consumer_goods.Sales Overview'
const FILE = 'consumer_goods_files.sales_2026.xlsx'
const PIPE = 'airflow_consumer_goods.consumer_goods_pipeline'

describe('Data Catalog lineage as a diagram', () => {
  const g = catalogGraph(COLUMN_LINEAGE)
  const by = new Map(g.items.map((i) => [i.id, i]))

  it('stages in the order the data flows; a pipeline just after what feeds it', () => {
    expect(g.start).toBe(fqn('FCT_SALES'))
    expect(by.get(FILE)!.stage).toBe(0)
    expect(by.get(fqn('BRZ_SALES'))!.stage).toBe(1)
    expect(by.get(PIPE)!.stage).toBe(1.5)
    expect(by.get(fqn('SLV_SALES_CLEAN'))!.stage).toBe(2)
    expect(by.get(fqn('FCT_SALES'))!.stage).toBe(3)
    expect(by.get(PAGE)!.stage).toBe(4)
    expect(g.stages.find((s) => s.rank === 4)!.label).toBe('Power BI')
  })

  it('types, facts, the red count of failed rules and amber "Affected"', () => {
    const fct = by.get(fqn('FCT_SALES'))!
    expect(fct.type).toBe('table')
    expect(fct.status).toBe('failed')
    expect(fct.count).toEqual({ n: 2, text: '2 failed rules' })
    expect(fct.fact).toBe('3 columns')
    const page = by.get(PAGE)!
    expect(page.type).toBe('powerbi')
    expect(page.status).toBe('warning')
    expect(page.statusText).toBe('Affected')
    expect(page.count).toBeUndefined()
    expect(by.get(FILE)!.type).toBe('file')
    expect(by.get(FILE)!.fact).toBe('Excel file · 3 columns')
    expect(by.get(fqn('SLV_SALES_CLEAN'))!.status).toBe('normal')
    expect(fct.ports!.find((p) => p.id === 'QUANTITY')).toMatchObject({ status: 'failed', badges: ['R003'] })
  })

  it('item links are solid; column links are dashed only when matched by column name', () => {
    expect(g.links.every((l) => !l.dashed)).toBe(true)
    expect(g.links.find((l) => l.from === fqn('FCT_SALES'))!.status).toBe('failed')
    const dashed = g.portLinks.filter((l) => l.dashed)
    expect(dashed.map((l) => `${l.fromPort}>${l.toPort}`)).toEqual(['REGION>REGION'])
    expect(g.portLinks.find((l) => l.fromPort === 'QUANTITY' && l.to === PAGE)!.status).toBe('failed')
  })

  it('"more" on an edge card, and the next steps merged in', () => {
    const base: CatalogColumnLineage = {
      ...COLUMN_LINEAGE,
      nodes: COLUMN_LINEAGE.nodes.map((n) => (n.fqn === FILE ? { ...n, more_upstream: true } : n)),
    }
    expect(catalogGraph(base).items.find((i) => i.id === FILE)!.more).toEqual({ before: true, after: false })
    const extra: CatalogColumnLineage = {
      ...COLUMN_LINEAGE, center: FILE,
      nodes: [
        { ...COLUMN_LINEAGE.nodes.find((n) => n.fqn === FILE)!, more_upstream: false },
        { id: 'src.sftp', fqn: 'src.sftp', name: 'sftp drop', type: 'container', layer: 'files', service: 'src', centrable: false,
          failed: false, table_rules: [], columns: [], more_upstream: true },
      ],
      node_edges: [{ from: 'src.sftp', to: FILE, failed: false }],
      column_edges: [],
    }
    const merged = mergeLineage(base, extra, FILE, 'before')
    expect(merged.center).toBe(fqn('FCT_SALES'))
    expect(merged.nodes).toHaveLength(COLUMN_LINEAGE.nodes.length + 1)
    expect(merged.nodes.find((n) => n.fqn === FILE)!.more_upstream).toBe(false)
    expect(merged.nodes.find((n) => n.fqn === 'src.sftp')!.more_upstream).toBe(true)
    expect(merged.node_edges.filter((e) => e.from === 'src.sftp')).toHaveLength(1)
    // merging the same again adds nothing twice
    expect(mergeLineage(merged, extra, FILE, 'before').node_edges).toHaveLength(merged.node_edges.length)
  })

  it('a failed column is followed downstream: the rows that carry it are red (22-Dec owner)', () => {
    const red = failedPath(g)
    expect([...red.ports].sort()).toEqual([portKey(fqn('FCT_SALES'), 'QUANTITY'), portKey(PAGE, 'Total Quantity')].sort())
    expect(red.pairs).toEqual(new Set([`${fqn('FCT_SALES')}>${PAGE}`]))
  })
})
