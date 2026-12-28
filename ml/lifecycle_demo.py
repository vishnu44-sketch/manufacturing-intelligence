"""lifecycle_demo.py - the customer lifecycle around the real orders and invoices (17-Dec): RFQs / quotes before each
order, customer payments after each invoice, and service tickets and warranty claims after each delivered pump.
SYNTHETIC records built on REAL sales order lines and invoices and on the simulated serials and shipments.

SS Manufacturing's real data starts at the sales order and stops at the invoice: it has no enquiry or quotation (so no
win rate and no lost orders), no payment received (so no outstanding amount or days late), and no service call or
warranty claim. This command makes those records as sim_* tables in ss_gold (the prefix says: simulated). Every row has
synthetic = 'Y'. Real rows are never copied or changed: the sim_ rows only REFERENCE real keys (sales_order_line_id,
so_number, invoice_number, customer_id, sales_person_id, product_id) and use real dates, quantities, prices and payment
terms as inputs. The design: docs_design/lifecycle_model.md.

    venv\\Scripts\\python.exe ml\\lifecycle_demo.py --dry-run     build and check, write nothing
    venv\\Scripts\\python.exe ml\\lifecycle_demo.py               written into ss_gold
    docker compose --profile load run --rm --entrypoint python loader ml/lifecycle_demo.py      (office Docker)

Scope: RFQs for EVERY real sales order line and payments for EVERY real invoice (all products); service tickets and
warranty claims for the units that have simulated serials (18-Dec: every sold product of ml/production_demo.py, all
seven families; before: the 77 trochoid pumps) and were delivered in a simulated shipment (ml/order_to_sale_demo.py).
Run it AFTER ml/order_to_sale_demo.py (it reads
sim_order_margins, sim_serial_allocations, sim_shipments, sim_returns_warranty, sim_cost_calibration) - it reads them
and never changes them. It writes ONLY its own 6 tables (TABLES + sim_service_visits) - dropped, created and filled
again on every run - and nothing into ml_run_log. Fixed seed: the same input gives exactly the same rows.

18-Dec: sim_service_visits = the after-sale visits of EVERY delivered unit (installation and commissioning, preventive
maintenance every 6 months, a warranty inspection, the complaint visits of the tickets) - ~1 M rows, so they are built,
checked (VisitCheck, rule 7) and inserted in chunks into sim_service_visits_build, which replaces sim_service_visits
only when every check holds and the other 5 tables are written.

The lifecycle (the graph follows it):
  customer -> RFQ (sim_rfqs) -> sales order (real) -> production order and serial (simulated) -> shipment (simulated)
  -> invoice (real) -> payment (sim_customer_payments) -> after-sale visits (sim_service_visits) -> service ticket
  (sim_service_tickets) -> warranty claim (sim_warranty_claims, with the warranty terms of sim_warranty_terms and the
  suspected item of the pump's as-built)

verify() checks the rules (docs_design/lifecycle_model.md, section 5) before anything is written; one problem stops
the run.
"""
import argparse
import bisect
import random
import re
import sys
import time as clock
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/lifecycle_demo.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

SEED = 20261217
EXAMPLE_PRODUCT = "FG00849"
TOL = 0.011                              # money rounding tolerance, INR

# ---------- RFQs ----------
WON, LOST, OPEN, NO_QUOTE = "Won", "Lost", "Open", "No quote"
RFQ_STATUSES = (WON, LOST, OPEN, NO_QUOTE)
LOST_REASONS = (("Price", 0.34), ("Lead time", 0.20), ("Specification", 0.14), ("No response", 0.16),
                ("Lost to competitor", 0.16))
COST_SIMULATED = "Simulated order cost"
COST_ASSUMED = "Assumed margin by category"
ENQUIRY_LEAD_DAYS = (3, 30)              # a won enquiry came 3 - 30 days before the real order date
QUOTE_AFTER_DAYS = (1, 7)                # the quote 1 - 7 days after the enquiry
LOST_DECISION_DAYS = (7, 45)             # a lost quote is decided 7 - 45 days after the quote
NO_QUOTE_DECISION_DAYS = (1, 5)          # 'No quote' (we declined) is decided 1 - 5 days after the enquiry
OPEN_WINDOW_DAYS = 60                    # 'Open' only for enquiries of the last 60 days before the newest order date
LOST_SPREAD_DAYS = 150                   # a made-up enquiry lies within 150 days of its customer's real order
LAST_ENQUIRY_GAP = 7                     # no made-up enquiry in the last 7 days (its quote stays inside the data)
WIN_RATE_BASE = 0.375                    # target win rate of a category and sales person, before the spreads ...
WIN_RATE_CATEGORY = 0.05                 # ... +- up to 5 points per category ...
WIN_RATE_PERSON = 0.07                   # ... +- up to 7 points per sales person
WIN_RATE_BOUNDS = (0.22, 0.60)
NO_QUOTE_SHARE = 0.12                    # of the made-up enquiries we declined to quote
ENQUIRY_SIZES = ((1, 0.5), (2, 0.3), (3, 0.2))   # lines per made-up enquiry
ASSUMED_MARGIN_PCT = (18.0, 34.0)        # assumed margin per category (fixed seed), % of the reference price
PRICE_LOST_ON_PRICE = (1.06, 1.20)       # a quote lost on price was 6 - 20 % above the reference price
PRICE_OTHER = (0.97, 1.10)

# ---------- payments ----------
OUTSTANDING, PART_PAID, PAID_ON_TIME, PAID_LATE = "Outstanding", "Part paid", "Paid on time", "Paid late"
PAYMENT_STATUSES = (PAID_ON_TIME, PAID_LATE, PART_PAID, OUTSTANDING)
DEFAULT_TERMS_DAYS = 30
# payer profile of a customer (fixed seed): name, share of customers, chance a payment is late, days late range,
# chance an invoice stays part paid, chance it is never paid (bad debt)
PAYER_PROFILES = (("Prompt", 0.60, 0.12, (1, 12), 0.01, 0.000),
                  ("Slow", 0.30, 0.55, (5, 50), 0.03, 0.004),
                  ("Poor", 0.10, 0.80, (15, 120), 0.06, 0.030))
PART_PAYMENT_SHARE = (0.30, 0.80)        # a part payment covers 30 - 80 % of the invoice
PART_BEFORE_AS_OF = 0.25                 # an invoice not yet due in full has a part payment by the as-of date
ADVANCE_DAYS = (0, 7)                    # advance: paid 0 - 7 days before the invoice (not before the order)

# ---------- warranty, service, claims ----------
WARRANTY_MONTHS = {"TP": 18, "CP": 12, "HM": 12,          # 18-Dec: the other families (project assumptions):
                   "GC": 18, "PP": 18, "CU": 12, "YP": 6}   # gear / vane pumps like the trochoid pumps, spare parts 6
STARTS_FROM = "Delivery date"
TICKET_RATE = 0.07                       # chance a delivered pump gets a ticket (before the as-of cut)
RETURNED_TICKET_RATE = 0.60              # ... a pump that came back on a real credit note
SECOND_TICKET_RATE = 0.12
TICKET_GAP_DAYS = (((1, 60), 0.35), ((61, 365), 0.40), ((366, 760), 0.25))
CHANNELS = (("Phone", 0.40), ("Email", 0.25), ("Field visit request", 0.15), ("Portal", 0.20))
INSTALLATION, SPARES = "Installation query", "Spare parts request"
FAULTS = ("Noise", "Leak", "Low flow", "Motor trip", "Overheating")
TICKET_CATEGORIES = (("Noise", 0.15), ("Leak", 0.20), ("Low flow", 0.12), ("Motor trip", 0.12), ("Overheating", 0.10),
                     (INSTALLATION, 0.18), (SPARES, 0.13))
SEVERITY = {"Noise": (("Low", 0.3), ("Medium", 0.5), ("High", 0.2)),
            "Leak": (("Low", 0.1), ("Medium", 0.5), ("High", 0.4)),
            "Low flow": (("Low", 0.2), ("Medium", 0.6), ("High", 0.2)),
            "Motor trip": (("Low", 0.05), ("Medium", 0.45), ("High", 0.5)),
            "Overheating": (("Low", 0.1), ("Medium", 0.5), ("High", 0.4)),
            INSTALLATION: (("Low", 0.8), ("Medium", 0.2), ("High", 0.0)),
            SPARES: (("Low", 0.9), ("Medium", 0.1), ("High", 0.0))}
RESPONSE_HOURS = {"High": (0.5, 8.0), "Medium": (2.0, 24.0), "Low": (4.0, 48.0)}
VISIT_CHANCE = {"High": 0.9, "Medium": 0.6, "Low": 0.25}
RESOLVE_DAYS = (1, 20)
CLAIM_SHARE = 0.5                        # in-warranty fault tickets that become a claim
UNDER_REVIEW_DAYS = 30                   # a claim of the last 30 days before the as-of date may still be under review
UNDER_REVIEW_CHANCE = 0.7
REJECT_SHARE = 0.3
ACCEPTED, REJECTED, UNDER_REVIEW = "Accepted", "Rejected", "Under review"
REJECT_REASONS = ("Dry running (no fluid at start)", "Installation not to the manual", "Contaminated fluid",
                  "Overload beyond the rating", "Damage in handling at site")
REPAIR_ON_SITE, REPLACE_PART, REPLACE_UNIT = "Repair on site", "Replace part", "Replace unit"
# ticket category -> (failure mode, suspected role, weight) ; roles 'Motor' / 'Coupling' are as-built lines of the pump,
# 'Seal' / 'Bearing' / 'Rotor set' are parts of its pump head (the issues of the pump head's subassembly order)
FAILURE_MODES = {
    "Leak": (("Shaft seal leak", "Seal", 1.0),),
    "Noise": (("Bearing noise", "Bearing", 0.6), ("Coupling misalignment noise", "Coupling", 0.4)),
    "Low flow": (("Rotor set wear (low flow)", "Rotor set", 1.0),),
    "Motor trip": (("Motor winding fault (trips)", "Motor", 1.0),),
    "Overheating": (("Motor overheating", "Motor", 0.6), ("Bearing overheating", "Bearing", 0.4)),
}
SUBASSEMBLY_ROLES = ("Pump head", "Pump end", "Pump module", "Rotating group")   # 18-Dec: the subassembly of each family
PUMP_HEAD_ROLES = ("Seal", "Bearing", "Rotor set")
# as-built roles read: motor, coupling, the subassembly, and (18-Dec) a seal / bearing / rotor set built right into
# the unit (a hydraulic motor's shaft seal, a spare part)
AS_BUILT_ROLES = ("Motor", "Coupling", *SUBASSEMBLY_ROLES, *PUMP_HEAD_ROLES)
REPAIR_COST = {"Seal": (1800, 5500), "Bearing": (2200, 7000), "Rotor set": (6000, 16000), "Coupling": (1500, 4500),
               "Motor": (9000, 32000), "Pump head": (8000, 20000), "Pump end": (8000, 20000),
               "Pump module": (9000, 22000), "Rotating group": (9000, 24000)}
ON_SITE_COST = (1500, 6000)
UNIT_COST_FALLBACK = 25000.0

# ---------- after-sale visits (18-Dec) ----------
INSTALL, PREVENTIVE, WARRANTY_CHECK, COMPLAINT = ("Installation and commissioning", "Preventive maintenance",
                                                  "Warranty inspection", "Complaint visit")
VISIT_TYPES = (INSTALL, PREVENTIVE, WARRANTY_CHECK, COMPLAINT)
DONE, SCHEDULED = "Done", "Scheduled"
RESULT_OK, RESULT_ADJUSTED, RESULT_PART = "OK", "Adjusted", "Part replaced"
VISIT_RESULTS = (RESULT_OK, RESULT_ADJUSTED, RESULT_PART)
ROUTINE_RESULTS = ((RESULT_OK, 0.85), (RESULT_ADJUSTED, 0.12), (RESULT_PART, 0.03))
OPEN_COMPLAINT_RESULTS = ((RESULT_ADJUSTED, 0.60), (RESULT_PART, 0.25), (RESULT_OK, 0.15))
INSTALL_AFTER_DAYS = (1, 10)             # commissioning 1 - 10 days after the delivery
PM_MONTHS = 6                            # preventive maintenance every 6 months after commissioning
PM_JITTER_DAYS = (-5, 10)                # a done maintenance visit lies 5 days before to 10 days after its due day
WARRANTY_CHECK_BEFORE_DAYS = (7, 21)     # the warranty inspection 7 - 21 days before the warranty end
NO_MAINTENANCE_FAMILIES = ("YP",)        # spare parts: only the fitment check (and complaint visits)
ENGINEERS = 36                           # 'Service engineer 01' ... '36' (made-up labels)
HOME_ENGINEER_SHARE = 0.8                # a visit by the customer's regular engineer
DUTY_HOURS_PER_DAY = (4.0, 16.0)         # assumed running hours a day of a unit (fixed per serial)
VISIT_CHUNK = 20000                      # rows built, checked and inserted at a time
VISIT_SOURCES = {
    INSTALL: "lifecycle_demo: commissioning 1 - 10 days after the delivery (sim_shipments.delivered_at)",
    "fitment": "lifecycle_demo: fitment check of a spare part 1 - 10 days after the delivery",
    PREVENTIVE: "lifecycle_demo: preventive maintenance every 6 months after commissioning",
    WARRANTY_CHECK: "lifecycle_demo: inspection 7 - 21 days before the warranty end (sim_warranty_terms)",
    COMPLAINT: "lifecycle_demo: site visit of the service ticket (sim_service_tickets.visit_date)",
}

