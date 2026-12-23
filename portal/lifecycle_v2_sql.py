"""The reads of the Product Lifecycle page v2 (19-Dec, lifecycle_v2.py): fixed SQL, driver parameters, read-only
(warehouse.run_select_params), no AI call, nothing written. One scope = all products | one product | one customer
order line, optionally narrowed to a date range (each table's own event date). Every read is a MySQL GROUP BY (per
calendar month and a status / category column) or a short LIMIT list, so the reply is built from a few hundred rows.

read(scope) -> {"tables": set, "as_of": date, "today": date, <name>: [rows] | None (table not there)} - kept
CACHE_SECONDS per scope (clear_cache()). The reads run side by side (production.together); the big all-products
reads go through production.heavy (at most HEAVY_AT_ONCE at once). The LAZY reads (operation logs, material issues,
serials, order requirements) are not in read(scope): read_extra(scope, stage) reads them when that stage's popup
opens (facts["lazy"] = the names not read yet). GROUP BY CONCAT(col, '') makes MySQL scan the table instead of walking
a secondary index row by row (several times faster on the big sim_* tables).

How a scope narrows each table (product = finished-product code, order = one real sales order line):
    sim_rfqs                 product_code | sales_order_line_id (a Won RFQ line is the real SO line)
    fact_sales_order_lines   product_id | sales_order_line_id
    fact_invoice_lines       product_id | product_id + so_number + so_date (the order-to-sale link rule)
    sim_serial_allocations   product_code | product_code + so_number + so_date
    sim_production_orders    the order trees (top_order_no) of the product's finished-product orders | of the
                             serials allocated to the order line's invoices
    sim_operation_logs, sim_material_issues, sim_order_requirements, sim_serials: the orders above
    sim_purchase_order_lines the POs of the lots issued to those orders
    sim_shipments            the shipments of the allocations above
    sim_service_tickets, sim_warranty_claims, sim_returns_warranty: product_code | the allocated serials
    ml_demand_forecast       product_code (an order line: its product)
    sim_nonconformances      the production orders above (popup-only, LAZY)
    sim_capacity_plan, sim_outside_process_orders, ml_reorder_plan: plant-wide, read for all products only (ALL_ONLY)
23-Dec (one pump at a time: nothing plant-wide may show for one product or order line) - read for these scopes only
(SCOPED_ONLY): "parts" = the item codes of the product's bill of materials (they narrow the material plan and the
reorder plan), "reorder_items" = the reorder plan per material, "machine_runs" / "machine_alarms" = the machine runs that
made the product. SCOPED_SQL: a purchase order line counts with the product's share of its lot (the quantity issued to
its orders / the quantity received - a lot serves several products); a customer segment's sales are the sales of this
product.
Date range (from / to, inclusive): enquiry_date, order_date, invoice_date, production order_date, PO order_date,
allocation invoice_date, shipment invoice_date, ticket opened_at, claim claim_date, credit note note_date, serial
assembled_at, capacity month.
"""
import datetime
import logging
import threading
import time

from . import production
from .lifecycle import Unavailable
from .rag import agent, warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 300
MAX_ROWS = 50_000
FINISHED = "Finished product"
MATERIAL_PO = "Material"
RETURN_KIND = "Return from outside processing"
ASSUMED_COST = "Assumed margin by category"
SUPPLIER_LOT = "Supplier delivery"
MYSQL_DOWN = "The lifecycle records (MySQL) can't be read right now - please try again in a minute."


def _month(column):
    return f"SUBSTR(CAST({column} AS CHAR), 1, 7)"


# ---------- the scope filters: name -> {level: (sql, parameter keys)}; "all" = 1 = 1 ----------

_ALLOC = {"product": ("a.product_code = %s", ("code",)),
          "order": ("a.product_code = %s AND a.so_number = %s AND a.so_date = %s", ("code", "so", "so_date"))}


def _alloc_sub(column, level):
    sql, keys = _ALLOC[level]
    return f"SELECT a.{column} FROM sim_serial_allocations a WHERE {sql}", keys


def _orders_filter(level):
    if level == "product":
        return ("o.top_order_no IN (SELECT t.order_no FROM sim_production_orders t WHERE t.item_code = %s "
                "AND t.order_level = 'Finished product')", ("code",))
    sub, keys = _alloc_sub("serial_no", "order")
    return f"o.top_order_no IN (SELECT sr2.order_no FROM sim_serials sr2 WHERE sr2.serial_no IN ({sub}))", keys


def _in_orders(alias, level):
    sql, keys = _orders_filter(level)
    return f"{alias}.order_no IN (SELECT o.order_no FROM sim_production_orders o WHERE {sql})", keys


def _filter(name, level):
    """(sql, parameter keys) of a table's scope filter."""
    if level == "all":
        return "1 = 1", ()
    if name == "rfq":
        return ("r.product_code = %s", ("code",)) if level == "product" else ("r.sales_order_line_id = %s", ("lid",))
    if name == "so":
        return ("s.product_id = %s", ("pid",)) if level == "product" else ("s.sales_order_line_id = %s", ("lid",))
    if name == "inv":
        return (("f.product_id = %s", ("pid",)) if level == "product"
                else ("f.product_id = %s AND f.so_number = %s AND f.so_date = %s", ("pid", "so", "so_date")))
    if name == "alloc":
        return _ALLOC[level]
    if name == "orders":
        return _orders_filter(level)
    if name in ("logs", "issues", "reqs"):
        return _in_orders({"logs": "g", "issues": "i", "reqs": "q"}[name], level)
    if name == "serials":
        if level == "product":
            return "sr.item_code = %s", ("code",)
        sub, keys = _alloc_sub("serial_no", "order")
        return f"sr.serial_no IN ({sub})", keys
    if name == "pos":
        sql, keys = _in_orders("i", level)
        return f"p.lot_no IN (SELECT i.lot_no FROM sim_material_issues i WHERE {sql})", keys
    if name == "ships":
        sub, keys = _alloc_sub("shipment_no", level)
        return f"sh.shipment_no IN ({sub})", keys
    if name in ("tickets", "claims", "returns"):
        alias = {"tickets": "t", "claims": "c", "returns": "w"}[name]
        if level == "product":
            return f"{alias}.product_code = %s", ("code",)
        sub, keys = _alloc_sub("serial_no", "order")
        return f"{alias}.serial_no IN ({sub})", keys
    if name == "demand":
        return "d.product_code = %s", ("code",)
    if name == "parts":
        return "h.parent_item_code = %s", ("code",)
    if name == "machine_runs":
        return "m.product_code = %s", ("code",)
    if name == "machine_alarms":
        return "r.product_code = %s", ("code",)
    if name == "segments":
        if level == "product":
            return ("g.customer_id IN (SELECT s.customer_id FROM fact_sales_order_lines s WHERE s.product_id = %s)",
                    ("pid",))
        return "g.customer_code = %s", ("customer",)
    raise ValueError(name)


