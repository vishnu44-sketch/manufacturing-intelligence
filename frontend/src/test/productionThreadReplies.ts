// 15-Dec: replies of the new Production endpoints in their REAL shape - made by portal/production.py (and
// registry_api.py for the documents) from the fixture of portal/tests/test_production.py (thread_rows: one finished
// pump order PO-TP-0001 with 11 pumps, its machined order PO-TP-0001-RT, the supply records of LOT-RM-A-001), with
// the registry documents of that test. Used by ProductionThread.test.tsx.
import type {
  ProductionAffected, ProductionOrderBom, ProductionSerial, ProductionSerials, ProductionTrace,
} from '../productionTypes'
import { SIM_NOTE } from './productionReplies'

export const ORDER: ProductionOrderBom = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "definition": "The production-order BOM is the order's MBOM revision copied when the order was released (frozen): required = planned quantity x gross quantity per unit (the raw stock of a machined part rounded up to whole pieces). Issued = the order's material issues on the line (a substitute counted / its ratio), split by reason. Variance = issued - required. A later or a proposed BOM revision never changes the frozen lines.",
  "order": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "status": "Closed",
    "planned_qty": 10,
    "good_qty": 10,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001",
    "received_at": "2024-05-10T18:00:00",
    "product_code": "FG00849",
    "parent_order_no": null,
    "top_order_no": "PO-TP-0001",
    "started_qty": 11,
    "rework_qty": 2,
    "order_date": "2024-05-10",
    "released_at": "2024-05-01T08:00:00",
    "actual_start": "2024-05-08T06:00:00",
    "actual_finish": "2024-05-10T12:00:00",
    "routing_id": "RT-FG00849-A",
    "source_document_no": "SI 7",
    "source_doc_row": 10,
    "actual_material_inr": 12210.0
  },
  "bom": {
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "effective_from": "2024-04-01",
    "effective_to": "2026-12-31",
    "status": "Superseded",
    "approval_status": null,
    "approved_by": null,
    "approved_at": null,
    "change_no": null,
    "change_note": "First issue",
    "used_by_this_order": true,
    "approved_for_production": true,
    "frozen_at": "2024-05-01T08:00:00"
  },
  "other_revisions": [
    {
      "bom_id": "MBOM-FG00849-C",
      "revision": "C",
      "effective_from": "2024-01-01",
      "effective_to": null,
      "status": "Proposed",
      "approval_status": "Proposed",
      "approved_by": null,
      "approved_at": null,
      "change_no": null,
      "change_note": "Lighter kit",
      "relation": "proposed",
      "used_by_this_order": false,
      "note": "Not used by this order: it is not approved for production (proposed), so it is never used."
    },
    {
      "bom_id": "MBOM-FG00849-B",
      "revision": "B",
      "effective_from": "2027-01-01",
      "effective_to": null,
      "status": "Released",
      "approval_status": null,
      "approved_by": null,
      "approved_at": null,
      "change_no": null,
      "change_note": "Second kit",
      "relation": "later",
      "used_by_this_order": false,
      "note": "Not used by this order: it starts on 2027-01-01, after the order date 2024-05-10."
    }
  ],
  "requirements": [
    {
      "line_no": 10,
      "component_item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "role": "Rotor set",
      "uom": "EA",
      "op_no": 10,
      "qty_per": 1.0,
      "scrap_pct": 0.0,
      "gross_qty_per": 1.0,
      "planned_qty": 10,
      "required_qty": 10.0,
      "frozen_at": "2024-05-01T08:00:00",
      "substitute_allowed": false,
      "substitute_item_code": null,
      "substitute_ratio": null,
      "issued_qty": 11.0,
      "issued_by_reason": {
        "Normal": 10.0,
        "Replacement for scrap": 1.0
      },
      "substitute_issued_qty": 0.0,
      "variance_qty": 1.0,
      "variance_pct": 10.0,
      "issued_cost_inr": 990.0,
      "issues": 2,
      "lots": [
        "FL-TP-0001-RT"
      ],
      "deviation_nos": []
    },
    {
      "line_no": 20,
      "component_item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "role": "Motor",
      "uom": "EA",
      "op_no": 10,
      "qty_per": 1.0,
      "scrap_pct": 0.0,
      "gross_qty_per": 1.0,
      "planned_qty": 10,
      "required_qty": 10.0,
      "frozen_at": "2024-05-01T08:00:00",
      "substitute_allowed": false,
      "substitute_item_code": null,
      "substitute_ratio": null,
      "issued_qty": 11.0,
      "issued_by_reason": {
        "Normal": 10.0,
        "Replacement for scrap": 1.0
      },
      "substitute_issued_qty": 0.0,
      "variance_qty": 1.0,
      "variance_pct": 10.0,
      "issued_cost_inr": 11220.0,
      "issues": 2,
      "lots": [
        "LOT-PP-MOT-001"
      ],
      "deviation_nos": []
    }
  ],
  "unplanned_issues": [],
  "totals": {
    "lines": 2,
    "issued_lines": 2,
    "over_lines": 2,
    "under_lines": 0,
    "substitute_lines": 0,
    "issued_cost_inr": 12210.0
  },
  "deviations": [
    {
      "deviation_no": "DEV-00001",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": null,
      "nc_no": "NC-00001",
      "reason": "Accepted as is",
      "status": "Approved",
      "requested_at": "2024-05-08T09:00:00",
      "approved_by": "Quality manager (synthetic role)",
      "approved_at": "2024-05-08T12:00:00"
    },
    {
      "deviation_no": "DEV-00002",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": "LOT-PP-MOT-001",
      "nc_no": "NC-00002",
      "reason": "Waiting",
      "status": "Pending",
      "requested_at": "2026-10-01T09:00:00",
      "approved_by": null,
      "approved_at": null
    }
  ],
  "ncs": [
    {
      "nc_no": "NC-00001",
      "order_no": "PO-TP-0001",
      "op_no": 10,
      "item_code": "FG00849",
      "lot_no": null,
      "defect_code": "MNT-01",
      "defect_description": "Coupling misaligned - realigned",
      "qty_affected": 2,
      "disposition": "Rework",
      "status": "Closed",
      "detected_at": "2024-05-08T09:00:00",
      "closed_at": "2024-05-08T12:00:00"
    },
    {
      "nc_no": "NC-00002",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "item_code": "FG00849",
      "lot_no": "LOT-PP-MOT-001",
      "defect_code": "RUN-04",
      "defect_description": "Seized rotor",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Open",
      "detected_at": "2026-10-01T09:00:00",
      "closed_at": null
    }
  ],
  "parent": null,
  "children": [
    {
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "level_label": "Machined component",
      "item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "status": "Closed",
      "planned_qty": 11,
      "good_qty": 11,
      "scrap_qty": 1,
      "finished_lot_no": "FL-TP-0001-RT",
      "received_at": "2024-05-03T13:00:00"
    }
  ],
  "serials": {
    "total": 11,
    "released": 9,
    "held": 1,
    "scrapped": 1
  }
}

