// 16-Dec: replies of the thread metrics API and the assumptions register in their REAL shape - made by
// portal/thread_metrics.py and portal/assumptions.py from the small fixtures of portal/tests/test_thread_metrics.py
// (a hand-made order tree: finished pump FG1 <- pump head SA1 <- machined part MC1, with lots, invoices, serials and
// the REAL freight line) and portal/tests/test_assumptions_register.py (the register of the four generators). Used
// by InsightsPage.test.tsx. The variables are typed on export, so a missing key fails tsc.
import type { AssumptionsRegister, ThreadCost, ThreadMakeOrBuy, ThreadMetrics } from '../insightsTypes'

// GET /api/thread/metrics
export const METRICS: ThreadMetrics = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "filters": {
    "product": null,
    "from": null,
    "to": null
  },
  "metrics": [
    {
      "key": "shortages",
      "label": "Material shortages",
      "section": "supply",
      "value": 2,
      "unit": "items",
      "values": {
        "value_inr": 550.0,
        "components": 3,
        "plan_as_of": "2024-06-30"
      },
      "formula": "Components whose status in the material plan (portal/materials.overview, expected scenario) is 'Shortage'. Value INR = shortage quantity x unit cost. With a product: only the components of its MBOM tree.",
      "source_tables": [
        "ml_demand_forecast",
        "sim_items",
        "sim_mbom_lines",
        "sim_item_planning",
        "sim_stock",
        "fact_stock_ledger"
      ],
      "refresh_point": "when ml/bom_demo.py runs, when the demand forecast runs (manage.py run_ml) or at a real data load (stock report)",
      "real_or_synthetic": "real + synthetic",
      "note": "The material plan's own dates (expected scenario); the from / to filter does not apply.",
      "breakdown": [
        {
          "item_code": "RM1",
          "description": "Raw 1",
          "item_type": "Raw stock",
          "shortage_qty": 5,
          "uom": "EA",
          "unit_cost_inr": 100,
          "value_inr": 500.0,
          "need_by_date": "2024-07-10",
          "order_by_date": "2024-07-01",
          "supplier": "Synthetic Supplier 01"
        },
        {
          "item_code": "XX",
          "description": null,
          "item_type": null,
          "shortage_qty": 1,
          "uom": null,
          "unit_cost_inr": 50,
          "value_inr": 50.0,
          "need_by_date": null,
          "order_by_date": null,
          "supplier": null
        }
      ]
    },
    {
      "key": "supplier_lead_time",
      "label": "Supplier lead time",
      "section": "supply",
      "value": 20.0,
      "unit": "days",
      "values": {
        "p90_days": 30.0,
        "receipts": 3,
        "suppliers": 2,
        "items": 2
      },
      "formula": "Per material PO line: goods receipt date (the first receipt, at our stores or at the subcontractor) - PO order date, in days. Average and p90 (nearest rank: the value at position ceil(0.9 x n) of the sorted list), by supplier and by item. The date filter is the PO order date.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_suppliers"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "dimension": "supplier",
          "key": "SUP02",
          "name": "Synthetic Supplier 02",
          "receipts": 2,
          "avg_days": 25.0,
          "p90_days": 30.0,
          "min_days": 20,
          "max_days": 30
        },
        {
          "dimension": "supplier",
          "key": "SUP01",
          "name": "Synthetic Supplier 01",
          "receipts": 1,
          "avg_days": 10.0,
          "p90_days": 10.0,
          "min_days": 10,
          "max_days": 10
        },
        {
          "dimension": "item",
          "key": "MOT",
          "name": "Item MOT",
          "receipts": 2,
          "avg_days": 25.0,
          "p90_days": 30.0,
          "min_days": 20,
          "max_days": 30
        },
        {
          "dimension": "item",
          "key": "RM1",
          "name": "Item RM1",
          "receipts": 1,
          "avg_days": 10.0,
          "p90_days": 10.0,
          "min_days": 10,
          "max_days": 10
        }
      ]
    },
    {
      "key": "vendor_held_stock",
      "label": "Vendor-held stock",
      "section": "supply",
      "value": 5.0,
      "unit": "pieces",
      "values": {
        "value_inr": 450.0,
        "orders": 1,
        "oldest_days": 10,
        "avg_age_days": 10.0,
        "overdue_orders": 1,
        "as_of": "2024-06-30"
      },
      "formula": "Open outside-processing orders ('At vendor') at the stock date: held_qty; value = held_qty x material unit price; age = stock date - dispatch date in days; overdue = expected return before the stock date.",
      "source_tables": [
        "sim_outside_process_orders",
        "fact_stock_ledger"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "At the stock date; the from / to filter does not apply.",
      "breakdown": [
        {
          "osp_no": "OSP-2",
          "vendor_id": "SUB01",
          "vendor_name": "Synthetic Heat Treater 01",
          "item_code": "RM1",
          "operation": "Stress relieving",
          "held_qty": 5.0,
          "value_inr": 450.0,
          "dispatched_at": "2024-06-20",
          "expected_return_at": "2024-06-25",
          "age_days": 10,
          "overdue": true
        }
      ]
    },
    {
      "key": "incoming_rejection",
      "label": "Incoming rejection",
      "section": "supply",
      "value": 4.762,
      "unit": "%",
      "values": {
        "rejected_qty": 1.0,
        "delivered_qty": 21.0,
        "receipts": 4,
        "receipts_with_rejection": 1
      },
      "formula": "Rejected / delivered pieces x 100 over the goods receipts (incoming inspections), by supplier; receipts with a rejection counted beside it. The date filter is the receipt date.",
      "source_tables": [
        "sim_goods_receipts",
        "sim_incoming_inspections",
        "sim_suppliers"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "supplier_id": "SUP02",
          "supplier_name": "Synthetic Supplier 02",
          "receipts": 2,
          "receipts_with_rejection": 1,
          "delivered_qty": 15.0,
          "rejected_qty": 1.0,
          "rejection_pct": 6.667
        },
        {
          "supplier_id": "SUB01",
          "supplier_name": "Synthetic Heat Treater 01",
          "receipts": 1,
          "receipts_with_rejection": 0,
          "delivered_qty": 3.0,
          "rejected_qty": 0.0,
          "rejection_pct": 0.0
        },
        {
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Supplier 01",
          "receipts": 1,
          "receipts_with_rejection": 0,
          "delivered_qty": 3.0,
          "rejected_qty": 0.0,
          "rejection_pct": 0.0
        }
      ]
    },
    {
      "key": "operation_cycle_time",
      "label": "Operation cycle time",
      "section": "production",
      "value": 121.77,
      "unit": "% of plan",
      "values": {
        "planned_run_min": 124.0,
        "actual_run_min": 151.0,
        "logs": 5
      },
      "formula": "Actual run minutes per unit (actual_run_min / input units) against planned (planned_run_min / input units), by operation. Value = all actual run minutes / all planned run minutes x 100 (over 100 = slower than plan).",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 10.0,
          "actual_run_min_per_unit": 17.5,
          "actual_vs_planned_pct": 175.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 2.0,
          "actual_run_min_per_unit": 3.0,
          "actual_vs_planned_pct": 150.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "units": 3,
          "planned_run_min_per_unit": 20.0,
          "actual_run_min_per_unit": 23.333,
          "actual_vs_planned_pct": 116.67,
          "planned_setup_min_avg": 10.0,
          "actual_setup_min_avg": 10.0,
          "downtime_min": 20.0
        },
        {
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 5.0,
          "actual_run_min_per_unit": 5.0,
          "actual_vs_planned_pct": 100.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "units": 3,
          "planned_run_min_per_unit": 10.0,
          "actual_run_min_per_unit": 10.0,
          "actual_vs_planned_pct": 100.0,
          "planned_setup_min_avg": 10.0,
          "actual_setup_min_avg": 10.0,
          "downtime_min": 0.0
        }
      ]
    },
    {
      "key": "wip_age",
      "label": "Work in progress age",
      "section": "production",
      "value": 0,
      "unit": "orders",
      "values": {
        "oldest_days": null,
        "avg_age_days": null
      },
      "formula": "Orders not Closed / Completed (not received yet); age = stock date - release date in days.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "No work in progress: every simulated order is anchored on a finished-goods receipt that has already happened, so all orders are Closed or Completed. Open orders appear here once unanchored orders are added.",
      "breakdown": []
    },
    {
      "key": "first_pass_yield",
      "label": "First-pass yield",
      "section": "quality",
      "value": 71.43,
      "unit": "%",
      "values": {
        "started_qty": 7
      },
      "formula": "(good - reworked units) / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "rework_qty": 0,
          "first_pass_yield_pct": 100.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "rework_qty": 1,
          "first_pass_yield_pct": 50.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "good_qty": 2,
          "rework_qty": 0,
          "first_pass_yield_pct": 66.67
        }
      ]
    },
    {
      "key": "final_yield",
      "label": "Final yield",
      "section": "quality",
      "value": 85.71,
      "unit": "%",
      "values": {
        "started_qty": 7,
        "good_qty": 6
      },
      "formula": "Good units / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "final_yield_pct": 100.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "final_yield_pct": 100.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "good_qty": 2,
          "final_yield_pct": 66.67
        }
      ]
    },
    {
      "key": "scrap_rate",
      "label": "Scrap rate",
      "section": "quality",
      "value": 14.29,
      "unit": "%",
      "values": {
        "scrap_qty": 1,
        "started_qty": 7
      },
      "formula": "Scrapped units / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "scrap_qty": 0,
          "scrap_pct": 0.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "scrap_qty": 0,
          "scrap_pct": 0.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "scrap_qty": 1,
          "scrap_pct": 33.33
        }
      ]
    },
    {
      "key": "scrap_cost",
      "label": "Scrap cost",
      "section": "quality",
      "value": 433.33,
      "unit": "INR",
      "values": {
        "scrap_material_inr": 100.0,
        "scrap_operation_inr": 333.33
      },
      "formula": "Material in scrapped units (scrap_material_cost_inr) + run minutes spent on units scrapped at that or a later operation x the log's cost per minute, summed over every order in scope (each scrapped piece once).",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "scrap_qty": 0,
          "scrap_material_inr": 0.0,
          "scrap_operation_inr": 0.0,
          "scrap_cost_inr": 0.0
        },
        {
          "level": "Subassembly",
          "scrap_qty": 0,
          "scrap_material_inr": 0.0,
          "scrap_operation_inr": 0.0,
          "scrap_cost_inr": 0.0
        },
        {
          "level": "Machined component",
          "scrap_qty": 1,
          "scrap_material_inr": 100.0,
          "scrap_operation_inr": 333.33,
          "scrap_cost_inr": 433.33
        }
      ]
    },
    {
      "key": "rework_rate",
      "label": "Rework rate",
      "section": "quality",
      "value": 14.29,
      "unit": "%",
      "values": {
        "rework_qty": 1,
        "rework_cost_inr": 300.0
      },
      "formula": "Reworked units / started units x 100, by order level; rework cost = rework minutes x cost per minute + 'Rework replacement' issues.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "rework_qty": 0,
          "rework_pct": 0.0,
          "rework_cost_inr": 0.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "rework_qty": 1,
          "rework_pct": 50.0,
          "rework_cost_inr": 300.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "rework_qty": 0,
          "rework_pct": 0.0,
          "rework_cost_inr": 0.0
        }
      ]
    },
    {
      "key": "schedule_adherence",
      "label": "Orders finished on time",
      "section": "delivery",
      "value": 66.67,
      "unit": "%",
      "values": {
        "orders": 3,
        "on_time": 2,
        "late": 1
      },
      "formula": "Orders with actual_finish on or before planned_finish / all orders in scope x 100, by level; delay = actual - planned finish in hours.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "on_time": 0,
          "late": 1,
          "on_time_pct": 0.0,
          "avg_delay_hours_of_late": 6.0,
          "max_delay_hours": 6.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "on_time": 1,
          "late": 0,
          "on_time_pct": 100.0,
          "avg_delay_hours_of_late": null,
          "max_delay_hours": null
        },
        {
          "level": "Machined component",
          "orders": 1,
          "on_time": 1,
          "late": 0,
          "on_time_pct": 100.0,
          "avg_delay_hours_of_late": null,
          "max_delay_hours": null
        }
      ]
    },
    {
      "key": "delivery_adherence",
      "label": "Deliveries on time",
      "section": "delivery",
      "value": 50.0,
      "unit": "%",
      "values": {
        "shipments": 3,
        "delivered": 2,
        "on_time": 1,
        "in_transit": 1,
        "avg_days_late_of_late": 3.0
      },
      "formula": "Delivered shipments with delivered date on or before the REAL promised date / delivered shipments x 100 (sim_shipments.on_time); in transit shown beside it. The date filter is the real invoice date.",
      "source_tables": [
        "sim_shipments",
        "sim_serial_allocations",
        "fact_sales_order_lines"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs; real data load (fact_invoice_lines)",
      "real_or_synthetic": "real + synthetic",
      "note": "Newest months first. Delivery dates are simulated; the promised dates are real.",
      "breakdown": [
        {
          "month": "2024-06",
          "shipments": 1,
          "delivered": 0,
          "on_time": 0,
          "on_time_pct": null
        },
        {
          "month": "2024-05",
          "shipments": 2,
          "delivered": 2,
          "on_time": 1,
          "on_time_pct": 50.0
        }
      ]
    },
    {
      "key": "cost_variance",
      "label": "Cost variance",
      "section": "cost",
      "value": 1112.0,
      "unit": "INR",
      "values": {
        "planned_inr": 3368.0,
        "actual_inr": 4480.0,
        "variance_pct": 33.02,
        "units": 2,
        "orders": 1
      },
      "formula": "Actual - planned production cost of the finished pumps in scope, by element (the cost rollup above).",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "key": "raw_material",
          "label": "Raw material",
          "planned_inr": 184.0,
          "actual_inr": 184.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "purchased_components",
          "label": "Purchased components",
          "planned_inr": 2000.0,
          "actual_inr": 2100.0,
          "variance_inr": 100.0,
          "variance_pct": 5.0
        },
        {
          "key": "outside_processing",
          "label": "Outside processing",
          "planned_inr": 16.0,
          "actual_inr": 16.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "labour",
          "label": "Labour (manual operations)",
          "planned_inr": 300.0,
          "actual_inr": 300.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "machine_time",
          "label": "Machine time (CNC)",
          "planned_inr": 500.0,
          "actual_inr": 766.67,
          "variance_inr": 266.67,
          "variance_pct": 53.33
        },
        {
          "key": "inspection_test",
          "label": "Inspection and test",
          "planned_inr": 100.0,
          "actual_inr": 100.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "assembly",
          "label": "Assembly",
          "planned_inr": 200.0,
          "actual_inr": 200.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "packaging",
          "label": "Packaging",
          "planned_inr": 60.0,
          "actual_inr": 80.0,
          "variance_inr": 20.0,
          "variance_pct": 33.33
        },
        {
          "key": "rework",
          "label": "Rework",
          "planned_inr": 0.0,
          "actual_inr": 300.0,
          "variance_inr": 300.0,
          "variance_pct": null
        },
        {
          "key": "scrap",
          "label": "Scrap",
          "planned_inr": 8.0,
          "actual_inr": 433.33,
          "variance_inr": 425.33,
          "variance_pct": 5316.67
        }
      ]
    },
    {
      "key": "top_delays_product",
      "label": "Top delays by product",
      "section": "delivery",
      "value": 6.0,
      "unit": "hours",
      "values": {
        "late_orders": 1,
        "finished_orders": 1
      },
      "formula": "Per finished product: its finished-product orders that finished after planned_finish; total, average and longest delay in hours (actual_finish - planned_finish). Ranked by total delay.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "product_code": "FG1",
          "description": "Item FG1",
          "orders": 1,
          "late_orders": 1,
          "late_pct": 100.0,
          "total_delay_hours": 6.0,
          "avg_delay_hours": 6.0,
          "max_delay_hours": 6.0
        }
      ]
    },
    {
      "key": "top_delays_operation",
      "label": "Top delays by operation",
      "section": "delivery",
      "value": 47.0,
      "unit": "minutes",
      "values": {
        "late_logs": 3
      },
      "formula": "Per operation (level, op no, description): actual minutes (setup + run + downtime) - planned minutes (setup + run), summed over the logs where actual is higher. Ranked by those excess minutes.",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 70.0,
          "actual_min": 100.0,
          "excess_min": 30.0,
          "downtime_min": 20.0,
          "time_efficiency_pct": 70.0
        },
        {
          "rank": 2,
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 20.0,
          "actual_min": 35.0,
          "excess_min": 15.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 57.14
        },
        {
          "rank": 3,
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 4.0,
          "actual_min": 6.0,
          "excess_min": 2.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 66.67
        },
        {
          "rank": 4,
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "late_logs": 0,
          "planned_min": 10.0,
          "actual_min": 10.0,
          "excess_min": 0.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 100.0
        },
        {
          "rank": 5,
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "late_logs": 0,
          "planned_min": 40.0,
          "actual_min": 40.0,
          "excess_min": 0.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 100.0
        }
      ]
    },
    {
      "key": "top_overruns_product",
      "label": "Top cost overruns by product",
      "section": "cost",
      "value": 1112.0,
      "unit": "INR",
      "values": {
        "products_over_plan": 1,
        "products": 1
      },
      "formula": "Per finished product: actual - planned production cost (cost rollup) of its orders in scope, total and per unit. Ranked by the total overrun.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "product_code": "FG1",
          "description": "Item FG1",
          "orders": 1,
          "units": 2,
          "planned_inr": 3368.0,
          "actual_inr": 4480.0,
          "overrun_inr": 1112.0,
          "overrun_pct": 33.02,
          "overrun_per_unit_inr": 556.0,
          "largest_element": "scrap",
          "largest_element_overrun_inr": 425.33
        }
      ]
    },
    {
      "key": "top_overruns_operation",
      "label": "Top cost overruns by operation",
      "section": "cost",
      "value": 470.0,
      "unit": "INR",
      "values": {
        "operations_over_plan": 3
      },
      "formula": "Per operation: actual_cost_inr - planned_cost_inr of its logs (planned for the units that reached the operation, so scrap at a later operation is not counted as an overrun here). Ranked by the overrun.",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "planned_inr": 700.0,
          "actual_inr": 1000.0,
          "overrun_inr": 300.0,
          "overrun_pct": 42.86
        },
        {
          "rank": 2,
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "planned_inr": 200.0,
          "actual_inr": 350.0,
          "overrun_inr": 150.0,
          "overrun_pct": 75.0
        },
        {
          "rank": 3,
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "planned_inr": 40.0,
          "actual_inr": 60.0,
          "overrun_inr": 20.0,
          "overrun_pct": 50.0
        },
        {
          "rank": 4,
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "planned_inr": 100.0,
          "actual_inr": 100.0,
          "overrun_inr": 0.0,
          "overrun_pct": 0.0
        },
        {
          "rank": 5,
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "planned_inr": 400.0,
          "actual_inr": 400.0,
          "overrun_inr": 0.0,
          "overrun_pct": 0.0
        }
      ]
    }
  ]
}

