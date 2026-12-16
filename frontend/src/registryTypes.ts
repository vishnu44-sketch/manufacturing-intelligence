// 14-Dec: the shapes of the production document registry's API (/api/registry/..., portal/registry_api.py): documents
// (drawings, STEP models, specifications, work instructions, material certificates, inspection reports), their
// versions (never overwritten) and their links to items, BOM revisions, route operations, production orders, material
// lots and finished lots. Not the Documents page (the company PDFs the chat reads).

export type RegistryDocType =
  | 'drawing'
  | 'step'
  | 'specification'
  | 'work_instruction'
  | 'material_certificate'
  | 'inspection_report'
  // 15-Dec: the release gate, the quality controls and the supply paths
  | 'requirement'
  | 'supplier_approval'
  | 'traveler'
  | 'nonconformance_report'
  | 'test_report'
  | 'release_record'
  | 'packing_record'
  | 'test_procedure'
  | 'calibration_certificate'
  | 'purchase_order'

export type RegistryStatus = 'draft' | 'approved' | 'superseded'

export type RegistryTargetKind =
  | 'item' // an item code, e.g. FG00849, MC-TPRT-RM0008
  | 'bom_revision' // a BOM revision (bom_id), e.g. MBOM-FG00849-A
  | 'route_operation' // a route revision (routing_id, e.g. RT-FG00849-A) + op_no; no op_no = the whole route
  | 'production_order' // e.g. PO-TP-0001, PO-TP-0001-RT
  | 'material_lot' // e.g. LOT-RM0008-003
  | 'finished_lot' // e.g. FL-TP-0001
  // 15-Dec
  | 'serial' // a pump, e.g. SN-TP-0015-001
  | 'supplier'
  | 'supplier_part' // '<supplier_id>:<item_code>'
  | 'purchase_order'
  | 'outside_process_order'
  | 'goods_receipt'
  | 'nonconformance'
  | 'inspection_plan'
  | 'instrument'

/** One stored file of a document. */
export interface RegistryVersion {
  id: number
  version_no: number
  status: RegistryStatus
  file_name: string
  content_type: string
  size_bytes: number
  sha256: string
  note: string
  effective_from?: string | null // 15-Dec: YYYY-MM-DD (set when approved, if not given)
  uploaded_by: string // '' = the seed command
  uploaded_at: string | null
  approved_by: string
  approved_at: string | null
  download_url: string // /api/registry/versions/<id>/download (PDF / PNG / JPG open in the browser)
}

export interface RegistryDocument {
  id: number
  doc_no: string
  doc_type: RegistryDocType
  doc_type_label: string
  title: string
  status: RegistryStatus
  synthetic: boolean // a generated demo placeholder / a simulated POC file
  source: string
  owner_role?: string // 15-Dec: the role that owns it ('' = none)
  created_by: string
  created_at: string | null
  latest_version: RegistryVersion | null
  approved_version: RegistryVersion | null // the latest approved one
  link_count?: number
}

/** What a document belongs to. version = the pinned version, else the latest approved one (null: none approved). */
export interface RegistryLink {
  id: number
  target_kind: RegistryTargetKind
  target_kind_label: string
  target_key: string
  op_no: number | null
  pinned: boolean
  pinned_version_no: number | null
  version: RegistryVersion | null
  note: string
  created_by: string
  created_at: string | null
}

export interface RegistryChoice<T extends string> {
  value: T
  label: string
}

export interface RegistryListReply {
  documents: RegistryDocument[]
  total: number
  truncated: boolean // more than 200 matched: only the newest 200 are listed
  doc_types: RegistryChoice<RegistryDocType>[]
  target_kinds: RegistryChoice<RegistryTargetKind>[]
  can_edit: boolean // staff: may add, approve and link
}

export interface RegistryDetail {
  document: RegistryDocument
  versions: RegistryVersion[] // oldest first
  links: RegistryLink[]
  can_edit: boolean
}

export interface RegistryListFilter {
  kind?: RegistryTargetKind
  key?: string
  op_no?: number
  type?: RegistryDocType
  status?: RegistryStatus
  q?: string
}

export interface RegistryTarget {
  kind: RegistryTargetKind
  key: string
  op_no?: number | null
}

/** One link of a target with its document (the traceability view). */
export interface RegistryTargetDocument extends RegistryLink {
  document: RegistryDocument
}

export interface RegistryTargetsReply {
  targets: { kind: RegistryTargetKind; key: string; op_no: number | null; documents: RegistryTargetDocument[] }[]
}

/** A new document (version 1), optionally with one link. */
export interface RegistryNewDocument {
  file: File
  doc_type: RegistryDocType
  title: string
  doc_no?: string // empty: DOC-000001 ...
  note?: string
  owner_role?: string // 15-Dec
  effective_from?: string // 15-Dec: YYYY-MM-DD; empty = the day it is approved
  target?: RegistryTarget
}

export interface RegistryNewLink {
  target_kind: RegistryTargetKind
  target_key: string
  op_no?: number | null
  version_no?: number | null // empty = the latest approved version
  note?: string
}