export const ORDER_RT: ProductionOrderBom = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "definition": "The production-order BOM is the order's MBOM revision copied when the order was released (frozen): required = planned quantity x gross quantity per unit (the raw stock of a machined part rounded up to whole pieces). Issued = the order's material issues on the line (a substitute counted / its ratio), split by reason. Variance = issued - required. A later or a proposed BOM revision never changes the frozen lines.",
  "order": {
    "order_no": "PO-TP-0001-RT",
    "level": "machined",
    "level_label": "Machined component",
    "item_code": "MC-X",
    "description": "Machined rotor set (synthetic item)",
    "status": "Closed",
    "planned_qty": 11,
    "good_qty": 11,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001-RT",
    "received_at": "2024-05-03T13:00:00",
    "product_code": "FG00849",
    "parent_order_no": "PO-TP-0001",
    "top_order_no": "PO-TP-0001",
    "started_qty": 12,
    "rework_qty": 0,
    "order_date": "2024-05-10",
    "released_at": "2024-05-01T08:00:00",
    "actual_start": "2024-05-02T06:00:00",
    "actual_finish": "2024-05-03T12:00:00",
    "routing_id": "RT-MC-X-A",
    "source_document_no": null,
    "source_doc_row": null,
    "actual_material_inr": 540.0
  },
  "bom": {
    "bom_id": "MBOM-MC-X-A",
    "revision": "A",
    "effective_from": "2024-04-01",
    "effective_to": null,
    "status": "Released",
    "approval_status": null,
    "approved_by": null,
    "approved_at": null,
    "change_no": null,
    "change_note": "First issue",
    "used_by_this_order": true,
    "approved_for_production": true,
    "frozen_at": "2024-05-01T08:00:00"
  },
  "other_revisions": [],
  "requirements": [
    {
      "line_no": 10,
      "component_item_code": "RM-A",
      "description": "Rotor blank",
      "role": "Raw stock",
      "uom": "EA",
      "op_no": 10,
      "qty_per": 1.0,
      "scrap_pct": 5.0,
      "gross_qty_per": 1.05,
      "planned_qty": 11,
      "required_qty": 12.0,
      "frozen_at": "2024-05-01T08:00:00",
      "substitute_allowed": true,
      "substitute_item_code": "RM-B",
      "substitute_ratio": 1.0,
      "issued_qty": 12.0,
      "issued_by_reason": {
        "Normal": 12.0
      },
      "substitute_issued_qty": 0.0,
      "variance_qty": 0.0,
      "variance_pct": 0.0,
      "issued_cost_inr": 540.0,
      "issues": 1,
      "lots": [
        "LOT-RM-A-001"
      ],
      "deviation_nos": []
    }
  ],
  "unplanned_issues": [],
  "totals": {
    "lines": 1,
    "issued_lines": 1,
    "over_lines": 0,
    "under_lines": 0,
    "substitute_lines": 0,
    "issued_cost_inr": 540.0
  },
  "deviations": [],
  "ncs": [
    {
      "nc_no": "NC-00003",
      "order_no": "PO-TP-0001-RT",
      "op_no": 10,
      "item_code": "MC-X",
      "lot_no": "LOT-RM-A-001",
      "defect_code": "CST-01",
      "defect_description": "Material defect found at cut",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2024-05-02T10:00:00",
      "closed_at": "2024-05-03T10:00:00"
    }
  ],
  "parent": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "status": "Closed",
    "planned_qty": 10,
    "good_qty": 10,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001",
    "received_at": "2024-05-10T18:00:00"
  },
  "children": [],
  "serials": null
}

export const SERIALS: ProductionSerials = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "query": {
    "product": "",
    "order": "",
    "status": "",
    "q": ""
  },
  "statuses": [
    {
      "status": "released",
      "label": "Released"
    },
    {
      "status": "held",
      "label": "Held"
    },
    {
      "status": "scrapped",
      "label": "Scrapped"
    }
  ],
  "serials": [
    {
      "serial_no": "SN-TP-0001-001",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 1,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-001",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-002",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 2,
      "status": "Held",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": null,
      "location_code": "03",
      "nc_no": "NC-00002",
      "checks_passed": false,
      "test_report_doc": "TR-SN-TP-0001-002",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-003",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 3,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-003",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-004",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 4,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-004",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-005",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 5,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-005",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-006",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 6,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-006",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-007",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 7,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-007",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-008",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 8,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-008",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-009",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 9,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-009",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-010",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 10,
      "status": "Released",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": "2024-05-10T18:00:00",
      "location_code": "03",
      "nc_no": null,
      "checks_passed": true,
      "test_report_doc": "TR-SN-TP-0001-010",
      "test_report_in_registry": false
    },
    {
      "serial_no": "SN-TP-0001-011",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 11,
      "status": "Scrapped",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": null,
      "location_code": null,
      "nc_no": "NC-00002",
      "checks_passed": false,
      "test_report_doc": null,
      "test_report_in_registry": null
    }
  ],
  "total": 11,
  "shown": 11,
  "truncated": false,
  "limit": 500,
  "counts": {
    "released": 9,
    "held": 1,
    "scrapped": 1
  },
  "documents_problem": null
}

export const SERIALS_HELD: ProductionSerials = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "query": {
    "product": "",
    "order": "",
    "status": "held",
    "q": ""
  },
  "statuses": [
    {
      "status": "released",
      "label": "Released"
    },
    {
      "status": "held",
      "label": "Held"
    },
    {
      "status": "scrapped",
      "label": "Scrapped"
    }
  ],
  "serials": [
    {
      "serial_no": "SN-TP-0001-002",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "unit_no": 2,
      "status": "Held",
      "assembled_at": "2024-05-08T10:00:00",
      "released_at": null,
      "location_code": "03",
      "nc_no": "NC-00002",
      "checks_passed": false,
      "test_report_doc": "TR-SN-TP-0001-002",
      "test_report_in_registry": false
    }
  ],
  "total": 1,
  "shown": 1,
  "truncated": false,
  "limit": 500,
  "counts": {
    "released": 0,
    "held": 1,
    "scrapped": 0
  },
  "documents_problem": null
}