ASSUMPTIONS = [
    {"id": "LCY-01", "area": "After-sale visits", "statement": "Every delivered unit is installed and commissioned "
     "by our service engineer 1 - 10 days after the delivery (spare parts: a fitment check); a unit in transit has "
     "no visit yet.", "source": "project assumption", "approval_status": "Unverified"},
    {"id": "LCY-02", "area": "After-sale visits", "statement": "Pumps and motors get preventive maintenance every 6 "
     "months after commissioning, up to the data end (31-Oct-2026), plus the next one as 'Scheduled'; spare parts "
     "have no maintenance plan.", "source": "project assumption", "approval_status": "Unverified"},
    {"id": "LCY-03", "area": "After-sale visits", "statement": "One warranty inspection 7 - 21 days before the "
     "warranty end (sim_warranty_terms) when the warranty ended before the data end.",
     "source": "project assumption", "approval_status": "Unverified"},
    {"id": "LCY-04", "area": "After-sale visits", "statement": "Each service ticket with a site visit has one "
     "complaint visit on the ticket's visit day (a visit still to come is 'Scheduled'); routine visits end OK in "
     "about 85 %, Adjusted 12 %, Part replaced 3 %.", "source": "sim_service_tickets", "approval_status":
     "Unverified"},
    {"id": "LCY-05", "area": "Running hours", "statement": "Running hours at a visit are estimated: days since "
     "commissioning x an assumed duty of 4 - 16 hours a day per unit (no meter readings exist).",
     "source": "project assumption", "approval_status": "Unverified"},
]

# ---------- the tables ----------

SYNTHETIC = ("synthetic", "CHAR(1) NOT NULL", "'Y' = this row was generated for the demonstration (simulated "
             "record, not real data of any company), always.")
SOURCE = ("source", "VARCHAR(200) NOT NULL", "Where the row comes from: the real row it is built on (by key), or "
          "the generator rule of ml/lifecycle_demo.py that made it.")
MADE_BY = ("SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real "
           "data of any company); real rows are only referenced by their keys.")
QTY = "DECIMAL(15,3)"
MONEY = "DECIMAL(15,2)"
PCT = "DECIMAL(9,2)"

