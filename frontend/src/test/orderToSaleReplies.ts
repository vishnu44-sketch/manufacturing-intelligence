// 16-Dec: replies of the Order to sale API in their REAL shape - made by portal/order_to_sale.py from the small
// fixture of portal/tests/test_order_to_sale_api.py (the generator's own output on fake inputs: 7 pump order lines of
// 4 synthetic customers, 5 invoice lines, 4 credit notes, 2 maintenance work orders, 6 work-centre months, one over
// capacity). Used by OrderToSalePage.test.tsx. The variables are typed on export, so a missing key fails tsc.
import type { OtsCapacity, OtsMaintenance, OtsOrderView, OtsOrders, OtsOverview } from '../orderToSaleTypes'

export const SIM_NOTE = "Simulated order-to-sale records (demo): configurations, capacity plan, allocation of pumps (serials) to invoices, packing, shipments and deliveries, returns handling, maintenance work orders and costs were generated for the trochoid pumps that have simulated serials. They are not real records of any company; every sim_ row has synthetic = 'Y'."
export const REAL_NOTE = "Real data (read, never changed): the sales order lines (order date, PROMISED date, quantity, price, customer), the invoice lines and credit notes (date, quantity, value before GST and freight) and the customers. The simulated rows only point at them by key."
export const CAL_NOTE = "Cost is SIMULATED, then CALIBRATED: per pump the simulated cost is scaled so that it is 70 % of the pump's average real selling price (a project assumption, OTS-13). The calibrated margin is therefore about 30 % on every pump by construction - it is not a business number. The uncalibrated simulated cost and margin are shown beside it."