export const SERIAL: ProductionSerial = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "definition": "A pump is releasable only when every required check passed (run test and insulation check: the last attempt; final inspection: passed or passed by an approved concession; leak test of its pump head LOT; no open NC of its order; every deviation on it approved) AND every required document has an approved version in the document registry. The generator's own status (sim_serials.status) checks only the records, not the registry; both are shown.",
  "serial": {
    "serial_no": "SN-TP-0001-001",
    "order_no": "PO-TP-0001",
    "finished_lot_no": "FL-TP-0001",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "unit_no": 1,
    "status": "Released",
    "assembled_at": "2024-05-08T10:00:00",
    "released_at": "2024-05-10T18:00:00",
    "scrap_op_no": null,
    "nc_no": null,
    "release_note": "Released (test)",
    "location_code": "03",
    "test_report_doc": "TR-SN-TP-0001-001",
    "required_documents": [
      "DRG-FG00849",
      "WI-FG00849-A-020",
      "MTC-LOT-RM-A-001",
      "TR-SN-TP-0001-001"
    ],
    "pump_head_lot_no": "FL-TP-0001-RT",
    "motor_serial": "LOT-PP-MOT-001-001"
  },
  "order": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "status": "Closed",
    "planned_qty": 10,
    "good_qty": 10,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001",
    "received_at": "2024-05-10T18:00:00"
  },
  "pump_head_order": {
    "order_no": "PO-TP-0001-RT",
    "level": "machined",
    "level_label": "Machined component",
    "item_code": "MC-X",
    "description": "Machined rotor set (synthetic item)",
    "status": "Closed",
    "planned_qty": 11,
    "good_qty": 11,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001-RT",
    "received_at": "2024-05-03T13:00:00"
  },
  "release": {
    "generator_status": "Released",
    "release_note": "Released (test)",
    "released_at": "2024-05-10T18:00:00",
    "location_code": "03",
    "checks_ok": false,
    "documents_ok": false,
    "documents_required": 4,
    "documents_present": 3,
    "documents_missing": [
      "TR-SN-TP-0001-001"
    ],
    "releasable": false,
    "agrees_with_generator": false,
    "reasons": [
      "No open NC of its order: Open: NC-00002.",
      "1 of 4 required documents have no approved version in the registry: TR-SN-TP-0001-001."
    ]
  },
  "checks": [
    {
      "key": "run_test",
      "label": "Run test (flow, pressure, vibration), last attempt",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "insulation",
      "label": "Insulation check, last attempt",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "final_inspection",
      "label": "Final inspection",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "leak_test",
      "label": "Leak test of its pump head lot",
      "level": "lot",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "no_open_nc",
      "label": "No open NC of its order",
      "level": "order",
      "value": "Open: NC-00002",
      "ok": false
    },
    {
      "key": "deviations_approved",
      "label": "Every deviation on the pump approved",
      "level": "pump",
      "value": "No deviation",
      "ok": true
    }
  ],
  "documents_check": [
    {
      "doc_no": "DRG-FG00849",
      "kind": "drawing",
      "present": true,
      "status": "approved",
      "document_id": 1,
      "title": "Pump drawing",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/1/download"
    },
    {
      "doc_no": "WI-FG00849-A-020",
      "kind": "work_instruction",
      "present": true,
      "status": "approved",
      "document_id": 2,
      "title": "Run test",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/2/download"
    },
    {
      "doc_no": "MTC-LOT-RM-A-001",
      "kind": "material_certificate",
      "present": true,
      "status": "approved",
      "document_id": 3,
      "title": "Certificate",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/3/download"
    },
    {
      "doc_no": "TR-SN-TP-0001-001",
      "kind": "test_report",
      "present": false,
      "status": "missing",
      "document_id": null,
      "title": null,
      "approved_version_no": null,
      "effective_from": null,
      "download_url": null
    }
  ],
  "as_built": [
    {
      "line": 1,
      "bom_line_no": 10,
      "role": "Pump head",
      "component_item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_no": "FL-TP-0001-RT",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000002",
      "component_serial": null,
      "deviation_no": null,
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Production receipt",
      "source_order_no": "PO-TP-0001-RT",
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null
    },
    {
      "line": 2,
      "bom_line_no": 20,
      "role": "Motor",
      "component_item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_no": "LOT-PP-MOT-001",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000004",
      "component_serial": "LOT-PP-MOT-001-001",
      "deviation_no": null,
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Supplier delivery",
      "source_order_no": null,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null
    }
  ],
  "backward_trace": [
    {
      "lot_no": "FL-TP-0001-RT",
      "item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_kind": "Production receipt",
      "source": "made",
      "order_no": "PO-TP-0001-RT",
      "received_at": "2024-05-03T13:00:00",
      "received_qty": 11.0,
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": null,
      "children": [
        {
          "lot_no": "LOT-RM-A-001",
          "item_code": "RM-A",
          "description": "Rotor blank",
          "lot_kind": "Supplier delivery",
          "source": "supplier",
          "order_no": null,
          "received_at": "2024-05-01T09:00:00",
          "received_qty": 20.0,
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Supplier 01",
          "supplier_batch": "HT1",
          "certificate_doc": "MTC-LOT-RM-A-001",
          "owner": null,
          "location_code": null,
          "supply": {
            "purchase_order_lines": [
              {
                "po_no": "PO-SUP-00001",
                "line_no": 1,
                "po_kind": "Material",
                "vendor_id": "SUP01",
                "item_code": "RM-A",
                "supply_policy": null,
                "ordered_qty": 20,
                "uom": "KG",
                "unit_price_inr": 20,
                "line_amount_inr": null,
                "order_date": "2024-04-01",
                "due_date": "2024-04-25",
                "ship_to": null,
                "lot_no": "LOT-RM-A-001",
                "osp_no": "OSP-00001",
                "received_qty": 20,
                "invoiced_qty": null,
                "line_status": "Closed"
              }
            ],
            "goods_receipts": [
              {
                "grn_no": "GRN-00001",
                "grn_kind": "Supplier delivery",
                "po_no": "PO-SUP-00001",
                "po_line_no": 1,
                "vendor_id": "SUP01",
                "item_code": "RM-A",
                "lot_no": "LOT-RM-A-001",
                "creates_lot": "Y",
                "osp_no": null,
                "delivered_qty": 20,
                "accepted_qty": 20,
                "rejected_qty": 0,
                "received_at": "2024-05-01T09:00:00",
                "received_at_location": null,
                "owner_after": null,
                "supplier_batch": "HB-77",
                "certificate_doc": null,
                "vendor_delivery_note": null
              }
            ],
            "incoming_inspections": [
              {
                "inspection_no": "IQC-00001",
                "grn_no": "GRN-00001",
                "item_code": null,
                "lot_no": "LOT-RM-A-001",
                "inspected_at": "2024-05-01T11:00:00",
                "inspection_location": null,
                "sample_size": 3,
                "checks": null,
                "result": "Accepted",
                "rejected_qty": 0,
                "reason": null,
                "disposition": null,
                "return_doc": null,
                "returned_to_supplier_at": null,
                "inspector_role": null
              }
            ],
            "outside_processing": [
              {
                "osp_no": "OSP-00001",
                "osp_path": null,
                "vendor_id": "SUB01",
                "item_code": "RM-A",
                "operation": "Stress relieving",
                "lot_no": "LOT-RM-A-001",
                "material_po_no": null,
                "material_po_line_no": null,
                "material_grn_no": null,
                "service_po_no": null,
                "service_po_line_no": null,
                "sent_qty": 20,
                "returned_qty": 20,
                "loss_qty": 0,
                "held_qty": null,
                "loss_reason": null,
                "dispatch_doc": null,
                "return_doc": null,
                "return_grn_no": null,
                "dispatched_at": "2024-04-20T09:00:00",
                "expected_return_at": null,
                "returned_at": "2024-04-28T15:00:00",
                "status": "Returned",
                "owner": null,
                "current_location": null,
                "material_unit_price_inr": null,
                "service_rate_inr": null,
                "cost_per_good_unit_inr": null,
                "vendor_name": "Synthetic Heat Treater 01"
              }
            ],
            "invoices": [
              {
                "invoice_no": "SINV-00001",
                "vendor_invoice_ref": null,
                "invoice_kind": "Material",
                "vendor_id": "SUP01",
                "po_no": "PO-SUP-00001",
                "po_line_no": null,
                "item_code": null,
                "lot_no": "LOT-RM-A-001",
                "osp_no": null,
                "invoice_date": "2024-05-03",
                "po_qty": null,
                "received_qty": null,
                "accepted_qty": null,
                "billed_qty": 20,
                "unit_price_inr": null,
                "amount_inr": 400,
                "match_status": "Matched",
                "match_note": null
              }
            ]
          },
          "children": []
        }
      ]
    },
    {
      "lot_no": "LOT-PP-MOT-001",
      "item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_kind": "Supplier delivery",
      "source": "supplier",
      "order_no": null,
      "received_at": "2024-05-04T09:00:00",
      "received_qty": 15.0,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": {
        "purchase_order_lines": [],
        "goods_receipts": [],
        "incoming_inspections": [],
        "outside_processing": [],
        "invoices": []
      },
      "children": []
    }
  ],
  "trace_note": "Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot level (the pump head lot's order and every lot that order used), not per pump.",
  "supply_available": true,
  "inspections": [
    {
      "plan_id": "IP-FG00849-020-1",
      "characteristic": "Flow at rated speed",
      "unit": "L/min",
      "lower_limit": 114.0,
      "upper_limit": 132.0,
      "sampling": "Every unit",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "result_id": "IR-000001",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "sample_no": 1,
      "attempt": 1,
      "measured_value": 121.0,
      "result": "Pass",
      "measured_at": "2024-05-09T10:00:00",
      "nc_no": null,
      "instrument_id": "FLOW-01"
    }
  ],
  "order_inspections": [
    {
      "plan_id": "IP-MC-X-010-1",
      "characteristic": "Rotor outer diameter",
      "unit": "mm",
      "lower_limit": 69.925,
      "upper_limit": 69.96,
      "sampling": "Sample",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "op_no": 10,
      "measured": 5,
      "passed": 5,
      "failed": 0,
      "retests": 0,
      "retest_passed": 0,
      "instruments": [
        "GAU-01"
      ],
      "first_at": "2024-05-09T10:00:00",
      "last_at": "2024-05-09T10:00:00"
    }
  ],
  "instruments": [
    {
      "instrument_id": "FLOW-01",
      "instrument_name": "Flow meter",
      "kind": "Flow meter",
      "work_centre_code": "TEST-RUN",
      "status": "In use",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [
        {
          "calibration_id": "CAL-FLOW-01-01",
          "calibrated_on": "2024-01-01",
          "valid_until": "2024-12-31",
          "result": "Pass",
          "certificate_doc": "CC-FLOW-01-01"
        }
      ],
      "calibrated_on_result_dates": true,
      "uncovered_dates": []
    },
    {
      "instrument_id": "GAU-01",
      "instrument_name": "Bore gauge",
      "kind": "Bore gauge",
      "work_centre_code": "CNC-MC01",
      "status": "Calibration overdue",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [],
      "calibrated_on_result_dates": false,
      "uncovered_dates": [
        "2024-05-09"
      ]
    }
  ],
  "ncs": [
    {
      "nc_no": "NC-00001",
      "order_no": "PO-TP-0001",
      "op_no": 10,
      "item_code": "FG00849",
      "lot_no": null,
      "defect_code": "MNT-01",
      "defect_description": "Coupling misaligned - realigned",
      "qty_affected": 2,
      "disposition": "Rework",
      "status": "Closed",
      "detected_at": "2024-05-08T09:00:00",
      "closed_at": "2024-05-08T12:00:00",
      "scope": "order",
      "this_pump": false
    },
    {
      "nc_no": "NC-00002",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "item_code": "FG00849",
      "lot_no": "LOT-PP-MOT-001",
      "defect_code": "RUN-04",
      "defect_description": "Seized rotor",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Open",
      "detected_at": "2026-10-01T09:00:00",
      "closed_at": null,
      "scope": "order",
      "this_pump": false
    },
    {
      "nc_no": "NC-00003",
      "order_no": "PO-TP-0001-RT",
      "op_no": 10,
      "item_code": "MC-X",
      "lot_no": "LOT-RM-A-001",
      "defect_code": "CST-01",
      "defect_description": "Material defect found at cut",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2024-05-02T10:00:00",
      "closed_at": "2024-05-03T10:00:00",
      "scope": "pump head order",
      "this_pump": false
    }
  ],
  "deviations": [
    {
      "deviation_no": "DEV-00001",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": null,
      "nc_no": "NC-00001",
      "reason": "Accepted as is",
      "status": "Approved",
      "requested_at": "2024-05-08T09:00:00",
      "approved_by": "Quality manager (synthetic role)",
      "approved_at": "2024-05-08T12:00:00",
      "on_this_pump": false
    },
    {
      "deviation_no": "DEV-00002",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": "LOT-PP-MOT-001",
      "nc_no": "NC-00002",
      "reason": "Waiting",
      "status": "Pending",
      "requested_at": "2026-10-01T09:00:00",
      "approved_by": null,
      "approved_at": null,
      "on_this_pump": false
    }
  ],
  "documents": [
    {
      "kind": "finished_lot",
      "key": "FL-TP-0001",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.606905+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "item",
      "key": "FG00849",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.602212+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "route_operation",
      "key": "RT-FG00849-A",
      "op_no": null,
      "documents": [
        {
          "id": 3,
          "target_kind": "route_operation",
          "target_kind_label": "Route operation",
          "target_key": "RT-FG00849-A",
          "op_no": 20,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.637361+05:30",
          "document": {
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
            }
          }
        }
      ]
    },
    {
      "kind": "material_lot",
      "key": "LOT-RM-A-001",
      "op_no": null,
      "documents": [
        {
          "id": 4,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.662061+05:30",
          "document": {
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
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null,
  "documents_note": "A required document counts as present only when the document registry has an approved version of it. The demo seed (manage.py seed_production_documents) makes the test reports (TR-) only for the released pumps of FG00849, so the pumps of the other products show their test report as missing and are not releasable by this gate."
}

export const SERIAL_HELD: ProductionSerial = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "definition": "A pump is releasable only when every required check passed (run test and insulation check: the last attempt; final inspection: passed or passed by an approved concession; leak test of its pump head LOT; no open NC of its order; every deviation on it approved) AND every required document has an approved version in the document registry. The generator's own status (sim_serials.status) checks only the records, not the registry; both are shown.",
  "serial": {
    "serial_no": "SN-TP-0001-002",
    "order_no": "PO-TP-0001",
    "finished_lot_no": "FL-TP-0001",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "unit_no": 2,
    "status": "Held",
    "assembled_at": "2024-05-08T10:00:00",
    "released_at": null,
    "scrap_op_no": null,
    "nc_no": "NC-00002",
    "release_note": "Held (test)",
    "location_code": "03",
    "test_report_doc": "TR-SN-TP-0001-002",
    "required_documents": [
      "DRG-FG00849",
      "WI-FG00849-A-020",
      "MTC-LOT-RM-A-001",
      "TR-SN-TP-0001-002"
    ],
    "pump_head_lot_no": "FL-TP-0001-RT",
    "motor_serial": "LOT-PP-MOT-001-002"
  },
  "order": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "status": "Closed",
    "planned_qty": 10,
    "good_qty": 10,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001",
    "received_at": "2024-05-10T18:00:00"
  },
  "pump_head_order": {
    "order_no": "PO-TP-0001-RT",
    "level": "machined",
    "level_label": "Machined component",
    "item_code": "MC-X",
    "description": "Machined rotor set (synthetic item)",
    "status": "Closed",
    "planned_qty": 11,
    "good_qty": 11,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001-RT",
    "received_at": "2024-05-03T13:00:00"
  },
  "release": {
    "generator_status": "Held",
    "release_note": "Held (test)",
    "released_at": null,
    "location_code": "03",
    "checks_ok": false,
    "documents_ok": false,
    "documents_required": 4,
    "documents_present": 3,
    "documents_missing": [
      "TR-SN-TP-0001-002"
    ],
    "releasable": false,
    "agrees_with_generator": true,
    "reasons": [
      "Insulation check, last attempt: Fail.",
      "No open NC of its order: Open: NC-00002.",
      "Every deviation on the pump approved: Pending: DEV-00002.",
      "1 of 4 required documents have no approved version in the registry: TR-SN-TP-0001-002."
    ]
  },
  "checks": [
    {
      "key": "run_test",
      "label": "Run test (flow, pressure, vibration), last attempt",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "insulation",
      "label": "Insulation check, last attempt",
      "level": "pump",
      "value": "Fail",
      "ok": false
    },
    {
      "key": "final_inspection",
      "label": "Final inspection",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "leak_test",
      "label": "Leak test of its pump head lot",
      "level": "lot",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "no_open_nc",
      "label": "No open NC of its order",
      "level": "order",
      "value": "Open: NC-00002",
      "ok": false
    },
    {
      "key": "deviations_approved",
      "label": "Every deviation on the pump approved",
      "level": "pump",
      "value": "Pending: DEV-00002",
      "ok": false
    }
  ],
  "documents_check": [
    {
      "doc_no": "DRG-FG00849",
      "kind": "drawing",
      "present": true,
      "status": "approved",
      "document_id": 1,
      "title": "Pump drawing",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/1/download"
    },
    {
      "doc_no": "WI-FG00849-A-020",
      "kind": "work_instruction",
      "present": true,
      "status": "approved",
      "document_id": 2,
      "title": "Run test",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/2/download"
    },
    {
      "doc_no": "MTC-LOT-RM-A-001",
      "kind": "material_certificate",
      "present": true,
      "status": "approved",
      "document_id": 3,
      "title": "Certificate",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/3/download"
    },
    {
      "doc_no": "TR-SN-TP-0001-002",
      "kind": "test_report",
      "present": false,
      "status": "missing",
      "document_id": null,
      "title": null,
      "approved_version_no": null,
      "effective_from": null,
      "download_url": null
    }
  ],
  "as_built": [
    {
      "line": 1,
      "bom_line_no": 10,
      "role": "Pump head",
      "component_item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_no": "FL-TP-0001-RT",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000002",
      "component_serial": null,
      "deviation_no": null,
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Production receipt",
      "source_order_no": "PO-TP-0001-RT",
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null
    },
    {
      "line": 2,
      "bom_line_no": 20,
      "role": "Motor",
      "component_item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_no": "LOT-PP-MOT-001",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000004",
      "component_serial": "LOT-PP-MOT-001-002",
      "deviation_no": "DEV-00002",
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Supplier delivery",
      "source_order_no": null,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null
    }
  ],
  "backward_trace": [
    {
      "lot_no": "FL-TP-0001-RT",
      "item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_kind": "Production receipt",
      "source": "made",
      "order_no": "PO-TP-0001-RT",
      "received_at": "2024-05-03T13:00:00",
      "received_qty": 11.0,
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": null,
      "children": [
        {
          "lot_no": "LOT-RM-A-001",
          "item_code": "RM-A",
          "description": "Rotor blank",
          "lot_kind": "Supplier delivery",
          "source": "supplier",
          "order_no": null,
          "received_at": "2024-05-01T09:00:00",
          "received_qty": 20.0,
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Supplier 01",
          "supplier_batch": "HT1",
          "certificate_doc": "MTC-LOT-RM-A-001",
          "owner": null,
          "location_code": null,
          "supply": {
            "purchase_order_lines": [
              {
                "po_no": "PO-SUP-00001",
                "line_no": 1,
                "po_kind": "Material",
                "vendor_id": "SUP01",
                "item_code": "RM-A",
                "supply_policy": null,
                "ordered_qty": 20,
                "uom": "KG",
                "unit_price_inr": 20,
                "line_amount_inr": null,
                "order_date": "2024-04-01",
                "due_date": "2024-04-25",
                "ship_to": null,
                "lot_no": "LOT-RM-A-001",
                "osp_no": "OSP-00001",
                "received_qty": 20,
                "invoiced_qty": null,
                "line_status": "Closed"
              }
            ],
            "goods_receipts": [
              {
                "grn_no": "GRN-00001",
                "grn_kind": "Supplier delivery",
                "po_no": "PO-SUP-00001",
                "po_line_no": 1,
                "vendor_id": "SUP01",
                "item_code": "RM-A",
                "lot_no": "LOT-RM-A-001",
                "creates_lot": "Y",
                "osp_no": null,
                "delivered_qty": 20,
                "accepted_qty": 20,
                "rejected_qty": 0,
                "received_at": "2024-05-01T09:00:00",
                "received_at_location": null,
                "owner_after": null,
                "supplier_batch": "HB-77",
                "certificate_doc": null,
                "vendor_delivery_note": null
              }
            ],
            "incoming_inspections": [
              {
                "inspection_no": "IQC-00001",
                "grn_no": "GRN-00001",
                "item_code": null,
                "lot_no": "LOT-RM-A-001",
                "inspected_at": "2024-05-01T11:00:00",
                "inspection_location": null,
                "sample_size": 3,
                "checks": null,
                "result": "Accepted",
                "rejected_qty": 0,
                "reason": null,
                "disposition": null,
                "return_doc": null,
                "returned_to_supplier_at": null,
                "inspector_role": null
              }
            ],
            "outside_processing": [
              {
                "osp_no": "OSP-00001",
                "osp_path": null,
                "vendor_id": "SUB01",
                "item_code": "RM-A",
                "operation": "Stress relieving",
                "lot_no": "LOT-RM-A-001",
                "material_po_no": null,
                "material_po_line_no": null,
                "material_grn_no": null,
                "service_po_no": null,
                "service_po_line_no": null,
                "sent_qty": 20,
                "returned_qty": 20,
                "loss_qty": 0,
                "held_qty": null,
                "loss_reason": null,
                "dispatch_doc": null,
                "return_doc": null,
                "return_grn_no": null,
                "dispatched_at": "2024-04-20T09:00:00",
                "expected_return_at": null,
                "returned_at": "2024-04-28T15:00:00",
                "status": "Returned",
                "owner": null,
                "current_location": null,
                "material_unit_price_inr": null,
                "service_rate_inr": null,
                "cost_per_good_unit_inr": null,
                "vendor_name": "Synthetic Heat Treater 01"
              }
            ],
            "invoices": [
              {
                "invoice_no": "SINV-00001",
                "vendor_invoice_ref": null,
                "invoice_kind": "Material",
                "vendor_id": "SUP01",
                "po_no": "PO-SUP-00001",
                "po_line_no": null,
                "item_code": null,
                "lot_no": "LOT-RM-A-001",
                "osp_no": null,
                "invoice_date": "2024-05-03",
                "po_qty": null,
                "received_qty": null,
                "accepted_qty": null,
                "billed_qty": 20,
                "unit_price_inr": null,
                "amount_inr": 400,
                "match_status": "Matched",
                "match_note": null
              }
            ]
          },
          "children": []
        }
      ]
    },
    {
      "lot_no": "LOT-PP-MOT-001",
      "item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_kind": "Supplier delivery",
      "source": "supplier",
      "order_no": null,
      "received_at": "2024-05-04T09:00:00",
      "received_qty": 15.0,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": {
        "purchase_order_lines": [],
        "goods_receipts": [],
        "incoming_inspections": [],
        "outside_processing": [],
        "invoices": []
      },
      "children": []
    }
  ],
  "trace_note": "Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot level (the pump head lot's order and every lot that order used), not per pump.",
  "supply_available": true,
  "inspections": [
    {
      "plan_id": "IP-FG00849-020-1",
      "characteristic": "Flow at rated speed",
      "unit": "L/min",
      "lower_limit": 114.0,
      "upper_limit": 132.0,
      "sampling": "Every unit",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "result_id": "IR-000002",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "sample_no": 2,
      "attempt": 1,
      "measured_value": 122.0,
      "result": "Pass",
      "measured_at": "2024-05-09T10:00:00",
      "nc_no": null,
      "instrument_id": "FLOW-01"
    }
  ],
  "order_inspections": [
    {
      "plan_id": "IP-MC-X-010-1",
      "characteristic": "Rotor outer diameter",
      "unit": "mm",
      "lower_limit": 69.925,
      "upper_limit": 69.96,
      "sampling": "Sample",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "op_no": 10,
      "measured": 5,
      "passed": 5,
      "failed": 0,
      "retests": 0,
      "retest_passed": 0,
      "instruments": [
        "GAU-01"
      ],
      "first_at": "2024-05-09T10:00:00",
      "last_at": "2024-05-09T10:00:00"
    }
  ],
  "instruments": [
    {
      "instrument_id": "FLOW-01",
      "instrument_name": "Flow meter",
      "kind": "Flow meter",
      "work_centre_code": "TEST-RUN",
      "status": "In use",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [
        {
          "calibration_id": "CAL-FLOW-01-01",
          "calibrated_on": "2024-01-01",
          "valid_until": "2024-12-31",
          "result": "Pass",
          "certificate_doc": "CC-FLOW-01-01"
        }
      ],
      "calibrated_on_result_dates": true,
      "uncovered_dates": []
    },
    {
      "instrument_id": "GAU-01",
      "instrument_name": "Bore gauge",
      "kind": "Bore gauge",
      "work_centre_code": "CNC-MC01",
      "status": "Calibration overdue",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [],
      "calibrated_on_result_dates": false,
      "uncovered_dates": [
        "2024-05-09"
      ]
    }
  ],
  "ncs": [
    {
      "nc_no": "NC-00001",
      "order_no": "PO-TP-0001",
      "op_no": 10,
      "item_code": "FG00849",
      "lot_no": null,
      "defect_code": "MNT-01",
      "defect_description": "Coupling misaligned - realigned",
      "qty_affected": 2,
      "disposition": "Rework",
      "status": "Closed",
      "detected_at": "2024-05-08T09:00:00",
      "closed_at": "2024-05-08T12:00:00",
      "scope": "order",
      "this_pump": false
    },
    {
      "nc_no": "NC-00002",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "item_code": "FG00849",
      "lot_no": "LOT-PP-MOT-001",
      "defect_code": "RUN-04",
      "defect_description": "Seized rotor",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Open",
      "detected_at": "2026-10-01T09:00:00",
      "closed_at": null,
      "scope": "order",
      "this_pump": true
    },
    {
      "nc_no": "NC-00003",
      "order_no": "PO-TP-0001-RT",
      "op_no": 10,
      "item_code": "MC-X",
      "lot_no": "LOT-RM-A-001",
      "defect_code": "CST-01",
      "defect_description": "Material defect found at cut",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2024-05-02T10:00:00",
      "closed_at": "2024-05-03T10:00:00",
      "scope": "pump head order",
      "this_pump": false
    }
  ],
  "deviations": [
    {
      "deviation_no": "DEV-00001",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": null,
      "nc_no": "NC-00001",
      "reason": "Accepted as is",
      "status": "Approved",
      "requested_at": "2024-05-08T09:00:00",
      "approved_by": "Quality manager (synthetic role)",
      "approved_at": "2024-05-08T12:00:00",
      "on_this_pump": false
    },
    {
      "deviation_no": "DEV-00002",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": "LOT-PP-MOT-001",
      "nc_no": "NC-00002",
      "reason": "Waiting",
      "status": "Pending",
      "requested_at": "2026-10-01T09:00:00",
      "approved_by": null,
      "approved_at": null,
      "on_this_pump": true
    }
  ],
  "documents": [
    {
      "kind": "finished_lot",
      "key": "FL-TP-0001",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.606905+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "item",
      "key": "FG00849",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.602212+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "route_operation",
      "key": "RT-FG00849-A",
      "op_no": null,
      "documents": [
        {
          "id": 3,
          "target_kind": "route_operation",
          "target_kind_label": "Route operation",
          "target_key": "RT-FG00849-A",
          "op_no": 20,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.637361+05:30",
          "document": {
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
            }
          }
        }
      ]
    },
    {
      "kind": "material_lot",
      "key": "LOT-RM-A-001",
      "op_no": null,
      "documents": [
        {
          "id": 4,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.662061+05:30",
          "document": {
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
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null,
  "documents_note": "A required document counts as present only when the document registry has an approved version of it. The demo seed (manage.py seed_production_documents) makes the test reports (TR-) only for the released pumps of FG00849, so the pumps of the other products show their test report as missing and are not releasable by this gate."
}

export const SERIAL_OK: ProductionSerial = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "definition": "A pump is releasable only when every required check passed (run test and insulation check: the last attempt; final inspection: passed or passed by an approved concession; leak test of its pump head LOT; no open NC of its order; every deviation on it approved) AND every required document has an approved version in the document registry. The generator's own status (sim_serials.status) checks only the records, not the registry; both are shown.",
  "serial": {
    "serial_no": "SN-TP-0001-003",
    "order_no": "PO-TP-0001",
    "finished_lot_no": "FL-TP-0001",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "unit_no": 3,
    "status": "Released",
    "assembled_at": "2024-05-08T10:00:00",
    "released_at": "2024-05-10T18:00:00",
    "scrap_op_no": null,
    "nc_no": null,
    "release_note": "Released (test)",
    "location_code": "03",
    "test_report_doc": "TR-SN-TP-0001-003",
    "required_documents": [
      "DRG-FG00849",
      "WI-FG00849-A-020",
      "MTC-LOT-RM-A-001",
      "TR-SN-TP-0001-003"
    ],
    "pump_head_lot_no": "FL-TP-0001-RT",
    "motor_serial": "LOT-PP-MOT-001-003"
  },
  "order": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "status": "Closed",
    "planned_qty": 10,
    "good_qty": 10,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001",
    "received_at": "2024-05-10T18:00:00"
  },
  "pump_head_order": {
    "order_no": "PO-TP-0001-RT",
    "level": "machined",
    "level_label": "Machined component",
    "item_code": "MC-X",
    "description": "Machined rotor set (synthetic item)",
    "status": "Closed",
    "planned_qty": 11,
    "good_qty": 11,
    "scrap_qty": 1,
    "finished_lot_no": "FL-TP-0001-RT",
    "received_at": "2024-05-03T13:00:00"
  },
  "release": {
    "generator_status": "Released",
    "release_note": "Released (test)",
    "released_at": "2024-05-10T18:00:00",
    "location_code": "03",
    "checks_ok": true,
    "documents_ok": true,
    "documents_required": 4,
    "documents_present": 4,
    "documents_missing": [],
    "releasable": true,
    "agrees_with_generator": true,
    "reasons": []
  },
  "checks": [
    {
      "key": "run_test",
      "label": "Run test (flow, pressure, vibration), last attempt",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "insulation",
      "label": "Insulation check, last attempt",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "final_inspection",
      "label": "Final inspection",
      "level": "pump",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "leak_test",
      "label": "Leak test of its pump head lot",
      "level": "lot",
      "value": "Pass",
      "ok": true
    },
    {
      "key": "no_open_nc",
      "label": "No open NC of its order",
      "level": "order",
      "value": "None open",
      "ok": true
    },
    {
      "key": "deviations_approved",
      "label": "Every deviation on the pump approved",
      "level": "pump",
      "value": "No deviation",
      "ok": true
    }
  ],
  "documents_check": [
    {
      "doc_no": "DRG-FG00849",
      "kind": "drawing",
      "present": true,
      "status": "approved",
      "document_id": 1,
      "title": "Pump drawing",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/1/download"
    },
    {
      "doc_no": "WI-FG00849-A-020",
      "kind": "work_instruction",
      "present": true,
      "status": "approved",
      "document_id": 2,
      "title": "Run test",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/2/download"
    },
    {
      "doc_no": "MTC-LOT-RM-A-001",
      "kind": "material_certificate",
      "present": true,
      "status": "approved",
      "document_id": 3,
      "title": "Certificate",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/3/download"
    },
    {
      "doc_no": "TR-SN-TP-0001-003",
      "kind": "test_report",
      "present": true,
      "status": "approved",
      "document_id": 4,
      "title": "Test report",
      "approved_version_no": 1,
      "effective_from": "2026-12-15",
      "download_url": "/api/registry/versions/4/download"
    }
  ],
  "as_built": [
    {
      "line": 1,
      "bom_line_no": 10,
      "role": "Pump head",
      "component_item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_no": "FL-TP-0001-RT",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000002",
      "component_serial": null,
      "deviation_no": null,
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Production receipt",
      "source_order_no": "PO-TP-0001-RT",
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null
    },
    {
      "line": 2,
      "bom_line_no": 20,
      "role": "Motor",
      "component_item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_no": "LOT-PP-MOT-001",
      "qty": 1.0,
      "uom": "EA",
      "issue_id": "MI-000004",
      "component_serial": "LOT-PP-MOT-001-003",
      "deviation_no": null,
      "consumed_at": "2024-05-08T10:00:00",
      "lot_kind": "Supplier delivery",
      "source_order_no": null,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null
    }
  ],
  "backward_trace": [
    {
      "lot_no": "FL-TP-0001-RT",
      "item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "lot_kind": "Production receipt",
      "source": "made",
      "order_no": "PO-TP-0001-RT",
      "received_at": "2024-05-03T13:00:00",
      "received_qty": 11.0,
      "supplier_id": null,
      "supplier_name": null,
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": null,
      "children": [
        {
          "lot_no": "LOT-RM-A-001",
          "item_code": "RM-A",
          "description": "Rotor blank",
          "lot_kind": "Supplier delivery",
          "source": "supplier",
          "order_no": null,
          "received_at": "2024-05-01T09:00:00",
          "received_qty": 20.0,
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Supplier 01",
          "supplier_batch": "HT1",
          "certificate_doc": "MTC-LOT-RM-A-001",
          "owner": null,
          "location_code": null,
          "supply": null,
          "children": []
        }
      ]
    },
    {
      "lot_no": "LOT-PP-MOT-001",
      "item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "lot_kind": "Supplier delivery",
      "source": "supplier",
      "order_no": null,
      "received_at": "2024-05-04T09:00:00",
      "received_qty": 15.0,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "supplier_batch": null,
      "certificate_doc": null,
      "owner": null,
      "location_code": null,
      "supply": null,
      "children": []
    }
  ],
  "trace_note": "Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot level (the pump head lot's order and every lot that order used), not per pump.",
  "supply_available": false,
  "inspections": [
    {
      "plan_id": "IP-FG00849-020-1",
      "characteristic": "Flow at rated speed",
      "unit": "L/min",
      "lower_limit": 114.0,
      "upper_limit": 132.0,
      "sampling": "Every unit",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "result_id": "IR-000003",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "sample_no": 3,
      "attempt": 1,
      "measured_value": 123.0,
      "result": "Pass",
      "measured_at": "2024-05-09T10:00:00",
      "nc_no": null,
      "instrument_id": "FLOW-01"
    }
  ],
  "order_inspections": [
    {
      "plan_id": "IP-MC-X-010-1",
      "characteristic": "Rotor outer diameter",
      "unit": "mm",
      "lower_limit": 69.925,
      "upper_limit": 69.96,
      "sampling": "Sample",
      "limit_source": null,
      "plan_approval_status": null,
      "spec_doc": null,
      "test_procedure_doc": null,
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "op_no": 10,
      "measured": 5,
      "passed": 5,
      "failed": 0,
      "retests": 0,
      "retest_passed": 0,
      "instruments": [
        "GAU-01"
      ],
      "first_at": "2024-05-09T10:00:00",
      "last_at": "2024-05-09T10:00:00"
    }
  ],
  "instruments": [
    {
      "instrument_id": "FLOW-01",
      "instrument_name": "Flow meter",
      "kind": "Flow meter",
      "work_centre_code": "TEST-RUN",
      "status": "In use",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [
        {
          "calibration_id": "CAL-FLOW-01-01",
          "calibrated_on": "2024-01-01",
          "valid_until": "2024-12-31",
          "result": "Pass",
          "certificate_doc": "CC-FLOW-01-01"
        }
      ],
      "calibrated_on_result_dates": true,
      "uncovered_dates": []
    },
    {
      "instrument_id": "GAU-01",
      "instrument_name": "Bore gauge",
      "kind": "Bore gauge",
      "work_centre_code": "CNC-MC01",
      "status": "Calibration overdue",
      "used_from": "2024-05-09",
      "used_to": "2024-05-09",
      "calibrations": [],
      "calibrated_on_result_dates": false,
      "uncovered_dates": [
        "2024-05-09"
      ]
    }
  ],
  "ncs": [
    {
      "nc_no": "NC-00001",
      "order_no": "PO-TP-0001",
      "op_no": 10,
      "item_code": "FG00849",
      "lot_no": null,
      "defect_code": "MNT-01",
      "defect_description": "Coupling misaligned - realigned",
      "qty_affected": 2,
      "disposition": "Rework",
      "status": "Closed",
      "detected_at": "2024-05-08T09:00:00",
      "closed_at": "2024-05-08T12:00:00",
      "scope": "order",
      "this_pump": false
    },
    {
      "nc_no": "NC-00002",
      "order_no": "PO-TP-0001",
      "op_no": 20,
      "item_code": "FG00849",
      "lot_no": "LOT-PP-MOT-001",
      "defect_code": "RUN-04",
      "defect_description": "Seized rotor",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2026-10-01T09:00:00",
      "closed_at": "2024-05-10T12:00:00",
      "scope": "order",
      "this_pump": false
    },
    {
      "nc_no": "NC-00003",
      "order_no": "PO-TP-0001-RT",
      "op_no": 10,
      "item_code": "MC-X",
      "lot_no": "LOT-RM-A-001",
      "defect_code": "CST-01",
      "defect_description": "Material defect found at cut",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2024-05-02T10:00:00",
      "closed_at": "2024-05-03T10:00:00",
      "scope": "pump head order",
      "this_pump": false
    }
  ],
  "deviations": [
    {
      "deviation_no": "DEV-00001",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": null,
      "nc_no": "NC-00001",
      "reason": "Accepted as is",
      "status": "Approved",
      "requested_at": "2024-05-08T09:00:00",
      "approved_by": "Quality manager (synthetic role)",
      "approved_at": "2024-05-08T12:00:00",
      "on_this_pump": false
    },
    {
      "deviation_no": "DEV-00002",
      "order_no": "PO-TP-0001",
      "kind": "Concession",
      "item_code": "FG00849",
      "bom_line_no": null,
      "lot_no": "LOT-PP-MOT-001",
      "nc_no": "NC-00002",
      "reason": "Waiting",
      "status": "Pending",
      "requested_at": "2026-10-01T09:00:00",
      "approved_by": null,
      "approved_at": null,
      "on_this_pump": false
    }
  ],
  "documents": [
    {
      "kind": "serial",
      "key": "SN-TP-0001-003",
      "op_no": null,
      "documents": [
        {
          "id": 5,
          "target_kind": "serial",
          "target_kind_label": "Serial number",
          "target_key": "SN-TP-0001-003",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:15.821293+05:30",
          "document": {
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
            }
          }
        }
      ]
    },
    {
      "kind": "finished_lot",
      "key": "FL-TP-0001",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.606905+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "item",
      "key": "FG00849",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.602212+05:30",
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
            }
          }
        }
      ]
    },
    {
      "kind": "route_operation",
      "key": "RT-FG00849-A",
      "op_no": null,
      "documents": [
        {
          "id": 3,
          "target_kind": "route_operation",
          "target_kind_label": "Route operation",
          "target_key": "RT-FG00849-A",
          "op_no": 20,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.637361+05:30",
          "document": {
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
            }
          }
        }
      ]
    },
    {
      "kind": "material_lot",
      "key": "LOT-RM-A-001",
      "op_no": null,
      "documents": [
        {
          "id": 4,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.662061+05:30",
          "document": {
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
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null,
  "documents_note": "A required document counts as present only when the document registry has an approved version of it. The demo seed (manage.py seed_production_documents) makes the test reports (TR-) only for the released pumps of FG00849, so the pumps of the other products show their test report as missing and are not releasable by this gate."
}

export const AFFECTED: ProductionAffected = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "lot": {
    "lot_no": "LOT-RM-A-001",
    "lot_kind": "Supplier delivery",
    "item_code": "RM-A",
    "description": "Rotor blank",
    "uom": "EA",
    "supplier_id": "SUP01",
    "supplier_name": "Synthetic Supplier 01",
    "supplier_batch": "HT1",
    "source_order_no": null,
    "received_at": "2024-05-01T09:00:00",
    "received_qty": 20.0,
    "unit_price_inr": 45.0,
    "certificate_doc": "MTC-LOT-RM-A-001",
    "kind": "material"
  },
  "made_lots": [
    {
      "lot_no": "FL-TP-0001-RT",
      "item_code": "MC-X",
      "description": "Machined rotor set (synthetic item)",
      "level": "machined",
      "order_no": "PO-TP-0001-RT",
      "via_lot_no": "LOT-RM-A-001",
      "depth": 1,
      "product_code": "FG00849"
    }
  ],
  "finished_lots": [
    {
      "finished_lot_no": "FL-TP-0001",
      "order_no": "PO-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "order_date": "2024-05-10",
      "qty_received": 10,
      "received_at": "2024-05-10T18:00:00",
      "serials": 11,
      "released": 9,
      "held": 1,
      "scrapped": 1
    }
  ],
  "serials": [
    {
      "serial_no": "SN-TP-0001-001",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-002",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Held",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-003",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-004",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-005",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-006",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-007",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-008",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-009",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-010",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    },
    {
      "serial_no": "SN-TP-0001-011",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Scrapped",
      "via_lot_no": "FL-TP-0001-RT",
      "via_role": "Pump head"
    }
  ],
  "counts": {
    "made_lots": 1,
    "finished_orders": 1,
    "finished_lots_with_serials": 1,
    "serials": 11,
    "released": 9,
    "held": 1,
    "scrapped": 1,
    "products": 1
  },
  "truncated": false,
  "limit": 500,
  "note": "Pump heads and machined parts have no serial numbers: below the pump head the trace is at lot level (the pump head lot's order and every lot that order used), not per pump."
}

export const TRACE_BACK: ProductionTrace = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": null,
  "lot": {
    "lot_no": "LOT-RM-A-001",
    "lot_kind": "Supplier delivery",
    "item_code": "RM-A",
    "description": "Rotor blank",
    "uom": "EA",
    "supplier_id": "SUP01",
    "supplier_name": "Synthetic Supplier 01",
    "supplier_batch": "HT1",
    "source_order_no": null,
    "received_at": "2024-05-01T09:00:00",
    "received_qty": 20.0,
    "unit_price_inr": 45.0,
    "certificate_doc": "MTC-LOT-RM-A-001",
    "kind": "material"
  },
  "direction": "backwards",
  "tree": null,
  "where_used": [
    {
      "issue_id": "MI-000001",
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "item_code": "MC-X",
      "qty": 12.0,
      "uom": "EA",
      "reason": "Normal",
      "op_no": 10,
      "issued_at": "2024-05-02T06:00:00",
      "chain": [
        {
          "order_no": "PO-TP-0001-RT",
          "level": "machined",
          "item_code": "MC-X",
          "finished_lot_no": "FL-TP-0001-RT"
        },
        {
          "order_no": "PO-TP-0001",
          "level": "finished",
          "item_code": "FG00849",
          "finished_lot_no": "FL-TP-0001"
        }
      ],
      "product_code": "FG00849",
      "product_description": "Trochoid pump PR-123-2C 7.5kW",
      "top_order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "finished_received_at": "2024-05-10T18:00:00",
      "finished_qty": 10
    }
  ],
  "lot_ncs": [
    {
      "nc_no": "NC-00003",
      "order_no": "PO-TP-0001-RT",
      "op_no": 10,
      "item_code": "MC-X",
      "lot_no": "LOT-RM-A-001",
      "defect_code": "CST-01",
      "defect_description": "Material defect found at cut",
      "qty_affected": 1,
      "disposition": "Scrap",
      "status": "Closed",
      "detected_at": "2024-05-02T10:00:00",
      "closed_at": "2024-05-03T10:00:00"
    }
  ],
  "documents": [
    {
      "kind": "material_lot",
      "key": "LOT-RM-A-001",
      "op_no": null,
      "documents": [
        {
          "id": 4,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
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
          "note": "",
          "created_by": "",
          "created_at": "2026-12-15T14:05:06.662061+05:30",
          "document": {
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
            }
          }
        }
      ]
    },
    {
      "kind": "finished_lot",
      "key": "FL-TP-0001",
      "op_no": null,
      "documents": [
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
          "created_at": "2026-12-15T14:05:06.606905+05:30",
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
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null,
  "affected": {
    "made_lots": 1,
    "finished_orders": 1,
    "finished_lots_with_serials": 1,
    "serials": 11,
    "released": 9,
    "held": 1,
    "scrapped": 1,
    "products": 1
  }
}