RFQS_TABLE = MlTable("sim_rfqs", (
    "SYNTHETIC RFQs (enquiries) and quotes, one row per RFQ LINE: every REAL sales order line has exactly one 'Won' "
    "line (same customer, sales person, product, quantity and price before discount); made-up enquiries of the same "
    "customers that were 'Lost', 'Open' or got 'No quote' bring the win rate to about 35 - 40 %. " + MADE_BY), [
    ("rfq_no", "VARCHAR(16) NOT NULL", "RFQ number 'RFQ-2526-000001' (financial year of the enquiry date + running "
     "number in enquiry date order). A won RFQ groups the lines of one real sales order; a lost one is a made-up "
     "enquiry."),
    ("rfq_line_no", "SMALLINT NOT NULL", "Line of the RFQ (1, 2 ...); a won RFQ in the order of the real SO lines."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("sales_person_id", "INT NOT NULL", "-> dim_sales_people.sales_person_id (real key): the sales person of the "
     "customer's real order."),
    ("product_id", "INT NOT NULL", "-> dim_products.product_id (real key)."),
    ("product_code", "VARCHAR(30) NOT NULL", "-> dim_products.product_code."),
    ("category", "VARCHAR(50) NOT NULL", "The product's category as the Knowledge graph shows it: "
     "COALESCE(product_category, sap_segment, 'Not classified') of dim_products."),
    ("qty", QTY, "Quantity asked for (a won line: the real ordered quantity)."),
    ("enquiry_date", "DATE NOT NULL", "When the customer asked - event time of the row (won: 3 - 30 days before the "
     "real order date)."),
    ("quote_no", "VARCHAR(16)", "Quote number 'QT-2526-000001' (the RFQ's number); NULL when status = 'No quote'."),
    ("quote_date", "DATE", "When we quoted (1 - 7 days after the enquiry); NULL when status = 'No quote'."),
    ("quoted_unit_price_inr", MONEY, "Quoted price per unit, INR. Won: the REAL unit_price of the SO line (before "
     "its discount); lost / open: the product's reference price x 0.97 - 1.10 (1.06 - 1.20 when lost on price); "
     "NULL for 'No quote'."),
    ("estimated_unit_cost_inr", MONEY, "Estimated cost per unit, INR (see cost_basis); NULL for 'No quote'."),
    ("cost_basis", "VARCHAR(40)", "'Simulated order cost' (a won line whose order has calibrated serial costs in "
     "sim_order_margins: their cost per serial unit) or 'Assumed margin by category' (the product's reference price "
     "x (1 - the category's assumed margin)); NULL for 'No quote'."),
    ("quoted_margin_pct", PCT, "(quoted_unit_price_inr - estimated_unit_cost_inr) / quoted_unit_price_inr x 100; "
     "NULL for 'No quote' or a zero price."),
    ("status", "VARCHAR(10) NOT NULL", "'Won' (became the real SO line), 'Lost', 'Open' (no decision yet; only "
     "enquiries of the last 60 days before the newest order date) or 'No quote' (we declined to quote)."),
    ("lost_reason", "VARCHAR(30)", "Why it was lost: 'Price', 'Lead time', 'Specification', 'No response' or 'Lost "
     "to competitor'; NULL unless status = 'Lost'."),
    ("decision_date", "DATE", "When it was decided (won: the real order date); NULL while 'Open'."),
    ("so_number", "INT", "Real sales order number of a won line (restarts every financial year: with the order date "
     "it names the order); NULL otherwise."),
    ("sales_order_line_id", "INT", "-> fact_sales_order_lines.sales_order_line_id of a won line (REAL line); NULL "
     "otherwise."),
    SOURCE, SYNTHETIC,
], primary_key=["rfq_no", "rfq_line_no"],
    indexes=["customer_id", ("customer_id", "product_id"), "sales_person_id", "product_id", "product_code", "category",
             "so_number", "sales_order_line_id", "status"])

PAYMENTS_TABLE = MlTable("sim_customer_payments", (
    "SYNTHETIC customer payments: one row per REAL invoice (document_type 'INVOICE'; credit and debit notes are left "
    "out), with the due date from the real payment terms of its sales order and a simulated payment. " + MADE_BY), [
    ("invoice_number", "VARCHAR(30) NOT NULL", "-> fact_invoice_lines.invoice_number (REAL invoice)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("invoice_date", "DATE NOT NULL", "Real invoice date - event time of the row."),
    ("invoice_amount_inr", MONEY, "REAL amount due: SUM(net_line_total_incl_gst) of the invoice's lines (net value "
     "incl. GST), net_taxable_value where that is missing."),
    ("payment_terms", "VARCHAR(50)", "The REAL payment_terms text of the invoice's sales order, e.g. 'Net-45', "
     "'100% ADVANCE', 'Immediate Against Supply'; NULL when the order is not found."),
    ("terms_days", "SMALLINT NOT NULL", "Days to pay read from payment_terms: 'Net-N' = N, advance and immediate = "
     "0, anything else or no terms = 30 (default)."),
    ("due_date", "DATE NOT NULL", "invoice_date + terms_days."),
    ("paid_date", "DATE", "When it was paid in full (Part paid: when the part was paid); NULL = nothing paid yet. "
     "Never after the as-of date (the newest invoice date)."),
    ("paid_amount_inr", MONEY, "Amount received, INR (0 when Outstanding)."),
    ("days_late", "SMALLINT", "Days paid after the due date (0 when on time); NULL unless paid in full."),
    ("status", "VARCHAR(14) NOT NULL", "'Paid on time', 'Paid late', 'Part paid' or 'Outstanding' (as of the newest "
     "invoice date). Outstanding INR = invoice_amount_inr - paid_amount_inr."),
    SOURCE, SYNTHETIC,
], primary_key=["invoice_number"], indexes=["customer_id", "status", "invoice_date"])

TERMS_TABLE = MlTable("sim_warranty_terms", (
    "SYNTHETIC warranty terms: one row per product family of the BOM demo (sim_product_families). Assumed terms, "
    "not real contract terms. " + MADE_BY), [
    ("family_code", "VARCHAR(4) NOT NULL", "-> sim_product_families.family_code ('TP', 'CP', 'HM')."),
    ("category", "VARCHAR(50) NOT NULL", "The family's product category, e.g. 'Trochoid pumps'."),
    ("warranty_months", "SMALLINT NOT NULL", "Warranty period in months (assumed: trochoid, gear and vane pumps 18, spare parts 6, others 12)."),
    ("starts_from", "VARCHAR(20) NOT NULL", "When the warranty starts: 'Delivery date' (sim_shipments.delivered_at)."),
    SOURCE, SYNTHETIC,
], primary_key=["family_code"])

TICKETS_TABLE = MlTable("sim_service_tickets", (
    "SYNTHETIC service tickets of delivered pumps (serials of sim_serial_allocations in a 'Delivered' sim_shipments "
    "row): about 4 - 6 % of the delivered pumps get a ticket, a few two. " + MADE_BY), [
    ("ticket_no", "VARCHAR(10) NOT NULL", "Ticket number 'TKT-00001' (opened_at order)."),
    ("serial_no", "VARCHAR(24) NOT NULL", "-> sim_serials.serial_no of the pump."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump (product code)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key): the customer it was delivered to."),
    ("shipment_no", "VARCHAR(12) NOT NULL", "-> sim_shipments.shipment_no that delivered the pump."),
    ("invoice_number", "VARCHAR(30) NOT NULL", "Real invoice the pump was sold on."),
    ("opened_at", "DATETIME NOT NULL", "When the customer reported it - event time of the row (after delivery)."),
    ("channel", "VARCHAR(20) NOT NULL", "'Phone', 'Email', 'Field visit request' or 'Portal'."),
    ("category", "VARCHAR(30) NOT NULL", "'Noise', 'Leak', 'Low flow', 'Motor trip', 'Overheating' (product faults), "
     "'Installation query' or 'Spare parts request'."),
    ("severity", "VARCHAR(8) NOT NULL", "'Low', 'Medium' or 'High'."),
    ("first_response_hours", "DECIMAL(6,1) NOT NULL", "Hours from opened_at to the first answer."),
    ("visit_required", "CHAR(1) NOT NULL", "'Y' = a service engineer visits the site, 'N' = solved remotely."),
    ("visit_date", "DATE", "Day of the visit; NULL without a visit or when the visit is still to come."),
    ("closed_at", "DATETIME", "When it was closed; NULL = still open on the as-of date."),
    ("resolution", "VARCHAR(200)", "What was done, in words; NULL while open."),
    ("in_warranty", "CHAR(1) NOT NULL", "'Y' when opened within warranty_months of sim_warranty_terms (the pump's "
     "family) after the delivery date, else 'N'."),
    ("claim_no", "VARCHAR(10)", "-> sim_warranty_claims.claim_no raised from this ticket; NULL when none."),
    SOURCE, SYNTHETIC,
], primary_key=["ticket_no"],
    indexes=["serial_no", "product_code", "customer_id", "shipment_no", "invoice_number", "claim_no"])

CLAIMS_TABLE = MlTable("sim_warranty_claims", (
    "SYNTHETIC warranty claims: raised from in-warranty service tickets that point at a product fault (about half "
    "of them), with the suspected item of the pump's as-built and the decision. " + MADE_BY), [
    ("claim_no", "VARCHAR(10) NOT NULL", "Claim number 'CLM-00001' (claim date order)."),
    ("ticket_no", "VARCHAR(10) NOT NULL", "-> sim_service_tickets.ticket_no it was raised from."),
    ("serial_no", "VARCHAR(24) NOT NULL", "-> sim_serials.serial_no."),
    ("product_code", "VARCHAR(30) NOT NULL", "The pump (product code)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key)."),
    ("claim_date", "DATE NOT NULL", "When the claim was raised (on or after the ticket's day) - event time."),
    ("failure_mode", "VARCHAR(60) NOT NULL", "The failure, e.g. 'Shaft seal leak', 'Motor winding fault (trips)'."),
    ("suspected_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code suspected: the unit's motor or coupling "
     "(sim_as_built_lines), a seal / bearing / rotor set built right into the unit (18-Dec: a hydraulic motor's "
     "seal, a spare part), or the seal, bearing or rotor set of its subassembly (the issues of the subassembly's "
     "subassembly order)."),
    ("suspected_lot_no", "VARCHAR(40)", "-> sim_material_lots.lot_no of that item when traceable: the as-built lot "
     "(motor, coupling), or the one lot of that item issued to the pump head's order; NULL when more than one lot "
     "was issued (not traceable to one)."),
    ("decision", "VARCHAR(14) NOT NULL", "'Accepted', 'Rejected' or 'Under review' (claims of the last 30 days)."),
    ("reject_reason", "VARCHAR(80)", "Why it was rejected; NULL unless decision = 'Rejected'."),
    ("repair_action", "VARCHAR(20)", "'Repair on site', 'Replace part' or 'Replace unit'; NULL unless Accepted."),
    ("claim_cost_inr", MONEY, "Cost of the accepted claim, INR (assumed part / labour prices; a replaced unit at the "
     "pump's calibrated cost of sim_cost_calibration); 0 when Rejected, NULL while Under review."),
    ("return_id", "VARCHAR(12)", "-> sim_returns_warranty.return_id when the same serial came back on a real credit "
     "note; NULL otherwise."),
    SOURCE, SYNTHETIC,
], primary_key=["claim_no"],
    indexes=["ticket_no", "serial_no", "product_code", "customer_id", "suspected_item_code", "return_id"])

VISITS_TABLE = MlTable("sim_service_visits", (
    "SYNTHETIC after-sale site visits (18-Dec): every unit of sim_serial_allocations whose shipment was delivered "
    "(sim_shipments.delivered_at) has at least one visit - installation and commissioning 1 - 10 days after the "
    "delivery, preventive maintenance every 6 months up to the data end plus the next one 'Scheduled', one warranty "
    "inspection shortly before an ended warranty, and one complaint visit per service ticket with a visit. Units in "
    "transit have none. Spare parts (family YP) get only the fitment check (an installation visit) and complaint "
    "visits. " + MADE_BY), [
    ("visit_no", "VARCHAR(12) NOT NULL", "Visit number 'SV-0000001' (serial_no order, then visit date order)."),
    ("serial_no", "VARCHAR(30) NOT NULL", "-> sim_serials.serial_no of the delivered unit."),
    ("product_code", "VARCHAR(30) NOT NULL", "The unit's product (product code)."),
    ("customer_id", "INT NOT NULL", "-> dim_customers.customer_id (real key): the customer it was delivered to."),
    ("shipment_no", "VARCHAR(12) NOT NULL", "-> sim_shipments.shipment_no that delivered the unit."),
    ("invoice_number", "VARCHAR(30) NOT NULL", "Real invoice the unit was sold on."),
    ("visit_type", "VARCHAR(32) NOT NULL", "'Installation and commissioning' (one per unit; for spare parts the "
     "fitment check), 'Preventive maintenance' (every 6 months after commissioning; not for spare parts), 'Warranty "
     "inspection' (7 - 21 days before a warranty end that lies before the data end) or 'Complaint visit' (the site "
     "visit of a service ticket, see ticket_no)."),
    ("status", "VARCHAR(10) NOT NULL", "'Done' (visit_date on or before the data end, the newest invoice date) or "
     "'Scheduled' (planned after the data end: the next maintenance, a commissioning or a ticket visit still to "
     "come)."),
    ("visit_date", "DATE NOT NULL", "Day of the visit (planned day when 'Scheduled') - event time of the row; always "
     "after the delivery day."),
    ("engineer", "VARCHAR(24) NOT NULL", "Made-up service engineer label, e.g. 'Service engineer 07' (no real "
     "person); mostly the customer's regular engineer."),
    ("result", "VARCHAR(14)", "'OK', 'Adjusted' or 'Part replaced' (routine visits about 85 / 12 / 3 %; a complaint "
     "visit follows its ticket and warranty claim); NULL when 'Scheduled'."),
    ("running_hours", "DECIMAL(9,1)", "Estimated running hours of the unit at the visit: days since commissioning x "
     "an assumed duty of 4 - 16 hours a day per unit; 0 at commissioning; NULL when 'Scheduled'."),
    ("next_due_date", "DATE", "The next preventive maintenance due after this visit (commissioning + 6, 12 ... "
     "months); NULL for spare parts (no maintenance plan)."),
    ("ticket_no", "VARCHAR(10)", "-> sim_service_tickets.ticket_no of a 'Complaint visit' (its visit_date is the "
     "ticket's visit_date); NULL for the other visit types."),
    ("in_warranty", "CHAR(1) NOT NULL", "'Y' when visit_date is within warranty_months of sim_warranty_terms (the "
     "unit's family) after the delivery date, else 'N'."),
    SOURCE, SYNTHETIC,
], primary_key=["visit_no"], indexes=["serial_no", "shipment_no", "customer_id", "product_code"])

TABLES = [RFQS_TABLE, PAYMENTS_TABLE, TERMS_TABLE, TICKETS_TABLE, CLAIMS_TABLE]
ALL_TABLES = TABLES + [VISITS_TABLE]     # 18-Dec: the visits are streamed into their own table (write_visits)
EVENT_TIME = {"sim_rfqs": "enquiry_date", "sim_customer_payments": "invoice_date",
              "sim_warranty_terms": None, "sim_service_tickets": "opened_at", "sim_warranty_claims": "claim_date",
              "sim_service_visits": "visit_date"}
READS = ("sim_order_margins", "sim_serial_allocations", "sim_shipments", "sim_returns_warranty", "sim_serials",
         "sim_as_built_lines", "sim_product_families", "sim_product_variants", "sim_production_receipts",
         "sim_material_issues", "sim_order_requirements")
OPTIONAL_READS = ("sim_cost_calibration", "sim_items")
REAL_READS = ("fact_sales_order_lines", "fact_invoice_lines", "dim_products")


def table_definitions():
    """The definitions of this command's tables for documentation:
    [{"name", "comment", "columns": [(name, MySQL type, comment)], "primary_key", "event_time"}]."""
    return [{"name": t.name, "comment": t.comment, "columns": list(t.columns), "primary_key": list(t.primary_key),
             "event_time": EVENT_TIME[t.name]} for t in ALL_TABLES]


# ---------- small helpers ----------

def _rng(*key):
    """A random generator that depends only on SEED and the key: the same numbers on every run."""
    return random.Random(f"{SEED}:" + ":".join(str(k) for k in key))


def _weighted(rng, pairs):
    x, total = rng.random(), 0.0
    for value, weight in pairs:
        total += weight
        if x < total:
            return value
    return pairs[-1][0]


def _num(value):
    return 0.0 if value is None else float(value)


def _pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else None


def _day(value):
    return value.date() if isinstance(value, datetime) else value


def financial_year(day):
    """'2526' for 1-Apr-2025 ... 31-Mar-2026 (the format of dim_calendar.financial_year)."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def add_months(day, months):
    """The same day `months` later (the month's last day when it is shorter)."""
    y, m = divmod(day.month - 1 + months, 12)
    y, m = day.year + y, m + 1
    return date(y, m, min(day.day, monthrange(y, m)[1]))


def terms_days(terms):
    """Days to pay from a real payment_terms text: 'Net-45' -> 45; advance / immediate -> 0; else 30 (default)."""
    words = (terms or "").lower()
    found = re.search(r"net\s*-?\s*(\d+)", words) or re.search(r"(\d+)\s*days", words)
    if found:
        return int(found.group(1))
    if "advance" in words or "immediate" in words or "against supply" in words:
        return 0
    return DEFAULT_TERMS_DAYS


def is_advance(terms):
    return "advance" in (terms or "").lower()


def win_rate_target(category, sales_person_id):
    """The target win rate of a category and sales person (fixed seed): base +- category and person spreads."""
    p = (WIN_RATE_BASE + _rng("cat-rate", category).uniform(-WIN_RATE_CATEGORY, WIN_RATE_CATEGORY)
         + _rng("sp-rate", sales_person_id).uniform(-WIN_RATE_PERSON, WIN_RATE_PERSON))
    return min(max(p, WIN_RATE_BOUNDS[0]), WIN_RATE_BOUNDS[1])


def assumed_margin_pct(category):
    """The assumed margin of a category (fixed seed), % of the product's reference price."""
    return round(_rng("margin", category).uniform(*ASSUMED_MARGIN_PCT), 1)


def reference_prices(so_lines):
    """{product_id: the product's average REAL unit price (before discount) over its SO lines}."""
    total, count = {}, {}
    for s in so_lines:
        total[s["product_id"]] = total.get(s["product_id"], 0.0) + _num(s["unit_price"])
        count[s["product_id"]] = count.get(s["product_id"], 0) + 1
    return {p: round(total[p] / count[p], 2) for p in total}


def assumed_cost(ref_price, category):
    return round(ref_price * (1 - assumed_margin_pct(category) / 100.0), 2)


def margin_pct(price, cost):
    if price is None or cost is None or not price:
        return None
    return round(100.0 * (price - cost) / price, 2)


def covered_unit_costs(covered):
    """{(so_number, so_date, product_code): calibrated cost per serial unit} from sim_order_margins rows (joined to
    their invoice line's so_date) that have serial units."""
    cost, units = {}, {}
    for c in covered:
        if not c.get("serial_units"):
            continue
        key = (c["so_number"], _day(c["so_date"]), c["product_code"])
        cost[key] = cost.get(key, 0.0) + _num(c["calibrated_cost_inr"])
        units[key] = units.get(key, 0) + int(c["serial_units"])
    return {k: round(cost[k] / units[k], 2) for k in cost if units[k]}


# ---------- RFQs ----------

def _category_products(so_lines):
    """{category: (product list [(product_id, product_code)], cumulative line counts)} for picking a product."""
    counts = {}
    for s in so_lines:
        key = (s["category"], s["product_id"], s["product_code"])
        counts[key] = counts.get(key, 0) + 1
    out = {}
    for (cat, pid, code), n in sorted(counts.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        products, cum = out.setdefault(cat, ([], []))
        products.append((pid, code))
        cum.append((cum[-1] if cum else 0) + n)
    return out


def _pick(rng, products_cum):
    products, cum = products_cum
    return products[bisect.bisect_right(cum, rng.random() * cum[-1])] if len(products) > 1 else products[0]


def _rfqs(so_lines, covered, data_start, data_end):
    refs = reference_prices(so_lines)
    unit_cost = covered_unit_costs(covered)
    by_cat = _category_products(so_lines)
    orders = {}
    for s in so_lines:
        orders.setdefault((financial_year(s["order_date"]), s["so_number"]), []).append(s)
    headers = []         # (enquiry_date, sort key, header dict with its lines)
    for (fy, so), lines in sorted(orders.items()):
        lines.sort(key=lambda s: s["sales_order_line_id"])
        first = lines[0]
        order_date = first["order_date"]
        rng = _rng("won", fy, so)
        enquiry = order_date - timedelta(days=rng.randint(*ENQUIRY_LEAD_DAYS))
        lead = (order_date - enquiry).days
        quote = enquiry + timedelta(days=rng.randint(QUOTE_AFTER_DAYS[0], min(QUOTE_AFTER_DAYS[1], lead)))
        won_lines = []
        for s in lines:
            price = round(_num(s["unit_price"]), 2)
            cost = unit_cost.get((s["so_number"], s["order_date"], s["product_code"]))
            basis = COST_SIMULATED if cost is not None else COST_ASSUMED
            if cost is None:
                cost = assumed_cost(refs[s["product_id"]], s["category"])
            won_lines.append({
                "customer_id": s["customer_id"], "sales_person_id": s["sales_person_id"],
                "product_id": s["product_id"], "product_code": s["product_code"], "category": s["category"],
                "qty": _num(s["quantity"]), "quoted_unit_price_inr": price, "estimated_unit_cost_inr": cost,
                "cost_basis": basis, "quoted_margin_pct": margin_pct(price, cost), "lost_reason": None,
                "decision_date": s["order_date"], "so_number": s["so_number"],
                "sales_order_line_id": s["sales_order_line_id"],
                "source": f"lifecycle_demo: won RFQ of the real SO line {s['sales_order_line_id']} (SO {so}, FY {fy})"})
        headers.append((enquiry, (0, fy, so, 0), {"status": WON, "enquiry_date": enquiry, "quote_date": quote,
                                                  "lines": won_lines}))
        # the made-up enquiries of the same customer and sales person that were not won
        lost_rng = _rng("lost", fy, so)
        slots = []
        for s in lines:
            p = win_rate_target(s["category"], s["sales_person_id"])
            x = (1 - p) / p
            n = int(x) + (1 if lost_rng.random() < x - int(x) else 0)
            slots += [s] * n
        idx = 0
        while slots:
            size = min(_weighted(lost_rng, ENQUIRY_SIZES), len(slots))
            group, slots = slots[:size], slots[size:]
            idx += 1
            offset = lost_rng.randint(-LOST_SPREAD_DAYS, LOST_SPREAD_DAYS)
            latest = data_end - timedelta(days=LAST_ENQUIRY_GAP)
            earliest = data_start - timedelta(days=ENQUIRY_LEAD_DAYS[1])
            day = order_date + timedelta(days=offset)
            if day > latest:
                day = order_date - timedelta(days=abs(offset))
            day = min(max(day, earliest), latest)
            r = lost_rng.random()
            if r < NO_QUOTE_SHARE:
                status, quote_day = NO_QUOTE, None
                decision = min(day + timedelta(days=lost_rng.randint(*NO_QUOTE_DECISION_DAYS)), data_end)
                reason = None
            else:
                quote_day = min(day + timedelta(days=lost_rng.randint(*QUOTE_AFTER_DAYS)), data_end)
                decision = quote_day + timedelta(days=lost_rng.randint(*LOST_DECISION_DAYS))
                if decision > data_end:
                    status, decision, reason = OPEN, None, None
                else:
                    status, reason = LOST, _weighted(lost_rng, LOST_REASONS)
            out_lines = []
            for s in group:
                pid, code = _pick(lost_rng, by_cat[s["category"]])
                qty = max(1.0, round(_num(s["quantity"]) * lost_rng.choice((0.5, 1, 1, 2))))
                if status == NO_QUOTE:
                    price = cost = basis = None
                else:
                    band = PRICE_LOST_ON_PRICE if reason == "Price" else PRICE_OTHER
                    price = round(refs[pid] * lost_rng.uniform(*band), 2)
                    cost, basis = assumed_cost(refs[pid], s["category"]), COST_ASSUMED
                out_lines.append({
                    "customer_id": s["customer_id"], "sales_person_id": s["sales_person_id"], "product_id": pid,
                    "product_code": code, "category": s["category"], "qty": qty, "quoted_unit_price_inr": price,
                    "estimated_unit_cost_inr": cost, "cost_basis": basis, "quoted_margin_pct": margin_pct(price, cost),
                    "lost_reason": reason, "decision_date": decision, "so_number": None, "sales_order_line_id": None,
                    "source": f"lifecycle_demo: made-up enquiry {idx} of the customer of SO {so} (FY {fy}), "
                              f"win-rate rule"})
            headers.append((day, (1, fy, so, idx), {"status": status, "enquiry_date": day, "quote_date": quote_day,
                                                    "lines": out_lines}))
    headers.sort(key=lambda h: (h[0], h[1]))
    counters, rows = {}, []
    for _, _, h in headers:
        fy = financial_year(h["enquiry_date"])
        counters[fy] = counters.get(fy, 0) + 1
        number = f"{fy}-{counters[fy]:06d}"
        quoted = h["status"] != NO_QUOTE
        for i, line in enumerate(h["lines"], 1):
            rows.append({"rfq_no": f"RFQ-{number}", "rfq_line_no": i, "customer_id": line["customer_id"],
                         "sales_person_id": line["sales_person_id"], "product_id": line["product_id"],
                         "product_code": line["product_code"], "category": line["category"], "qty": line["qty"],
                         "enquiry_date": h["enquiry_date"], "quote_no": f"QT-{number}" if quoted else None,
                         "quote_date": h["quote_date"], "quoted_unit_price_inr": line["quoted_unit_price_inr"],
                         "estimated_unit_cost_inr": line["estimated_unit_cost_inr"], "cost_basis": line["cost_basis"],
                         "quoted_margin_pct": line["quoted_margin_pct"], "status": h["status"],
                         "lost_reason": line["lost_reason"], "decision_date": line["decision_date"],
                         "so_number": line["so_number"], "sales_order_line_id": line["sales_order_line_id"],
                         "source": line["source"], "synthetic": "Y"})
    return rows


# ---------- payments ----------

def _payer(customer_id):
    rng = _rng("payer", customer_id)
    return _weighted(rng, [(p, p[1]) for p in PAYER_PROFILES])


def _so_terms(so_lines):
    """{(so_number, order_date): the real payment_terms of the order} (one text per order in the data)."""
    out = {}
    for s in sorted(so_lines, key=lambda s: s["sales_order_line_id"]):
        out.setdefault((s["so_number"], s["order_date"]), s.get("payment_terms"))
    return out


def _payments(invoices, so_lines, as_of):
    terms_of = _so_terms(so_lines)
    rows = []
    for inv in sorted(invoices, key=lambda i: i["invoice_number"]):
        rng = _rng("pay", inv["invoice_number"])
        terms = terms_of.get((inv["so_number"], _day(inv["so_date"])))
        days = terms_days(terms)
        inv_day = _day(inv["invoice_date"])
        due = inv_day + timedelta(days=days)
        amount = round(_num(inv["amount_inr"]), 2)
        _, _, late_p, late_days, part_p, bad_p = _payer(inv["customer_id"])
        paid_day, paid_amount, late = None, 0.0, None
        rule = "advance" if is_advance(terms) else f"{days} days"
        if is_advance(terms):
            order_day = _day(inv["so_date"]) or inv_day
            paid_day = max(inv_day - timedelta(days=rng.randint(*ADVANCE_DAYS)), min(order_day, inv_day))
            status, paid_amount, late = PAID_ON_TIME, amount, 0
        else:
            if rng.random() < late_p:
                full = due + timedelta(days=rng.randint(*late_days))
            else:
                full = max(inv_day, due - timedelta(days=rng.randint(0, min(days, 10))))
            r = rng.random()
            if amount > 0 and r < bad_p:
                status = OUTSTANDING                                   # never paid (bad debt)
            elif amount > 0 and r < bad_p + part_p and full <= as_of:
                status = PART_PAID
                paid_day = full
                paid_amount = round(amount * rng.uniform(*PART_PAYMENT_SHARE), 2)
            elif full <= as_of:
                paid_day, paid_amount = full, amount
                late = max(0, (full - due).days)
                status = PAID_LATE if late > 0 else PAID_ON_TIME
            elif amount > 0 and rng.random() < PART_BEFORE_AS_OF and (as_of - inv_day).days >= 1:
                status = PART_PAID
                paid_day = inv_day + timedelta(days=rng.randint(1, (as_of - inv_day).days))
                paid_amount = round(amount * rng.uniform(*PART_PAYMENT_SHARE), 2)
            else:
                status = OUTSTANDING
        rows.append({"invoice_number": inv["invoice_number"], "customer_id": inv["customer_id"],
                     "invoice_date": inv_day, "invoice_amount_inr": amount, "payment_terms": terms,
                     "terms_days": days, "due_date": due, "paid_date": paid_day, "paid_amount_inr": paid_amount,
                     "days_late": late, "status": status,
                     "source": f"lifecycle_demo: real invoice {inv['invoice_number']} ({inv['lines']} lines), "
                               f"terms {rule}, simulated payment",
                     "synthetic": "Y"})
    return rows


# ---------- warranty terms, tickets, claims ----------

def _terms(families):
    rows = []
    for f in sorted(families, key=lambda f: f["family_code"]):
        rows.append({"family_code": f["family_code"], "category": f["product_category"],
                     "warranty_months": WARRANTY_MONTHS.get(f["family_code"], 12), "starts_from": STARTS_FROM,
                     "source": f"lifecycle_demo: assumed warranty of the {f['family_name'].lower()} family "
                               f"(sim_product_families)", "synthetic": "Y"})
    return rows


def warranty_end(delivered_at, product_code, product_family, months_of):
    family = product_family.get(product_code)
    months = months_of.get(family)
    return None if months is None else add_months(_day(delivered_at), months)


def _moment(rng, day):
    return datetime.combine(day, time(8)) + timedelta(minutes=rng.randint(0, 600))


def delivered_serials(allocations, as_of):
    """The pumps the tickets may be on: serial allocations whose shipment was delivered by the as-of date."""
    return [a for a in allocations if a.get("serial_no") and a.get("shipment_status") == "Delivered"
            and a.get("delivered_at") is not None and _day(a["delivered_at"]) <= as_of]


def _suspect(rng, category, serial, as_built, pump_head_parts):
    """(failure mode, suspected role, suspected item, lot or None) of a fault ticket of a serial; None when the
    serial has no as-built line to suspect."""
    choices = FAILURE_MODES[category]
    mode, role = _weighted(rng, [((m, r), w) for m, r, w in choices])
    lines = as_built.get(serial, {})
    if role in PUMP_HEAD_ROLES:
        if role in lines:                          # 18-Dec: the part is built right into the unit
            return mode, role, lines[role][0], lines[role][1]
        head_role = next((r for r in SUBASSEMBLY_ROLES if r in lines), "Pump head")
        head = lines.get(head_role)
        parts = pump_head_parts.get((head[1], role)) if head else None
        if parts:
            item = sorted(parts)[0]
            lots = sorted(parts[item])
            return mode, role, item, lots[0] if len(lots) == 1 else None
        role = head_role                           # no part list of the subassembly: suspect the subassembly itself
    line = lines.get(role)
    if line is None:
        return None
    return mode, role, line[0], line[1]


def _service(allocations, returns, as_built_rows, head_part_rows, product_family, terms_rows, unit_costs, as_of,
             planned=None):
    """(tickets, claims, as-built rows used, subassembly part rows used). 18-Dec: as_built_rows / head_part_rows may
    be functions (read_inputs) that read only the rows of the serials / subassembly lots of the claims. planned
    (18-Dec): a dict that gets {ticket_no: planned visit day} of the ticket visits after the as-of date (a ticket
    keeps visit_date NULL for them; sim_service_visits shows them as 'Scheduled')."""
    months_of = {t["family_code"]: t["warranty_months"] for t in terms_rows}
    returned = {}
    for r in sorted(returns, key=lambda r: r["return_id"]):
        if r.get("serial_no"):
            returned.setdefault(r["serial_no"], r)
    as_of_end = datetime.combine(as_of, time(23, 59, 59))
    drafts = []
    for a in sorted(delivered_serials(allocations, as_of), key=lambda a: a["serial_no"]):
        serial = a["serial_no"]
        rng = _rng("ticket", serial)
        ret = returned.get(serial)
        if rng.random() >= (RETURNED_TICKET_RATE if ret else TICKET_RATE):
            continue
        delivered = a["delivered_at"]
        if ret:
            day = _day(ret["note_date"]) - timedelta(days=rng.randint(3, 20))
            day = max(day, _day(delivered) + timedelta(days=1))
        else:
            low, high = _weighted(rng, TICKET_GAP_DAYS)
            day = _day(delivered) + timedelta(days=rng.randint(low, high))
        opened = max(_moment(rng, day), delivered + timedelta(hours=2))
        tickets = [opened]
        if rng.random() < SECOND_TICKET_RATE:
            tickets.append(_moment(rng, day + timedelta(days=rng.randint(20, 300))))
        for seq, at in enumerate(tickets, 1):
            if at > as_of_end:
                continue
            t_rng = _rng("ticket", serial, seq)
            gap = (_day(at) - _day(delivered)).days
            category = INSTALLATION if gap <= 30 and t_rng.random() < 0.4 else _weighted(t_rng, TICKET_CATEGORIES)
            if ret and seq == 1 and category not in FAULTS:
                category = _weighted(t_rng, [(c, w) for c, w in TICKET_CATEGORIES if c in FAULTS])
            end = warranty_end(delivered, a["product_code"], product_family, months_of)
            drafts.append({"serial": serial, "seq": seq, "a": a, "opened_at": at, "category": category,
                           "in_warranty": "Y" if end is not None and _day(at) <= end else "N", "ret": ret})
    drafts.sort(key=lambda d: (d["opened_at"], d["serial"], d["seq"]))
    tickets, claims = [], []
    for n, d in enumerate(drafts, 1):
        d["ticket_no"] = f"TKT-{n:05d}"
    claim_drafts = []
    for d in drafts:
        if d["in_warranty"] != "Y" or d["category"] not in FAULTS:
            continue
        c_rng = _rng("claim", d["serial"], d["seq"])
        if c_rng.random() >= CLAIM_SHARE and not (d["ret"] and d["seq"] == 1):
            continue
        claim_drafts.append((d, c_rng))
    if callable(as_built_rows):
        as_built_rows = as_built_rows(sorted({d["serial"] for d, _ in claim_drafts}))
    as_built = {}
    for a in as_built_rows:
        if a["role"] in AS_BUILT_ROLES:
            as_built.setdefault(a["serial_no"], {}).setdefault(a["role"], (a["component_item_code"], a["lot_no"]))
    if callable(head_part_rows):
        head_part_rows = head_part_rows(sorted({line[1] for lines in as_built.values()
                                                for role, line in lines.items() if role in SUBASSEMBLY_ROLES}))
    pump_head_parts = {}
    for p in head_part_rows:
        pump_head_parts.setdefault((p["finished_lot_no"], p["role"]), {}).setdefault(p["item_code"], set()).add(
            p["lot_no"])
    drafted, claim_drafts = claim_drafts, []
    for d, c_rng in drafted:
        suspect = _suspect(c_rng, d["category"], d["serial"], as_built, pump_head_parts)
        if suspect is None:
            continue
        claim_day = min(_day(d["opened_at"]) + timedelta(days=c_rng.randint(0, 3)), as_of)
        claim_drafts.append((claim_day, d, suspect, c_rng))
    claim_drafts.sort(key=lambda c: (c[0], c[1]["ticket_no"]))
    claim_of = {}
    for n, (claim_day, d, (mode, role, item, lot), c_rng) in enumerate(claim_drafts, 1):
        claim_no = f"CLM-{n:05d}"
        if (as_of - claim_day).days <= UNDER_REVIEW_DAYS and c_rng.random() < UNDER_REVIEW_CHANCE:
            decision, reason, action, cost = UNDER_REVIEW, None, None, None
        elif c_rng.random() < REJECT_SHARE:
            decision, reason, action, cost = REJECTED, c_rng.choice(REJECT_REASONS), None, 0.0
        else:
            decision, reason = ACCEPTED, None
            x = c_rng.random()
            action = REPLACE_UNIT if x < 0.1 else REPAIR_ON_SITE if x < 0.45 else REPLACE_PART
            if action == REPLACE_UNIT:
                cost = round(unit_costs.get(d["a"]["product_code"]) or UNIT_COST_FALLBACK, 2)
            elif action == REPAIR_ON_SITE:
                cost = round(c_rng.uniform(*ON_SITE_COST), 2)
            else:
                cost = round(c_rng.uniform(*REPAIR_COST[role]), 2)
        ret = d["ret"]
        claims.append({"claim_no": claim_no, "ticket_no": d["ticket_no"], "serial_no": d["serial"],
                       "product_code": d["a"]["product_code"], "customer_id": d["a"]["customer_id"],
                       "claim_date": claim_day, "failure_mode": mode, "suspected_item_code": item,
                       "suspected_lot_no": lot, "decision": decision, "reject_reason": reason,
                       "repair_action": action, "claim_cost_inr": cost,
                       "return_id": ret["return_id"] if ret else None,
                       "source": f"lifecycle_demo: claim of ticket {d['ticket_no']} (in warranty, product fault)"
                                 + (f", serial returned on real credit note {ret['return_id']}" if ret else ""),
                       "synthetic": "Y"})
        claim_of[d["ticket_no"]] = claims[-1]
    for d in drafts:
        t_rng = _rng("close", d["serial"], d["seq"])
        category, opened = d["category"], d["opened_at"]
        severity = _weighted(t_rng, SEVERITY[category])
        response = round(t_rng.uniform(*RESPONSE_HOURS[severity]), 1)
        visit = "N" if category == SPARES else ("Y" if t_rng.random() < VISIT_CHANCE[severity] else "N")
        visit_day = _day(opened) + timedelta(days=t_rng.randint(1, 7)) if visit == "Y" else None
        if visit_day is not None and visit_day > as_of:
            if planned is not None:              # 18-Dec: the day of a visit still to come (sim_service_visits)
                planned[d["ticket_no"]] = visit_day
            visit_day = None
        closed = opened + timedelta(days=t_rng.randint(*RESOLVE_DAYS), hours=t_rng.randint(1, 6))
        if visit == "Y":
            closed = max(closed, datetime.combine(_day(opened) + timedelta(days=7), time(17)))
        claim = claim_of.get(d["ticket_no"])
        if claim is not None:
            closed = max(closed, datetime.combine(claim["claim_date"] + timedelta(days=2), time(16)))
            if claim["decision"] == ACCEPTED:
                resolution = f"Warranty claim {claim['claim_no']} accepted: {claim['repair_action'].lower()} " \
                             f"({claim['failure_mode'].lower()})"
            elif claim["decision"] == REJECTED:
                resolution = f"Warranty claim {claim['claim_no']} rejected ({claim['reject_reason'].lower()}); " \
                             f"repaired at the customer's cost"
            else:
                closed, resolution = None, None
        elif category == INSTALLATION:
            resolution = "Installation guidance given" + (" on site" if visit == "Y" else " remotely")
        elif category == SPARES:
            resolution = "Spare parts quoted and supplied (chargeable)"
        elif d["in_warranty"] == "Y":
            resolution = "Checked and adjusted on site, no part fault found" if visit == "Y" else \
                "Settings corrected with the customer, no part fault found"
        else:
            resolution = "Repaired after the warranty (chargeable service)"
        if closed is not None and closed > as_of_end:
            closed, resolution = None, None
        if visit == "Y" and visit_day is None:
            closed, resolution = None, None
        a = d["a"]
        tickets.append({"ticket_no": d["ticket_no"], "serial_no": d["serial"], "product_code": a["product_code"],
                        "customer_id": a["customer_id"], "shipment_no": a["shipment_no"],
                        "invoice_number": a["invoice_number"], "opened_at": opened,
                        "channel": _weighted(t_rng, CHANNELS), "category": category, "severity": severity,
                        "first_response_hours": response, "visit_required": visit, "visit_date": visit_day,
                        "closed_at": closed, "resolution": resolution, "in_warranty": d["in_warranty"],
                        "claim_no": claim["claim_no"] if claim else None,
                        "source": f"lifecycle_demo: ticket {d['seq']} of delivered serial {d['serial']} "
                                  f"(shipment {a['shipment_no']})"
                                  + (f", returned on real credit note {d['ret']['return_id']}" if d["ret"] else ""),
                        "synthetic": "Y"})
    return tickets, claims, as_built_rows, head_part_rows


# ---------- after-sale visits (18-Dec) ----------

def visit_serials(allocations):
    """The units that get after-sale visits: serial allocations whose shipment was delivered (delivered_at set).
    A unit in transit has no visit."""
    return [a for a in allocations if a.get("serial_no") and a.get("delivered_at") is not None]


def _engineer(rng, customer_id, home):
    if customer_id not in home:
        home[customer_id] = _rng("engineer", customer_id).randint(1, ENGINEERS)
    n = home[customer_id] if rng.random() < HOME_ENGINEER_SHARE else rng.randint(1, ENGINEERS)
    return f"Service engineer {n:02d}"


def _complaint_result(rng, ticket, claim):
    """The result of a done complaint visit, from its ticket and warranty claim."""
    if claim is not None and claim["decision"] == ACCEPTED:
        return RESULT_ADJUSTED if claim["repair_action"] == REPAIR_ON_SITE else RESULT_PART
    if claim is not None and claim["decision"] == REJECTED:
        return RESULT_PART if rng.random() < 0.5 else RESULT_ADJUSTED      # repaired at the customer's cost
    if ticket["closed_at"] is not None:
        if ticket["category"] == INSTALLATION or ticket["in_warranty"] == "Y":
            return RESULT_ADJUSTED                                          # adjusted, no part fault found
        if ticket["category"] in FAULTS:
            return RESULT_PART if rng.random() < 0.6 else RESULT_ADJUSTED  # chargeable repair after the warranty
    return _weighted(rng, OPEN_COMPLAINT_RESULTS)


def _unit_visits(a, ctx):
    """The visits of one delivered unit (rows without visit_no), in visit date order."""
    serial, data_end = a["serial_no"], ctx["data_end"]
    rng = _rng("visit", serial)
    delivered = _day(a["delivered_at"])
    family = ctx["product_family"].get(a["product_code"])
    routine = family not in NO_MAINTENANCE_FAMILIES
    end = warranty_end(a["delivered_at"], a["product_code"], ctx["product_family"], ctx["months_of"])
    duty = rng.uniform(*DUTY_HOURS_PER_DAY)
    complaints = []
    for t in ctx["tickets_of"].get(serial, ()):
        if t["visit_date"] is not None:
            complaints.append((t["visit_date"], DONE, t))
        else:
            day = ctx["planned"].get(t["ticket_no"]) or max(_day(t["opened_at"]), data_end) + timedelta(days=1)
            complaints.append((day, SCHEDULED, t))
    install = delivered + timedelta(days=rng.randint(*INSTALL_AFTER_DAYS))
    done = [day for day, status, _ in complaints if status == DONE]
    if done:                                     # commissioned at the latest on the first ticket visit
        install = min(install, min(done))
    schedule = []                                # the due days of preventive maintenance
    if routine:
        while not schedule or schedule[-1] <= data_end:
            schedule.append(add_months(install, PM_MONTHS * (len(schedule) + 1)))

    def next_due(day):
        if not routine:
            return None
        k = 1
        while add_months(install, PM_MONTHS * k) <= day:
            k += 1
        return add_months(install, PM_MONTHS * k)

    rows = []

    def add(vtype, status, day, result, due, source, ticket=None):
        rows.append({"visit_no": None, "serial_no": serial, "product_code": a["product_code"],
                     "customer_id": a["customer_id"], "shipment_no": a["shipment_no"],
                     "invoice_number": a["invoice_number"], "visit_type": vtype, "status": status, "visit_date": day,
                     "engineer": _engineer(rng, a["customer_id"], ctx["home"]),
                     "result": result if status == DONE else None,
                     "running_hours": round(max(0, (day - install).days) * duty, 1) if status == DONE else None,
                     "next_due_date": due, "ticket_no": ticket,
                     "in_warranty": "Y" if end is not None and day <= end else "N",
                     "source": source, "synthetic": "Y"})

    install_status = DONE if install <= data_end else SCHEDULED
    add(INSTALL, install_status, install, _weighted(rng, ROUTINE_RESULTS), next_due(install),
        VISIT_SOURCES[INSTALL if routine else "fitment"])
    if routine and install_status == DONE:
        for i, due in enumerate(schedule):
            following = add_months(install, PM_MONTHS * (i + 2))
            if due > data_end:
                add(PREVENTIVE, SCHEDULED, due, None, following, VISIT_SOURCES[PREVENTIVE])
                break
            day = due + timedelta(days=rng.randint(PM_JITTER_DAYS[0], min(PM_JITTER_DAYS[1], (data_end - due).days)))
            add(PREVENTIVE, DONE, day, _weighted(rng, ROUTINE_RESULTS), following, VISIT_SOURCES[PREVENTIVE])
        if end is not None and end <= data_end:
            day = max(end - timedelta(days=rng.randint(*WARRANTY_CHECK_BEFORE_DAYS)), install + timedelta(days=1))
            if day <= data_end:
                add(WARRANTY_CHECK, DONE, day, _weighted(rng, ROUTINE_RESULTS), next_due(day),
                    VISIT_SOURCES[WARRANTY_CHECK])
    for day, status, t in complaints:
        result = _complaint_result(rng, t, ctx["claims"].get(t["claim_no"])) if status == DONE else None
        add(COMPLAINT, status, day, result, next_due(day), VISIT_SOURCES[COMPLAINT], ticket=t["ticket_no"])
    rows.sort(key=lambda r: (r["visit_date"], VISIT_TYPES.index(r["visit_type"]), r["ticket_no"] or ""))
    return rows


def iter_visit_chunks(inputs, tables, chunk=VISIT_CHUNK):
    """The rows of sim_service_visits in lists of about `chunk` rows (serial_no order, visit_no 'SV-0000001' ...),
    built from the delivered units (inputs["allocations"]) and the tickets / claims / warranty terms of `tables`.
    Streamed: the ~1 M rows are never all held at once. Same inputs -> same rows."""
    tickets_of = {}
    for t in sorted(tables[TICKETS_TABLE.name], key=lambda t: t["ticket_no"]):
        if t["visit_required"] == "Y":
            tickets_of.setdefault(t["serial_no"], []).append(t)
    ctx = {"data_end": inputs["as_of"], "product_family": inputs["product_family"], "tickets_of": tickets_of,
           "months_of": {t["family_code"]: t["warranty_months"] for t in tables[TERMS_TABLE.name]},
           "claims": {c["claim_no"]: c for c in tables[CLAIMS_TABLE.name]},
           "planned": inputs.get("planned_visits") or {}, "home": {}}
    n, out = 0, []
    for a in sorted(visit_serials(inputs["allocations"]), key=lambda a: a["serial_no"]):
        for row in _unit_visits(a, ctx):
            n += 1
            row["visit_no"] = f"SV-{n:07d}"
            out.append(row)
        if len(out) >= chunk:
            yield out
            out = []
    if out:
        yield out


def build_visits(inputs, tables):
    """All rows of sim_service_visits as one list (tests / small inputs; run() streams iter_visit_chunks)."""
    return [row for part in iter_visit_chunks(inputs, tables) for row in part]


class VisitCheck:
    """rule 7 (sim_service_visits), checked chunk by chunk (add) so the ~1 M rows are never all held at once;
    finish() returns the problems. Rule 0 for the visit rows: columns, synthetic, source, unique key (visit_no
    strictly ascending). Rule 7: on a delivered unit with its product, customer, shipment and invoice; no visit on or
    before the delivery day; 'Done' never after the data end (nor today), 'Scheduled' always after it; result and
    running hours only when Done; exactly one installation visit per delivered unit (1 - 10 days after delivery)
    and every delivered unit has a visit; no maintenance or warranty inspection for spare parts; in_warranty by the
    terms; next due after the visit; one complaint visit per ticket with a visit, on its visit day (Done) or after
    the data end (Scheduled), and ticket_no only on complaint visits."""

    LIMIT = 200

    def __init__(self, inputs, tables):
        self.problems, self.rows, self.counts, self.results = [], 0, {}, {}
        self.delivered = {a["serial_no"]: a for a in visit_serials(inputs["allocations"])}
        self.data_end, self.today = inputs["as_of"], inputs["today"]
        self.product_family = inputs["product_family"]
        self.months_of = {t["family_code"]: t["warranty_months"] for t in tables[TERMS_TABLE.name]}
        self.tickets = {t["ticket_no"]: t for t in tables[TICKETS_TABLE.name] if t["visit_required"] == "Y"}
        self.columns = set(VISITS_TABLE.column_names)
        self.last_key, self.seen, self.installs, self.complaints = None, set(), set(), {}

    def bad(self, rule, message):
        if len(self.problems) < self.LIMIT:
            self.problems.append(f"rule {rule}: {message}")

    def add(self, rows):
        for r in rows:
            self.rows += 1
            if set(r) != self.columns:
                self.bad(0, f"sim_service_visits: columns differ from the table: {sorted(set(r) ^ self.columns)}")
                continue
            if r["synthetic"] != "Y":
                self.bad(0, f"sim_service_visits: {r['visit_no']} is not marked synthetic")
            if not r["source"]:
                self.bad(0, f"sim_service_visits: {r['visit_no']} has no source")
            if self.last_key is not None and not r["visit_no"] > self.last_key:
                self.bad(0, f"sim_service_visits: duplicate or unordered key {r['visit_no']} after {self.last_key}")
            self.last_key = r["visit_no"]
            self._row(r)

    def _row(self, r):
        no, vtype, status, day = r["visit_no"], r["visit_type"], r["status"], r["visit_date"]
        self.counts[(vtype, status)] = self.counts.get((vtype, status), 0) + 1
        if r["result"] is not None:
            self.results[r["result"]] = self.results.get(r["result"], 0) + 1
        if vtype not in VISIT_TYPES or status not in (DONE, SCHEDULED):
            self.bad(7, f"{no}: visit type '{vtype}' / status '{status}' is not allowed")
            return
        a = self.delivered.get(r["serial_no"])
        if a is None:
            self.bad(7, f"{no}: serial {r['serial_no']} is not a delivered unit (in transit or unknown)")
            return
        self.seen.add(r["serial_no"])
        for col in ("product_code", "customer_id", "shipment_no", "invoice_number"):
            if r[col] != a[col]:
                self.bad(7, f"{no}: {col} {r[col]} != the delivery's {a[col]}")
        delivered = _day(a["delivered_at"])
        if day <= delivered:
            self.bad(7, f"{no}: visit {day} is not after the delivery {delivered}")
        if status == DONE and day > min(self.data_end, self.today):
            self.bad(7, f"{no}: a Done visit on {day}, after the data end {self.data_end}")
        if status == SCHEDULED and day <= self.data_end:
            self.bad(7, f"{no}: a Scheduled visit on {day}, not after the data end {self.data_end}")
        if status == DONE and (r["result"] not in VISIT_RESULTS or r["running_hours"] is None
                               or r["running_hours"] < 0):
            self.bad(7, f"{no}: a Done visit needs a result and running hours ({r['result']}, {r['running_hours']})")
        if status == SCHEDULED and (r["result"] is not None or r["running_hours"] is not None):
            self.bad(7, f"{no}: a Scheduled visit has a result or running hours")
        spare = self.product_family.get(r["product_code"]) in NO_MAINTENANCE_FAMILIES
        if spare and (vtype in (PREVENTIVE, WARRANTY_CHECK) or r["next_due_date"] is not None):
            self.bad(7, f"{no}: a spare part has no maintenance plan ({vtype}, next due {r['next_due_date']})")
        if r["next_due_date"] is not None and r["next_due_date"] <= day:
            self.bad(7, f"{no}: next due {r['next_due_date']} is not after the visit {day}")
        end = warranty_end(a["delivered_at"], r["product_code"], self.product_family, self.months_of)
        if r["in_warranty"] != ("Y" if end is not None and day <= end else "N"):
            self.bad(7, f"{no}: in_warranty '{r['in_warranty']}' but the warranty ends {end}")
        if vtype == INSTALL:
            if r["serial_no"] in self.installs:
                self.bad(7, f"{no}: serial {r['serial_no']} has more than one installation visit")
            self.installs.add(r["serial_no"])
            if not INSTALL_AFTER_DAYS[0] <= (day - delivered).days <= INSTALL_AFTER_DAYS[1]:
                self.bad(7, f"{no}: installation {day} not 1 - 10 days after the delivery {delivered}")
        if (vtype == COMPLAINT) != (r["ticket_no"] is not None):
            self.bad(7, f"{no}: ticket_no '{r['ticket_no']}' on a '{vtype}' visit")
        if vtype != COMPLAINT or r["ticket_no"] is None:
            return
        t = self.tickets.get(r["ticket_no"])
        self.complaints[r["ticket_no"]] = self.complaints.get(r["ticket_no"], 0) + 1
        if t is None or t["serial_no"] != r["serial_no"]:
            self.bad(7, f"{no}: ticket {r['ticket_no']} is not a ticket with a visit of serial {r['serial_no']}")
        elif t["visit_date"] is not None and (status != DONE or day != t["visit_date"]):
            self.bad(7, f"{no}: complaint visit {status} {day} != the ticket's visit {t['visit_date']}")
        elif t["visit_date"] is None and (status != SCHEDULED or day < _day(t["opened_at"])):
            self.bad(7, f"{no}: the ticket's visit is still to come, but the row is {status} {day}")

    def finish(self):
        missing = set(self.delivered) - self.seen
        if missing:
            self.bad(7, f"{len(missing)} delivered units have no visit (e.g. {sorted(missing)[:3]})")
        no_install = self.seen - self.installs
        if no_install:
            self.bad(7, f"{len(no_install)} units have no installation visit (e.g. {sorted(no_install)[:3]})")
        lost = sorted(set(self.tickets) - set(self.complaints))
        if lost:
            self.bad(7, f"{len(lost)} tickets with a visit have no complaint visit (e.g. {lost[:3]})")
        twice = sorted(t for t, n in self.complaints.items() if n > 1)
        if twice:
            self.bad(7, f"{len(twice)} tickets have more than one complaint visit (e.g. {twice[:3]})")
        return self.problems

    def summary(self):
        lines = [f"after-sale visits: {self.rows:,} rows on {len(self.seen):,} of {len(self.delivered):,} delivered "
                 f"units"]
        for vtype in VISIT_TYPES:
            lines.append(f"  {vtype}: " + ", ".join(f"{s} {self.counts.get((vtype, s), 0):,}"
                                                    for s in (DONE, SCHEDULED)))
        done = sum(self.results.values())
        lines.append("  results of done visits: " + ", ".join(
            f"{r} {self.results.get(r, 0):,} ({_pct(self.results.get(r, 0), done)} %)" for r in VISIT_RESULTS))
        return lines


# ---------- the build ----------

def build(inputs):
    """All rows of the 5 tables from the inputs (read_inputs or a test's fakes). Same inputs -> same rows."""
    so_lines = sorted(inputs["so_lines"], key=lambda s: s["sales_order_line_id"])
    rfqs = _rfqs(so_lines, inputs["covered"], inputs["data_start"], inputs["data_end"])
    payments = _payments(inputs["invoices"], so_lines, inputs["as_of"])
    terms = _terms(inputs["families"])
    planned = {}
    tickets, claims, as_built, head_parts = _service(inputs["allocations"], inputs["returns"], inputs["as_built"],
                                                     inputs["pump_head_parts"], inputs["product_family"], terms,
                                                     inputs.get("unit_costs", {}), inputs["as_of"], planned)
    inputs["as_built"], inputs["pump_head_parts"] = as_built, head_parts   # 18-Dec: the rows read, for verify()
    inputs["planned_visits"] = planned           # 18-Dec: ticket visits still to come (sim_service_visits)
    return {RFQS_TABLE.name: rfqs, PAYMENTS_TABLE.name: payments, TERMS_TABLE.name: terms,
            TICKETS_TABLE.name: tickets, CLAIMS_TABLE.name: claims}


# ---------- the checks ----------

def win_rate(rows):
    """Won lines / decided lines (Won + Lost + No quote; Open lines are not decided yet), %."""
    decided = [r for r in rows if r["status"] != OPEN]
    return _pct(sum(1 for r in decided if r["status"] == WON), len(decided))


def verify(tables, inputs):
    """The problems of a dataset as text lines ([] = sound). Each line starts with its rule:
    rule 0  every row is marked synthetic, has exactly the table's columns, a source and a unique key
    rule 1  RFQs: one 'Won' line per real SO line and none else (1:1, same customer, sales person, product, qty and
            price before discount), won value = the real ordered value before discount; enquiry 3 - 30 days before
            the order date, quote 1 - 7 days after the enquiry and not after the decision, decision = the order date;
            the category is the product's; the cost basis and margin follow the rule; a lost reason only when Lost;
            'Open' only for enquiries of the last 60 days, never decided; 'No quote' has no quote; the lines of one
            RFQ share customer, sales person, dates and status, and a won RFQ is one sales order
    rule 2  payments: one per real invoice (credit / debit notes left out), amount = the real invoice amount and the
            totals reconcile; due = invoice date + the terms' days; paid amount and dates fit the status; days late
            = paid - due
    rule 3  warranty terms: one row per product family, every ticket's pump has terms
    rule 4  tickets: on a delivered serial, with that delivery's product, customer, shipment and invoice; opened after
            the delivery; closed after opened; a visit between; in_warranty = opened within the warranty months
    rule 5  claims: from an in-warranty fault ticket of the same serial (the ticket names the claim), on or after the
            ticket's day; the suspected item is in the pump's as-built or its pump head; decision fields fit;
            return_id = a real-credit-note return of the same serial
    rule 6  no date after the as-of date (tickets, claims, payments) or after the newest order date (RFQs), and none
            after today
    rule 7  (18-Dec, only when tables holds sim_service_visits) the after-sale visits - see VisitCheck
    """
    problems = []

    def bad(rule, message):
        problems.append(f"rule {rule}: {message}")

    for table in TABLES:
        rows = tables.get(table.name)
        if rows is None:
            bad(0, f"{table.name}: missing")
            continue
        keys = set()
        for row in rows:
            if set(row) != set(table.column_names):
                bad(0, f"{table.name}: columns differ from the table: {sorted(set(row) ^ set(table.column_names))}")
                break
            if row.get("synthetic") != "Y":
                bad(0, f"{table.name}: a row is not marked synthetic")
                break
            if not row.get("source"):
                bad(0, f"{table.name}: a row without a source")
                break
            key = tuple(row[c] for c in table.primary_key)
            if key in keys:
                bad(0, f"{table.name}: duplicate key {key}")
                break
            keys.add(key)
    if any(p.startswith("rule 0:") and "missing" in p for p in problems):
        return problems

    today, as_of, data_end = inputs["today"], inputs["as_of"], inputs["data_end"]
    so_lines = {s["sales_order_line_id"]: s for s in inputs["so_lines"]}
    refs = reference_prices(inputs["so_lines"])
    unit_cost = covered_unit_costs(inputs["covered"])
    category_of = {s["product_id"]: s["category"] for s in inputs["so_lines"]}

    # rule 1: RFQs
    rfqs = tables[RFQS_TABLE.name]
    won = [r for r in rfqs if r["status"] == WON]
    seen = set()
    for r in rfqs:
        if r["status"] not in RFQ_STATUSES:
            bad(1, f"{r['rfq_no']}: status '{r['status']}' is not one of {RFQ_STATUSES}")
            continue
        if (r["status"] == LOST) != (r["lost_reason"] is not None) or \
                (r["lost_reason"] is not None and r["lost_reason"] not in dict(LOST_REASONS)):
            bad(1, f"{r['rfq_no']}/{r['rfq_line_no']}: lost reason '{r['lost_reason']}' does not fit status "
                   f"{r['status']}")
        if category_of.get(r["product_id"], r["category"]) != r["category"]:
            bad(1, f"{r['rfq_no']}/{r['rfq_line_no']}: category '{r['category']}' is not the product's")
        if r["status"] == NO_QUOTE:
            if r["quote_no"] or r["quote_date"] or r["quoted_unit_price_inr"] is not None:
                bad(1, f"{r['rfq_no']}: 'No quote' has a quote")
        else:
            if not r["quote_no"] or r["quote_date"] is None:
                bad(1, f"{r['rfq_no']}: status {r['status']} without a quote")
            elif not QUOTE_AFTER_DAYS[0] <= (r["quote_date"] - r["enquiry_date"]).days <= QUOTE_AFTER_DAYS[1]:
                bad(1, f"{r['rfq_no']}: quote {r['quote_date']} not 1 - 7 days after the enquiry {r['enquiry_date']}")
            if margin_pct(r["quoted_unit_price_inr"], r["estimated_unit_cost_inr"]) != r["quoted_margin_pct"]:
                bad(1, f"{r['rfq_no']}/{r['rfq_line_no']}: margin {r['quoted_margin_pct']} != (price - cost) / price")
        if r["status"] == OPEN:
            if r["decision_date"] is not None:
                bad(1, f"{r['rfq_no']}: an Open RFQ has a decision date")
            if (data_end - r["enquiry_date"]).days > OPEN_WINDOW_DAYS:
                bad(1, f"{r['rfq_no']}: Open but enquired {r['enquiry_date']}, more than {OPEN_WINDOW_DAYS} days "
                       f"before {data_end}")
        elif r["decision_date"] is None or r["decision_date"] < r["enquiry_date"] or \
                (r["quote_date"] is not None and r["decision_date"] < r["quote_date"]):
            bad(1, f"{r['rfq_no']}: decision {r['decision_date']} before the enquiry or quote")
        if r["status"] != WON:
            if r["sales_order_line_id"] is not None or r["so_number"] is not None:
                bad(1, f"{r['rfq_no']}: a {r['status']} line names a sales order")
            if r["status"] != NO_QUOTE and (r["cost_basis"] != COST_ASSUMED or abs(
                    _num(r["estimated_unit_cost_inr"]) - assumed_cost(refs.get(r["product_id"], 0.0),
                                                                      r["category"])) > TOL):
                bad(1, f"{r['rfq_no']}/{r['rfq_line_no']}: cost {r['estimated_unit_cost_inr']} is not the assumed "
                       f"category margin cost")
            continue
        s = so_lines.get(r["sales_order_line_id"])
        if s is None:
            bad(1, f"{r['rfq_no']}: won line names SO line {r['sales_order_line_id']}, not a real line")
            continue
        if r["sales_order_line_id"] in seen:
            bad(1, f"SO line {r['sales_order_line_id']} has more than one won RFQ line")
        seen.add(r["sales_order_line_id"])
        for col, real in (("customer_id", s["customer_id"]), ("sales_person_id", s["sales_person_id"]),
                          ("product_id", s["product_id"]), ("so_number", s["so_number"])):
            if r[col] != real:
                bad(1, f"{r['rfq_no']}: won line {col} {r[col]} != the SO line's {real}")
        if abs(_num(r["qty"]) - _num(s["quantity"])) > 1e-6 or \
                abs(_num(r["quoted_unit_price_inr"]) - _num(s["unit_price"])) > TOL:
            bad(1, f"{r['rfq_no']}: won qty / price != the SO line's {s['quantity']} / {s['unit_price']}")
        if r["decision_date"] != s["order_date"]:
            bad(1, f"{r['rfq_no']}: decision {r['decision_date']} != the order date {s['order_date']}")
        if not ENQUIRY_LEAD_DAYS[0] <= (s["order_date"] - r["enquiry_date"]).days <= ENQUIRY_LEAD_DAYS[1]:
            bad(1, f"{r['rfq_no']}: enquiry {r['enquiry_date']} not 3 - 30 days before the order {s['order_date']}")
        cost = unit_cost.get((s["so_number"], s["order_date"], s["product_code"]))
        expected = (COST_SIMULATED, cost) if cost is not None else \
            (COST_ASSUMED, assumed_cost(refs[s["product_id"]], s["category"]))
        if r["cost_basis"] != expected[0] or abs(_num(r["estimated_unit_cost_inr"]) - expected[1]) > TOL:
            bad(1, f"{r['rfq_no']}/{r['rfq_line_no']}: cost {r['cost_basis']} {r['estimated_unit_cost_inr']} != "
                   f"{expected[0]} {expected[1]}")
    missing = set(so_lines) - seen
    if missing:
        bad(1, f"{len(missing)} real SO lines have no won RFQ line (e.g. {sorted(missing)[:3]})")
    won_value = sum(_num(r["qty"]) * _num(r["quoted_unit_price_inr"]) for r in won)
    real_value = sum(_num(s["quantity"]) * _num(s["unit_price"]) for s in inputs["so_lines"])
    if abs(won_value - real_value) > max(1.0, 1e-9 * abs(real_value)):
        bad(1, f"won value {won_value:,.2f} != the real ordered value before discount {real_value:,.2f}")
    groups = {}
    for r in rfqs:
        groups.setdefault(r["rfq_no"], []).append(r)
    for no, lines in groups.items():
        shared = {(r["customer_id"], r["sales_person_id"], r["enquiry_date"], r["quote_date"], r["status"],
                   r["quote_no"]) for r in lines}
        if len(shared) > 1:
            bad(1, f"{no}: its lines differ in customer, sales person, dates or status")
        if lines[0]["status"] == WON:
            orders = {(r["so_number"], financial_year(so_lines[r["sales_order_line_id"]]["order_date"]))
                      for r in lines if r["sales_order_line_id"] in so_lines}
            if len(orders) > 1:
                bad(1, f"{no}: a won RFQ groups more than one sales order {sorted(orders)}")
        if sorted(r["rfq_line_no"] for r in lines) != list(range(1, len(lines) + 1)):
            bad(1, f"{no}: line numbers are not 1 ... {len(lines)}")

    # rule 2: payments
    payments = tables[PAYMENTS_TABLE.name]
    invoices = {i["invoice_number"]: i for i in inputs["invoices"]}
    terms_of = _so_terms(inputs["so_lines"])
    if len(payments) != len(invoices) or {p["invoice_number"] for p in payments} != set(invoices):
        bad(2, f"{len(payments)} payment rows for {len(invoices)} real invoices")
    total_real = sum(round(_num(i["amount_inr"]), 2) for i in inputs["invoices"])
    total_rows = sum(_num(p["invoice_amount_inr"]) for p in payments)
    if abs(total_real - total_rows) > max(1.0, TOL * len(payments)):
        bad(2, f"invoice amounts {total_rows:,.2f} != the real invoices {total_real:,.2f}")
    for p in payments:
        inv = invoices.get(p["invoice_number"])
        if inv is None:
            continue
        if abs(_num(p["invoice_amount_inr"]) - _num(inv["amount_inr"])) > TOL or \
                p["customer_id"] != inv["customer_id"] or p["invoice_date"] != _day(inv["invoice_date"]):
            bad(2, f"{p['invoice_number']}: amount, customer or date != the real invoice")
        terms = terms_of.get((inv["so_number"], _day(inv["so_date"])))
        if p["payment_terms"] != terms or p["terms_days"] != terms_days(terms) or \
                p["due_date"] != p["invoice_date"] + timedelta(days=p["terms_days"]):
            bad(2, f"{p['invoice_number']}: due {p['due_date']} does not follow the terms '{terms}'")
        amount, paid, status = _num(p["invoice_amount_inr"]), _num(p["paid_amount_inr"]), p["status"]
        if status == OUTSTANDING:
            ok = p["paid_date"] is None and paid == 0 and p["days_late"] is None
        elif status == PART_PAID:
            ok = p["paid_date"] is not None and 0 < paid < amount and p["days_late"] is None
        elif status in (PAID_ON_TIME, PAID_LATE):
            ok = p["paid_date"] is not None and abs(paid - amount) <= TOL and \
                p["days_late"] == max(0, (p["paid_date"] - p["due_date"]).days) and \
                (p["days_late"] > 0) == (status == PAID_LATE)
        else:
            ok = False
        if not ok:
            bad(2, f"{p['invoice_number']}: status '{status}' does not fit paid {paid} of {amount} on "
                   f"{p['paid_date']} (due {p['due_date']}, days late {p['days_late']})")
        if p["paid_date"] is not None and not is_advance(p["payment_terms"]) and p["paid_date"] < p["invoice_date"]:
            bad(2, f"{p['invoice_number']}: paid {p['paid_date']} before the invoice (not an advance)")

    # rule 3: warranty terms
    terms_rows = tables[TERMS_TABLE.name]
    months_of = {t["family_code"]: t["warranty_months"] for t in terms_rows}
    if {t["family_code"] for t in terms_rows} != {f["family_code"] for f in inputs["families"]}:
        bad(3, "warranty terms are not one row per product family")
    for t in terms_rows:
        if not t["warranty_months"] or t["warranty_months"] <= 0 or t["starts_from"] != STARTS_FROM:
            bad(3, f"{t['family_code']}: warranty {t['warranty_months']} months from '{t['starts_from']}'")

    # rule 4: tickets
    delivered = {a["serial_no"]: a for a in delivered_serials(inputs["allocations"], as_of)}
    tickets = tables[TICKETS_TABLE.name]
    claims = {c["claim_no"]: c for c in tables[CLAIMS_TABLE.name]}
    for t in tickets:
        a = delivered.get(t["serial_no"])
        if a is None:
            bad(4, f"{t['ticket_no']}: serial {t['serial_no']} is not a delivered pump")
            continue
        for col in ("product_code", "customer_id", "shipment_no", "invoice_number"):
            if t[col] != a[col]:
                bad(4, f"{t['ticket_no']}: {col} {t[col]} != the delivery's {a[col]}")
        if t["opened_at"] <= a["delivered_at"]:
            bad(4, f"{t['ticket_no']}: opened {t['opened_at']} not after the delivery {a['delivered_at']}")
        if t["closed_at"] is not None and t["closed_at"] <= t["opened_at"]:
            bad(4, f"{t['ticket_no']}: closed {t['closed_at']} not after opened")
        if (t["closed_at"] is None) != (t["resolution"] is None):
            bad(4, f"{t['ticket_no']}: closed_at and resolution must be filled together")
        if t["visit_date"] is not None and (t["visit_required"] != "Y" or t["visit_date"] < _day(t["opened_at"])
                                            or (t["closed_at"] is not None and t["visit_date"] > _day(t["closed_at"]))):
            bad(4, f"{t['ticket_no']}: visit {t['visit_date']} outside the ticket or without a visit")
        if t["visit_required"] == "Y" and t["visit_date"] is None and t["closed_at"] is not None:
            bad(4, f"{t['ticket_no']}: closed before its visit")
        end = warranty_end(a["delivered_at"], a["product_code"], inputs["product_family"], months_of)
        if end is None:
            bad(3, f"{t['ticket_no']}: the pump {t['product_code']} has no warranty terms")
        elif t["in_warranty"] != ("Y" if _day(t["opened_at"]) <= end else "N"):
            bad(4, f"{t['ticket_no']}: in_warranty '{t['in_warranty']}' but the warranty ends {end}")
        if t["claim_no"] is not None and (t["claim_no"] not in claims or claims[t["claim_no"]]["ticket_no"] !=
                                          t["ticket_no"]):
            bad(4, f"{t['ticket_no']}: claim {t['claim_no']} is not a claim of this ticket")

    # rule 5: claims
    ticket_of = {t["ticket_no"]: t for t in tickets}
    as_built = {}
    for a in inputs["as_built"]:
        as_built.setdefault(a["serial_no"], {})[a["role"]] = (a["component_item_code"], a["lot_no"])
    head_parts = {}
    for p in inputs["pump_head_parts"]:
        head_parts.setdefault(p["finished_lot_no"], {}).setdefault(p["item_code"], set()).add(p["lot_no"])
    returns = {}
    for r in inputs["returns"]:
        if r.get("serial_no"):
            returns.setdefault(r["serial_no"], set()).add(r["return_id"])
    items = set(inputs.get("items") or ())
    for c in tables[CLAIMS_TABLE.name]:
        t = ticket_of.get(c["ticket_no"])
        if t is None or t["serial_no"] != c["serial_no"] or t["claim_no"] != c["claim_no"]:
            bad(5, f"{c['claim_no']}: ticket {c['ticket_no']} is not its serial's ticket naming it")
            continue
        if t["in_warranty"] != "Y" or t["category"] not in FAULTS:
            bad(5, f"{c['claim_no']}: raised from a ticket out of warranty or without a product fault")
        if c["claim_date"] < _day(t["opened_at"]):
            bad(5, f"{c['claim_no']}: claim {c['claim_date']} before the ticket {t['opened_at']}")
        for col in ("product_code", "customer_id"):
            if c[col] != t[col]:
                bad(5, f"{c['claim_no']}: {col} != the ticket's")
        built = as_built.get(c["serial_no"], {})
        head = next((built[r] for r in SUBASSEMBLY_ROLES if r in built), None)
        allowed = {item: {lot} for item, lot in built.values()}
        for item, lots in (head_parts.get(head[1], {}) if head else {}).items():
            allowed.setdefault(item, set()).update(lots)
        if c["suspected_item_code"] not in allowed:
            bad(5, f"{c['claim_no']}: suspected item {c['suspected_item_code']} is not in the pump's as-built or "
                   f"pump head")
        elif c["suspected_lot_no"] is not None and c["suspected_lot_no"] not in allowed[c["suspected_item_code"]]:
            bad(5, f"{c['claim_no']}: lot {c['suspected_lot_no']} is not a lot of that item in the pump")
        if items and c["suspected_item_code"] not in items:
            bad(5, f"{c['claim_no']}: suspected item {c['suspected_item_code']} is not in sim_items")
        d = c["decision"]
        fits = (d == ACCEPTED and c["reject_reason"] is None and c["repair_action"] in
                (REPAIR_ON_SITE, REPLACE_PART, REPLACE_UNIT) and _num(c["claim_cost_inr"]) > 0) or \
               (d == REJECTED and c["reject_reason"] and c["repair_action"] is None and c["claim_cost_inr"] == 0) or \
               (d == UNDER_REVIEW and c["reject_reason"] is None and c["repair_action"] is None
                and c["claim_cost_inr"] is None)
        if not fits:
            bad(5, f"{c['claim_no']}: decision '{d}' does not fit reason / action / cost")
        if c["return_id"] is not None and c["return_id"] not in returns.get(c["serial_no"], set()):
            bad(5, f"{c['claim_no']}: return {c['return_id']} is not a return of serial {c['serial_no']}")
        if c["return_id"] is None and returns.get(c["serial_no"]):
            bad(5, f"{c['claim_no']}: serial {c['serial_no']} has a credit-note return, return_id is empty")

    # rule 6: no date after the as-of date / today
    limit = min(as_of, today)
    for table, columns, bound in ((RFQS_TABLE, ("enquiry_date", "quote_date", "decision_date"), min(data_end, today)),
                                  (PAYMENTS_TABLE, ("invoice_date", "paid_date"), limit),
                                  (TICKETS_TABLE, ("opened_at", "visit_date", "closed_at"), limit),
                                  (CLAIMS_TABLE, ("claim_date",), limit)):
        late = [(r[table.primary_key[0]], c, r[c]) for r in tables[table.name] for c in columns
                if r[c] is not None and _day(r[c]) > bound]
        if late:
            bad(6, f"{table.name}: {len(late)} dates after {bound}, e.g. {late[0]}")

    # rule 7 (18-Dec): the after-sale visits, when given as a list (run() checks the streamed chunks with VisitCheck)
    if VISITS_TABLE.name in tables:
        check = VisitCheck(inputs, tables)
        check.add(tables[VISITS_TABLE.name])
        problems += check.finish()
    return problems


# ---------- the example and the summary ----------

def example(tables, inputs):
    """One delivered EXAMPLE_PRODUCT pump with a ticket and a claim, through the lifecycle (ids only); None if none."""
    claims = sorted((c for c in tables[CLAIMS_TABLE.name] if c["product_code"] == EXAMPLE_PRODUCT),
                    key=lambda c: (c["decision"] != ACCEPTED, c["claim_no"]))
    if not claims:
        return None
    claim = claims[0]
    ticket = next(t for t in tables[TICKETS_TABLE.name] if t["ticket_no"] == claim["ticket_no"])
    alloc = next(a for a in inputs["allocations"] if a.get("serial_no") == claim["serial_no"])
    invoice = next((i for i in inputs["invoices"] if i["invoice_number"] == ticket["invoice_number"]), None)
    so_line = None
    if invoice is not None:
        so_line = next((s for s in sorted(inputs["so_lines"], key=lambda s: s["sales_order_line_id"])
                        if s["so_number"] == invoice["so_number"] and s["order_date"] == _day(invoice["so_date"])
                        and s["product_code"] == EXAMPLE_PRODUCT), None)
    rfq = next((r for r in tables[RFQS_TABLE.name] if so_line and r["sales_order_line_id"] ==
                so_line["sales_order_line_id"]), None)
    payment = next((p for p in tables[PAYMENTS_TABLE.name] if p["invoice_number"] == ticket["invoice_number"]), None)
    return {"rfq": rfq, "so_line": so_line, "order_no": alloc.get("order_no"), "shipment_no": alloc["shipment_no"],
            "delivered_at": alloc["delivered_at"], "invoice": invoice, "payment": payment, "serial_no":
            claim["serial_no"], "ticket": ticket, "claim": claim, "customer_id": claim["customer_id"]}


def example_lines(ex):
    if ex is None:
        return [f"  no {EXAMPLE_PRODUCT} pump has a claim"]
    rfq, so, t, c, p = ex["rfq"], ex["so_line"], ex["ticket"], ex["claim"], ex["payment"]
    out = [f"  customer {ex['customer_id']}"]
    if rfq:
        out.append(f"  RFQ {rfq['rfq_no']} line {rfq['rfq_line_no']} enquiry {rfq['enquiry_date']}, quote "
                   f"{rfq['quote_no']} {rfq['quote_date']} at {rfq['quoted_unit_price_inr']:,.2f} INR "
                   f"({rfq['cost_basis']}, margin {rfq['quoted_margin_pct']} %) -> {rfq['status']} "
                   f"{rfq['decision_date']}")
    if so:
        out.append(f"  SO {so['so_number']} of {so['order_date']} (real line {so['sales_order_line_id']}, qty "
                   f"{_num(so['quantity']):g}, sales person {so['sales_person_id']})")
    out.append(f"  production order {ex['order_no']} -> serial {ex['serial_no']} -> shipment {ex['shipment_no']} "
               f"delivered {ex['delivered_at']}")
    if ex["invoice"]:
        out.append(f"  invoice {ex['invoice']['invoice_number']} of {_day(ex['invoice']['invoice_date'])}"
                   + (f" -> payment {p['status']} (due {p['due_date']}, paid {p['paid_date']})" if p else ""))
    out.append(f"  ticket {t['ticket_no']} {t['opened_at']} {t['category']} ({t['severity']}, in warranty "
               f"{t['in_warranty']}) closed {t['closed_at']}")
    out.append(f"  claim {c['claim_no']} {c['claim_date']} {c['failure_mode']}: suspected {c['suspected_item_code']} "
               f"lot {c['suspected_lot_no']} -> {c['decision']}"
               + (f", {c['repair_action']}, {c['claim_cost_inr']:,.2f} INR" if c["decision"] == ACCEPTED else ""))
    return out


def summary(tables, inputs, seconds):
    rfqs = tables[RFQS_TABLE.name]
    pays = tables[PAYMENTS_TABLE.name]
    tickets = tables[TICKETS_TABLE.name]
    claims = tables[CLAIMS_TABLE.name]
    out = []
    by_status = {}
    for r in rfqs:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    out.append(f"RFQs: {len(rfqs):,} lines on {len({r['rfq_no'] for r in rfqs}):,} RFQs "
               f"({', '.join(f'{s} {by_status.get(s, 0):,}' for s in RFQ_STATUSES)}); win rate {win_rate(rfqs)} % "
               f"(won / decided lines); cost basis of won lines: "
               f"{sum(1 for r in rfqs if r['cost_basis'] == COST_SIMULATED):,} simulated order cost")
    by_cat = {}
    for r in rfqs:
        by_cat.setdefault(r["category"], []).append(r)
    out.append("  win rate by category: " + ", ".join(f"{c} {win_rate(rows)} %" for c, rows in sorted(by_cat.items())))
    by_sp = {}
    for r in rfqs:
        by_sp.setdefault(r["sales_person_id"], []).append(r)
    rates = sorted((win_rate(rows), sp) for sp, rows in by_sp.items() if len(rows) >= 50)
    if rates:
        out.append(f"  win rate by sales person ({len(rates)} with 50+ lines): lowest {rates[0][0]} % (id {rates[0][1]}), "
                   f"highest {rates[-1][0]} % (id {rates[-1][1]})")
    split = {}
    for p in pays:
        split[p["status"]] = split.get(p["status"], 0) + 1
    outstanding = sum(_num(p["invoice_amount_inr"]) - _num(p["paid_amount_inr"]) for p in pays
                      if p["status"] in (OUTSTANDING, PART_PAID))
    late = [p["days_late"] for p in pays if p["status"] == PAID_LATE]
    out.append(f"payments: {len(pays):,} real invoices ({', '.join(f'{s} {split.get(s, 0):,}' for s in PAYMENT_STATUSES)}); "
               f"outstanding {outstanding:,.0f} INR as of {inputs['as_of']}; paid late on average "
               f"{(sum(late) / len(late)) if late else 0:.1f} days")
    delivered = len(delivered_serials(inputs["allocations"], inputs["as_of"]))
    serials = len({t["serial_no"] for t in tickets})
    out.append(f"service tickets: {len(tickets):,} on {serials:,} of {delivered:,} delivered units "
               f"({_pct(serials, delivered)} %); open {sum(1 for t in tickets if t['closed_at'] is None)}, in warranty "
               f"{sum(1 for t in tickets if t['in_warranty'] == 'Y')}")
    decisions = {}
    for c in claims:
        decisions[c["decision"]] = decisions.get(c["decision"], 0) + 1
    fault_in = sum(1 for t in tickets if t["in_warranty"] == "Y" and t["category"] in FAULTS)
    out.append(f"warranty claims: {len(claims)} of {fault_in} in-warranty fault tickets ({_pct(len(claims), fault_in)} "
               f"%): {', '.join(f'{d} {decisions.get(d, 0)}' for d in (ACCEPTED, REJECTED, UNDER_REVIEW))}; accepted "
               f"cost {sum(_num(c['claim_cost_inr']) for c in claims if c['decision'] == ACCEPTED):,.0f} INR; "
               f"{sum(1 for c in claims if c['return_id'])} on a credit-note return; "
               f"{sum(1 for c in claims if c['suspected_lot_no'] is None)} without one traceable lot")
    out.append(f"example ({EXAMPLE_PRODUCT}, one pump from RFQ to warranty claim):")
    out += example_lines(example(tables, inputs))
    out.append(f"built in {seconds:.1f} s")
    return out


# ---------- reading and writing ----------

def _records(frame):
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _dates(rows, *columns):
    for row in rows:
        for c in columns:
            v = row.get(c)
            if isinstance(v, datetime):
                row[c] = v.date()
            elif v is not None and hasattr(v, "to_pydatetime"):
                row[c] = v.to_pydatetime().date()
    return rows


def _datetimes(rows, *columns):
    for row in rows:
        for c in columns:
            v = row.get(c)
            if v is not None and hasattr(v, "to_pydatetime"):
                row[c] = v.to_pydatetime()
    return rows


def _ints(rows, *columns):
    for row in rows:
        for c in columns:
            if row.get(c) is not None:
                row[c] = int(row[c])
    return rows


def _scalar_date(engine, sql):
    value = read_frame(engine, sql)["d"].iloc[0]
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    return value.date() if isinstance(value, datetime) else value


def read_inputs(engine):
    """Everything build() needs from ss_gold - read only, in a few grouped queries."""
    have = set(read_frame(engine, "SELECT TABLE_NAME AS t FROM information_schema.TABLES "
                                  "WHERE TABLE_SCHEMA = :db", {"db": GOLD_DB})["t"])
    missing = [t for t in READS + REAL_READS if t not in have]
    if missing:
        raise SystemExit(f"Tables missing ({', '.join(missing)}) - run ml/bom_demo.py, ml/production_demo.py and "
                         f"ml/order_to_sale_demo.py first.")
    q = lambda sql, params=None: _records(read_frame(engine, sql, params))   # noqa: E731
    so_lines = q("""
        SELECT s.sales_order_line_id, s.so_number, s.order_date, s.customer_id, s.product_id, p.product_code,
               COALESCE(p.product_category, p.sap_segment, 'Not classified') AS category, s.sales_person_id,
               s.quantity, s.unit_price, s.payment_terms, s.status
        FROM fact_sales_order_lines s JOIN dim_products p ON p.product_id = s.product_id""")
    _dates(so_lines, "order_date")
    _ints(so_lines, "sales_order_line_id", "so_number", "customer_id", "product_id", "sales_person_id")
    covered = _dates(q("""
        SELECT m.so_number, f.so_date, m.product_code, SUM(m.calibrated_cost_inr) AS calibrated_cost_inr,
               SUM(m.serial_units) AS serial_units
        FROM sim_order_margins m JOIN fact_invoice_lines f ON f.invoice_line_id = m.invoice_line_id
        WHERE m.serial_units > 0
        GROUP BY m.so_number, f.so_date, m.product_code"""), "so_date")
    _ints(covered, "so_number", "serial_units")
    invoices = _dates(q("""
        SELECT invoice_number, MIN(invoice_date) AS invoice_date, MIN(customer_id) AS customer_id,
               MIN(so_number) AS so_number, MIN(so_date) AS so_date,
               SUM(COALESCE(net_line_total_incl_gst, net_taxable_value)) AS amount_inr, COUNT(*) AS `lines`
        FROM fact_invoice_lines WHERE document_type = 'INVOICE'
        GROUP BY invoice_number"""), "invoice_date", "so_date")
    _ints(invoices, "customer_id", "so_number", "lines")
    allocations = _datetimes(q("""
        SELECT a.serial_no, s.order_no, a.product_code, a.customer_id, a.shipment_no, a.invoice_number,
               h.status AS shipment_status, h.delivered_at
        FROM sim_serial_allocations a JOIN sim_shipments h ON h.shipment_no = a.shipment_no
        JOIN sim_serials s ON s.serial_no = a.serial_no
        WHERE a.serial_no IS NOT NULL"""), "delivered_at")
    _ints(allocations, "customer_id")
    returns = _dates(q("SELECT return_id, serial_no, note_date, customer_id FROM sim_returns_warranty"), "note_date")
    roles = ", ".join(f"'{r}'" for r in AS_BUILT_ROLES)
    head_roles = ", ".join(f"'{r}'" for r in PUMP_HEAD_ROLES)

    def _in(values):
        return ", ".join(f"'{v}'" for v in values if re.fullmatch(r"[A-Za-z0-9_-]+", str(v)))

    def as_built(serials):
        """18-Dec: the as-built lines of the claimed serials only (not of the 200,000 delivered units)."""
        out = []
        for k in range(0, len(serials), 2000):
            part = _in(serials[k:k + 2000])
            if part:
                out += q(f"""SELECT serial_no, role, component_item_code, lot_no FROM sim_as_built_lines
                             WHERE serial_no IN ({part}) AND role IN ({roles})""")
        return out

    def pump_head_parts(lots):
        """The seal / bearing / rotor set lots issued to the subassembly lots of the claims."""
        out = []
        for k in range(0, len(lots), 2000):
            part = _in(lots[k:k + 2000])
            if part:
                out += q(f"""
                    SELECT DISTINCT r.finished_lot_no, q.role, i.item_code, i.lot_no
                    FROM sim_production_receipts r
                    JOIN sim_material_issues i ON i.order_no = r.order_no
                    JOIN sim_order_requirements q ON q.order_no = i.order_no AND q.line_no = i.bom_line_no
                    WHERE r.finished_lot_no IN ({part}) AND r.order_level = 'Subassembly'
                      AND q.role IN ({head_roles})""")
        return out
    families = q("SELECT family_code, family_name, product_category FROM sim_product_families")
    product_family = {r["product_code"]: r["family_code"]
                      for r in q("SELECT product_code, family_code FROM sim_product_variants")}
    unit_costs = {r["product_code"]: float(r["c"]) for r in q(
        "SELECT product_code, calibrated_cost_per_unit_inr AS c FROM sim_cost_calibration "
        "WHERE calibrated_cost_per_unit_inr IS NOT NULL")} if "sim_cost_calibration" in have else {}
    items = set(read_frame(engine, "SELECT item_code FROM sim_items")["item_code"]) if "sim_items" in have else set()
    today = _scalar_date(engine, "SELECT CURDATE() AS d")
    data_end = _scalar_date(engine, "SELECT MAX(order_date) AS d FROM fact_sales_order_lines")
    data_start = _scalar_date(engine, "SELECT MIN(order_date) AS d FROM fact_sales_order_lines")
    newest_invoice = _scalar_date(engine, "SELECT MAX(invoice_date) AS d FROM fact_invoice_lines")
    return {"so_lines": so_lines, "covered": covered, "invoices": invoices, "allocations": allocations,
            "returns": returns, "as_built": as_built, "pump_head_parts": pump_head_parts, "families": families,
            "product_family": product_family, "unit_costs": unit_costs, "items": items, "today": today,
            "data_start": data_start, "data_end": min(data_end, today), "as_of": min(newest_invoice, today)}


def write_tables(tables, engine):
    """DROP + CREATE + INSERT of this command's own sim_* tables (TABLES), only inside ss_gold: every table name
    passes db.check_target first and the connection must really be on ss_gold. Nothing else is touched (no real
    table, no other generator's table, not ml_run_log). Returns {table name: rows in the table}."""
    for table in TABLES:
        check_target(GOLD_DB, table.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLES[0].name)
        for table in TABLES:
            run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, table.create_sql())
            insert_rows(conn, table, tables[table.name], chunk=5000)
        return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                for table in TABLES}


VISITS_BUILD = VISITS_TABLE.name + "_build"     # 18-Dec: the visits are streamed into this table first


def write_visits(chunks, check, engine):
    """18-Dec: stream the visit rows into sim_service_visits_build (CREATE with the columns, comments and indexes
    of sim_service_visits), checking each chunk with `check` (VisitCheck) before it is inserted. Returns the
    problems (check.finish()); the caller drops the build table on a problem (drop_visits_build) or renames it
    (publish_visits), so the live sim_service_visits is never half written. Only inside ss_gold."""
    staging = MlTable(VISITS_BUILD, VISITS_TABLE.comment, VISITS_TABLE.columns, VISITS_TABLE.primary_key)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), VISITS_BUILD)
        run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{VISITS_BUILD}`")
        run_ddl(conn, VISITS_TABLE.create_sql().replace(f"`{GOLD_DB}`.`{VISITS_TABLE.name}`",
                                                        f"`{GOLD_DB}`.`{VISITS_BUILD}`", 1))
    for part in chunks:
        check.add(part)
        if check.problems:
            break
        with engine.begin() as conn:
            insert_rows(conn, staging, part, chunk=5000)
    return check.finish()


def drop_visits_build(engine):
    check_target(GOLD_DB, VISITS_BUILD)
    with engine.begin() as conn:
        run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{VISITS_BUILD}`")