# ---------- the reads: name -> (tables it needs, scope filter name, date column, SQL with {scope} {dates}, head
# parameters (before the scope's), levels it runs at) ----------

HEAD_AS_OF, HEAD_TODAY = "as_of", "today"
READS = {
    "rfq_m": (("sim_rfqs",), "rfq", "r.enquiry_date",
              "SELECT " + _month("r.enquiry_date") + " AS month, r.status AS status, r.lost_reason AS reason, "
              "COUNT(*) AS n, SUM(CASE WHEN r.quote_no IS NOT NULL THEN r.qty * r.quoted_unit_price_inr ELSE 0 END) "
              "AS value, SUM(CASE WHEN r.quote_no IS NOT NULL THEN 1 ELSE 0 END) AS quoted, "
              "SUM(r.quoted_margin_pct) AS margin_sum, SUM(CASE WHEN r.quoted_margin_pct IS NOT NULL THEN 1 ELSE 0 END)"
              " AS margin_n, SUM(r.estimated_unit_cost_inr) AS cost_sum, SUM(r.quoted_unit_price_inr) AS price_sum, "
              "SUM(CASE WHEN r.estimated_unit_cost_inr IS NOT NULL THEN 1 ELSE 0 END) AS cost_n, "
              "SUM(CASE WHEN r.cost_basis = %s THEN 1 ELSE 0 END) AS assumed, "
              "SUM(CASE WHEN r.status = 'Open' THEN DATEDIFF(%s, r.enquiry_date) ELSE 0 END) AS open_age "
              "FROM sim_rfqs r WHERE {scope}{dates} GROUP BY " + _month("r.enquiry_date") + ", r.status, r.lost_reason",
              (ASSUMED_COST, HEAD_AS_OF)),
    "rfq_open": (("sim_rfqs",), "rfq", "r.enquiry_date",
                 "SELECT r.rfq_no, r.rfq_line_no, r.enquiry_date, r.product_code, r.customer_id, "
                 "r.qty * r.quoted_unit_price_inr AS value FROM sim_rfqs r WHERE r.status = 'Open' AND {scope}{dates} "
                 "ORDER BY r.enquiry_date, r.rfq_no LIMIT 5", ()),
    "rfq_ids": (("sim_rfqs",), "rfq", "r.enquiry_date",
                "SELECT r.rfq_no, r.status, r.enquiry_date FROM sim_rfqs r WHERE {scope}{dates} "
                "ORDER BY r.enquiry_date DESC, r.rfq_no LIMIT 5", ()),
    "ship_ids": (("sim_shipments", "sim_serial_allocations"), "ships", "sh.invoice_date",
                 "SELECT sh.shipment_no, sh.status, sh.invoice_number FROM sim_shipments sh WHERE {scope}{dates} "
                 "ORDER BY sh.invoice_date DESC, sh.shipment_no LIMIT 5", ()),
    "scrap_orders": (("sim_production_orders",), "orders", "o.order_date",
                     "SELECT o.order_no, o.item_code, o.order_level, o.scrap_qty FROM sim_production_orders o "
                     "WHERE o.scrap_qty > 0 AND {scope}{dates} ORDER BY o.scrap_qty DESC, o.order_no LIMIT 5", ()),
    "so_m": (("fact_sales_order_lines",), "so", "s.order_date",
             "SELECT " + _month("s.order_date") + " AS month, s.status AS status, COUNT(*) AS n, SUM(s.quantity) AS qty, "
             "SUM(s.total_amount) AS value, SUM(CASE WHEN s.status = 'Open' AND s.delivery_date < %s THEN 1 ELSE 0 "
             "END) AS past_due, SUM(CASE WHEN s.status = 'Open' AND s.delivery_date < %s THEN s.total_amount ELSE 0 "
             "END) AS past_due_value FROM fact_sales_order_lines s WHERE s.order_date <= %s AND {scope}{dates} "
             "GROUP BY " + _month("s.order_date") + ", s.status", (HEAD_AS_OF, HEAD_AS_OF, HEAD_TODAY)),
    "so_late": (("fact_sales_order_lines", "dim_products"), "so", "s.order_date",
                "SELECT s.sales_order_line_id, s.so_number, s.order_date, s.delivery_date AS promised_date, "
                "s.total_amount, p.product_code FROM fact_sales_order_lines s JOIN dim_products p "
                "ON p.product_id = s.product_id WHERE s.status = 'Open' AND s.delivery_date < %s AND {scope}{dates} "
                "ORDER BY s.total_amount DESC, s.sales_order_line_id LIMIT 5", (HEAD_AS_OF,)),
    "inv_m": (("fact_invoice_lines",), "inv", "f.invoice_date",
              "SELECT " + _month("f.invoice_date") + " AS month, f.document_type AS kind, COUNT(*) AS n, "
              "SUM(f.net_quantity) AS qty, SUM(f.net_taxable_value) AS value FROM fact_invoice_lines f "
              "WHERE f.invoice_date <= %s AND {scope}{dates} GROUP BY " + _month("f.invoice_date") + ", f.document_type",
              (HEAD_TODAY,)),
    "unmatched": (("fact_invoice_lines", "fact_sales_order_lines"), "inv", "f.invoice_date",
                  "SELECT COUNT(*) AS n, SUM(f.net_taxable_value) AS value FROM fact_invoice_lines f "
                  "WHERE f.document_type = 'INVOICE' AND f.invoice_date <= %s AND {scope}{dates} AND NOT EXISTS "
                  "(SELECT 1 FROM fact_sales_order_lines s WHERE s.so_number = f.so_number "
                  "AND s.order_date = f.so_date AND s.product_id = f.product_id)", (HEAD_TODAY,)),
    # the real order lines (one group = so_number + order date + product, the order-to-sale link rule) against their
    # real invoice lines: ordered, invoiced, over-invoiced, first invoice date against the promised date
    "recon_m": (("fact_sales_order_lines", "fact_invoice_lines"), "recon", "s.order_date",
                "SELECT " + _month("o.order_date") + " AS month, COUNT(*) AS n_lines, SUM(o.qty) AS ordered, "
                "SUM(o.value) AS ordered_value, SUM(COALESCE(i.qty, 0)) AS invoiced, "
                "SUM(GREATEST(o.qty - COALESCE(i.qty, 0), 0)) AS remaining, "
                "SUM(CASE WHEN i.qty > o.qty THEN 1 ELSE 0 END) AS over_lines, "
                "SUM(CASE WHEN i.qty > o.qty THEN i.qty - o.qty ELSE 0 END) AS over_qty, "
                "SUM(CASE WHEN i.first_day IS NOT NULL AND o.promised IS NOT NULL THEN 1 ELSE 0 END) AS judged, "
                "SUM(CASE WHEN i.first_day IS NOT NULL AND o.promised IS NOT NULL AND i.first_day <= o.promised "
                "THEN 1 ELSE 0 END) AS by_promised "
                "FROM (SELECT s.so_number, s.order_date, s.product_id, SUM(s.quantity) AS qty, "
                "SUM(s.total_amount) AS value, MIN(s.delivery_date) AS promised FROM fact_sales_order_lines s "
                "WHERE s.status <> 'Canceled' AND s.order_date <= %s AND {scope}{dates} "
                "GROUP BY s.so_number, s.order_date, s.product_id) o LEFT JOIN (SELECT f.so_number, f.so_date, "
                "f.product_id, SUM(CASE WHEN f.document_type = 'INVOICE' THEN f.net_quantity ELSE 0 END) AS qty, "
                "MIN(CASE WHEN f.document_type = 'INVOICE' THEN f.invoice_date END) AS first_day "
                "FROM fact_invoice_lines f WHERE f.invoice_date <= %s AND f.so_number IS NOT NULL AND {inv} "
                "GROUP BY f.so_number, f.so_date, f.product_id) i ON i.so_number = o.so_number "
                "AND i.so_date = o.order_date AND i.product_id = o.product_id GROUP BY " + _month("o.order_date"),
                (HEAD_TODAY,)),
    "po_m": (("sim_purchase_order_lines", "sim_goods_receipts", "sim_material_issues"), "pos", "p.order_date",
             "SELECT " + _month("p.order_date") + " AS month, COUNT(*) AS n_lines, SUM(p.line_amount_inr) AS ordered_value, "
             "SUM(CASE WHEN g.first_at IS NOT NULL THEN 1 ELSE 0 END) AS received_lines, "
             "SUM(CASE WHEN g.first_at IS NOT NULL AND DATE(g.first_at) <= p.due_date THEN 1 ELSE 0 END) AS on_time, "
             "SUM(COALESCE(g.delivered, 0) * p.unit_price_inr) AS received_value, "
             "SUM(COALESCE(g.accepted, 0) * p.unit_price_inr) AS accepted_value, "
             "SUM(COALESCE(g.rejected, 0) * p.unit_price_inr) AS rejected_value, "
             "SUM(CASE WHEN COALESCE(g.rejected, 0) > 0 THEN 1 ELSE 0 END) AS rejected_lines, "
             "SUM(CASE WHEN g.first_at IS NOT NULL THEN DATEDIFF(g.first_at, p.order_date) ELSE 0 END) AS lead_days "
             "FROM sim_purchase_order_lines p LEFT JOIN (SELECT po_no, po_line_no, MIN(received_at) AS first_at, "
             "SUM(delivered_qty) AS delivered, SUM(accepted_qty) AS accepted, SUM(rejected_qty) AS rejected "
             "FROM sim_goods_receipts WHERE grn_kind <> %s GROUP BY po_no, po_line_no) g ON g.po_no = p.po_no "
             "AND g.po_line_no = p.line_no WHERE p.po_kind = %s AND {scope}{dates} GROUP BY " + _month("p.order_date"),
             (RETURN_KIND, MATERIAL_PO)),
    "po_items": (("sim_purchase_order_lines", "sim_goods_receipts", "sim_items", "sim_material_issues"), "pos",
                 "p.order_date",
                 "SELECT p.item_code AS item_code, MAX(it.description) AS name, SUM(g.rejected * p.unit_price_inr) "
                 "AS rejected_value, SUM(g.rejected) AS rejected_qty, MAX(p.uom) AS uom FROM sim_purchase_order_lines p "
                 "JOIN (SELECT po_no, po_line_no, SUM(rejected_qty) AS rejected FROM sim_goods_receipts "
                 "WHERE grn_kind <> %s GROUP BY po_no, po_line_no) g ON g.po_no = p.po_no AND g.po_line_no = p.line_no "
                 "LEFT JOIN sim_items it ON it.item_code = p.item_code WHERE g.rejected > 0 AND p.po_kind = %s "
                 "AND {scope}{dates} GROUP BY p.item_code ORDER BY rejected_value DESC, p.item_code LIMIT 5",
                 (RETURN_KIND, MATERIAL_PO)),
    "reqs": (("sim_order_requirements", "sim_items", "sim_production_orders"), "reqs", "q.frozen_at",
             # grouped per component first (CONCAT: a plain table scan, ~1 s for all products, not the index walk)
             "SELECT SUM(x.n) AS n_lines, SUM(x.qty * COALESCE(it.std_cost_inr, 0)) AS required_value FROM "
             "(SELECT CONCAT(q.component_item_code, '') AS c, SUM(q.required_qty) AS qty, COUNT(*) AS n "
             "FROM sim_order_requirements q WHERE {scope}{dates} GROUP BY CONCAT(q.component_item_code, '')) x "
             "JOIN sim_items it ON it.item_code = x.c WHERE it.make_or_buy = 'Buy'", ()),
    "orders_m": (("sim_production_orders",), "orders", "o.order_date",
                 "SELECT " + _month("o.order_date") + " AS month, o.order_level AS level, COUNT(*) AS orders, "
                 "SUM(o.started_qty) AS started, SUM(o.good_qty) AS good, SUM(o.rework_qty) AS rework, "
                 "SUM(o.scrap_qty) AS scrap, SUM(o.scrap_material_cost_inr) AS scrap_cost, "
                 "SUM(CASE WHEN o.actual_finish IS NOT NULL AND o.planned_finish IS NOT NULL THEN 1 ELSE 0 END) AS judged,"
                 " SUM(CASE WHEN o.actual_finish IS NOT NULL AND o.planned_finish IS NOT NULL AND o.actual_finish <= "
                 "o.planned_finish THEN 1 ELSE 0 END) AS on_time, "
                 "SUM(CASE WHEN o.status NOT IN ('Closed', 'Completed') THEN 1 ELSE 0 END) AS open_orders, "
                 "SUM(o.planned_material_cost_inr) AS plan_mat, SUM(o.actual_material_cost_inr) AS act_mat, "
                 "SUM(o.planned_operation_cost_inr) AS plan_op, SUM(o.actual_operation_cost_inr) AS act_op "
                 "FROM sim_production_orders o WHERE {scope}{dates} GROUP BY " + _month("o.order_date") + ", o.order_level",
                 ()),
    "late_orders": (("sim_production_orders",), "orders", "o.order_date",
                    "SELECT o.order_no, o.item_code, o.planned_finish, o.actual_finish, "
                    "TIMESTAMPDIFF(HOUR, o.planned_finish, o.actual_finish) AS late_hours FROM sim_production_orders o "
                    "WHERE o.order_level = 'Finished product' AND o.actual_finish > o.planned_finish AND {scope}{dates} "
                    "ORDER BY late_hours DESC, o.order_no LIMIT 5", ()),
    "ops": (("sim_operation_logs", "sim_production_orders"), "logs", "g.run_start",
            # GROUP BY CONCAT(..): a table scan (~2 s for all products) instead of the work-centre index walk (~7 s)
            "SELECT CONCAT(g.work_centre_code, '') AS wc, COUNT(*) AS logs, SUM(g.input_qty) AS input, SUM(g.good_qty) AS good, "
            "SUM(g.scrap_qty) AS scrap, SUM(g.rework_qty) AS rework, "
            "SUM(COALESCE(g.planned_setup_min, 0) + COALESCE(g.planned_run_min, 0)) AS planned_min, "
            "SUM(COALESCE(g.actual_setup_min, 0) + COALESCE(g.actual_run_min, 0) + COALESCE(g.downtime_min, 0)) "
            "AS recorded_min, SUM(COALESCE(g.downtime_min, 0)) AS downtime_min FROM sim_operation_logs g "
            "WHERE {scope}{dates} GROUP BY CONCAT(g.work_centre_code, '')", ()),
    # 19-Dec (from the removed Analytics quality card): the non-conformances of the scope's production orders
    "ncs": (("sim_nonconformances", "sim_production_orders"), "orders", "o.order_date",
            "SELECT COUNT(*) AS ncs, SUM(CASE WHEN n.status = 'Open' THEN 1 ELSE 0 END) AS open_ncs "
            "FROM sim_nonconformances n JOIN sim_production_orders o ON o.order_no = n.order_no WHERE {scope}{dates}",
            ()),
    "issues": (("sim_material_issues", "sim_production_orders"), "issues", "i.issued_at",
               "SELECT COUNT(*) AS issues, COUNT(DISTINCT i.lot_no) AS lots FROM sim_material_issues i "
               "WHERE {scope}{dates}", ()),
    "serials": (("sim_serials",), "serials", "sr.assembled_at",
                "SELECT sr.status AS status, COUNT(*) AS n, SUM(CASE WHEN sr.final_inspection_result IN "
                "('Pass', 'Pass by concession') THEN 1 ELSE 0 END) AS passed, SUM(CASE WHEN "
                "sr.final_inspection_result IN ('Fail', 'Not reached') OR sr.run_test_result = 'Fail' THEN 1 ELSE 0 END) "
                "AS failed FROM sim_serials sr WHERE {scope}{dates} GROUP BY sr.status", ()),
    "alloc_m": (("sim_serial_allocations", "sim_shipments"), "alloc", "a.invoice_date",
                "SELECT " + _month("a.invoice_date") + " AS month, COUNT(*) AS rows_n, SUM(a.qty) AS allocated, "
                "SUM(CASE WHEN a.serial_no IS NOT NULL THEN a.qty ELSE 0 END) AS serial_units, "
                "SUM(CASE WHEN a.serial_no IS NULL THEN a.qty ELSE 0 END) AS stock_units, "
                "SUM(CASE WHEN sh.packed_at IS NOT NULL THEN a.qty ELSE 0 END) AS packed, "
                "SUM(CASE WHEN sh.shipped_at IS NOT NULL AND DATE(sh.shipped_at) >= sh.invoice_date THEN a.qty ELSE 0 "
                "END) AS dispatched, SUM(CASE WHEN DATE(sh.shipped_at) < sh.invoice_date THEN a.qty ELSE 0 END) "
                "AS conflict_units FROM sim_serial_allocations a LEFT JOIN sim_shipments sh "
                "ON sh.shipment_no = a.shipment_no WHERE {scope}{dates} GROUP BY " + _month("a.invoice_date"), ()),
    "ships_m": (("sim_shipments", "sim_serial_allocations"), "ships", "sh.invoice_date",
                "SELECT " + _month("sh.invoice_date") + " AS month, COUNT(*) AS shipments, "
                "SUM(CASE WHEN sh.status = 'Delivered' THEN 1 ELSE 0 END) AS delivered, "
                "SUM(CASE WHEN sh.status = 'Delivered' AND sh.on_time = 'Y' THEN 1 ELSE 0 END) AS on_time, "
                "SUM(CASE WHEN sh.status = 'Delivered' AND sh.on_time = 'N' THEN COALESCE(sh.days_late, 0) ELSE 0 END) "
                "AS late_days, SUM(CASE WHEN sh.status <> 'Delivered' THEN 1 ELSE 0 END) AS in_transit, "
                "SUM(CASE WHEN DATE(sh.shipped_at) < sh.invoice_date THEN 1 ELSE 0 END) AS conflicts "
                "FROM sim_shipments sh WHERE {scope}{dates} GROUP BY " + _month("sh.invoice_date"), ()),
    "late_ships": (("sim_shipments", "sim_serial_allocations"), "ships", "sh.invoice_date",
                   "SELECT sh.shipment_no, sh.invoice_number, sh.days_late FROM sim_shipments sh "
                   "WHERE sh.status = 'Delivered' AND sh.on_time = 'N' AND {scope}{dates} "
                   "ORDER BY sh.days_late DESC, sh.shipment_no LIMIT 5", ()),
    "tickets_m": (("sim_service_tickets",), "tickets", "t.opened_at",
                  "SELECT " + _month("t.opened_at") + " AS month, t.category AS category, t.severity AS severity, "
                  "COUNT(*) AS n, SUM(CASE WHEN t.closed_at IS NULL THEN 1 ELSE 0 END) AS open_n, "
                  "SUM(CASE WHEN t.closed_at IS NULL THEN DATEDIFF(%s, t.opened_at) ELSE 0 END) AS open_age, "
                  "SUM(t.first_response_hours) AS resp_sum, SUM(CASE WHEN t.first_response_hours IS NOT NULL THEN 1 "
                  "ELSE 0 END) AS resp_n, SUM(CASE WHEN t.closed_at IS NOT NULL THEN TIMESTAMPDIFF(HOUR, t.opened_at, "
                  "t.closed_at) ELSE 0 END) AS close_hours, SUM(CASE WHEN t.closed_at IS NOT NULL THEN 1 ELSE 0 END) "
                  "AS closed_n FROM sim_service_tickets t WHERE {scope}{dates} GROUP BY " + _month("t.opened_at")
                  + ", t.category, t.severity", (HEAD_AS_OF,)),
    "open_tickets": (("sim_service_tickets",), "tickets", "t.opened_at",
                     "SELECT t.ticket_no, t.serial_no, t.category, t.severity, t.opened_at FROM sim_service_tickets t "
                     "WHERE t.closed_at IS NULL AND {scope}{dates} ORDER BY CASE t.severity WHEN 'High' THEN 0 "
                     "WHEN 'Medium' THEN 1 ELSE 2 END, t.opened_at, t.ticket_no LIMIT 5", ()),
    "claims_m": (("sim_warranty_claims",), "claims", "c.claim_date",
                 "SELECT " + _month("c.claim_date") + " AS month, c.decision AS decision, c.failure_mode AS mode, "
                 "COUNT(*) AS n, SUM(CASE WHEN c.suspected_lot_no IS NOT NULL THEN 1 ELSE 0 END) AS traced, "
                 "SUM(c.claim_cost_inr) AS cost FROM sim_warranty_claims c WHERE {scope}{dates} GROUP BY "
                 + _month("c.claim_date") + ", c.decision, c.failure_mode", ()),
    "claim_ids": (("sim_warranty_claims",), "claims", "c.claim_date",
                  "SELECT c.claim_no, c.serial_no, c.suspected_lot_no, c.failure_mode, c.decision, c.claim_date "
                  "FROM sim_warranty_claims c WHERE {scope}{dates} ORDER BY CASE c.decision WHEN 'Under review' THEN 0 "
                  "ELSE 1 END, c.claim_date DESC, c.claim_no LIMIT 5", ()),
    "returns": (("sim_returns_warranty",), "returns", "w.note_date",
                "SELECT w.kind AS kind, COUNT(*) AS n, SUM(w.qty) AS qty FROM sim_returns_warranty w "
                "WHERE {scope}{dates} GROUP BY w.kind", ()),
    "demand": (("ml_demand_forecast",), "demand", None,
               "SELECT d.month_start AS month_start, SUM(d.forecast_units) AS units, SUM(d.low_units) AS low, "
               "SUM(d.high_units) AS high FROM ml_demand_forecast d WHERE {scope} GROUP BY d.month_start "
               "ORDER BY d.month_start", ()),
    "segments": (("ml_customer_segments",), "segments", None,
                 "SELECT g.segment_name AS segment, COUNT(*) AS customers, SUM(g.sales_inr) AS sales, "
                 "AVG(g.recency_days) AS recency FROM ml_customer_segments g WHERE {scope} GROUP BY g.segment_name "
                 "ORDER BY customers DESC", ()),
    # 23-Dec, SCOPED_ONLY (see the module text)
    "parts": (("sim_mbom_lines", "sim_bom_headers"), "parts", None,
              "WITH RECURSIVE t AS (SELECT l.component_item_code AS code, 1 AS depth FROM sim_mbom_lines l "
              "JOIN sim_bom_headers h ON h.bom_id = l.bom_id WHERE {scope} UNION DISTINCT "
              "SELECT l.component_item_code, t.depth + 1 FROM t JOIN sim_mbom_lines l ON l.parent_item_code = t.code "
              "WHERE t.depth < 10) SELECT DISTINCT code FROM t", ()),
    "reorder_items": (("ml_reorder_plan",), None, None,
                      "SELECT material_code, risk_priority AS priority, order_by_date, reorder_qty "
                      "FROM ml_reorder_plan ORDER BY priority_rank, material_code", ()),
    "machine_runs": (("ml_maintenance_scores",), "machine_runs", "m.reading_time",
                     "SELECT COUNT(DISTINCT m.machine_id) AS machines, COUNT(DISTINCT m.run_id) AS runs, "
                     "COUNT(DISTINCT CASE WHEN m.predicted_failure_type <> 'No Failure' THEN m.run_id END) AS flagged "
                     "FROM ml_maintenance_scores m WHERE {scope}{dates}", ()),
    "machine_alarms": (("ml_maintenance_alarms", "sim_production_runs"), "machine_alarms", "a.start_time",
                       "SELECT COUNT(*) AS alarms FROM ml_maintenance_alarms a JOIN sim_production_runs r "
                       "ON r.run_id = a.run_id WHERE {scope}{dates}", ()),
}
SCOPED_ONLY = ("parts", "reorder_items", "machine_runs", "machine_alarms")
# the purchase order lines of the lots issued to the scope's orders, each with the scope's share of its lot
_SHARE = "LEAST(1, x.qty / NULLIF(p.received_qty, 0))"
_PO_SHARE_FROM = (
    "FROM (SELECT i.lot_no, SUM(i.qty) AS qty FROM sim_material_issues i WHERE {scope} GROUP BY i.lot_no) x "
    "JOIN sim_purchase_order_lines p ON p.lot_no = x.lot_no ")
