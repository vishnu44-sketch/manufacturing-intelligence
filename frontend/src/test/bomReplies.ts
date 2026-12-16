// 15-Dec: replies of the bill-of-materials endpoints in their REAL shape - made by portal/bom.py from the fixture of
// portal/tests/test_bom_api.py (ml/bom_demo.py build() on the six pilot products, the two heat treaters and a few
// production records of FG00849: one order tree PO-TP-0001, its frozen lines, 3 serials, 4 as-built lines). Every row
// is synthetic demo data. Used by BomPage.test.tsx.
import type { BomChanges, BomProducts, BomReply } from '../bomTypes'

/** GET /api/bom/products - the six pilot products of three families. */
export const BOM_PRODUCTS: BomProducts = {
 "ready": true,
 "synthetic": true,
 "error": null,
 "note": "Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering changes, suppliers, lead times and quantities are project assumptions generated for the demonstration. They are not the engineering data of any real company or product.",
 "not_ready": null,
 "q": "",
 "total": 6,
 "shown": 6,
 "truncated": false,
 "families": [
  {
   "family_code": "CP",
   "family_name": "Coolant pump",
   "product_category": "Coolant pumps",
   "subassembly_name": "Pump end assembly",
   "products": 2
  },
  {
   "family_code": "HM",
   "family_name": "Hydraulic motor",
   "product_category": "Hydraulic motors",
   "subassembly_name": "Rotating group assembly",
   "products": 2
  },
  {
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "product_category": "Trochoid pumps",
   "subassembly_name": "Pump head assembly",
   "products": 2
  }
 ],
 "products": [
  {
   "product_code": "FG00653",
   "description": "Coolant pump CP-166-3A 7.5kW (415V 50Hz)",
   "family_code": "CP",
   "family_name": "Coolant pump",
   "series": "CP",
   "frame_no": 166,
   "suffix": "3A",
   "power_kw": 7.5,
   "size_class": "L",
   "subassembly_code": "SA-CPE-166L",
   "pilot": true,
   "revisions": {
    "ebom": 1,
    "mbom": 1,
    "approved": 2,
    "proposed": 0,
    "letters": [
     "A"
    ]
   },
   "released_revision": "A",
   "has_proposed": false
  },
  {
   "product_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "series": "PR",
   "frame_no": 123,
   "suffix": "2C",
   "power_kw": 7.5,
   "size_class": "L",
   "subassembly_code": "SA-TPH-123L",
   "pilot": true,
   "revisions": {
    "ebom": 3,
    "mbom": 3,
    "approved": 4,
    "proposed": 2,
    "letters": [
     "A",
     "B",
     "C"
    ]
   },
   "released_revision": "B",
   "has_proposed": true
  },
  {
   "product_code": "FG01241",
   "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "series": "VT",
   "frame_no": 368,
   "suffix": "2C",
   "power_kw": 0.75,
   "size_class": "S",
   "subassembly_code": "SA-TPH-368S",
   "pilot": true,
   "revisions": {
    "ebom": 2,
    "mbom": 2,
    "approved": 4,
    "proposed": 0,
    "letters": [
     "A",
     "B"
    ]
   },
   "released_revision": "B",
   "has_proposed": false
  },
  {
   "product_code": "FG01581",
   "description": "Coolant pump CP-594-3A 0.4kW (415V 50Hz)",
   "family_code": "CP",
   "family_name": "Coolant pump",
   "series": "CP",
   "frame_no": 594,
   "suffix": "3A",
   "power_kw": 0.4,
   "size_class": "S",
   "subassembly_code": "SA-CPE-594S",
   "pilot": true,
   "revisions": {
    "ebom": 1,
    "mbom": 1,
    "approved": 2,
    "proposed": 0,
    "letters": [
     "A"
    ]
   },
   "released_revision": "A",
   "has_proposed": false
  },
  {
   "product_code": "FG02344",
   "description": "Hydraulic motor TX-123-2C 3.7kW (415V 50Hz)",
   "family_code": "HM",
   "family_name": "Hydraulic motor",
   "series": "TX",
   "frame_no": 123,
   "suffix": "2C",
   "power_kw": 3.7,
   "size_class": "L",
   "subassembly_code": "SA-HMR-123L",
   "pilot": true,
   "revisions": {
    "ebom": 1,
    "mbom": 1,
    "approved": 2,
    "proposed": 0,
    "letters": [
     "A"
    ]
   },
   "released_revision": "A",
   "has_proposed": false
  },
  {
   "product_code": "FG02485",
   "description": "Hydraulic motor HM-294-3A 1.5kW (415V 50Hz)",
   "family_code": "HM",
   "family_name": "Hydraulic motor",
   "series": "HM",
   "frame_no": 294,
   "suffix": "3A",
   "power_kw": 1.5,
   "size_class": "M",
   "subassembly_code": "SA-HMR-294M",
   "pilot": true,
   "revisions": {
    "ebom": 1,
    "mbom": 1,
    "approved": 2,
    "proposed": 0,
    "letters": [
     "A"
    ]
   },
   "released_revision": "A",
   "has_proposed": false
  }
 ]
}

/** GET /api/bom/products?q=Trochoid+pump - one family. */
export const BOM_PRODUCTS_TP: BomProducts = {
 "ready": true,
 "synthetic": true,
 "error": null,
 "note": "Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering changes, suppliers, lead times and quantities are project assumptions generated for the demonstration. They are not the engineering data of any real company or product.",
 "not_ready": null,
 "q": "Trochoid pump",
 "total": 2,
 "shown": 2,
 "truncated": false,
 "families": [
  {
   "family_code": "CP",
   "family_name": "Coolant pump",
   "product_category": "Coolant pumps",
   "subassembly_name": "Pump end assembly",
   "products": 0
  },
  {
   "family_code": "HM",
   "family_name": "Hydraulic motor",
   "product_category": "Hydraulic motors",
   "subassembly_name": "Rotating group assembly",
   "products": 0
  },
  {
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "product_category": "Trochoid pumps",
   "subassembly_name": "Pump head assembly",
   "products": 2
  }
 ],
 "products": [
  {
   "product_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "series": "PR",
   "frame_no": 123,
   "suffix": "2C",
   "power_kw": 7.5,
   "size_class": "L",
   "subassembly_code": "SA-TPH-123L",
   "pilot": true,
   "revisions": {
    "ebom": 3,
    "mbom": 3,
    "approved": 4,
    "proposed": 2,
    "letters": [
     "A",
     "B",
     "C"
    ]
   },
   "released_revision": "B",
   "has_proposed": true
  },
  {
   "product_code": "FG01241",
   "description": "Trochoid pump VT-368-2C 0.75kW (415V 50Hz)",
   "family_code": "TP",
   "family_name": "Trochoid pump",
   "series": "VT",
   "frame_no": 368,
   "suffix": "2C",
   "power_kw": 0.75,
   "size_class": "S",
   "subassembly_code": "SA-TPH-368S",
   "pilot": true,
   "revisions": {
    "ebom": 2,
    "mbom": 2,
    "approved": 4,
    "proposed": 0,
    "letters": [
     "A",
     "B"
    ]
   },
   "released_revision": "B",
   "has_proposed": false
  }
 ]
}