// GET /api/order-to-sale
const overviewReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "roles": [
    {
      "role_code": "FINANCE",
      "role_name": "Finance",
      "owns": "Customer invoices and credit notes, costs and margins, supplier invoice payment",
      "owned_tables": ["fact_invoice_lines", "sim_order_margins", "sim_cost_calibration"],
      "maps_from_role_texts": [],
      "hands_over_at": [],
      "takes_over_at": [12]
    },
    {
      "role_code": "LOGISTICS",
      "role_name": "Logistics",
      "owns": "Carriers, shipments, packing lists on the truck, proof of delivery",
      "owned_tables": ["sim_shipments"],
      "maps_from_role_texts": [],
      "hands_over_at": [12],
      "takes_over_at": [11]
    },
    {
      "role_code": "MAINTENANCE",
      "role_name": "Maintenance",
      "owns": "Machines, their faults and the maintenance work orders that bring them back",
      "owned_tables": ["sim_machines", "sim_machine_events", "sim_production_runs", "sim_maintenance_work_orders"],
      "maps_from_role_texts": [],
      "hands_over_at": [],
      "takes_over_at": [14]
    },
    {
      "role_code": "MFGENG",
      "role_name": "Manufacturing engineering",
      "owns": "The production BOM (MBOM), routes, work instructions, allowed substitutes and substitute deviations",
      "owned_tables": ["sim_mbom_lines", "sim_mbom_substitutes", "sim_ebom_mbom_map", "sim_routings", "sim_routing_operations", "sim_deviations"],
      "maps_from_role_texts": ["'Manufacturing engineer (synthetic)' (sim_bom_headers.approved_by (MBOM))", "'Production engineer (synthetic role)' (sim_deviations.approved_by (Substitute))"],
      "hands_over_at": [3],
      "takes_over_at": [2]
    },
    {
      "role_code": "PLANNING",
      "role_name": "Planning",
      "owns": "Material and capacity plan, frozen order requirements, release of production orders",
      "owned_tables": ["sim_order_requirements", "sim_capacity_plan", "sim_production_orders", "sim_item_planning", "ml_reorder_plan"],
      "maps_from_role_texts": [],
      "hands_over_at": [4],
      "takes_over_at": [3]
    },
    {
      "role_code": "PROCUREMENT",
      "role_name": "Procurement",
      "owns": "Purchase orders, approved supplier parts, outside-processing orders at subcontractors, supplier invoices",
      "owned_tables": ["sim_purchase_orders", "sim_purchase_order_lines", "sim_supplier_parts", "sim_suppliers", "sim_subcontractors", "sim_outside_process_orders", "sim_supplier_invoices"],
      "maps_from_role_texts": [],
      "hands_over_at": [5],
      "takes_over_at": [4]
    },
    {
      "role_code": "PRODENG",
      "role_name": "Product engineering",
      "owns": "The design (EBOM), engineering changes and engineering change requests from field feedback",
      "owned_tables": ["sim_bom_headers", "sim_ebom_lines", "sim_engineering_changes", "sim_field_feedback"],
      "maps_from_role_texts": ["'Design engineer (synthetic)' (sim_bom_headers.approved_by (EBOM))", "'Engineering manager (synthetic)' (sim_engineering_changes.approved_by)"],
      "hands_over_at": [2],
      "takes_over_at": [1]
    },
    {
      "role_code": "PRODUCTION",
      "role_name": "Production",
      "owns": "Fabrication and assembly operations, the as-built record of each pump, the production receipt",
      "owned_tables": ["sim_operation_logs", "sim_serials", "sim_as_built_lines"],
      "maps_from_role_texts": ["'OPR-' (sim_operation_logs.operator_code 'OPR-..' (operators))"],
      "hands_over_at": [7, 14],
      "takes_over_at": [6]
    },
    {
      "role_code": "QUALITY",
      "role_name": "Quality",
      "owns": "Incoming inspection, inspection plans and results, non-conformances, concessions, instruments, the release gate of each pump, the quality review of claims",
      "owned_tables": ["sim_incoming_inspections", "sim_inspection_plans", "sim_inspection_results", "sim_nonconformances", "sim_instruments", "sim_instrument_calibrations"],
      "maps_from_role_texts": ["'Quality manager (synthetic role)' (sim_deviations.approved_by (Concession))", "'Incoming quality inspector' (sim_incoming_inspections.inspector_role)", "'Subcontractor receiving check (for SS Manufacturing)' (sim_incoming_inspections.inspector_role (done by the subcontractor for our Quality))", "'QC-' (sim_operation_logs.operator_code 'QC-..' (inspectors))"],
      "hands_over_at": [8],
      "takes_over_at": [5, 7, 13]
    },
    {
      "role_code": "SALES",
      "role_name": "Sales / customer team",
      "owns": "Customer orders, promised dates, the order's configuration request, customer contact on delivery and claims",
      "owned_tables": ["fact_sales_order_lines", "sim_order_configurations"],
      "maps_from_role_texts": [],
      "hands_over_at": [1, 10],
      "takes_over_at": [9]
    },
    {
      "role_code": "SERVICE",
      "role_name": "Service",
      "owns": "Returns and warranty claims from customers, the link of a claim to its serial",
      "owned_tables": ["sim_returns_warranty"],
      "maps_from_role_texts": [],
      "hands_over_at": [13],
      "takes_over_at": []
    },
    {
      "role_code": "WAREHOUSE",
      "role_name": "Warehouse",
      "owns": "Goods receipts, material lots, issues to production, finished stock, picking (allocation) and packing",
      "owned_tables": ["sim_goods_receipts", "sim_material_lots", "sim_material_issues", "sim_vendor_stock_moves", "sim_production_receipts", "sim_serial_allocations"],
      "maps_from_role_texts": [],
      "hands_over_at": [6, 9, 11],
      "takes_over_at": [8, 10]
    }
  ],
  "chain": [
    {
      "step_no": 1,
      "step_name": "Customer order -> configuration",
      "from_role": "Sales / customer team",
      "from_role_code": "SALES",
      "to_role": "Product engineering",
      "to_role_code": "PRODENG",
      "next_role": "Manufacturing engineering",
      "next_role_code": "MFGENG",
      "trigger_event": "A customer order line for a pump is booked (real sales order line).",
      "input_records": ["fact_sales_order_lines", "dim_products", "sim_product_variants"],
      "output_records": ["sim_order_configurations"],
      "gate": "The pump is a known variant (series, frame, kW, voltage) and an APPROVED production BOM revision is effective on the order date.",
      "gate_check": "sim_order_configurations.gate_status = 'Passed' exactly when bom_revision names an MBOM with approval_status 'Approved' and effective_from <= order_date <= effective_to (rule 2).",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: order line, order date, promised date, quantity, price, customer. Missing: order acknowledgement, configuration options (voltage only inside the description), credit check.",
      "live": {
        "label": "Configuration gate",
        "counts": {
          "so_lines": 7,
          "passed": 6,
          "blocked": 1,
          "inconsistent": 0
        },
        "ok": true,
        "detail": "6 of 7 pump order lines passed (an approved MBOM is effective on the order date); 0 lines disagree with their revision."
      }
    },
    {
      "step_no": 2,
      "step_name": "Configuration -> released EBOM / MBOM",
      "from_role": "Product engineering",
      "from_role_code": "PRODENG",
      "to_role": "Manufacturing engineering",
      "to_role_code": "MFGENG",
      "next_role": "Planning",
      "next_role_code": "PLANNING",
      "trigger_event": "The configured variant needs its design and production structure.",
      "input_records": ["sim_bom_headers", "sim_ebom_lines", "sim_engineering_changes"],
      "output_records": ["sim_bom_headers", "sim_mbom_lines", "sim_ebom_mbom_map"],
      "gate": "EBOM and MBOM revisions are approved before they are effective; a proposed revision is never used.",
      "gate_check": "sim_bom_headers.approval_status = 'Approved', approved_by a named role, approved_at <= effective_from; sim_production_orders.bom_id is such a revision (production demo rule 5 / 7).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - there is no BOM, drawing or change record in the data.",
      "live": {
        "label": "Approved BOM revisions",
        "counts": {
          "ebom_approved": 4,
          "mbom_approved": 4,
          "mbom_proposed": 1,
          "configs_on_unapproved": 0
        },
        "ok": true,
        "detail": "0 order lines use a revision that is not approved; proposed revisions are never used."
      }
    },
    {
      "step_no": 3,
      "step_name": "Released MBOM -> material & capacity plan",
      "from_role": "Manufacturing engineering",
      "from_role_code": "MFGENG",
      "to_role": "Planning",
      "to_role_code": "PLANNING",
      "next_role": "Procurement",
      "next_role_code": "PROCUREMENT",
      "trigger_event": "A released production BOM and route exist for the item.",
      "input_records": ["sim_mbom_lines", "sim_routings", "sim_routing_operations", "sim_work_centres", "sim_item_planning"],
      "output_records": ["sim_order_requirements", "sim_capacity_plan"],
      "gate": "Requirements are frozen from the MBOM at order release; planned load per work centre and month fits the available hours.",
      "gate_check": "sim_order_requirements = the MBOM lines (production demo rule 7); sim_capacity_plan.over_capacity = 'N' (planned_load_hours <= available_hours) (rule 3).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: demand history (invoices) and the stock ledger. Missing: MRP run, capacity data, shift calendar.",
      "live": {
        "label": "Capacity plan",
        "counts": {
          "work_centre_months": 6,
          "over_capacity": 1,
          "highest_utilisation_pct": 216.67
        },
        "ok": false,
        "detail": "1 of 6 work-centre months over capacity; highest TEST-RUN 2024-05 216.7 %."
      }
    },
    {
      "step_no": 4,
      "step_name": "Plan -> purchase / outside-processing / work orders",
      "from_role": "Planning",
      "from_role_code": "PLANNING",
      "to_role": "Procurement",
      "to_role_code": "PROCUREMENT",
      "next_role": "Warehouse",
      "next_role_code": "WAREHOUSE",
      "trigger_event": "Requirements exceed free stock; a production order is released.",
      "input_records": ["sim_order_requirements", "sim_item_planning", "sim_supplier_parts"],
      "output_records": ["sim_purchase_orders", "sim_purchase_order_lines", "sim_outside_process_orders", "sim_production_orders"],
      "gate": "Only approved supplier parts are ordered; a work order uses the approved BOM and route of its order date.",
      "gate_check": "sim_supplier_parts.approved_at <= sim_purchase_order_lines.order_date (supply demo rule 9); sim_production_orders.bom_id / routing_id effective on order_date (production demo rule 5).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no purchase orders, subcontract orders or work orders exist.",
      "live": {
        "label": "Orders released",
        "counts": {
          "production_orders": 4,
          "orders_on_unapproved_bom": 0,
          "purchase_order_lines": 1,
          "outside_process_orders": 1
        },
        "ok": true,
        "detail": "0 production orders use a BOM revision that is not approved."
      }
    },
    {
      "step_no": 5,
      "step_name": "Receipts & inspections",
      "from_role": "Procurement",
      "from_role_code": "PROCUREMENT",
      "to_role": "Quality",
      "to_role_code": "QUALITY",
      "next_role": "Warehouse",
      "next_role_code": "WAREHOUSE",
      "trigger_event": "A supplier or subcontractor delivers.",
      "input_records": ["sim_purchase_order_lines", "sim_outside_process_orders"],
      "output_records": ["sim_goods_receipts", "sim_incoming_inspections", "sim_material_lots", "sim_vendor_stock_moves"],
      "gate": "Only the accepted quantity becomes a lot; rejected pieces go back to the supplier.",
      "gate_check": "sim_goods_receipts.accepted_qty = sim_material_lots.received_qty; rejected_qty has an RTV move (supply demo rules 2 and 8).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: receipts only as totals in fact_stock_ledger. Missing: lots, inspection, supplier, PO link.",
      "live": {
        "label": "Receipts and inspections",
        "counts": {
          "inspections": 1,
          "result_accepted": 1,
          "rejected_qty": 0.0,
          "receipts_making_lots": 1,
          "lot_qty_differs": 0
        },
        "ok": true,
        "detail": "0 receipts made a lot of another quantity than the accepted one."
      }
    },
    {
      "step_no": 6,
      "step_name": "Fabrication & assembly",
      "from_role": "Warehouse",
      "from_role_code": "WAREHOUSE",
      "to_role": "Production",
      "to_role_code": "PRODUCTION",
      "next_role": "Production",
      "next_role_code": "PRODUCTION",
      "trigger_event": "Material is issued to a released production order.",
      "input_records": ["sim_material_lots", "sim_order_requirements", "sim_production_orders"],
      "output_records": ["sim_material_issues", "sim_operation_logs", "sim_inspection_results", "sim_nonconformances", "sim_production_receipts"],
      "gate": "Issues only from received lots on a requirement line; each operation's input = the good output before it; every NC has a disposition.",
      "gate_check": "Production demo rules 1 - 4 and 7 (material balance, lot balance, operation times, requirement lines).",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: MR issues and SI receipts per day as stock ledger totals (anchors: one order per real SI line). Missing: order link between issue and receipt, operations, times, scrap.",
      "live": {
        "label": "Fabrication and assembly",
        "counts": {
          "orders_closed": 4,
          "open_ncs": null,
          "closed_ncs": 1,
          "issues_from_unknown_lots": 0
        },
        "ok": true,
        "detail": "0 material issues name a lot that was never received."
      }
    },
    {
      "step_no": 7,
      "step_name": "As-built",
      "from_role": "Production",
      "from_role_code": "PRODUCTION",
      "to_role": "Quality",
      "to_role_code": "QUALITY",
      "next_role": "Quality",
      "next_role_code": "QUALITY",
      "trigger_event": "A pump is assembled at final assembly.",
      "input_records": ["sim_material_issues", "sim_production_orders"],
      "output_records": ["sim_serials", "sim_as_built_lines", "sim_deviations"],
      "gate": "Each pump has every requirement line it reached; substitutes and concessions are approved.",
      "gate_check": "Production demo rules 8 - 9 (one serial per pump, as-built = issued, approved deviations).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no serial numbers or as-built records.",
      "live": {
        "label": "As-built",
        "counts": {
          "serials_with_as_built": 4,
          "as_built_lines": 8,
          "deviations_approved": null,
          "deviations_pending": null,
          "pending_on_released_pumps": 0
        },
        "ok": true,
        "detail": "0 released pumps carry a deviation that is not approved."
      }
    },
    {
      "step_no": 8,
      "step_name": "Final test & release",
      "from_role": "Quality",
      "from_role_code": "QUALITY",
      "to_role": "Warehouse",
      "to_role_code": "WAREHOUSE",
      "next_role": "Warehouse",
      "next_role_code": "WAREHOUSE",
      "trigger_event": "Run test, insulation check and final inspection of a pump are done.",
      "input_records": ["sim_inspection_results", "sim_nonconformances", "sim_serials"],
      "output_records": ["sim_serials"],
      "gate": "A pump is 'Released' only with a final Pass of every check, a passed pump head lot and no open NC of its order; otherwise 'Held'.",
      "gate_check": "sim_serials.status / released_at / release_note (production demo rule 10).",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no test or release records.",
      "live": {
        "label": "Release gate",
        "counts": {
          "released": 6,
          "held": 1,
          "scrapped": 1,
          "released_with_a_failed_check": 0
        },
        "ok": true,
        "detail": "0 released pumps have a check that did not pass."
      }
    },
    {
      "step_no": 9,
      "step_name": "Finished stock",
      "from_role": "Warehouse",
      "from_role_code": "WAREHOUSE",
      "to_role": "Sales / customer team",
      "to_role_code": "SALES",
      "next_role": "Warehouse",
      "next_role_code": "WAREHOUSE",
      "trigger_event": "A released pump is received into the finished-goods warehouse.",
      "input_records": ["sim_production_receipts", "sim_serials"],
      "output_records": ["sim_serials"],
      "gate": "Only 'Released' serials are stock that can be sold; held and scrapped pumps never are.",
      "gate_check": "sim_serials.status = 'Released', location_code = the receipt warehouse; receipts = the real SI lines (production demo rule 6).",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: SI receipt quantity and date per finished product. Missing: serial or lot of the finished stock.",
      "live": {
        "label": "Finished stock",
        "counts": {
          "released": 6,
          "allocated_serials": 6,
          "released_in_stock": 0,
          "allocated_not_released": 0
        },
        "ok": true,
        "detail": "0 allocated serials are not Released (held and scrapped pumps are never sold)."
      }
    },
    {
      "step_no": 10,
      "step_name": "Allocation & packing",
      "from_role": "Sales / customer team",
      "from_role_code": "SALES",
      "to_role": "Warehouse",
      "to_role_code": "WAREHOUSE",
      "next_role": "Logistics",
      "next_role_code": "LOGISTICS",
      "trigger_event": "An invoice line of a pump is raised against the sales order (real invoice line).",
      "input_records": ["fact_invoice_lines", "fact_sales_order_lines", "sim_serials"],
      "output_records": ["sim_serial_allocations", "sim_shipments"],
      "gate": "Released serials only, released on or before the invoice date, first released first allocated, never one serial twice; units without a released serial are recorded as stock from before the simulated records.",
      "gate_check": "Rule 4: serial status 'Released', released_at <= allocated_at and its date <= invoice_date; serial unique; invoiced net qty = serial units + no-serial units per invoice line.",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: invoice line, quantity, date, SO link. Missing: which unit (serial / lot) was shipped, packing list.",
      "live": {
        "label": "Allocation",
        "counts": {
          "serial_units": 6,
          "no_serial_units": 3.0,
          "allocated_not_released": 0,
          "released_after_invoice_or_packing": 0,
          "allocated_twice": 0
        },
        "ok": true,
        "detail": "Released serials only, released by the invoice date, never twice: 0 not released, 0 released too late, 0 allocated twice."
      }
    },
    {
      "step_no": 11,
      "step_name": "Shipment & delivery",
      "from_role": "Warehouse",
      "from_role_code": "WAREHOUSE",
      "to_role": "Logistics",
      "to_role_code": "LOGISTICS",
      "next_role": "Finance",
      "next_role_code": "FINANCE",
      "trigger_event": "The packed invoice is handed to a carrier.",
      "input_records": ["sim_serial_allocations", "fact_sales_order_lines"],
      "output_records": ["sim_shipments"],
      "gate": "Only allocated units ship; shipped on the invoice day or up to 2 days after it; delivered after shipped, with a proof of delivery.",
      "gate_check": "Rule 5: shipment units = the invoice's allocations; invoice_date <= shipped_at <= invoice_date + 2 days; delivered_at > shipped_at and a POD document; on_time = delivered by the promised date.",
      "data_basis": "Simulated",
      "real_data_gap": "Real: only the PROMISED date on the order and the invoice date. Missing: dispatch date, carrier, actual delivery date, proof of delivery.",
      "live": {
        "label": "Shipment and delivery",
        "counts": {
          "shipments": 5,
          "delivered": 4,
          "in_transit": 1,
          "on_time": 2,
          "late": 2,
          "on_time_pct": 50.0,
          "shipments_breaking_a_rule": 0
        },
        "ok": true,
        "detail": "50.0 % delivered by the real promised date (simulated delivery); 0 shipments break the shipping rules."
      }
    },
    {
      "step_no": 12,
      "step_name": "Customer invoice",
      "from_role": "Logistics",
      "from_role_code": "LOGISTICS",
      "to_role": "Finance",
      "to_role_code": "FINANCE",
      "next_role": "Service",
      "next_role_code": "SERVICE",
      "trigger_event": "The goods leave with their tax invoice (real invoice).",
      "input_records": ["fact_invoice_lines", "sim_shipments", "sim_serial_allocations", "sim_production_orders"],
      "output_records": ["sim_cost_calibration", "sim_order_margins"],
      "gate": "Every invoice line belongs to one sales order line; margin = real revenue - calibrated cost of the shipped serials (simulated cost scaled to 70 % of the real price, OTS-13).",
      "gate_check": "Each invoice line links to one SO line by so_number + so_date + product; rule 9: margin_inr = covered_revenue_inr - calibrated_cost_inr (simulated cost of the allocated serials x the pump's factor of sim_cost_calibration).",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: invoice value before GST and freight, credit notes. Missing: actual product cost (cost is simulated).",
      "live": {
        "label": "Customer invoice and margin",
        "counts": {
          "invoice_lines": 5,
          "linked_to_so_line": 5,
          "so_lines_over_invoiced": 0,
          "margin_rows_not_adding_up": 0
        },
        "ok": true,
        "detail": "5 of 5 real invoice lines link to one SO line; 0 SO lines invoiced above the ordered quantity; 0 margin rows do not add up."
      }
    },
    {
      "step_no": 13,
      "step_name": "Returns / warranty feedback",
      "from_role": "Service",
      "from_role_code": "SERVICE",
      "to_role": "Quality",
      "to_role_code": "QUALITY",
      "next_role": "Product engineering",
      "next_role_code": "PRODENG",
      "trigger_event": "A credit note is issued against an invoice of a pump (real credit note).",
      "input_records": ["fact_invoice_lines", "sim_serial_allocations", "sim_as_built_lines"],
      "output_records": ["sim_returns_warranty", "sim_field_feedback"],
      "gate": "Credited units <= the units shipped to that customer on the original invoice; a quality claim gets a quality review, a repeated suspect item an engineering change request.",
      "gate_check": "Rule 6: returned qty per original invoice and product <= allocated qty, a serial returned once, same customer; rule 7: every quality claim with a serial has field feedback.",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: credit note number, date, quantity, value, original invoice and a reason text that cannot tell a price correction from a physical return. Missing: return receipt, serial, failure description.",
      "live": {
        "label": "Returns and warranty",
        "counts": {
          "credit_note_lines": 4,
          "units": 4.0,
          "linked_to_serial": 4,
          "quality_claims": 2,
          "field_feedback": 2,
          "returned_above_shipped": 0
        },
        "ok": true,
        "detail": "0 original invoices have more units credited than shipped; 2 quality claims, 2 field feedback rows (none is invented)."
      }
    },
    {
      "step_no": 14,
      "step_name": "Support loop: machine fault -> maintenance work order",
      "from_role": "Production",
      "from_role_code": "PRODUCTION",
      "to_role": "Maintenance",
      "to_role_code": "MAINTENANCE",
      "next_role": "Production",
      "next_role_code": "PRODUCTION",
      "trigger_event": "A machine raises a fault (simulated Machine Health event).",
      "input_records": ["sim_machine_events", "sim_machines", "sim_production_runs", "sim_operation_logs"],
      "output_records": ["sim_maintenance_work_orders"],
      "gate": "The machine goes back to production only after the corrective action is done and recorded.",
      "gate_check": "Rule 8: finished_at > started_at, downtime = the minutes between; the production operations of the 7 days after are linked.",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no maintenance records.",
      "live": {
        "label": "Maintenance work orders",
        "counts": {
          "work_orders": 2,
          "on_production_machines": 1,
          "downtime_min": 100,
          "spare_parts_cost_inr": 4850.0,
          "affected_operations": 1,
          "finished_before_started": 0
        },
        "ok": true,
        "detail": "2 work orders; 0 finish before they start."
      }
    }
  ],
  "kpis": {
    "orders": {
      "so_lines": 7,
      "sales_orders": 6,
      "by_status": {
        "Canceled": 2,
        "Closed": 4,
        "Open": 1
      },
      "pumps": 2,
      "customers": 4,
      "first_order_date": "2024-03-25",
      "last_order_date": "2026-10-20",
      "gate_passed": 6,
      "gate_blocked": 1
    },
    "invoicing": {
      "invoice_lines": 5,
      "invoices": 5,
      "units": 9.0,
      "serial_units": 6,
      "no_serial_units": 3.0,
      "serial_share_pct": 66.67,
      "lines_with_no_serial_units": 3
    },
    "delivery": {
      "shipments": 5,
      "delivered": 4,
      "in_transit": 1,
      "on_time": 2,
      "late": 2,
      "on_time_pct": 50.0,
      "invoiced_by_promised_pct": 80.0,
      "avg_days_late": 7.0
    },
    "money": {
      "revenue_inr": 198000.0,
      "covered_revenue_inr": 126000.0,
      "simulated_cost_inr": 90000.0,
      "calibrated_cost_inr": 88199.99,
      "margin_inr": 37800.01,
      "margin_pct": 30.0,
      "simulated_margin_inr": 36000.0,
      "simulated_margin_pct": 28.57,
      "cost_coverage_pct": 63.64,
      "credit_notes_inr": -32700.0
    },
    "returns": {
      "credit_note_lines": 4,
      "units": 4.0,
      "linked_to_serial": 4,
      "by_kind": {
        "Commercial return": 1.0,
        "Unclassified": 1.0,
        "Warranty / quality claim": 2.0
      },
      "quality_claims": 2,
      "field_feedback": 2
    },
    "maintenance": {
      "work_orders": 2,
      "on_production_machines": 1,
      "downtime_min": 100,
      "spare_parts_cost_inr": 4850.0,
      "affected_operations": 1
    },
    "capacity": {
      "work_centre_months": 6,
      "over_capacity": 1,
      "highest": {
        "work_centre_code": "TEST-RUN",
        "month": "2024-05",
        "utilisation_pct": 216.67,
        "actual_utilisation_pct": 540.74
      }
    }
  },
  "calibration": {
    "target_share": 0.7,
    "pumps": 2,
    "with_factor": 2,
    "min": {
      "product_code": "FG01241",
      "factor": 0.933333
    },
    "median": 0.966666,
    "max": {
      "product_code": "FG00849",
      "factor": 1.0
    },
    "below_one": 1,
    "above_one": 0,
    "flag_limits": [0.2, 5.0],
    "low_flag": [],
    "high_flag": [],
    "note": "Cost is SIMULATED, then CALIBRATED: per pump the simulated cost is scaled so that it is 70 % of the pump's average real selling price (a project assumption, OTS-13). The calibrated margin is therefore about 30 % on every pump by construction - it is not a business number. The uncalibrated simulated cost and margin are shown beside it.",
    "by_pump": [
      {
        "product_code": "FG00849",
        "invoiced_units": 5.0,
        "avg_real_price_inr": 30000.0,
        "costed_units": 3,
        "costed_avg_price_inr": 30000.0,
        "simulated_cost_per_unit_inr": 21000.0,
        "target_share": 0.7,
        "calibration_factor": 1.0,
        "calibrated_cost_per_unit_inr": 21000.0,
        "note": "Calibrated: 70% of the real price 30,000.00 INR of 3 costed units / simulated 21,000.00 INR per pump = factor 1"
      },
      {
        "product_code": "FG01241",
        "invoiced_units": 4.0,
        "avg_real_price_inr": 12000.0,
        "costed_units": 3,
        "costed_avg_price_inr": 12000.0,
        "simulated_cost_per_unit_inr": 9000.0,
        "target_share": 0.7,
        "calibration_factor": 0.933333,
        "calibrated_cost_per_unit_inr": 8400.0,
        "note": "Calibrated: 70% of the real price 12,000.00 INR of 3 costed units / simulated 9,000.00 INR per pump = factor 0.933333"
      }
    ]
  },
  "real_data": {
    "real": true,
    "sale_lines": 5,
    "linked_to_so_line": 5,
    "so_lines_over_invoiced": 0,
    "credit_note_lines": 4,
    "credit_notes_with_original": 4,
    "invoiced_by_promised_pct": 80.0
  },
  "real_data_gaps": [
    {
      "step_no": 1,
      "step_name": "Customer order -> configuration",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: order line, order date, promised date, quantity, price, customer. Missing: order acknowledgement, configuration options (voltage only inside the description), credit check."
    },
    {
      "step_no": 2,
      "step_name": "Configuration -> released EBOM / MBOM",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - there is no BOM, drawing or change record in the data."
    },
    {
      "step_no": 3,
      "step_name": "Released MBOM -> material & capacity plan",
      "data_basis": "Simulated",
      "real_data_gap": "Real: demand history (invoices) and the stock ledger. Missing: MRP run, capacity data, shift calendar."
    },
    {
      "step_no": 4,
      "step_name": "Plan -> purchase / outside-processing / work orders",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no purchase orders, subcontract orders or work orders exist."
    },
    {
      "step_no": 5,
      "step_name": "Receipts & inspections",
      "data_basis": "Simulated",
      "real_data_gap": "Real: receipts only as totals in fact_stock_ledger. Missing: lots, inspection, supplier, PO link."
    },
    {
      "step_no": 6,
      "step_name": "Fabrication & assembly",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: MR issues and SI receipts per day as stock ledger totals (anchors: one order per real SI line). Missing: order link between issue and receipt, operations, times, scrap."
    },
    {
      "step_no": 7,
      "step_name": "As-built",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no serial numbers or as-built records."
    },
    {
      "step_no": 8,
      "step_name": "Final test & release",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no test or release records."
    },
    {
      "step_no": 9,
      "step_name": "Finished stock",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: SI receipt quantity and date per finished product. Missing: serial or lot of the finished stock."
    },
    {
      "step_no": 10,
      "step_name": "Allocation & packing",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: invoice line, quantity, date, SO link. Missing: which unit (serial / lot) was shipped, packing list."
    },
    {
      "step_no": 11,
      "step_name": "Shipment & delivery",
      "data_basis": "Simulated",
      "real_data_gap": "Real: only the PROMISED date on the order and the invoice date. Missing: dispatch date, carrier, actual delivery date, proof of delivery."
    },
    {
      "step_no": 12,
      "step_name": "Customer invoice",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: invoice value before GST and freight, credit notes. Missing: actual product cost (cost is simulated)."
    },
    {
      "step_no": 13,
      "step_name": "Returns / warranty feedback",
      "data_basis": "Real + simulated",
      "real_data_gap": "Real: credit note number, date, quantity, value, original invoice and a reason text that cannot tell a price correction from a physical return. Missing: return receipt, serial, failure description."
    },
    {
      "step_no": 14,
      "step_name": "Support loop: machine fault -> maintenance work order",
      "data_basis": "Simulated",
      "real_data_gap": "Real: none - no maintenance records."
    }
  ],
  "notes": [
    {
      "kind": "real",
      "text": "Real data (read, never changed): the sales order lines (order date, PROMISED date, quantity, price, customer), the invoice lines and credit notes (date, quantity, value before GST and freight) and the customers. The simulated rows only point at them by key."
    },
    {
      "kind": "simulated",
      "text": "Simulated order-to-sale records (demo): configurations, capacity plan, allocation of pumps (serials) to invoices, packing, shipments and deliveries, returns handling, maintenance work orders and costs were generated for the trochoid pumps that have simulated serials. They are not real records of any company; every sim_ row has synthetic = 'Y'."
    },
    {
      "kind": "calibrated",
      "text": "Cost is SIMULATED, then CALIBRATED: per pump the simulated cost is scaled so that it is 70 % of the pump's average real selling price (a project assumption, OTS-13). The calibrated margin is therefore about 30 % on every pump by construction - it is not a business number. The uncalibrated simulated cost and margin are shown beside it."
    },
    {
      "kind": "gap",
      "text": "The real data has no configuration check, capacity plan, serial numbers, packing list, dispatch or delivery date, carrier, proof of delivery, product cost, return receipt or failure description. Those records are simulated; a credit note's reason never names a quality problem, so no warranty or quality claim is invented."
    },
    {
      "kind": "delivery",
      "text": "On time compares a SIMULATED delivery date with the REAL promised date. The REAL invoice date is on or before the promised date on 80.0 % of the shipments (a real figure)."
    }
  ],
  "assumptions": [
    {
      "id": "OTS-01",
      "area": "Data",
      "statement": "The real data has sales order lines, invoice lines and credit notes only. Configuration checks, allocations, packing, shipments, deliveries, returns handling, field feedback, maintenance work orders and the capacity plan are generated."
    },
    {
      "id": "OTS-02",
      "area": "Scope",
      "statement": "In scope are the finished products that have simulated serials (the 77 trochoid pumps of the production demo); every real sales order line, invoice line and credit note line of those products is used, nothing else."
    },
    {
      "id": "OTS-03",
      "area": "Roles",
      "statement": "The project has no departments, only staff users: the 12 roles are labels the records use; the role texts of the other generators map to them (ROLE_TEXT_MAP)."
    },
    {
      "id": "OTS-04",
      "area": "Configuration",
      "statement": "A pump's configuration is its catalogue variant (series, frame, suffix, kW, size from sim_product_variants; voltage and frequency from the description). The gate passes when an approved MBOM revision is effective on the real order date."
    },
    {
      "id": "OTS-05",
      "area": "Capacity",
      "statement": "Available hours = the work centre's hours per day x the working days Monday - Saturday of the month (no holiday calendar). Planned load = planned setup + run minutes of the operation logs, counted in the month their setup starts."
    },
    {
      "id": "OTS-06",
      "area": "Allocation",
      "statement": "Each real invoice line (document_type 'INVOICE', net quantity > 0) of an in-scope pump gets released serials first released first allocated, only serials released on or before the invoice date; held and scrapped pumps are never allocated; a serial is allocated once and never again (also not after a return). Units with no released serial left are recorded as stock from before the simulated records, with their quantity and no serial. Debit notes carry no goods and are left out."
    },
    {
      "id": "OTS-07",
      "area": "Shipping",
      "statement": "One shipment per invoice with in-scope lines. Packed on the invoice day (from 09:00, never before the last allocated pump was released); shipped on the invoice day (60 %), 1 day (30 %) or 2 days (10 %) after it - a GST tax invoice is issued at or before the goods leave - but never after the stock date. Domestic road transit 1 - 5 days; an export is delivered when handed to the forwarder at the Indian port (FOB), 2 - 5 days after shipping. Sunday deliveries move to Monday. Carriers are fictional."
    },
    {
      "id": "OTS-08",
      "area": "Delivery",
      "statement": "A shipment not delivered by the end of the stock date is 'In transit' (no delivery time, no proof of delivery, no on-time result yet). On time = delivered on or before the earliest promised date of the invoice's sales order lines."
    },
    {
      "id": "OTS-09",
      "area": "Returns",
      "statement": "A real credit note line of an in-scope pump takes back the serials allocated to the same product on its original invoice, first shipped first returned, never one serial twice; units beyond them have no serial. Kind: a reason with a quality word = 'Warranty / quality claim'; a commercial reason ('return', 'rate difference', ...) credited at >= 90 % of the original unit price = 'Commercial return'; anything else 'Unclassified'. The real reason text 'Rate difference / return' cannot tell a price correction from a physical return."
    },
    {
      "id": "OTS-10",
      "area": "Field feedback",
      "statement": "Only quality claims with a serial get field feedback: the suspected item is the as-built component of the role the reason points at (motor, coupling, else the pump head lot); the action is a quality review, or an engineering change request when the same item is suspected in 2 claims within 180 days. No claim is invented."
    },
    {
      "id": "OTS-11",
      "area": "Maintenance",
      "statement": "Each 'Fault flagged' event of the Machine Health demo is one maintenance work order: started at the fault, finished at the corrective action event of the same run; spare parts by action type are fictional with assumed prices; affected production = the operation logs on that machine's work centre that start within 7 days of the fault."
    },
    {
      "id": "OTS-12",
      "area": "Margin",
      "statement": "Revenue is REAL (net_taxable_value of the invoice line, before GST and freight). Cost is SIMULATED: per serial, its finished order's actual material cost plus the actual operation cost of every order of its tree, divided by the order's good units (as ml/production_demo.py works out the cost per pump). Units without a serial have no cost; the margin is on the revenue of the units with a cost (covered revenue). Credit notes are shown beside it, not netted."
    },
    {
      "id": "OTS-13",
      "area": "Cost calibration",
      "statement": "The calibrated cost of a pump is 70 % of its average real selling price; a project assumption, not a real cost. Per pump, factor = 0.70 x the average real price of the units that have a serial cost / their average simulated cost per pump; calibrated cost = simulated cost x factor. The margin is on the calibrated cost; the simulated cost and margin stay beside it."
    }
  ],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  }
}
export const OVERVIEW: OtsOverview = overviewReply

