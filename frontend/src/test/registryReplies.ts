// 15-Dec: replies of the document registry's API in their REAL shape (portal/registry_api.py on the documents of
// portal/tests/test_production.py: a drawing, a work instruction, a material certificate and a test report, every one
// a demo placeholder). Used by RegistryPage.test.tsx.
import type { RegistryDetail, RegistryListReply } from '../registryTypes'

export const REGISTRY_LIST: Omit<RegistryListReply, 'can_edit'> = {
  "documents": [
    {
      "id": 4,
      "doc_no": "TR-SN-TP-0001-003",
      "doc_type": "test_report",
      "doc_type_label": "Test report",
      "title": "Test report",
      "status": "approved",
      "synthetic": true,
      "source": "",
      "owner_role": "Test bay (synthetic role)",
      "created_by": "",
      "created_at": "2026-12-15T14:05:15.793344+05:30",
      "latest_version": {
        "id": 4,
        "version_no": 1,
        "status": "approved",
        "file_name": "TR-SN-TP-0001-003.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1220,
        "sha256": "09b5a753bafbc8f42c052a583752360ae841c963889e8ff80214eb8ebfea1875",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:15.805166+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:15.812286+05:30",
        "download_url": "/api/registry/versions/4/download"
      },
      "approved_version": {
        "id": 4,
        "version_no": 1,
        "status": "approved",
        "file_name": "TR-SN-TP-0001-003.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1220,
        "sha256": "09b5a753bafbc8f42c052a583752360ae841c963889e8ff80214eb8ebfea1875",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:15.805166+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:15.812286+05:30",
        "download_url": "/api/registry/versions/4/download"
      },
      "link_count": 1
    },
    {
      "id": 3,
      "doc_no": "MTC-LOT-RM-A-001",
      "doc_type": "material_certificate",
      "doc_type_label": "Material certificate",
      "title": "Certificate",
      "status": "approved",
      "synthetic": true,
      "source": "",
      "owner_role": "",
      "created_by": "",
      "created_at": "2026-12-15T14:05:06.638332+05:30",
      "latest_version": {
        "id": 3,
        "version_no": 1,
        "status": "approved",
        "file_name": "MTC-LOT-RM-A-001.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1241,
        "sha256": "5cce19b6bd4dce6c536093cd1e51987129dab2f08fd7ecde8d78e257a4859e42",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.646403+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.654056+05:30",
        "download_url": "/api/registry/versions/3/download"
      },
      "approved_version": {
        "id": 3,
        "version_no": 1,
        "status": "approved",
        "file_name": "MTC-LOT-RM-A-001.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1241,
        "sha256": "5cce19b6bd4dce6c536093cd1e51987129dab2f08fd7ecde8d78e257a4859e42",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.646403+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.654056+05:30",
        "download_url": "/api/registry/versions/3/download"
      },
      "link_count": 1
    },
    {
      "id": 2,
      "doc_no": "WI-FG00849-A-020",
      "doc_type": "work_instruction",
      "doc_type_label": "Work instruction",
      "title": "Run test",
      "status": "approved",
      "synthetic": true,
      "source": "",
      "owner_role": "",
      "created_by": "",
      "created_at": "2026-12-15T14:05:06.607878+05:30",
      "latest_version": {
        "id": 2,
        "version_no": 1,
        "status": "approved",
        "file_name": "WI-FG00849-A-020.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1234,
        "sha256": "de6b3adfd0ae099b724bc4ea61044c4913352347dbb75df0f272fd04bd615bfb",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.618179+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.624646+05:30",
        "download_url": "/api/registry/versions/2/download"
      },
      "approved_version": {
        "id": 2,
        "version_no": 1,
        "status": "approved",
        "file_name": "WI-FG00849-A-020.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1234,
        "sha256": "de6b3adfd0ae099b724bc4ea61044c4913352347dbb75df0f272fd04bd615bfb",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.618179+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.624646+05:30",
        "download_url": "/api/registry/versions/2/download"
      },
      "link_count": 1
    },
    {
      "id": 1,
      "doc_no": "DRG-FG00849",
      "doc_type": "drawing",
      "doc_type_label": "Drawing",
      "title": "Pump drawing",
      "status": "approved",
      "synthetic": true,
      "source": "",
      "owner_role": "",
      "created_by": "",
      "created_at": "2026-12-15T14:05:06.495457+05:30",
      "latest_version": {
        "id": 1,
        "version_no": 1,
        "status": "approved",
        "file_name": "DRG-FG00849.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1238,
        "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.557688+05:30",
        "download_url": "/api/registry/versions/1/download"
      },
      "approved_version": {
        "id": 1,
        "version_no": 1,
        "status": "approved",
        "file_name": "DRG-FG00849.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1238,
        "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.557688+05:30",
        "download_url": "/api/registry/versions/1/download"
      },
      "link_count": 2
    }
  ],
  "total": 4,
  "truncated": false,
  "doc_types": [
    {
      "value": "drawing",
      "label": "Drawing"
    },
    {
      "value": "step",
      "label": "STEP model"
    },
    {
      "value": "specification",
      "label": "Specification"
    },
    {
      "value": "work_instruction",
      "label": "Work instruction"
    },
    {
      "value": "material_certificate",
      "label": "Material certificate"
    },
    {
      "value": "inspection_report",
      "label": "Inspection report"
    },
    {
      "value": "requirement",
      "label": "Requirement"
    },
    {
      "value": "supplier_approval",
      "label": "Supplier approval"
    },
    {
      "value": "traveler",
      "label": "Traveler"
    },
    {
      "value": "nonconformance_report",
      "label": "Non-conformance report"
    },
    {
      "value": "test_report",
      "label": "Test report"
    },
    {
      "value": "release_record",
      "label": "Release record"
    },
    {
      "value": "packing_record",
      "label": "Packing record"
    },
    {
      "value": "test_procedure",
      "label": "Test procedure"
    },
    {
      "value": "calibration_certificate",
      "label": "Calibration certificate"
    },
    {
      "value": "purchase_order",
      "label": "Purchase order"
    }
  ],
  "target_kinds": [
    {
      "value": "item",
      "label": "Item"
    },
    {
      "value": "bom_revision",
      "label": "BOM revision"
    },
    {
      "value": "route_operation",
      "label": "Route operation"
    },
    {
      "value": "production_order",
      "label": "Production order"
    },
    {
      "value": "material_lot",
      "label": "Material lot"
    },
    {
      "value": "finished_lot",
      "label": "Finished lot"
    },
    {
      "value": "serial",
      "label": "Serial number"
    },
    {
      "value": "supplier",
      "label": "Supplier"
    },
    {
      "value": "supplier_part",
      "label": "Supplier part"
    },
    {
      "value": "purchase_order",
      "label": "Purchase order"
    },
    {
      "value": "outside_process_order",
      "label": "Outside-processing order"
    },
    {
      "value": "goods_receipt",
      "label": "Goods receipt"
    },
    {
      "value": "nonconformance",
      "label": "Non-conformance"
    },
    {
      "value": "inspection_plan",
      "label": "Inspection plan"
    },
    {
      "value": "instrument",
      "label": "Instrument"
    }
  ]
}

