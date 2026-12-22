// 21-Dec: the Data Catalog page's API calls (/api/catalog/..., read-only GETs, no AI call). The shared request helper
// of api.ts does the cookies, the 401 (the Login page) and turns a 400 / 404 / 503 into an ApiError with the server's
// message (problemText shows it). A name is a fully qualified name (dots, maybe quotes): it is sent URL-encoded.
import { query, request } from './api'
import type {
  CatalogChatDetail, CatalogChatMessage, CatalogChatSummary, CatalogColumnLineage, CatalogConnectionCheck, CatalogConnectionState, CatalogLineage, CatalogOverview, CatalogQuality, CatalogRuleDetail, CatalogTableDetail, CatalogTables, RuleFilter,
} from './catalogTypes'

const name = (fqn: string) => encodeURIComponent(fqn)

export const catalogApi = {
  // services, tables by layer, rule pass / fail counts, the last pipeline run
  overview: () => request<CatalogOverview>('GET', '/api/catalog/overview'),
  // the data quality rules (all / failed / passed)
  quality: (status: RuleFilter = 'all') =>
    request<CatalogQuality>('GET', `/api/catalog/quality${query({ status: status === 'all' ? undefined : status })}`),
  // one rule: its result history and its failed records
  rule: (fqn: string) => request<CatalogRuleDetail>('GET', `/api/catalog/quality/${name(fqn)}`),
  // the tables: a search over names, descriptions and column names, and a layer
  tables: (by: { q?: string; layer?: string } = {}) =>
    request<CatalogTables>('GET', `/api/catalog/tables${query({ q: by.q?.trim() || undefined, layer: by.layer && by.layer !== 'all' ? by.layer : undefined })}`),
  // one table: columns, description, dbt SQL, its rules
  table: (fqn: string) => request<CatalogTableDetail>('GET', `/api/catalog/table/${name(fqn)}`),
  // the lineage around one entity (3 steps up and down)
  // the connection: every user reads whether it is set; admins test, save (checked first) or remove it
  connection: () => request<CatalogConnectionState>('GET', '/api/catalog/connection'),
  testConnection: (url: string, token: string) =>
    request<CatalogConnectionCheck>('POST', '/api/catalog/connection/test', { url, token }),
  saveConnection: (url: string, token: string) =>
    request<CatalogConnectionCheck & CatalogConnectionState>('POST', '/api/catalog/connection/save', { url, token }),
  removeConnection: () => request<CatalogConnectionState>('POST', '/api/catalog/connection/remove', {}),
  // the Chat tab's saved chats (each person's own): the list, one chat, save (a new one when id is null), delete
  chats: () => request<{ chats: CatalogChatSummary[] }>('GET', '/api/catalog/chats'),
  chat: (id: number) => request<CatalogChatDetail>('GET', `/api/catalog/chats/${id}`),
  saveChat: (id: number | null, messages: CatalogChatMessage[], suggestions: string[]) =>
    request<CatalogChatSummary>('POST', '/api/catalog/chats/save', { id, messages, suggestions }),
  deleteChat: (id: number) => request<{ deleted: boolean }>('POST', `/api/catalog/chats/${id}/delete`, {}),
  lineage: (fqn: string, type = 'table') =>
    request<CatalogLineage>('GET', `/api/catalog/lineage/${name(fqn)}${query({ type: type === 'table' ? undefined : type })}`),
  // the end-to-end column lineage of one table (files -> bronze -> silver -> gold -> Power BI, failed columns marked)
  columnLineage: (fqn: string, type = 'table') =>
    request<CatalogColumnLineage>('GET', `/api/catalog/column-lineage/${name(fqn)}${query({ type })}`),
}
