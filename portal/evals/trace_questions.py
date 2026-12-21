"""The TRACE test set (19-Dec, owner's traceability plan step 1): 20 questions that follow the digital thread
supplier -> material lot -> production order -> work centre -> inspection / nonconformance -> pump serial ->
shipment / customer -> service ticket / warranty claim, and back. A SEPARATE set: the golden set (questions.py) is
not changed. Asked by  manage.py run_trace_eval  the way a user asks today in the page chatbot of the Knowledge graph
(page_help.ask, page "graph"); graded by trace_grading.py. Design note: docs_design/trace_eval.md.

Kinds: 7 backward (a claim / ticket / serial back to lots, suppliers, work centres, inspections, NCs),
7 forward (a lot / supplier / work centre to the pumps, shipments, customers; TR13 / TR14 = claim -> suspected lot ->
the other pumps of that lot -> their customers, the owner's rule), 6 ranking.

Keys of one item:
  id, kind ('backward' | 'forward' | 'ranking'), question (plain business English, as a user types it)
  truth   {name: (SQL, params)} - fixed SELECTs with %s driver parameters, run through warehouse.run_select_params
          (read-only session, 30 s limit; indexed columns only - no full scan of sim_inspection_results). A literal
          % in the SQL is written %% (the driver formats the text).
  facts   the key facts the answer must state, read LIVE from the truth rows (so the expected answer follows the data):
          {"q": truth name (default "main"), "col": column or [columns - any of them counts], "label",
           "rows": first n rows (default all, at most trace_grading.MAX_FACT_ROWS), "number": True = a number
           (found within "tol", default 1 % - so small counts must be exact), "tie": a ranking column - a row tied
           with the first row past "rows" is not graded (it could be listed in its place)}
  pick    how the concrete ids were chosen (deterministic; run on the 19-Dec data - the generators have fixed SEEDs).

The trace levels in the data:
- a pump serial is built by its finished-product order (sim_serials.order_no); that order's material issues
  (sim_material_issues) use supplier lots and the lots of sub-assembly / machined-part orders
  (sim_material_lots.source_order_no, lot_kind 'Production receipt'), which are issued to the next order up - a
  sub-assembly lot can be shared by two finished orders. UP below follows the issues upward from a serial (all its
  orders), DOWN follows them downward from a lot (all the pumps that used it) - WITH RECURSIVE, every step on an index.
- the machine level is the WORK CENTRE (sim_operation_logs.work_centre_code); only CNC-MC01 / CNC-MC02 have a
  machine_id (MC01 / MC02 in sim_machines).
- a warranty claim names a suspected item and lot (sim_warranty_claims.suspected_lot_no); a supplier lot's supplier
  is sim_material_lots.supplier_id -> sim_suppliers.
"""

# all the orders that built one pump serial: its finished order, then (upward) every order whose lot it used
UP = """WITH RECURSIVE ord (order_no) AS (
  SELECT order_no FROM sim_serials WHERE serial_no = %s
  UNION
  SELECT l.source_order_no FROM ord
  JOIN sim_material_issues mi ON mi.order_no = ord.order_no
  JOIN sim_material_lots l ON l.lot_no = mi.lot_no
  WHERE l.source_order_no IS NOT NULL)
"""
# all the lots made from one lot (downward), and the pump serials whose finished order used one of them
_DOWN_TAIL = """  UNION
  SELECT o.lot_no FROM lots
  JOIN sim_material_issues mi ON mi.lot_no = lots.lot_no
  JOIN sim_material_lots o ON o.source_order_no = mi.order_no),
pumps AS (SELECT DISTINCT s.serial_no FROM lots
  JOIN sim_material_issues mi ON mi.lot_no = lots.lot_no
  JOIN sim_serials s ON s.order_no = mi.order_no)
"""
DOWN = "WITH RECURSIVE lots (lot_no) AS (\n  SELECT lot_no FROM sim_material_lots WHERE lot_no = %s\n" + _DOWN_TAIL
# the same from a claim's suspected lot
DOWN_CLAIM = ("WITH RECURSIVE lots (lot_no) AS (\n  SELECT suspected_lot_no FROM sim_warranty_claims "
              "WHERE claim_no = %s AND suspected_lot_no IS NOT NULL\n" + _DOWN_TAIL)