// GET /api/order-to-sale before ml/order_to_sale_demo.py ran
const notreadyReply = {
  "ready": false,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": null,
  "not_ready": {
    "text": "The simulated order-to-sale records have not been generated yet, so there is nothing to show. An admin makes them with: python ml/order_to_sale_demo.py (it needs the BOM demo, the production demo and the Machine Health step first).",
    "command": "python ml/order_to_sale_demo.py",
    "missing_tables": ["sim_roles", "sim_process_handoffs", "sim_order_configurations", "sim_capacity_plan", "sim_serial_allocations", "sim_shipments", "sim_returns_warranty", "sim_field_feedback", "sim_maintenance_work_orders", "sim_cost_calibration", "sim_order_margins"]
  },
  "roles": [],
  "chain": [],
  "kpis": null,
  "calibration": null,
  "real_data": null,
  "real_data_gaps": [],
  "notes": [],
  "assumptions": [
    {
      "id": "OTS-01",
      "area": "Data",
      "statement": "The real data has sales order lines, invoice lines and credit notes only. Configuration checks, allocations, packing, shipments, deliveries, returns handling, field feedback, maintenance work orders and the capacity plan are generated."
    },
    {
      "id": "OTS-02",
      "area": "Scope",
      "statement": "In scope are the finished products that have simulated serials (the 77 trochoid pumps of the production demo); every real sales order line, invoice line and credit note line of those products is used, nothing else."
    },
    {
      "id": "OTS-03",
      "area": "Roles",
      "statement": "The project has no departments, only staff users: the 12 roles are labels the records use; the role texts of the other generators map to them (ROLE_TEXT_MAP)."
    },
    {
      "id": "OTS-04",
      "area": "Configuration",
      "statement": "A pump's configuration is its catalogue variant (series, frame, suffix, kW, size from sim_product_variants; voltage and frequency from the description). The gate passes when an approved MBOM revision is effective on the real order date."
    },
    {
      "id": "OTS-05",
      "area": "Capacity",
      "statement": "Available hours = the work centre's hours per day x the working days Monday - Saturday of the month (no holiday calendar). Planned load = planned setup + run minutes of the operation logs, counted in the month their setup starts."
    },
    {
      "id": "OTS-06",
      "area": "Allocation",
      "statement": "Each real invoice line (document_type 'INVOICE', net quantity > 0) of an in-scope pump gets released serials first released first allocated, only serials released on or before the invoice date; held and scrapped pumps are never allocated; a serial is allocated once and never again (also not after a return). Units with no released serial left are recorded as stock from before the simulated records, with their quantity and no serial. Debit notes carry no goods and are left out."
    },
    {
      "id": "OTS-07",
      "area": "Shipping",
      "statement": "One shipment per invoice with in-scope lines. Packed on the invoice day (from 09:00, never before the last allocated pump was released); shipped on the invoice day (60 %), 1 day (30 %) or 2 days (10 %) after it - a GST tax invoice is issued at or before the goods leave - but never after the stock date. Domestic road transit 1 - 5 days; an export is delivered when handed to the forwarder at the Indian port (FOB), 2 - 5 days after shipping. Sunday deliveries move to Monday. Carriers are fictional."
    },
    {
      "id": "OTS-08",
      "area": "Delivery",
      "statement": "A shipment not delivered by the end of the stock date is 'In transit' (no delivery time, no proof of delivery, no on-time result yet). On time = delivered on or before the earliest promised date of the invoice's sales order lines."
    },
    {
      "id": "OTS-09",
      "area": "Returns",
      "statement": "A real credit note line of an in-scope pump takes back the serials allocated to the same product on its original invoice, first shipped first returned, never one serial twice; units beyond them have no serial. Kind: a reason with a quality word = 'Warranty / quality claim'; a commercial reason ('return', 'rate difference', ...) credited at >= 90 % of the original unit price = 'Commercial return'; anything else 'Unclassified'. The real reason text 'Rate difference / return' cannot tell a price correction from a physical return."
    },
    {
      "id": "OTS-10",
      "area": "Field feedback",
      "statement": "Only quality claims with a serial get field feedback: the suspected item is the as-built component of the role the reason points at (motor, coupling, else the pump head lot); the action is a quality review, or an engineering change request when the same item is suspected in 2 claims within 180 days. No claim is invented."
    },
    {
      "id": "OTS-11",
      "area": "Maintenance",
      "statement": "Each 'Fault flagged' event of the Machine Health demo is one maintenance work order: started at the fault, finished at the corrective action event of the same run; spare parts by action type are fictional with assumed prices; affected production = the operation logs on that machine's work centre that start within 7 days of the fault."
    },
    {
      "id": "OTS-12",
      "area": "Margin",
      "statement": "Revenue is REAL (net_taxable_value of the invoice line, before GST and freight). Cost is SIMULATED: per serial, its finished order's actual material cost plus the actual operation cost of every order of its tree, divided by the order's good units (as ml/production_demo.py works out the cost per pump). Units without a serial have no cost; the margin is on the revenue of the units with a cost (covered revenue). Credit notes are shown beside it, not netted."
    },
    {
      "id": "OTS-13",
      "area": "Cost calibration",
      "statement": "The calibrated cost of a pump is 70 % of its average real selling price; a project assumption, not a real cost. Per pump, factor = 0.70 x the average real price of the units that have a serial cost / their average simulated cost per pump; calibrated cost = simulated cost x factor. The margin is on the calibrated cost; the simulated cost and margin stay beside it."
    }
  ],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  }
}
export const NOT_READY: OtsOverview = notreadyReply

// GET /api/order-to-sale/orders
const ordersReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "filters": {
    "product": "",
    "customer": "",
    "from": null,
    "to": null,
    "status": "",
    "q": ""
  },
  "choices": {
    "products": [
      {
        "product_code": "FG00849",
        "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
        "lines": 3
      },
      {
        "product_code": "FG01241",
        "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
        "lines": 4
      }
    ],
    "statuses": [
      {
        "key": "open",
        "label": "Real SO line status Open"
      },
      {
        "key": "closed",
        "label": "Real SO line status Closed"
      },
      {
        "key": "canceled",
        "label": "Real SO line status Canceled"
      },
      {
        "key": "not_invoiced",
        "label": "Not invoiced yet"
      },
      {
        "key": "in_transit",
        "label": "In transit"
      },
      {
        "key": "delivered",
        "label": "Delivered"
      },
      {
        "key": "on_time",
        "label": "Delivered on time"
      },
      {
        "key": "late",
        "label": "Delivered late"
      },
      {
        "key": "blocked",
        "label": "Configuration gate blocked"
      }
    ]
  },
  "definition": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date. An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
  "rows": [
    {
      "sales_order_line_id": 16,
      "so_number": 6,
      "so_financial_year": "2627",
      "order_date": "2026-10-20",
      "promised_date": "2026-11-03",
      "customer_id": 101,
      "customer_code": "C0101",
      "customer_name": "Synthetic Customer 101",
      "product_code": "FG01241",
      "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
      "so_line_status": "Closed",
      "ordered_qty": 2.0,
      "unit_price_inr": 30000.0,
      "configuration": "VT-368-2C, 0.75 kW, 415V 50Hz, size S",
      "bom_revision": "MBOM-FG01241-A",
      "gate_status": "Passed",
      "invoice_lines": 1,
      "invoice_numbers": ["INV/5"],
      "invoiced_qty": 2.0,
      "first_invoice_date": "2026-10-31",
      "shipments": ["SHP-00005"],
      "shipped_at": "2026-10-31T12:54:00",
      "delivered_at": null,
      "delivery_status": "In transit",
      "on_time": null,
      "days_late": null,
      "serial_units": 1,
      "no_serial_units": 1,
      "revenue_inr": 24000.0,
      "covered_revenue_inr": 12000.0,
      "simulated_cost_inr": 9000.0,
      "calibrated_cost_inr": 8400.0,
      "margin_inr": 3600.0,
      "margin_pct": 30.0,
      "credit_notes_inr": 0.0,
      "returned_units": 0.0
    },
    {
      "sales_order_line_id": 14,
      "so_number": 4,
      "so_financial_year": "2425",
      "order_date": "2024-05-02",
      "promised_date": "2024-05-20",
      "customer_id": 103,
      "customer_code": "C0103",
      "customer_name": "Synthetic Customer 103",
      "product_code": "FG01241",
      "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
      "so_line_status": "Canceled",
      "ordered_qty": 1.0,
      "unit_price_inr": 30000.0,
      "configuration": "VT-368-2C, 0.75 kW, 415V 50Hz, size S",
      "bom_revision": "MBOM-FG01241-A",
      "gate_status": "Passed",
      "invoice_lines": 0,
      "invoice_numbers": [],
      "invoiced_qty": 0.0,
      "first_invoice_date": null,
      "shipments": [],
      "shipped_at": null,
      "delivered_at": null,
      "delivery_status": "Not invoiced",
      "on_time": null,
      "days_late": null,
      "serial_units": 0,
      "no_serial_units": 0,
      "revenue_inr": 0.0,
      "covered_revenue_inr": 0.0,
      "simulated_cost_inr": 0.0,
      "calibrated_cost_inr": 0.0,
      "margin_inr": 0.0,
      "margin_pct": null,
      "credit_notes_inr": 0.0,
      "returned_units": 0.0
    },
    {
      "sales_order_line_id": 13,
      "so_number": 3,
      "so_financial_year": "2425",
      "order_date": "2024-05-01",
      "promised_date": "2024-05-15",
      "customer_id": 103,
      "customer_code": "C0103",
      "customer_name": "Synthetic Customer 103",
      "product_code": "FG01241",
      "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
      "so_line_status": "Closed",
      "ordered_qty": 2.0,
      "unit_price_inr": 30000.0,
      "configuration": "VT-368-2C, 0.75 kW, 415V 50Hz, size S",
      "bom_revision": "MBOM-FG01241-A",
      "gate_status": "Passed",
      "invoice_lines": 1,
      "invoice_numbers": ["INV/4"],
      "invoiced_qty": 2.0,
      "first_invoice_date": "2024-05-12",
      "shipments": ["SHP-00004"],
      "shipped_at": "2024-05-13T13:31:00",
      "delivered_at": "2024-05-17T14:21:00",
      "delivery_status": "Delivered",
      "on_time": false,
      "days_late": 2,
      "serial_units": 2,
      "no_serial_units": 0,
      "revenue_inr": 24000.0,
      "covered_revenue_inr": 24000.0,
      "simulated_cost_inr": 18000.0,
      "calibrated_cost_inr": 16799.99,
      "margin_inr": 7200.01,
      "margin_pct": 30.0,
      "credit_notes_inr": -1200.0,
      "returned_units": 2.0
    },
    {
      "sales_order_line_id": 12,
      "so_number": 2,
      "so_financial_year": "2425",
      "order_date": "2024-04-03",
      "promised_date": "2024-04-10",
      "customer_id": 102,
      "customer_code": "C0102",
      "customer_name": "Synthetic Customer 102",
      "product_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
      "so_line_status": "Closed",
      "ordered_qty": 2.0,
      "unit_price_inr": 30000.0,
      "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
      "bom_revision": "MBOM-FG00849-A",
      "gate_status": "Passed",
      "invoice_lines": 1,
      "invoice_numbers": ["INV/3"],
      "invoiced_qty": 2.0,
      "first_invoice_date": "2024-04-20",
      "shipments": ["SHP-00003"],
      "shipped_at": "2024-04-20T14:41:00",
      "delivered_at": "2024-04-22T10:00:00",
      "delivery_status": "Delivered",
      "on_time": false,
      "days_late": 12,
      "serial_units": 1,
      "no_serial_units": 1,
      "revenue_inr": 60000.0,
      "covered_revenue_inr": 30000.0,
      "simulated_cost_inr": 21000.0,
      "calibrated_cost_inr": 21000.0,
      "margin_inr": 9000.0,
      "margin_pct": 30.0,
      "credit_notes_inr": -1500.0,
      "returned_units": 1.0
    },
    {
      "sales_order_line_id": 18,
      "so_number": 1,
      "so_financial_year": "2425",
      "order_date": "2024-04-02",
      "promised_date": "2024-04-12",
      "customer_id": 101,
      "customer_code": "C0101",
      "customer_name": "Synthetic Customer 101",
      "product_code": "FG01241",
      "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
      "so_line_status": "Open",
      "ordered_qty": 1.0,
      "unit_price_inr": 30000.0,
      "configuration": "VT-368-2C, 0.75 kW, 415V 50Hz, size S",
      "bom_revision": "MBOM-FG01241-A",
      "gate_status": "Passed",
      "invoice_lines": 0,
      "invoice_numbers": [],
      "invoiced_qty": 0.0,
      "first_invoice_date": null,
      "shipments": [],
      "shipped_at": null,
      "delivered_at": null,
      "delivery_status": "Not invoiced",
      "on_time": null,
      "days_late": null,
      "serial_units": 0,
      "no_serial_units": 0,
      "revenue_inr": 0.0,
      "covered_revenue_inr": 0.0,
      "simulated_cost_inr": 0.0,
      "calibrated_cost_inr": 0.0,
      "margin_inr": 0.0,
      "margin_pct": null,
      "credit_notes_inr": 0.0,
      "returned_units": 0.0
    },
    {
      "sales_order_line_id": 11,
      "so_number": 1,
      "so_financial_year": "2425",
      "order_date": "2024-04-02",
      "promised_date": "2024-04-12",
      "customer_id": 101,
      "customer_code": "C0101",
      "customer_name": "Synthetic Customer 101",
      "product_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
      "so_line_status": "Closed",
      "ordered_qty": 3.0,
      "unit_price_inr": 30000.0,
      "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
      "bom_revision": "MBOM-FG00849-A",
      "gate_status": "Passed",
      "invoice_lines": 2,
      "invoice_numbers": ["INV/1", "INV/2"],
      "invoiced_qty": 3.0,
      "first_invoice_date": "2024-04-04",
      "shipments": ["SHP-00001", "SHP-00002"],
      "shipped_at": "2024-04-05T10:45:00",
      "delivered_at": "2024-04-08T10:26:00",
      "delivery_status": "Delivered",
      "on_time": true,
      "days_late": 0,
      "serial_units": 2,
      "no_serial_units": 1,
      "revenue_inr": 90000.0,
      "covered_revenue_inr": 60000.0,
      "simulated_cost_inr": 42000.0,
      "calibrated_cost_inr": 42000.0,
      "margin_inr": 18000.0,
      "margin_pct": 30.0,
      "credit_notes_inr": -30000.0,
      "returned_units": 1.0
    },
    {
      "sales_order_line_id": 15,
      "so_number": 5,
      "so_financial_year": "2324",
      "order_date": "2024-03-25",
      "promised_date": "2024-04-05",
      "customer_id": 104,
      "customer_code": "C0104",
      "customer_name": "Synthetic Customer 104",
      "product_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
      "so_line_status": "Canceled",
      "ordered_qty": 1.0,
      "unit_price_inr": 30000.0,
      "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
      "bom_revision": null,
      "gate_status": "Blocked",
      "invoice_lines": 0,
      "invoice_numbers": [],
      "invoiced_qty": 0.0,
      "first_invoice_date": null,
      "shipments": [],
      "shipped_at": null,
      "delivered_at": null,
      "delivery_status": "Not invoiced",
      "on_time": null,
      "days_late": null,
      "serial_units": 0,
      "no_serial_units": 0,
      "revenue_inr": 0.0,
      "covered_revenue_inr": 0.0,
      "simulated_cost_inr": 0.0,
      "calibrated_cost_inr": 0.0,
      "margin_inr": 0.0,
      "margin_pct": null,
      "credit_notes_inr": 0.0,
      "returned_units": 0.0
    }
  ],
  "total": 7,
  "shown": 7,
  "truncated": false,
  "limit": 500,
  "totals": {
    "lines": 7,
    "ordered_qty": 12.0,
    "invoiced_qty": 9.0,
    "serial_units": 6,
    "no_serial_units": 3,
    "revenue_inr": 198000.0,
    "covered_revenue_inr": 126000.0,
    "calibrated_cost_inr": 88199.99,
    "margin_inr": 37800.01,
    "margin_pct": 30.0,
    "delivered_lines": 3,
    "on_time_lines": 1,
    "late_lines": 2,
    "on_time_pct": 33.33
  }
}
export const ORDERS: OtsOrders = ordersReply

