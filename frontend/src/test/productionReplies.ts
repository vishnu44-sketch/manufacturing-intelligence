// 14-Dec: replies of the Production page's API in their REAL shape - made by portal/production.py from the small
// fixture of portal/tests/test_production.py (one finished pump order PO-TP-0001 fed by one machined order
// PO-TP-0001-RT; a real SI line SI 7 row 10; two months of the real stock ledger), with registry documents added to
// the traces. Used by ProductionPage.test.tsx.
import type {
  ProductionCost, ProductionLots, ProductionMaterial, ProductionOverview, ProductionQuality, ProductionTime, ProductionTrace,
  ProductionYield,
} from '../productionTypes'

export const SIM_NOTE = "Simulated production records (demo): the production orders, routes, lots, material issues, operations, inspections, non-conformances and receipts were generated for the pilot (the TP trochoid pumps FG00849 and FG01241). Each finished-product order is anchored on a real finished-goods receipt line (SI) - its quantity and date are real; everything inside the order is simulated. They are not real production data of any company."

export const OVERVIEW: ProductionOverview = {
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
  "choices": {
    "products": [
      {
        "product_code": "FG00849",
        "description": "Trochoid pump PR-123-2C 7.5kW",
        "orders": 1,
        "units": 10
      }
    ],
    "levels": [
      {
        "level": "finished",
        "label": "Finished product"
      },
      {
        "level": "subassembly",
        "label": "Subassembly"
      },
      {
        "level": "machined",
        "label": "Machined component"
      }
    ],
    "date_from": "2024-05-10",
    "date_to": "2024-05-10"
  },
  "stock_date": "2026-10-31",
  "tiles": {
    "orders": 2,
    "finished_orders": 1,
    "finished_units": 10,
    "first_order_date": "2024-05-10",
    "last_order_date": "2024-05-10",
    "scrap_qty": 2,
    "rework_qty": 2,
    "scrap_pct": 8.7,
    "material_lots_used": 3,
    "planned_material_inr": 11577.5,
    "actual_material_inr": 12750.0,
    "material_variance_inr": 1172.5,
    "material_variance_pct": 10.13,
    "planned_operation_inr": 700.0,
    "actual_operation_inr": 860.0,
    "operation_variance_pct": 22.86,
    "scrap_material_inr": 1155.0,
    "inspection_results": 16,
    "first_pass_acceptance_pct": 93.75,
    "ncs": 3,
    "open_ncs": 1,
    "wip_orders": 0
  },
  "levels": [
    {
      "level": "finished",
      "label": "Finished product",
      "orders": 1,
      "planned_qty": 10,
      "started_qty": 11,
      "good_qty": 10,
      "scrap_qty": 1,
      "rework_qty": 2,
      "scrap_pct": 9.09,
      "yield_pct": 90.91,
      "first_pass_yield_pct": 72.73
    },
    {
      "level": "machined",
      "label": "Machined component",
      "orders": 1,
      "planned_qty": 11,
      "started_qty": 12,
      "good_qty": 11,
      "scrap_qty": 1,
      "rework_qty": 0,
      "scrap_pct": 8.33,
      "yield_pct": 91.67,
      "first_pass_yield_pct": 91.67
    }
  ],
  "checks": [
    {
      "key": "received_plus_scrap",
      "label": "Received + scrap = started, for every order",
      "ok": true,
      "checked": 2,
      "problems": 0,
      "detail": "Every order's received quantity equals its good output, and good + scrap equals the units started."
    },
    {
      "key": "operations",
      "label": "Each operation: input = good + scrap; the last one's good output = the order's",
      "ok": true,
      "checked": 2,
      "problems": 0,
      "detail": "Checked on every operation log."
    },
    {
      "key": "lots",
      "label": "No lot issued beyond what it received, nor before it was received",
      "ok": true,
      "checked": 3,
      "problems": 0,
      "detail": "Checked on every material lot and issue."
    },
    {
      "key": "material_cost",
      "label": "Each order's material cost = the sum of its issues",
      "ok": true,
      "checked": 2,
      "problems": 0,
      "detail": "Actual material cost against the issues at their lot prices."
    },
    {
      "key": "real_si",
      "label": "Finished-product orders = the real SI receipt lines (quantity and date)",
      "ok": true,
      "checked": 1,
      "problems": 0,
      "detail": "Each finished-product order against its real finished-goods receipt line in fact_stock_ledger."
    }
  ],
  "machines": [
    {
      "machine_id": "MC01",
      "operations": 1
    }
  ],
  "wip_note": "No work in progress: every simulated order of the pilot is anchored on a finished-goods receipt that has already happened, so all orders are Closed or Completed. Orders in progress appear here once unanchored orders are added."
}