_RECEIPTS = ("(SELECT po_no, po_line_no, MIN(received_at) AS first_at, SUM(delivered_qty) AS delivered, "
             "SUM(accepted_qty) AS accepted, SUM(rejected_qty) AS rejected FROM sim_goods_receipts "
             f"WHERE grn_kind <> '{RETURN_KIND}' GROUP BY po_no, po_line_no) g ON g.po_no = p.po_no "
             "AND g.po_line_no = p.line_no ")
_PO_M = ("issues", "SELECT " + _month("p.order_date") + " AS month, COUNT(*) AS n_lines, "
         f"SUM(p.line_amount_inr * {_SHARE}) AS ordered_value, "
         "SUM(CASE WHEN g.first_at IS NOT NULL THEN 1 ELSE 0 END) AS received_lines, "
         "SUM(CASE WHEN g.first_at IS NOT NULL AND DATE(g.first_at) <= p.due_date THEN 1 ELSE 0 END) AS on_time, "
         f"SUM(COALESCE(g.delivered, 0) * p.unit_price_inr * {_SHARE}) AS received_value, "
         f"SUM(COALESCE(g.accepted, 0) * p.unit_price_inr * {_SHARE}) AS accepted_value, "
         f"SUM(COALESCE(g.rejected, 0) * p.unit_price_inr * {_SHARE}) AS rejected_value, "
         "SUM(CASE WHEN COALESCE(g.rejected, 0) > 0 THEN 1 ELSE 0 END) AS rejected_lines, "
         "SUM(CASE WHEN g.first_at IS NOT NULL THEN DATEDIFF(g.first_at, p.order_date) ELSE 0 END) AS lead_days "
         + _PO_SHARE_FROM + "LEFT JOIN " + _RECEIPTS
         + f"WHERE p.po_kind = '{MATERIAL_PO}'{{dates}} GROUP BY " + _month("p.order_date"), ())