// GET /api/order-to-sale/order?line=11 (delivered, all gates ok, a credit note)
const orderReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "request": {
    "so": "",
    "line": "11",
    "invoice": "",
    "fy": ""
  },
  "candidates": [],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  },
  "order": {
    "sales_order_line_id": 11,
    "so_number": 1,
    "so_financial_year": "2425",
    "order_date": "2024-04-02",
    "promised_date": "2024-04-12",
    "customer_id": 101,
    "customer_code": "C0101",
    "customer_name": "Synthetic Customer 101",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "so_line_status": "Closed",
    "ordered_qty": 3.0,
    "unit_price_inr": 30000.0,
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "bom_revision": "MBOM-FG00849-A",
    "gate_status": "Passed",
    "invoice_lines": 2,
    "invoice_numbers": ["INV/1", "INV/2"],
    "invoiced_qty": 3.0,
    "first_invoice_date": "2024-04-04",
    "shipments": ["SHP-00001", "SHP-00002"],
    "shipped_at": "2024-04-05T10:45:00",
    "delivered_at": "2024-04-08T10:26:00",
    "delivery_status": "Delivered",
    "on_time": true,
    "days_late": 0,
    "serial_units": 2,
    "no_serial_units": 1,
    "revenue_inr": 90000.0,
    "covered_revenue_inr": 60000.0,
    "simulated_cost_inr": 42000.0,
    "calibrated_cost_inr": 42000.0,
    "margin_inr": 18000.0,
    "margin_pct": 30.0,
    "credit_notes_inr": -30000.0,
    "returned_units": 1.0
  },
  "so_line": {
    "real": true,
    "sales_order_line_id": 11,
    "so_number": 1,
    "so_financial_year": "2425",
    "order_date": "2024-04-02",
    "promised_date": "2024-04-12",
    "customer_ref_no": "PO/11",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "quantity": 3.0,
    "unit_price_inr": 30000.0,
    "discount_pct": 0.0,
    "total_amount_inr": 90000.0,
    "status": "Closed"
  },
  "customer": {
    "customer_id": 101,
    "customer_code": "C0101",
    "customer_name": "Synthetic Customer 101"
  },
  "configuration": {
    "sales_order_line_id": 11,
    "series": "PR",
    "frame_no": "123",
    "suffix": "2C",
    "power_kw": 7.5,
    "voltage": "415V",
    "frequency": "50Hz",
    "size_class": "L",
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "ebom_revision": "EBOM-FG00849-A",
    "bom_revision": "MBOM-FG00849-A",
    "bom_approved_by": "Manufacturing engineer (synthetic)",
    "bom_approved_at": "2024-03-25",
    "gate_status": "Passed",
    "gate_note": "approved MBOM MBOM-FG00849-A effective 2024-04-01 - 2026-12-31 covers the order date",
    "gate_ok": true
  },
  "bom": {
    "available": true,
    "mbom": {
      "bom_id": "MBOM-FG00849-A",
      "bom_type": "MBOM",
      "revision": "A",
      "effective_from": "2024-04-01",
      "effective_to": "2026-12-31",
      "status": "Superseded",
      "approval_status": "Approved",
      "approved_by": "Manufacturing engineer (synthetic)",
      "approved_at": "2024-03-25",
      "used": true,
      "relation": "used",
      "note": "The approved revision effective on the order date."
    },
    "ebom": {
      "bom_id": "EBOM-FG00849-A",
      "bom_type": "EBOM",
      "revision": "A",
      "effective_from": "2024-04-01",
      "effective_to": "2026-12-31",
      "status": "Superseded",
      "approval_status": "Approved",
      "approved_by": "Design engineer (synthetic)",
      "approved_at": "2024-03-25",
      "used": true,
      "relation": "used",
      "note": "The approved revision effective on the order date."
    },
    "other_revisions": [
      {
        "bom_id": "EBOM-FG00849-B",
        "bom_type": "EBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Design engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      },
      {
        "bom_id": "MBOM-FG00849-C",
        "bom_type": "MBOM",
        "revision": "C",
        "effective_from": "2024-01-01",
        "effective_to": null,
        "status": "Proposed",
        "approval_status": "Proposed",
        "approved_by": null,
        "approved_at": null,
        "used": false,
        "relation": "proposed",
        "note": "Not approved for production (proposed), so it is never used."
      },
      {
        "bom_id": "MBOM-FG00849-B",
        "bom_type": "MBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      }
    ],
    "production_boms": [
      {
        "bom_id": "MBOM-FG00849-A",
        "bom_type": "MBOM",
        "revision": "A",
        "effective_from": "2024-04-01",
        "effective_to": "2026-12-31",
        "status": "Superseded",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2024-03-25",
        "used": true,
        "relation": "production",
        "note": "The revision the production order used (effective on its own order date)."
      }
    ]
  },
  "invoice_lines": [
    {
      "real": true,
      "invoice_line_id": 201,
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "so_number": 1,
      "so_date": "2024-04-02",
      "qty": 1.0,
      "revenue_inr": 30000.0,
      "sale_type": "Domestic",
      "shipment_no": "SHP-00001",
      "margin": {
        "qty": 1.0,
        "serial_units": 0,
        "no_serial_units": 1,
        "revenue_inr": 30000.0,
        "covered_revenue_inr": 0.0,
        "simulated_cost_inr": 0.0,
        "calibration_factor": 1.0,
        "calibrated_cost_inr": 0.0,
        "margin_inr": 0.0,
        "margin_pct": null,
        "simulated_margin_inr": 0.0,
        "simulated_margin_pct": null,
        "cost_coverage_pct": 0.0,
        "credit_notes_inr": 0.0,
        "math_ok": true,
        "problems": []
      }
    },
    {
      "real": true,
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "so_number": 1,
      "so_date": "2024-04-02",
      "qty": 2.0,
      "revenue_inr": 60000.0,
      "sale_type": "Domestic",
      "shipment_no": "SHP-00002",
      "margin": {
        "qty": 2.0,
        "serial_units": 2,
        "no_serial_units": 0,
        "revenue_inr": 60000.0,
        "covered_revenue_inr": 60000.0,
        "simulated_cost_inr": 42000.0,
        "calibration_factor": 1.0,
        "calibrated_cost_inr": 42000.0,
        "margin_inr": 18000.0,
        "margin_pct": 30.0,
        "simulated_margin_inr": 18000.0,
        "simulated_margin_pct": 30.0,
        "cost_coverage_pct": 100.0,
        "credit_notes_inr": -30000.0,
        "math_ok": true,
        "problems": []
      }
    }
  ],
  "allocations": [
    {
      "allocation_id": "ALC-000001",
      "invoice_line_id": 201,
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "allocation_kind": "From stock before the simulated records (no serial)",
      "serial_no": null,
      "qty": 1.0,
      "serial_released_at": null,
      "allocated_at": "2024-04-04T09:27:00",
      "shipment_no": "SHP-00001"
    },
    {
      "allocation_id": "ALC-000002",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "allocation_kind": "Released serial",
      "serial_no": "SN-TP-0001-001",
      "qty": 1.0,
      "serial_released_at": "2024-04-05T18:00:00",
      "allocated_at": "2024-04-06T12:13:00",
      "shipment_no": "SHP-00002"
    },
    {
      "allocation_id": "ALC-000003",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "allocation_kind": "Released serial",
      "serial_no": "SN-TP-0001-002",
      "qty": 1.0,
      "serial_released_at": "2024-04-05T18:00:00",
      "allocated_at": "2024-04-06T12:13:00",
      "shipment_no": "SHP-00002"
    }
  ],
  "serials": [
    {
      "serial_no": "SN-TP-0001-001",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "assembled_at": "2024-04-04T14:00:00",
      "released_at": "2024-04-05T18:00:00",
      "location_code": "03",
      "release_note": "released",
      "checks_passed": true,
      "allocation_id": "ALC-000002",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "shipment_no": "SHP-00002",
      "allocated_at": "2024-04-06T12:13:00",
      "pump_head_lot_no": "FL-TP-0001-SA",
      "motor_lot_no": "LOT-PP-MOT-0750-001",
      "motor_serial": "LOT-PP-MOT-0750-001-001",
      "as_built": [
        {
          "line": 1,
          "role": "Pump head",
          "component_item_code": "SA-TPH-123L",
          "description": null,
          "lot_no": "FL-TP-0001-SA",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": null,
          "deviation_no": null,
          "deviation_status": null
        },
        {
          "line": 2,
          "role": "Motor",
          "component_item_code": "PP-MOT",
          "description": "Motor",
          "lot_no": "LOT-PP-MOT-0750-001",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": "LOT-PP-MOT-0750-001-001",
          "deviation_no": null,
          "deviation_status": null
        }
      ],
      "links": {
        "serial": "/api/production/serial?serial=SN-TP-0001-001",
        "order": "/api/production/order?order=PO-TP-0001",
        "finished_lot": "/api/production/trace?lot=FL-TP-0001"
      }
    },
    {
      "serial_no": "SN-TP-0001-002",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "assembled_at": "2024-04-04T14:00:00",
      "released_at": "2024-04-05T18:00:00",
      "location_code": "03",
      "release_note": "released",
      "checks_passed": true,
      "allocation_id": "ALC-000003",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "shipment_no": "SHP-00002",
      "allocated_at": "2024-04-06T12:13:00",
      "pump_head_lot_no": "FL-TP-0001-SA",
      "motor_lot_no": "LOT-PP-MOT-0750-001",
      "motor_serial": "LOT-PP-MOT-0750-001-002",
      "as_built": [
        {
          "line": 1,
          "role": "Pump head",
          "component_item_code": "SA-TPH-123L",
          "description": null,
          "lot_no": "FL-TP-0001-SA",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": null,
          "deviation_no": null,
          "deviation_status": null
        },
        {
          "line": 2,
          "role": "Motor",
          "component_item_code": "PP-MOT",
          "description": "Motor",
          "lot_no": "LOT-PP-MOT-0750-001",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": "LOT-PP-MOT-0750-001-002",
          "deviation_no": null,
          "deviation_status": null
        }
      ],
      "links": {
        "serial": "/api/production/serial?serial=SN-TP-0001-002",
        "order": "/api/production/order?order=PO-TP-0001",
        "finished_lot": "/api/production/trace?lot=FL-TP-0001"
      }
    }
  ],
  "serials_total": 2,
  "serials_truncated": false,
  "no_serial_units": 1.0,
  "no_serial_note": "Units without a serial were sold from stock made before the simulated production records start (mostly Apr - Jul 2024); they have no simulated cost and are left out of the margin.",
  "release": {
    "serials": 2,
    "released": 2,
    "held": 0,
    "scrapped": 0,
    "all_released": true
  },
  "production": {
    "available": true,
    "note": null,
    "orders": [
      {
        "order_no": "PO-TP-0001",
        "item_code": "FG00849",
        "status": "Closed",
        "order_date": "2024-04-04",
        "released_at": "2024-04-03T06:00:00",
        "actual_start": "2024-04-03T08:00:00",
        "actual_finish": "2024-04-04T06:00:00",
        "planned_qty": 4.0,
        "good_qty": 4.0,
        "scrap_qty": 0.0,
        "bom_id": "MBOM-FG00849-A",
        "routing_id": "RT-FG00849",
        "source_document_no": "SI 7",
        "source_doc_row": 1,
        "serials": ["SN-TP-0001-001", "SN-TP-0001-002"],
        "tree": [
          {
            "order_no": "PO-TP-0001",
            "level": "Finished product",
            "item_code": "FG00849",
            "description": "Trochoid pump PR-123-2C",
            "parent_order_no": null,
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-FG00849-A",
            "lot_no": null,
            "actual_start": "2024-04-03T08:00:00",
            "actual_finish": "2024-04-04T06:00:00",
            "open_ncs": 0
          },
          {
            "order_no": "PO-TP-0001-CS",
            "level": "Machined component",
            "item_code": "MC-TPCS-RM0011",
            "description": "Casing, machined",
            "parent_order_no": "PO-TP-0001-SA",
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-MC-TPCS-RM0011-A",
            "lot_no": "FL-TP-0001-CS",
            "actual_start": "2024-04-01T08:00:00",
            "actual_finish": "2024-04-02T06:00:00",
            "open_ncs": 0
          },
          {
            "order_no": "PO-TP-0001-SA",
            "level": "Subassembly",
            "item_code": "SA-TPH-123L",
            "description": null,
            "parent_order_no": "PO-TP-0001",
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-SA-TPH-123L-A",
            "lot_no": "FL-TP-0001-SA",
            "actual_start": "2024-04-02T08:00:00",
            "actual_finish": "2024-04-03T06:00:00",
            "open_ncs": 0
          }
        ],
        "ncs": 0,
        "open_ncs": [],
        "work_centres": ["ASSY-FIN", "CNC-MC01"],
        "links": {
          "order": "/api/production/order?order=PO-TP-0001"
        }
      }
    ]
  },
  "made_parts": [
    {
      "order_no": "PO-TP-0001-CS",
      "item_code": "MC-TPCS-RM0011",
      "description": "Casing, machined",
      "level": "Machined component",
      "lot_no": "FL-TP-0001-CS",
      "top_order_no": "PO-TP-0001",
      "featured": true,
      "raw_lots": [
        {
          "lot_no": "LOT-RM0011-001",
          "item_code": "RM0011",
          "description": null,
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Casting Supplier 01",
          "po_nos": [],
          "grn_nos": [],
          "osp_nos": ["OSP-00001"]
        }
      ],
      "operations": [
        {
          "log_id": "OL-000001",
          "op_no": 20,
          "work_centre_code": "CNC-MC01",
          "machine_id": "MC01",
          "setup_start": "2024-04-02T08:00:00",
          "run_end": "2024-04-02T10:30:00",
          "input_qty": 4.0,
          "good_qty": 4.0,
          "scrap_qty": 0.0,
          "downtime_min": 10.0
        }
      ],
      "links": {
        "order": "/api/production/order?order=PO-TP-0001-CS",
        "trace": "/api/production/trace?lot=FL-TP-0001-CS"
      }
    }
  ],
  "featured_part": "PO-TP-0001-CS",
  "bought_parts": [
    {
      "role": "Motor",
      "item_code": "PP-MOT",
      "description": "Motor",
      "lot_no": "LOT-PP-MOT-0750-001",
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Motor Supplier 03",
      "supplier_batch": "B1",
      "received_at": "2024-03-30T10:00:00",
      "certificate_doc": "MTC-LOT-PP-MOT-0750-001",
      "serials": 2,
      "component_serials": ["LOT-PP-MOT-0750-001-001", "LOT-PP-MOT-0750-001-002"],
      "supply": {
        "purchase_order_lines": [
          {
            "item_code": "PP-MOT-0750",
            "line_no": 1,
            "lot_no": "LOT-PP-MOT-0750-001",
            "order_date": "2024-02-15",
            "ordered_qty": 40.0,
            "po_kind": "Material",
            "po_no": "PO-SUP-00001",
            "vendor_id": "SUP03"
          }
        ],
        "goods_receipts": [
          {
            "accepted_qty": 40.0,
            "creates_lot": "Y",
            "grn_no": "GRN-00001",
            "item_code": "PP-MOT-0750",
            "lot_no": "LOT-PP-MOT-0750-001",
            "received_at": "2024-03-30T10:00:00"
          }
        ],
        "incoming_inspections": [
          {
            "grn_no": "GRN-00001",
            "inspection_no": "IQC-00001",
            "lot_no": "LOT-PP-MOT-0750-001",
            "rejected_qty": 0.0,
            "result": "Accepted"
          }
        ],
        "invoices": [
          {
            "amount_inr": 208000.0,
            "invoice_kind": "Material",
            "invoice_no": "SINV-00001",
            "lot_no": "LOT-PP-MOT-0750-001",
            "match_status": "Matched"
          }
        ]
      },
      "links": {
        "supply": "/api/supply/lot?lot=LOT-PP-MOT-0750-001"
      }
    }
  ],
  "outside_processing": [
    {
      "dispatch_doc": "DC-00001",
      "dispatched_at": "2024-03-10T09:00:00",
      "item_code": "RM0011",
      "lot_no": "LOT-RM0011-001",
      "operation": "Stress relieving",
      "osp_no": "OSP-00001",
      "osp_path": "Our material",
      "return_doc": "RDC-00001",
      "returned_at": "2024-03-16T09:00:00",
      "status": "Returned",
      "vendor_id": "SUB01",
      "vendor_name": "Synthetic Heat Treater 01",
      "used_in_lots": ["FL-TP-0001-CS"],
      "used_in_orders": ["PO-TP-0001-CS"],
      "links": {
        "supply": "/api/supply/lot?osp=OSP-00001"
      }
    }
  ],
  "capacity": [
    {
      "work_centre_code": "ASSY-FIN",
      "month": "2024-04",
      "available_hours": 416.0,
      "planned_load_hours": 2.0,
      "actual_load_hours": 2.92,
      "utilisation_pct": 0.48,
      "actual_utilisation_pct": 0.7,
      "over_capacity": false,
      "operations": 1,
      "this_order_operations": 1
    },
    {
      "work_centre_code": "CNC-MC01",
      "month": "2024-04",
      "available_hours": 416.0,
      "planned_load_hours": 5.0,
      "actual_load_hours": 5.83,
      "utilisation_pct": 1.2,
      "actual_utilisation_pct": 1.4,
      "over_capacity": false,
      "operations": 2,
      "this_order_operations": 1
    }
  ],
  "shipments": [
    {
      "shipment_no": "SHP-00001",
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "customer_id": 101,
      "sale_type": "Domestic",
      "invoice_lines": 1,
      "serial_units": 0,
      "no_serial_units": 1,
      "total_units": 1,
      "packed_at": "2024-04-04T09:27:00",
      "shipped_at": "2024-04-05T10:45:00",
      "carrier": "Synthetic Road Carrier 02",
      "transport_mode": "Road",
      "packing_list_doc": "PKL-00001",
      "delivery_proof_doc": "POD-00001",
      "delivered_at": "2024-04-08T10:26:00",
      "promised_date": "2024-04-12",
      "invoiced_by_promised": true,
      "on_time": true,
      "days_late": 0,
      "status": "Delivered",
      "line_promised_date": "2024-04-12",
      "on_time_for_this_line": true
    },
    {
      "shipment_no": "SHP-00002",
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "customer_id": 101,
      "sale_type": "Domestic",
      "invoice_lines": 1,
      "serial_units": 2,
      "no_serial_units": 0,
      "total_units": 2,
      "packed_at": "2024-04-06T12:13:00",
      "shipped_at": "2024-04-06T16:46:00",
      "carrier": "Synthetic Road Carrier 01",
      "transport_mode": "Road",
      "packing_list_doc": "PKL-00002",
      "delivery_proof_doc": "POD-00002",
      "delivered_at": "2024-04-08T10:00:00",
      "promised_date": "2024-04-12",
      "invoiced_by_promised": true,
      "on_time": true,
      "days_late": 0,
      "status": "Delivered",
      "line_promised_date": "2024-04-12",
      "on_time_for_this_line": true
    }
  ],
  "credit_notes": [
    {
      "real": true,
      "invoice_line_id": 301,
      "note_number": "CN/1",
      "note_date": "2024-05-20",
      "original_invoice_number": "INV/2",
      "qty": -1.0,
      "value_inr": -30000.0,
      "reason": "Rate difference / return - INV/2"
    }
  ],
  "returns": [
    {
      "return_id": "RET-00001",
      "credit_note_line_id": 301,
      "note_number": "CN/1",
      "note_date": "2024-05-20",
      "original_invoice_number": "INV/2",
      "original_invoice_line_id": 202,
      "customer_id": 101,
      "product_code": "FG00849",
      "serial_no": "SN-TP-0001-001",
      "qty": 1.0,
      "shipment_no": "SHP-00002",
      "reason": "Rate difference / return - INV/2",
      "credit_share_of_price_pct": 100.0,
      "kind": "Commercial return",
      "kind_rule": "commercial reason ('return'), no quality word, units credited at 100 % (>= 90 %) of the unit price",
      "link_basis": "Serial shipped on the original invoice, taken back (first shipped, first returned)"
    }
  ],
  "field_feedback": [],
  "margin": {
    "lines": 2,
    "qty": 3.0,
    "serial_units": 2,
    "no_serial_units": 1,
    "revenue_inr": 90000.0,
    "covered_revenue_inr": 60000.0,
    "simulated_cost_inr": 42000.0,
    "calibration_factor": 1.0,
    "calibrated_cost_inr": 42000.0,
    "margin_inr": 18000.0,
    "margin_pct": 30.0,
    "simulated_margin_inr": 18000.0,
    "simulated_margin_pct": 30.0,
    "cost_coverage_pct": 66.67,
    "credit_notes_inr": -30000.0,
    "math_ok": true,
    "problems": [],
    "math": "Revenue 90,000.00 INR (REAL); covered 60,000.00 INR; simulated cost 42,000.00 INR x factor 1 = calibrated cost 42,000.00 INR; margin 18,000.00 INR (30.0 %); uncalibrated margin 18,000.00 INR.",
    "calibration": {
      "product_code": "FG00849",
      "invoiced_units": 5.0,
      "avg_real_price_inr": 30000.0,
      "costed_units": 3,
      "costed_avg_price_inr": 30000.0,
      "simulated_cost_per_unit_inr": 21000.0,
      "target_share": 0.7,
      "calibration_factor": 1.0,
      "calibrated_cost_per_unit_inr": 21000.0,
      "note": "Calibrated: 70% of the real price 30,000.00 INR of 3 costed units / simulated 21,000.00 INR per pump = factor 1"
    }
  },
  "maintenance": [
    {
      "wo_no": "MWO-00001",
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "fault": "Operator alarm: tool wear 205 min",
      "action": "Tool replacement",
      "started_at": "2024-04-01T10:00:00",
      "finished_at": "2024-04-01T11:00:00",
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "this_order_operations": 1
    }
  ],
  "chain": [
    {
      "step_no": 1,
      "step_name": "Customer order -> configuration",
      "from_role": "Sales / customer team",
      "to_role": "Product engineering",
      "role": "Product engineering",
      "role_code": "PRODENG",
      "record_ids": ["SO 1 (FY 2425) line 11"],
      "at": "2024-04-02",
      "at_end": null,
      "gate": "The pump is a known variant (series, frame, kW, voltage) and an APPROVED production BOM revision is effective on the order date.",
      "gate_ok": true,
      "check": "approved MBOM MBOM-FG00849-A effective 2024-04-01 - 2026-12-31 covers the order date",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 2,
      "step_name": "Configuration -> released EBOM / MBOM",
      "from_role": "Product engineering",
      "to_role": "Manufacturing engineering",
      "role": "Manufacturing engineering",
      "role_code": "MFGENG",
      "record_ids": ["EBOM-FG00849-A", "MBOM-FG00849-A"],
      "at": "2024-03-25",
      "at_end": null,
      "gate": "EBOM and MBOM revisions are approved before they are effective; a proposed revision is never used.",
      "gate_ok": true,
      "check": "MBOM-FG00849-A Approved by Manufacturing engineer (synthetic) on 2024-03-25, effective 2024-04-01 - 2026-12-31",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 3,
      "step_name": "Released MBOM -> material & capacity plan",
      "from_role": "Manufacturing engineering",
      "to_role": "Planning",
      "role": "Planning",
      "role_code": "PLANNING",
      "record_ids": ["PO-TP-0001", "ASSY-FIN 2024-04", "CNC-MC01 2024-04"],
      "at": "2024-04-01",
      "at_end": null,
      "gate": "Requirements are frozen from the MBOM at order release; planned load per work centre and month fits the available hours.",
      "gate_ok": true,
      "check": "2 work-centre months, highest 1.2 % planned; none over capacity",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 4,
      "step_name": "Plan -> purchase / outside-processing / work orders",
      "from_role": "Planning",
      "to_role": "Procurement",
      "role": "Procurement",
      "role_code": "PROCUREMENT",
      "record_ids": ["PO-SUP-00001/1", "OSP-00001", "PO-TP-0001-CS"],
      "at": "2024-02-15",
      "at_end": null,
      "gate": "Only approved supplier parts are ordered; a work order uses the approved BOM and route of its order date.",
      "gate_ok": true,
      "check": "Production orders on approved BOM revisions",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 5,
      "step_name": "Receipts & inspections",
      "from_role": "Procurement",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["GRN-00001", "IQC-00001"],
      "at": "2024-03-30T10:00:00",
      "at_end": null,
      "gate": "Only the accepted quantity becomes a lot; rejected pieces go back to the supplier.",
      "gate_ok": true,
      "check": "1 incoming inspections of the bought parts: Accepted",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 6,
      "step_name": "Fabrication & assembly",
      "from_role": "Warehouse",
      "to_role": "Production",
      "role": "Production",
      "role_code": "PRODUCTION",
      "record_ids": ["PO-TP-0001", "PO-TP-0001-CS", "PO-TP-0001-SA"],
      "at": "2024-04-01T08:00:00",
      "at_end": "2024-04-04T06:00:00",
      "gate": "Issues only from received lots on a requirement line; each operation's input = the good output before it; every NC has a disposition.",
      "gate_ok": true,
      "check": "3 production orders, 0 not closed, 0 open NCs",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 7,
      "step_name": "As-built",
      "from_role": "Production",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["FL-TP-0001-SA", "LOT-PP-MOT-0750-001"],
      "at": "2024-04-04T14:00:00",
      "at_end": null,
      "gate": "Each pump has every requirement line it reached; substitutes and concessions are approved.",
      "gate_ok": true,
      "check": "4 as-built lines for 2 pumps; deviations not approved: none",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 8,
      "step_name": "Final test & release",
      "from_role": "Quality",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": ["SN-TP-0001-001", "SN-TP-0001-002"],
      "at": "2024-04-05T18:00:00",
      "at_end": null,
      "gate": "A pump is 'Released' only with a final Pass of every check, a passed pump head lot and no open NC of its order; otherwise 'Held'.",
      "gate_ok": true,
      "check": "2 of 2 pumps Released",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 9,
      "step_name": "Finished stock",
      "from_role": "Warehouse",
      "to_role": "Sales / customer team",
      "role": "Sales / customer team",
      "role_code": "SALES",
      "record_ids": ["FL-TP-0001", "warehouse 03"],
      "at": "2024-04-05T18:00:00",
      "at_end": null,
      "gate": "Only 'Released' serials are stock that can be sold; held and scrapped pumps never are.",
      "gate_ok": true,
      "check": "Only Released serials are stock that can be sold",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 10,
      "step_name": "Allocation & packing",
      "from_role": "Sales / customer team",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": ["ALC-000001", "ALC-000002", "ALC-000003"],
      "at": "2024-04-04T09:27:00",
      "at_end": null,
      "gate": "Released serials only, released on or before the invoice date, first released first allocated, never one serial twice; units without a released serial are recorded as stock from before the simulated records.",
      "gate_ok": true,
      "check": "2 serials first released first allocated; 1 units from older stock (no serial)",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 11,
      "step_name": "Shipment & delivery",
      "from_role": "Warehouse",
      "to_role": "Logistics",
      "role": "Logistics",
      "role_code": "LOGISTICS",
      "record_ids": ["SHP-00001", "PKL-00001", "POD-00001", "SHP-00002", "PKL-00002", "POD-00002"],
      "at": "2024-04-05T10:45:00",
      "at_end": "2024-04-08T10:26:00",
      "gate": "Only allocated units ship; shipped on the invoice day or up to 2 days after it; delivered after shipped, with a proof of delivery.",
      "gate_ok": true,
      "check": "On time against the real promised date 2024-04-12 (3 units)",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 12,
      "step_name": "Customer invoice",
      "from_role": "Logistics",
      "to_role": "Finance",
      "role": "Finance",
      "role_code": "FINANCE",
      "record_ids": ["INV/1 line 201", "INV/2 line 202"],
      "at": "2024-04-04",
      "at_end": null,
      "gate": "Every invoice line belongs to one sales order line; margin = real revenue - calibrated cost of the shipped serials (simulated cost scaled to 70 % of the real price, OTS-13).",
      "gate_ok": true,
      "check": "Invoiced 3 of 3 ordered; Revenue 90,000.00 INR (REAL); covered 60,000.00 INR; simulated cost 42,000.00 INR x factor 1 = calibrated cost 42,000.00 INR; margin 18,000.00 INR (30.0 %); uncalibrated margin 18,000.00 INR.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 13,
      "step_name": "Returns / warranty feedback",
      "from_role": "Service",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["CN/1", "RET-00001"],
      "at": "2024-05-20",
      "at_end": null,
      "gate": "Credited units <= the units shipped to that customer on the original invoice; a quality claim gets a quality review, a repeated suspect item an engineering change request.",
      "gate_ok": true,
      "check": "1 units credited of 3 shipped; kinds: Commercial return",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 14,
      "step_name": "Support loop: machine fault -> maintenance work order",
      "from_role": "Production",
      "to_role": "Maintenance",
      "role": "Maintenance",
      "role_code": "MAINTENANCE",
      "record_ids": ["MWO-00001"],
      "at": "2024-04-01T10:00:00",
      "at_end": null,
      "gate": "The machine goes back to production only after the corrective action is done and recorded.",
      "gate_ok": true,
      "check": "1 machine faults hit the operations of this order",
      "data_basis": "Simulated",
      "real": false
    }
  ]
}
export const ORDER: OtsOrderView = orderReply

// GET /api/order-to-sale/order?line=15 (configuration gate blocked, not invoiced)
const blockedReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "request": {
    "so": "",
    "line": "15",
    "invoice": "",
    "fy": ""
  },
  "candidates": [],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  },
  "order": {
    "sales_order_line_id": 15,
    "so_number": 5,
    "so_financial_year": "2324",
    "order_date": "2024-03-25",
    "promised_date": "2024-04-05",
    "customer_id": 104,
    "customer_code": "C0104",
    "customer_name": "Synthetic Customer 104",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "so_line_status": "Canceled",
    "ordered_qty": 1.0,
    "unit_price_inr": 30000.0,
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "bom_revision": null,
    "gate_status": "Blocked",
    "invoice_lines": 0,
    "invoice_numbers": [],
    "invoiced_qty": 0.0,
    "first_invoice_date": null,
    "shipments": [],
    "shipped_at": null,
    "delivered_at": null,
    "delivery_status": "Not invoiced",
    "on_time": null,
    "days_late": null,
    "serial_units": 0,
    "no_serial_units": 0,
    "revenue_inr": 0.0,
    "covered_revenue_inr": 0.0,
    "simulated_cost_inr": 0.0,
    "calibrated_cost_inr": 0.0,
    "margin_inr": 0.0,
    "margin_pct": null,
    "credit_notes_inr": 0.0,
    "returned_units": 0.0
  },
  "so_line": {
    "real": true,
    "sales_order_line_id": 15,
    "so_number": 5,
    "so_financial_year": "2324",
    "order_date": "2024-03-25",
    "promised_date": "2024-04-05",
    "customer_ref_no": "PO/15",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "quantity": 1.0,
    "unit_price_inr": 30000.0,
    "discount_pct": 0.0,
    "total_amount_inr": 30000.0,
    "status": "Canceled"
  },
  "customer": {
    "customer_id": 104,
    "customer_code": "C0104",
    "customer_name": "Synthetic Customer 104"
  },
  "configuration": {
    "sales_order_line_id": 15,
    "series": "PR",
    "frame_no": "123",
    "suffix": "2C",
    "power_kw": 7.5,
    "voltage": "415V",
    "frequency": "50Hz",
    "size_class": "L",
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "ebom_revision": null,
    "bom_revision": null,
    "bom_approved_by": null,
    "bom_approved_at": null,
    "gate_status": "Blocked",
    "gate_note": "no approved MBOM revision is effective on the order date - the order cannot be planned",
    "gate_ok": false
  },
  "bom": {
    "available": true,
    "mbom": null,
    "ebom": null,
    "other_revisions": [
      {
        "bom_id": "EBOM-FG00849-A",
        "bom_type": "EBOM",
        "revision": "A",
        "effective_from": "2024-04-01",
        "effective_to": "2026-12-31",
        "status": "Superseded",
        "approval_status": "Approved",
        "approved_by": "Design engineer (synthetic)",
        "approved_at": "2024-03-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2024-04-01, after the order date."
      },
      {
        "bom_id": "EBOM-FG00849-B",
        "bom_type": "EBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Design engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      },
      {
        "bom_id": "MBOM-FG00849-C",
        "bom_type": "MBOM",
        "revision": "C",
        "effective_from": "2024-01-01",
        "effective_to": null,
        "status": "Proposed",
        "approval_status": "Proposed",
        "approved_by": null,
        "approved_at": null,
        "used": false,
        "relation": "proposed",
        "note": "Not approved for production (proposed), so it is never used."
      },
      {
        "bom_id": "MBOM-FG00849-A",
        "bom_type": "MBOM",
        "revision": "A",
        "effective_from": "2024-04-01",
        "effective_to": "2026-12-31",
        "status": "Superseded",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2024-03-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2024-04-01, after the order date."
      },
      {
        "bom_id": "MBOM-FG00849-B",
        "bom_type": "MBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      }
    ],
    "production_boms": []
  },
  "invoice_lines": [],
  "allocations": [],
  "serials": [],
  "serials_total": 0,
  "serials_truncated": false,
  "no_serial_units": 0.0,
  "no_serial_note": "Units without a serial were sold from stock made before the simulated production records start (mostly Apr - Jul 2024); they have no simulated cost and are left out of the margin.",
  "release": {
    "serials": 0,
    "released": 0,
    "held": 0,
    "scrapped": 0,
    "all_released": null
  },
  "production": {
    "available": false,
    "note": "No serial was allocated to this order, so there is no production record to link.",
    "orders": []
  },
  "made_parts": [],
  "featured_part": null,
  "bought_parts": [],
  "outside_processing": [],
  "capacity": [],
  "shipments": [],
  "credit_notes": [],
  "returns": [],
  "field_feedback": [],
  "margin": null,
  "maintenance": [],
  "chain": [
    {
      "step_no": 1,
      "step_name": "Customer order -> configuration",
      "from_role": "Sales / customer team",
      "to_role": "Product engineering",
      "role": "Product engineering",
      "role_code": "PRODENG",
      "record_ids": ["SO 5 (FY 2324) line 15"],
      "at": "2024-03-25",
      "at_end": null,
      "gate": "The pump is a known variant (series, frame, kW, voltage) and an APPROVED production BOM revision is effective on the order date.",
      "gate_ok": false,
      "check": "no approved MBOM revision is effective on the order date - the order cannot be planned",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 2,
      "step_name": "Configuration -> released EBOM / MBOM",
      "from_role": "Product engineering",
      "to_role": "Manufacturing engineering",
      "role": "Manufacturing engineering",
      "role_code": "MFGENG",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "EBOM and MBOM revisions are approved before they are effective; a proposed revision is never used.",
      "gate_ok": false,
      "check": "No approved MBOM revision is effective on the order date.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 3,
      "step_name": "Released MBOM -> material & capacity plan",
      "from_role": "Manufacturing engineering",
      "to_role": "Planning",
      "role": "Planning",
      "role_code": "PLANNING",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Requirements are frozen from the MBOM at order release; planned load per work centre and month fits the available hours.",
      "gate_ok": null,
      "check": "No serial was allocated to this order, so there is no production record to link.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 4,
      "step_name": "Plan -> purchase / outside-processing / work orders",
      "from_role": "Planning",
      "to_role": "Procurement",
      "role": "Procurement",
      "role_code": "PROCUREMENT",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Only approved supplier parts are ordered; a work order uses the approved BOM and route of its order date.",
      "gate_ok": null,
      "check": "No serial was allocated to this order, so there is no production record to link.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 5,
      "step_name": "Receipts & inspections",
      "from_role": "Procurement",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Only the accepted quantity becomes a lot; rejected pieces go back to the supplier.",
      "gate_ok": null,
      "check": "No serial was allocated to this order, so there is no production record to link.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 6,
      "step_name": "Fabrication & assembly",
      "from_role": "Warehouse",
      "to_role": "Production",
      "role": "Production",
      "role_code": "PRODUCTION",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Issues only from received lots on a requirement line; each operation's input = the good output before it; every NC has a disposition.",
      "gate_ok": null,
      "check": "No serial was allocated to this order, so there is no production record to link.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 7,
      "step_name": "As-built",
      "from_role": "Production",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Each pump has every requirement line it reached; substitutes and concessions are approved.",
      "gate_ok": null,
      "check": "No serial was allocated to this order, so there is no production record to link.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 8,
      "step_name": "Final test & release",
      "from_role": "Quality",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "A pump is 'Released' only with a final Pass of every check, a passed pump head lot and no open NC of its order; otherwise 'Held'.",
      "gate_ok": null,
      "check": "No serial on this order.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 9,
      "step_name": "Finished stock",
      "from_role": "Warehouse",
      "to_role": "Sales / customer team",
      "role": "Sales / customer team",
      "role_code": "SALES",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Only 'Released' serials are stock that can be sold; held and scrapped pumps never are.",
      "gate_ok": null,
      "check": "No serial on this order.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 10,
      "step_name": "Allocation & packing",
      "from_role": "Sales / customer team",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Released serials only, released on or before the invoice date, first released first allocated, never one serial twice; units without a released serial are recorded as stock from before the simulated records.",
      "gate_ok": null,
      "check": "Not invoiced yet: nothing allocated.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 11,
      "step_name": "Shipment & delivery",
      "from_role": "Warehouse",
      "to_role": "Logistics",
      "role": "Logistics",
      "role_code": "LOGISTICS",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Only allocated units ship; shipped on the invoice day or up to 2 days after it; delivered after shipped, with a proof of delivery.",
      "gate_ok": null,
      "check": "Not invoiced yet: nothing shipped.",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 12,
      "step_name": "Customer invoice",
      "from_role": "Logistics",
      "to_role": "Finance",
      "role": "Finance",
      "role_code": "FINANCE",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Every invoice line belongs to one sales order line; margin = real revenue - calibrated cost of the shipped serials (simulated cost scaled to 70 % of the real price, OTS-13).",
      "gate_ok": null,
      "check": "Not invoiced yet.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 13,
      "step_name": "Returns / warranty feedback",
      "from_role": "Service",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "Credited units <= the units shipped to that customer on the original invoice; a quality claim gets a quality review, a repeated suspect item an engineering change request.",
      "gate_ok": null,
      "check": "No credit note on this order.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 14,
      "step_name": "Support loop: machine fault -> maintenance work order",
      "from_role": "Production",
      "to_role": "Maintenance",
      "role": "Maintenance",
      "role_code": "MAINTENANCE",
      "record_ids": [],
      "at": null,
      "at_end": null,
      "gate": "The machine goes back to production only after the corrective action is done and recorded.",
      "gate_ok": null,
      "check": "No machine fault while this order was made.",
      "data_basis": "Simulated",
      "real": false
    }
  ]
}
export const BLOCKED: OtsOrderView = blockedReply

// GET /api/order-to-sale/order?so=1 (two pump lines: pick one)
const candidatesReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "request": {
    "so": "1",
    "line": "",
    "invoice": "",
    "fy": ""
  },
  "candidates": [
    {
      "sales_order_line_id": 18,
      "so_number": 1,
      "so_financial_year": "2425",
      "order_date": "2024-04-02",
      "promised_date": "2024-04-12",
      "customer_id": 101,
      "customer_code": "C0101",
      "customer_name": "Synthetic Customer 101",
      "product_code": "FG01241",
      "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
      "so_line_status": "Open",
      "ordered_qty": 1.0,
      "unit_price_inr": 30000.0,
      "configuration": "VT-368-2C, 0.75 kW, 415V 50Hz, size S",
      "bom_revision": "MBOM-FG01241-A",
      "gate_status": "Passed",
      "invoice_lines": 0,
      "invoice_numbers": [],
      "invoiced_qty": 0.0,
      "first_invoice_date": null,
      "shipments": [],
      "shipped_at": null,
      "delivered_at": null,
      "delivery_status": "Not invoiced",
      "on_time": null,
      "days_late": null,
      "serial_units": 0,
      "no_serial_units": 0,
      "revenue_inr": 0.0,
      "covered_revenue_inr": 0.0,
      "simulated_cost_inr": 0.0,
      "calibrated_cost_inr": 0.0,
      "margin_inr": 0.0,
      "margin_pct": null,
      "credit_notes_inr": 0.0,
      "returned_units": 0.0
    },
    {
      "sales_order_line_id": 11,
      "so_number": 1,
      "so_financial_year": "2425",
      "order_date": "2024-04-02",
      "promised_date": "2024-04-12",
      "customer_id": 101,
      "customer_code": "C0101",
      "customer_name": "Synthetic Customer 101",
      "product_code": "FG00849",
      "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
      "so_line_status": "Closed",
      "ordered_qty": 3.0,
      "unit_price_inr": 30000.0,
      "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
      "bom_revision": "MBOM-FG00849-A",
      "gate_status": "Passed",
      "invoice_lines": 2,
      "invoice_numbers": ["INV/1", "INV/2"],
      "invoiced_qty": 3.0,
      "first_invoice_date": "2024-04-04",
      "shipments": ["SHP-00001", "SHP-00002"],
      "shipped_at": "2024-04-05T10:45:00",
      "delivered_at": "2024-04-08T10:26:00",
      "delivery_status": "Delivered",
      "on_time": true,
      "days_late": 0,
      "serial_units": 2,
      "no_serial_units": 1,
      "revenue_inr": 90000.0,
      "covered_revenue_inr": 60000.0,
      "simulated_cost_inr": 42000.0,
      "calibrated_cost_inr": 42000.0,
      "margin_inr": 18000.0,
      "margin_pct": 30.0,
      "credit_notes_inr": -30000.0,
      "returned_units": 1.0
    }
  ],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  },
  "order": null,
  "so_line": null,
  "customer": null,
  "configuration": null,
  "bom": null,
  "invoice_lines": [],
  "allocations": [],
  "serials": [],
  "serials_total": 0,
  "serials_truncated": false,
  "no_serial_units": 0,
  "no_serial_note": "Units without a serial were sold from stock made before the simulated production records start (mostly Apr - Jul 2024); they have no simulated cost and are left out of the margin.",
  "release": null,
  "production": {
    "available": false,
    "note": null,
    "orders": []
  },
  "made_parts": [],
  "featured_part": null,
  "bought_parts": [],
  "outside_processing": [],
  "capacity": [],
  "shipments": [],
  "credit_notes": [],
  "returns": [],
  "field_feedback": [],
  "margin": null,
  "maintenance": [],
  "chain": []
}
export const CANDIDATES: OtsOrderView = candidatesReply