export const MATERIAL: ProductionMaterial = {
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
  "definition": "Material variance = issued - good output x gross BOM quantity per unit (planned). In INR: actual material cost (issues at their lot prices) - planned material cost (good output x gross BOM quantity x standard price) = quantity part ((issued - planned) x the standard price of the line's component) + price part (the rest: lot prices against standard prices).",
  "real_check": {
    "real": true,
    "note": "Real data (fact_stock_ledger): the value of the raw materials and consumables issued to production (MR documents) and of the finished goods received from production (SI documents), per calendar month of the posting date. The real data has no production orders: no document holds both an issue and a receipt, so it cannot say which material went into which product. The product and level filters do not apply to it; only the dates do.",
    "months": [
      {
        "month": "May 2024",
        "month_start": "2024-05-01",
        "raw_material_issue_inr": 540.0,
        "consumables_issue_inr": 100.0,
        "other_issue_inr": 0.0,
        "issue_inr": 640.0,
        "receipt_inr": 300000.0,
        "receipt_qty": 10.0,
        "issue_lines": 2,
        "receipt_lines": 1,
        "issue_to_receipt_pct": 0.21
      },
      {
        "month": "Jun 2024",
        "month_start": "2024-06-01",
        "raw_material_issue_inr": 2000.0,
        "consumables_issue_inr": 0.0,
        "other_issue_inr": 0.0,
        "issue_inr": 2000.0,
        "receipt_inr": 5000.0,
        "receipt_qty": 5.0,
        "issue_lines": 1,
        "receipt_lines": 1,
        "issue_to_receipt_pct": 40.0
      }
    ],
    "totals": {
      "raw_material_issue_inr": 2540.0,
      "consumables_issue_inr": 100.0,
      "issue_inr": 2640.0,
      "receipt_inr": 305000.0,
      "issue_to_receipt_pct": 0.87
    }
  },
  "orders": [
    {
      "order_no": "PO-TP-0001",
      "level": "finished",
      "item_code": "FG00849",
      "product_code": "FG00849",
      "order_date": "2024-05-10",
      "good_qty": 10,
      "planned_inr": 11000.0,
      "actual_inr": 12210.0,
      "variance_inr": 1210.0,
      "variance_pct": 11.0,
      "quantity_variance_inr": 1100.0,
      "price_variance_inr": 110.0
    },
    {
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "item_code": "MC-X",
      "product_code": "FG00849",
      "order_date": "2024-05-10",
      "good_qty": 11,
      "planned_inr": 577.5,
      "actual_inr": 540.0,
      "variance_inr": -37.5,
      "variance_pct": -6.49,
      "quantity_variance_inr": 22.5,
      "price_variance_inr": -60.0
    }
  ],
  "components": [
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "line_no": 20,
      "component_code": "PP-MOT",
      "component_description": "Motor 7.5 kW",
      "role": "Motor",
      "uom": "EA",
      "gross_qty_per": 1.0,
      "scrap_pct_planned": 0.0,
      "std_price_inr": 1000.0,
      "orders": 1,
      "good_output": 10,
      "planned_qty": 10.0,
      "issued_qty": 11.0,
      "substitute_qty": 0.0,
      "planned_inr": 10000.0,
      "actual_inr": 11220.0,
      "quantity_variance_inr": 1000.0,
      "issued_by_reason": {
        "Normal": 10.0,
        "Replacement for scrap": 1.0
      },
      "variance_qty": 1.0,
      "variance_pct": 10.0,
      "variance_inr": 1220.0,
      "price_variance_inr": 220.0
    },
    {
      "product_code": "FG00849",
      "level": "machined",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "line_no": 10,
      "component_code": "RM-A",
      "component_description": "Rotor blank",
      "role": "Raw stock",
      "uom": "EA",
      "gross_qty_per": 1.05,
      "scrap_pct_planned": 5.0,
      "std_price_inr": 50.0,
      "orders": 1,
      "good_output": 11,
      "planned_qty": 11.55,
      "issued_qty": 12.0,
      "substitute_qty": 0.0,
      "planned_inr": 577.5,
      "actual_inr": 540.0,
      "quantity_variance_inr": 22.5,
      "issued_by_reason": {
        "Normal": 12.0
      },
      "variance_qty": 0.45,
      "variance_pct": 3.9,
      "variance_inr": -37.5,
      "price_variance_inr": -60.0
    },
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "line_no": 10,
      "component_code": "MC-X",
      "component_description": "Machined rotor set (synthetic item)",
      "role": "Rotor set",
      "uom": "EA",
      "gross_qty_per": 1.0,
      "scrap_pct_planned": 0.0,
      "std_price_inr": 100.0,
      "orders": 1,
      "good_output": 10,
      "planned_qty": 10.0,
      "issued_qty": 11.0,
      "substitute_qty": 0.0,
      "planned_inr": 1000.0,
      "actual_inr": 990.0,
      "quantity_variance_inr": 100.0,
      "issued_by_reason": {
        "Normal": 10.0,
        "Replacement for scrap": 1.0
      },
      "variance_qty": 1.0,
      "variance_pct": 10.0,
      "variance_inr": -10.0,
      "price_variance_inr": -110.0
    }
  ],
  "totals": {
    "orders": 2,
    "planned_inr": 11577.5,
    "actual_inr": 12750.0,
    "variance_inr": 1172.5,
    "variance_pct": 10.13,
    "quantity_variance_inr": 1122.5,
    "price_variance_inr": 50.0
  }
}

export const YIELD: ProductionYield = {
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
  "definition": "Scrap % = units scrapped / units started. Yield % = good / started. First-pass yield % = (good - reworked) / started; per operation (input - scrap - rework) / input.",
  "by_operation": [
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 10,
      "description": "Mount",
      "work_centre_code": "ASSY-FIN",
      "planned_scrap_pct": 0.0,
      "orders": 1,
      "input_qty": 11,
      "good_qty": 11,
      "scrap_qty": 0,
      "rework_qty": 2,
      "scrap_pct": 0.0,
      "rework_pct": 18.18,
      "first_pass_yield_pct": 81.82,
      "top_reasons": [
        {
          "defect_code": "MNT-01",
          "description": "Coupling misaligned - realigned",
          "disposition": "Rework",
          "qty": 2,
          "ncs": 1,
          "orders": 1
        }
      ]
    },
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 20,
      "description": "Run test",
      "work_centre_code": "TEST-RUN",
      "planned_scrap_pct": 0.3,
      "orders": 1,
      "input_qty": 11,
      "good_qty": 10,
      "scrap_qty": 1,
      "rework_qty": 0,
      "scrap_pct": 9.09,
      "rework_pct": 0.0,
      "first_pass_yield_pct": 90.91,
      "top_reasons": [
        {
          "defect_code": "RUN-04",
          "description": "Seized rotor",
          "disposition": "Scrap",
          "qty": 1,
          "ncs": 1,
          "orders": 1
        }
      ]
    },
    {
      "product_code": "FG00849",
      "level": "machined",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "routing_id": "RT-MC-X-A",
      "op_no": 10,
      "description": "CNC turning",
      "work_centre_code": "CNC-MC01",
      "planned_scrap_pct": 3.0,
      "orders": 1,
      "input_qty": 12,
      "good_qty": 11,
      "scrap_qty": 1,
      "rework_qty": 0,
      "scrap_pct": 8.33,
      "rework_pct": 0.0,
      "first_pass_yield_pct": 91.67,
      "top_reasons": [
        {
          "defect_code": "CST-01",
          "description": "Material defect found at cut",
          "disposition": "Scrap",
          "qty": 1,
          "ncs": 1,
          "orders": 1
        }
      ]
    }
  ],
  "by_item": [
    {
      "level": "finished",
      "label": "Finished product",
      "orders": 1,
      "planned_qty": 10,
      "started_qty": 11,
      "good_qty": 10,
      "scrap_qty": 1,
      "rework_qty": 2,
      "scrap_pct": 9.09,
      "yield_pct": 90.91,
      "first_pass_yield_pct": 72.73,
      "product_code": "FG00849",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW"
    },
    {
      "level": "machined",
      "label": "Machined component",
      "orders": 1,
      "planned_qty": 11,
      "started_qty": 12,
      "good_qty": 11,
      "scrap_qty": 1,
      "rework_qty": 0,
      "scrap_pct": 8.33,
      "yield_pct": 91.67,
      "first_pass_yield_pct": 91.67,
      "product_code": "FG00849",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)"
    }
  ],
  "levels": [
    {
      "level": "finished",
      "label": "Finished product",
      "orders": 1,
      "planned_qty": 10,
      "started_qty": 11,
      "good_qty": 10,
      "scrap_qty": 1,
      "rework_qty": 2,
      "scrap_pct": 9.09,
      "yield_pct": 90.91,
      "first_pass_yield_pct": 72.73
    },
    {
      "level": "machined",
      "label": "Machined component",
      "orders": 1,
      "planned_qty": 11,
      "started_qty": 12,
      "good_qty": 11,
      "scrap_qty": 1,
      "rework_qty": 0,
      "scrap_pct": 8.33,
      "yield_pct": 91.67,
      "first_pass_yield_pct": 91.67
    }
  ],
  "reasons": [
    {
      "defect_code": "MNT-01",
      "description": "Coupling misaligned - realigned",
      "disposition": "Rework",
      "qty": 2,
      "ncs": 1,
      "orders": 1
    },
    {
      "defect_code": "CST-01",
      "description": "Material defect found at cut",
      "disposition": "Scrap",
      "qty": 1,
      "ncs": 1,
      "orders": 1
    },
    {
      "defect_code": "RUN-04",
      "description": "Seized rotor",
      "disposition": "Scrap",
      "qty": 1,
      "ncs": 1,
      "orders": 1
    }
  ]
}