_PO_ITEMS = ("issues", f"SELECT p.item_code AS item_code, MAX(it.description) AS name, SUM(g.rejected * p.unit_price_inr "
             f"* {_SHARE}) AS rejected_value, SUM(g.rejected * {_SHARE}) AS rejected_qty, MAX(p.uom) AS uom "
             + _PO_SHARE_FROM + "JOIN " + _RECEIPTS + "LEFT JOIN sim_items it ON it.item_code = p.item_code "
             f"WHERE g.rejected > 0 AND p.po_kind = '{MATERIAL_PO}'{{dates}} GROUP BY p.item_code "
             "ORDER BY rejected_value DESC, p.item_code LIMIT 5", ())
# (name, level) -> (scope filter name, SQL, head parameters) used instead of READS' own at that level
SCOPED_SQL = {
    ("po_m", "product"): _PO_M, ("po_m", "order"): _PO_M,
    ("po_items", "product"): _PO_ITEMS, ("po_items", "order"): _PO_ITEMS,
    ("segments", "product"): (
        "inv", "SELECT g.segment_name AS segment, COUNT(*) AS customers, SUM(b.sales) AS sales, "
        "AVG(g.recency_days) AS recency FROM ml_customer_segments g JOIN (SELECT f.customer_id, "
        "SUM(f.net_taxable_value) AS sales FROM fact_invoice_lines f WHERE f.invoice_date <= %s AND {scope} "
        "GROUP BY f.customer_id) b ON b.customer_id = g.customer_id GROUP BY g.segment_name ORDER BY customers DESC",
        (HEAD_TODAY,)),
}
# plant-wide reads (no scope filter)
PLANT = {
    "capacity": (("sim_capacity_plan", "sim_work_centres"),
                 "SELECT c.month AS month, c.work_centre_code AS wc, w.work_centre_name AS name, "
                 "w.hourly_rate_inr AS rate, c.available_hours AS available, c.planned_load_hours AS planned, "
                 "c.actual_load_hours AS recorded, c.over_capacity AS over_capacity FROM sim_capacity_plan c "
                 "LEFT JOIN sim_work_centres w ON w.work_centre_code = c.work_centre_code ORDER BY c.month, c.work_centre_code"),
    "wcs": (("sim_work_centres",),
            "SELECT work_centre_code AS wc, work_centre_name AS name, hourly_rate_inr AS rate FROM sim_work_centres"),
    "runs": (("ml_run_log",),
             "SELECT l.scenario, l.run_at, l.data_to, l.metric_name, l.metric_value, l.trained_on, l.rows_written "
             "FROM ml_run_log l JOIN (SELECT scenario, MAX(run_id) AS run_id FROM ml_run_log GROUP BY scenario) x "
             "ON x.run_id = l.run_id"),
    "reorder": (("ml_reorder_plan",),
                "SELECT risk_priority AS priority, COUNT(*) AS n, SUM(CASE WHEN reorder_qty > 0 THEN 1 ELSE 0 END) "
                "AS to_order, SUM(reorder_value) AS value, MIN(order_by_date) AS first_order_by "
                "FROM ml_reorder_plan GROUP BY risk_priority"),
    "reorder_top": (("ml_reorder_plan",),
                    "SELECT material_code, material_description, risk_priority, stock_cover_days, order_by_date, "
                    "reorder_qty, reorder_value FROM ml_reorder_plan WHERE reorder_qty > 0 "
                    "ORDER BY priority_rank, material_code LIMIT 5"),
    # 19-Dec (from the removed Analytics procurement card): the outside-processing orders still holding material at a
    # vendor, per expected return day (lifecycle_v2 compares the day with the data end)
    "osp": (("sim_outside_process_orders",),
            "SELECT SUBSTR(CAST(expected_return_at AS CHAR), 1, 10) AS due, COUNT(*) AS n, "
            "SUM(held_qty * COALESCE(material_unit_price_inr, 0)) AS value FROM sim_outside_process_orders "
            "WHERE held_qty > 0 GROUP BY SUBSTR(CAST(expected_return_at AS CHAR), 1, 10)"),
}
ALL_ONLY = ("capacity", "osp", "reorder", "reorder_top")   # 23-Dec: plant-wide numbers, never for one product / order
CROSS_SELL_SQL = ("SELECT suggested_code, suggested_description, confidence_pct, lift, evidence FROM ml_cross_sell "
                  "WHERE product_code = %s ORDER BY suggestion_rank LIMIT 3")