// GET /api/order-to-sale/example
const exampleReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "request": {
    "so": "",
    "line": "11",
    "invoice": "",
    "fy": ""
  },
  "candidates": [],
  "definitions": {
    "link": "An invoice line belongs to the sales order line with the same SO number, SO date and pump (real keys); every in-scope invoice line finds exactly one.",
    "on_time": "On time = the SIMULATED delivery date is on or before the REAL promised date. The overview counts shipments (one per invoice, against the earliest promised date of its order lines); an order row compares its last delivery with its own promised date.",
    "margin": "Revenue = the REAL invoice line value before GST and freight. Covered revenue = revenue x units with a serial / units (units without a serial have no cost). Simulated cost = the cost per pump of each serial's production order (material + the operations of its order tree / good units). Calibrated cost = simulated cost x the pump's factor; factor = 0.70 x the real average price of the costed units / their average simulated cost. Margin = covered revenue - calibrated cost.",
    "gate": "A gate is the approval or acceptance rule that must hold before the next role works (sim_process_handoffs.gate); gate_ok says whether this order's records meet it (null = not reached / nothing to check).",
    "capacity": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
    "maintenance": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
    "allocation": "First released, first allocated: an invoice line takes the earliest released pumps of its product that were released on or before the invoice date and never allocated before. Held and scrapped pumps are never allocated."
  },
  "order": {
    "sales_order_line_id": 11,
    "so_number": 1,
    "so_financial_year": "2425",
    "order_date": "2024-04-02",
    "promised_date": "2024-04-12",
    "customer_id": 101,
    "customer_code": "C0101",
    "customer_name": "Synthetic Customer 101",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "so_line_status": "Closed",
    "ordered_qty": 3.0,
    "unit_price_inr": 30000.0,
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "bom_revision": "MBOM-FG00849-A",
    "gate_status": "Passed",
    "invoice_lines": 2,
    "invoice_numbers": ["INV/1", "INV/2"],
    "invoiced_qty": 3.0,
    "first_invoice_date": "2024-04-04",
    "shipments": ["SHP-00001", "SHP-00002"],
    "shipped_at": "2024-04-05T10:45:00",
    "delivered_at": "2024-04-08T10:26:00",
    "delivery_status": "Delivered",
    "on_time": true,
    "days_late": 0,
    "serial_units": 2,
    "no_serial_units": 1,
    "revenue_inr": 90000.0,
    "covered_revenue_inr": 60000.0,
    "simulated_cost_inr": 42000.0,
    "calibrated_cost_inr": 42000.0,
    "margin_inr": 18000.0,
    "margin_pct": 30.0,
    "credit_notes_inr": -30000.0,
    "returned_units": 1.0
  },
  "so_line": {
    "real": true,
    "sales_order_line_id": 11,
    "so_number": 1,
    "so_financial_year": "2425",
    "order_date": "2024-04-02",
    "promised_date": "2024-04-12",
    "customer_ref_no": "PO/11",
    "product_code": "FG00849",
    "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
    "quantity": 3.0,
    "unit_price_inr": 30000.0,
    "discount_pct": 0.0,
    "total_amount_inr": 90000.0,
    "status": "Closed"
  },
  "customer": {
    "customer_id": 101,
    "customer_code": "C0101",
    "customer_name": "Synthetic Customer 101"
  },
  "configuration": {
    "sales_order_line_id": 11,
    "series": "PR",
    "frame_no": "123",
    "suffix": "2C",
    "power_kw": 7.5,
    "voltage": "415V",
    "frequency": "50Hz",
    "size_class": "L",
    "configuration": "PR-123-2C, 7.5 kW, 415V 50Hz, size L",
    "ebom_revision": "EBOM-FG00849-A",
    "bom_revision": "MBOM-FG00849-A",
    "bom_approved_by": "Manufacturing engineer (synthetic)",
    "bom_approved_at": "2024-03-25",
    "gate_status": "Passed",
    "gate_note": "approved MBOM MBOM-FG00849-A effective 2024-04-01 - 2026-12-31 covers the order date",
    "gate_ok": true
  },
  "bom": {
    "available": true,
    "mbom": {
      "bom_id": "MBOM-FG00849-A",
      "bom_type": "MBOM",
      "revision": "A",
      "effective_from": "2024-04-01",
      "effective_to": "2026-12-31",
      "status": "Superseded",
      "approval_status": "Approved",
      "approved_by": "Manufacturing engineer (synthetic)",
      "approved_at": "2024-03-25",
      "used": true,
      "relation": "used",
      "note": "The approved revision effective on the order date."
    },
    "ebom": {
      "bom_id": "EBOM-FG00849-A",
      "bom_type": "EBOM",
      "revision": "A",
      "effective_from": "2024-04-01",
      "effective_to": "2026-12-31",
      "status": "Superseded",
      "approval_status": "Approved",
      "approved_by": "Design engineer (synthetic)",
      "approved_at": "2024-03-25",
      "used": true,
      "relation": "used",
      "note": "The approved revision effective on the order date."
    },
    "other_revisions": [
      {
        "bom_id": "EBOM-FG00849-B",
        "bom_type": "EBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Design engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      },
      {
        "bom_id": "MBOM-FG00849-C",
        "bom_type": "MBOM",
        "revision": "C",
        "effective_from": "2024-01-01",
        "effective_to": null,
        "status": "Proposed",
        "approval_status": "Proposed",
        "approved_by": null,
        "approved_at": null,
        "used": false,
        "relation": "proposed",
        "note": "Not approved for production (proposed), so it is never used."
      },
      {
        "bom_id": "MBOM-FG00849-B",
        "bom_type": "MBOM",
        "revision": "B",
        "effective_from": "2027-01-01",
        "effective_to": null,
        "status": "Released",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2026-12-25",
        "used": false,
        "relation": "later",
        "note": "Starts on 2027-01-01, after the order date."
      }
    ],
    "production_boms": [
      {
        "bom_id": "MBOM-FG00849-A",
        "bom_type": "MBOM",
        "revision": "A",
        "effective_from": "2024-04-01",
        "effective_to": "2026-12-31",
        "status": "Superseded",
        "approval_status": "Approved",
        "approved_by": "Manufacturing engineer (synthetic)",
        "approved_at": "2024-03-25",
        "used": true,
        "relation": "production",
        "note": "The revision the production order used (effective on its own order date)."
      }
    ]
  },
  "invoice_lines": [
    {
      "real": true,
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "so_number": 1,
      "so_date": "2024-04-02",
      "qty": 2.0,
      "revenue_inr": 60000.0,
      "sale_type": "Domestic",
      "shipment_no": "SHP-00002",
      "margin": {
        "qty": 2.0,
        "serial_units": 2,
        "no_serial_units": 0,
        "revenue_inr": 60000.0,
        "covered_revenue_inr": 60000.0,
        "simulated_cost_inr": 42000.0,
        "calibration_factor": 1.0,
        "calibrated_cost_inr": 42000.0,
        "margin_inr": 18000.0,
        "margin_pct": 30.0,
        "simulated_margin_inr": 18000.0,
        "simulated_margin_pct": 30.0,
        "cost_coverage_pct": 100.0,
        "credit_notes_inr": -30000.0,
        "math_ok": true,
        "problems": []
      }
    },
    {
      "real": true,
      "invoice_line_id": 201,
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "so_number": 1,
      "so_date": "2024-04-02",
      "qty": 1.0,
      "revenue_inr": 30000.0,
      "sale_type": "Domestic",
      "shipment_no": "SHP-00001",
      "margin": {
        "qty": 1.0,
        "serial_units": 0,
        "no_serial_units": 1,
        "revenue_inr": 30000.0,
        "covered_revenue_inr": 0.0,
        "simulated_cost_inr": 0.0,
        "calibration_factor": 1.0,
        "calibrated_cost_inr": 0.0,
        "margin_inr": 0.0,
        "margin_pct": null,
        "simulated_margin_inr": 0.0,
        "simulated_margin_pct": null,
        "cost_coverage_pct": 0.0,
        "credit_notes_inr": 0.0,
        "math_ok": true,
        "problems": []
      }
    }
  ],
  "allocations": [
    {
      "allocation_id": "ALC-000001",
      "invoice_line_id": 201,
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "allocation_kind": "From stock before the simulated records (no serial)",
      "serial_no": null,
      "qty": 1.0,
      "serial_released_at": null,
      "allocated_at": "2024-04-04T09:27:00",
      "shipment_no": "SHP-00001"
    },
    {
      "allocation_id": "ALC-000002",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "allocation_kind": "Released serial",
      "serial_no": "SN-TP-0001-001",
      "qty": 1.0,
      "serial_released_at": "2024-04-05T18:00:00",
      "allocated_at": "2024-04-06T12:13:00",
      "shipment_no": "SHP-00002"
    },
    {
      "allocation_id": "ALC-000003",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "allocation_kind": "Released serial",
      "serial_no": "SN-TP-0001-002",
      "qty": 1.0,
      "serial_released_at": "2024-04-05T18:00:00",
      "allocated_at": "2024-04-06T12:13:00",
      "shipment_no": "SHP-00002"
    }
  ],
  "serials": [
    {
      "serial_no": "SN-TP-0001-001",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "assembled_at": "2024-04-04T14:00:00",
      "released_at": "2024-04-05T18:00:00",
      "location_code": "03",
      "release_note": "released",
      "checks_passed": true,
      "allocation_id": "ALC-000002",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "shipment_no": "SHP-00002",
      "allocated_at": "2024-04-06T12:13:00",
      "pump_head_lot_no": "FL-TP-0001-SA",
      "motor_lot_no": "LOT-PP-MOT-0750-001",
      "motor_serial": "LOT-PP-MOT-0750-001-001",
      "as_built": [
        {
          "line": 1,
          "role": "Pump head",
          "component_item_code": "SA-TPH-123L",
          "description": null,
          "lot_no": "FL-TP-0001-SA",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": null,
          "deviation_no": null,
          "deviation_status": null
        },
        {
          "line": 2,
          "role": "Motor",
          "component_item_code": "PP-MOT",
          "description": "Motor",
          "lot_no": "LOT-PP-MOT-0750-001",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": "LOT-PP-MOT-0750-001-001",
          "deviation_no": null,
          "deviation_status": null
        }
      ],
      "links": {
        "serial": "/api/production/serial?serial=SN-TP-0001-001",
        "order": "/api/production/order?order=PO-TP-0001",
        "finished_lot": "/api/production/trace?lot=FL-TP-0001"
      }
    },
    {
      "serial_no": "SN-TP-0001-002",
      "order_no": "PO-TP-0001",
      "finished_lot_no": "FL-TP-0001",
      "item_code": "FG00849",
      "status": "Released",
      "assembled_at": "2024-04-04T14:00:00",
      "released_at": "2024-04-05T18:00:00",
      "location_code": "03",
      "release_note": "released",
      "checks_passed": true,
      "allocation_id": "ALC-000003",
      "invoice_line_id": 202,
      "invoice_number": "INV/2",
      "shipment_no": "SHP-00002",
      "allocated_at": "2024-04-06T12:13:00",
      "pump_head_lot_no": "FL-TP-0001-SA",
      "motor_lot_no": "LOT-PP-MOT-0750-001",
      "motor_serial": "LOT-PP-MOT-0750-001-002",
      "as_built": [
        {
          "line": 1,
          "role": "Pump head",
          "component_item_code": "SA-TPH-123L",
          "description": null,
          "lot_no": "FL-TP-0001-SA",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": null,
          "deviation_no": null,
          "deviation_status": null
        },
        {
          "line": 2,
          "role": "Motor",
          "component_item_code": "PP-MOT",
          "description": "Motor",
          "lot_no": "LOT-PP-MOT-0750-001",
          "qty": 1.0,
          "uom": "EA",
          "component_serial": "LOT-PP-MOT-0750-001-002",
          "deviation_no": null,
          "deviation_status": null
        }
      ],
      "links": {
        "serial": "/api/production/serial?serial=SN-TP-0001-002",
        "order": "/api/production/order?order=PO-TP-0001",
        "finished_lot": "/api/production/trace?lot=FL-TP-0001"
      }
    }
  ],
  "serials_total": 2,
  "serials_truncated": false,
  "no_serial_units": 1.0,
  "no_serial_note": "Units without a serial were sold from stock made before the simulated production records start (mostly Apr - Jul 2024); they have no simulated cost and are left out of the margin.",
  "release": {
    "serials": 2,
    "released": 2,
    "held": 0,
    "scrapped": 0,
    "all_released": true
  },
  "production": {
    "available": true,
    "note": null,
    "orders": [
      {
        "order_no": "PO-TP-0001",
        "item_code": "FG00849",
        "status": "Closed",
        "order_date": "2024-04-04",
        "released_at": "2024-04-03T06:00:00",
        "actual_start": "2024-04-03T08:00:00",
        "actual_finish": "2024-04-04T06:00:00",
        "planned_qty": 4.0,
        "good_qty": 4.0,
        "scrap_qty": 0.0,
        "bom_id": "MBOM-FG00849-A",
        "routing_id": "RT-FG00849",
        "source_document_no": "SI 7",
        "source_doc_row": 1,
        "serials": ["SN-TP-0001-001", "SN-TP-0001-002"],
        "tree": [
          {
            "order_no": "PO-TP-0001",
            "level": "Finished product",
            "item_code": "FG00849",
            "description": "Trochoid pump PR-123-2C",
            "parent_order_no": null,
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-FG00849-A",
            "lot_no": null,
            "actual_start": "2024-04-03T08:00:00",
            "actual_finish": "2024-04-04T06:00:00",
            "open_ncs": 0
          },
          {
            "order_no": "PO-TP-0001-CS",
            "level": "Machined component",
            "item_code": "MC-TPCS-RM0011",
            "description": "Casing, machined",
            "parent_order_no": "PO-TP-0001-SA",
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-MC-TPCS-RM0011-A",
            "lot_no": "FL-TP-0001-CS",
            "actual_start": "2024-04-01T08:00:00",
            "actual_finish": "2024-04-02T06:00:00",
            "open_ncs": 0
          },
          {
            "order_no": "PO-TP-0001-SA",
            "level": "Subassembly",
            "item_code": "SA-TPH-123L",
            "description": null,
            "parent_order_no": "PO-TP-0001",
            "status": "Closed",
            "good_qty": 4.0,
            "scrap_qty": 0.0,
            "bom_id": "MBOM-SA-TPH-123L-A",
            "lot_no": "FL-TP-0001-SA",
            "actual_start": "2024-04-02T08:00:00",
            "actual_finish": "2024-04-03T06:00:00",
            "open_ncs": 0
          }
        ],
        "ncs": 0,
        "open_ncs": [],
        "work_centres": ["ASSY-FIN", "CNC-MC01"],
        "links": {
          "order": "/api/production/order?order=PO-TP-0001"
        }
      }
    ]
  },
  "made_parts": [
    {
      "order_no": "PO-TP-0001-CS",
      "item_code": "MC-TPCS-RM0011",
      "description": "Casing, machined",
      "level": "Machined component",
      "lot_no": "FL-TP-0001-CS",
      "top_order_no": "PO-TP-0001",
      "featured": true,
      "raw_lots": [
        {
          "lot_no": "LOT-RM0011-001",
          "item_code": "RM0011",
          "description": null,
          "supplier_id": "SUP01",
          "supplier_name": "Synthetic Casting Supplier 01",
          "po_nos": [],
          "grn_nos": [],
          "osp_nos": ["OSP-00001"]
        }
      ],
      "operations": [
        {
          "log_id": "OL-000001",
          "op_no": 20,
          "work_centre_code": "CNC-MC01",
          "machine_id": "MC01",
          "setup_start": "2024-04-02T08:00:00",
          "run_end": "2024-04-02T10:30:00",
          "input_qty": 4.0,
          "good_qty": 4.0,
          "scrap_qty": 0.0,
          "downtime_min": 10.0
        }
      ],
      "links": {
        "order": "/api/production/order?order=PO-TP-0001-CS",
        "trace": "/api/production/trace?lot=FL-TP-0001-CS"
      }
    }
  ],
  "featured_part": "PO-TP-0001-CS",
  "bought_parts": [
    {
      "role": "Motor",
      "item_code": "PP-MOT",
      "description": "Motor",
      "lot_no": "LOT-PP-MOT-0750-001",
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Motor Supplier 03",
      "supplier_batch": "B1",
      "received_at": "2024-03-30T10:00:00",
      "certificate_doc": "MTC-LOT-PP-MOT-0750-001",
      "serials": 2,
      "component_serials": ["LOT-PP-MOT-0750-001-001", "LOT-PP-MOT-0750-001-002"],
      "supply": {
        "purchase_order_lines": [
          {
            "item_code": "PP-MOT-0750",
            "line_no": 1,
            "lot_no": "LOT-PP-MOT-0750-001",
            "order_date": "2024-02-15",
            "ordered_qty": 40.0,
            "po_kind": "Material",
            "po_no": "PO-SUP-00001",
            "vendor_id": "SUP03"
          }
        ],
        "goods_receipts": [
          {
            "accepted_qty": 40.0,
            "creates_lot": "Y",
            "grn_no": "GRN-00001",
            "item_code": "PP-MOT-0750",
            "lot_no": "LOT-PP-MOT-0750-001",
            "received_at": "2024-03-30T10:00:00"
          }
        ],
        "incoming_inspections": [
          {
            "grn_no": "GRN-00001",
            "inspection_no": "IQC-00001",
            "lot_no": "LOT-PP-MOT-0750-001",
            "rejected_qty": 0.0,
            "result": "Accepted"
          }
        ],
        "invoices": [
          {
            "amount_inr": 208000.0,
            "invoice_kind": "Material",
            "invoice_no": "SINV-00001",
            "lot_no": "LOT-PP-MOT-0750-001",
            "match_status": "Matched"
          }
        ]
      },
      "links": {
        "supply": "/api/supply/lot?lot=LOT-PP-MOT-0750-001"
      }
    }
  ],
  "outside_processing": [
    {
      "dispatch_doc": "DC-00001",
      "dispatched_at": "2024-03-10T09:00:00",
      "item_code": "RM0011",
      "lot_no": "LOT-RM0011-001",
      "operation": "Stress relieving",
      "osp_no": "OSP-00001",
      "osp_path": "Our material",
      "return_doc": "RDC-00001",
      "returned_at": "2024-03-16T09:00:00",
      "status": "Returned",
      "vendor_id": "SUB01",
      "vendor_name": "Synthetic Heat Treater 01",
      "used_in_lots": ["FL-TP-0001-CS"],
      "used_in_orders": ["PO-TP-0001-CS"],
      "links": {
        "supply": "/api/supply/lot?osp=OSP-00001"
      }
    }
  ],
  "capacity": [
    {
      "work_centre_code": "ASSY-FIN",
      "month": "2024-04",
      "available_hours": 416.0,
      "planned_load_hours": 2.0,
      "actual_load_hours": 2.92,
      "utilisation_pct": 0.48,
      "actual_utilisation_pct": 0.7,
      "over_capacity": false,
      "operations": 1,
      "this_order_operations": 1
    },
    {
      "work_centre_code": "CNC-MC01",
      "month": "2024-04",
      "available_hours": 416.0,
      "planned_load_hours": 5.0,
      "actual_load_hours": 5.83,
      "utilisation_pct": 1.2,
      "actual_utilisation_pct": 1.4,
      "over_capacity": false,
      "operations": 2,
      "this_order_operations": 1
    }
  ],
  "shipments": [
    {
      "shipment_no": "SHP-00001",
      "invoice_number": "INV/1",
      "invoice_date": "2024-04-04",
      "customer_id": 101,
      "sale_type": "Domestic",
      "invoice_lines": 1,
      "serial_units": 0,
      "no_serial_units": 1,
      "total_units": 1,
      "packed_at": "2024-04-04T09:27:00",
      "shipped_at": "2024-04-05T10:45:00",
      "carrier": "Synthetic Road Carrier 02",
      "transport_mode": "Road",
      "packing_list_doc": "PKL-00001",
      "delivery_proof_doc": "POD-00001",
      "delivered_at": "2024-04-08T10:26:00",
      "promised_date": "2024-04-12",
      "invoiced_by_promised": true,
      "on_time": true,
      "days_late": 0,
      "status": "Delivered",
      "line_promised_date": "2024-04-12",
      "on_time_for_this_line": true
    },
    {
      "shipment_no": "SHP-00002",
      "invoice_number": "INV/2",
      "invoice_date": "2024-04-06",
      "customer_id": 101,
      "sale_type": "Domestic",
      "invoice_lines": 1,
      "serial_units": 2,
      "no_serial_units": 0,
      "total_units": 2,
      "packed_at": "2024-04-06T12:13:00",
      "shipped_at": "2024-04-06T16:46:00",
      "carrier": "Synthetic Road Carrier 01",
      "transport_mode": "Road",
      "packing_list_doc": "PKL-00002",
      "delivery_proof_doc": "POD-00002",
      "delivered_at": "2024-04-08T10:00:00",
      "promised_date": "2024-04-12",
      "invoiced_by_promised": true,
      "on_time": true,
      "days_late": 0,
      "status": "Delivered",
      "line_promised_date": "2024-04-12",
      "on_time_for_this_line": true
    }
  ],
  "credit_notes": [
    {
      "real": true,
      "invoice_line_id": 301,
      "note_number": "CN/1",
      "note_date": "2024-05-20",
      "original_invoice_number": "INV/2",
      "qty": -1.0,
      "value_inr": -30000.0,
      "reason": "Rate difference / return - INV/2"
    }
  ],
  "returns": [
    {
      "return_id": "RET-00001",
      "credit_note_line_id": 301,
      "note_number": "CN/1",
      "note_date": "2024-05-20",
      "original_invoice_number": "INV/2",
      "original_invoice_line_id": 202,
      "customer_id": 101,
      "product_code": "FG00849",
      "serial_no": "SN-TP-0001-001",
      "qty": 1.0,
      "shipment_no": "SHP-00002",
      "reason": "Rate difference / return - INV/2",
      "credit_share_of_price_pct": 100.0,
      "kind": "Commercial return",
      "kind_rule": "commercial reason ('return'), no quality word, units credited at 100 % (>= 90 %) of the unit price",
      "link_basis": "Serial shipped on the original invoice, taken back (first shipped, first returned)"
    }
  ],
  "field_feedback": [],
  "margin": {
    "lines": 2,
    "qty": 3.0,
    "serial_units": 2,
    "no_serial_units": 1,
    "revenue_inr": 90000.0,
    "covered_revenue_inr": 60000.0,
    "simulated_cost_inr": 42000.0,
    "calibration_factor": 1.0,
    "calibrated_cost_inr": 42000.0,
    "margin_inr": 18000.0,
    "margin_pct": 30.0,
    "simulated_margin_inr": 18000.0,
    "simulated_margin_pct": 30.0,
    "cost_coverage_pct": 66.67,
    "credit_notes_inr": -30000.0,
    "math_ok": true,
    "problems": [],
    "math": "Revenue 90,000.00 INR (REAL); covered 60,000.00 INR; simulated cost 42,000.00 INR x factor 1 = calibrated cost 42,000.00 INR; margin 18,000.00 INR (30.0 %); uncalibrated margin 18,000.00 INR.",
    "calibration": {
      "product_code": "FG00849",
      "invoiced_units": 5.0,
      "avg_real_price_inr": 30000.0,
      "costed_units": 3,
      "costed_avg_price_inr": 30000.0,
      "simulated_cost_per_unit_inr": 21000.0,
      "target_share": 0.7,
      "calibration_factor": 1.0,
      "calibrated_cost_per_unit_inr": 21000.0,
      "note": "Calibrated: 70% of the real price 30,000.00 INR of 3 costed units / simulated 21,000.00 INR per pump = factor 1"
    }
  },
  "maintenance": [
    {
      "wo_no": "MWO-00001",
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "fault": "Operator alarm: tool wear 205 min",
      "action": "Tool replacement",
      "started_at": "2024-04-01T10:00:00",
      "finished_at": "2024-04-01T11:00:00",
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "this_order_operations": 1
    }
  ],
  "chain": [
    {
      "step_no": 1,
      "step_name": "Customer order -> configuration",
      "from_role": "Sales / customer team",
      "to_role": "Product engineering",
      "role": "Product engineering",
      "role_code": "PRODENG",
      "record_ids": ["SO 1 (FY 2425) line 11"],
      "at": "2024-04-02",
      "at_end": null,
      "gate": "The pump is a known variant (series, frame, kW, voltage) and an APPROVED production BOM revision is effective on the order date.",
      "gate_ok": true,
      "check": "approved MBOM MBOM-FG00849-A effective 2024-04-01 - 2026-12-31 covers the order date",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 2,
      "step_name": "Configuration -> released EBOM / MBOM",
      "from_role": "Product engineering",
      "to_role": "Manufacturing engineering",
      "role": "Manufacturing engineering",
      "role_code": "MFGENG",
      "record_ids": ["EBOM-FG00849-A", "MBOM-FG00849-A"],
      "at": "2024-03-25",
      "at_end": null,
      "gate": "EBOM and MBOM revisions are approved before they are effective; a proposed revision is never used.",
      "gate_ok": true,
      "check": "MBOM-FG00849-A Approved by Manufacturing engineer (synthetic) on 2024-03-25, effective 2024-04-01 - 2026-12-31",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 3,
      "step_name": "Released MBOM -> material & capacity plan",
      "from_role": "Manufacturing engineering",
      "to_role": "Planning",
      "role": "Planning",
      "role_code": "PLANNING",
      "record_ids": ["PO-TP-0001", "ASSY-FIN 2024-04", "CNC-MC01 2024-04"],
      "at": "2024-04-01",
      "at_end": null,
      "gate": "Requirements are frozen from the MBOM at order release; planned load per work centre and month fits the available hours.",
      "gate_ok": true,
      "check": "2 work-centre months, highest 1.2 % planned; none over capacity",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 4,
      "step_name": "Plan -> purchase / outside-processing / work orders",
      "from_role": "Planning",
      "to_role": "Procurement",
      "role": "Procurement",
      "role_code": "PROCUREMENT",
      "record_ids": ["PO-SUP-00001/1", "OSP-00001", "PO-TP-0001-CS"],
      "at": "2024-02-15",
      "at_end": null,
      "gate": "Only approved supplier parts are ordered; a work order uses the approved BOM and route of its order date.",
      "gate_ok": true,
      "check": "Production orders on approved BOM revisions",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 5,
      "step_name": "Receipts & inspections",
      "from_role": "Procurement",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["GRN-00001", "IQC-00001"],
      "at": "2024-03-30T10:00:00",
      "at_end": null,
      "gate": "Only the accepted quantity becomes a lot; rejected pieces go back to the supplier.",
      "gate_ok": true,
      "check": "1 incoming inspections of the bought parts: Accepted",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 6,
      "step_name": "Fabrication & assembly",
      "from_role": "Warehouse",
      "to_role": "Production",
      "role": "Production",
      "role_code": "PRODUCTION",
      "record_ids": ["PO-TP-0001", "PO-TP-0001-CS", "PO-TP-0001-SA"],
      "at": "2024-04-01T08:00:00",
      "at_end": "2024-04-04T06:00:00",
      "gate": "Issues only from received lots on a requirement line; each operation's input = the good output before it; every NC has a disposition.",
      "gate_ok": true,
      "check": "3 production orders, 0 not closed, 0 open NCs",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 7,
      "step_name": "As-built",
      "from_role": "Production",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["FL-TP-0001-SA", "LOT-PP-MOT-0750-001"],
      "at": "2024-04-04T14:00:00",
      "at_end": null,
      "gate": "Each pump has every requirement line it reached; substitutes and concessions are approved.",
      "gate_ok": true,
      "check": "4 as-built lines for 2 pumps; deviations not approved: none",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 8,
      "step_name": "Final test & release",
      "from_role": "Quality",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": ["SN-TP-0001-001", "SN-TP-0001-002"],
      "at": "2024-04-05T18:00:00",
      "at_end": null,
      "gate": "A pump is 'Released' only with a final Pass of every check, a passed pump head lot and no open NC of its order; otherwise 'Held'.",
      "gate_ok": true,
      "check": "2 of 2 pumps Released",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 9,
      "step_name": "Finished stock",
      "from_role": "Warehouse",
      "to_role": "Sales / customer team",
      "role": "Sales / customer team",
      "role_code": "SALES",
      "record_ids": ["FL-TP-0001", "warehouse 03"],
      "at": "2024-04-05T18:00:00",
      "at_end": null,
      "gate": "Only 'Released' serials are stock that can be sold; held and scrapped pumps never are.",
      "gate_ok": true,
      "check": "Only Released serials are stock that can be sold",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 10,
      "step_name": "Allocation & packing",
      "from_role": "Sales / customer team",
      "to_role": "Warehouse",
      "role": "Warehouse",
      "role_code": "WAREHOUSE",
      "record_ids": ["ALC-000001", "ALC-000002", "ALC-000003"],
      "at": "2024-04-04T09:27:00",
      "at_end": null,
      "gate": "Released serials only, released on or before the invoice date, first released first allocated, never one serial twice; units without a released serial are recorded as stock from before the simulated records.",
      "gate_ok": true,
      "check": "2 serials first released first allocated; 1 units from older stock (no serial)",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 11,
      "step_name": "Shipment & delivery",
      "from_role": "Warehouse",
      "to_role": "Logistics",
      "role": "Logistics",
      "role_code": "LOGISTICS",
      "record_ids": ["SHP-00001", "PKL-00001", "POD-00001", "SHP-00002", "PKL-00002", "POD-00002"],
      "at": "2024-04-05T10:45:00",
      "at_end": "2024-04-08T10:26:00",
      "gate": "Only allocated units ship; shipped on the invoice day or up to 2 days after it; delivered after shipped, with a proof of delivery.",
      "gate_ok": true,
      "check": "On time against the real promised date 2024-04-12 (3 units)",
      "data_basis": "Simulated",
      "real": false
    },
    {
      "step_no": 12,
      "step_name": "Customer invoice",
      "from_role": "Logistics",
      "to_role": "Finance",
      "role": "Finance",
      "role_code": "FINANCE",
      "record_ids": ["INV/1 line 201", "INV/2 line 202"],
      "at": "2024-04-04",
      "at_end": null,
      "gate": "Every invoice line belongs to one sales order line; margin = real revenue - calibrated cost of the shipped serials (simulated cost scaled to 70 % of the real price, OTS-13).",
      "gate_ok": true,
      "check": "Invoiced 3 of 3 ordered; Revenue 90,000.00 INR (REAL); covered 60,000.00 INR; simulated cost 42,000.00 INR x factor 1 = calibrated cost 42,000.00 INR; margin 18,000.00 INR (30.0 %); uncalibrated margin 18,000.00 INR.",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 13,
      "step_name": "Returns / warranty feedback",
      "from_role": "Service",
      "to_role": "Quality",
      "role": "Quality",
      "role_code": "QUALITY",
      "record_ids": ["CN/1", "RET-00001"],
      "at": "2024-05-20",
      "at_end": null,
      "gate": "Credited units <= the units shipped to that customer on the original invoice; a quality claim gets a quality review, a repeated suspect item an engineering change request.",
      "gate_ok": true,
      "check": "1 units credited of 3 shipped; kinds: Commercial return",
      "data_basis": "Real + simulated",
      "real": true
    },
    {
      "step_no": 14,
      "step_name": "Support loop: machine fault -> maintenance work order",
      "from_role": "Production",
      "to_role": "Maintenance",
      "role": "Maintenance",
      "role_code": "MAINTENANCE",
      "record_ids": ["MWO-00001"],
      "at": "2024-04-01T10:00:00",
      "at_end": null,
      "gate": "The machine goes back to production only after the corrective action is done and recorded.",
      "gate_ok": true,
      "check": "1 machine faults hit the operations of this order",
      "data_basis": "Simulated",
      "real": false
    }
  ],
  "example": {
    "found": true,
    "product_code": "FG00849",
    "invoice_line_id": 202,
    "sales_order_line_id": 11,
    "has_motor_supply": true,
    "has_outside_processing": true,
    "rule": "The first delivered invoice line of FG00849 whose units all have serials, whose pump's tree has a bought motor lot with supply records and a raw lot with an outside-processing order."
  }
}
export const EXAMPLE: OtsOrderView = exampleReply