export const TIME: ProductionTime = {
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
  "definition": "Planned minutes = setup + run per unit x the units that reached the operation; actual = setup + run (rework included) + downtime. Time efficiency % = planned / actual x 100 (under 100 = slower than plan).",
  "by_operation": [
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 10,
      "description": "Mount",
      "work_centre_code": "ASSY-FIN",
      "planned_scrap_pct": 0.0,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 20.0,
      "actual_setup_min": 22.0,
      "planned_run_min": 100.0,
      "actual_run_min": 110.0,
      "downtime_min": 0.0,
      "planned_min": 120.0,
      "actual_min": 132.0,
      "variance_min": 12.0,
      "variance_pct": 10.0,
      "efficiency_pct": 90.91
    },
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 20,
      "description": "Run test",
      "work_centre_code": "TEST-RUN",
      "planned_scrap_pct": 0.3,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 10.0,
      "actual_setup_min": 10.0,
      "planned_run_min": 50.0,
      "actual_run_min": 80.0,
      "downtime_min": 10.0,
      "planned_min": 60.0,
      "actual_min": 100.0,
      "variance_min": 40.0,
      "variance_pct": 66.67,
      "efficiency_pct": 60.0
    },
    {
      "product_code": "FG00849",
      "level": "machined",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "routing_id": "RT-MC-X-A",
      "op_no": 10,
      "description": "CNC turning",
      "work_centre_code": "CNC-MC01",
      "planned_scrap_pct": 3.0,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 15.0,
      "actual_setup_min": 15.0,
      "planned_run_min": 60.0,
      "actual_run_min": 66.0,
      "downtime_min": 9.0,
      "planned_min": 75.0,
      "actual_min": 90.0,
      "variance_min": 15.0,
      "variance_pct": 20.0,
      "efficiency_pct": 83.33
    }
  ],
  "slowest_operations": [
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 20,
      "description": "Run test",
      "work_centre_code": "TEST-RUN",
      "planned_scrap_pct": 0.3,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 10.0,
      "actual_setup_min": 10.0,
      "planned_run_min": 50.0,
      "actual_run_min": 80.0,
      "downtime_min": 10.0,
      "planned_min": 60.0,
      "actual_min": 100.0,
      "variance_min": 40.0,
      "variance_pct": 66.67,
      "efficiency_pct": 60.0
    },
    {
      "product_code": "FG00849",
      "level": "machined",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "routing_id": "RT-MC-X-A",
      "op_no": 10,
      "description": "CNC turning",
      "work_centre_code": "CNC-MC01",
      "planned_scrap_pct": 3.0,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 15.0,
      "actual_setup_min": 15.0,
      "planned_run_min": 60.0,
      "actual_run_min": 66.0,
      "downtime_min": 9.0,
      "planned_min": 75.0,
      "actual_min": 90.0,
      "variance_min": 15.0,
      "variance_pct": 20.0,
      "efficiency_pct": 83.33
    },
    {
      "product_code": "FG00849",
      "level": "finished",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "routing_id": "RT-FG00849-A",
      "op_no": 10,
      "description": "Mount",
      "work_centre_code": "ASSY-FIN",
      "planned_scrap_pct": 0.0,
      "orders": 1,
      "operations": 1,
      "planned_setup_min": 20.0,
      "actual_setup_min": 22.0,
      "planned_run_min": 100.0,
      "actual_run_min": 110.0,
      "downtime_min": 0.0,
      "planned_min": 120.0,
      "actual_min": 132.0,
      "variance_min": 12.0,
      "variance_pct": 10.0,
      "efficiency_pct": 90.91
    }
  ],
  "slowest_runs": [
    {
      "log_id": "OL-000003",
      "order_no": "PO-TP-0001",
      "item_code": "FG00849",
      "product_code": "FG00849",
      "op_no": 20,
      "description": "Run test",
      "work_centre_code": "TEST-RUN",
      "machine_id": null,
      "run_end": "2024-05-02T11:00:00",
      "planned_min": 60.0,
      "actual_min": 100.0,
      "ratio": 1.667,
      "downtime_min": 10.0,
      "downtime_reason": "Tool change"
    },
    {
      "log_id": "OL-000001",
      "order_no": "PO-TP-0001-RT",
      "item_code": "MC-X",
      "product_code": "FG00849",
      "op_no": 10,
      "description": "CNC turning",
      "work_centre_code": "CNC-MC01",
      "machine_id": "MC01",
      "run_end": "2024-05-02T10:00:00",
      "planned_min": 75.0,
      "actual_min": 90.0,
      "ratio": 1.2,
      "downtime_min": 9.0,
      "downtime_reason": "Tool change"
    },
    {
      "log_id": "OL-000002",
      "order_no": "PO-TP-0001",
      "item_code": "FG00849",
      "product_code": "FG00849",
      "op_no": 10,
      "description": "Mount",
      "work_centre_code": "ASSY-FIN",
      "machine_id": null,
      "run_end": "2024-05-02T10:00:00",
      "planned_min": 120.0,
      "actual_min": 132.0,
      "ratio": 1.1,
      "downtime_min": 0.0,
      "downtime_reason": null
    }
  ],
  "work_centres": [
    {
      "work_centre_code": "ASSY-FIN",
      "name": "Final assembly",
      "kind": "manual",
      "machine_id": null,
      "hourly_rate_inr": 450.0,
      "operations": 1,
      "planned_hours": 2.0,
      "actual_hours": 2.2,
      "downtime_hours": 0.0,
      "efficiency_pct": 90.91
    },
    {
      "work_centre_code": "CNC-MC01",
      "name": "CNC turning on MC01",
      "kind": "machine",
      "machine_id": "MC01",
      "hourly_rate_inr": 700.0,
      "operations": 1,
      "planned_hours": 1.2,
      "actual_hours": 1.5,
      "downtime_hours": 0.1,
      "efficiency_pct": 83.33
    },
    {
      "work_centre_code": "TEST-RUN",
      "name": "Run test",
      "kind": "test",
      "machine_id": null,
      "hourly_rate_inr": 600.0,
      "operations": 1,
      "planned_hours": 1.0,
      "actual_hours": 1.7,
      "downtime_hours": 0.2,
      "efficiency_pct": 60.0
    }
  ],
  "lead_times": [
    {
      "level": "finished",
      "label": "Finished product",
      "orders": 1,
      "planned_avg_hours": 60.0,
      "actual_avg_hours": 54.0,
      "actual_max_hours": 54.0
    },
    {
      "level": "machined",
      "label": "Machined component",
      "orders": 1,
      "planned_avg_hours": 24.0,
      "actual_avg_hours": 30.0,
      "actual_max_hours": 30.0
    }
  ],
  "wip": {
    "orders": [],
    "note": "No work in progress: every simulated order of the pilot is anchored on a finished-goods receipt that has already happened, so all orders are Closed or Completed. Orders in progress appear here once unanchored orders are added."
  }
}