// GET /api/thread/metrics?product=FG1
export const METRICS_FG1: ThreadMetrics = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "filters": {
    "product": "FG1",
    "from": null,
    "to": null
  },
  "metrics": [
    {
      "key": "shortages",
      "label": "Material shortages",
      "section": "supply",
      "value": 1,
      "unit": "items",
      "values": {
        "value_inr": 500.0,
        "components": 3,
        "plan_as_of": "2024-06-30"
      },
      "formula": "Components whose status in the material plan (portal/materials.overview, expected scenario) is 'Shortage'. Value INR = shortage quantity x unit cost. With a product: only the components of its MBOM tree.",
      "source_tables": [
        "ml_demand_forecast",
        "sim_items",
        "sim_mbom_lines",
        "sim_item_planning",
        "sim_stock",
        "fact_stock_ledger"
      ],
      "refresh_point": "when ml/bom_demo.py runs, when the demand forecast runs (manage.py run_ml) or at a real data load (stock report)",
      "real_or_synthetic": "real + synthetic",
      "note": "The material plan's own dates (expected scenario); the from / to filter does not apply. Only the components of the product's MBOM tree.",
      "breakdown": [
        {
          "item_code": "RM1",
          "description": "Raw 1",
          "item_type": "Raw stock",
          "shortage_qty": 5,
          "uom": "EA",
          "unit_cost_inr": 100,
          "value_inr": 500.0,
          "need_by_date": "2024-07-10",
          "order_by_date": "2024-07-01",
          "supplier": "Synthetic Supplier 01"
        }
      ]
    },
    {
      "key": "supplier_lead_time",
      "label": "Supplier lead time",
      "section": "supply",
      "value": 20.0,
      "unit": "days",
      "values": {
        "p90_days": 30.0,
        "receipts": 3,
        "suppliers": 2,
        "items": 2
      },
      "formula": "Per material PO line: goods receipt date (the first receipt, at our stores or at the subcontractor) - PO order date, in days. Average and p90 (nearest rank: the value at position ceil(0.9 x n) of the sorted list), by supplier and by item. The date filter is the PO order date.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_suppliers"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "dimension": "supplier",
          "key": "SUP02",
          "name": "Synthetic Supplier 02",
          "receipts": 2,
          "avg_days": 25.0,
          "p90_days": 30.0,
          "min_days": 20,
          "max_days": 30
        },
        {
          "dimension": "supplier",
          "key": "SUP01",
          "name": "Synthetic Supplier 01",
          "receipts": 1,
          "avg_days": 10.0,
          "p90_days": 10.0,
          "min_days": 10,
          "max_days": 10
        },
        {
          "dimension": "item",
          "key": "MOT",
          "name": "Item MOT",
          "receipts": 2,
          "avg_days": 25.0,
          "p90_days": 30.0,
          "min_days": 20,
          "max_days": 30
        },
        {
          "dimension": "item",
          "key": "RM1",
          "name": "Item RM1",
          "receipts": 1,
          "avg_days": 10.0,
          "p90_days": 10.0,
          "min_days": 10,
          "max_days": 10
        }
      ]
    },
    {
      "key": "vendor_held_stock",
      "label": "Vendor-held stock",
      "section": "supply",
      "value": 5.0,
      "unit": "pieces",
      "values": {
        "value_inr": 450.0,
        "orders": 1,
        "oldest_days": 10,
        "avg_age_days": 10.0,
        "overdue_orders": 1,
        "as_of": "2024-06-30"
      },
      "formula": "Open outside-processing orders ('At vendor') at the stock date: held_qty; value = held_qty x material unit price; age = stock date - dispatch date in days; overdue = expected return before the stock date.",
      "source_tables": [
        "sim_outside_process_orders",
        "fact_stock_ledger"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "At the stock date; the from / to filter does not apply.",
      "breakdown": [
        {
          "osp_no": "OSP-2",
          "vendor_id": "SUB01",
          "vendor_name": "Synthetic Heat Treater 01",
          "item_code": "RM1",
          "operation": "Stress relieving",
          "held_qty": 5.0,
          "value_inr": 450.0,
          "dispatched_at": "2024-06-20",
          "expected_return_at": "2024-06-25",
          "age_days": 10,
          "overdue": true
        }
      ]
    },
    {
      "key": "incoming_rejection",
      "label": "Incoming rejection",
      "section": "supply",
      "value": 4.762,
      "unit": "%",
      "values": {
        "rejected_qty": 1.0,
        "delivered_qty": 21.0,
        "receipts": 4,
        "receipts_with_rejection": 1
      },
      "formula": "Rejected / delivered pieces x 100 over the goods receipts (incoming inspections), by supplier; receipts with a rejection counted beside it. The date filter is the receipt date.",
      "source_tables": [
        "sim_goods_receipts",
        "sim_incoming_inspections",
        "sim_suppliers"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "supplier_id": "SUP02",
          "supplier_name": "Synthetic Supplier 02",
          "receipts": 2,
          "receipts_with_rejection": 1,
          "delivered_qty": 15.0,
          "rejected_qty": 1.0,
          "rejection_pct": 6.667
        },
        {
          "supplier_id": "SUB01",
          "supplier_name": "Synthetic Heat Treater 01",
          "receipts": 1,
          "receipts_with_rejection": 0,
          "delivered_qty": 3.0,
          "rejected_qty": 0.0,
          "rejection_pct": 0.0
        },
        {
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Supplier 01",
          "receipts": 1,
          "receipts_with_rejection": 0,
          "delivered_qty": 3.0,
          "rejected_qty": 0.0,
          "rejection_pct": 0.0
        }
      ]
    },
    {
      "key": "operation_cycle_time",
      "label": "Operation cycle time",
      "section": "production",
      "value": 121.77,
      "unit": "% of plan",
      "values": {
        "planned_run_min": 124.0,
        "actual_run_min": 151.0,
        "logs": 5
      },
      "formula": "Actual run minutes per unit (actual_run_min / input units) against planned (planned_run_min / input units), by operation. Value = all actual run minutes / all planned run minutes x 100 (over 100 = slower than plan).",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 10.0,
          "actual_run_min_per_unit": 17.5,
          "actual_vs_planned_pct": 175.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 2.0,
          "actual_run_min_per_unit": 3.0,
          "actual_vs_planned_pct": 150.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "units": 3,
          "planned_run_min_per_unit": 20.0,
          "actual_run_min_per_unit": 23.333,
          "actual_vs_planned_pct": 116.67,
          "planned_setup_min_avg": 10.0,
          "actual_setup_min_avg": 10.0,
          "downtime_min": 20.0
        },
        {
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "units": 2,
          "planned_run_min_per_unit": 5.0,
          "actual_run_min_per_unit": 5.0,
          "actual_vs_planned_pct": 100.0,
          "planned_setup_min_avg": 0.0,
          "actual_setup_min_avg": 0.0,
          "downtime_min": 0.0
        },
        {
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "units": 3,
          "planned_run_min_per_unit": 10.0,
          "actual_run_min_per_unit": 10.0,
          "actual_vs_planned_pct": 100.0,
          "planned_setup_min_avg": 10.0,
          "actual_setup_min_avg": 10.0,
          "downtime_min": 0.0
        }
      ]
    },
    {
      "key": "wip_age",
      "label": "Work in progress age",
      "section": "production",
      "value": 0,
      "unit": "orders",
      "values": {
        "oldest_days": null,
        "avg_age_days": null
      },
      "formula": "Orders not Closed / Completed (not received yet); age = stock date - release date in days.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "No work in progress: every simulated order is anchored on a finished-goods receipt that has already happened, so all orders are Closed or Completed. Open orders appear here once unanchored orders are added.",
      "breakdown": []
    },
    {
      "key": "first_pass_yield",
      "label": "First-pass yield",
      "section": "quality",
      "value": 71.43,
      "unit": "%",
      "values": {
        "started_qty": 7
      },
      "formula": "(good - reworked units) / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "rework_qty": 0,
          "first_pass_yield_pct": 100.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "rework_qty": 1,
          "first_pass_yield_pct": 50.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "good_qty": 2,
          "rework_qty": 0,
          "first_pass_yield_pct": 66.67
        }
      ]
    },
    {
      "key": "final_yield",
      "label": "Final yield",
      "section": "quality",
      "value": 85.71,
      "unit": "%",
      "values": {
        "started_qty": 7,
        "good_qty": 6
      },
      "formula": "Good units / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "final_yield_pct": 100.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "good_qty": 2,
          "final_yield_pct": 100.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "good_qty": 2,
          "final_yield_pct": 66.67
        }
      ]
    },
    {
      "key": "scrap_rate",
      "label": "Scrap rate",
      "section": "quality",
      "value": 14.29,
      "unit": "%",
      "values": {
        "scrap_qty": 1,
        "started_qty": 7
      },
      "formula": "Scrapped units / started units x 100, by order level.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "scrap_qty": 0,
          "scrap_pct": 0.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "scrap_qty": 0,
          "scrap_pct": 0.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "scrap_qty": 1,
          "scrap_pct": 33.33
        }
      ]
    },
    {
      "key": "scrap_cost",
      "label": "Scrap cost",
      "section": "quality",
      "value": 433.33,
      "unit": "INR",
      "values": {
        "scrap_material_inr": 100.0,
        "scrap_operation_inr": 333.33
      },
      "formula": "Material in scrapped units (scrap_material_cost_inr) + run minutes spent on units scrapped at that or a later operation x the log's cost per minute, summed over every order in scope (each scrapped piece once).",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "scrap_qty": 0,
          "scrap_material_inr": 0.0,
          "scrap_operation_inr": 0.0,
          "scrap_cost_inr": 0.0
        },
        {
          "level": "Subassembly",
          "scrap_qty": 0,
          "scrap_material_inr": 0.0,
          "scrap_operation_inr": 0.0,
          "scrap_cost_inr": 0.0
        },
        {
          "level": "Machined component",
          "scrap_qty": 1,
          "scrap_material_inr": 100.0,
          "scrap_operation_inr": 333.33,
          "scrap_cost_inr": 433.33
        }
      ]
    },
    {
      "key": "rework_rate",
      "label": "Rework rate",
      "section": "quality",
      "value": 14.29,
      "unit": "%",
      "values": {
        "rework_qty": 1,
        "rework_cost_inr": 300.0
      },
      "formula": "Reworked units / started units x 100, by order level; rework cost = rework minutes x cost per minute + 'Rework replacement' issues.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": "Per order level; the value is over every order in scope (all levels together).",
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "started_qty": 2,
          "rework_qty": 0,
          "rework_pct": 0.0,
          "rework_cost_inr": 0.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "started_qty": 2,
          "rework_qty": 1,
          "rework_pct": 50.0,
          "rework_cost_inr": 300.0
        },
        {
          "level": "Machined component",
          "orders": 1,
          "started_qty": 3,
          "rework_qty": 0,
          "rework_pct": 0.0,
          "rework_cost_inr": 0.0
        }
      ]
    },
    {
      "key": "schedule_adherence",
      "label": "Orders finished on time",
      "section": "delivery",
      "value": 66.67,
      "unit": "%",
      "values": {
        "orders": 3,
        "on_time": 2,
        "late": 1
      },
      "formula": "Orders with actual_finish on or before planned_finish / all orders in scope x 100, by level; delay = actual - planned finish in hours.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "level": "Finished product",
          "orders": 1,
          "on_time": 0,
          "late": 1,
          "on_time_pct": 0.0,
          "avg_delay_hours_of_late": 6.0,
          "max_delay_hours": 6.0
        },
        {
          "level": "Subassembly",
          "orders": 1,
          "on_time": 1,
          "late": 0,
          "on_time_pct": 100.0,
          "avg_delay_hours_of_late": null,
          "max_delay_hours": null
        },
        {
          "level": "Machined component",
          "orders": 1,
          "on_time": 1,
          "late": 0,
          "on_time_pct": 100.0,
          "avg_delay_hours_of_late": null,
          "max_delay_hours": null
        }
      ]
    },
    {
      "key": "delivery_adherence",
      "label": "Deliveries on time",
      "section": "delivery",
      "value": 100.0,
      "unit": "%",
      "values": {
        "shipments": 2,
        "delivered": 1,
        "on_time": 1,
        "in_transit": 1,
        "avg_days_late_of_late": null
      },
      "formula": "Delivered shipments with delivered date on or before the REAL promised date / delivered shipments x 100 (sim_shipments.on_time); in transit shown beside it. The date filter is the real invoice date.",
      "source_tables": [
        "sim_shipments",
        "sim_serial_allocations",
        "fact_sales_order_lines"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs; real data load (fact_invoice_lines)",
      "real_or_synthetic": "real + synthetic",
      "note": "Newest months first. Delivery dates are simulated; the promised dates are real.",
      "breakdown": [
        {
          "month": "2024-06",
          "shipments": 1,
          "delivered": 0,
          "on_time": 0,
          "on_time_pct": null
        },
        {
          "month": "2024-05",
          "shipments": 1,
          "delivered": 1,
          "on_time": 1,
          "on_time_pct": 100.0
        }
      ]
    },
    {
      "key": "cost_variance",
      "label": "Cost variance",
      "section": "cost",
      "value": 1112.0,
      "unit": "INR",
      "values": {
        "planned_inr": 3368.0,
        "actual_inr": 4480.0,
        "variance_pct": 33.02,
        "units": 2,
        "orders": 1
      },
      "formula": "Actual - planned production cost of the finished pumps in scope, by element (the cost rollup above).",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "key": "raw_material",
          "label": "Raw material",
          "planned_inr": 184.0,
          "actual_inr": 184.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "purchased_components",
          "label": "Purchased components",
          "planned_inr": 2000.0,
          "actual_inr": 2100.0,
          "variance_inr": 100.0,
          "variance_pct": 5.0
        },
        {
          "key": "outside_processing",
          "label": "Outside processing",
          "planned_inr": 16.0,
          "actual_inr": 16.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "labour",
          "label": "Labour (manual operations)",
          "planned_inr": 300.0,
          "actual_inr": 300.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "machine_time",
          "label": "Machine time (CNC)",
          "planned_inr": 500.0,
          "actual_inr": 766.67,
          "variance_inr": 266.67,
          "variance_pct": 53.33
        },
        {
          "key": "inspection_test",
          "label": "Inspection and test",
          "planned_inr": 100.0,
          "actual_inr": 100.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "assembly",
          "label": "Assembly",
          "planned_inr": 200.0,
          "actual_inr": 200.0,
          "variance_inr": 0.0,
          "variance_pct": 0.0
        },
        {
          "key": "packaging",
          "label": "Packaging",
          "planned_inr": 60.0,
          "actual_inr": 80.0,
          "variance_inr": 20.0,
          "variance_pct": 33.33
        },
        {
          "key": "rework",
          "label": "Rework",
          "planned_inr": 0.0,
          "actual_inr": 300.0,
          "variance_inr": 300.0,
          "variance_pct": null
        },
        {
          "key": "scrap",
          "label": "Scrap",
          "planned_inr": 8.0,
          "actual_inr": 433.33,
          "variance_inr": 425.33,
          "variance_pct": 5316.67
        }
      ]
    },
    {
      "key": "top_delays_product",
      "label": "Top delays by product",
      "section": "delivery",
      "value": 6.0,
      "unit": "hours",
      "values": {
        "late_orders": 1,
        "finished_orders": 1
      },
      "formula": "Per finished product: its finished-product orders that finished after planned_finish; total, average and longest delay in hours (actual_finish - planned_finish). Ranked by total delay.",
      "source_tables": [
        "sim_production_orders"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "product_code": "FG1",
          "description": "Item FG1",
          "orders": 1,
          "late_orders": 1,
          "late_pct": 100.0,
          "total_delay_hours": 6.0,
          "avg_delay_hours": 6.0,
          "max_delay_hours": 6.0
        }
      ]
    },
    {
      "key": "top_delays_operation",
      "label": "Top delays by operation",
      "section": "delivery",
      "value": 47.0,
      "unit": "minutes",
      "values": {
        "late_logs": 3
      },
      "formula": "Per operation (level, op no, description): actual minutes (setup + run + downtime) - planned minutes (setup + run), summed over the logs where actual is higher. Ranked by those excess minutes.",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 70.0,
          "actual_min": 100.0,
          "excess_min": 30.0,
          "downtime_min": 20.0,
          "time_efficiency_pct": 70.0
        },
        {
          "rank": 2,
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 20.0,
          "actual_min": 35.0,
          "excess_min": 15.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 57.14
        },
        {
          "rank": 3,
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "late_logs": 1,
          "planned_min": 4.0,
          "actual_min": 6.0,
          "excess_min": 2.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 66.67
        },
        {
          "rank": 4,
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "late_logs": 0,
          "planned_min": 10.0,
          "actual_min": 10.0,
          "excess_min": 0.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 100.0
        },
        {
          "rank": 5,
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "late_logs": 0,
          "planned_min": 40.0,
          "actual_min": 40.0,
          "excess_min": 0.0,
          "downtime_min": 0.0,
          "time_efficiency_pct": 100.0
        }
      ]
    },
    {
      "key": "top_overruns_product",
      "label": "Top cost overruns by product",
      "section": "cost",
      "value": 1112.0,
      "unit": "INR",
      "values": {
        "products_over_plan": 1,
        "products": 1
      },
      "formula": "Per finished product: actual - planned production cost (cost rollup) of its orders in scope, total and per unit. Ranked by the total overrun.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "product_code": "FG1",
          "description": "Item FG1",
          "orders": 1,
          "units": 2,
          "planned_inr": 3368.0,
          "actual_inr": 4480.0,
          "overrun_inr": 1112.0,
          "overrun_pct": 33.02,
          "overrun_per_unit_inr": 556.0,
          "largest_element": "scrap",
          "largest_element_overrun_inr": 425.33
        }
      ]
    },
    {
      "key": "top_overruns_operation",
      "label": "Top cost overruns by operation",
      "section": "cost",
      "value": 470.0,
      "unit": "INR",
      "values": {
        "operations_over_plan": 3
      },
      "formula": "Per operation: actual_cost_inr - planned_cost_inr of its logs (planned for the units that reached the operation, so scrap at a later operation is not counted as an overrun here). Ranked by the overrun.",
      "source_tables": [
        "sim_operation_logs",
        "sim_routing_operations"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic",
      "note": null,
      "breakdown": [
        {
          "rank": 1,
          "operation": "Machined component: op 20 CNC turning",
          "level": "Machined component",
          "op_no": 20,
          "description": "CNC turning",
          "logs": 1,
          "planned_inr": 700.0,
          "actual_inr": 1000.0,
          "overrun_inr": 300.0,
          "overrun_pct": 42.86
        },
        {
          "rank": 2,
          "operation": "Subassembly: op 10 Assemble",
          "level": "Subassembly",
          "op_no": 10,
          "description": "Assemble",
          "logs": 1,
          "planned_inr": 200.0,
          "actual_inr": 350.0,
          "overrun_inr": 150.0,
          "overrun_pct": 75.0
        },
        {
          "rank": 3,
          "operation": "Finished product: op 20 Pack",
          "level": "Finished product",
          "op_no": 20,
          "description": "Pack",
          "logs": 1,
          "planned_inr": 40.0,
          "actual_inr": 60.0,
          "overrun_inr": 20.0,
          "overrun_pct": 50.0
        },
        {
          "rank": 4,
          "operation": "Finished product: op 10 Inspect",
          "level": "Finished product",
          "op_no": 10,
          "description": "Inspect",
          "logs": 1,
          "planned_inr": 100.0,
          "actual_inr": 100.0,
          "overrun_inr": 0.0,
          "overrun_pct": 0.0
        },
        {
          "rank": 5,
          "operation": "Machined component: op 10 Saw blank",
          "level": "Machined component",
          "op_no": 10,
          "description": "Saw blank",
          "logs": 1,
          "planned_inr": 400.0,
          "actual_inr": 400.0,
          "overrun_inr": 0.0,
          "overrun_pct": 0.0
        }
      ]
    }
  ]
}