TABLES_SQL = ("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s AND "
              "(LEFT(table_name, 4) IN ('sim_', 'fact') OR LEFT(table_name, 3) = 'ml_' OR table_name = 'dim_products')")
AS_OF_SQL = "SELECT MAX(f.invoice_date) AS d FROM fact_invoice_lines f WHERE f.invoice_date <= %s"
# the big all-products reads (they scan the sim_* tables of every product): at most production.HEAVY_AT_ONCE at once
HEAVY = ("ops", "issues", "serials", "alloc_m", "reqs", "unmatched", "recon_m", "rfq_m", "ncs")
# read only when their stage's popup opens (read_extra): the overview does not need them and they are the slow ones
LAZY = {"ops": ("production",), "issues": ("production",), "serials": ("production", "shipment"),
        "reqs": ("procurement",), "ncs": ("production",), "reorder_items": ("procurement", "planning"),
        "machine_runs": ("production",), "machine_alarms": ("production",)}
ORDER_SKIP = ("unmatched",)          # an order line's invoices are matched to it by definition

_cache = {}
_lock = threading.Lock()


def clear_cache():
    with _lock:
        _cache.clear()


def cached(key, make):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value)
    return value


def rows(sql, params=()):
    """[{column: value}] of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, list(params), MAX_ROWS)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Lifecycle v2: the records could not be read: %s", exc)
        raise Unavailable(MYSQL_DOWN) from exc
    return [{c.lower(): production._plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]


def tables():
    return cached(("tables",), lambda: {str(r["name"]).lower() for r in rows(TABLES_SQL, (warehouse.database_name(),))})


def as_of():
    """The newest real invoice date up to today (the records end there), else today."""
    today = agent.today()

    def make():
        if "fact_invoice_lines" not in tables():
            return None
        found = rows(AS_OF_SQL, (today,))
        return found[0].get("d") if found else None
    day = cached(("as_of", today), make)
    if isinstance(day, datetime.datetime):
        day = day.date()
    return min(day, today) if isinstance(day, datetime.date) else today


def _date_sql(column, scope):
    """(' AND col >= %s AND col < %s', params) of the scope's date range."""
    if not column:
        return "", []
    sql, params = "", []
    if scope.get("from"):
        sql += f" AND {column} >= %s"
        params.append(scope["from"])
    if scope.get("to"):
        sql += f" AND {column} < %s"
        params.append(scope["to"] + datetime.timedelta(days=1))
    return sql, params