export const REGISTRY_DETAIL: Omit<RegistryDetail, 'can_edit'> = {
  "document": {
    "id": 1,
    "doc_no": "DRG-FG00849",
    "doc_type": "drawing",
    "doc_type_label": "Drawing",
    "title": "Pump drawing",
    "status": "approved",
    "synthetic": true,
    "source": "",
    "owner_role": "",
    "created_by": "",
    "created_at": "2026-12-15T14:05:06.495457+05:30",
    "latest_version": {
      "id": 1,
      "version_no": 1,
      "status": "approved",
      "file_name": "DRG-FG00849.pdf",
      "content_type": "application/pdf",
      "size_bytes": 1238,
      "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
      "note": "",
      "effective_from": "2026-12-15",
      "uploaded_by": "",
      "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
      "approved_by": "",
      "approved_at": "2026-12-15T14:05:06.557688+05:30",
      "download_url": "/api/registry/versions/1/download"
    },
    "approved_version": {
      "id": 1,
      "version_no": 1,
      "status": "approved",
      "file_name": "DRG-FG00849.pdf",
      "content_type": "application/pdf",
      "size_bytes": 1238,
      "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
      "note": "",
      "effective_from": "2026-12-15",
      "uploaded_by": "",
      "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
      "approved_by": "",
      "approved_at": "2026-12-15T14:05:06.557688+05:30",
      "download_url": "/api/registry/versions/1/download"
    },
    "link_count": 2
  },
  "versions": [
    {
      "id": 1,
      "version_no": 1,
      "status": "approved",
      "file_name": "DRG-FG00849.pdf",
      "content_type": "application/pdf",
      "size_bytes": 1238,
      "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
      "note": "",
      "effective_from": "2026-12-15",
      "uploaded_by": "",
      "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
      "approved_by": "",
      "approved_at": "2026-12-15T14:05:06.557688+05:30",
      "download_url": "/api/registry/versions/1/download"
    }
  ],
  "links": [
    {
      "id": 2,
      "target_kind": "finished_lot",
      "target_kind_label": "Finished lot",
      "target_key": "FL-TP-0001",
      "op_no": null,
      "pinned": false,
      "pinned_version_no": null,
      "version": {
        "id": 1,
        "version_no": 1,
        "status": "approved",
        "file_name": "DRG-FG00849.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1238,
        "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.557688+05:30",
        "download_url": "/api/registry/versions/1/download"
      },
      "note": "",
      "created_by": "",
      "created_at": "2026-12-15T14:05:06.606905+05:30"
    },
    {
      "id": 1,
      "target_kind": "item",
      "target_kind_label": "Item",
      "target_key": "FG00849",
      "op_no": null,
      "pinned": false,
      "pinned_version_no": null,
      "version": {
        "id": 1,
        "version_no": 1,
        "status": "approved",
        "file_name": "DRG-FG00849.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1238,
        "sha256": "bd2a1fb547071adcdea9c027a4f8a55cae94873f639c12432624b307c7780016",
        "note": "",
        "effective_from": "2026-12-15",
        "uploaded_by": "",
        "uploaded_at": "2026-12-15T14:05:06.546500+05:30",
        "approved_by": "",
        "approved_at": "2026-12-15T14:05:06.557688+05:30",
        "download_url": "/api/registry/versions/1/download"
      },
      "note": "",
      "created_by": "",
      "created_at": "2026-12-15T14:05:06.602212+05:30"
    }
  ]
}