/** GET /api/bom?product=FG00849 - on 2026-12-15 for 1: revision A used, B approved for 2027, C proposed (never used). */
export const BOM: BomReply = {
 "ready": true,
 "synthetic": true,
 "error": null,
 "note": "Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering changes, suppliers, lead times and quantities are project assumptions generated for the demonstration. They are not the engineering data of any real company or product.",
 "not_ready": null,
 "request": {
  "product": "FG00849",
  "date": "2026-12-15",
  "qty": 1.0,
  "order": null
 },
 "product": {
  "product_code": "FG00849",
  "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
  "family_code": "TP",
  "family_name": "Trochoid pump",
  "series": "PR",
  "frame_no": 123,
  "suffix": "2C",
  "power_kw": 7.5,
  "size_class": "L",
  "subassembly_code": "SA-TPH-123L",
  "pilot": true
 },
 "counts": {
  "bom_structures": {
   "total": 12,
   "ebom": 4,
   "mbom": 8,
   "approved": 10,
   "proposed": 2,
   "by_level": [
    {
     "level": "finished",
     "label": "Finished product",
     "items": 1,
     "total": 6,
     "ebom": 3,
     "mbom": 3,
     "approved": 4,
     "proposed": 2
    },
    {
     "level": "subassembly",
     "label": "Subassembly",
     "items": 1,
     "total": 2,
     "ebom": 1,
     "mbom": 1,
     "approved": 2,
     "proposed": 0
    },
    {
     "level": "machined",
     "label": "Machined component",
     "items": 4,
     "total": 4,
     "ebom": 0,
     "mbom": 4,
     "approved": 4,
     "proposed": 0
    }
   ],
   "note": "BOM headers (one per parent item, BOM type and revision) of every made item under the product, over all revisions. A machined component has a manufacturing BOM only."
  },
  "stage_views": [
   {
    "key": "design_bom",
    "name": "Design BOM",
    "kind": "Defined",
    "source": "sim_ebom_lines",
    "has_data": true,
    "rows": 12,
    "note": "As designed (EBOM), the approved revisions effective on the date: no raw stock, consumables, packaging or scrap."
   },
   {
    "key": "raw_material_requirements",
    "name": "Raw-material requirements",
    "kind": "Calculated",
    "source": "sim_mbom_lines",
    "has_data": true,
    "rows": 4,
    "note": "The raw stock the machined parts need, worked out from their MBOM lines."
   },
   {
    "key": "sourcing_requirements",
    "name": "Sourcing requirements",
    "kind": "Calculated",
    "source": "sim_mbom_lines + sim_items + sim_item_planning",
    "has_data": true,
    "rows": 14,
    "note": "The bought items of the explosion, grouped by supply path."
   },
   {
    "key": "manufacturing_bom",
    "name": "Manufacturing BOM",
    "kind": "Defined",
    "source": "sim_mbom_lines",
    "has_data": true,
    "rows": 19,
    "note": "What production uses (MBOM), with scrap, raw stock, consumables and packaging."
   },
   {
    "key": "production_order_bom",
    "name": "Production-order BOM",
    "kind": "Recorded",
    "source": "sim_order_requirements",
    "has_data": true,
    "rows": 7,
    "note": "The MBOM lines frozen on each production order of the product when it was released."
   },
   {
    "key": "as_built_bom",
    "name": "As-built BOM",
    "kind": "Recorded",
    "source": "sim_as_built_lines",
    "has_data": true,
    "rows": 4,
    "note": "What each finished pump serial consumed, lot by lot."
   }
  ],
  "instances": {
   "production_orders": 3,
   "orders_by_level": {
    "finished": 1,
    "subassembly": 1,
    "machined": 1
   },
   "orders_by_bom": [
    {
     "bom_id": "MBOM-FG00849-A",
     "revision": "A",
     "level": "finished",
     "orders": 1,
     "planned_qty": 10
    },
    {
     "bom_id": "MBOM-SA-TPH-123L-A",
     "revision": "A",
     "level": "subassembly",
     "orders": 1,
     "planned_qty": 10
    },
    {
     "bom_id": "MBOM-MC-TPCS-RM0011-A",
     "revision": "A",
     "level": "machined",
     "orders": 1,
     "planned_qty": 10
    }
   ],
   "first_order_date": "2024-05-10",
   "last_order_date": "2024-05-10",
   "requirement_lines": 7,
   "serials": 3,
   "serials_by_status": {
    "Released": 2,
    "Scrapped": 1
   },
   "as_built_lines": 4,
   "missing_tables": [],
   "note": "Instances are the simulated production records (ml/production_demo.py): orders, the BOM lines frozen on each order, the serials of the finished pumps and what each one consumed."
  }
 },
 "ebom": {
  "bom_id": "EBOM-FG00849-A",
  "revision": "A",
  "tree": {
   "item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "item_type": "Finished product",
   "make_or_buy": "Make",
   "supply_policy": "Assemble",
   "uom": "EA",
   "std_cost_inr": null,
   "line": null,
   "qty_per_product": 1.0,
   "qty": 1.0,
   "bom": {
    "bom_id": "EBOM-FG00849-A",
    "bom_type": "EBOM",
    "revision": "A",
    "status": "Superseded",
    "approval_status": "Approved",
    "effective_from": "2024-04-01",
    "effective_to": "2026-12-31",
    "change_no": "ECN-0001"
   },
   "note": null,
   "children": [
    {
     "item_code": "SA-TPH-123L",
     "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
     "item_type": "Subassembly",
     "make_or_buy": "Make",
     "supply_policy": "Assemble",
     "uom": "EA",
     "std_cost_inr": 3066.14,
     "line": {
      "bom_id": "EBOM-FG00849-A",
      "line_no": 10,
      "role": "Pump head",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": null,
      "gross_qty_per": null,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": {
      "bom_id": "EBOM-SA-TPH-123L-A",
      "bom_type": "EBOM",
      "revision": "A",
      "status": "Released",
      "approval_status": "Approved",
      "effective_from": "2024-04-01",
      "effective_to": null,
      "change_no": "ECN-0001"
     },
     "note": null,
     "children": [
      {
       "item_code": "MC-TPCS-RM0011",
       "description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 423.33,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 10,
        "role": "Casing",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": "One designed part: the design BOM does not go below it.",
       "children": []
      },
      {
       "item_code": "MC-TPRT-RM0008",
       "description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 424.32,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 20,
        "role": "Rotor set",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": "One designed part: the design BOM does not go below it.",
       "children": []
      },
      {
       "item_code": "MC-TPSH-RM0014",
       "description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 422.28,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 30,
        "role": "Shaft",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": "One designed part: the design BOM does not go below it.",
       "children": []
      },
      {
       "item_code": "MC-TPCV-RM0009",
       "description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 417.18,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 40,
        "role": "Cover plate",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": "One designed part: the design BOM does not go below it.",
       "children": []
      },
      {
       "item_code": "RM0015",
       "description": "Seal kit SUS304 type 15",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "EA",
       "std_cost_inr": 415.0,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 50,
        "role": "Seal",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": null,
       "children": []
      },
      {
       "item_code": "PP-BRG-L",
       "description": "Ball bearing, large frame (synthetic item)",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "EA",
       "std_cost_inr": 420.0,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 60,
        "role": "Bearing",
        "qty_per": 2.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 2.0,
       "qty": 2.0,
       "bom": null,
       "note": null,
       "children": []
      },
      {
       "item_code": "PP-FKH-L",
       "description": "Fastener kit, assembly, large frame (synthetic item)",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "SET",
       "std_cost_inr": 120.0,
       "line": {
        "bom_id": "EBOM-SA-TPH-123L-A",
        "line_no": 70,
        "role": "Assembly fasteners",
        "qty_per": 1.0,
        "uom": "SET",
        "unit_factor": 1.0,
        "scrap_pct": null,
        "gross_qty_per": null,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": null,
       "children": []
      }
     ]
    },
    {
     "item_code": "PP-MOT-0750",
     "description": "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 26500.0,
     "line": {
      "bom_id": "EBOM-FG00849-A",
      "line_no": 20,
      "role": "Motor",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": null,
      "gross_qty_per": null,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-CPL-L",
     "description": "Shaft coupling, large frame (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 760.0,
     "line": {
      "bom_id": "EBOM-FG00849-A",
      "line_no": 30,
      "role": "Coupling",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": null,
      "gross_qty_per": null,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-FKM-L",
     "description": "Fastener kit, mounting, large frame (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "SET",
     "std_cost_inr": 90.0,
     "line": {
      "bom_id": "EBOM-FG00849-A",
      "line_no": 40,
      "role": "Mounting fasteners",
      "qty_per": 1.0,
      "uom": "SET",
      "unit_factor": 1.0,
      "scrap_pct": null,
      "gross_qty_per": null,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-NPL-01",
     "description": "Nameplate, blank (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 18.0,
     "line": {
      "bom_id": "EBOM-FG00849-A",
      "line_no": 50,
      "role": "Nameplate",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": null,
      "gross_qty_per": null,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    }
   ]
  }
 },
 "mbom": {
  "bom_id": "MBOM-FG00849-A",
  "revision": "A",
  "tree": {
   "item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "item_type": "Finished product",
   "make_or_buy": "Make",
   "supply_policy": "Assemble",
   "uom": "EA",
   "std_cost_inr": null,
   "line": null,
   "qty_per_product": 1.0,
   "qty": 1.0,
   "bom": {
    "bom_id": "MBOM-FG00849-A",
    "bom_type": "MBOM",
    "revision": "A",
    "status": "Superseded",
    "approval_status": "Approved",
    "effective_from": "2024-04-01",
    "effective_to": "2026-12-31",
    "change_no": "ECN-0001"
   },
   "note": null,
   "children": [
    {
     "item_code": "SA-TPH-123L",
     "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
     "item_type": "Subassembly",
     "make_or_buy": "Make",
     "supply_policy": "Assemble",
     "uom": "EA",
     "std_cost_inr": 3066.14,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 10,
      "role": "Pump head",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 0.0,
      "gross_qty_per": 1.0,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": {
      "bom_id": "MBOM-SA-TPH-123L-A",
      "bom_type": "MBOM",
      "revision": "A",
      "status": "Released",
      "approval_status": "Approved",
      "effective_from": "2024-04-01",
      "effective_to": null,
      "change_no": "ECN-0001"
     },
     "note": null,
     "children": [
      {
       "item_code": "MC-TPCS-RM0011",
       "description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 423.33,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 10,
        "role": "Casing",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 1.0,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": {
        "bom_id": "MBOM-MC-TPCS-RM0011-A",
        "bom_type": "MBOM",
        "revision": "A",
        "status": "Released",
        "approval_status": "Approved",
        "effective_from": "2024-04-01",
        "effective_to": null,
        "change_no": "ECN-0001"
       },
       "note": null,
       "children": [
        {
         "item_code": "RM0011",
         "description": "Casing FC200 type 11",
         "item_type": "Raw stock",
         "make_or_buy": "Buy",
         "supply_policy": "Buy + outside process",
         "uom": "EA",
         "std_cost_inr": 411.0,
         "line": {
          "bom_id": "MBOM-MC-TPCS-RM0011-A",
          "line_no": 10,
          "role": "Raw stock of Casing",
          "qty_per": 1.0,
          "uom": "EA",
          "unit_factor": 1.0,
          "scrap_pct": 3.0,
          "gross_qty_per": 1.03,
          "has_substitute": false,
          "substitutes": []
         },
         "qty_per_product": 1.03,
         "qty": 1.03,
         "bom": null,
         "note": null,
         "children": []
        }
       ]
      },
      {
       "item_code": "MC-TPRT-RM0008",
       "description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 424.32,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 20,
        "role": "Rotor set",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 1.0,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": {
        "bom_id": "MBOM-MC-TPRT-RM0008-A",
        "bom_type": "MBOM",
        "revision": "A",
        "status": "Released",
        "approval_status": "Approved",
        "effective_from": "2024-04-01",
        "effective_to": null,
        "change_no": "ECN-0001"
       },
       "note": null,
       "children": [
        {
         "item_code": "RM0008",
         "description": "Rotor SPCC type 8",
         "item_type": "Raw stock",
         "make_or_buy": "Buy",
         "supply_policy": "Buy",
         "uom": "EA",
         "std_cost_inr": 408.0,
         "line": {
          "bom_id": "MBOM-MC-TPRT-RM0008-A",
          "line_no": 10,
          "role": "Raw stock of Rotor set",
          "qty_per": 1.0,
          "uom": "EA",
          "unit_factor": 1.0,
          "scrap_pct": 4.0,
          "gross_qty_per": 1.04,
          "has_substitute": true,
          "substitutes": [
           {
            "item_code": "RM0001",
            "ratio": 1.0
           }
          ]
         },
         "qty_per_product": 1.04,
         "qty": 1.04,
         "bom": null,
         "note": null,
         "children": []
        }
       ]
      },
      {
       "item_code": "MC-TPSH-RM0014",
       "description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 422.28,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 30,
        "role": "Shaft",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 1.0,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": {
        "bom_id": "MBOM-MC-TPSH-RM0014-A",
        "bom_type": "MBOM",
        "revision": "A",
        "status": "Released",
        "approval_status": "Approved",
        "effective_from": "2024-04-01",
        "effective_to": null,
        "change_no": "ECN-0001"
       },
       "note": null,
       "children": [
        {
         "item_code": "RM0014",
         "description": "Shaft FC200 type 14",
         "item_type": "Raw stock",
         "make_or_buy": "Buy",
         "supply_policy": "Buy, direct to subcontractor",
         "uom": "EA",
         "std_cost_inr": 414.0,
         "line": {
          "bom_id": "MBOM-MC-TPSH-RM0014-A",
          "line_no": 10,
          "role": "Raw stock of Shaft",
          "qty_per": 1.0,
          "uom": "EA",
          "unit_factor": 1.0,
          "scrap_pct": 2.0,
          "gross_qty_per": 1.02,
          "has_substitute": false,
          "substitutes": []
         },
         "qty_per_product": 1.02,
         "qty": 1.02,
         "bom": null,
         "note": null,
         "children": []
        }
       ]
      },
      {
       "item_code": "MC-TPCV-RM0009",
       "description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
       "item_type": "Machined component",
       "make_or_buy": "Make",
       "supply_policy": "Make",
       "uom": "EA",
       "std_cost_inr": 417.18,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 40,
        "role": "Cover plate",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 1.0,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": {
        "bom_id": "MBOM-MC-TPCV-RM0009-A",
        "bom_type": "MBOM",
        "revision": "A",
        "status": "Released",
        "approval_status": "Approved",
        "effective_from": "2024-04-01",
        "effective_to": null,
        "change_no": "ECN-0001"
       },
       "note": null,
       "children": [
        {
         "item_code": "RM0009",
         "description": "Cover plate SUS304 type 9",
         "item_type": "Raw stock",
         "make_or_buy": "Buy",
         "supply_policy": "Buy",
         "uom": "EA",
         "std_cost_inr": 409.0,
         "line": {
          "bom_id": "MBOM-MC-TPCV-RM0009-A",
          "line_no": 10,
          "role": "Raw stock of Cover plate",
          "qty_per": 1.0,
          "uom": "EA",
          "unit_factor": 1.0,
          "scrap_pct": 2.0,
          "gross_qty_per": 1.02,
          "has_substitute": false,
          "substitutes": []
         },
         "qty_per_product": 1.02,
         "qty": 1.02,
         "bom": null,
         "note": null,
         "children": []
        }
       ]
      },
      {
       "item_code": "RM0015",
       "description": "Seal kit SUS304 type 15",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "EA",
       "std_cost_inr": 415.0,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 50,
        "role": "Seal",
        "qty_per": 1.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 1.0,
        "has_substitute": true,
        "substitutes": [
         {
          "item_code": "RM0013",
          "ratio": 1.0
         }
        ]
       },
       "qty_per_product": 1.0,
       "qty": 1.0,
       "bom": null,
       "note": null,
       "children": []
      },
      {
       "item_code": "PP-BRG-L",
       "description": "Ball bearing, large frame (synthetic item)",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "EA",
       "std_cost_inr": 420.0,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 60,
        "role": "Bearing",
        "qty_per": 2.0,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 0.0,
        "gross_qty_per": 2.0,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 2.0,
       "qty": 2.0,
       "bom": null,
       "note": null,
       "children": []
      },
      {
       "item_code": "PP-FKH-L",
       "description": "Fastener kit, assembly, large frame (synthetic item)",
       "item_type": "Purchased part",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "SET",
       "std_cost_inr": 120.0,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 70,
        "role": "Assembly fasteners",
        "qty_per": 1.0,
        "uom": "SET",
        "unit_factor": 1.0,
        "scrap_pct": 1.0,
        "gross_qty_per": 1.01,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 1.01,
       "qty": 1.01,
       "bom": null,
       "note": null,
       "children": []
      },
      {
       "item_code": "CO00007",
       "description": "Grease 7",
       "item_type": "Consumable",
       "make_or_buy": "Buy",
       "supply_policy": "Buy",
       "uom": "EA",
       "std_cost_inr": 90.0,
       "line": {
        "bom_id": "MBOM-SA-TPH-123L-A",
        "line_no": 80,
        "role": "Assembly grease",
        "qty_per": 0.03,
        "uom": "EA",
        "unit_factor": 1.0,
        "scrap_pct": 5.0,
        "gross_qty_per": 0.0315,
        "has_substitute": false,
        "substitutes": []
       },
       "qty_per_product": 0.0315,
       "qty": 0.0315,
       "bom": null,
       "note": null,
       "children": []
      }
     ]
    },
    {
     "item_code": "PP-MOT-0750",
     "description": "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 26500.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 20,
      "role": "Motor",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 0.0,
      "gross_qty_per": 1.0,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-CPL-L",
     "description": "Shaft coupling, large frame (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 760.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 30,
      "role": "Coupling",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 0.0,
      "gross_qty_per": 1.0,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.0,
     "qty": 1.0,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-FKM-L",
     "description": "Fastener kit, mounting, large frame (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "SET",
     "std_cost_inr": 90.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 40,
      "role": "Mounting fasteners",
      "qty_per": 1.0,
      "uom": "SET",
      "unit_factor": 1.0,
      "scrap_pct": 1.0,
      "gross_qty_per": 1.01,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.01,
     "qty": 1.01,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-NPL-01",
     "description": "Nameplate, blank (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 18.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 50,
      "role": "Nameplate",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 1.0,
      "gross_qty_per": 1.01,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.01,
     "qty": 1.01,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "PP-CTN-L",
     "description": "Carton box, large (synthetic item)",
     "item_type": "Purchased part",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 180.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 60,
      "role": "Carton",
      "qty_per": 1.0,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 2.0,
      "gross_qty_per": 1.02,
      "has_substitute": false,
      "substitutes": []
     },
     "qty_per_product": 1.02,
     "qty": 1.02,
     "bom": null,
     "note": null,
     "children": []
    },
    {
     "item_code": "CO00001",
     "description": "Packing tape 1",
     "item_type": "Consumable",
     "make_or_buy": "Buy",
     "supply_policy": "Buy",
     "uom": "EA",
     "std_cost_inr": 90.0,
     "line": {
      "bom_id": "MBOM-FG00849-A",
      "line_no": 70,
      "role": "Packing tape",
      "qty_per": 0.08,
      "uom": "EA",
      "unit_factor": 1.0,
      "scrap_pct": 5.0,
      "gross_qty_per": 0.084,
      "has_substitute": true,
      "substitutes": [
       {
        "item_code": "CO00004",
        "ratio": 1.0
       }
      ]
     },
     "qty_per_product": 0.084,
     "qty": 0.084,
     "bom": null,
     "note": null,
     "children": []
    }
   ]
  }
 },
 "revisions": [
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "EBOM",
   "bom_id": "EBOM-FG00849-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": "2026-12-31",
   "status": "Superseded",
   "approval_status": "Approved",
   "approved_by": "Design engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "EBOM",
   "bom_id": "EBOM-FG00849-B",
   "revision": "B",
   "effective_from": "2027-01-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Design engineer (synthetic)",
   "approved_at": "2026-11-20",
   "change_no": "ECN-0002",
   "change_title": "Second mounting fastener kit on every trochoid pump (revision B)",
   "change_note": "Second mounting fastener kit for the added base plate (project assumption).",
   "used": false,
   "use_note": "Approved, not effective on 2026-12-15"
  },
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "EBOM",
   "bom_id": "EBOM-FG00849-C",
   "revision": "C",
   "effective_from": "2027-04-01",
   "effective_to": null,
   "status": "Proposed",
   "approval_status": "Proposed",
   "approved_by": null,
   "approved_at": null,
   "change_no": "ECN-0003",
   "change_title": "Spacer coupling on trochoid pump PR-123-2C 7.5kW (revision C, proposed)",
   "change_note": "Spacer coupling instead of the plain shaft coupling (proposed, not approved: never used).",
   "used": false,
   "use_note": "Not used: proposed, waiting for approval"
  },
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "MBOM",
   "bom_id": "MBOM-FG00849-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": "2026-12-31",
   "status": "Superseded",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "MBOM",
   "bom_id": "MBOM-FG00849-B",
   "revision": "B",
   "effective_from": "2027-01-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2026-11-20",
   "change_no": "ECN-0002",
   "change_title": "Second mounting fastener kit on every trochoid pump (revision B)",
   "change_note": "Second mounting fastener kit for the added base plate (project assumption).",
   "used": false,
   "use_note": "Approved, not effective on 2026-12-15"
  },
  {
   "parent_item_code": "FG00849",
   "description": "Trochoid pump PR-123-2C 7.5kW (415V 50Hz)",
   "level": "finished",
   "bom_type": "MBOM",
   "bom_id": "MBOM-FG00849-C",
   "revision": "C",
   "effective_from": "2027-04-01",
   "effective_to": null,
   "status": "Proposed",
   "approval_status": "Proposed",
   "approved_by": null,
   "approved_at": null,
   "change_no": "ECN-0003",
   "change_title": "Spacer coupling on trochoid pump PR-123-2C 7.5kW (revision C, proposed)",
   "change_note": "Spacer coupling instead of the plain shaft coupling (proposed, not approved: never used).",
   "used": false,
   "use_note": "Not used: proposed, waiting for approval"
  },
  {
   "parent_item_code": "SA-TPH-123L",
   "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
   "level": "subassembly",
   "bom_type": "EBOM",
   "bom_id": "EBOM-SA-TPH-123L-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Design engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "SA-TPH-123L",
   "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
   "level": "subassembly",
   "bom_type": "MBOM",
   "bom_id": "MBOM-SA-TPH-123L-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "MC-TPCS-RM0011",
   "description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
   "level": "machined",
   "bom_type": "MBOM",
   "bom_id": "MBOM-MC-TPCS-RM0011-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "MC-TPRT-RM0008",
   "description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
   "level": "machined",
   "bom_type": "MBOM",
   "bom_id": "MBOM-MC-TPRT-RM0008-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "MC-TPSH-RM0014",
   "description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
   "level": "machined",
   "bom_type": "MBOM",
   "bom_id": "MBOM-MC-TPSH-RM0014-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  },
  {
   "parent_item_code": "MC-TPCV-RM0009",
   "description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
   "level": "machined",
   "bom_type": "MBOM",
   "bom_id": "MBOM-MC-TPCV-RM0009-A",
   "revision": "A",
   "effective_from": "2024-04-01",
   "effective_to": null,
   "status": "Released",
   "approval_status": "Approved",
   "approved_by": "Manufacturing engineer (synthetic)",
   "approved_at": "2024-03-25",
   "change_no": "ECN-0001",
   "change_title": "Initial release of every demo BOM (revision A)",
   "change_note": "First issue",
   "used": true,
   "use_note": "Used on 2026-12-15"
  }
 ],
 "map": [
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 10,
   "ebom_bom_id": "EBOM-FG00849-A",
   "ebom_line_no": 10,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "SA-TPH-123L",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 20,
   "ebom_bom_id": "EBOM-FG00849-A",
   "ebom_line_no": 20,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "PP-MOT-0750",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 30,
   "ebom_bom_id": "EBOM-FG00849-A",
   "ebom_line_no": 30,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "PP-CPL-L",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 40,
   "ebom_bom_id": "EBOM-FG00849-A",
   "ebom_line_no": 40,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "PP-FKM-L",
   "relation": "Same item",
   "note": "Designed component; production adds 1 % scrap"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 50,
   "ebom_bom_id": "EBOM-FG00849-A",
   "ebom_line_no": 50,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "PP-NPL-01",
   "relation": "Same item",
   "note": "Designed component; production adds 1 % scrap"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 60,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "PP-CTN-L",
   "relation": "Manufacturing only",
   "note": "Packaging"
  },
  {
   "mbom_bom_id": "MBOM-FG00849-A",
   "mbom_line_no": 70,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "FG00849",
   "revision": "A",
   "component_item_code": "CO00001",
   "relation": "Manufacturing only",
   "note": "Consumable used in production"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 10,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 10,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "MC-TPCS-RM0011",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 20,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 20,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "MC-TPRT-RM0008",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 30,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 30,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "MC-TPSH-RM0014",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 40,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 40,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "MC-TPCV-RM0009",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 50,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 50,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "RM0015",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 60,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 60,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "PP-BRG-L",
   "relation": "Same item",
   "note": "Designed component, the same quantity"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 70,
   "ebom_bom_id": "EBOM-SA-TPH-123L-A",
   "ebom_line_no": 70,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "PP-FKH-L",
   "relation": "Same item",
   "note": "Designed component; production adds 1 % scrap"
  },
  {
   "mbom_bom_id": "MBOM-SA-TPH-123L-A",
   "mbom_line_no": 80,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "SA-TPH-123L",
   "revision": "A",
   "component_item_code": "CO00007",
   "relation": "Manufacturing only",
   "note": "Consumable used in production"
  },
  {
   "mbom_bom_id": "MBOM-MC-TPCS-RM0011-A",
   "mbom_line_no": 10,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "MC-TPCS-RM0011",
   "revision": "A",
   "component_item_code": "RM0011",
   "relation": "Manufacturing only",
   "note": "Raw stock the machined part is made from"
  },
  {
   "mbom_bom_id": "MBOM-MC-TPRT-RM0008-A",
   "mbom_line_no": 10,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "MC-TPRT-RM0008",
   "revision": "A",
   "component_item_code": "RM0008",
   "relation": "Manufacturing only",
   "note": "Raw stock the machined part is made from"
  },
  {
   "mbom_bom_id": "MBOM-MC-TPSH-RM0014-A",
   "mbom_line_no": 10,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "MC-TPSH-RM0014",
   "revision": "A",
   "component_item_code": "RM0014",
   "relation": "Manufacturing only",
   "note": "Raw stock the machined part is made from"
  },
  {
   "mbom_bom_id": "MBOM-MC-TPCV-RM0009-A",
   "mbom_line_no": 10,
   "ebom_bom_id": null,
   "ebom_line_no": null,
   "parent_item_code": "MC-TPCV-RM0009",
   "revision": "A",
   "component_item_code": "RM0009",
   "relation": "Manufacturing only",
   "note": "Raw stock the machined part is made from"
  }
 ],
 "explosion": {
  "qty": 1.0,
  "date": "2026-12-15",
  "lines": [
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "SA-TPH-123L",
    "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
    "item_type": "Subassembly",
    "make_or_buy": "Make",
    "supply_policy": "Assemble",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 10,
    "role": "Pump head",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 3066.14,
    "value_inr": 3066.14
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "MC-TPCS-RM0011",
    "description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 10,
    "role": "Casing",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 423.33,
    "value_inr": 423.33
   },
   {
    "level": 3,
    "path": [
     "FG00849",
     "SA-TPH-123L",
     "MC-TPCS-RM0011"
    ],
    "parent_item_code": "MC-TPCS-RM0011",
    "component_item_code": "RM0011",
    "description": "Casing FC200 type 11",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy + outside process",
    "bom_id": "MBOM-MC-TPCS-RM0011-A",
    "revision": "A",
    "line_no": 10,
    "role": "Raw stock of Casing",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 3.0,
    "gross_qty_per": 1.03,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.03,
    "gross_qty": 1.03,
    "std_cost_inr": 411.0,
    "value_inr": 423.33
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "MC-TPRT-RM0008",
    "description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 20,
    "role": "Rotor set",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 424.32,
    "value_inr": 424.32
   },
   {
    "level": 3,
    "path": [
     "FG00849",
     "SA-TPH-123L",
     "MC-TPRT-RM0008"
    ],
    "parent_item_code": "MC-TPRT-RM0008",
    "component_item_code": "RM0008",
    "description": "Rotor SPCC type 8",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-MC-TPRT-RM0008-A",
    "revision": "A",
    "line_no": 10,
    "role": "Raw stock of Rotor set",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 4.0,
    "gross_qty_per": 1.04,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.04,
    "gross_qty": 1.04,
    "std_cost_inr": 408.0,
    "value_inr": 424.32
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "MC-TPSH-RM0014",
    "description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 30,
    "role": "Shaft",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 422.28,
    "value_inr": 422.28
   },
   {
    "level": 3,
    "path": [
     "FG00849",
     "SA-TPH-123L",
     "MC-TPSH-RM0014"
    ],
    "parent_item_code": "MC-TPSH-RM0014",
    "component_item_code": "RM0014",
    "description": "Shaft FC200 type 14",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy, direct to subcontractor",
    "bom_id": "MBOM-MC-TPSH-RM0014-A",
    "revision": "A",
    "line_no": 10,
    "role": "Raw stock of Shaft",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 2.0,
    "gross_qty_per": 1.02,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.02,
    "gross_qty": 1.02,
    "std_cost_inr": 414.0,
    "value_inr": 422.28
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "MC-TPCV-RM0009",
    "description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 40,
    "role": "Cover plate",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 417.18,
    "value_inr": 417.18
   },
   {
    "level": 3,
    "path": [
     "FG00849",
     "SA-TPH-123L",
     "MC-TPCV-RM0009"
    ],
    "parent_item_code": "MC-TPCV-RM0009",
    "component_item_code": "RM0009",
    "description": "Cover plate SUS304 type 9",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-MC-TPCV-RM0009-A",
    "revision": "A",
    "line_no": 10,
    "role": "Raw stock of Cover plate",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 2.0,
    "gross_qty_per": 1.02,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.02,
    "gross_qty": 1.02,
    "std_cost_inr": 409.0,
    "value_inr": 417.18
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "RM0015",
    "description": "Seal kit SUS304 type 15",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 50,
    "role": "Seal",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 415.0,
    "value_inr": 415.0
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "PP-BRG-L",
    "description": "Ball bearing, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 60,
    "role": "Bearing",
    "qty_per": 2.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 2.0,
    "parent_qty": 1.0,
    "net_qty": 2.0,
    "scrap_qty": 0.0,
    "gross_qty": 2.0,
    "std_cost_inr": 420.0,
    "value_inr": 840.0
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "PP-FKH-L",
    "description": "Fastener kit, assembly, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 70,
    "role": "Assembly fasteners",
    "qty_per": 1.0,
    "line_uom": "SET",
    "item_uom": "SET",
    "unit_factor": 1.0,
    "scrap_pct": 1.0,
    "gross_qty_per": 1.01,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.01,
    "gross_qty": 1.01,
    "std_cost_inr": 120.0,
    "value_inr": 121.2
   },
   {
    "level": 2,
    "path": [
     "FG00849",
     "SA-TPH-123L"
    ],
    "parent_item_code": "SA-TPH-123L",
    "component_item_code": "CO00007",
    "description": "Grease 7",
    "item_type": "Consumable",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-SA-TPH-123L-A",
    "revision": "A",
    "line_no": 80,
    "role": "Assembly grease",
    "qty_per": 0.03,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 5.0,
    "gross_qty_per": 0.0315,
    "parent_qty": 1.0,
    "net_qty": 0.03,
    "scrap_qty": 0.0015,
    "gross_qty": 0.0315,
    "std_cost_inr": 90.0,
    "value_inr": 2.83
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "PP-MOT-0750",
    "description": "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 20,
    "role": "Motor",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 26500.0,
    "value_inr": 26500.0
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "PP-CPL-L",
    "description": "Shaft coupling, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 30,
    "role": "Coupling",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 0.0,
    "gross_qty_per": 1.0,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.0,
    "gross_qty": 1.0,
    "std_cost_inr": 760.0,
    "value_inr": 760.0
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "PP-FKM-L",
    "description": "Fastener kit, mounting, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 40,
    "role": "Mounting fasteners",
    "qty_per": 1.0,
    "line_uom": "SET",
    "item_uom": "SET",
    "unit_factor": 1.0,
    "scrap_pct": 1.0,
    "gross_qty_per": 1.01,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.01,
    "gross_qty": 1.01,
    "std_cost_inr": 90.0,
    "value_inr": 90.9
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "PP-NPL-01",
    "description": "Nameplate, blank (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 50,
    "role": "Nameplate",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 1.0,
    "gross_qty_per": 1.01,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.01,
    "gross_qty": 1.01,
    "std_cost_inr": 18.0,
    "value_inr": 18.18
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "PP-CTN-L",
    "description": "Carton box, large (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 60,
    "role": "Carton",
    "qty_per": 1.0,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 2.0,
    "gross_qty_per": 1.02,
    "parent_qty": 1.0,
    "net_qty": 1.0,
    "scrap_qty": 0.02,
    "gross_qty": 1.02,
    "std_cost_inr": 180.0,
    "value_inr": 183.6
   },
   {
    "level": 1,
    "path": [
     "FG00849"
    ],
    "parent_item_code": "FG00849",
    "component_item_code": "CO00001",
    "description": "Packing tape 1",
    "item_type": "Consumable",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "bom_id": "MBOM-FG00849-A",
    "revision": "A",
    "line_no": 70,
    "role": "Packing tape",
    "qty_per": 0.08,
    "line_uom": "EA",
    "item_uom": "EA",
    "unit_factor": 1.0,
    "scrap_pct": 5.0,
    "gross_qty_per": 0.084,
    "parent_qty": 1.0,
    "net_qty": 0.08,
    "scrap_qty": 0.004,
    "gross_qty": 0.084,
    "std_cost_inr": 90.0,
    "value_inr": 7.56
   }
  ],
  "components": [
   {
    "item_code": "CO00001",
    "description": "Packing tape 1",
    "item_type": "Consumable",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 0.08,
    "gross_qty": 0.084,
    "std_cost_inr": 90.0,
    "value_inr": 7.56
   },
   {
    "item_code": "PP-CPL-L",
    "description": "Shaft coupling, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 760.0,
    "value_inr": 760.0
   },
   {
    "item_code": "PP-CTN-L",
    "description": "Carton box, large (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.02,
    "std_cost_inr": 180.0,
    "value_inr": 183.6
   },
   {
    "item_code": "PP-FKM-L",
    "description": "Fastener kit, mounting, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "SET",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.01,
    "std_cost_inr": 90.0,
    "value_inr": 90.9
   },
   {
    "item_code": "PP-MOT-0750",
    "description": "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 26500.0,
    "value_inr": 26500.0
   },
   {
    "item_code": "PP-NPL-01",
    "description": "Nameplate, blank (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.01,
    "std_cost_inr": 18.0,
    "value_inr": 18.18
   },
   {
    "item_code": "SA-TPH-123L",
    "description": "Pump head assembly 123L (trochoid pump, large frame) (synthetic item)",
    "item_type": "Subassembly",
    "make_or_buy": "Make",
    "supply_policy": "Assemble",
    "uom": "EA",
    "levels": [
     1
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 3066.14,
    "value_inr": 3066.14
   },
   {
    "item_code": "CO00007",
    "description": "Grease 7",
    "item_type": "Consumable",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 0.03,
    "gross_qty": 0.0315,
    "std_cost_inr": 90.0,
    "value_inr": 2.83
   },
   {
    "item_code": "MC-TPCS-RM0011",
    "description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 423.33,
    "value_inr": 423.33
   },
   {
    "item_code": "MC-TPCV-RM0009",
    "description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 417.18,
    "value_inr": 417.18
   },
   {
    "item_code": "MC-TPRT-RM0008",
    "description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 424.32,
    "value_inr": 424.32
   },
   {
    "item_code": "MC-TPSH-RM0014",
    "description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
    "item_type": "Machined component",
    "make_or_buy": "Make",
    "supply_policy": "Make",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 422.28,
    "value_inr": 422.28
   },
   {
    "item_code": "PP-BRG-L",
    "description": "Ball bearing, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 2.0,
    "gross_qty": 2.0,
    "std_cost_inr": 420.0,
    "value_inr": 840.0
   },
   {
    "item_code": "PP-FKH-L",
    "description": "Fastener kit, assembly, large frame (synthetic item)",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "SET",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.01,
    "std_cost_inr": 120.0,
    "value_inr": 121.2
   },
   {
    "item_code": "RM0015",
    "description": "Seal kit SUS304 type 15",
    "item_type": "Purchased part",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     2
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.0,
    "std_cost_inr": 415.0,
    "value_inr": 415.0
   },
   {
    "item_code": "RM0008",
    "description": "Rotor SPCC type 8",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     3
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.04,
    "std_cost_inr": 408.0,
    "value_inr": 424.32
   },
   {
    "item_code": "RM0009",
    "description": "Cover plate SUS304 type 9",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy",
    "uom": "EA",
    "levels": [
     3
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.02,
    "std_cost_inr": 409.0,
    "value_inr": 417.18
   },
   {
    "item_code": "RM0011",
    "description": "Casing FC200 type 11",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy + outside process",
    "uom": "EA",
    "levels": [
     3
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.03,
    "std_cost_inr": 411.0,
    "value_inr": 423.33
   },
   {
    "item_code": "RM0014",
    "description": "Shaft FC200 type 14",
    "item_type": "Raw stock",
    "make_or_buy": "Buy",
    "supply_policy": "Buy, direct to subcontractor",
    "uom": "EA",
    "levels": [
     3
    ],
    "lines": 1,
    "net_qty": 1.0,
    "gross_qty": 1.02,
    "std_cost_inr": 414.0,
    "value_inr": 422.28
   }
  ],
  "by_level": [
   {
    "level": 1,
    "lines": 7,
    "items": 7,
    "gross_qty": 6.124
   },
   {
    "level": 2,
    "lines": 8,
    "items": 8,
    "gross_qty": 8.0415
   },
   {
    "level": 3,
    "lines": 4,
    "items": 4,
    "gross_qty": 4.11
   }
  ],
  "totals": {
   "lines": 19,
   "components": 19,
   "made_items": 5,
   "bought_items": 14,
   "material_cost_inr": 30626.38,
   "material_cost_per_unit_inr": 30626.38
  }
 },
 "raw_materials": {
  "lines": [
   {
    "machined_item_code": "MC-TPCS-RM0011",
    "machined_description": "Machined pump casing from Casing FC200 type 11 (synthetic item)",
    "machined_qty": 1.0,
    "raw_item_code": "RM0011",
    "raw_description": "Casing FC200 type 11",
    "material": "Casing FC200",
    "bom_id": "MBOM-MC-TPCS-RM0011-A",
    "revision": "A",
    "qty_per": 1.0,
    "uom": "EA",
    "scrap_pct": 3.0,
    "gross_qty_per": 1.03,
    "required_qty": 1.03,
    "whole_pieces": 2,
    "supply_policy": "Buy + outside process"
   },
   {
    "machined_item_code": "MC-TPRT-RM0008",
    "machined_description": "Finished trochoid rotor set from Rotor SPCC type 8 (synthetic item)",
    "machined_qty": 1.0,
    "raw_item_code": "RM0008",
    "raw_description": "Rotor SPCC type 8",
    "material": "Rotor SPCC",
    "bom_id": "MBOM-MC-TPRT-RM0008-A",
    "revision": "A",
    "qty_per": 1.0,
    "uom": "EA",
    "scrap_pct": 4.0,
    "gross_qty_per": 1.04,
    "required_qty": 1.04,
    "whole_pieces": 2,
    "supply_policy": "Buy"
   },
   {
    "machined_item_code": "MC-TPSH-RM0014",
    "machined_description": "Ground drive shaft from Shaft FC200 type 14 (synthetic item)",
    "machined_qty": 1.0,
    "raw_item_code": "RM0014",
    "raw_description": "Shaft FC200 type 14",
    "material": "Shaft FC200",
    "bom_id": "MBOM-MC-TPSH-RM0014-A",
    "revision": "A",
    "qty_per": 1.0,
    "uom": "EA",
    "scrap_pct": 2.0,
    "gross_qty_per": 1.02,
    "required_qty": 1.02,
    "whole_pieces": 2,
    "supply_policy": "Buy, direct to subcontractor"
   },
   {
    "machined_item_code": "MC-TPCV-RM0009",
    "machined_description": "Machined cover plate from Cover plate SUS304 type 9 (synthetic item)",
    "machined_qty": 1.0,
    "raw_item_code": "RM0009",
    "raw_description": "Cover plate SUS304 type 9",
    "material": "Cover plate SUS304",
    "bom_id": "MBOM-MC-TPCV-RM0009-A",
    "revision": "A",
    "qty_per": 1.0,
    "uom": "EA",
    "scrap_pct": 2.0,
    "gross_qty_per": 1.02,
    "required_qty": 1.02,
    "whole_pieces": 2,
    "supply_policy": "Buy"
   }
  ],
  "by_item": [
   {
    "raw_item_code": "RM0011",
    "raw_description": "Casing FC200 type 11",
    "material": "Casing FC200",
    "uom": "EA",
    "supply_policy": "Buy + outside process",
    "required_qty": 1.03,
    "machined_items": [
     "MC-TPCS-RM0011"
    ],
    "whole_pieces": 2
   },
   {
    "raw_item_code": "RM0008",
    "raw_description": "Rotor SPCC type 8",
    "material": "Rotor SPCC",
    "uom": "EA",
    "supply_policy": "Buy",
    "required_qty": 1.04,
    "machined_items": [
     "MC-TPRT-RM0008"
    ],
    "whole_pieces": 2
   },
   {
    "raw_item_code": "RM0014",
    "raw_description": "Shaft FC200 type 14",
    "material": "Shaft FC200",
    "uom": "EA",
    "supply_policy": "Buy, direct to subcontractor",
    "required_qty": 1.02,
    "machined_items": [
     "MC-TPSH-RM0014"
    ],
    "whole_pieces": 2
   },
   {
    "raw_item_code": "RM0009",
    "raw_description": "Cover plate SUS304 type 9",
    "material": "Cover plate SUS304",
    "uom": "EA",
    "supply_policy": "Buy",
    "required_qty": 1.02,
    "machined_items": [
     "MC-TPCV-RM0009"
    ],
    "whole_pieces": 2
   }
  ],
  "note": "Raw-material requirement = machined quantity x the raw stock's gross quantity per piece, from the machined part's MBOM. Whole pieces = rounded up (an order starts a whole raw kit)."
 },
 "sourcing": {
  "paths": [
   {
    "key": "buy",
    "path": "Buy",
    "description": "The supplier makes the item from its own material, delivers it to SS Manufacturing stores and invoices it.",
    "items": 12,
    "total_qty": 11.2255,
    "value_inr": 29780.78,
    "lines": [
     {
      "item_code": "CO00001",
      "description": "Packing tape 1",
      "item_type": "Consumable",
      "material": "Packing tape",
      "uom": "EA",
      "qty": 0.084,
      "supplier_id": "SUP06",
      "supplier_name": "Synthetic Supplier 06 - packaging and consumables",
      "lead_time_days": 15,
      "lead_time_source": "Item master",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 15,
      "std_cost_inr": 90.0,
      "value_inr": 7.56,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "CO00007",
      "description": "Grease 7",
      "item_type": "Consumable",
      "material": "Grease",
      "uom": "EA",
      "qty": 0.0315,
      "supplier_id": "SUP06",
      "supplier_name": "Synthetic Supplier 06 - packaging and consumables",
      "lead_time_days": 15,
      "lead_time_source": "Item master",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 15,
      "std_cost_inr": 90.0,
      "value_inr": 2.83,
      "used_in": [
       "SA-TPH-123L"
      ]
     },
     {
      "item_code": "PP-BRG-L",
      "description": "Ball bearing, large frame (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "EA",
      "qty": 2.0,
      "supplier_id": "SUP04",
      "supplier_name": "Synthetic Supplier 04 - bearings and seals",
      "lead_time_days": 30,
      "lead_time_source": "Assumption",
      "min_order_qty": 100.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 30,
      "std_cost_inr": 420.0,
      "value_inr": 840.0,
      "used_in": [
       "SA-TPH-123L"
      ]
     },
     {
      "item_code": "PP-CPL-L",
      "description": "Shaft coupling, large frame (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "EA",
      "qty": 1.0,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03 - motors and couplings",
      "lead_time_days": 30,
      "lead_time_source": "Assumption",
      "min_order_qty": 10.0,
      "order_multiple": 10.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 30,
      "std_cost_inr": 760.0,
      "value_inr": 760.0,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "PP-CTN-L",
      "description": "Carton box, large (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "EA",
      "qty": 1.02,
      "supplier_id": "SUP06",
      "supplier_name": "Synthetic Supplier 06 - packaging and consumables",
      "lead_time_days": 15,
      "lead_time_source": "Assumption",
      "min_order_qty": 100.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 15,
      "std_cost_inr": 180.0,
      "value_inr": 183.6,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "PP-FKH-L",
      "description": "Fastener kit, assembly, large frame (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "SET",
      "qty": 1.01,
      "supplier_id": "SUP05",
      "supplier_name": "Synthetic Supplier 05 - fasteners and nameplates",
      "lead_time_days": 20,
      "lead_time_source": "Assumption",
      "min_order_qty": 100.0,
      "order_multiple": 100.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 20,
      "std_cost_inr": 120.0,
      "value_inr": 121.2,
      "used_in": [
       "SA-TPH-123L"
      ]
     },
     {
      "item_code": "PP-FKM-L",
      "description": "Fastener kit, mounting, large frame (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "SET",
      "qty": 1.01,
      "supplier_id": "SUP05",
      "supplier_name": "Synthetic Supplier 05 - fasteners and nameplates",
      "lead_time_days": 20,
      "lead_time_source": "Assumption",
      "min_order_qty": 100.0,
      "order_multiple": 100.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 20,
      "std_cost_inr": 90.0,
      "value_inr": 90.9,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "PP-MOT-0750",
      "description": "Electric motor 7.5 kW 415 V 50 Hz (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "EA",
      "qty": 1.0,
      "supplier_id": "SUP03",
      "supplier_name": "Synthetic Supplier 03 - motors and couplings",
      "lead_time_days": 45,
      "lead_time_source": "Assumption",
      "min_order_qty": 5.0,
      "order_multiple": 1.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 45,
      "std_cost_inr": 26500.0,
      "value_inr": 26500.0,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "PP-NPL-01",
      "description": "Nameplate, blank (synthetic item)",
      "item_type": "Purchased part",
      "material": null,
      "uom": "EA",
      "qty": 1.01,
      "supplier_id": "SUP05",
      "supplier_name": "Synthetic Supplier 05 - fasteners and nameplates",
      "lead_time_days": 15,
      "lead_time_source": "Assumption",
      "min_order_qty": 500.0,
      "order_multiple": 500.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 15,
      "std_cost_inr": 18.0,
      "value_inr": 18.18,
      "used_in": [
       "FG00849"
      ]
     },
     {
      "item_code": "RM0008",
      "description": "Rotor SPCC type 8",
      "item_type": "Raw stock",
      "material": "Rotor SPCC",
      "uom": "EA",
      "qty": 1.04,
      "supplier_id": "SUP01",
      "supplier_name": "Synthetic Supplier 01 - castings and blanks",
      "lead_time_days": 15,
      "lead_time_source": "Item master",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 15,
      "std_cost_inr": 408.0,
      "value_inr": 424.32,
      "used_in": [
       "MC-TPRT-RM0008"
      ]
     },
     {
      "item_code": "RM0009",
      "description": "Cover plate SUS304 type 9",
      "item_type": "Raw stock",
      "material": "Cover plate SUS304",
      "uom": "EA",
      "qty": 1.02,
      "supplier_id": "SUP01",
      "supplier_name": "Synthetic Supplier 01 - castings and blanks",
      "lead_time_days": 22,
      "lead_time_source": "Item group median",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 22,
      "std_cost_inr": 409.0,
      "value_inr": 417.18,
      "used_in": [
       "MC-TPCV-RM0009"
      ]
     },
     {
      "item_code": "RM0015",
      "description": "Seal kit SUS304 type 15",
      "item_type": "Purchased part",
      "material": "Seal kit SUS304",
      "uom": "EA",
      "qty": 1.0,
      "supplier_id": "SUP04",
      "supplier_name": "Synthetic Supplier 04 - bearings and seals",
      "lead_time_days": 22,
      "lead_time_source": "Item group median",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": null,
      "subcontractor_name": null,
      "operation": null,
      "turnaround_days_max": null,
      "total_lead_days": 22,
      "std_cost_inr": 415.0,
      "value_inr": 415.0,
      "used_in": [
       "SA-TPH-123L"
      ]
     }
    ]
   },
   {
    "key": "outside_process",
    "path": "Buy + outside process",
    "description": "Bought and received at our stores, then OUR material is sent to a subcontractor for stress relieving before it is machined.",
    "items": 1,
    "total_qty": 1.03,
    "value_inr": 423.33,
    "lines": [
     {
      "item_code": "RM0011",
      "description": "Casing FC200 type 11",
      "item_type": "Raw stock",
      "material": "Casing FC200",
      "uom": "EA",
      "qty": 1.03,
      "supplier_id": "SUP01",
      "supplier_name": "Synthetic Supplier 01 - castings and blanks",
      "lead_time_days": 30,
      "lead_time_source": "Item master",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": "SUB01",
      "subcontractor_name": "Synthetic Heat Treater 01 - stress relief",
      "operation": "Stress relieving",
      "turnaround_days_max": 8,
      "total_lead_days": 38,
      "std_cost_inr": 411.0,
      "value_inr": 423.33,
      "used_in": [
       "MC-TPCS-RM0011"
      ]
     }
    ]
   },
   {
    "key": "direct",
    "path": "Buy, direct to subcontractor",
    "description": "The bar supplier delivers straight to a heat-treat subcontractor, who anneals it and delivers it to our stores.",
    "items": 1,
    "total_qty": 1.02,
    "value_inr": 422.28,
    "lines": [
     {
      "item_code": "RM0014",
      "description": "Shaft FC200 type 14",
      "item_type": "Raw stock",
      "material": "Shaft FC200",
      "uom": "EA",
      "qty": 1.02,
      "supplier_id": "SUP02",
      "supplier_name": "Synthetic Supplier 02 - shafts and bar",
      "lead_time_days": 15,
      "lead_time_source": "Item master",
      "min_order_qty": 50.0,
      "order_multiple": 50.0,
      "subcontractor_id": "SUB02",
      "subcontractor_name": "Synthetic Heat Treater 02 - annealing",
      "operation": "Annealing",
      "turnaround_days_max": 9,
      "total_lead_days": 24,
      "std_cost_inr": 414.0,
      "value_inr": 422.28,
      "used_in": [
       "MC-TPSH-RM0014"
      ]
     }
    ]
   }
  ],
  "totals": {
   "items": 14,
   "qty": 13.2755,
   "value_inr": 30626.38
  }
 },
 "order": null,
 "issues": [],
 "checks": [
  {
   "key": "approved_only",
   "label": "Only approved revisions are used (a proposed revision never)",
   "ok": true,
   "checked": 6,
   "problems": 0,
   "detail": "6 manufacturing BOM(s) used on 2026-12-15, all approved."
  },
  {
   "key": "units",
   "label": "Every line's unit is its item's unit, or has a known conversion",
   "ok": true,
   "checked": 19,
   "problems": 0,
   "detail": "Every line's unit checked against its item's unit."
  },
  {
   "key": "gross_formula",
   "label": "Gross quantity per parent = qty x (1 + scrap %) on every line used",
   "ok": true,
   "checked": 19,
   "problems": 0,
   "detail": "The stored gross quantity per parent against qty x (1 + scrap %)."
  },
  {
   "key": "paths_add_up",
   "label": "Bought items in the explosion = the sum over the three supply paths",
   "ok": true,
   "checked": 14,
   "problems": 0,
   "detail": "14 bought items, 14 in the paths (Buy 12, outside process 1, direct 1)."
  },
  {
   "key": "raw_from_mbom",
   "label": "Raw-material requirements = the explosion of the raw stock under the machined parts",
   "ok": true,
   "checked": 4,
   "problems": 0,
   "detail": "Per raw item: the requirement of the machined parts against its total in the explosion."
  },
  {
   "key": "scales_with_qty",
   "label": "The explosion for the quantity asked = that quantity x the explosion for 1",
   "ok": true,
   "checked": 19,
   "problems": 0,
   "detail": "Every component's quantity for 1 against 1 x its quantity for 1."
  },
  {
   "key": "ebom_mbom_map",
   "label": "Every design BOM line maps to one manufacturing BOM line, and every MBOM line used is mapped",
   "ok": true,
   "checked": 31,
   "problems": 0,
   "detail": "Each design BOM line of the revisions used against the map and the manufacturing BOM of the same parent and revision."
  },
  {
   "key": "cost_rollup",
   "label": "Standard cost of each made item = its MBOM lines x the components' standard costs",
   "ok": true,
   "checked": 5,
   "problems": 0,
   "detail": "Made items whose newest approved MBOM is the one used: stored standard cost against the roll-up of their lines."
  },
  {
   "key": "components_known",
   "label": "Every component is in the item master and every made item has an effective MBOM",
   "ok": true,
   "checked": 19,
   "problems": 0,
   "detail": "Every component found in the item master; every made item exploded."
  }
 ],
 "definitions": {
  "net_qty": "Net quantity = parent quantity x qty per parent x unit factor (no scrap).",
  "gross_qty": "Gross quantity = parent quantity x qty per parent x (1 + scrap % / 100) x unit factor. A made item passes its GROSS quantity down to its own components.",
  "unit_factor": "Unit factor = 1 when the line's unit is the item's unit, else the conversion (g -> kg 0.001, ml -> l 0.001, mm -> m 0.001, cm -> m 0.01 and back). No conversion: the line is not counted.",
  "revision": "The revision used on a date is the APPROVED one effective then (effective_from <= date <= effective_to). A proposed revision is shown but never used.",
  "raw_materials": "Raw-material requirement = machined quantity x the raw stock's gross quantity per piece, from the machined part's MBOM. Whole pieces = rounded up (an order starts a whole raw kit).",
  "sourcing": "Sourcing requirement = the bought items of the explosion, summed per item, grouped by supply policy. Total lead days = supplier lead time + the subcontractor's longest turnaround (outside process).",
  "material_cost": "Material cost = the bought items' gross quantities x their standard cost (no labour, no overhead).",
  "stage_views": "Defined = stored BOM data; Calculated = worked out here from the MBOM; Recorded = simulated production records."
 }
}

/** GET /api/bom?order=PO-TP-0001 - the parts that differ from BOM: the request, the order and its frozen lines, and
 *  the extra check that the frozen lines = the explosion (the rest of the reply is the FG00849 reply above). */
export const BOM_ORDER: BomReply = {
  ...BOM,
  request: {
 "product": "FG00849",
 "date": "2024-05-10",
 "qty": 10.0,
 "order": "PO-TP-0001"
},
  order: {
 "order_no": "PO-TP-0001",
 "order_level": "Finished product",
 "item_code": "FG00849",
 "bom_id": "MBOM-FG00849-A",
 "revision": "A",
 "planned_qty": 10,
 "good_qty": 10,
 "order_date": "2024-05-10",
 "frozen_lines": [
  {
   "line_no": 10,
   "component_item_code": "SA-TPH-123L",
   "qty_per": 1.0,
   "scrap_pct": 0.0,
   "gross_qty_per": 1.0,
   "uom": "EA",
   "required_qty": 10.0,
   "explosion_qty": 10.0,
   "difference": 0.0
  },
  {
   "line_no": 20,
   "component_item_code": "PP-MOT-0750",
   "qty_per": 1.0,
   "scrap_pct": 0.0,
   "gross_qty_per": 1.0,
   "uom": "EA",
   "required_qty": 10.0,
   "explosion_qty": 10.0,
   "difference": 0.0
  },
  {
   "line_no": 30,
   "component_item_code": "PP-CPL-L",
   "qty_per": 1.0,
   "scrap_pct": 0.0,
   "gross_qty_per": 1.0,
   "uom": "EA",
   "required_qty": 10.0,
   "explosion_qty": 10.0,
   "difference": 0.0
  },
  {
   "line_no": 40,
   "component_item_code": "PP-FKM-L",
   "qty_per": 1.0,
   "scrap_pct": 1.0,
   "gross_qty_per": 1.01,
   "uom": "SET",
   "required_qty": 10.1,
   "explosion_qty": 10.1,
   "difference": 0.0
  },
  {
   "line_no": 50,
   "component_item_code": "PP-NPL-01",
   "qty_per": 1.0,
   "scrap_pct": 1.0,
   "gross_qty_per": 1.01,
   "uom": "EA",
   "required_qty": 10.1,
   "explosion_qty": 10.1,
   "difference": 0.0
  },
  {
   "line_no": 60,
   "component_item_code": "PP-CTN-L",
   "qty_per": 1.0,
   "scrap_pct": 2.0,
   "gross_qty_per": 1.02,
   "uom": "EA",
   "required_qty": 10.2,
   "explosion_qty": 10.2,
   "difference": 0.0
  },
  {
   "line_no": 70,
   "component_item_code": "CO00001",
   "qty_per": 0.08,
   "scrap_pct": 5.0,
   "gross_qty_per": 0.084,
   "uom": "EA",
   "required_qty": 0.84,
   "explosion_qty": 0.84,
   "difference": -0.0
  }
 ]
},
  checks: [
 {
  "key": "approved_only",
  "label": "Only approved revisions are used (a proposed revision never)",
  "ok": true,
  "checked": 6,
  "problems": 0,
  "detail": "6 manufacturing BOM(s) used on 2024-05-10, all approved."
 },
 {
  "key": "units",
  "label": "Every line's unit is its item's unit, or has a known conversion",
  "ok": true,
  "checked": 19,
  "problems": 0,
  "detail": "Every line's unit checked against its item's unit."
 },
 {
  "key": "gross_formula",
  "label": "Gross quantity per parent = qty x (1 + scrap %) on every line used",
  "ok": true,
  "checked": 19,
  "problems": 0,
  "detail": "The stored gross quantity per parent against qty x (1 + scrap %)."
 },
 {
  "key": "paths_add_up",
  "label": "Bought items in the explosion = the sum over the three supply paths",
  "ok": true,
  "checked": 14,
  "problems": 0,
  "detail": "14 bought items, 14 in the paths (Buy 12, outside process 1, direct 1)."
 },
 {
  "key": "raw_from_mbom",
  "label": "Raw-material requirements = the explosion of the raw stock under the machined parts",
  "ok": true,
  "checked": 4,
  "problems": 0,
  "detail": "Per raw item: the requirement of the machined parts against its total in the explosion."
 },
 {
  "key": "scales_with_qty",
  "label": "The explosion for the quantity asked = that quantity x the explosion for 1",
  "ok": true,
  "checked": 19,
  "problems": 0,
  "detail": "Every component's quantity for 10 against 10 x its quantity for 1."
 },
 {
  "key": "ebom_mbom_map",
  "label": "Every design BOM line maps to one manufacturing BOM line, and every MBOM line used is mapped",
  "ok": true,
  "checked": 31,
  "problems": 0,
  "detail": "Each design BOM line of the revisions used against the map and the manufacturing BOM of the same parent and revision."
 },
 {
  "key": "cost_rollup",
  "label": "Standard cost of each made item = its MBOM lines x the components' standard costs",
  "ok": true,
  "checked": 5,
  "problems": 0,
  "detail": "Made items whose newest approved MBOM is the one used: stored standard cost against the roll-up of their lines."
 },
 {
  "key": "components_known",
  "label": "Every component is in the item master and every made item has an effective MBOM",
  "ok": true,
  "checked": 19,
  "problems": 0,
  "detail": "Every component found in the item master; every made item exploded."
 },
 {
  "key": "order_frozen",
  "label": "The order's frozen requirement lines = the explosion for its planned quantity",
  "ok": true,
  "checked": 7,
  "problems": 0,
  "detail": "Order PO-TP-0001: 7 frozen lines against the explosion of revision MBOM-FG00849-A for 10."
 }
],
}

/** GET /api/bom/changes - ECN-0001 (revision A), ECN-0002 (B, approved), ECN-0003 (C, proposed). */
export const BOM_CHANGES: BomChanges = {
 "ready": true,
 "synthetic": true,
 "error": null,
 "note": "Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering changes, suppliers, lead times and quantities are project assumptions generated for the demonstration. They are not the engineering data of any real company or product.",
 "not_ready": null,
 "change": "",
 "changes": [
  {
   "change_no": "ECN-0001",
   "title": "Initial release of every demo BOM (revision A)",
   "reason": "First issue of the design and production BOMs of the three families, valid from the start of the loaded data.",
   "change_type": "Initial release",
   "approval_status": "Approved",
   "approved_by": "Engineering manager (synthetic)",
   "approved_at": "2024-03-25",
   "effective_from": "2024-04-01",
   "source": "Project assumption",
   "used": true,
   "affected_bom_count": 45,
   "boms_found": 45,
   "count_matches": true,
   "by_type": {
    "EBOM": 12,
    "MBOM": 33
   },
   "by_level": {
    "finished": 12,
    "subassembly": 12,
    "machined": 21
   },
   "products": 6,
   "boms": [
    {
     "bom_id": "EBOM-FG00653-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG00653",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG00849-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG00849",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": "2026-12-31",
     "status": "Superseded",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG01241-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG01241",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": "2026-12-31",
     "status": "Superseded",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG01581-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG01581",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG02344-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG02344",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG02485-A",
     "bom_type": "EBOM",
     "parent_item_code": "FG02485",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-CPE-166L-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-CPE-166L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-CPE-594S-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-CPE-594S",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-HMR-123L-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-HMR-123L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-HMR-294M-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-HMR-294M",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-TPH-123L-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-TPH-123L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-SA-TPH-368S-A",
     "bom_type": "EBOM",
     "parent_item_code": "SA-TPH-368S",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG00653-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG00653",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG00849-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG00849",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": "2026-12-31",
     "status": "Superseded",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG01241-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG01241",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": "2026-12-31",
     "status": "Superseded",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG01581-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG01581",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG02344-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG02344",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG02485-A",
     "bom_type": "MBOM",
     "parent_item_code": "FG02485",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-CPCS-RM0010-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-CPCS-RM0010",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-CPCV-RM0007-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-CPCV-RM0007",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-CPRT-RM0004-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-CPRT-RM0004",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-CPRT-RM0005-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-CPRT-RM0005",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-CPSH-RM0002-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-CPSH-RM0002",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMCV-RM0003-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMCV-RM0003",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMCV-RM0009-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMCV-RM0009",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMHS-RM0019-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMHS-RM0019",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMHS-RM0020-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMHS-RM0020",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMRT-RM0001-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMRT-RM0001",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMRT-RM0008-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMRT-RM0008",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMSH-RM0002-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMSH-RM0002",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-HMSH-RM0014-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-HMSH-RM0014",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPCS-RM0006-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPCS-RM0006",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPCS-RM0011-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPCS-RM0011",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPCV-RM0003-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPCV-RM0003",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPCV-RM0009-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPCV-RM0009",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPRT-RM0001-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPRT-RM0001",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPRT-RM0008-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPRT-RM0008",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPSH-RM0002-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPSH-RM0002",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-MC-TPSH-RM0014-A",
     "bom_type": "MBOM",
     "parent_item_code": "MC-TPSH-RM0014",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-CPE-166L-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-CPE-166L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-CPE-594S-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-CPE-594S",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-HMR-123L-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-HMR-123L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-HMR-294M-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-HMR-294M",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-TPH-123L-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-TPH-123L",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-SA-TPH-368S-A",
     "bom_type": "MBOM",
     "parent_item_code": "SA-TPH-368S",
     "revision": "A",
     "effective_from": "2024-04-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    }
   ],
   "boms_truncated": false
  },
  {
   "change_no": "ECN-0002",
   "title": "Second mounting fastener kit on every trochoid pump (revision B)",
   "reason": "An added base plate needs a second mounting fastener kit (an invented design change).",
   "change_type": "Quantity change",
   "approval_status": "Approved",
   "approved_by": "Engineering manager (synthetic)",
   "approved_at": "2026-11-20",
   "effective_from": "2027-01-01",
   "source": "Project assumption",
   "used": true,
   "affected_bom_count": 4,
   "boms_found": 4,
   "count_matches": true,
   "by_type": {
    "EBOM": 2,
    "MBOM": 2
   },
   "by_level": {
    "finished": 4,
    "subassembly": 0,
    "machined": 0
   },
   "products": 2,
   "boms": [
    {
     "bom_id": "EBOM-FG00849-B",
     "bom_type": "EBOM",
     "parent_item_code": "FG00849",
     "revision": "B",
     "effective_from": "2027-01-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "EBOM-FG01241-B",
     "bom_type": "EBOM",
     "parent_item_code": "FG01241",
     "revision": "B",
     "effective_from": "2027-01-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG00849-B",
     "bom_type": "MBOM",
     "parent_item_code": "FG00849",
     "revision": "B",
     "effective_from": "2027-01-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    },
    {
     "bom_id": "MBOM-FG01241-B",
     "bom_type": "MBOM",
     "parent_item_code": "FG01241",
     "revision": "B",
     "effective_from": "2027-01-01",
     "effective_to": null,
     "status": "Released",
     "approval_status": "Approved"
    }
   ],
   "boms_truncated": false
  },
  {
   "change_no": "ECN-0003",
   "title": "Spacer coupling on trochoid pump PR-123-2C 7.5kW (revision C, proposed)",
   "reason": "A spacer coupling lets the motor be taken off for service without moving the pump head (an invented design change). Waiting for approval: never used.",
   "change_type": "Part replacement",
   "approval_status": "Proposed",
   "approved_by": null,
   "approved_at": null,
   "effective_from": "2027-04-01",
   "source": "Project assumption",
   "used": false,
   "affected_bom_count": 2,
   "boms_found": 2,
   "count_matches": true,
   "by_type": {
    "EBOM": 1,
    "MBOM": 1
   },
   "by_level": {
    "finished": 2,
    "subassembly": 0,
    "machined": 0
   },
   "products": 1,
   "boms": [
    {
     "bom_id": "EBOM-FG00849-C",
     "bom_type": "EBOM",
     "parent_item_code": "FG00849",
     "revision": "C",
     "effective_from": "2027-04-01",
     "effective_to": null,
     "status": "Proposed",
     "approval_status": "Proposed"
    },
    {
     "bom_id": "MBOM-FG00849-C",
     "bom_type": "MBOM",
     "parent_item_code": "FG00849",
     "revision": "C",
     "effective_from": "2027-04-01",
     "effective_to": null,
     "status": "Proposed",
     "approval_status": "Proposed"
    }
   ],
   "boms_truncated": false
  }
 ]
}

/** GET /api/bom?product=FG00849 before the BOM demo is generated. */
export const BOM_NOT_READY: BomReply = {
 "ready": false,
 "synthetic": true,
 "error": null,
 "note": "Synthetic demonstration data (SS Manufacturing BOM demo): items, BOMs, revisions, engineering changes, suppliers, lead times and quantities are project assumptions generated for the demonstration. They are not the engineering data of any real company or product.",
 "not_ready": {
  "text": "The synthetic bill of materials has not been generated yet (or was made before 15-Dec, without the approval columns), so there is nothing to show. An admin makes it with: python ml/bom_demo.py.",
  "command": "python ml/bom_demo.py",
  "missing_tables": [
   "sim_product_variants",
   "sim_product_families",
   "sim_bom_headers",
   "sim_engineering_changes",
   "sim_ebom_lines",
   "sim_mbom_lines",
   "sim_mbom_substitutes",
   "sim_ebom_mbom_map",
   "sim_item_planning",
   "sim_suppliers"
  ],
  "missing_columns": []
 },
 "request": {
  "product": "FG00849",
  "date": "2026-12-15",
  "qty": 1.0,
  "order": null
 },
 "product": null,
 "counts": null,
 "ebom": null,
 "mbom": null,
 "revisions": [],
 "map": [],
 "explosion": null,
 "raw_materials": null,
 "sourcing": null,
 "order": null,
 "issues": [],
 "checks": [],
 "definitions": {
  "net_qty": "Net quantity = parent quantity x qty per parent x unit factor (no scrap).",
  "gross_qty": "Gross quantity = parent quantity x qty per parent x (1 + scrap % / 100) x unit factor. A made item passes its GROSS quantity down to its own components.",
  "unit_factor": "Unit factor = 1 when the line's unit is the item's unit, else the conversion (g -> kg 0.001, ml -> l 0.001, mm -> m 0.001, cm -> m 0.01 and back). No conversion: the line is not counted.",
  "revision": "The revision used on a date is the APPROVED one effective then (effective_from <= date <= effective_to). A proposed revision is shown but never used.",
  "raw_materials": "Raw-material requirement = machined quantity x the raw stock's gross quantity per piece, from the machined part's MBOM. Whole pieces = rounded up (an order starts a whole raw kit).",
  "sourcing": "Sourcing requirement = the bought items of the explosion, summed per item, grouped by supply policy. Total lead days = supplier lead time + the subcontractor's longest turnaround (outside process).",
  "material_cost": "Material cost = the bought items' gross quantities x their standard cost (no labour, no overhead).",
  "stage_views": "Defined = stored BOM data; Calculated = worked out here from the MBOM; Recorded = simulated production records."
 }
}