export const QUALITY: ProductionQuality = {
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
  "definition": "First-pass acceptance % = results that passed at the first test (attempt 1) / results measured at the first test. Every failure is on a non-conformance (NC). A recurring defect code is one on 2 or more NCs.",
  "stock_date": "2026-10-31",
  "totals": {
    "results": 16,
    "first_tests": 16,
    "first_passed": 15,
    "first_pass_pct": 93.75,
    "failed": 1,
    "ncs": 3,
    "open_ncs": 1,
    "recurring_codes": 0
  },
  "by_characteristic": [
    {
      "plan_id": "IP-FG00849-020-1",
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "product_codes": [
        "FG00849"
      ],
      "op_no": 20,
      "op_description": "Run test",
      "characteristic": "Flow at rated speed",
      "unit": "L/min",
      "nominal": 123.0,
      "lower_limit": 114.0,
      "upper_limit": 132.0,
      "sampling": "Every unit",
      "sample_size": null,
      "orders": 1,
      "measured": 11,
      "passed": 10,
      "failed": 1,
      "first_pass_pct": 90.91,
      "retests": 0,
      "retest_passed": 0,
      "min_value": 100.0,
      "max_value": 130.0
    },
    {
      "plan_id": "IP-MC-X-010-1",
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "product_codes": [
        "FG00849"
      ],
      "op_no": 10,
      "op_description": "CNC turning",
      "characteristic": "Rotor outer diameter",
      "unit": "mm",
      "nominal": 69.94,
      "lower_limit": 69.925,
      "upper_limit": 69.96,
      "sampling": "Sample",
      "sample_size": 5,
      "orders": 1,
      "measured": 5,
      "passed": 5,
      "failed": 0,
      "first_pass_pct": 100.0,
      "retests": 0,
      "retest_passed": 0,
      "min_value": 69.94,
      "max_value": 69.94
    }
  ],
  "by_operation": [
    {
      "item_code": "FG00849",
      "item_description": "Trochoid pump PR-123-2C 7.5kW",
      "op_no": 20,
      "op_description": "Run test",
      "characteristics": 1,
      "measured": 11,
      "passed": 10,
      "failed": 1,
      "first_pass_pct": 90.91
    },
    {
      "item_code": "MC-X",
      "item_description": "Machined rotor set (synthetic item)",
      "op_no": 10,
      "op_description": "CNC turning",
      "characteristics": 1,
      "measured": 5,
      "passed": 5,
      "failed": 0,
      "first_pass_pct": 100.0
    }
  ],
  "defects": [
    {
      "defect_code": "MNT-01",
      "description": "Coupling misaligned - realigned",
      "dispositions": [
        "Rework"
      ],
      "ncs": 1,
      "qty": 2,
      "orders": 1,
      "items": [
        "FG00849"
      ],
      "ops": [
        10
      ],
      "open": 0,
      "recurring": false,
      "first_detected": "2024-05-08T09:00:00",
      "last_detected": "2024-05-08T09:00:00"
    },
    {
      "defect_code": "CST-01",
      "description": "Material defect found at cut",
      "dispositions": [
        "Scrap"
      ],
      "ncs": 1,
      "qty": 1,
      "orders": 1,
      "items": [
        "MC-X"
      ],
      "ops": [
        10
      ],
      "open": 0,
      "recurring": false,
      "first_detected": "2024-05-02T10:00:00",
      "last_detected": "2024-05-02T10:00:00"
    },
    {
      "defect_code": "RUN-04",
      "description": "Seized rotor",
      "dispositions": [
        "Scrap"
      ],
      "ncs": 1,
      "qty": 1,
      "orders": 1,
      "items": [
        "FG00849"
      ],
      "ops": [
        20
      ],
      "open": 1,
      "recurring": false,
      "first_detected": "2026-10-01T09:00:00",
      "last_detected": "2026-10-01T09:00:00"
    }
  ],
  "open_ncs": [
    {
      "nc_no": "NC-00002",
      "order_no": "PO-TP-0001",
      "item_code": "FG00849",
      "product_code": "FG00849",
      "op_no": 20,
      "lot_no": "LOT-PP-MOT-001",
      "defect_code": "RUN-04",
      "defect_description": "Seized rotor",
      "qty_affected": 1,
      "disposition": "Scrap",
      "detected_at": "2026-10-01T09:00:00",
      "days_open": 30
    }
  ]
}