// GET /api/order-to-sale/maintenance
const maintenanceReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "filters": {
    "machine": ""
  },
  "definition": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
  "machines": [
    {
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01"
    },
    {
      "machine_id": "MC03",
      "machine_name": "Machining Centre VMC-03"
    }
  ],
  "work_orders": [
    {
      "wo_no": "MWO-00001",
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "run_id": "R0001",
      "run_product_code": "FG00006",
      "fault_event_id": 1,
      "fault": "Operator alarm: tool wear 205 min",
      "action_event_id": 2,
      "action": "Tool replacement",
      "action_outcome": "Tool replaced",
      "started_at": "2024-04-01T10:00:00",
      "finished_at": "2024-04-01T11:00:00",
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "affected_window_end": "2024-04-08T10:00:00",
      "affected_operations": 1,
      "affected_orders": 1,
      "affected_good_qty": 4.0,
      "affected_scrap_qty": 0.0,
      "affected_downtime_min": 10,
      "affected_log_ids": ["OL-000001"],
      "production_note": "Used by the production routes (work centre CNC-MC01): CNC turning operations of the 7 days after the fault are linked",
      "spare_parts": ["SP-INS-01 Turning / milling insert set (synthetic spare) x 1"],
      "in_production_routes": true
    },
    {
      "wo_no": "MWO-00002",
      "machine_id": "MC03",
      "machine_name": "Machining Centre VMC-03",
      "work_centre_code": null,
      "run_id": "R0002",
      "run_product_code": "FG01484",
      "fault_event_id": 3,
      "fault": "Operator alarm: spindle power 10 kW",
      "action_event_id": 4,
      "action": "Drive service",
      "action_outcome": "Drive checked",
      "started_at": "2024-05-01T09:00:00",
      "finished_at": "2024-05-01T09:40:00",
      "downtime_min": 40,
      "spare_parts_cost_inr": 3050.0,
      "affected_window_end": "2024-05-08T09:00:00",
      "affected_operations": 0,
      "affected_orders": 0,
      "affected_good_qty": 0.0,
      "affected_scrap_qty": 0.0,
      "affected_downtime_min": 0,
      "affected_log_ids": [],
      "production_note": "Not used by the production routes: no production operations affected",
      "spare_parts": ["SP-DRV-01 Spindle drive fuse and contactor kit (synthetic spare) x 1", "SP-FLT-02 Drive cabinet fan filter (synthetic spare) x 1"],
      "in_production_routes": false
    }
  ],
  "totals": {
    "work_orders": 2,
    "machines": 2,
    "on_production_machines": 1,
    "downtime_min": 100,
    "spare_parts_cost_inr": 4850.0,
    "affected_operations": 1,
    "affected_orders": 1
  },
  "by_machine": [
    {
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "in_production_routes": true,
      "work_orders": 1,
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "affected_operations": 1
    },
    {
      "machine_id": "MC03",
      "machine_name": "Machining Centre VMC-03",
      "work_centre_code": null,
      "in_production_routes": false,
      "work_orders": 1,
      "downtime_min": 40,
      "spare_parts_cost_inr": 3050.0,
      "affected_operations": 0
    }
  ]
}
export const MAINTENANCE: OtsMaintenance = maintenanceReply