// GET /api/thread/metrics without the core tables
export const METRICS_NOT_READY: ThreadMetrics = {
  "ready": false,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": {
    "text": "The simulated production records have not been generated yet, so there is nothing to show. An admin makes them with: python ml/bom_demo.py, then python ml/production_demo.py (and for the supply and sales parts python ml/supply_demo.py and python ml/order_to_sale_demo.py).",
    "command": "python ml/production_demo.py",
    "missing_tables": [
      "sim_items",
      "sim_bom_headers",
      "sim_mbom_lines",
      "sim_production_orders",
      "sim_operation_logs",
      "sim_work_centres",
      "sim_material_issues",
      "sim_material_lots",
      "sim_routing_operations"
    ]
  },
  "sources": {
    "production": false,
    "requirements": false,
    "serials": false,
    "supply": false,
    "order_to_sale": false,
    "real_invoices": false,
    "real_stock": false
  },
  "missing_optional": [],
  "cost_version": null,
  "cost_version_parts": null,
  "as_of": null,
  "filters": {
    "product": null,
    "from": null,
    "to": null
  },
  "metrics": []
}

// GET /api/thread/cost
export const COST_ALL: ThreadCost = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "product": null,
    "order": null,
    "serial": null
  },
  "scope": "all",
  "product_code": null,
  "description": null,
  "item_code": null,
  "orders": 1,
  "units": 2,
  "elements": [
    {
      "key": "raw_material",
      "label": "Raw material",
      "planned_inr": 184.0,
      "actual_inr": 184.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 92.0,
      "actual_per_unit_inr": 92.0,
      "note": null
    },
    {
      "key": "purchased_components",
      "label": "Purchased components",
      "planned_inr": 2000.0,
      "actual_inr": 2100.0,
      "variance_inr": 100.0,
      "variance_pct": 5.0,
      "planned_per_unit_inr": 1000.0,
      "actual_per_unit_inr": 1050.0,
      "note": null
    },
    {
      "key": "outside_processing",
      "label": "Outside processing",
      "planned_inr": 16.0,
      "actual_inr": 16.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 8.0,
      "actual_per_unit_inr": 8.0,
      "note": null
    },
    {
      "key": "labour",
      "label": "Labour (manual operations)",
      "planned_inr": 300.0,
      "actual_inr": 300.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 150.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "machine_time",
      "label": "Machine time (CNC)",
      "planned_inr": 500.0,
      "actual_inr": 766.67,
      "variance_inr": 266.67,
      "variance_pct": 53.33,
      "planned_per_unit_inr": 250.0,
      "actual_per_unit_inr": 383.33,
      "note": null
    },
    {
      "key": "inspection_test",
      "label": "Inspection and test",
      "planned_inr": 100.0,
      "actual_inr": 100.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 50.0,
      "actual_per_unit_inr": 50.0,
      "note": null
    },
    {
      "key": "assembly",
      "label": "Assembly",
      "planned_inr": 200.0,
      "actual_inr": 200.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 100.0,
      "actual_per_unit_inr": 100.0,
      "note": null
    },
    {
      "key": "packaging",
      "label": "Packaging",
      "planned_inr": 60.0,
      "actual_inr": 80.0,
      "variance_inr": 20.0,
      "variance_pct": 33.33,
      "planned_per_unit_inr": 30.0,
      "actual_per_unit_inr": 40.0,
      "note": null
    },
    {
      "key": "rework",
      "label": "Rework",
      "planned_inr": 0.0,
      "actual_inr": 300.0,
      "variance_inr": 300.0,
      "variance_pct": null,
      "planned_per_unit_inr": 0.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "scrap",
      "label": "Scrap",
      "planned_inr": 8.0,
      "actual_inr": 433.33,
      "variance_inr": 425.33,
      "variance_pct": 5316.67,
      "planned_per_unit_inr": 4.0,
      "actual_per_unit_inr": 216.67,
      "note": null
    },
    {
      "key": "freight",
      "label": "Freight",
      "planned_inr": null,
      "actual_inr": 100.0,
      "variance_inr": null,
      "variance_pct": null,
      "planned_per_unit_inr": null,
      "actual_per_unit_inr": 100.0,
      "note": "REAL invoice freight of the allocated pumps; outside the production total."
    }
  ],
  "totals": {
    "planned_inr": 3368.0,
    "actual_inr": 4480.0,
    "variance_inr": 1112.0,
    "variance_pct": 33.02,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2240.0,
    "freight_per_unit_inr": 100.0,
    "actual_with_freight_per_unit_inr": 2340.0
  },
  "calibration": null,
  "freight": {
    "known": true,
    "per_unit_inr": 100.0,
    "total_inr": 100.0,
    "units_allocated": 1,
    "units_with_freight": 1,
    "invoice_lines": 1,
    "coverage_pct": 50.0,
    "note": "Freight = the REAL freight_amount of the invoice line each pump was allocated to (sim_serial_allocations), per unit of that line. 0 means the invoice billed no separate freight. Pumps not yet allocated to an invoice (in stock, held, scrapped) have no freight; the actual carrier cost is not in the data."
  },
  "per_order": [],
  "per_order_total": 0,
  "tree": [],
  "serial": null,
  "products": [
    {
      "product_code": "FG1",
      "description": "Item FG1",
      "orders": 1,
      "units": 2,
      "planned_per_unit_inr": 1684.0,
      "actual_per_unit_inr": 2240.0,
      "variance_pct": 33.02,
      "calibration_factor": 0.5
    }
  ],
  "reconciliation": {
    "lots": null,
    "material_usage": null
  },
  "notes": [
    "Every finished product together; pick a product, an order or a serial for the reconciliation."
  ],
  "definitions": {
    "cost_version": {
      "label": "Cost version",
      "unit": "text",
      "formula": "data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote its tables>. Two replies with the same cost version used the same records.",
      "source_tables": [
        "fact_stock_ledger",
        "information_schema.tables"
      ],
      "refresh_point": "real data load (fact_stock_ledger); when ml/bom_demo.py runs; when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_raw_material": {
      "label": "Raw material",
      "unit": "INR",
      "formula": "Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_production_orders",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_purchased_components": {
      "label": "Purchased components",
      "unit": "INR",
      "formula": "Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, grease) at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost.",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_outside_processing": {
      "label": "Outside processing",
      "unit": "INR",
      "formula": "Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the subcontractor's service share (sim_subcontractors.service_share_pct).",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_material_lots",
        "sim_material_issues",
        "sim_subcontractors"
      ],
      "refresh_point": "when ml/supply_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_labour": {
      "label": "Labour (manual operations)",
      "unit": "INR",
      "formula": "Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes (setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and scrap minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate (= sim_production_orders.planned_operation_cost_inr summed over the logs).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_machine_time": {
      "label": "Machine time (CNC)",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_inspection_test": {
      "label": "Inspection and test",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak and run test).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_assembly": {
      "label": "Assembly",
      "unit": "INR",
      "formula": "The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_packaging": {
      "label": "Packaging",
      "unit": "INR",
      "formula": "Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).",
      "source_tables": [
        "sim_material_issues",
        "sim_mbom_lines",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_rework": {
      "label": "Rework",
      "unit": "INR",
      "formula": "Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).",
      "source_tables": [
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_scrap": {
      "label": "Scrap",
      "unit": "INR",
      "formula": "Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_mbom_lines"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_freight": {
      "label": "Freight",
      "unit": "INR per unit",
      "formula": "REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production total; no planned value.",
      "source_tables": [
        "fact_invoice_lines",
        "sim_serial_allocations"
      ],
      "refresh_point": "real data load (fact_invoice_lines); when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_total": {
      "label": "Production cost",
      "unit": "INR",
      "formula": "Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top orders. Variance = actual - planned; % of planned. Freight is shown beside it.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_serial": {
      "label": "Cost of one pump (serial)",
      "unit": "INR",
      "formula": "The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at the order average. The good pumps of an order add up to the order.",
      "source_tables": [
        "sim_serials",
        "sim_as_built_lines",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_calibration": {
      "label": "Calibrated cost",
      "unit": "INR per unit",
      "formula": "Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % of the real average price / the simulated cost per pump). A project assumption, shown beside the element split, never inside it.",
      "source_tables": [
        "sim_cost_calibration"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "reconciliation_three_way": {
      "label": "Three-way match of the lots used",
      "unit": "lots",
      "formula": "Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_supplier_invoices",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "reconciliation_material_usage": {
      "label": "Work-order material usage",
      "unit": "lines",
      "formula": "Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) - required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; assembly losses and rework replacements are shown beside it.",
      "source_tables": [
        "sim_order_requirements",
        "sim_material_issues",
        "sim_mbom_substitutes"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/cost?product=FG1
export const COST_FG1: ThreadCost = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "product": "FG1",
    "order": null,
    "serial": null
  },
  "scope": "product",
  "product_code": "FG1",
  "description": "Item FG1",
  "item_code": "FG1",
  "orders": 1,
  "units": 2,
  "elements": [
    {
      "key": "raw_material",
      "label": "Raw material",
      "planned_inr": 184.0,
      "actual_inr": 184.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 92.0,
      "actual_per_unit_inr": 92.0,
      "note": null
    },
    {
      "key": "purchased_components",
      "label": "Purchased components",
      "planned_inr": 2000.0,
      "actual_inr": 2100.0,
      "variance_inr": 100.0,
      "variance_pct": 5.0,
      "planned_per_unit_inr": 1000.0,
      "actual_per_unit_inr": 1050.0,
      "note": null
    },
    {
      "key": "outside_processing",
      "label": "Outside processing",
      "planned_inr": 16.0,
      "actual_inr": 16.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 8.0,
      "actual_per_unit_inr": 8.0,
      "note": null
    },
    {
      "key": "labour",
      "label": "Labour (manual operations)",
      "planned_inr": 300.0,
      "actual_inr": 300.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 150.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "machine_time",
      "label": "Machine time (CNC)",
      "planned_inr": 500.0,
      "actual_inr": 766.67,
      "variance_inr": 266.67,
      "variance_pct": 53.33,
      "planned_per_unit_inr": 250.0,
      "actual_per_unit_inr": 383.33,
      "note": null
    },
    {
      "key": "inspection_test",
      "label": "Inspection and test",
      "planned_inr": 100.0,
      "actual_inr": 100.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 50.0,
      "actual_per_unit_inr": 50.0,
      "note": null
    },
    {
      "key": "assembly",
      "label": "Assembly",
      "planned_inr": 200.0,
      "actual_inr": 200.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 100.0,
      "actual_per_unit_inr": 100.0,
      "note": null
    },
    {
      "key": "packaging",
      "label": "Packaging",
      "planned_inr": 60.0,
      "actual_inr": 80.0,
      "variance_inr": 20.0,
      "variance_pct": 33.33,
      "planned_per_unit_inr": 30.0,
      "actual_per_unit_inr": 40.0,
      "note": null
    },
    {
      "key": "rework",
      "label": "Rework",
      "planned_inr": 0.0,
      "actual_inr": 300.0,
      "variance_inr": 300.0,
      "variance_pct": null,
      "planned_per_unit_inr": 0.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "scrap",
      "label": "Scrap",
      "planned_inr": 8.0,
      "actual_inr": 433.33,
      "variance_inr": 425.33,
      "variance_pct": 5316.67,
      "planned_per_unit_inr": 4.0,
      "actual_per_unit_inr": 216.67,
      "note": null
    },
    {
      "key": "freight",
      "label": "Freight",
      "planned_inr": null,
      "actual_inr": 100.0,
      "variance_inr": null,
      "variance_pct": null,
      "planned_per_unit_inr": null,
      "actual_per_unit_inr": 100.0,
      "note": "REAL invoice freight of the allocated pumps; outside the production total."
    }
  ],
  "totals": {
    "planned_inr": 3368.0,
    "actual_inr": 4480.0,
    "variance_inr": 1112.0,
    "variance_pct": 33.02,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2240.0,
    "freight_per_unit_inr": 100.0,
    "actual_with_freight_per_unit_inr": 2340.0
  },
  "calibration": {
    "factor": 0.5,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2240.0,
    "calibrated_planned_per_unit_inr": 842.0,
    "calibrated_actual_per_unit_inr": 1120.0,
    "stored_simulated_cost_per_unit_inr": 2.0,
    "stored_calibrated_cost_per_unit_inr": 1.0,
    "target_share": 0.7,
    "calibrated_on": "2024-06-30",
    "note": "The calibration factor (sim_cost_calibration, rule OTS-13) scales the simulated cost to 70 % of the real average price - a project assumption, not a real cost. It is shown beside the element split, never mixed into it. test"
  },
  "freight": {
    "known": true,
    "per_unit_inr": 100.0,
    "total_inr": 100.0,
    "units_allocated": 1,
    "units_with_freight": 1,
    "invoice_lines": 1,
    "coverage_pct": 50.0,
    "note": "Freight = the REAL freight_amount of the invoice line each pump was allocated to (sim_serial_allocations), per unit of that line. 0 means the invoice billed no separate freight. Pumps not yet allocated to an invoice (in stock, held, scrapped) have no freight; the actual carrier cost is not in the data."
  },
  "per_order": [
    {
      "order_no": "PO-1",
      "order_date": "2024-05-10",
      "good_qty": 2,
      "planned_inr": 3368.0,
      "actual_inr": 4480.0,
      "variance_inr": 1112.0,
      "variance_pct": 33.02,
      "planned_per_unit_inr": 1684.0,
      "actual_per_unit_inr": 2240.0
    }
  ],
  "per_order_total": 1,
  "tree": [],
  "serial": null,
  "products": [],
  "reconciliation": {
    "lots": {
      "checked": true,
      "total": 4,
      "matched": 1,
      "explained": 1,
      "problems": 2,
      "shown": 4,
      "rows": [
        {
          "lot_no": "LOT-CTN-001",
          "item_code": "CTN",
          "supplier_id": "SUP02",
          "supply_policy": null,
          "po_no": null,
          "po_line_no": null,
          "ordered_qty": null,
          "delivered_qty": null,
          "accepted_qty": null,
          "lot_qty": 50.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_purchase_order",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-002",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-3",
          "po_line_no": 1,
          "ordered_qty": 5.0,
          "delivered_qty": 5.0,
          "accepted_qty": 5.0,
          "lot_qty": 5.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_invoice",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-001",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-2",
          "po_line_no": 1,
          "ordered_qty": 10.0,
          "delivered_qty": 10.0,
          "accepted_qty": 9.0,
          "lot_qty": 9.0,
          "billed_qty": 9.0,
          "material_invoice_inr": 9000.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [
            "SINV-3"
          ],
          "status": "matched",
          "note": null
        },
        {
          "lot_no": "LOT-RM1-001",
          "item_code": "RM1",
          "supplier_id": "SUP01",
          "supply_policy": "Buy + outside process",
          "po_no": "PO-SUP-1",
          "po_line_no": 1,
          "ordered_qty": 3.0,
          "delivered_qty": 3.0,
          "accepted_qty": 3.0,
          "lot_qty": 3.0,
          "billed_qty": 3.0,
          "material_invoice_inr": 276.0,
          "service_invoice_inr": 24.0,
          "osp_no": null,
          "invoices": [
            "SINV-1",
            "SINV-2"
          ],
          "status": "matched_explained",
          "note": "1 piece lost at the vendor, not billed"
        }
      ],
      "note": null
    },
    "material_usage": {
      "checked": true,
      "orders": 3,
      "lines": 5,
      "lines_over": 0,
      "lines_under": 1,
      "shown": 3,
      "orders_rows": [
        {
          "order_no": "PO-1",
          "order_level": "Finished product",
          "item_code": "FG1",
          "lines": 3,
          "lines_over": 0,
          "lines_under": 1,
          "required_qty": 6.2,
          "issued_qty": 6.0
        },
        {
          "order_no": "PO-1-MC",
          "order_level": "Machined component",
          "item_code": "MC1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 3.0,
          "issued_qty": 3.0
        },
        {
          "order_no": "PO-1-SA",
          "order_level": "Subassembly",
          "item_code": "SA1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 2.0,
          "issued_qty": 2.0
        }
      ],
      "lines_rows": [],
      "note": null
    }
  },
  "notes": [],
  "definitions": {
    "cost_version": {
      "label": "Cost version",
      "unit": "text",
      "formula": "data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote its tables>. Two replies with the same cost version used the same records.",
      "source_tables": [
        "fact_stock_ledger",
        "information_schema.tables"
      ],
      "refresh_point": "real data load (fact_stock_ledger); when ml/bom_demo.py runs; when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_raw_material": {
      "label": "Raw material",
      "unit": "INR",
      "formula": "Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_production_orders",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_purchased_components": {
      "label": "Purchased components",
      "unit": "INR",
      "formula": "Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, grease) at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost.",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_outside_processing": {
      "label": "Outside processing",
      "unit": "INR",
      "formula": "Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the subcontractor's service share (sim_subcontractors.service_share_pct).",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_material_lots",
        "sim_material_issues",
        "sim_subcontractors"
      ],
      "refresh_point": "when ml/supply_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_labour": {
      "label": "Labour (manual operations)",
      "unit": "INR",
      "formula": "Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes (setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and scrap minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate (= sim_production_orders.planned_operation_cost_inr summed over the logs).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_machine_time": {
      "label": "Machine time (CNC)",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_inspection_test": {
      "label": "Inspection and test",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak and run test).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_assembly": {
      "label": "Assembly",
      "unit": "INR",
      "formula": "The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_packaging": {
      "label": "Packaging",
      "unit": "INR",
      "formula": "Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).",
      "source_tables": [
        "sim_material_issues",
        "sim_mbom_lines",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_rework": {
      "label": "Rework",
      "unit": "INR",
      "formula": "Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).",
      "source_tables": [
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_scrap": {
      "label": "Scrap",
      "unit": "INR",
      "formula": "Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_mbom_lines"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_freight": {
      "label": "Freight",
      "unit": "INR per unit",
      "formula": "REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production total; no planned value.",
      "source_tables": [
        "fact_invoice_lines",
        "sim_serial_allocations"
      ],
      "refresh_point": "real data load (fact_invoice_lines); when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_total": {
      "label": "Production cost",
      "unit": "INR",
      "formula": "Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top orders. Variance = actual - planned; % of planned. Freight is shown beside it.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_serial": {
      "label": "Cost of one pump (serial)",
      "unit": "INR",
      "formula": "The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at the order average. The good pumps of an order add up to the order.",
      "source_tables": [
        "sim_serials",
        "sim_as_built_lines",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_calibration": {
      "label": "Calibrated cost",
      "unit": "INR per unit",
      "formula": "Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % of the real average price / the simulated cost per pump). A project assumption, shown beside the element split, never inside it.",
      "source_tables": [
        "sim_cost_calibration"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "reconciliation_three_way": {
      "label": "Three-way match of the lots used",
      "unit": "lots",
      "formula": "Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_supplier_invoices",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "reconciliation_material_usage": {
      "label": "Work-order material usage",
      "unit": "lines",
      "formula": "Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) - required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; assembly losses and rework replacements are shown beside it.",
      "source_tables": [
        "sim_order_requirements",
        "sim_material_issues",
        "sim_mbom_substitutes"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/cost?order=PO-1
export const COST_ORDER: ThreadCost = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "product": null,
    "order": "PO-1",
    "serial": null
  },
  "scope": "order",
  "product_code": "FG1",
  "description": "Item FG1",
  "item_code": "FG1",
  "orders": 1,
  "units": 2,
  "elements": [
    {
      "key": "raw_material",
      "label": "Raw material",
      "planned_inr": 184.0,
      "actual_inr": 184.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 92.0,
      "actual_per_unit_inr": 92.0,
      "note": null
    },
    {
      "key": "purchased_components",
      "label": "Purchased components",
      "planned_inr": 2000.0,
      "actual_inr": 2100.0,
      "variance_inr": 100.0,
      "variance_pct": 5.0,
      "planned_per_unit_inr": 1000.0,
      "actual_per_unit_inr": 1050.0,
      "note": null
    },
    {
      "key": "outside_processing",
      "label": "Outside processing",
      "planned_inr": 16.0,
      "actual_inr": 16.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 8.0,
      "actual_per_unit_inr": 8.0,
      "note": null
    },
    {
      "key": "labour",
      "label": "Labour (manual operations)",
      "planned_inr": 300.0,
      "actual_inr": 300.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 150.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "machine_time",
      "label": "Machine time (CNC)",
      "planned_inr": 500.0,
      "actual_inr": 766.67,
      "variance_inr": 266.67,
      "variance_pct": 53.33,
      "planned_per_unit_inr": 250.0,
      "actual_per_unit_inr": 383.33,
      "note": null
    },
    {
      "key": "inspection_test",
      "label": "Inspection and test",
      "planned_inr": 100.0,
      "actual_inr": 100.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 50.0,
      "actual_per_unit_inr": 50.0,
      "note": null
    },
    {
      "key": "assembly",
      "label": "Assembly",
      "planned_inr": 200.0,
      "actual_inr": 200.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 100.0,
      "actual_per_unit_inr": 100.0,
      "note": null
    },
    {
      "key": "packaging",
      "label": "Packaging",
      "planned_inr": 60.0,
      "actual_inr": 80.0,
      "variance_inr": 20.0,
      "variance_pct": 33.33,
      "planned_per_unit_inr": 30.0,
      "actual_per_unit_inr": 40.0,
      "note": null
    },
    {
      "key": "rework",
      "label": "Rework",
      "planned_inr": 0.0,
      "actual_inr": 300.0,
      "variance_inr": 300.0,
      "variance_pct": null,
      "planned_per_unit_inr": 0.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "scrap",
      "label": "Scrap",
      "planned_inr": 8.0,
      "actual_inr": 433.33,
      "variance_inr": 425.33,
      "variance_pct": 5316.67,
      "planned_per_unit_inr": 4.0,
      "actual_per_unit_inr": 216.67,
      "note": null
    },
    {
      "key": "freight",
      "label": "Freight",
      "planned_inr": null,
      "actual_inr": 100.0,
      "variance_inr": null,
      "variance_pct": null,
      "planned_per_unit_inr": null,
      "actual_per_unit_inr": 100.0,
      "note": "REAL invoice freight of the allocated pumps; outside the production total."
    }
  ],
  "totals": {
    "planned_inr": 3368.0,
    "actual_inr": 4480.0,
    "variance_inr": 1112.0,
    "variance_pct": 33.02,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2240.0,
    "freight_per_unit_inr": 100.0,
    "actual_with_freight_per_unit_inr": 2340.0
  },
  "calibration": {
    "factor": 0.5,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2240.0,
    "calibrated_planned_per_unit_inr": 842.0,
    "calibrated_actual_per_unit_inr": 1120.0,
    "stored_simulated_cost_per_unit_inr": 2.0,
    "stored_calibrated_cost_per_unit_inr": 1.0,
    "target_share": 0.7,
    "calibrated_on": "2024-06-30",
    "note": "The calibration factor (sim_cost_calibration, rule OTS-13) scales the simulated cost to 70 % of the real average price - a project assumption, not a real cost. It is shown beside the element split, never mixed into it. test"
  },
  "freight": {
    "known": true,
    "per_unit_inr": 100.0,
    "total_inr": 100.0,
    "units_allocated": 1,
    "units_with_freight": 1,
    "invoice_lines": 1,
    "coverage_pct": 50.0,
    "note": "Freight = the REAL freight_amount of the invoice line each pump was allocated to (sim_serial_allocations), per unit of that line. 0 means the invoice billed no separate freight. Pumps not yet allocated to an invoice (in stock, held, scrapped) have no freight; the actual carrier cost is not in the data."
  },
  "per_order": [],
  "per_order_total": 0,
  "tree": [
    {
      "order_no": "PO-1",
      "order_level": "Finished product",
      "item_code": "FG1",
      "parent_order_no": null,
      "good_qty": 2,
      "scrap_qty": 0,
      "rework_qty": 0,
      "planned_material_inr": 2228.0,
      "actual_material_inr": 2570.0,
      "planned_operation_inr": 140.0,
      "actual_operation_inr": 160.0
    },
    {
      "order_no": "PO-1-SA",
      "order_level": "Subassembly",
      "item_code": "SA1",
      "parent_order_no": "PO-1",
      "good_qty": 2,
      "scrap_qty": 0,
      "rework_qty": 1,
      "planned_material_inr": 206.0,
      "actual_material_inr": 450.0,
      "planned_operation_inr": 200.0,
      "actual_operation_inr": 350.0
    },
    {
      "order_no": "PO-1-MC",
      "order_level": "Machined component",
      "item_code": "MC1",
      "parent_order_no": "PO-1-SA",
      "good_qty": 2,
      "scrap_qty": 1,
      "rework_qty": 0,
      "planned_material_inr": 206.0,
      "actual_material_inr": 300.0,
      "planned_operation_inr": 800.0,
      "actual_operation_inr": 1400.0
    }
  ],
  "serial": null,
  "products": [],
  "reconciliation": {
    "lots": {
      "checked": true,
      "total": 4,
      "matched": 1,
      "explained": 1,
      "problems": 2,
      "shown": 4,
      "rows": [
        {
          "lot_no": "LOT-CTN-001",
          "item_code": "CTN",
          "supplier_id": "SUP02",
          "supply_policy": null,
          "po_no": null,
          "po_line_no": null,
          "ordered_qty": null,
          "delivered_qty": null,
          "accepted_qty": null,
          "lot_qty": 50.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_purchase_order",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-002",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-3",
          "po_line_no": 1,
          "ordered_qty": 5.0,
          "delivered_qty": 5.0,
          "accepted_qty": 5.0,
          "lot_qty": 5.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_invoice",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-001",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-2",
          "po_line_no": 1,
          "ordered_qty": 10.0,
          "delivered_qty": 10.0,
          "accepted_qty": 9.0,
          "lot_qty": 9.0,
          "billed_qty": 9.0,
          "material_invoice_inr": 9000.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [
            "SINV-3"
          ],
          "status": "matched",
          "note": null
        },
        {
          "lot_no": "LOT-RM1-001",
          "item_code": "RM1",
          "supplier_id": "SUP01",
          "supply_policy": "Buy + outside process",
          "po_no": "PO-SUP-1",
          "po_line_no": 1,
          "ordered_qty": 3.0,
          "delivered_qty": 3.0,
          "accepted_qty": 3.0,
          "lot_qty": 3.0,
          "billed_qty": 3.0,
          "material_invoice_inr": 276.0,
          "service_invoice_inr": 24.0,
          "osp_no": null,
          "invoices": [
            "SINV-1",
            "SINV-2"
          ],
          "status": "matched_explained",
          "note": "1 piece lost at the vendor, not billed"
        }
      ],
      "note": null
    },
    "material_usage": {
      "checked": true,
      "orders": 3,
      "lines": 5,
      "lines_over": 0,
      "lines_under": 1,
      "shown": 3,
      "orders_rows": [
        {
          "order_no": "PO-1",
          "order_level": "Finished product",
          "item_code": "FG1",
          "lines": 3,
          "lines_over": 0,
          "lines_under": 1,
          "required_qty": 6.2,
          "issued_qty": 6.0
        },
        {
          "order_no": "PO-1-MC",
          "order_level": "Machined component",
          "item_code": "MC1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 3.0,
          "issued_qty": 3.0
        },
        {
          "order_no": "PO-1-SA",
          "order_level": "Subassembly",
          "item_code": "SA1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 2.0,
          "issued_qty": 2.0
        }
      ],
      "lines_rows": [
        {
          "order_no": "PO-1",
          "line_no": 10,
          "component_item_code": "SA1",
          "role": "Pump head",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1",
          "line_no": 20,
          "component_item_code": "MOT",
          "role": "Motor",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1",
          "line_no": 30,
          "component_item_code": "CTN",
          "role": "Carton",
          "uom": "EA",
          "required_qty": 2.2,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": -0.2,
          "variance_pct": -9.09,
          "status": "under"
        },
        {
          "order_no": "PO-1-MC",
          "line_no": 10,
          "component_item_code": "RM1",
          "role": "Raw stock",
          "uom": "EA",
          "required_qty": 3.0,
          "issued_qty": 3.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1-SA",
          "line_no": 10,
          "component_item_code": "MC1",
          "role": "Casing",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 1.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        }
      ],
      "note": null
    }
  },
  "notes": [],
  "definitions": {
    "cost_version": {
      "label": "Cost version",
      "unit": "text",
      "formula": "data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote its tables>. Two replies with the same cost version used the same records.",
      "source_tables": [
        "fact_stock_ledger",
        "information_schema.tables"
      ],
      "refresh_point": "real data load (fact_stock_ledger); when ml/bom_demo.py runs; when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_raw_material": {
      "label": "Raw material",
      "unit": "INR",
      "formula": "Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_production_orders",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_purchased_components": {
      "label": "Purchased components",
      "unit": "INR",
      "formula": "Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, grease) at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost.",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_outside_processing": {
      "label": "Outside processing",
      "unit": "INR",
      "formula": "Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the subcontractor's service share (sim_subcontractors.service_share_pct).",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_material_lots",
        "sim_material_issues",
        "sim_subcontractors"
      ],
      "refresh_point": "when ml/supply_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_labour": {
      "label": "Labour (manual operations)",
      "unit": "INR",
      "formula": "Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes (setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and scrap minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate (= sim_production_orders.planned_operation_cost_inr summed over the logs).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_machine_time": {
      "label": "Machine time (CNC)",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_inspection_test": {
      "label": "Inspection and test",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak and run test).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_assembly": {
      "label": "Assembly",
      "unit": "INR",
      "formula": "The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_packaging": {
      "label": "Packaging",
      "unit": "INR",
      "formula": "Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).",
      "source_tables": [
        "sim_material_issues",
        "sim_mbom_lines",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_rework": {
      "label": "Rework",
      "unit": "INR",
      "formula": "Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).",
      "source_tables": [
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_scrap": {
      "label": "Scrap",
      "unit": "INR",
      "formula": "Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_mbom_lines"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_freight": {
      "label": "Freight",
      "unit": "INR per unit",
      "formula": "REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production total; no planned value.",
      "source_tables": [
        "fact_invoice_lines",
        "sim_serial_allocations"
      ],
      "refresh_point": "real data load (fact_invoice_lines); when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_total": {
      "label": "Production cost",
      "unit": "INR",
      "formula": "Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top orders. Variance = actual - planned; % of planned. Freight is shown beside it.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_serial": {
      "label": "Cost of one pump (serial)",
      "unit": "INR",
      "formula": "The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at the order average. The good pumps of an order add up to the order.",
      "source_tables": [
        "sim_serials",
        "sim_as_built_lines",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_calibration": {
      "label": "Calibrated cost",
      "unit": "INR per unit",
      "formula": "Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % of the real average price / the simulated cost per pump). A project assumption, shown beside the element split, never inside it.",
      "source_tables": [
        "sim_cost_calibration"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "reconciliation_three_way": {
      "label": "Three-way match of the lots used",
      "unit": "lots",
      "formula": "Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_supplier_invoices",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "reconciliation_material_usage": {
      "label": "Work-order material usage",
      "unit": "lines",
      "formula": "Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) - required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; assembly losses and rework replacements are shown beside it.",
      "source_tables": [
        "sim_order_requirements",
        "sim_material_issues",
        "sim_mbom_substitutes"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/cost?serial=SN-1-001
export const COST_SERIAL: ThreadCost = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "product": null,
    "order": null,
    "serial": "SN-1-001"
  },
  "scope": "serial",
  "product_code": "FG1",
  "description": "Item FG1",
  "item_code": "FG1",
  "orders": 1,
  "units": 1,
  "elements": [
    {
      "key": "raw_material",
      "label": "Raw material",
      "planned_inr": 92.0,
      "actual_inr": 92.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 92.0,
      "actual_per_unit_inr": 92.0,
      "note": null
    },
    {
      "key": "purchased_components",
      "label": "Purchased components",
      "planned_inr": 1000.0,
      "actual_inr": 1000.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 1000.0,
      "actual_per_unit_inr": 1000.0,
      "note": null
    },
    {
      "key": "outside_processing",
      "label": "Outside processing",
      "planned_inr": 8.0,
      "actual_inr": 8.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 8.0,
      "actual_per_unit_inr": 8.0,
      "note": null
    },
    {
      "key": "labour",
      "label": "Labour (manual operations)",
      "planned_inr": 150.0,
      "actual_inr": 150.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 150.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "machine_time",
      "label": "Machine time (CNC)",
      "planned_inr": 250.0,
      "actual_inr": 383.33,
      "variance_inr": 133.33,
      "variance_pct": 53.33,
      "planned_per_unit_inr": 250.0,
      "actual_per_unit_inr": 383.33,
      "note": null
    },
    {
      "key": "inspection_test",
      "label": "Inspection and test",
      "planned_inr": 50.0,
      "actual_inr": 50.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 50.0,
      "actual_per_unit_inr": 50.0,
      "note": null
    },
    {
      "key": "assembly",
      "label": "Assembly",
      "planned_inr": 100.0,
      "actual_inr": 100.0,
      "variance_inr": 0.0,
      "variance_pct": 0.0,
      "planned_per_unit_inr": 100.0,
      "actual_per_unit_inr": 100.0,
      "note": null
    },
    {
      "key": "packaging",
      "label": "Packaging",
      "planned_inr": 30.0,
      "actual_inr": 40.0,
      "variance_inr": 10.0,
      "variance_pct": 33.33,
      "planned_per_unit_inr": 30.0,
      "actual_per_unit_inr": 40.0,
      "note": null
    },
    {
      "key": "rework",
      "label": "Rework",
      "planned_inr": 0.0,
      "actual_inr": 150.0,
      "variance_inr": 150.0,
      "variance_pct": null,
      "planned_per_unit_inr": 0.0,
      "actual_per_unit_inr": 150.0,
      "note": null
    },
    {
      "key": "scrap",
      "label": "Scrap",
      "planned_inr": 4.0,
      "actual_inr": 216.67,
      "variance_inr": 212.67,
      "variance_pct": 5316.67,
      "planned_per_unit_inr": 4.0,
      "actual_per_unit_inr": 216.67,
      "note": null
    },
    {
      "key": "freight",
      "label": "Freight",
      "planned_inr": null,
      "actual_inr": 100.0,
      "variance_inr": null,
      "variance_pct": null,
      "planned_per_unit_inr": null,
      "actual_per_unit_inr": 100.0,
      "note": "REAL invoice freight of the allocated pumps; outside the production total."
    }
  ],
  "totals": {
    "planned_inr": 1684.0,
    "actual_inr": 2190.0,
    "variance_inr": 506.0,
    "variance_pct": 30.05,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2190.0,
    "freight_per_unit_inr": 100.0,
    "actual_with_freight_per_unit_inr": 2290.0
  },
  "calibration": {
    "factor": 0.5,
    "planned_per_unit_inr": 1684.0,
    "actual_per_unit_inr": 2190.0,
    "calibrated_planned_per_unit_inr": 842.0,
    "calibrated_actual_per_unit_inr": 1095.0,
    "stored_simulated_cost_per_unit_inr": 2.0,
    "stored_calibrated_cost_per_unit_inr": 1.0,
    "target_share": 0.7,
    "calibrated_on": "2024-06-30",
    "note": "The calibration factor (sim_cost_calibration, rule OTS-13) scales the simulated cost to 70 % of the real average price - a project assumption, not a real cost. It is shown beside the element split, never mixed into it. test"
  },
  "freight": {
    "known": true,
    "per_unit_inr": 100.0,
    "total_inr": 100.0,
    "units_allocated": 1,
    "units_with_freight": 1,
    "invoice_lines": 1,
    "coverage_pct": 100.0,
    "note": "Freight = the REAL freight_amount of the invoice line each pump was allocated to (sim_serial_allocations), per unit of that line. 0 means the invoice billed no separate freight. Pumps not yet allocated to an invoice (in stock, held, scrapped) have no freight; the actual carrier cost is not in the data."
  },
  "per_order": [],
  "per_order_total": 0,
  "tree": [
    {
      "order_no": "PO-1",
      "order_level": "Finished product",
      "item_code": "FG1",
      "parent_order_no": null,
      "good_qty": 2,
      "scrap_qty": 0,
      "rework_qty": 0,
      "planned_material_inr": 2228.0,
      "actual_material_inr": 2570.0,
      "planned_operation_inr": 140.0,
      "actual_operation_inr": 160.0
    },
    {
      "order_no": "PO-1-SA",
      "order_level": "Subassembly",
      "item_code": "SA1",
      "parent_order_no": "PO-1",
      "good_qty": 2,
      "scrap_qty": 0,
      "rework_qty": 1,
      "planned_material_inr": 206.0,
      "actual_material_inr": 450.0,
      "planned_operation_inr": 200.0,
      "actual_operation_inr": 350.0
    },
    {
      "order_no": "PO-1-MC",
      "order_level": "Machined component",
      "item_code": "MC1",
      "parent_order_no": "PO-1-SA",
      "good_qty": 2,
      "scrap_qty": 1,
      "rework_qty": 0,
      "planned_material_inr": 206.0,
      "actual_material_inr": 300.0,
      "planned_operation_inr": 800.0,
      "actual_operation_inr": 1400.0
    }
  ],
  "serial": {
    "serial_no": "SN-1-001",
    "order_no": "PO-1",
    "status": "Released",
    "released_at": "2024-05-11T09:00:00",
    "own_lots": [
      {
        "lot_no": "FL-1-SA",
        "item_code": "SA1",
        "qty": 1.0,
        "actual_inr": 225.0,
        "order_average_inr": 225.0,
        "difference_inr": 0.0
      },
      {
        "lot_no": "LOT-MOT-001",
        "item_code": "MOT",
        "qty": 1.0,
        "actual_inr": 1000.0,
        "order_average_inr": 1050.0,
        "difference_inr": -50.0
      },
      {
        "lot_no": "LOT-CTN-001",
        "item_code": "CTN",
        "qty": 1.0,
        "actual_inr": 10.0,
        "order_average_inr": 10.0,
        "difference_inr": 0.0
      }
    ],
    "note": "The order's cost per good unit, corrected for this pump's own lots against the average of the 2 good pumps of the order.",
    "invoice_line_id": 501,
    "shipment_no": "SHP-1"
  },
  "products": [],
  "reconciliation": {
    "lots": {
      "checked": true,
      "total": 4,
      "matched": 1,
      "explained": 1,
      "problems": 2,
      "shown": 4,
      "rows": [
        {
          "lot_no": "LOT-CTN-001",
          "item_code": "CTN",
          "supplier_id": "SUP02",
          "supply_policy": null,
          "po_no": null,
          "po_line_no": null,
          "ordered_qty": null,
          "delivered_qty": null,
          "accepted_qty": null,
          "lot_qty": 50.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_purchase_order",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-002",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-3",
          "po_line_no": 1,
          "ordered_qty": 5.0,
          "delivered_qty": 5.0,
          "accepted_qty": 5.0,
          "lot_qty": 5.0,
          "billed_qty": 0.0,
          "material_invoice_inr": 0.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [],
          "status": "no_invoice",
          "note": null
        },
        {
          "lot_no": "LOT-MOT-001",
          "item_code": "MOT",
          "supplier_id": "SUP02",
          "supply_policy": "Buy",
          "po_no": "PO-SUP-2",
          "po_line_no": 1,
          "ordered_qty": 10.0,
          "delivered_qty": 10.0,
          "accepted_qty": 9.0,
          "lot_qty": 9.0,
          "billed_qty": 9.0,
          "material_invoice_inr": 9000.0,
          "service_invoice_inr": 0.0,
          "osp_no": null,
          "invoices": [
            "SINV-3"
          ],
          "status": "matched",
          "note": null
        },
        {
          "lot_no": "LOT-RM1-001",
          "item_code": "RM1",
          "supplier_id": "SUP01",
          "supply_policy": "Buy + outside process",
          "po_no": "PO-SUP-1",
          "po_line_no": 1,
          "ordered_qty": 3.0,
          "delivered_qty": 3.0,
          "accepted_qty": 3.0,
          "lot_qty": 3.0,
          "billed_qty": 3.0,
          "material_invoice_inr": 276.0,
          "service_invoice_inr": 24.0,
          "osp_no": null,
          "invoices": [
            "SINV-1",
            "SINV-2"
          ],
          "status": "matched_explained",
          "note": "1 piece lost at the vendor, not billed"
        }
      ],
      "note": null
    },
    "material_usage": {
      "checked": true,
      "orders": 3,
      "lines": 5,
      "lines_over": 0,
      "lines_under": 1,
      "shown": 3,
      "orders_rows": [
        {
          "order_no": "PO-1",
          "order_level": "Finished product",
          "item_code": "FG1",
          "lines": 3,
          "lines_over": 0,
          "lines_under": 1,
          "required_qty": 6.2,
          "issued_qty": 6.0
        },
        {
          "order_no": "PO-1-MC",
          "order_level": "Machined component",
          "item_code": "MC1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 3.0,
          "issued_qty": 3.0
        },
        {
          "order_no": "PO-1-SA",
          "order_level": "Subassembly",
          "item_code": "SA1",
          "lines": 1,
          "lines_over": 0,
          "lines_under": 0,
          "required_qty": 2.0,
          "issued_qty": 2.0
        }
      ],
      "lines_rows": [
        {
          "order_no": "PO-1",
          "line_no": 10,
          "component_item_code": "SA1",
          "role": "Pump head",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1",
          "line_no": 20,
          "component_item_code": "MOT",
          "role": "Motor",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1",
          "line_no": 30,
          "component_item_code": "CTN",
          "role": "Carton",
          "uom": "EA",
          "required_qty": 2.2,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": -0.2,
          "variance_pct": -9.09,
          "status": "under"
        },
        {
          "order_no": "PO-1-MC",
          "line_no": 10,
          "component_item_code": "RM1",
          "role": "Raw stock",
          "uom": "EA",
          "required_qty": 3.0,
          "issued_qty": 3.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 0.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        },
        {
          "order_no": "PO-1-SA",
          "line_no": 10,
          "component_item_code": "MC1",
          "role": "Casing",
          "uom": "EA",
          "required_qty": 2.0,
          "issued_qty": 2.0,
          "assembly_loss_qty": 0.0,
          "rework_qty": 1.0,
          "variance_qty": 0.0,
          "variance_pct": 0.0,
          "status": "as_required"
        }
      ],
      "note": null
    }
  },
  "notes": [],
  "definitions": {
    "cost_version": {
      "label": "Cost version",
      "unit": "text",
      "formula": "data <newest real stock report date> | bom / production / supply / order-to-sale <time the generator wrote its tables>. Two replies with the same cost version used the same records.",
      "source_tables": [
        "fact_stock_ledger",
        "information_schema.tables"
      ],
      "refresh_point": "real data load (fact_stock_ledger); when ml/bom_demo.py runs; when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_raw_material": {
      "label": "Raw material",
      "unit": "INR",
      "formula": "Actual: issues of raw stock at their lot price, followed down through the made lots (pump head, machined parts) pro rata to each made lot's material per good unit, less the outside-processing share and less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost (sim_items.std_cost_inr).",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_production_orders",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_purchased_components": {
      "label": "Purchased components",
      "unit": "INR",
      "formula": "Actual: issues of bought parts and consumables (motor, coupling, bearings, seal, fasteners, nameplate, grease) at their lot price, followed through the made lots, less the share moved to scrap. Planned: good output x BOM quantity (net) x standard cost.",
      "source_tables": [
        "sim_material_issues",
        "sim_material_lots",
        "sim_mbom_lines",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_outside_processing": {
      "label": "Outside processing",
      "unit": "INR",
      "formula": "Actual: per supplier lot, service invoices / (material + service invoices) x the lot's cost in the pump - pro rata over the lots in its tree. Planned: standard cost of an outside-processed raw item x the subcontractor's service share (sim_subcontractors.service_share_pct).",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_material_lots",
        "sim_material_issues",
        "sim_subcontractors"
      ],
      "refresh_point": "when ml/supply_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_labour": {
      "label": "Labour (manual operations)",
      "unit": "INR",
      "formula": "Operation cost at manual work centres that are not assembly or packing (saw, deburr): actual = booked minutes (setup + run + downtime) x the log's cost per minute (actual_cost_inr / booked minutes), less rework and scrap minutes; planned = (planned setup + planned run minutes per unit x the order's good output) x the rate (= sim_production_orders.planned_operation_cost_inr summed over the logs).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_machine_time": {
      "label": "Machine time (CNC)",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'machine' (CNC lathes, 700 INR/h).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_inspection_test": {
      "label": "Inspection and test",
      "unit": "INR",
      "formula": "The same as labour, for work centres of kind 'inspection' or 'test' (dimensional and final inspection, leak and run test).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_assembly": {
      "label": "Assembly",
      "unit": "INR",
      "formula": "The same as labour, for the assembly work centres (ASSY-KIT, ASSY-PH, ASSY-FIN).",
      "source_tables": [
        "sim_operation_logs",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_packaging": {
      "label": "Packaging",
      "unit": "INR",
      "formula": "Carton and packing tape lines of the MBOM (material, as above) + the packing operation (PACK-*).",
      "source_tables": [
        "sim_material_issues",
        "sim_mbom_lines",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_rework": {
      "label": "Rework",
      "unit": "INR",
      "formula": "Actual: rework minutes (reworked units x planned run minutes per unit x 1.5, the generator's rework rule) x the log's cost per minute + 'Rework replacement' material issues. Planned: 0 (the standard has no rework).",
      "source_tables": [
        "sim_operation_logs",
        "sim_material_issues"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_scrap": {
      "label": "Scrap",
      "unit": "INR",
      "formula": "Actual: the material in scrapped units (sim_production_orders.scrap_material_cost_inr, moved out of the other material elements pro rata) + the run minutes spent on units scrapped at that or a later operation x the log's cost per minute. Planned: the BOM scrap allowance (gross - net quantity) x standard cost.",
      "source_tables": [
        "sim_production_orders",
        "sim_operation_logs",
        "sim_mbom_lines"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_freight": {
      "label": "Freight",
      "unit": "INR per unit",
      "formula": "REAL fact_invoice_lines.freight_amount / net_quantity of the invoice line each pump was allocated to; the average over the allocated pumps. Null when no pump of the scope is allocated. Not part of the production total; no planned value.",
      "source_tables": [
        "fact_invoice_lines",
        "sim_serial_allocations"
      ],
      "refresh_point": "real data load (fact_invoice_lines); when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "cost_total": {
      "label": "Production cost",
      "unit": "INR",
      "formula": "Planned = the sum of the planned elements; actual = the sum of the actual elements (= the finished order's actual material + the actual operation cost of every order of its tree). Per unit = / good units of the top orders. Variance = actual - planned; % of planned. Freight is shown beside it.",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs",
        "sim_items"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/bom_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_serial": {
      "label": "Cost of one pump (serial)",
      "unit": "INR",
      "formula": "The order tree's cost per good unit, corrected for the pump's own lots: + its as-built lines (qty x the lot's cost per unit, split like the lot) - the average as-built of the order's good pumps. Scrap and rework stay at the order average. The good pumps of an order add up to the order.",
      "source_tables": [
        "sim_serials",
        "sim_as_built_lines",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "cost_calibration": {
      "label": "Calibrated cost",
      "unit": "INR per unit",
      "formula": "Calibrated = actual (or planned) cost per unit x the product's calibration_factor (sim_cost_calibration: 70 % of the real average price / the simulated cost per pump). A project assumption, shown beside the element split, never inside it.",
      "source_tables": [
        "sim_cost_calibration"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "real + synthetic"
    },
    "reconciliation_three_way": {
      "label": "Three-way match of the lots used",
      "unit": "lots",
      "formula": "Per supplier lot in the tree: material PO line -> goods receipt that made the lot -> invoice(s). matched = every invoice 'Matched'; matched_explained = a difference with its reason (rejected or lost pieces are not billed); no_purchase_order / no_receipt / no_invoice / mismatch otherwise.",
      "source_tables": [
        "sim_purchase_order_lines",
        "sim_goods_receipts",
        "sim_supplier_invoices",
        "sim_material_lots"
      ],
      "refresh_point": "when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "reconciliation_material_usage": {
      "label": "Work-order material usage",
      "unit": "lines",
      "formula": "Per order and frozen requirement line: issued ('Normal' + 'Replacement for scrap', a substitute / its ratio) - required (sim_order_requirements.required_qty). over / under when they differ by more than 0.0001; assembly losses and rework replacements are shown beside it.",
      "source_tables": [
        "sim_order_requirements",
        "sim_material_issues",
        "sim_mbom_substitutes"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/make-or-buy
export const MAKE_OR_BUY: ThreadMakeOrBuy = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "item": null,
    "product": null
  },
  "assumptions": [
    {
      "key": "quote_factor",
      "statement": "Buy quote = in-house actual cost per good piece x a per-item factor, fixed from the item code.",
      "value": "0.9 - 1.4"
    },
    {
      "key": "lead_time",
      "statement": "Supplier lead time, fixed from the item code.",
      "value": "21 - 35 days"
    },
    {
      "key": "freight",
      "statement": "Inbound freight of a bought part, share of the quote.",
      "value": "3 %"
    },
    {
      "key": "incoming_inspection",
      "statement": "The item's own inspection minutes x the inspection rate move to receiving; without an inspection operation a share of the quote.",
      "value": "2 % fallback"
    },
    {
      "key": "queue",
      "statement": "Queue between operations in the route lead time.",
      "value": "45 minutes per operation"
    },
    {
      "key": "cost_margin",
      "statement": "A cost difference smaller than this is no clear difference.",
      "value": "5 %"
    },
    {
      "key": "capacity_tight",
      "statement": "CNC utilisation from which capacity counts as tight.",
      "value": "85 %"
    }
  ],
  "assumption_note": "Assumption - replace with a real quote.",
  "capacity": {
    "work_centres": [
      {
        "work_centre_code": "CNC-MC01",
        "months": 2,
        "avg_utilisation_pct": 70.0,
        "max_utilisation_pct": 90.0,
        "avg_actual_utilisation_pct": 77.5,
        "max_actual_utilisation_pct": 95.0
      }
    ],
    "peak_utilisation_pct": 95.0,
    "window": {
      "from": "2023-07-01",
      "to": "2024-06-30"
    },
    "note": null
  },
  "total": 1,
  "shown": 1,
  "truncated": false,
  "items": [
    {
      "item_code": "MC1",
      "description": "Item MC1",
      "role": "Casing",
      "raw_item_code": "RM1",
      "products": [
        "FG1"
      ],
      "orders": 1,
      "good_qty": 2,
      "started_qty": 3,
      "annual_good_qty": 2,
      "in_house": {
        "material_per_piece_inr": 150.0,
        "operation_per_piece_inr": 700.0,
        "cost_per_piece_inr": 850.0,
        "elements_per_piece": {
          "raw_material": 92.0,
          "outside_processing": 8.0,
          "labour": 150.0,
          "machine_time": 383.33,
          "scrap": 216.67
        },
        "scrap_pct": 33.33,
        "rework_pct": 0.0,
        "lead_time_route_days": 0.18,
        "lead_time_actual_days": 4.08,
        "cnc_hours_per_month": 0.1,
        "cnc_share_pct": 100.0,
        "cnc_peak_utilisation_pct": 95.0
      },
      "buy": {
        "assumption": true,
        "label": "Assumption - replace with a real quote.",
        "supplier_id": "SUP01",
        "supplier_name": "Synthetic Supplier 01",
        "quote_factor": 1.2007,
        "quote_per_piece_inr": 1020.6,
        "freight_per_piece_inr": 30.62,
        "incoming_inspection_per_piece_inr": 20.41,
        "total_per_piece_inr": 1071.62,
        "lead_time_days": 27,
        "incoming_rejection_pct": 0.0,
        "rejection_basis": "History of SUP01 (the supplier of its raw stock RM1) at incoming inspection."
      },
      "comparison": {
        "cost_difference_per_piece_inr": 221.62,
        "cost_difference_pct": 26.07,
        "annual_cost_difference_inr": 443.25,
        "lead_time_difference_days": 22.9,
        "quality": "In-house scrap 33.33 % against the supplier's incoming rejection 0.0 %.",
        "capacity": "Buying frees about 0.1 CNC hours a month (100.0 % of the CNC minutes); CNC peak utilisation 95.0 %."
      },
      "recommendation": {
        "decision": "Make - but CNC capacity is tight; get a real quote to free it",
        "text": "Make - but CNC capacity is tight; get a real quote to free it. Cost: buying would cost 26.07 % more per good piece (quote, freight and incoming inspection included). Lead time: 27 days from the supplier against about 4.1 days in house - buying needs more stock on hand to cover it. Quality: the supplier rejects 0.0 % at incoming inspection against 33.33 % in-house scrap (not worse when bought). Capacity: CNC peak utilisation 95.0 % (tight); buying frees about 0.1 CNC hours a month. Assumption - replace with a real quote.",
        "reasons": [
          "Cost: buying would cost 26.07 % more per good piece (quote, freight and incoming inspection included).",
          "Lead time: 27 days from the supplier against about 4.1 days in house - buying needs more stock on hand to cover it.",
          "Quality: the supplier rejects 0.0 % at incoming inspection against 33.33 % in-house scrap (not worse when bought).",
          "Capacity: CNC peak utilisation 95.0 % (tight); buying frees about 0.1 CNC hours a month."
        ]
      }
    }
  ],
  "definitions": {
    "mob_in_house_cost": {
      "label": "In-house cost per good piece",
      "unit": "INR",
      "formula": "(Actual material + actual operation cost of the item's orders) / good pieces; scrap is inside it (scrapped pieces carry no output).",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_lead_time_in_house": {
      "label": "In-house lead time",
      "unit": "days",
      "formula": "Route: (sum of setup + run per unit x average order size + 45 minutes queue per operation) / (16 working hours x 60). Actual: median of actual_finish - actual_start of the item's orders, in days.",
      "source_tables": [
        "sim_routing_operations",
        "sim_production_orders",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_cnc_utilisation": {
      "label": "CNC capacity utilisation",
      "unit": "%",
      "formula": "sim_capacity_plan.utilisation_pct (planned load / available hours) and actual_utilisation_pct of the machine work centres over the 12 months before the stock date; the item's CNC hours per month and share of all CNC minutes in that window.",
      "source_tables": [
        "sim_capacity_plan",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_buy_quote": {
      "label": "Buy option (assumption)",
      "unit": "INR",
      "formula": "No real quote exists. Quote = in-house cost per good piece x a per-item factor 0.9 - 1.4 (fixed from the item code); supplier lead time 21 - 35 days (fixed from the item code); total = quote + 3 % freight + incoming inspection (the item's own inspection minutes x the inspection rate, else 2 % of the quote). Rejection % = the history of the supplier of its raw stock. Assumption - replace with a real quote.",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_goods_receipts",
        "sim_routing_operations",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_recommendation": {
      "label": "Make-or-buy recommendation",
      "unit": "text",
      "formula": "Never on unit price alone: total cost per piece (difference of 5 % or more counts), lead time, quality (buy rejection % against in-house scrap %) and CNC capacity (85 % or more = tight). Buy only when it is clearly cheaper and either capacity is tight or the supplier's quality is not worse; otherwise make.",
      "source_tables": [
        "sim_production_orders",
        "sim_capacity_plan",
        "sim_goods_receipts"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/make-or-buy?item=MC1
export const MAKE_OR_BUY_MC1: ThreadMakeOrBuy = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Simulated production thread (demo): orders, operations, lots, purchasing, shipments and standard costs are generated for SS Manufacturing's trochoid pumps; they are not real data of any company. Real: the stock date, the invoice freight, the promised dates and the stock and demand behind the material plan. Each metric says which.",
  "not_ready": null,
  "sources": {
    "production": true,
    "requirements": true,
    "serials": true,
    "supply": true,
    "order_to_sale": true,
    "real_invoices": true,
    "real_stock": true
  },
  "missing_optional": [],
  "cost_version": "data 2024-06-30 | bom 2024-07-01T10:00 | production 2024-07-01T10:00 | supply 2024-07-01T10:00 | order-to-sale 2024-07-01T10:00",
  "cost_version_parts": {
    "stock_date": "2024-06-30",
    "bom": "2024-07-01T10:00",
    "production": "2024-07-01T10:00",
    "supply": "2024-07-01T10:00",
    "order_to_sale": "2024-07-01T10:00"
  },
  "as_of": "2024-06-30",
  "request": {
    "item": "MC1",
    "product": null
  },
  "assumptions": [
    {
      "key": "quote_factor",
      "statement": "Buy quote = in-house actual cost per good piece x a per-item factor, fixed from the item code.",
      "value": "0.9 - 1.4"
    },
    {
      "key": "lead_time",
      "statement": "Supplier lead time, fixed from the item code.",
      "value": "21 - 35 days"
    },
    {
      "key": "freight",
      "statement": "Inbound freight of a bought part, share of the quote.",
      "value": "3 %"
    },
    {
      "key": "incoming_inspection",
      "statement": "The item's own inspection minutes x the inspection rate move to receiving; without an inspection operation a share of the quote.",
      "value": "2 % fallback"
    },
    {
      "key": "queue",
      "statement": "Queue between operations in the route lead time.",
      "value": "45 minutes per operation"
    },
    {
      "key": "cost_margin",
      "statement": "A cost difference smaller than this is no clear difference.",
      "value": "5 %"
    },
    {
      "key": "capacity_tight",
      "statement": "CNC utilisation from which capacity counts as tight.",
      "value": "85 %"
    }
  ],
  "assumption_note": "Assumption - replace with a real quote.",
  "capacity": {
    "work_centres": [
      {
        "work_centre_code": "CNC-MC01",
        "months": 2,
        "avg_utilisation_pct": 70.0,
        "max_utilisation_pct": 90.0,
        "avg_actual_utilisation_pct": 77.5,
        "max_actual_utilisation_pct": 95.0
      }
    ],
    "peak_utilisation_pct": 95.0,
    "window": {
      "from": "2023-07-01",
      "to": "2024-06-30"
    },
    "note": null
  },
  "total": 1,
  "shown": 1,
  "truncated": false,
  "items": [
    {
      "item_code": "MC1",
      "description": "Item MC1",
      "role": "Casing",
      "raw_item_code": "RM1",
      "products": [
        "FG1"
      ],
      "orders": 1,
      "good_qty": 2,
      "started_qty": 3,
      "annual_good_qty": 2,
      "in_house": {
        "material_per_piece_inr": 150.0,
        "operation_per_piece_inr": 700.0,
        "cost_per_piece_inr": 850.0,
        "elements_per_piece": {
          "raw_material": 92.0,
          "outside_processing": 8.0,
          "labour": 150.0,
          "machine_time": 383.33,
          "scrap": 216.67
        },
        "scrap_pct": 33.33,
        "rework_pct": 0.0,
        "lead_time_route_days": 0.18,
        "lead_time_actual_days": 4.08,
        "cnc_hours_per_month": 0.1,
        "cnc_share_pct": 100.0,
        "cnc_peak_utilisation_pct": 95.0
      },
      "buy": {
        "assumption": true,
        "label": "Assumption - replace with a real quote.",
        "supplier_id": "SUP01",
        "supplier_name": "Synthetic Supplier 01",
        "quote_factor": 1.2007,
        "quote_per_piece_inr": 1020.6,
        "freight_per_piece_inr": 30.62,
        "incoming_inspection_per_piece_inr": 20.41,
        "total_per_piece_inr": 1071.62,
        "lead_time_days": 27,
        "incoming_rejection_pct": 0.0,
        "rejection_basis": "History of SUP01 (the supplier of its raw stock RM1) at incoming inspection."
      },
      "comparison": {
        "cost_difference_per_piece_inr": 221.62,
        "cost_difference_pct": 26.07,
        "annual_cost_difference_inr": 443.25,
        "lead_time_difference_days": 22.9,
        "quality": "In-house scrap 33.33 % against the supplier's incoming rejection 0.0 %.",
        "capacity": "Buying frees about 0.1 CNC hours a month (100.0 % of the CNC minutes); CNC peak utilisation 95.0 %."
      },
      "recommendation": {
        "decision": "Make - but CNC capacity is tight; get a real quote to free it",
        "text": "Make - but CNC capacity is tight; get a real quote to free it. Cost: buying would cost 26.07 % more per good piece (quote, freight and incoming inspection included). Lead time: 27 days from the supplier against about 4.1 days in house - buying needs more stock on hand to cover it. Quality: the supplier rejects 0.0 % at incoming inspection against 33.33 % in-house scrap (not worse when bought). Capacity: CNC peak utilisation 95.0 % (tight); buying frees about 0.1 CNC hours a month. Assumption - replace with a real quote.",
        "reasons": [
          "Cost: buying would cost 26.07 % more per good piece (quote, freight and incoming inspection included).",
          "Lead time: 27 days from the supplier against about 4.1 days in house - buying needs more stock on hand to cover it.",
          "Quality: the supplier rejects 0.0 % at incoming inspection against 33.33 % in-house scrap (not worse when bought).",
          "Capacity: CNC peak utilisation 95.0 % (tight); buying frees about 0.1 CNC hours a month."
        ]
      }
    }
  ],
  "definitions": {
    "mob_in_house_cost": {
      "label": "In-house cost per good piece",
      "unit": "INR",
      "formula": "(Actual material + actual operation cost of the item's orders) / good pieces; scrap is inside it (scrapped pieces carry no output).",
      "source_tables": [
        "sim_production_orders",
        "sim_material_issues",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_lead_time_in_house": {
      "label": "In-house lead time",
      "unit": "days",
      "formula": "Route: (sum of setup + run per unit x average order size + 45 minutes queue per operation) / (16 working hours x 60). Actual: median of actual_finish - actual_start of the item's orders, in days.",
      "source_tables": [
        "sim_routing_operations",
        "sim_production_orders",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_cnc_utilisation": {
      "label": "CNC capacity utilisation",
      "unit": "%",
      "formula": "sim_capacity_plan.utilisation_pct (planned load / available hours) and actual_utilisation_pct of the machine work centres over the 12 months before the stock date; the item's CNC hours per month and share of all CNC minutes in that window.",
      "source_tables": [
        "sim_capacity_plan",
        "sim_operation_logs"
      ],
      "refresh_point": "when ml/order_to_sale_demo.py runs; when ml/production_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_buy_quote": {
      "label": "Buy option (assumption)",
      "unit": "INR",
      "formula": "No real quote exists. Quote = in-house cost per good piece x a per-item factor 0.9 - 1.4 (fixed from the item code); supplier lead time 21 - 35 days (fixed from the item code); total = quote + 3 % freight + incoming inspection (the item's own inspection minutes x the inspection rate, else 2 % of the quote). Rejection % = the history of the supplier of its raw stock. Assumption - replace with a real quote.",
      "source_tables": [
        "sim_supplier_invoices",
        "sim_goods_receipts",
        "sim_routing_operations",
        "sim_work_centres"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/supply_demo.py runs",
      "real_or_synthetic": "synthetic"
    },
    "mob_recommendation": {
      "label": "Make-or-buy recommendation",
      "unit": "text",
      "formula": "Never on unit price alone: total cost per piece (difference of 5 % or more counts), lead time, quality (buy rejection % against in-house scrap %) and CNC capacity (85 % or more = tight). Buy only when it is clearly cheaper and either capacity is tight or the supplier's quality is not worse; otherwise make.",
      "source_tables": [
        "sim_production_orders",
        "sim_capacity_plan",
        "sim_goods_receipts"
      ],
      "refresh_point": "when ml/production_demo.py runs; when ml/supply_demo.py runs; when ml/order_to_sale_demo.py runs",
      "real_or_synthetic": "synthetic"
    }
  }
}

// GET /api/thread/assumptions
export const ASSUMPTIONS: AssumptionsRegister = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Project assumptions of the SYNTHETIC demonstration data (SS Manufacturing production digital thread): the rules and numbers the simulated BOM, production, supply and order-to-sale records were generated with. 'Unverified' = nobody has confirmed them yet; they are not the rules of any real company.",
  "not_ready": null,
  "filters": {
    "area": "",
    "status": "",
    "q": ""
  },
  "recorded_at": "2026-10-31",
  "total": 80,
  "shown": 80,
  "assumptions": [
    {
      "assumption_id": "BOM-01",
      "area": "Product structure",
      "statement": "The three families are built as in their templates: pump head / pump end / rotating group is the one subassembly, with the listed roles and no others.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-02",
      "area": "Product structure",
      "statement": "A hydraulic motor has no electric motor; the kW in its description is its rated output and only sets its size class.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-03",
      "area": "Product structure",
      "statement": "A coolant pump has no coupling (flange motor, extended shaft); a trochoid pump has one.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-04",
      "area": "Product structure",
      "statement": "Size class from power: S up to 0.75 kW, M 1.5 - 2.2 kW, L from 3.7 kW.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-05",
      "area": "Product structure",
      "statement": "The frame number identifies the hydraulic / mechanical size; products with the same family, frame number and size class share one subassembly.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-06",
      "area": "Product structure",
      "statement": "The series letters and the suffix of a description do not change the BOM.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-07",
      "area": "Items and materials",
      "statement": "The existing raw materials named Casing, Cover plate, Rotor, Shaft and Cast iron housing blank are raw stock that is machined; Seal kit SUS304 is a purchased part used as it is; packing tape, grease and hydraulic oil are consumables; gloves are in no BOM.",
      "source": "Item master",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-08",
      "area": "Items and materials",
      "statement": "Materials per role: TP casing FC200, rotor FC200 or SPCC, shaft FC200, cover SUS304; CP body ADC12, impeller ADC12, shaft FC200, cover ADC12; HM housing cast iron blank, rotor FC200 or SPCC, shaft FC200, end cover SUS304.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-09",
      "area": "Items and materials",
      "statement": "The item of a material pool a variant uses is pool[frame number mod pool size]: a fixed, documented rule, not an engineering fit.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-10",
      "area": "Items and materials",
      "statement": "One raw piece makes one machined piece (plus scrap); the same raw item can feed machined components of different families and sizes.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-11",
      "area": "Items and materials",
      "statement": "Every existing item is counted in EA = one stock unit of the stock ledger (one roll / container for tape, grease and oil); fastener kits are SET.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-12",
      "area": "Items and materials",
      "statement": "Subassemblies, machined components, motors, couplings, bearings, fastener kits, nameplate and cartons are new items; their codes, descriptions and prices are invented.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-13",
      "area": "Quantities and scrap",
      "statement": "Quantity per parent: 1 of each structural part, 2 bearings, 1 fastener kit per assembly and per mounting, 1 nameplate, 1 carton; packing tape 0.03 / 0.05 / 0.08, grease 0.01 / 0.02 / 0.03, test oil 0.02 / 0.03 / 0.05 stock units by size S / M / L.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-14",
      "area": "Quantities and scrap",
      "statement": "Scrap: machining scrap of raw stock 4 % rotor, 3 % casing and housing, 2 % shaft and cover plate; 1 % fastener kits and nameplate, 2 % carton, 5 % consumables, 0 % the rest. Gross quantity = quantity x (1 + scrap %).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-15",
      "area": "Quantities and scrap",
      "statement": "The engineering BOM has no scrap, raw stock, consumables or packaging; the manufacturing BOM has all of them.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-16",
      "area": "Quantities and scrap",
      "statement": "Substitutes are one for one (ratio 1) and are the next item of the same material pool.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-17",
      "area": "Quantities and scrap",
      "statement": "Every BOM is revision A from 2024-04-01 (the start of the loaded data). The trochoid pumps' finished-product BOMs get revision B from 2027-01-01 with 2 mounting fastener kits (an invented design change).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-18",
      "area": "Supply",
      "statement": "Suppliers are fictional; each material group has one.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-19",
      "area": "Supply",
      "statement": "Existing items: lead time = the item master's, else the median of the item group; safety stock = the item master minimum; unit cost = the item master amount, else the stock ledger cost; order multiple and minimum order 50.",
      "source": "Item master",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-20",
      "area": "Supply",
      "statement": "New bought items: lead time 45 days motors, 30 couplings and bearings, 20 fastener kits, 15 nameplate and cartons; assumed prices, minimum orders and multiples; safety stock = half the nominal use during the lead time.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-21",
      "area": "Supply",
      "statement": "Nominal monthly use = average monthly net sales of the last 12 months of the products that use an item x its gross BOM quantity; synthetic stock of a new bought item = 0.3 - 3 months of it; about half have one open order of about one month's use.",
      "source": "Sales history",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-22",
      "area": "Supply",
      "statement": "Made items have no stock on the stock date (made to order, lot for lot); make lead times 3 days (subassembly) and 7 days (machined component).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-23",
      "area": "Supply",
      "statement": "The open supplier quantity of an existing item arrives one lead time after the stock date (the item master has no due date).",
      "source": "Item master",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-24",
      "area": "Planning",
      "statement": "Production = demand - finished stock - scheduled receipts, built in the calendar month of the demand; open customer orders are not taken off the finished stock again.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-25",
      "area": "Planning",
      "statement": "Month buckets are the calendar months of the demand forecast; a month that ended on or before the stock date is skipped.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-26",
      "area": "Planning",
      "statement": "Components are needed in the month their parent is built; make times move only the need-by and order-by dates earlier.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-27",
      "area": "Planning",
      "statement": "One suggested order per month that needs one; a stock report more than 45 days older than the forecast's data is out of date (no order).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-28",
      "area": "Planning",
      "statement": "Costs of made items are material only (no labour, no overhead).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-29",
      "area": "Engineering change",
      "statement": "Every BOM revision names the engineering change that released it. Revisions are approved by a synthetic role: 'Design engineer (synthetic)' for an EBOM, 'Manufacturing engineer (synthetic)' for an MBOM; a change by 'Engineering manager (synthetic)'.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-30",
      "area": "Engineering change",
      "statement": "ECN-0001 released every revision A, approved on 2024-03-25, valid from 2024-04-01.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-31",
      "area": "Engineering change",
      "statement": "ECN-0002 released the trochoid pumps' revision B (2 mounting fastener kits), approved on 2026-11-20, valid from 2027-01-01.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-32",
      "area": "Engineering change",
      "statement": "ECN-0003 is a PROPOSED change of FG00849 only: revision C of its EBOM and MBOM replaces the plain shaft coupling PP-CPL-L by the spacer coupling PP-CPS-L from 2027-04-01. It is not approved: approved_by and approved_at are empty.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-33",
      "area": "Engineering change",
      "statement": "A revision that is not approved is never used by the material plan or production, whatever its dates; it may overlap an approved revision. Approved revisions of one parent and BOM type never overlap.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-34",
      "area": "Engineering change",
      "statement": "An item that only a proposed revision uses (PP-CPS-L) is in the item master with an assumed price, 0 stock and no open order.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-35",
      "area": "Product structure",
      "statement": "Every design BOM line is the same item, with the same quantity, as one line of the manufacturing BOM of the same parent and revision ('Same item'); raw stock, consumables and packaging are 'Manufacturing only'.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-36",
      "area": "Supply policy",
      "statement": "Supply policy by item type: finished product and subassembly 'Assemble', machined component 'Make', purchased part, consumable and other raw stock 'Buy'.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-37",
      "area": "Supply policy",
      "statement": "Casing / housing blanks (Casing FC200, Casing ADC12, Cast iron housing blank) are 'Buy + outside process': bought, then sent to a vendor for stress relieving before machining.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-38",
      "area": "Supply policy",
      "statement": "Shaft bar (Shaft FC200) is 'Buy, direct to subcontractor': the bar supplier delivers straight to a heat-treat subcontractor, who anneals it and delivers it to the plant.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-01",
      "area": "Data",
      "statement": "The real data has sales order lines, invoice lines and credit notes only. Configuration checks, allocations, packing, shipments, deliveries, returns handling, field feedback, maintenance work orders and the capacity plan are generated.",
      "source": "ss_gold has no such tables (checked 16-Dec-2026)",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-02",
      "area": "Scope",
      "statement": "In scope are the finished products that have simulated serials (the 77 trochoid pumps of the production demo); every real sales order line, invoice line and credit note line of those products is used, nothing else.",
      "source": "sim_serials",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-03",
      "area": "Roles",
      "statement": "The project has no departments, only staff users: the 12 roles are labels the records use; the role texts of the other generators map to them (ROLE_TEXT_MAP).",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-04",
      "area": "Configuration",
      "statement": "A pump's configuration is its catalogue variant (series, frame, suffix, kW, size from sim_product_variants; voltage and frequency from the description). The gate passes when an approved MBOM revision is effective on the real order date.",
      "source": "sim_product_variants, sim_bom_headers",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-05",
      "area": "Capacity",
      "statement": "Available hours = the work centre's hours per day x the working days Monday - Saturday of the month (no holiday calendar). Planned load = planned setup + run minutes of the operation logs, counted in the month their setup starts.",
      "source": "sim_work_centres, sim_operation_logs",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-06",
      "area": "Allocation",
      "statement": "Each real invoice line (document_type 'INVOICE', net quantity > 0) of an in-scope pump gets released serials first released first allocated, only serials released on or before the invoice date; held and scrapped pumps are never allocated; a serial is allocated once and never again (also not after a return). Units with no released serial left are recorded as stock from before the simulated records, with their quantity and no serial. Debit notes carry no goods and are left out.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-07",
      "area": "Shipping",
      "statement": "One shipment per invoice with in-scope lines. Packed on the invoice day (from 09:00, never before the last allocated pump was released); shipped on the invoice day (60 %), 1 day (30 %) or 2 days (10 %) after it - a GST tax invoice is issued at or before the goods leave - but never after the stock date. Domestic road transit 1 - 5 days; an export is delivered when handed to the forwarder at the Indian port (FOB), 2 - 5 days after shipping. Sunday deliveries move to Monday. Carriers are fictional.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-08",
      "area": "Delivery",
      "statement": "A shipment not delivered by the end of the stock date is 'In transit' (no delivery time, no proof of delivery, no on-time result yet). On time = delivered on or before the earliest promised date of the invoice's sales order lines.",
      "source": "fact_sales_order_lines.delivery_date (promised)",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-09",
      "area": "Returns",
      "statement": "A real credit note line of an in-scope pump takes back the serials allocated to the same product on its original invoice, first shipped first returned, never one serial twice; units beyond them have no serial. Kind: a reason with a quality word = 'Warranty / quality claim'; a commercial reason ('return', 'rate difference', ...) credited at >= 90 % of the original unit price = 'Commercial return'; anything else 'Unclassified'. The real reason text 'Rate difference / return' cannot tell a price correction from a physical return.",
      "source": "fact_invoice_lines.issue_reason",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-10",
      "area": "Field feedback",
      "statement": "Only quality claims with a serial get field feedback: the suspected item is the as-built component of the role the reason points at (motor, coupling, else the pump head lot); the action is a quality review, or an engineering change request when the same item is suspected in 2 claims within 180 days. No claim is invented.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-11",
      "area": "Maintenance",
      "statement": "Each 'Fault flagged' event of the Machine Health demo is one maintenance work order: started at the fault, finished at the corrective action event of the same run; spare parts by action type are fictional with assumed prices; affected production = the operation logs on that machine's work centre that start within 7 days of the fault.",
      "source": "sim_machine_events; project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-12",
      "area": "Margin",
      "statement": "Revenue is REAL (net_taxable_value of the invoice line, before GST and freight). Cost is SIMULATED: per serial, its finished order's actual material cost plus the actual operation cost of every order of its tree, divided by the order's good units (as ml/production_demo.py works out the cost per pump). Units without a serial have no cost; the margin is on the revenue of the units with a cost (covered revenue). Credit notes are shown beside it, not netted.",
      "source": "fact_invoice_lines; sim_production_orders",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-13",
      "area": "Cost calibration",
      "statement": "The calibrated cost of a pump is 70 % of its average real selling price; a project assumption, not a real cost. Per pump, factor = 0.70 x the average real price of the units that have a serial cost / their average simulated cost per pump; calibrated cost = simulated cost x factor. The margin is on the calibrated cost; the simulated cost and margin stay beside it.",
      "source": "project assumption (chosen 16-Dec); prices from fact_invoice_lines",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-01",
      "area": "Routes",
      "statement": "Machined parts: saw, CNC turning, deburr and wash, dimensional inspection; pump head: kit, assemble, leak test; pump: mount, run test, final inspection, pack.",
      "source": "Typical machining and assembly steps chosen for the demo (MC_OPS, SA_OPS, FG_OPS)",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-02",
      "area": "Operation times",
      "statement": "Setup and run minutes per unit of MC_RUN, MC_SETUP, SA_OPS and FG_OPS; actual = planned x 0.9 - 1.2 (8 % of operations 1.25 - 2.0); a medium frame takes the middle of large and small.",
      "source": "Project assumption; CNC turning setup and run of shaft and rotor follow the Cost Estimator demo",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-03",
      "area": "Working time",
      "statement": "Monday - Saturday 06:00 - 22:00 (two shifts); a finished-product receipt is booked at about 18:00.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-04",
      "area": "Scrap rates",
      "statement": "Machined parts: the MBOM's machining scrap split saw 15 %, turning 60 %, inspection 25 %; pump head assemble 0.3 %, leak test 0.5 %; pump run test 0.3 %, final inspection 0.2 %; about 8 % of orders 2 - 3.5 times worse.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-05",
      "area": "Rework rates",
      "statement": "Leak test 3 %, run test 3 % (insulation failures are a share of it), mounting 0.8 %; a seal leak replaces the seal.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-06",
      "area": "Work centre rates",
      "statement": "Saw 450 and CNC turning 700 INR/h; deburr 350, kitting 300, assembly 450, leak test 550, run test 600, inspection 500, packing 300 INR/h.",
      "source": "Saw and CNC turning: Cost Estimator demo rates (portal/cost_demo.py); the rest assumed",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-07",
      "area": "Inspection limits",
      "statement": "Every lower / upper limit of INSPECTION (bores, diameters, leak rate, flow, pressure, vibration, run-out, insulation).",
      "source": "Project assumption - not an approved specification; not from a drawing, a specification or a standard",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-08",
      "area": "Inspection sampling",
      "statement": "Leak test, run test and insulation every unit; dimensional inspection 5 pieces per order on 2 characteristics; coupling run-out 3 pumps per order; 2 % of sampled good pieces just out of limits and accepted by concession.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-09",
      "area": "Insulation check",
      "statement": "Every finished pump is tested at 500 V DC at the run test; it passes from 1 MOhm (1000 MOhm is the top of the tester's range); a failure is dried, resealed and tested again (ELT-01).",
      "source": "Project assumption added 15-Dec; not an approved specification",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-10",
      "area": "Instruments",
      "statement": "One synthetic instrument per kind and work centre (two outside micrometers); each is calibrated every 12 months, a few days before the previous calibration runs out.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-11",
      "area": "Serial numbers",
      "statement": "Every finished pump started at final assembly gets a serial 'SN-' + order number without 'PO-' + unit number (3 digits); a scrapped pump keeps its serial. Pump heads and machined parts are traced by lot, not by serial.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-12",
      "area": "Motor serials",
      "statement": "A motor's serial is its supplier lot number + the running number of the motor inside the lot, in the order the motors are used.",
      "source": "Project assumption (the supplier's own serials are not known)",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-13",
      "area": "As-built allocation",
      "statement": "The parts issued to a pump order are given to its units first in, first out: units in unit-number order, issues in issue order; replacement units have the highest unit numbers. Assembly losses are in no unit.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-14",
      "area": "Release gate",
      "statement": "A pump is released only when its run test and insulation check finally passed, it passed final inspection (a sampled run-out out of limits only with an approved concession), the leak test of its pump head lot passed (lot level) and no NC of its order is open.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-15",
      "area": "Deviations",
      "statement": "A substitute needs a deviation approved by the production engineer before the first issue; a 'Use as is' NC needs a concession approved by the quality manager when the NC is closed.",
      "source": "Project assumption (synthetic roles)",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-16",
      "area": "Supplier lots",
      "statement": "A lot is a delivery of the item's supplier 2 - 6 days before it is needed, sized for 45 days of use by the item's lot rule; price = standard cost x about 3 % a year lower before the stock date x 0.97 - 1.04.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-17",
      "area": "Substitutes",
      "statement": "12 % of pump orders use the packing tape substitute of the MBOM.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-18",
      "area": "Open non-conformances",
      "statement": "A scrap or concession NC found in the last 35 days before the stock date may still be open (about 60 %); rework NCs close the same day.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-01",
      "area": "Data",
      "statement": "SS Manufacturing's data has no purchase orders, goods receipts, inspections, invoices, subcontracting or ownership records; every one of these rows is generated.",
      "source": "ss_gold has no such tables (checked 15-Dec-2026)",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-02",
      "area": "Supply policy",
      "statement": "Raw stock Casing FC200, Casing ADC12 and Cast iron housing blank is bought and then stress relieved at a heat treater with our material; raw stock Shaft FC200 is delivered by the bar supplier straight to a heat treater for annealing; everything else bought is a finished item from the supplier.",
      "source": "ml/bom_demo.py SUPPLY_POLICY_BY_MATERIAL",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-03",
      "area": "Subcontractors",
      "statement": "Two fictional heat treaters: SUB01 stress relieving (turnaround 4 - 8 days), SUB02 annealing (5 - 9 days).",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-04",
      "area": "Ordering",
      "statement": "Each lot is one PO line; the supplier delivers exactly the ordered quantity; a PO groups the lines of one supplier, order date and ship-to; order date = receipt date - the item's lead time (sim_item_planning), the receipt being 2 days early to 3 days late.",
      "source": "project assumption; lead time from sim_item_planning",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-05",
      "area": "Incoming inspection",
      "statement": "About 3 % of deliveries to our stores have a rejection of 0.5 - 2 % of the pieces (1 - 10 pieces); rejected pieces go back to the supplier, are not replaced on the same PO line and are not billed. Deliveries straight to a subcontractor are counted there, not rejected. Sample sizes follow a simple lot-size table (8 up to 50 pieces ... 50 above 1,200).",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-06",
      "area": "Outside processing",
      "statement": "0 - 1 % of the pieces sent are lost at the heat treater (cracked, distorted, bent); the loss is ours and the vendor does not bill the lost pieces.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-07",
      "area": "Prices",
      "statement": "A 'Buy' lot is billed at its lot price. For an outside-processed lot the service rate is 8 % (stress relieving) or 6 % (annealing) of the lot price per good piece, and the material price is set so that material invoice + service invoice = lot price x pieces returned (within rounding): the lot price stays the full cost per good piece. Amounts are before tax.",
      "source": "project assumption; lot price from sim_material_lots",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-08",
      "area": "Ownership",
      "statement": "Material belongs to SS Manufacturing from the moment it is received (at our stores or at the subcontractor) and stays ours while the subcontractor holds it; rejected pieces go back to the supplier's ownership.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-09",
      "area": "Vendor-held stock",
      "statement": "Two outside-processing orders per path are open at the stock date (dispatched 3 - 20 days before it); their material is new receipts that are not yet lots in sim_material_lots.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-10",
      "area": "Approved parts",
      "statement": "Every bought item with a lot has one approved supplier part (its sim_item_planning supplier), approved 30 days before its first order.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "SUP-11",
      "area": "Invoices",
      "statement": "A supplier invoices each PO line once, 0 - 6 days after the receipt (or the return from the heat treater), never after the stock date; the invoice price is the PO price.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/supply_demo.py",
      "recorded_at": "2026-10-31"
    }
  ],
  "areas": [
    {
      "area": "Allocation",
      "count": 1
    },
    {
      "area": "Approved parts",
      "count": 1
    },
    {
      "area": "As-built allocation",
      "count": 1
    },
    {
      "area": "Capacity",
      "count": 1
    },
    {
      "area": "Configuration",
      "count": 1
    },
    {
      "area": "Cost calibration",
      "count": 1
    },
    {
      "area": "Data",
      "count": 2
    },
    {
      "area": "Delivery",
      "count": 1
    },
    {
      "area": "Deviations",
      "count": 1
    },
    {
      "area": "Engineering change",
      "count": 6
    },
    {
      "area": "Field feedback",
      "count": 1
    },
    {
      "area": "Incoming inspection",
      "count": 1
    },
    {
      "area": "Inspection limits",
      "count": 1
    },
    {
      "area": "Inspection sampling",
      "count": 1
    },
    {
      "area": "Instruments",
      "count": 1
    },
    {
      "area": "Insulation check",
      "count": 1
    },
    {
      "area": "Invoices",
      "count": 1
    },
    {
      "area": "Items and materials",
      "count": 6
    },
    {
      "area": "Maintenance",
      "count": 1
    },
    {
      "area": "Margin",
      "count": 1
    },
    {
      "area": "Motor serials",
      "count": 1
    },
    {
      "area": "Open non-conformances",
      "count": 1
    },
    {
      "area": "Operation times",
      "count": 1
    },
    {
      "area": "Ordering",
      "count": 1
    },
    {
      "area": "Outside processing",
      "count": 1
    },
    {
      "area": "Ownership",
      "count": 1
    },
    {
      "area": "Planning",
      "count": 5
    },
    {
      "area": "Prices",
      "count": 1
    },
    {
      "area": "Product structure",
      "count": 7
    },
    {
      "area": "Quantities and scrap",
      "count": 5
    },
    {
      "area": "Release gate",
      "count": 1
    },
    {
      "area": "Returns",
      "count": 1
    },
    {
      "area": "Rework rates",
      "count": 1
    },
    {
      "area": "Roles",
      "count": 1
    },
    {
      "area": "Routes",
      "count": 1
    },
    {
      "area": "Scope",
      "count": 1
    },
    {
      "area": "Scrap rates",
      "count": 1
    },
    {
      "area": "Serial numbers",
      "count": 1
    },
    {
      "area": "Shipping",
      "count": 1
    },
    {
      "area": "Subcontractors",
      "count": 1
    },
    {
      "area": "Substitutes",
      "count": 1
    },
    {
      "area": "Supplier lots",
      "count": 1
    },
    {
      "area": "Supply",
      "count": 6
    },
    {
      "area": "Supply policy",
      "count": 4
    },
    {
      "area": "Vendor-held stock",
      "count": 1
    },
    {
      "area": "Work centre rates",
      "count": 1
    },
    {
      "area": "Working time",
      "count": 1
    }
  ],
  "statuses": [
    {
      "status": "Unverified",
      "count": 80
    }
  ],
  "modules": [
    {
      "module": "ml/bom_demo.py",
      "count": 38
    },
    {
      "module": "ml/order_to_sale_demo.py",
      "count": 13
    },
    {
      "module": "ml/production_demo.py",
      "count": 18
    },
    {
      "module": "ml/supply_demo.py",
      "count": 11
    }
  ],
  "allowed_statuses": [
    "Unverified",
    "Under review",
    "Approved",
    "Rejected",
    "Superseded"
  ]
}

// GET /api/thread/assumptions?area=Supply
export const ASSUMPTIONS_SUPPLY: AssumptionsRegister = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Project assumptions of the SYNTHETIC demonstration data (SS Manufacturing production digital thread): the rules and numbers the simulated BOM, production, supply and order-to-sale records were generated with. 'Unverified' = nobody has confirmed them yet; they are not the rules of any real company.",
  "not_ready": null,
  "filters": {
    "area": "Supply",
    "status": "",
    "q": ""
  },
  "recorded_at": "2026-10-31",
  "total": 80,
  "shown": 6,
  "assumptions": [
    {
      "assumption_id": "BOM-18",
      "area": "Supply",
      "statement": "Suppliers are fictional; each material group has one.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-19",
      "area": "Supply",
      "statement": "Existing items: lead time = the item master's, else the median of the item group; safety stock = the item master minimum; unit cost = the item master amount, else the stock ledger cost; order multiple and minimum order 50.",
      "source": "Item master",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-20",
      "area": "Supply",
      "statement": "New bought items: lead time 45 days motors, 30 couplings and bearings, 20 fastener kits, 15 nameplate and cartons; assumed prices, minimum orders and multiples; safety stock = half the nominal use during the lead time.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-21",
      "area": "Supply",
      "statement": "Nominal monthly use = average monthly net sales of the last 12 months of the products that use an item x its gross BOM quantity; synthetic stock of a new bought item = 0.3 - 3 months of it; about half have one open order of about one month's use.",
      "source": "Sales history",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-22",
      "area": "Supply",
      "statement": "Made items have no stock on the stock date (made to order, lot for lot); make lead times 3 days (subassembly) and 7 days (machined component).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-23",
      "area": "Supply",
      "statement": "The open supplier quantity of an existing item arrives one lead time after the stock date (the item master has no due date).",
      "source": "Item master",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    }
  ],
  "areas": [
    {
      "area": "Allocation",
      "count": 1
    },
    {
      "area": "Approved parts",
      "count": 1
    },
    {
      "area": "As-built allocation",
      "count": 1
    },
    {
      "area": "Capacity",
      "count": 1
    },
    {
      "area": "Configuration",
      "count": 1
    },
    {
      "area": "Cost calibration",
      "count": 1
    },
    {
      "area": "Data",
      "count": 2
    },
    {
      "area": "Delivery",
      "count": 1
    },
    {
      "area": "Deviations",
      "count": 1
    },
    {
      "area": "Engineering change",
      "count": 6
    },
    {
      "area": "Field feedback",
      "count": 1
    },
    {
      "area": "Incoming inspection",
      "count": 1
    },
    {
      "area": "Inspection limits",
      "count": 1
    },
    {
      "area": "Inspection sampling",
      "count": 1
    },
    {
      "area": "Instruments",
      "count": 1
    },
    {
      "area": "Insulation check",
      "count": 1
    },
    {
      "area": "Invoices",
      "count": 1
    },
    {
      "area": "Items and materials",
      "count": 6
    },
    {
      "area": "Maintenance",
      "count": 1
    },
    {
      "area": "Margin",
      "count": 1
    },
    {
      "area": "Motor serials",
      "count": 1
    },
    {
      "area": "Open non-conformances",
      "count": 1
    },
    {
      "area": "Operation times",
      "count": 1
    },
    {
      "area": "Ordering",
      "count": 1
    },
    {
      "area": "Outside processing",
      "count": 1
    },
    {
      "area": "Ownership",
      "count": 1
    },
    {
      "area": "Planning",
      "count": 5
    },
    {
      "area": "Prices",
      "count": 1
    },
    {
      "area": "Product structure",
      "count": 7
    },
    {
      "area": "Quantities and scrap",
      "count": 5
    },
    {
      "area": "Release gate",
      "count": 1
    },
    {
      "area": "Returns",
      "count": 1
    },
    {
      "area": "Rework rates",
      "count": 1
    },
    {
      "area": "Roles",
      "count": 1
    },
    {
      "area": "Routes",
      "count": 1
    },
    {
      "area": "Scope",
      "count": 1
    },
    {
      "area": "Scrap rates",
      "count": 1
    },
    {
      "area": "Serial numbers",
      "count": 1
    },
    {
      "area": "Shipping",
      "count": 1
    },
    {
      "area": "Subcontractors",
      "count": 1
    },
    {
      "area": "Substitutes",
      "count": 1
    },
    {
      "area": "Supplier lots",
      "count": 1
    },
    {
      "area": "Supply",
      "count": 6
    },
    {
      "area": "Supply policy",
      "count": 4
    },
    {
      "area": "Vendor-held stock",
      "count": 1
    },
    {
      "area": "Work centre rates",
      "count": 1
    },
    {
      "area": "Working time",
      "count": 1
    }
  ],
  "statuses": [
    {
      "status": "Unverified",
      "count": 80
    }
  ],
  "modules": [
    {
      "module": "ml/bom_demo.py",
      "count": 38
    },
    {
      "module": "ml/order_to_sale_demo.py",
      "count": 13
    },
    {
      "module": "ml/production_demo.py",
      "count": 18
    },
    {
      "module": "ml/supply_demo.py",
      "count": 11
    }
  ],
  "allowed_statuses": [
    "Unverified",
    "Under review",
    "Approved",
    "Rejected",
    "Superseded"
  ]
}

// GET /api/thread/assumptions?q=scrap
export const ASSUMPTIONS_SCRAP: AssumptionsRegister = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "note": "Project assumptions of the SYNTHETIC demonstration data (SS Manufacturing production digital thread): the rules and numbers the simulated BOM, production, supply and order-to-sale records were generated with. 'Unverified' = nobody has confirmed them yet; they are not the rules of any real company.",
  "not_ready": null,
  "filters": {
    "area": "",
    "status": "",
    "q": "scrap"
  },
  "recorded_at": "2026-10-31",
  "total": 80,
  "shown": 10,
  "assumptions": [
    {
      "assumption_id": "BOM-10",
      "area": "Items and materials",
      "statement": "One raw piece makes one machined piece (plus scrap); the same raw item can feed machined components of different families and sizes.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-13",
      "area": "Quantities and scrap",
      "statement": "Quantity per parent: 1 of each structural part, 2 bearings, 1 fastener kit per assembly and per mounting, 1 nameplate, 1 carton; packing tape 0.03 / 0.05 / 0.08, grease 0.01 / 0.02 / 0.03, test oil 0.02 / 0.03 / 0.05 stock units by size S / M / L.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-14",
      "area": "Quantities and scrap",
      "statement": "Scrap: machining scrap of raw stock 4 % rotor, 3 % casing and housing, 2 % shaft and cover plate; 1 % fastener kits and nameplate, 2 % carton, 5 % consumables, 0 % the rest. Gross quantity = quantity x (1 + scrap %).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-15",
      "area": "Quantities and scrap",
      "statement": "The engineering BOM has no scrap, raw stock, consumables or packaging; the manufacturing BOM has all of them.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-16",
      "area": "Quantities and scrap",
      "statement": "Substitutes are one for one (ratio 1) and are the next item of the same material pool.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "BOM-17",
      "area": "Quantities and scrap",
      "statement": "Every BOM is revision A from 2024-04-01 (the start of the loaded data). The trochoid pumps' finished-product BOMs get revision B from 2027-01-01 with 2 mounting fastener kits (an invented design change).",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/bom_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "OTS-06",
      "area": "Allocation",
      "statement": "Each real invoice line (document_type 'INVOICE', net quantity > 0) of an in-scope pump gets released serials first released first allocated, only serials released on or before the invoice date; held and scrapped pumps are never allocated; a serial is allocated once and never again (also not after a return). Units with no released serial left are recorded as stock from before the simulated records, with their quantity and no serial. Debit notes carry no goods and are left out.",
      "source": "project assumption",
      "approval_status": "Unverified",
      "module": "ml/order_to_sale_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-04",
      "area": "Scrap rates",
      "statement": "Machined parts: the MBOM's machining scrap split saw 15 %, turning 60 %, inspection 25 %; pump head assemble 0.3 %, leak test 0.5 %; pump run test 0.3 %, final inspection 0.2 %; about 8 % of orders 2 - 3.5 times worse.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-11",
      "area": "Serial numbers",
      "statement": "Every finished pump started at final assembly gets a serial 'SN-' + order number without 'PO-' + unit number (3 digits); a scrapped pump keeps its serial. Pump heads and machined parts are traced by lot, not by serial.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    },
    {
      "assumption_id": "PRD-18",
      "area": "Open non-conformances",
      "statement": "A scrap or concession NC found in the last 35 days before the stock date may still be open (about 60 %); rework NCs close the same day.",
      "source": "Project assumption",
      "approval_status": "Unverified",
      "module": "ml/production_demo.py",
      "recorded_at": "2026-10-31"
    }
  ],
  "areas": [
    {
      "area": "Allocation",
      "count": 1
    },
    {
      "area": "Approved parts",
      "count": 1
    },
    {
      "area": "As-built allocation",
      "count": 1
    },
    {
      "area": "Capacity",
      "count": 1
    },
    {
      "area": "Configuration",
      "count": 1
    },
    {
      "area": "Cost calibration",
      "count": 1
    },
    {
      "area": "Data",
      "count": 2
    },
    {
      "area": "Delivery",
      "count": 1
    },
    {
      "area": "Deviations",
      "count": 1
    },
    {
      "area": "Engineering change",
      "count": 6
    },
    {
      "area": "Field feedback",
      "count": 1
    },
    {
      "area": "Incoming inspection",
      "count": 1
    },
    {
      "area": "Inspection limits",
      "count": 1
    },
    {
      "area": "Inspection sampling",
      "count": 1
    },
    {
      "area": "Instruments",
      "count": 1
    },
    {
      "area": "Insulation check",
      "count": 1
    },
    {
      "area": "Invoices",
      "count": 1
    },
    {
      "area": "Items and materials",
      "count": 6
    },
    {
      "area": "Maintenance",
      "count": 1
    },
    {
      "area": "Margin",
      "count": 1
    },
    {
      "area": "Motor serials",
      "count": 1
    },
    {
      "area": "Open non-conformances",
      "count": 1
    },
    {
      "area": "Operation times",
      "count": 1
    },
    {
      "area": "Ordering",
      "count": 1
    },
    {
      "area": "Outside processing",
      "count": 1
    },
    {
      "area": "Ownership",
      "count": 1
    },
    {
      "area": "Planning",
      "count": 5
    },
    {
      "area": "Prices",
      "count": 1
    },
    {
      "area": "Product structure",
      "count": 7
    },
    {
      "area": "Quantities and scrap",
      "count": 5
    },
    {
      "area": "Release gate",
      "count": 1
    },
    {
      "area": "Returns",
      "count": 1
    },
    {
      "area": "Rework rates",
      "count": 1
    },
    {
      "area": "Roles",
      "count": 1
    },
    {
      "area": "Routes",
      "count": 1
    },
    {
      "area": "Scope",
      "count": 1
    },
    {
      "area": "Scrap rates",
      "count": 1
    },
    {
      "area": "Serial numbers",
      "count": 1
    },
    {
      "area": "Shipping",
      "count": 1
    },
    {
      "area": "Subcontractors",
      "count": 1
    },
    {
      "area": "Substitutes",
      "count": 1
    },
    {
      "area": "Supplier lots",
      "count": 1
    },
    {
      "area": "Supply",
      "count": 6
    },
    {
      "area": "Supply policy",
      "count": 4
    },
    {
      "area": "Vendor-held stock",
      "count": 1
    },
    {
      "area": "Work centre rates",
      "count": 1
    },
    {
      "area": "Working time",
      "count": 1
    }
  ],
  "statuses": [
    {
      "status": "Unverified",
      "count": 80
    }
  ],
  "modules": [
    {
      "module": "ml/bom_demo.py",
      "count": 38
    },
    {
      "module": "ml/order_to_sale_demo.py",
      "count": 13
    },
    {
      "module": "ml/production_demo.py",
      "count": 18
    },
    {
      "module": "ml/supply_demo.py",
      "count": 11
    }
  ],
  "allowed_statuses": [
    "Unverified",
    "Under review",
    "Approved",
    "Rejected",
    "Superseded"
  ]
}

// GET /api/thread/assumptions without the table
export const ASSUMPTIONS_NOT_READY: AssumptionsRegister = {
  "ready": false,
  "synthetic": true,
  "error": null,
  "note": "Project assumptions of the SYNTHETIC demonstration data (SS Manufacturing production digital thread): the rules and numbers the simulated BOM, production, supply and order-to-sale records were generated with. 'Unverified' = nobody has confirmed them yet; they are not the rules of any real company.",
  "not_ready": {
    "text": "The assumptions register has not been made yet. An admin makes it with: python ml/assumptions_register.py (after the BOM, production, supply and order-to-sale demos).",
    "command": "python ml/assumptions_register.py",
    "missing_tables": [
      "sim_assumptions"
    ]
  },
  "filters": {
    "area": "",
    "status": "",
    "q": ""
  },
  "recorded_at": null,
  "total": 0,
  "shown": 0,
  "assumptions": [],
  "areas": [],
  "statuses": [],
  "modules": [],
  "allowed_statuses": [
    "Unverified",
    "Under review",
    "Approved",
    "Rejected",
    "Superseded"
  ]
}