def statement(name, scope, day, today):
    """(sql, params) of one scoped read."""
    _need, fname, column, sql, head = READS[name][:5]
    fname, sql, head = SCOPED_SQL.get((name, scope["level"]), (fname, sql, head))
    dates, dparams = _date_sql(column, scope)
    head_values = [day if h == HEAD_AS_OF else today if h == HEAD_TODAY else h for h in head]
    if fname == "recon":                     # two scope filters: the order lines' and the invoice lines'
        so_where, so_keys = _filter("so", scope["level"])
        inv_where, inv_keys = _filter("inv", scope["level"])
        return (sql.format(scope=so_where, dates=dates, inv=inv_where),
                head_values + [scope["keys"][k] for k in so_keys] + dparams + [today]
                + [scope["keys"][k] for k in inv_keys])
    where, keys = _filter(fname, scope["level"]) if fname else ("", ())
    return sql.format(scope=where, dates=dates), head_values + [scope["keys"][k] for k in keys] + dparams


def names_for(scope, found, only=None):
    level = scope["level"]
    out = []
    for name, spec in READS.items():
        if (name in LAZY) != (only is not None) or (only is not None and name not in only):
            continue
        if not all(t in found for t in spec[0]):
            continue
        if (level == "order" and name in ORDER_SKIP) or (level == "all" and name in SCOPED_ONLY):
            continue
        if spec[1] == "segments" and level == "order" and not scope["keys"].get("customer"):
            continue
        out.append(name)
    return out