# the same from the lots made by the orders a work centre ran on one day
DOWN_WORK_CENTRE_DAY = """WITH RECURSIVE lots (lot_no) AS (
  SELECT l.lot_no FROM sim_operation_logs ol
  JOIN sim_material_lots l ON l.source_order_no = ol.order_no
  WHERE ol.work_centre_code = %s AND ol.run_start >= %s AND ol.run_start < %s + INTERVAL 1 DAY
""" + _DOWN_TAIL
SHIPPED = "JOIN sim_serial_allocations a ON a.serial_no = pumps.serial_no AND a.shipment_no IS NOT NULL"
# a supplier lot's supplier (the app hides the "Synthetic" word of the names - trace_grading matches without it)
SUPPLIER = ("JOIN sim_material_lots l ON l.lot_no = {lot} AND l.lot_kind = 'Supplier delivery' "
            "JOIN sim_suppliers s ON s.supplier_id = l.supplier_id")
SUPPLIER_FACT = ["supplier_id", "supplier_name"]
# a nonconformance's work centre: the operation it was found at
NC_WORK_CENTRE = "JOIN sim_operation_logs ol ON ol.order_no = nc.order_no AND ol.op_no = nc.op_no"
# a work centre may be named by its code or its name ("Dimensional inspection (gauges)" - 19-Dec before run, TR17)
WORK_CENTRE = "JOIN sim_work_centres wc ON wc.work_centre_code = ol.work_centre_code"
WORK_CENTRE_FACT = ["work_centre_code", "work_centre_name"]

# every table the truth SQL reads (test: the SQL passes sql_guard.check_sql with only these)
TABLES = {"sim_warranty_claims", "sim_material_lots", "sim_suppliers", "sim_serials", "sim_material_issues",
          "sim_operation_logs", "sim_nonconformances", "sim_inspection_results", "sim_serial_allocations",
          "sim_service_tickets", "sim_as_built_lines", "dim_customers", "sim_work_centres"}

KINDS = ("backward", "forward", "ranking")