def publish_visits(engine):
    """Replace sim_service_visits by the checked build table (DROP + RENAME). Returns its row count."""
    check_target(GOLD_DB, VISITS_TABLE.name)
    check_target(GOLD_DB, VISITS_BUILD)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), VISITS_TABLE.name)
        run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{VISITS_TABLE.name}`")
        run_ddl(conn, f"RENAME TABLE `{GOLD_DB}`.`{VISITS_BUILD}` TO `{GOLD_DB}`.`{VISITS_TABLE.name}`")
        return conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{VISITS_TABLE.name}`")).scalar()


def run(dry_run=False, out=print):
    """Read ss_gold, build the dataset, check it and (unless dry_run) write it. Returns the tables (without the
    streamed visits)."""
    started = clock.time()
    engine = gold_engine()
    try:
        inputs = read_inputs(engine)
        out(f"Read ss_gold in {clock.time() - started:.1f} s: {len(inputs['so_lines']):,} real SO lines, "
            f"{len(inputs['invoices']):,} real invoices, {len(inputs['allocations']):,} allocated serials; "
            f"orders to {inputs['data_end']}, as of {inputs['as_of']}")
        tables = build(inputs)
        for line in summary(tables, inputs, clock.time() - started):
            out(line)
        problems = verify(tables, inputs)
        if problems:
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The checks found {len(problems)} problem(s) - nothing written.")
        out("Checks: rules 0-6 hold (RFQs, payments, warranty terms, service tickets, warranty claims, dates).")
        visits_started = clock.time()
        check = VisitCheck(inputs, tables)
        chunks = iter_visit_chunks(inputs, tables)
        if dry_run:
            for part in chunks:
                check.add(part)
            problems = check.finish()
        else:
            problems = write_visits(chunks, check, engine)
        if problems:
            if not dry_run:
                drop_visits_build(engine)
            for problem in problems[:25]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The checks found {len(problems)} problem(s) - nothing written.")
        for line in check.summary():
            out(line)
        out(f"Checks: rule 7 holds (after-sale visits); built{'' if dry_run else ' and staged'} in "
            f"{clock.time() - visits_started:.1f} s.")
        if dry_run:
            out("--dry-run: checked, nothing written to MySQL. Rows: "
                + ", ".join(f"{t.name} {len(tables[t.name])}" for t in TABLES)
                + f", {VISITS_TABLE.name} {check.rows}")
        else:
            counts = write_tables(tables, engine)
            counts[VISITS_TABLE.name] = publish_visits(engine)
            out(f"Wrote into {GOLD_DB} (SYNTHETIC demonstration data): "
                + ", ".join(f"{k} {v}" for k, v in counts.items()))
        out(f"Run time {clock.time() - started:.1f} s")
        return tables
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Make the SYNTHETIC customer lifecycle records (RFQs, payments, warranty terms, service tickets, "
                    "warranty claims, after-sale visits) as sim_* tables in ss_gold.")
    parser.add_argument("--dry-run", action="store_true", help="build and check, write nothing into MySQL")
    args = parser.parse_args()
    run(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