export const COST: ProductionCost = {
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
  "definition": "Planned cost = planned material (good output x gross BOM quantity x standard price) + planned operations ((setup + run per unit x good output) / 60 x the work centre's hourly rate). Actual = issues at lot prices + booked minutes (setup + run + downtime) / 60 x rate. Scrap = the material in the scrapped units at actual prices; it is already part of the actual material. Per finished unit: the finished-product order's material (made parts at their material cost per unit) + the operations of its whole order tree.",
  "totals": {
    "planned_material_inr": 11577.5,
    "actual_material_inr": 12750.0,
    "quantity_variance_inr": 1122.5,
    "price_variance_inr": 50.0,
    "planned_operation_inr": 700.0,
    "actual_operation_inr": 860.0,
    "scrap_material_inr": 1155.0,
    "orders": 2,
    "material_variance_inr": 1172.5,
    "operation_variance_inr": 160.0,
    "planned_total_inr": 12277.5,
    "actual_total_inr": 13610.0,
    "variance_inr": 1332.5,
    "variance_pct": 10.85
  },
  "orders": [
    {
      "order_no": "PO-TP-0001",
      "level": "finished",
      "item_code": "FG00849",
      "product_code": "FG00849",
      "order_date": "2024-05-10",
      "good_qty": 10,
      "planned_material_inr": 11000.0,
      "actual_material_inr": 12210.0,
      "material_variance_inr": 1210.0,
      "quantity_variance_inr": 1100.0,
      "price_variance_inr": 110.0,
      "planned_operation_inr": 500.0,
      "actual_operation_inr": 600.0,
      "operation_variance_inr": 100.0,
      "scrap_material_inr": 1110.0,
      "planned_total_inr": 11500.0,
      "actual_total_inr": 12810.0,
      "variance_inr": 1310.0,
      "variance_pct": 11.39,
      "planned_per_unit_inr": 1150.0,
      "actual_per_unit_inr": 1281.0
    },
    {
      "order_no": "PO-TP-0001-RT",
      "level": "machined",
      "item_code": "MC-X",
      "product_code": "FG00849",
      "order_date": "2024-05-10",
      "good_qty": 11,
      "planned_material_inr": 577.5,
      "actual_material_inr": 540.0,
      "material_variance_inr": -37.5,
      "quantity_variance_inr": 22.5,
      "price_variance_inr": -60.0,
      "planned_operation_inr": 200.0,
      "actual_operation_inr": 260.0,
      "operation_variance_inr": 60.0,
      "scrap_material_inr": 45.0,
      "planned_total_inr": 777.5,
      "actual_total_inr": 800.0,
      "variance_inr": 22.5,
      "variance_pct": 2.89,
      "planned_per_unit_inr": 70.68,
      "actual_per_unit_inr": 72.73
    }
  ],
  "per_unit": [
    {
      "product_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "orders": 1,
      "units": 10,
      "planned_material_per_unit_inr": 1100.0,
      "actual_material_per_unit_inr": 1221.0,
      "planned_operation_per_unit_inr": 70.0,
      "actual_operation_per_unit_inr": 86.0,
      "scrap_material_per_unit_inr": 115.5,
      "planned_per_unit_inr": 1170.0,
      "actual_per_unit_inr": 1307.0,
      "variance_pct": 11.71
    }
  ]
}

export const LOTS: ProductionLots = {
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
  "finished_lots": [
    {
      "lot_no": "FL-TP-0001",
      "order_no": "PO-TP-0001",
      "item_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW",
      "qty": 10,
      "received_at": "2024-05-10T18:00:00",
      "receipt_doc_no": "SI 7"
    }
  ],
  "material_lots": [
    {
      "lot_no": "LOT-PP-MOT-001",
      "item_code": "PP-MOT",
      "description": "Motor 7.5 kW",
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03",
      "qty": 15.0,
      "received_at": "2024-05-04T09:00:00",
      "used_in_orders": 1
    },
    {
      "lot_no": "LOT-RM-A-001",
      "item_code": "RM-A",
      "description": "Rotor blank",
      "supplier_id": "SUP01",
      "supplier_name": "Synthetic Supplier 01",
      "qty": 20.0,
      "received_at": "2024-05-01T09:00:00",
      "used_in_orders": 1
    }
  ],
  "truncated": false
}