// GET /api/order-to-sale/maintenance?machine=MC01
const maintenancemc01Reply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "filters": {
    "machine": "MC01"
  },
  "definition": "One work order per machine fault (Machine Health demo): started at the fault, finished at the corrective action; spare parts and prices are fictional. Affected operations = production operations on the machine's work centre that start within 7 days of the fault.",
  "machines": [
    {
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01"
    },
    {
      "machine_id": "MC03",
      "machine_name": "Machining Centre VMC-03"
    }
  ],
  "work_orders": [
    {
      "wo_no": "MWO-00001",
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "run_id": "R0001",
      "run_product_code": "FG00006",
      "fault_event_id": 1,
      "fault": "Operator alarm: tool wear 205 min",
      "action_event_id": 2,
      "action": "Tool replacement",
      "action_outcome": "Tool replaced",
      "started_at": "2024-04-01T10:00:00",
      "finished_at": "2024-04-01T11:00:00",
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "affected_window_end": "2024-04-08T10:00:00",
      "affected_operations": 1,
      "affected_orders": 1,
      "affected_good_qty": 4.0,
      "affected_scrap_qty": 0.0,
      "affected_downtime_min": 10,
      "affected_log_ids": ["OL-000001"],
      "production_note": "Used by the production routes (work centre CNC-MC01): CNC turning operations of the 7 days after the fault are linked",
      "spare_parts": ["SP-INS-01 Turning / milling insert set (synthetic spare) x 1"],
      "in_production_routes": true
    }
  ],
  "totals": {
    "work_orders": 1,
    "machines": 1,
    "on_production_machines": 1,
    "downtime_min": 60,
    "spare_parts_cost_inr": 1800.0,
    "affected_operations": 1,
    "affected_orders": 1
  },
  "by_machine": [
    {
      "machine_id": "MC01",
      "machine_name": "CNC Lathe L-01",
      "work_centre_code": "CNC-MC01",
      "in_production_routes": true,
      "work_orders": 1,
      "downtime_min": 60,
      "spare_parts_cost_inr": 1800.0,
      "affected_operations": 1
    }
  ]
}
export const MAINTENANCE_MC01: OtsMaintenance = maintenancemc01Reply