def _scope_key(scope):
    return (scope["level"], tuple(sorted((k, str(v)) for k, v in scope["keys"].items())),
            str(scope.get("from")), str(scope.get("to")))


def read(scope):
    """The facts of one scope (see the module text), kept CACHE_SECONDS."""
    return cached(("facts",) + _scope_key(scope), lambda: _read(scope))


def _one(name, scope, day, today):
    sql, params = statement(name, scope, day, today)
    if scope["level"] == "all" and name in HEAVY:
        return production.heavy(lambda: rows(sql, params))
    return rows(sql, params)


def read_extra(scope, stage):
    """The LAZY reads of one stage's popup ({name: rows | None}), kept CACHE_SECONDS."""
    names = tuple(n for n, stages in LAZY.items() if stage in stages
                  and not (scope["level"] == "all" and n in SCOPED_ONLY))
    if not names:
        return {}

    def make():
        found = tables()
        day, today = as_of(), agent.today()
        todo = names_for(scope, found, only=names)
        try:
            got = production.together(*[lambda n=n: _one(n, scope, day, today) for n in todo])
        except production.Unavailable as exc:
            raise Unavailable(MYSQL_DOWN) from exc
        out = {n: None for n in names}
        out.update(zip(todo, got))
        return out
    return cached(("extra", names) + _scope_key(scope), make)


def _read(scope):
    found = tables()
    day, today = as_of(), agent.today()
    names = names_for(scope, found)
    plant = [n for n, (need, _sql) in PLANT.items() if all(t in found for t in need)
             and (scope["level"] == "all" or n not in ALL_ONLY)]
    makes = [lambda n=n: _one(n, scope, day, today) for n in names]
    makes += [lambda n=n: rows(PLANT[n][1]) for n in plant]
    cross = scope["level"] != "all" and "ml_cross_sell" in found
    if cross:
        makes.append(lambda: rows(CROSS_SELL_SQL, (scope["keys"]["code"],)))
    try:
        got = production.together(*makes)
    except production.Unavailable as exc:
        raise Unavailable(MYSQL_DOWN) from exc
    facts = {n: None for n in list(READS) + list(PLANT)}
    facts.update(zip(names + plant, got))
    facts["cross_sell"] = got[-1] if cross else None
    facts.update(tables=found, as_of=day, today=today, lazy=set(LAZY))
    return facts


# ---------- the drill reads (lifecycle_v2.drill) ----------

BY_PRODUCT = {   # stage -> (tables, SQL with {dates}, date column, head params): the products of a stage, ranked
    # (GROUP BY CONCAT(..) AS code: a table scan; grouping on the indexed column walks the index, ~15 s on sim_rfqs)
    "rfq": (("sim_rfqs",), "SELECT CONCAT(r.product_code, '') AS code, COUNT(*) AS n, SUM(CASE WHEN r.status = 'Won' THEN 1 ELSE 0 "
            "END) AS won, SUM(CASE WHEN r.status <> 'Open' THEN 1 ELSE 0 END) AS decided FROM sim_rfqs r "
            "WHERE 1 = 1{dates} GROUP BY code ORDER BY n DESC, code LIMIT %s", "r.enquiry_date"),
    "costing": (("sim_rfqs",), "SELECT CONCAT(r.product_code, '') AS code, COUNT(*) AS n, AVG(r.quoted_margin_pct) AS margin "
                "FROM sim_rfqs r WHERE r.quoted_margin_pct IS NOT NULL{dates} GROUP BY code "
                "HAVING COUNT(*) >= 3 ORDER BY margin, code LIMIT %s", "r.enquiry_date"),
    "order": (("fact_sales_order_lines", "dim_products"),
              "SELECT p.product_code AS code, COUNT(*) AS n, SUM(s.total_amount) AS value, "
              "SUM(CASE WHEN s.status = 'Open' THEN 1 ELSE 0 END) AS open_n FROM fact_sales_order_lines s "
              "JOIN dim_products p ON p.product_id = s.product_id WHERE s.product_id <> -1 AND s.status <> 'Canceled'"
              "{dates} GROUP BY p.product_code ORDER BY value DESC, code LIMIT %s", "s.order_date"),
    "invoice": (("fact_invoice_lines", "dim_products"),
                "SELECT p.product_code AS code, COUNT(*) AS n, SUM(f.net_taxable_value) AS value FROM "
                "fact_invoice_lines f JOIN dim_products p ON p.product_id = f.product_id WHERE f.product_id <> -1 "
                "AND f.invoice_date <= %s{dates} GROUP BY p.product_code ORDER BY value DESC, code LIMIT %s",
                "f.invoice_date", "today"),
    "planning": (("sim_production_orders",),
                 "SELECT CONCAT(o.item_code, '') AS code, COUNT(*) AS n, SUM(CASE WHEN o.actual_finish > o.planned_finish THEN 1 "
                 "ELSE 0 END) AS late FROM sim_production_orders o WHERE o.order_level = 'Finished product'{dates} "
                 "GROUP BY code ORDER BY late DESC, code LIMIT %s", "o.order_date"),
    "production": (("sim_production_orders",),
                   "SELECT CONCAT(t.item_code, '') AS code, SUM(o.started_qty) AS started, SUM(o.scrap_qty) AS scrap, "
                   "SUM(o.rework_qty) AS rework FROM sim_production_orders o JOIN sim_production_orders t "
                   "ON t.order_no = o.top_order_no WHERE 1 = 1{dates} GROUP BY code "
                   "ORDER BY scrap DESC, code LIMIT %s", "o.order_date"),
    "procurement": (("sim_production_orders",),
                    "SELECT CONCAT(t.item_code, '') AS code, SUM(o.actual_material_cost_inr) AS value, COUNT(*) AS n FROM "
                    "sim_production_orders o JOIN sim_production_orders t ON t.order_no = o.top_order_no "
                    "WHERE 1 = 1{dates} GROUP BY code ORDER BY value DESC, code LIMIT %s", "o.order_date"),
    "shipment": (("sim_serial_allocations",),
                 "SELECT CONCAT(a.product_code, '') AS code, SUM(a.qty) AS units, SUM(CASE WHEN a.serial_no IS NULL THEN a.qty "
                 "ELSE 0 END) AS stock_units FROM sim_serial_allocations a WHERE 1 = 1{dates} GROUP BY code "
                 "ORDER BY units DESC, code LIMIT %s", "a.invoice_date"),
    "delivery": (("sim_serial_allocations", "sim_shipments"),
                 "SELECT CONCAT(a.product_code, '') AS code, COUNT(DISTINCT a.shipment_no) AS n, COUNT(DISTINCT CASE WHEN "
                 "sh.on_time = 'N' THEN a.shipment_no END) AS late FROM sim_serial_allocations a JOIN sim_shipments sh "
                 "ON sh.shipment_no = a.shipment_no WHERE sh.status = 'Delivered'{dates} GROUP BY code "
                 "ORDER BY late DESC, code LIMIT %s", "a.invoice_date"),
    "support": (("sim_service_tickets",),
                "SELECT CONCAT(t.product_code, '') AS code, COUNT(*) AS n, SUM(CASE WHEN t.closed_at IS NULL THEN 1 ELSE 0 END) "
                "AS open_n FROM sim_service_tickets t WHERE 1 = 1{dates} GROUP BY code "
                "ORDER BY open_n DESC, n DESC, code LIMIT %s", "t.opened_at"),
    "warranty": (("sim_warranty_claims",),
                 "SELECT CONCAT(c.product_code, '') AS code, COUNT(*) AS n, SUM(CASE WHEN c.decision = 'Accepted' THEN 1 ELSE 0 "
                 "END) AS accepted FROM sim_warranty_claims c WHERE 1 = 1{dates} GROUP BY code "
                 "ORDER BY accepted DESC, n DESC, code LIMIT %s", "c.claim_date"),
}
PRODUCT_NAMES_SQL = "SELECT product_code AS code, product_description AS name FROM dim_products WHERE product_code IN ({marks})"
LINES_SQL = ("SELECT s.sales_order_line_id, s.so_number, s.order_date, s.delivery_date AS promised_date, s.status, "
             "s.quantity, s.total_amount, c.customer_code, c.customer_name FROM fact_sales_order_lines s "
             "LEFT JOIN dim_customers c ON c.customer_id = s.customer_id WHERE s.product_id = %s{dates} "
             # 22-Dec: the lines with the full chain (Closed = invoiced) first, the open ones after, canceled last
             "ORDER BY CASE s.status WHEN 'Closed' THEN 0 WHEN 'Open' THEN 1 ELSE 2 END, s.order_date DESC, "
             "s.sales_order_line_id DESC LIMIT %s")