export const TRACE: ProductionTrace = {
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
    "lot_no": "FL-TP-0001",
    "kind": "finished",
    "order_no": "PO-TP-0001",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "level": "finished",
    "qty": 10,
    "received_at": "2024-05-10T18:00:00",
    "receipt_doc_no": "SI 7",
    "receipt_doc_row": 10,
    "warehouse_code": "03",
    "real_anchor": true
  },
  "direction": "forwards",
  "tree": {
    "order_no": "PO-TP-0001",
    "level": "finished",
    "level_label": "Finished product",
    "item_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW",
    "parent_order_no": null,
    "top_order_no": "PO-TP-0001",
    "status": "Closed",
    "planned_qty": 10,
    "started_qty": 11,
    "good_qty": 10,
    "scrap_qty": 1,
    "rework_qty": 2,
    "order_date": "2024-05-10",
    "released_at": "2024-05-01T08:00:00",
    "planned_start": "2024-05-08T06:00:00",
    "planned_finish": "2024-05-10T18:00:00",
    "actual_start": "2024-05-08T06:00:00",
    "actual_finish": "2024-05-10T12:00:00",
    "source_document_no": "SI 7",
    "source_doc_row": 10,
    "bom": {
      "bom_id": "MBOM-FG00849-A",
      "revision": "A",
      "effective_from": "2024-04-01",
      "effective_to": "2026-12-31",
      "status": "Superseded",
      "later_revisions": [
        {
          "bom_id": "MBOM-FG00849-B",
          "revision": "B",
          "effective_from": "2027-01-01",
          "status": "Released",
          "change_note": "Second kit"
        }
      ]
    },
    "route": {
      "routing_id": "RT-FG00849-A",
      "revision": "A",
      "effective_from": "2024-04-01",
      "status": "Approved",
      "description": "Route of FG00849"
    },
    "costs": {
      "planned_material_inr": 11000.0,
      "actual_material_inr": 12210.0,
      "planned_operation_inr": 500.0,
      "actual_operation_inr": 600.0,
      "scrap_material_inr": 1110.0
    },
    "receipt": {
      "finished_lot_no": "FL-TP-0001",
      "qty_received": 10,
      "received_at": "2024-05-10T18:00:00",
      "receipt_doc_no": "SI 7",
      "receipt_doc_row": 10,
      "warehouse_code": "03",
      "unit_material_cost_inr": 1221.0
    },
    "operations": [
      {
        "log_id": "OL-000002",
        "op_no": 10,
        "description": "Mount",
        "work_centre_code": "ASSY-FIN",
        "work_centre_name": "Final assembly",
        "machine_id": null,
        "operator_code": "OPR-01",
        "setup_start": "2024-05-02T06:00:00",
        "run_start": "2024-05-02T07:00:00",
        "run_end": "2024-05-02T10:00:00",
        "planned_setup_min": 20.0,
        "actual_setup_min": 22.0,
        "planned_run_min": 100.0,
        "actual_run_min": 110.0,
        "downtime_min": 0.0,
        "planned_min": 120.0,
        "actual_min": 132.0,
        "variance_min": 12.0,
        "variance_pct": 10.0,
        "efficiency_pct": 90.91,
        "downtime_reason": null,
        "input_qty": 11,
        "good_qty": 11,
        "scrap_qty": 0,
        "rework_qty": 2,
        "scrap_reason": null,
        "work_instruction_doc": "WI-FG00849-A-010"
      },
      {
        "log_id": "OL-000003",
        "op_no": 20,
        "description": "Run test",
        "work_centre_code": "TEST-RUN",
        "work_centre_name": "Run test",
        "machine_id": null,
        "operator_code": "OPR-01",
        "setup_start": "2024-05-02T06:00:00",
        "run_start": "2024-05-02T07:00:00",
        "run_end": "2024-05-02T11:00:00",
        "planned_setup_min": 10.0,
        "actual_setup_min": 10.0,
        "planned_run_min": 50.0,
        "actual_run_min": 80.0,
        "downtime_min": 10.0,
        "planned_min": 60.0,
        "actual_min": 100.0,
        "variance_min": 40.0,
        "variance_pct": 66.67,
        "efficiency_pct": 60.0,
        "downtime_reason": "Tool change",
        "input_qty": 11,
        "good_qty": 10,
        "scrap_qty": 1,
        "rework_qty": 0,
        "scrap_reason": null,
        "work_instruction_doc": "WI-FG00849-A-020"
      }
    ],
    "materials": [
      {
        "issue_id": "MI-000002",
        "item_code": "MC-X",
        "description": "Machined rotor set (synthetic item)",
        "lot_no": "FL-TP-0001-RT",
        "lot_kind": "Production receipt",
        "qty": 10.0,
        "uom": "EA",
        "reason": "Normal",
        "substitute_used": false,
        "nc_no": null,
        "op_no": 10,
        "issued_at": "2024-05-08T06:00:00",
        "unit_cost_inr": 90.0,
        "cost_inr": 900.0,
        "supplier_id": null,
        "supplier_name": null,
        "supplier_batch": null,
        "lot_received_at": "2024-05-03T13:00:00",
        "certificate_doc": null,
        "source_order_no": "PO-TP-0001-RT"
      },
      {
        "issue_id": "MI-000003",
        "item_code": "MC-X",
        "description": "Machined rotor set (synthetic item)",
        "lot_no": "FL-TP-0001-RT",
        "lot_kind": "Production receipt",
        "qty": 1.0,
        "uom": "EA",
        "reason": "Replacement for scrap",
        "substitute_used": false,
        "nc_no": null,
        "op_no": 10,
        "issued_at": "2024-05-09T06:00:00",
        "unit_cost_inr": 90.0,
        "cost_inr": 90.0,
        "supplier_id": null,
        "supplier_name": null,
        "supplier_batch": null,
        "lot_received_at": "2024-05-03T13:00:00",
        "certificate_doc": null,
        "source_order_no": "PO-TP-0001-RT"
      },
      {
        "issue_id": "MI-000004",
        "item_code": "PP-MOT",
        "description": "Motor 7.5 kW",
        "lot_no": "LOT-PP-MOT-001",
        "lot_kind": "Supplier delivery",
        "qty": 10.0,
        "uom": "EA",
        "reason": "Normal",
        "substitute_used": false,
        "nc_no": null,
        "op_no": 10,
        "issued_at": "2024-05-08T06:00:00",
        "unit_cost_inr": 1020.0,
        "cost_inr": 10200.0,
        "supplier_id": "SUP03",
        "supplier_name": "Synthetic Supplier 03",
        "supplier_batch": null,
        "lot_received_at": "2024-05-04T09:00:00",
        "certificate_doc": null,
        "source_order_no": null
      },
      {
        "issue_id": "MI-000005",
        "item_code": "PP-MOT",
        "description": "Motor 7.5 kW",
        "lot_no": "LOT-PP-MOT-001",
        "lot_kind": "Supplier delivery",
        "qty": 1.0,
        "uom": "EA",
        "reason": "Replacement for scrap",
        "substitute_used": false,
        "nc_no": null,
        "op_no": 10,
        "issued_at": "2024-05-09T06:00:00",
        "unit_cost_inr": 1020.0,
        "cost_inr": 1020.0,
        "supplier_id": "SUP03",
        "supplier_name": "Synthetic Supplier 03",
        "supplier_batch": null,
        "lot_received_at": "2024-05-04T09:00:00",
        "certificate_doc": null,
        "source_order_no": null
      }
    ],
    "inspections": [
      {
        "plan_id": "IP-FG00849-020-1",
        "op_no": 20,
        "characteristic": "Flow at rated speed",
        "unit": "L/min",
        "lower_limit": 114.0,
        "upper_limit": 132.0,
        "sampling": "Every unit",
        "measured": 11,
        "passed": 10,
        "failed": 1,
        "retests": 0,
        "retest_passed": 0,
        "min_value": 100.0,
        "max_value": 130.0,
        "measured_at": "2024-05-09T10:00:00"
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
    "children": [
      {
        "order_no": "PO-TP-0001-RT",
        "level": "machined",
        "level_label": "Machined component",
        "item_code": "MC-X",
        "description": "Machined rotor set (synthetic item)",
        "parent_order_no": "PO-TP-0001",
        "top_order_no": "PO-TP-0001",
        "status": "Closed",
        "planned_qty": 11,
        "started_qty": 12,
        "good_qty": 11,
        "scrap_qty": 1,
        "rework_qty": 0,
        "order_date": "2024-05-10",
        "released_at": "2024-05-01T08:00:00",
        "planned_start": "2024-05-02T06:00:00",
        "planned_finish": "2024-05-03T06:00:00",
        "actual_start": "2024-05-02T06:00:00",
        "actual_finish": "2024-05-03T12:00:00",
        "source_document_no": null,
        "source_doc_row": null,
        "bom": {
          "bom_id": "MBOM-MC-X-A",
          "revision": "A",
          "effective_from": "2024-04-01",
          "effective_to": null,
          "status": "Released",
          "later_revisions": []
        },
        "route": {
          "routing_id": "RT-MC-X-A",
          "revision": "A",
          "effective_from": "2024-04-01",
          "status": "Approved",
          "description": "Route of MC-X"
        },
        "costs": {
          "planned_material_inr": 577.5,
          "actual_material_inr": 540.0,
          "planned_operation_inr": 200.0,
          "actual_operation_inr": 260.0,
          "scrap_material_inr": 45.0
        },
        "receipt": {
          "finished_lot_no": "FL-TP-0001-RT",
          "qty_received": 11,
          "received_at": "2024-05-03T13:00:00",
          "receipt_doc_no": "SIM-GR-00001",
          "receipt_doc_row": 1,
          "warehouse_code": "WIP",
          "unit_material_cost_inr": 49.09
        },
        "operations": [
          {
            "log_id": "OL-000001",
            "op_no": 10,
            "description": "CNC turning",
            "work_centre_code": "CNC-MC01",
            "work_centre_name": "CNC turning on MC01",
            "machine_id": "MC01",
            "operator_code": "OPR-01",
            "setup_start": "2024-05-02T06:00:00",
            "run_start": "2024-05-02T07:00:00",
            "run_end": "2024-05-02T10:00:00",
            "planned_setup_min": 15.0,
            "actual_setup_min": 15.0,
            "planned_run_min": 60.0,
            "actual_run_min": 66.0,
            "downtime_min": 9.0,
            "planned_min": 75.0,
            "actual_min": 90.0,
            "variance_min": 15.0,
            "variance_pct": 20.0,
            "efficiency_pct": 83.33,
            "downtime_reason": "Tool change",
            "input_qty": 12,
            "good_qty": 11,
            "scrap_qty": 1,
            "rework_qty": 0,
            "scrap_reason": null,
            "work_instruction_doc": "WI-MC-X-A-010"
          }
        ],
        "materials": [
          {
            "issue_id": "MI-000001",
            "item_code": "RM-A",
            "description": "Rotor blank",
            "lot_no": "LOT-RM-A-001",
            "lot_kind": "Supplier delivery",
            "qty": 12.0,
            "uom": "EA",
            "reason": "Normal",
            "substitute_used": false,
            "nc_no": null,
            "op_no": 10,
            "issued_at": "2024-05-02T06:00:00",
            "unit_cost_inr": 45.0,
            "cost_inr": 540.0,
            "supplier_id": "SUP01",
            "supplier_name": "Synthetic Supplier 01",
            "supplier_batch": "HT1",
            "lot_received_at": "2024-05-01T09:00:00",
            "certificate_doc": "MTC-LOT-RM-A-001",
            "source_order_no": null
          }
        ],
        "inspections": [
          {
            "plan_id": "IP-MC-X-010-1",
            "op_no": 10,
            "characteristic": "Rotor outer diameter",
            "unit": "mm",
            "lower_limit": 69.925,
            "upper_limit": 69.96,
            "sampling": "Sample",
            "measured": 5,
            "passed": 5,
            "failed": 0,
            "retests": 0,
            "retest_passed": 0,
            "min_value": 69.94,
            "max_value": 69.94,
            "measured_at": "2024-05-09T10:00:00"
          }
        ],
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
        "children": []
      }
    ]
  },
  "where_used": [],
  "lot_ncs": [],
  "documents": [
    {
      "kind": "item",
      "key": "FG00849",
      "op_no": null,
      "documents": [
        {
          "id": 101,
          "target_kind": "item",
          "target_kind_label": "Item",
          "target_key": "FG00849",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
            "id": 11,
            "version_no": 14,
            "status": "approved",
            "file_name": "DRG-FG00849.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1834,
            "sha256": "abababababababababababababababababababababababababababababababab",
            "note": "",
            "uploaded_by": "",
            "uploaded_at": "2026-12-14T10:00:00+05:30",
            "approved_by": "",
            "approved_at": "2026-12-14T10:00:00+05:30",
            "download_url": "/api/registry/versions/11/download"
          },
          "note": "",
          "created_by": "",
          "created_at": "2026-12-14T10:00:00+05:30",
          "document": {
            "id": 1,
            "doc_no": "DRG-FG00849",
            "doc_type": "drawing",
            "doc_type_label": "Drawing",
            "title": "Trochoid pump PR-123-2C - general arrangement",
            "status": "approved",
            "synthetic": true,
            "source": "seed_production_documents",
            "created_by": "",
            "created_at": "2026-12-14T10:00:00+05:30",
            "latest_version": {
              "id": 11,
              "version_no": 14,
              "status": "approved",
              "file_name": "DRG-FG00849.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/11/download"
            },
            "approved_version": {
              "id": 11,
              "version_no": 14,
              "status": "approved",
              "file_name": "DRG-FG00849.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/11/download"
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
          "id": 102,
          "target_kind": "route_operation",
          "target_kind_label": "Route operation",
          "target_key": "RT-FG00849-A",
          "op_no": 20,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
            "id": 12,
            "version_no": 1,
            "status": "approved",
            "file_name": "WI-FG00849-A-020.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1834,
            "sha256": "abababababababababababababababababababababababababababababababab",
            "note": "",
            "uploaded_by": "",
            "uploaded_at": "2026-12-14T10:00:00+05:30",
            "approved_by": "",
            "approved_at": "2026-12-14T10:00:00+05:30",
            "download_url": "/api/registry/versions/12/download"
          },
          "note": "",
          "created_by": "",
          "created_at": "2026-12-14T10:00:00+05:30",
          "document": {
            "id": 2,
            "doc_no": "WI-FG00849-A-020",
            "doc_type": "work_instruction",
            "doc_type_label": "Work instruction",
            "title": "Run test - work instruction",
            "status": "approved",
            "synthetic": true,
            "source": "seed_production_documents",
            "created_by": "",
            "created_at": "2026-12-14T10:00:00+05:30",
            "latest_version": {
              "id": 12,
              "version_no": 1,
              "status": "approved",
              "file_name": "WI-FG00849-A-020.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/12/download"
            },
            "approved_version": {
              "id": 12,
              "version_no": 1,
              "status": "approved",
              "file_name": "WI-FG00849-A-020.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/12/download"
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
          "id": 103,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
            "id": 13,
            "version_no": 1,
            "status": "approved",
            "file_name": "MTC-LOT-RM-A-001.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1834,
            "sha256": "abababababababababababababababababababababababababababababababab",
            "note": "",
            "uploaded_by": "",
            "uploaded_at": "2026-12-14T10:00:00+05:30",
            "approved_by": "",
            "approved_at": "2026-12-14T10:00:00+05:30",
            "download_url": "/api/registry/versions/13/download"
          },
          "note": "",
          "created_by": "",
          "created_at": "2026-12-14T10:00:00+05:30",
          "document": {
            "id": 3,
            "doc_no": "MTC-LOT-RM-A-001",
            "doc_type": "material_certificate",
            "doc_type_label": "Material certificate",
            "title": "Mill test certificate LOT-RM-A-001",
            "status": "approved",
            "synthetic": true,
            "source": "seed_production_documents",
            "created_by": "",
            "created_at": "2026-12-14T10:00:00+05:30",
            "latest_version": {
              "id": 13,
              "version_no": 1,
              "status": "approved",
              "file_name": "MTC-LOT-RM-A-001.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/13/download"
            },
            "approved_version": {
              "id": 13,
              "version_no": 1,
              "status": "approved",
              "file_name": "MTC-LOT-RM-A-001.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/13/download"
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
          "id": 104,
          "target_kind": "finished_lot",
          "target_kind_label": "Finished lot",
          "target_key": "FL-TP-0001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
            "id": 11,
            "version_no": 14,
            "status": "approved",
            "file_name": "DRG-FG00849.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1834,
            "sha256": "abababababababababababababababababababababababababababababababab",
            "note": "",
            "uploaded_by": "",
            "uploaded_at": "2026-12-14T10:00:00+05:30",
            "approved_by": "",
            "approved_at": "2026-12-14T10:00:00+05:30",
            "download_url": "/api/registry/versions/11/download"
          },
          "note": "",
          "created_by": "",
          "created_at": "2026-12-14T10:00:00+05:30",
          "document": {
            "id": 1,
            "doc_no": "DRG-FG00849",
            "doc_type": "drawing",
            "doc_type_label": "Drawing",
            "title": "Trochoid pump PR-123-2C - general arrangement",
            "status": "approved",
            "synthetic": true,
            "source": "seed_production_documents",
            "created_by": "",
            "created_at": "2026-12-14T10:00:00+05:30",
            "latest_version": {
              "id": 11,
              "version_no": 14,
              "status": "approved",
              "file_name": "DRG-FG00849.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/11/download"
            },
            "approved_version": {
              "id": 11,
              "version_no": 14,
              "status": "approved",
              "file_name": "DRG-FG00849.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/11/download"
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null
}

export const BACK: ProductionTrace = {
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
          "id": 103,
          "target_kind": "material_lot",
          "target_kind_label": "Material lot",
          "target_key": "LOT-RM-A-001",
          "op_no": null,
          "pinned": false,
          "pinned_version_no": null,
          "version": {
            "id": 13,
            "version_no": 1,
            "status": "approved",
            "file_name": "MTC-LOT-RM-A-001.pdf",
            "content_type": "application/pdf",
            "size_bytes": 1834,
            "sha256": "abababababababababababababababababababababababababababababababab",
            "note": "",
            "uploaded_by": "",
            "uploaded_at": "2026-12-14T10:00:00+05:30",
            "approved_by": "",
            "approved_at": "2026-12-14T10:00:00+05:30",
            "download_url": "/api/registry/versions/13/download"
          },
          "note": "",
          "created_by": "",
          "created_at": "2026-12-14T10:00:00+05:30",
          "document": {
            "id": 3,
            "doc_no": "MTC-LOT-RM-A-001",
            "doc_type": "material_certificate",
            "doc_type_label": "Material certificate",
            "title": "Mill test certificate LOT-RM-A-001",
            "status": "approved",
            "synthetic": true,
            "source": "seed_production_documents",
            "created_by": "",
            "created_at": "2026-12-14T10:00:00+05:30",
            "latest_version": {
              "id": 13,
              "version_no": 1,
              "status": "approved",
              "file_name": "MTC-LOT-RM-A-001.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/13/download"
            },
            "approved_version": {
              "id": 13,
              "version_no": 1,
              "status": "approved",
              "file_name": "MTC-LOT-RM-A-001.pdf",
              "content_type": "application/pdf",
              "size_bytes": 1834,
              "sha256": "abababababababababababababababababababababababababababababababab",
              "note": "",
              "uploaded_by": "",
              "uploaded_at": "2026-12-14T10:00:00+05:30",
              "approved_by": "",
              "approved_at": "2026-12-14T10:00:00+05:30",
              "download_url": "/api/registry/versions/13/download"
            }
          }
        }
      ]
    }
  ],
  "documents_problem": null
}

export const NOT_READY: ProductionOverview = {
  "ready": false,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "filters": {
    "product": "",
    "from": null,
    "to": null,
    "level": ""
  },
  "not_ready": {
    "text": "The simulated production records have not been generated yet, so there is nothing to show. An admin makes them with: python ml/production_demo.py (it needs the BOM demo first: python ml/bom_demo.py).",
    "command": "python ml/production_demo.py",
    "bom_command": "python ml/bom_demo.py",
    "missing_tables": [
      "sim_work_centres",
      "sim_routings",
      "sim_routing_operations",
      "sim_inspection_plans",
      "sim_production_orders",
      "sim_material_lots",
      "sim_material_issues",
      "sim_operation_logs",
      "sim_inspection_results",
      "sim_nonconformances",
      "sim_production_receipts",
      "sim_items",
      "sim_bom_headers",
      "sim_mbom_lines",
      "sim_mbom_substitutes",
      "sim_suppliers"
    ]
  }
}