ITEMS = [
    # ------------------------------------------------------------------ backward (7)
    {"id": "TR01", "kind": "backward",
     "question": "Warranty claim CLM-00002: which pump serial number was it for, which supplier lot is suspected, and "
                 "which supplier delivered that lot?",
     "truth": {"main": ("SELECT c.serial_no, c.suspected_item_code, c.suspected_lot_no, s.supplier_id, s.supplier_name "
                        "FROM sim_warranty_claims c " + SUPPLIER.format(lot="c.suspected_lot_no")
                        + " WHERE c.claim_no = %s", ("CLM-00002",))},
     "facts": [{"col": "serial_no", "label": "pump serial"}, {"col": "suspected_lot_no", "label": "suspected lot"},
               {"col": SUPPLIER_FACT, "label": "supplier"}],
     "pick": "the first claim (by claim_no) with decision 'Accepted' whose suspected lot is a supplier delivery: "
             "SELECT c.claim_no FROM sim_warranty_claims c JOIN sim_material_lots l ON l.lot_no = c.suspected_lot_no "
             "WHERE c.decision = 'Accepted' AND l.lot_kind = 'Supplier delivery' ORDER BY c.claim_no LIMIT 1"},

    {"id": "TR02", "kind": "backward",
     "question": "Which suppliers delivered the material that went into pump serial SN-TP-1351-001, including its "
                 "sub-assemblies and machined parts, and how many different supplier lots were used?",
     "truth": {"main": (UP + "SELECT l.supplier_id, s.supplier_name, COUNT(DISTINCT l.lot_no) AS lots FROM ord "
                        "JOIN sim_material_issues mi ON mi.order_no = ord.order_no "
                        "JOIN sim_material_lots l ON l.lot_no = mi.lot_no AND l.lot_kind = 'Supplier delivery' "
                        "JOIN sim_suppliers s ON s.supplier_id = l.supplier_id "
                        "GROUP BY l.supplier_id, s.supplier_name ORDER BY l.supplier_id", ("SN-TP-1351-001",)),
               "total": (UP + "SELECT COUNT(DISTINCT l.lot_no) AS lots FROM ord "
                         "JOIN sim_material_issues mi ON mi.order_no = ord.order_no "
                         "JOIN sim_material_lots l ON l.lot_no = mi.lot_no AND l.lot_kind = 'Supplier delivery'",
                         ("SN-TP-1351-001",))},
     "facts": [{"col": SUPPLIER_FACT, "label": "supplier"},
               {"q": "total", "col": "lots", "label": "supplier lots", "number": True}],
     "pick": "the serial of the first claim (by claim_no) on a TP pump (serial SN-TP-...) whose suspected lot is a "
             "supplier delivery: SELECT c.serial_no FROM sim_warranty_claims c JOIN sim_material_lots l ON "
             "l.lot_no = c.suspected_lot_no WHERE l.lot_kind = 'Supplier delivery' AND c.serial_no LIKE 'SN-TP-%' "
             "ORDER BY c.claim_no LIMIT 1"},

    {"id": "TR03", "kind": "backward",
     "question": "Which CNC work centres machined the parts of pump serial SN-TP-1442-005, and which machines are "
                 "they?",
     "truth": {"main": (UP + "SELECT DISTINCT ol.work_centre_code, wc.work_centre_name, ol.machine_id FROM ord "
                        "JOIN sim_operation_logs ol ON ol.order_no = ord.order_no " + WORK_CENTRE
                        + " WHERE ol.work_centre_code LIKE 'CNC-%%' ORDER BY ol.work_centre_code", ("SN-TP-1442-005",))},
     "facts": [{"col": WORK_CENTRE_FACT, "label": "work centre"}, {"col": "machine_id", "label": "machine"}],
     "pick": "the serial of the first claim (by claim_no) whose orders (UP) ran an operation on CNC-MC01 or CNC-MC02 "
             "(the 2 work centres with a machine): for each claim in claim_no order, UP + SELECT 1 FROM ord JOIN "
             "sim_operation_logs ol ON ol.order_no = ord.order_no WHERE ol.work_centre_code IN ('CNC-MC01', "
             "'CNC-MC02') - the first with a row (CLM-00032)"},

    {"id": "TR04", "kind": "backward",
     "question": "Pump serial SN-CP-0023-008 came back under warranty. Were any nonconformances raised on the "
                 "production orders that built it or its parts? Give the NC numbers and defect codes.",
     "truth": {"main": (UP + "SELECT nc.nc_no, nc.order_no, nc.defect_code, nc.defect_description FROM ord "
                        "JOIN sim_nonconformances nc ON nc.order_no = ord.order_no ORDER BY nc.nc_no",
                        ("SN-CP-0023-008",))},
     "facts": [{"col": "nc_no", "label": "NC"}, {"col": "defect_code", "label": "defect code"}],
     "pick": "the serial of the first claim (by claim_no) whose orders (UP) have 2 to 4 nonconformances: for each "
             "claim in claim_no order, UP + SELECT nc.nc_no FROM ord JOIN sim_nonconformances nc ON nc.order_no = "
             "ord.order_no - the first with 2-4 rows (CLM-00004)"},

    {"id": "TR05", "kind": "backward",
     "question": "What inspection results were recorded for pump serial SN-HM-0043-013: how many checks, how many "
                 "failed, and which nonconformance was raised for the failure?",
     "truth": {"main": ("SELECT COUNT(*) AS checks, SUM(result <> 'Pass') AS failed FROM sim_inspection_results "
                        "WHERE serial_no = %s", ("SN-HM-0043-013",)),
               "fails": ("SELECT nc_no FROM sim_inspection_results WHERE serial_no = %s AND result <> 'Pass' "
                         "AND nc_no IS NOT NULL ORDER BY result_id", ("SN-HM-0043-013",))},
     "facts": [{"col": "checks", "label": "checks", "number": True},
               {"col": "failed", "label": "failed checks", "number": True},
               {"q": "fails", "col": "nc_no", "label": "NC of the failure"}],
     "pick": "the serial of the first claim (by claim_no) with at least one failed inspection result: for each claim "
             "in claim_no order, SELECT SUM(result <> 'Pass') FROM sim_inspection_results WHERE serial_no = <serial> "
             "(index ix_sim_inspection_results_serial_no) - the first above 0 (CLM-00006)"},

    {"id": "TR06", "kind": "backward",
     "question": "Warranty claim CLM-00013 was rejected. Which production order built that pump, when was the pump "
                 "released, and in which shipment and to which customer did it go?",
     "truth": {"main": ("SELECT s.order_no, s.released_at, a.shipment_no, cu.customer_name FROM sim_warranty_claims c "
                        "JOIN sim_serials s ON s.serial_no = c.serial_no "
                        "LEFT JOIN sim_serial_allocations a ON a.serial_no = c.serial_no "
                        "LEFT JOIN dim_customers cu ON cu.customer_id = a.customer_id WHERE c.claim_no = %s",
                        ("CLM-00013",))},
     "facts": [{"col": "order_no", "label": "production order"}, {"col": "released_at", "label": "release date"},
               {"col": "shipment_no", "label": "shipment"}, {"col": "customer_name", "label": "customer"}],
     "pick": "the first claim (by claim_no) with decision 'Rejected' whose suspected lot is a supplier delivery "
             "(as TR01 with decision = 'Rejected')"},

    {"id": "TR07", "kind": "backward",
     "question": "Service ticket TKT-00004: which pump is it, which supplier lot did its motor come from, and which "
                 "supplier delivered that motor lot?",
     "truth": {"main": ("SELECT t.serial_no, a.lot_no, s.supplier_id, s.supplier_name FROM sim_service_tickets t "
                        "JOIN sim_as_built_lines a ON a.serial_no = t.serial_no AND a.role = 'Motor' "
                        + SUPPLIER.format(lot="a.lot_no") + " WHERE t.ticket_no = %s", ("TKT-00004",))},
     "facts": [{"col": "serial_no", "label": "pump serial"}, {"col": "lot_no", "label": "motor lot"},
               {"col": SUPPLIER_FACT, "label": "supplier"}],
     "pick": "the first service ticket (by ticket_no) with a warranty claim whose pump has a Motor line in its "
             "as-built record: SELECT t.ticket_no FROM sim_service_tickets t JOIN sim_as_built_lines a ON "
             "a.serial_no = t.serial_no AND a.role = 'Motor' WHERE t.claim_no IS NOT NULL ORDER BY t.ticket_no LIMIT 1"},

    # ------------------------------------------------------------------ forward (7)
    {"id": "TR08", "kind": "forward",
     "question": "Bearing lot LOT-PP-BRG-L-001 from our supplier: how many pumps were built with it, how many of "
                 "those pumps have shipped, and to how many customers?",
     "truth": {"main": (DOWN + "SELECT (SELECT COUNT(*) FROM pumps) AS pumps, COUNT(DISTINCT a.serial_no) AS shipped, "
                        "COUNT(DISTINCT a.customer_id) AS customers FROM pumps " + SHIPPED, ("LOT-PP-BRG-L-001",))},
     "facts": [{"col": "pumps", "label": "pumps built", "number": True},
               {"col": "shipped", "label": "pumps shipped", "number": True},
               {"col": "customers", "label": "customers", "number": True}],
     "pick": "the first bearing supplier lot: SELECT lot_no FROM sim_material_lots WHERE lot_kind = 'Supplier "
             "delivery' AND item_code LIKE 'PP-BRG-%' ORDER BY lot_no LIMIT 1 (a bearing goes into the pump head "
             "sub-assembly, so the trace needs two order levels)"},

    {"id": "TR09", "kind": "forward",
     "question": "Raw material lot LOT-RM0001-081: in which shipments did pumps made with it leave our factory?",
     "truth": {"main": (DOWN + "SELECT a.shipment_no, COUNT(*) AS pumps FROM pumps " + SHIPPED
                        + " GROUP BY a.shipment_no ORDER BY a.shipment_no", ("LOT-RM0001-081",))},
     "facts": [{"col": "shipment_no", "label": "shipment"}],
     "pick": "the first raw-material supplier lot (by lot_no; item RM...) whose pumps (DOWN) left in 2 to 5 "
             "shipments: for each SELECT lot_no FROM sim_material_lots WHERE lot_kind = 'Supplier delivery' AND "
             "item_code LIKE 'RM%' ORDER BY lot_no, DOWN + SELECT COUNT(DISTINCT a.shipment_no) FROM pumps " + SHIPPED},

    {"id": "TR10", "kind": "forward",
     "question": "How many nonconformances were raised in September 2026 on material from supplier SUP07, and what "
                 "were the most common defect codes?",
     "truth": {"main": ("SELECT COUNT(*) AS ncs FROM sim_nonconformances nc "
                        "JOIN sim_material_lots l ON l.lot_no = nc.lot_no "
                        "WHERE l.supplier_id = %s AND nc.detected_at >= %s AND nc.detected_at < %s",
                        ("SUP07", "2026-09-01", "2026-10-01")),
               "defects": ("SELECT nc.defect_code, COUNT(*) AS n FROM sim_nonconformances nc "
                           "JOIN sim_material_lots l ON l.lot_no = nc.lot_no "
                           "WHERE l.supplier_id = %s AND nc.detected_at >= %s AND nc.detected_at < %s "
                           "GROUP BY nc.defect_code ORDER BY n DESC, nc.defect_code LIMIT 3",
                           ("SUP07", "2026-09-01", "2026-10-01"))},
     "facts": [{"col": "ncs", "label": "nonconformances", "number": True},
               {"q": "defects", "col": "defect_code", "label": "top defect code", "rows": 2, "tie": "n"}],
     "pick": "the supplier with the fewest supplier-lot NCs per month in Jul-Oct 2026 that still has some (SUP07, "
             "11-18 a month): SELECT l.supplier_id, DATE_FORMAT(nc.detected_at, '%Y-%m'), COUNT(*) FROM "
             "sim_nonconformances nc JOIN sim_material_lots l ON l.lot_no = nc.lot_no WHERE nc.detected_at >= "
             "'2026-07-01' GROUP BY 1, 2; September = the last full month before the data's end (31-Oct-2026)"},

    {"id": "TR11", "kind": "forward",
     "question": "In October 2026, how many production orders ran on work centre CNC-MC01 (machine MC01), and how "
                 "many nonconformances were raised at that work centre?",
     "truth": {"main": ("SELECT COUNT(DISTINCT ol.order_no) AS orders, "
                        "(SELECT COUNT(*) FROM sim_nonconformances nc " + NC_WORK_CENTRE
                        + " WHERE ol.work_centre_code = %s AND nc.detected_at >= %s AND nc.detected_at < %s) AS ncs "
                        "FROM sim_operation_logs ol "
                        "WHERE ol.work_centre_code = %s AND ol.run_start >= %s AND ol.run_start < %s",
                        ("CNC-MC01", "2026-10-01", "2026-11-01", "CNC-MC01", "2026-10-01", "2026-11-01"))},
     "facts": [{"col": "orders", "label": "production orders", "number": True},
               {"col": "ncs", "label": "nonconformances", "number": True}],
     "pick": "CNC-MC01 = the first of the 2 work centres with a machine (sim_work_centres.machine_id); October 2026 = "
             "the last month of the data"},

    {"id": "TR12", "kind": "forward",
     "question": "Which customers received pumps whose parts were machined on work centre CNC-MC02 on 8-Sep-2026, "
                 "and how many such pumps were built and shipped?",
     "truth": {"main": (DOWN_WORK_CENTRE_DAY + "SELECT cu.customer_name, COUNT(*) AS pumps FROM pumps " + SHIPPED
                        + " JOIN dim_customers cu ON cu.customer_id = a.customer_id "
                        "GROUP BY cu.customer_name ORDER BY pumps DESC, cu.customer_name",
                        ("CNC-MC02", "2026-09-08", "2026-09-08")),
               "totals": (DOWN_WORK_CENTRE_DAY + "SELECT (SELECT COUNT(*) FROM pumps) AS built, "
                          "COUNT(DISTINCT a.serial_no) AS shipped FROM pumps " + SHIPPED,
                          ("CNC-MC02", "2026-09-08", "2026-09-08"))},
     "facts": [{"col": "customer_name", "label": "customer"},
               {"q": "totals", "col": "built", "label": "pumps built", "number": True},
               {"q": "totals", "col": "shipped", "label": "pumps shipped", "number": True}],
     "pick": "the first day from 1-Sep-2026 on which CNC-MC02 ran and at least 20 of the pumps it fed (DOWN from the "
             "lots of that day's orders) have shipped: SELECT DISTINCT DATE(run_start) FROM sim_operation_logs WHERE "
             "work_centre_code = 'CNC-MC02' AND run_start >= '2026-09-01' ORDER BY 1, then the totals query per day"},

    {"id": "TR13", "kind": "forward",
     "question": "Warranty claim CLM-00683 names a suspected supplier lot. How many other pumps were built with "
                 "that same lot, and which customers have them?",
     "truth": {"main": ("SELECT c.suspected_lot_no FROM sim_warranty_claims c WHERE c.claim_no = %s", ("CLM-00683",)),
               "others": (DOWN_CLAIM + "SELECT COUNT(*) AS pumps FROM pumps WHERE pumps.serial_no <> "
                          "(SELECT serial_no FROM sim_warranty_claims WHERE claim_no = %s)", ("CLM-00683", "CLM-00683")),
               "customers": (DOWN_CLAIM + "SELECT cu.customer_name, COUNT(*) AS pumps FROM pumps " + SHIPPED
                             + " JOIN dim_customers cu ON cu.customer_id = a.customer_id WHERE pumps.serial_no <> "
                             "(SELECT serial_no FROM sim_warranty_claims WHERE claim_no = %s) "
                             "GROUP BY cu.customer_name ORDER BY pumps DESC, cu.customer_name LIMIT 4",
                             ("CLM-00683", "CLM-00683")),
               "count": (DOWN_CLAIM + "SELECT COUNT(DISTINCT a.customer_id) AS customers FROM pumps " + SHIPPED
                         + " WHERE pumps.serial_no <> (SELECT serial_no FROM sim_warranty_claims WHERE "
                         "claim_no = %s)", ("CLM-00683", "CLM-00683"))},
     "facts": [{"col": "suspected_lot_no", "label": "suspected lot"},
               {"q": "others", "col": "pumps", "label": "other pumps", "number": True},
               {"q": "count", "col": "customers", "label": "customers", "number": True},
               {"q": "customers", "col": "customer_name", "label": "top customer", "rows": 3, "tie": "pumps"}],
     "pick": "claim -> suspected lot -> other pumps -> customers (owner's rule): the supplier lot named by a claim "
             "that went into the fewest production orders (ties by lot_no), and its first claim: WITH x AS (SELECT "
             "c.suspected_lot_no lot, MIN(c.claim_no) first_claim FROM sim_warranty_claims c JOIN sim_material_lots "
             "l ON l.lot_no = c.suspected_lot_no WHERE l.lot_kind = 'Supplier delivery' GROUP BY 1) SELECT "
             "first_claim FROM x ORDER BY (SELECT COUNT(DISTINCT order_no) FROM sim_material_issues mi WHERE "
             "mi.lot_no = x.lot), x.lot LIMIT 1"},

    {"id": "TR14", "kind": "forward",
     "question": "Claim CLM-01933 suspects a supplier lot. How many other pumps share that lot, how many customers "
                 "received them, and did any of those pumps also get a warranty claim?",
     "truth": {"main": (DOWN_CLAIM + "SELECT COUNT(*) AS pumps FROM pumps WHERE pumps.serial_no <> "
                        "(SELECT serial_no FROM sim_warranty_claims WHERE claim_no = %s)", ("CLM-01933", "CLM-01933")),
               "customers": (DOWN_CLAIM + "SELECT COUNT(DISTINCT a.customer_id) AS customers FROM pumps " + SHIPPED
                             + " WHERE pumps.serial_no <> (SELECT serial_no FROM sim_warranty_claims WHERE "
                             "claim_no = %s)", ("CLM-01933", "CLM-01933")),
               "claims": (DOWN_CLAIM + "SELECT w.claim_no FROM pumps JOIN sim_warranty_claims w ON w.serial_no = "
                          "pumps.serial_no WHERE w.claim_no <> %s ORDER BY w.claim_no", ("CLM-01933", "CLM-01933"))},
     "facts": [{"col": "pumps", "label": "other pumps", "number": True},
               {"q": "customers", "col": "customers", "label": "customers", "number": True},
               {"q": "claims", "col": "claim_no", "label": "other claim", "rows": 5}],
     "pick": "as TR13, but among the supplier lots named by exactly 2 claims: the lot in the fewest production "
             "orders (ties by lot_no) and its first claim (LOT-PP-MOT-0220-153)"},

    # ------------------------------------------------------------------ ranking (6)
    {"id": "TR15", "kind": "ranking",
     "question": "Rank our suppliers by the number of warranty claims in 2026 that name one of their lots as the "
                 "suspected lot. How many claims each?",
     "truth": {"main": ("SELECT s.supplier_id, s.supplier_name, COUNT(*) AS n FROM sim_warranty_claims c "
                        + SUPPLIER.format(lot="c.suspected_lot_no")
                        + " WHERE c.claim_date >= %s AND c.claim_date < %s GROUP BY s.supplier_id, s.supplier_name "
                        "ORDER BY n DESC, s.supplier_id LIMIT 4", ("2026-01-01", "2027-01-01"))},
     "facts": [{"col": SUPPLIER_FACT, "label": "supplier", "rows": 3, "tie": "n"},
               {"col": "n", "label": "claims", "number": True, "rows": 3, "tie": "n"}],
     "pick": "calendar year 2026 (the claims run to 31-Oct-2026)"},

    {"id": "TR16", "kind": "ranking",
     "question": "Rank our suppliers by the number of nonconformances raised on their material lots in FY 2025-26. "
                 "Which 3 are at the top?",
     "truth": {"main": ("SELECT s.supplier_id, s.supplier_name, COUNT(*) AS n FROM sim_nonconformances nc "
                        + SUPPLIER.format(lot="nc.lot_no")
                        + " WHERE nc.detected_at >= %s AND nc.detected_at < %s GROUP BY s.supplier_id, s.supplier_name "
                        "ORDER BY n DESC, s.supplier_id LIMIT 4", ("2025-04-01", "2026-04-01"))},
     "facts": [{"col": SUPPLIER_FACT, "label": "supplier", "rows": 3, "tie": "n"},
               {"col": "n", "label": "nonconformances", "number": True, "rows": 3, "tie": "n"}],
     "pick": "FY 2025-26 = 1-Apr-2025 to 31-Mar-2026 (dim_calendar financial_year '2526')"},

    {"id": "TR17", "kind": "ranking",
     "question": "Which 5 work centres had the most nonconformances in 2026, and how many each?",
     "truth": {"main": ("SELECT ol.work_centre_code, wc.work_centre_name, COUNT(*) AS n FROM sim_nonconformances nc "
                        + NC_WORK_CENTRE + " " + WORK_CENTRE
                        + " WHERE nc.detected_at >= %s AND nc.detected_at < %s "
                        "GROUP BY ol.work_centre_code, wc.work_centre_name "
                        "ORDER BY n DESC, ol.work_centre_code LIMIT 6", ("2026-01-01", "2027-01-01"))},
     "facts": [{"col": WORK_CENTRE_FACT, "label": "work centre", "rows": 5, "tie": "n"},
               {"col": "n", "label": "nonconformances", "number": True, "rows": 3, "tie": "n"}],
     "pick": "calendar year 2026; an NC's work centre is the work centre of its operation (order_no + op_no)"},

    {"id": "TR18", "kind": "ranking",
     "question": "Which supplier lots are linked to the most warranty claims? Give the top 3 lots, their supplier "
                 "and the number of claims.",
     "truth": {"main": ("SELECT c.suspected_lot_no, s.supplier_id, s.supplier_name, COUNT(*) AS n "
                        "FROM sim_warranty_claims c " + SUPPLIER.format(lot="c.suspected_lot_no")
                        + " GROUP BY c.suspected_lot_no, s.supplier_id, s.supplier_name "
                        "ORDER BY n DESC, c.suspected_lot_no LIMIT 4", ())},
     "facts": [{"col": "suspected_lot_no", "label": "lot", "rows": 3, "tie": "n"},
               {"col": "n", "label": "claims", "number": True, "rows": 3, "tie": "n"},
               {"col": SUPPLIER_FACT, "label": "supplier of the top lot", "rows": 1}],
     "pick": "all claims (the question names no period)"},

    {"id": "TR19", "kind": "ranking",
     "question": "What were the top 3 defect codes by number of nonconformances from July to September 2026?",
     "truth": {"main": ("SELECT nc.defect_code, COUNT(*) AS n FROM sim_nonconformances nc "
                        "WHERE nc.detected_at >= %s AND nc.detected_at < %s GROUP BY nc.defect_code "
                        "ORDER BY n DESC, nc.defect_code LIMIT 4", ("2026-07-01", "2026-10-01"))},
     "facts": [{"col": "defect_code", "label": "defect code", "rows": 3, "tie": "n"},
               {"col": "n", "label": "nonconformances", "number": True, "rows": 3, "tie": "n"}],
     "pick": "Jul-Sep 2026 = the last full quarter of the data"},

    {"id": "TR20", "kind": "ranking",
     "question": "Which part was the suspected item in the most warranty claims in 2026, how many claims, and which "
                 "supplier delivers that part?",
     "truth": {"main": ("SELECT c.suspected_item_code, COUNT(*) AS n FROM sim_warranty_claims c "
                        "WHERE c.claim_date >= %s AND c.claim_date < %s AND c.suspected_item_code IS NOT NULL "
                        "GROUP BY c.suspected_item_code ORDER BY n DESC, c.suspected_item_code LIMIT 2",
                        ("2026-01-01", "2027-01-01")),
               "supplier": ("SELECT DISTINCT s.supplier_id, s.supplier_name FROM sim_material_lots l "
                            "JOIN sim_suppliers s ON s.supplier_id = l.supplier_id "
                            "WHERE l.lot_kind = 'Supplier delivery' AND l.item_code = (SELECT c.suspected_item_code "
                            "FROM sim_warranty_claims c WHERE c.claim_date >= %s AND c.claim_date < %s "
                            "AND c.suspected_item_code IS NOT NULL GROUP BY c.suspected_item_code "
                            "ORDER BY COUNT(*) DESC, c.suspected_item_code LIMIT 1) ORDER BY s.supplier_id",
                            ("2026-01-01", "2027-01-01"))},
     "facts": [{"col": "suspected_item_code", "label": "part", "rows": 1, "tie": "n"},
               {"col": "n", "label": "claims", "number": True, "rows": 1, "tie": "n"},
               {"q": "supplier", "col": SUPPLIER_FACT, "label": "supplier"}],
     "pick": "calendar year 2026"},
]