LINE_ORDERS_SQL = ("SELECT o.order_no, o.item_code, o.order_level, o.status, o.planned_qty, o.good_qty, o.scrap_qty, "
                   "o.planned_finish, o.actual_finish, COUNT(sr.serial_no) AS serials FROM sim_serial_allocations a "
                   "JOIN sim_serials sr ON sr.serial_no = a.serial_no JOIN sim_production_orders o "
                   "ON o.order_no = sr.order_no WHERE a.product_code = %s AND a.so_number = %s AND a.so_date = %s "
                   "GROUP BY o.order_no, o.item_code, o.order_level, o.status, o.planned_qty, o.good_qty, o.scrap_qty, "
                   "o.planned_finish, o.actual_finish ORDER BY o.order_no LIMIT %s")
LINE_STOCK_SQL = ("SELECT SUM(a.qty) AS units FROM sim_serial_allocations a WHERE a.product_code = %s AND a.so_number = %s "
                  "AND a.so_date = %s AND a.serial_no IS NULL")
ORDER_SQL = ("SELECT o.order_no, o.item_code, o.order_level, o.top_order_no, o.parent_order_no, o.status, o.planned_qty, "
             "o.good_qty, o.scrap_qty, o.rework_qty, o.planned_finish, o.actual_finish FROM sim_production_orders o "
             "WHERE o.order_no = %s")
ORDER_SERIALS_SQL = ("SELECT sr.serial_no, sr.status, sr.final_inspection_result, sr.released_at FROM sim_serials sr "
                     "WHERE sr.order_no = %s ORDER BY sr.serial_no LIMIT %s")
ORDER_LOTS_SQL = ("SELECT i.lot_no, i.item_code, SUM(i.qty) AS qty, MAX(i.uom) AS uom, MAX(l.lot_kind) AS lot_kind "
                  "FROM sim_material_issues i LEFT JOIN sim_material_lots l ON l.lot_no = i.lot_no "
                  "WHERE i.order_no IN (SELECT o.order_no FROM sim_production_orders o WHERE o.top_order_no = %s) "
                  "GROUP BY i.lot_no, i.item_code ORDER BY i.item_code, i.lot_no LIMIT %s")
SERIAL_SQL = ("SELECT sr.serial_no, sr.order_no, sr.item_code, sr.status, sr.final_inspection_result, sr.released_at "
              "FROM sim_serials sr WHERE sr.serial_no = %s")
SERIAL_ALLOC_SQL = ("SELECT a.so_number, a.so_date, a.product_code, a.shipment_no, a.invoice_number FROM "
                    "sim_serial_allocations a WHERE a.serial_no = %s LIMIT 1")
SERIAL_LOTS_SQL = ("SELECT b.lot_no, b.component_item_code AS item_code, b.qty FROM sim_as_built_lines b "
                   "WHERE b.serial_no = %s AND b.lot_no IS NOT NULL ORDER BY b.line LIMIT %s")
LOT_SQL = ("SELECT l.lot_no, l.item_code, l.lot_kind, l.supplier_id, l.received_at, l.received_qty FROM "
           "sim_material_lots l WHERE l.lot_no = %s")
LOT_ORDERS_SQL = ("SELECT i.order_no, o.top_order_no, o.item_code, SUM(i.qty) AS qty FROM sim_material_issues i "
                  "JOIN sim_production_orders o ON o.order_no = i.order_no WHERE i.lot_no = %s "
                  "GROUP BY i.order_no, o.top_order_no, o.item_code ORDER BY i.order_no LIMIT %s")
LINE_OF_SQL = ("SELECT s.sales_order_line_id FROM fact_sales_order_lines s JOIN dim_products p "
               "ON p.product_id = s.product_id WHERE s.so_number = %s AND s.order_date = %s AND p.product_code = %s "
               "ORDER BY s.sales_order_line_id LIMIT 1")
TOP_SERIAL_SQL = "SELECT sr.serial_no FROM sim_serials sr WHERE sr.order_no = %s ORDER BY sr.serial_no LIMIT 1"
SHORT_ITEMS_ORDERS_SQL = ("SELECT COUNT(DISTINCT q.order_no) AS orders FROM sim_order_requirements q "
                          "WHERE q.component_item_code = %s")


def date_sql(column, scope):
    return _date_sql(column, scope)