// GET /api/order-to-sale/capacity
const capacityReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "filters": {
    "month": "",
    "work_centre": ""
  },
  "definition": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
  "months": ["2024-04", "2024-05"],
  "work_centres": [
    {
      "work_centre_code": "ASSY-FIN",
      "hours_per_day": 16.0
    },
    {
      "work_centre_code": "CNC-MC01",
      "hours_per_day": 16.0
    },
    {
      "work_centre_code": "TEST-RUN",
      "hours_per_day": 0.02
    }
  ],
  "rows": [
    {
      "work_centre_code": "ASSY-FIN",
      "month": "2024-04",
      "month_start": "2024-04-01",
      "month_end": "2024-04-30",
      "working_days": 26,
      "hours_per_day": 16.0,
      "available_hours": 416.0,
      "operations": 1,
      "planned_load_min": 120.0,
      "planned_load_hours": 2.0,
      "actual_load_hours": 2.92,
      "utilisation_pct": 0.48,
      "actual_utilisation_pct": 0.7,
      "over_capacity": false
    },
    {
      "work_centre_code": "CNC-MC01",
      "month": "2024-04",
      "month_start": "2024-04-01",
      "month_end": "2024-04-30",
      "working_days": 26,
      "hours_per_day": 16.0,
      "available_hours": 416.0,
      "operations": 2,
      "planned_load_min": 300.0,
      "planned_load_hours": 5.0,
      "actual_load_hours": 5.83,
      "utilisation_pct": 1.2,
      "actual_utilisation_pct": 1.4,
      "over_capacity": false
    },
    {
      "work_centre_code": "TEST-RUN",
      "month": "2024-04",
      "month_start": "2024-04-01",
      "month_end": "2024-04-30",
      "working_days": 26,
      "hours_per_day": 0.02,
      "available_hours": 0.52,
      "operations": 0,
      "planned_load_min": 0.0,
      "planned_load_hours": 0.0,
      "actual_load_hours": 0.0,
      "utilisation_pct": 0.0,
      "actual_utilisation_pct": 0.0,
      "over_capacity": false
    },
    {
      "work_centre_code": "ASSY-FIN",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 16.0,
      "available_hours": 432.0,
      "operations": 0,
      "planned_load_min": 0.0,
      "planned_load_hours": 0.0,
      "actual_load_hours": 0.0,
      "utilisation_pct": 0.0,
      "actual_utilisation_pct": 0.0,
      "over_capacity": false
    },
    {
      "work_centre_code": "CNC-MC01",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 16.0,
      "available_hours": 432.0,
      "operations": 0,
      "planned_load_min": 0.0,
      "planned_load_hours": 0.0,
      "actual_load_hours": 0.0,
      "utilisation_pct": 0.0,
      "actual_utilisation_pct": 0.0,
      "over_capacity": false
    },
    {
      "work_centre_code": "TEST-RUN",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 0.02,
      "available_hours": 0.54,
      "operations": 1,
      "planned_load_min": 70.0,
      "planned_load_hours": 1.17,
      "actual_load_hours": 2.92,
      "utilisation_pct": 216.67,
      "actual_utilisation_pct": 540.74,
      "over_capacity": true
    }
  ],
  "by_month": [
    {
      "month": "2024-04",
      "operations": 3,
      "planned_load_hours": 7.0,
      "available_hours": 832.52,
      "max_utilisation_pct": 1.2,
      "max_work_centre": "CNC-MC01",
      "over_capacity_centres": []
    },
    {
      "month": "2024-05",
      "operations": 1,
      "planned_load_hours": 1.17,
      "available_hours": 864.54,
      "max_utilisation_pct": 216.67,
      "max_work_centre": "TEST-RUN",
      "over_capacity_centres": ["TEST-RUN"]
    }
  ],
  "totals": {
    "rows": 6,
    "over_capacity": 1,
    "highest": {
      "work_centre_code": "TEST-RUN",
      "month": "2024-05",
      "utilisation_pct": 216.67,
      "actual_utilisation_pct": 540.74
    }
  }
}
export const CAPACITY: OtsCapacity = capacityReply

// GET /api/order-to-sale/capacity?month=2024-05
const capacitymayReply = {
  "ready": true,
  "synthetic": true,
  "error": null,
  "simulated_note": SIM_NOTE,
  "real_note": REAL_NOTE,
  "calibration_note": CAL_NOTE,
  "stock_date": "2026-10-31",
  "not_ready": null,
  "filters": {
    "month": "2024-05",
    "work_centre": ""
  },
  "definition": "Available hours = hours per day x Monday - Saturday days of the month (no holidays). Planned load = planned setup + run minutes of the operations whose setup starts in the month. Over capacity = planned load above the available hours.",
  "months": ["2024-04", "2024-05"],
  "work_centres": [
    {
      "work_centre_code": "ASSY-FIN",
      "hours_per_day": 16.0
    },
    {
      "work_centre_code": "CNC-MC01",
      "hours_per_day": 16.0
    },
    {
      "work_centre_code": "TEST-RUN",
      "hours_per_day": 0.02
    }
  ],
  "rows": [
    {
      "work_centre_code": "ASSY-FIN",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 16.0,
      "available_hours": 432.0,
      "operations": 0,
      "planned_load_min": 0.0,
      "planned_load_hours": 0.0,
      "actual_load_hours": 0.0,
      "utilisation_pct": 0.0,
      "actual_utilisation_pct": 0.0,
      "over_capacity": false
    },
    {
      "work_centre_code": "CNC-MC01",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 16.0,
      "available_hours": 432.0,
      "operations": 0,
      "planned_load_min": 0.0,
      "planned_load_hours": 0.0,
      "actual_load_hours": 0.0,
      "utilisation_pct": 0.0,
      "actual_utilisation_pct": 0.0,
      "over_capacity": false
    },
    {
      "work_centre_code": "TEST-RUN",
      "month": "2024-05",
      "month_start": "2024-05-01",
      "month_end": "2024-05-31",
      "working_days": 27,
      "hours_per_day": 0.02,
      "available_hours": 0.54,
      "operations": 1,
      "planned_load_min": 70.0,
      "planned_load_hours": 1.17,
      "actual_load_hours": 2.92,
      "utilisation_pct": 216.67,
      "actual_utilisation_pct": 540.74,
      "over_capacity": true
    }
  ],
  "by_month": [
    {
      "month": "2024-05",
      "operations": 1,
      "planned_load_hours": 1.17,
      "available_hours": 864.54,
      "max_utilisation_pct": 216.67,
      "max_work_centre": "TEST-RUN",
      "over_capacity_centres": ["TEST-RUN"]
    }
  ],
  "totals": {
    "rows": 3,
    "over_capacity": 1,
    "highest": {
      "work_centre_code": "TEST-RUN",
      "month": "2024-05",
      "utilisation_pct": 216.67,
      "actual_utilisation_pct": 540.74
    }
  }
}
export const CAPACITY_MAY: OtsCapacity = capacitymayReply
