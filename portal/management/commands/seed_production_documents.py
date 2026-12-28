"""14-Dec: fill the production document registry (registry.py) for the production digital thread (every trochoid
pump with simulated production records).

1. The Cost Estimator's STEP files become STEP documents linked to their item code. The file is COPIED into the
   registry folder (<data>/documents/<id>/v1/...): the registry's versions are never overwritten, so they must not
   share a file the Cost Estimator may replace. A STEP model whose drawing link engineering has not confirmed
   (CadPart.engineering_confirmed) stays a draft.
2. SYNTHETIC placeholder documents (a one-page PDF each, printed "Synthetic document - demo (SS Manufacturing)"),
   approved by this command:
   - a drawing per made item with a route (DRG-<item>), linked to the item; read from sim_routings, else from the
     MBOM headers of the family (sim_bom_headers);
   - a work instruction per route operation (sim_routing_operations.work_instruction_doc, else
     WI-<routing without RT->-<op 3 digits>), linked to the route operation (routing_id + op_no);
   - a material certificate per supplier lot (sim_material_lots.certificate_doc, else MTC-<lot_no>), linked to the lot.
   Production orders (sim_production_orders) and finished lots (sim_production_receipts) are linked to their item's
   drawing, PINNED to the version current now (the drawing version the order / lot was made to).
   15-Dec (docs_design/production_thread_data_model.md section 12):
   - an inspection specification per sim_inspection_plans.spec_doc (SPEC-<item>-<op>), linked to each of its
     inspection plans and to the item - it says the limits are an unverified project assumption;
   - a test procedure per sim_inspection_plans.test_procedure_doc (TPR-<item>-<op>), linked to the route operation;
   - a calibration certificate per sim_instrument_calibrations.certificate_doc (CC-<instrument>-<NN>), linked to the
     instrument, in force from the calibration day;
   - a test report TR-<serial> per RELEASED pump of TEST_REPORT_PRODUCT (FG00849, about 1,800; the run test and
     insulation values in it), linked to the serial. --test-reports all: every released pump (about 21,000 - slow,
     several minutes). A pump without its test report is not releasable in the Product Lifecycle's release check
     (it checks the registry);
   - a supplier approval per approved supplier part (sim_supplier_parts, SPA-<supplier>-<item>), linked to the
     supplier part ('<supplier_id>:<item_code>'), the supplier and the item;
   - a traveler per finished-product order of TEST_REPORT_PRODUCT (TRV-<order_no>), linked to the order.
   Every placeholder has an owner role (a synthetic role text), version 1 approved, and an effective date.
   The sim_ tables are read from ss_gold (read-only user, warehouse.run_select_params). A table that is not there is
   skipped and named in the summary.

python manage.py seed_production_documents                    all of the above
python manage.py seed_production_documents --no-warehouse     only the STEP files (no ss_gold read)
python manage.py seed_production_documents --test-reports all a test report for every released pump

Safe to run again: a document is found by its number, a link by (document, version, target), so nothing is doubled
and no stored file is touched again. When the production records were generated again (e.g. 14-Dec: from the 2 pilot
pumps to every trochoid pump, which numbers the orders anew), a link this command made earlier that the new records
no longer back (an order or a finished lot of another item now, a traveler of an order that is gone, a test report of
a pump no longer released) is removed; links made by a person are never touched.
"""
import datetime
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand
from django.utils import timezone

from portal import registry
from portal.models import CadPart, Document, DocumentLink, DocumentVersion

PILOT_FAMILY = "TP"
TEST_REPORT_PRODUCT = "FG00849"     # the test reports and travelers are made for this pump (the pilot)
SOURCE = "seed_production_documents"
MAX_ROWS = 2_000_000                # as validate_thread; 28-Dec: 50,000 was fewer than the orders and lots there are
STEP_SOURCE = "Copied from the Cost Estimator"
# the role that owns each kind of placeholder (synthetic role texts, not people)
OWNER_ROLES = {
    "step": "Design engineering (synthetic role)",
    "drawing": "Design engineering (synthetic role)",
    "work_instruction": "Manufacturing engineering (synthetic role)",
    "material_certificate": "Incoming quality (synthetic role)",
    "specification": "Quality engineering (synthetic role)",
    "test_procedure": "Test engineering (synthetic role)",
    "calibration_certificate": "Metrology and calibration (synthetic role)",
    "test_report": "Test bay (synthetic role)",
    "supplier_approval": "Supplier quality (synthetic role)",
    "traveler": "Production planning (synthetic role)",
}
UNVERIFIED = "Limits: project assumption - not an approved specification (unverified)."


class Missing(Exception):
    """A sim_ table (or a column it needs) is not in ss_gold, or it has more rows than one read takes."""


def _date(value):
    """A date from a MySQL date / datetime / 'YYYY-MM-DD...' text; None when it is none."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _value(value):
    return "-" if value is None or value == "" else (f"{float(value):g}" if isinstance(value, float) else str(value))


class Command(BaseCommand):
    help = "Register the Cost Estimator's STEP files and the synthetic placeholder documents (re-run safe)."

    def add_arguments(self, parser):
        parser.add_argument("--no-warehouse", action="store_true",
                            help="do not read ss_gold: only the Cost Estimator's STEP files")
        parser.add_argument("--test-reports", choices=("pilot", "all"), default="pilot",
                            help=f"test reports for the released pumps of {TEST_REPORT_PRODUCT} (pilot, default) or of "
                                 "every product (all: about 21,000 documents, several minutes)")

    def handle(self, *args, **options):
        self.docs_made, self.versions_made, self.links_made = Counter(), Counter(), Counter()
        self.links_removed, self.owners_set = Counter(), 0
        self.skipped = []
        self.test_reports = options["test_reports"]
        # a document already linked to a target (pinned or not) is not linked to it again
        self.existing_links = set(DocumentLink.objects.values_list("document_id", "target_kind", "target_key", "op_no"))
        self.known = {d.doc_no: d for d in Document.objects.all()}
        self.with_versions = set(DocumentVersion.objects.values_list("document_id", flat=True).distinct())
        self.seed_step_files()
        if options["no_warehouse"]:
            self.skipped.append("everything from ss_gold (--no-warehouse)")
        else:
            self.seed_from_warehouse()
        self.report()

    # ---------- helpers ----------

    def document(self, doc_no, doc_type, title, synthetic, source):
        document = self.known.get(doc_no)
        owner = OWNER_ROLES.get(doc_type, "")
        if document is None:
            document = Document.objects.create(doc_no=doc_no, doc_type=doc_type, title=title[:200],
                                               synthetic=synthetic, source=source[:200], owner_role=owner)
            self.known[doc_no] = document
            self.docs_made[doc_type] += 1
        elif not document.owner_role and document.source.startswith((SOURCE, STEP_SOURCE)) and owner:
            document.owner_role = owner           # made by this command before owner roles existed (15-Dec)
            document.save(update_fields=["owner_role"])
            self.owners_set += 1
        return document

    def first_version(self, document, name, data, approve, note, effective_from=None):
        """Version 1 when the document has none yet (an existing document keeps its versions as they are)."""
        if document.pk in self.with_versions:
            return None
        version = registry.add_version(document, name, [data], None, note, effective_from)
        self.with_versions.add(document.pk)
        self.versions_made[document.doc_type] += 1
        if approve:
            version, _ = registry.approve(version)
        return version

    def link(self, document, kind, key, op_no=None, version=None):
        mark = (document.pk, kind, key, op_no)
        if mark in self.existing_links:
            return
        registry.add_link(document, kind, key, op_no, version, note=SOURCE)
        self.existing_links.add(mark)
        self.links_made[kind] += 1

    def placeholder(self, doc_no, doc_type, title, lines, links, effective_from=None):
        document = self.document(doc_no, doc_type, title, True, f"{SOURCE}: synthetic placeholder")
        if document.pk not in self.with_versions:
            pdf = registry.placeholder_pdf(f"{doc_no} - {title}"[:80], [
                f"Document type: {registry.TYPES[doc_type]}", f"Owner: {OWNER_ROLES.get(doc_type, '-')}",
                *([f"Effective from: {effective_from.isoformat()}"] if effective_from else []), *lines])
            self.first_version(document, f"{doc_no}.pdf", pdf, approve=True,
                               note="Synthetic placeholder, approved by the seed command",
                               effective_from=effective_from)
        for kind, key, op_no in links:
            self.link(document, kind, key, op_no)
        return document

    # ---------- 1. the Cost Estimator's STEP files ----------

    def seed_step_files(self):
        parts = list(CadPart.objects.order_by("product_code", "revision", "pk"))
        stored = 0
        for part in parts:
            if not part.step_file:
                self.skipped.append(f"STEP: {part.product_code} rev {part.revision} has no STEP file")
                continue
            try:
                with part.step_file.open("rb") as handle:
                    data = handle.read()
            except OSError:
                self.skipped.append(f"STEP: the file of {part.product_code} rev {part.revision} is missing on disk")
                continue
            doc_no = f"STEP-{part.product_code}-{part.revision or '0'}"
            title = f"STEP model {part.product_code} ({part.drawing_no or 'no drawing no'} rev {part.revision or '-'})"
            document = self.document(doc_no, "step", title, part.simulated,
                                     f"{STEP_SOURCE} (part {part.pk}, {part.step_file.name})")
            name = part.step_file.name.rsplit("/", 1)[-1]
            note = (f"{STEP_SOURCE}: {part.step_file.name}" +
                    (" - a simulated POC solid" if part.simulated else ""))
            self.first_version(document, name, data, approve=part.engineering_confirmed, note=note)
            self.link(document, "item", part.product_code)
            stored += 1
        self.step_parts = (stored, len(parts))

    # ---------- 2. the placeholders from ss_gold ----------

    def rows(self, sql, params=()):
        from portal.rag import warehouse
        result = warehouse.run_select_params(sql, params, MAX_ROWS)
        if result.get("truncated"):
            # never work on a part of the records: the links of the rows not read would be removed as outdated
            raise Missing(f"a read of more than {MAX_ROWS} rows - nothing was made or removed from it")
        return [dict(zip(result["columns"], row)) for row in result["rows"]]

    def seed_from_warehouse(self):
        from portal.rag import warehouse
        try:
            names = self.rows("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = %s AND "
                              "LEFT(table_name, 4) = 'sim_'", (warehouse.database_name(),))
            self.tables = {str(r["name"]).lower() for r in names}
            columns = self.rows("SELECT table_name AS t, column_name AS c FROM information_schema.columns "
                                "WHERE table_schema = %s AND LEFT(table_name, 4) = 'sim_'", (warehouse.database_name(),))
        except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
            self.skipped.append(f"everything from ss_gold (it could not be read: {exc.__class__.__name__})")
            return
        self.columns = {}
        for row in columns:
            self.columns.setdefault(str(row["t"]).lower(), set()).add(str(row["c"]).lower())
        self.descriptions = {}
        if "sim_items" in self.tables:
            try:
                self.descriptions = {r["item_code"]: r["description"] or "" for r in
                                     self.rows("SELECT item_code, description FROM sim_items")}
            except (Missing, warehouse.WarehouseUnavailable, warehouse.QueryError):
                self.skipped.append("item descriptions (sim_items could not be read)")
        drawings = self.seed_drawings()
        for step in (self.seed_work_instructions, self.seed_certificates, self.link_orders, self.link_finished_lots,
                     self.seed_specifications, self.seed_test_procedures, self.seed_calibration_certificates,
                     self.seed_test_reports, self.seed_supplier_approvals, self.seed_travelers):
            try:
                step(drawings)
            except Missing as exc:
                self.skipped.append(str(exc))
            except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
                self.skipped.append(f"{step.__name__}: ss_gold could not be read ({exc.__class__.__name__})")

    def need(self, table, *cols):
        if table not in self.tables:
            raise Missing(f"{table} is not in ss_gold yet")
        absent = [c for c in cols if c not in self.columns.get(table, set())]
        if absent:
            raise Missing(f"{table} has no column {', '.join(absent)}")
        return self.columns[table]

    def made_items(self):
        """[(item_code, routing revisions)] of the pilot's made items: sim_routings, else the pilot family's MBOMs."""
        try:
            self.need("sim_routings", "routing_id", "item_code")
            rows = self.rows("SELECT routing_id, item_code FROM sim_routings ORDER BY item_code, routing_id")
            items = {}
            for row in rows:
                items.setdefault(row["item_code"], []).append(row["routing_id"])
            return sorted(items.items()), "sim_routings"
        except Missing as exc:
            self.skipped.append(f"{exc} - the drawings come from the pilot family's MBOM headers instead")
        self.need("sim_bom_headers", "parent_item_code", "bom_type", "family_code")
        rows = self.rows("SELECT DISTINCT parent_item_code FROM sim_bom_headers WHERE bom_type = 'MBOM' AND "
                         "family_code = %s ORDER BY parent_item_code", (PILOT_FAMILY,))
        return [(r["parent_item_code"], []) for r in rows], "sim_bom_headers"

    def seed_drawings(self):
        """{item_code: (drawing document, its current version)}."""
        from portal.rag import warehouse
        try:
            items, origin = self.made_items()
        except Missing as exc:
            self.skipped.append(f"drawings: {exc}")
            return {}
        except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
            self.skipped.append(f"drawings: ss_gold could not be read ({exc.__class__.__name__})")
            return {}
        drawings = {}
        for item, routings in items:
            description = self.descriptions.get(item, "")
            lines = [f"Item: {item}", f"Description: {description or '-'}",
                     f"Routes: {', '.join(routings) or '-'}", f"Made from: {origin}",
                     "Dimensions, tolerances and material: placeholder - no real drawing exists for this demo."]
            document = self.placeholder(f"DRG-{item}", "drawing", f"Drawing {item}", lines, [("item", item, None)])
            current = registry.latest_approved(list(document.versions.all()))
            drawings[item] = (document, current)
        return drawings

    def seed_work_instructions(self, drawings):
        cols = self.need("sim_routing_operations", "routing_id", "op_no")
        pick = ["routing_id", "op_no"] + [c for c in ("description", "work_centre_code", "work_instruction_doc")
                                          if c in cols]
        rows = self.rows(f"SELECT {', '.join(pick)} FROM sim_routing_operations ORDER BY routing_id, op_no")
        for row in rows:
            routing, op_no = str(row["routing_id"]), int(row["op_no"])
            doc_no = str(row.get("work_instruction_doc") or "").strip()
            if not registry.KEY_PATTERN.match(doc_no):
                doc_no = f"WI-{routing.removeprefix('RT-')}-{op_no:03d}"
            what = str(row.get("description") or "").strip()
            lines = [f"Route: {routing}", f"Operation: {op_no} {what or ''}".rstrip(),
                     f"Work centre: {row.get('work_centre_code') or '-'}",
                     "Steps, tools and checks: placeholder - written for the demo, not a real instruction."]
            self.placeholder(doc_no, "work_instruction", f"Work instruction {routing} op {op_no}"
                             + (f" - {what}" if what else ""), lines, [("route_operation", routing, op_no)])

    def seed_certificates(self, drawings):
        cols = self.need("sim_material_lots", "lot_no", "item_code")
        pick = ["lot_no", "item_code"] + [c for c in ("supplier_id", "received_date", "received_qty", "lot_kind",
                                                      "certificate_doc") if c in cols]
        rows = self.rows(f"SELECT {', '.join(pick)} FROM sim_material_lots ORDER BY lot_no")
        made = 0
        for row in rows:
            lot = str(row["lot_no"])
            if "certificate_doc" in cols:
                doc_no = str(row.get("certificate_doc") or "").strip()
                if not doc_no:
                    continue          # no certificate for this lot (e.g. a lot made in the plant)
            elif str(row.get("lot_kind") or "").lower() == "production receipt":
                continue
            else:
                doc_no = f"MTC-{lot}"
            if not registry.KEY_PATTERN.match(doc_no):
                doc_no = f"MTC-{lot}"[:60]
            item = str(row["item_code"])
            lines = [f"Material lot: {lot}", f"Item: {item} {self.descriptions.get(item, '')}".rstrip(),
                     f"Supplier: {row.get('supplier_id') or '-'}", f"Received: {row.get('received_date') or '-'}"
                     f"  qty {row.get('received_qty') if row.get('received_qty') is not None else '-'}",
                     "Chemical composition and mechanical properties: placeholder values only."]
            self.placeholder(doc_no, "material_certificate", f"Material certificate {lot}", lines,
                             [("material_lot", lot, None)])
            made += 1
        if rows and not made:
            self.skipped.append("material certificates: no lot of sim_material_lots has a certificate number")

    def drop_outdated(self, kind, wanted, doc_type):
        """Remove this command's own links of a kind, from its documents of one type, whose (document, target) is no
        longer wanted (the order or lot now belongs to another item, the pump is no longer released ...)."""
        old = [(pk, doc, key) for pk, doc, key in DocumentLink.objects.filter(
            target_kind=kind, note=SOURCE, document__doc_type=doc_type).values_list("pk", "document_id", "target_key")
            if (doc, key) not in wanted]
        if old:
            DocumentLink.objects.filter(pk__in=[pk for pk, _, _ in old]).delete()
            for _, doc, key in old:
                self.existing_links.discard((doc, kind, key, None))
            self.links_removed[kind] += len(old)
        return len(old)

    def link_pinned(self, drawings, rows, key_col, kind):
        self.drop_outdated(kind, {(drawings[row["item_code"]][0].pk, str(row[key_col])) for row in rows
                                  if row["item_code"] in drawings and drawings[row["item_code"]][1] is not None},
                           "drawing")
        missing = set()
        for row in rows:
            found = drawings.get(row["item_code"])
            if not found or found[1] is None:
                missing.add(row["item_code"])
                continue
            document, version = found
            self.link(document, kind, str(row[key_col]), None, version)
        if missing:
            self.skipped.append(f"{kind}: no drawing for {len(missing)} item(s): {', '.join(sorted(missing)[:10])}")

    def link_orders(self, drawings):
        self.need("sim_production_orders", "order_no", "item_code")
        rows = self.rows("SELECT order_no, item_code FROM sim_production_orders ORDER BY order_no")
        self.link_pinned(drawings, rows, "order_no", "production_order")

    def link_finished_lots(self, drawings):
        self.need("sim_production_receipts", "finished_lot_no", "item_code")
        rows = self.rows("SELECT finished_lot_no, item_code FROM sim_production_receipts ORDER BY finished_lot_no")
        self.link_pinned(drawings, rows, "finished_lot_no", "finished_lot")

    # ---------- 15-Dec: specifications, test procedures, calibration certificates ----------

    def plans(self):
        if not hasattr(self, "_plans"):
            self.need("sim_inspection_plans", "plan_id", "item_code", "routing_id", "op_no", "characteristic", "unit",
                      "lower_limit", "upper_limit", "effective_from", "spec_doc", "test_procedure_doc")
            self._plans = self.rows("SELECT plan_id, item_code, routing_id, op_no, characteristic, unit, lower_limit, "
                                    "upper_limit, effective_from, spec_doc, test_procedure_doc FROM "
                                    "sim_inspection_plans ORDER BY plan_id")
        return self._plans

    def seed_specifications(self, drawings):
        groups = defaultdict(list)
        for plan in self.plans():
            doc_no = str(plan.get("spec_doc") or "").strip()
            if registry.KEY_PATTERN.match(doc_no):
                groups[doc_no].append(plan)
        for doc_no, plans in sorted(groups.items()):
            first = plans[0]
            item, op_no = str(first["item_code"]), int(first["op_no"])
            lines = [f"Item: {item} {self.descriptions.get(item, '')}".rstrip(), f"Route: {first['routing_id']} op {op_no}",
                     *(f"{p['plan_id']}: {p['characteristic']} {_value(p['lower_limit'])} - {_value(p['upper_limit'])} "
                       f"{p['unit'] or ''}".rstrip() for p in plans[:20]), UNVERIFIED]
            starts = [d for d in (_date(p.get("effective_from")) for p in plans) if d]
            self.placeholder(doc_no, "specification", f"Inspection specification {item} op {op_no}", lines,
                             [("inspection_plan", str(p["plan_id"]), None) for p in plans] + [("item", item, None)],
                             min(starts) if starts else None)

    def seed_test_procedures(self, drawings):
        groups = defaultdict(list)
        for plan in self.plans():
            doc_no = str(plan.get("test_procedure_doc") or "").strip()
            if registry.KEY_PATTERN.match(doc_no):
                groups[doc_no].append(plan)
        for doc_no, plans in sorted(groups.items()):
            first = plans[0]
            routing, op_no = str(first["routing_id"]), int(first["op_no"])
            lines = [f"Route: {routing} op {op_no}", f"Item: {first['item_code']}",
                     "Characteristics tested: " + ", ".join(sorted({str(p["characteristic"]) for p in plans}))[:80],
                     "Test set-up, steps and acceptance: placeholder - written for the demo, not a real procedure.",
                     UNVERIFIED]
            starts = [d for d in (_date(p.get("effective_from")) for p in plans) if d]
            self.placeholder(doc_no, "test_procedure", f"Test procedure {routing} op {op_no}", lines,
                             [("route_operation", routing, op_no)], min(starts) if starts else None)

    def seed_calibration_certificates(self, drawings):
        self.need("sim_instrument_calibrations", "calibration_id", "instrument_id", "calibrated_on", "valid_until",
                  "certificate_doc")
        names = {}
        if "sim_instruments" in self.tables:
            names = {r["instrument_id"]: r.get("instrument_name") or "" for r in
                     self.rows("SELECT instrument_id, instrument_name FROM sim_instruments")}
        rows = self.rows("SELECT calibration_id, instrument_id, calibrated_on, valid_until, result, certificate_doc "
                         "FROM sim_instrument_calibrations ORDER BY instrument_id, calibrated_on")
        for row in rows:
            doc_no = str(row.get("certificate_doc") or "").strip()
            if not registry.KEY_PATTERN.match(doc_no):
                continue
            instrument = str(row["instrument_id"])
            lines = [f"Instrument: {instrument} {names.get(instrument, '')}".rstrip(),
                     f"Calibration: {row['calibration_id']}", f"Calibrated on: {_value(_date(row['calibrated_on']))}",
                     f"Valid until: {_value(_date(row['valid_until']))}", f"Result: {_value(row.get('result'))}",
                     "Reference standards and measured deviations: placeholder values only."]
            self.placeholder(doc_no, "calibration_certificate", f"Calibration certificate {instrument}", lines,
                             [("instrument", instrument, None)], _date(row["calibrated_on"]))

    # ---------- 15-Dec: test reports, supplier approvals, travelers ----------

    def seed_test_reports(self, drawings):
        self.need("sim_serials", "serial_no", "order_no", "item_code", "status", "test_report_doc")
        if self.test_reports == "all":
            where, joined, params = "WHERE status = %s", "WHERE s.status = %s", ("Released",)
        else:
            where, joined = "WHERE item_code = %s AND status = %s", "WHERE s.item_code = %s AND s.status = %s"
            params = (TEST_REPORT_PRODUCT, "Released")
        rows = self.rows("SELECT serial_no, order_no, item_code, test_report_doc, released_at, run_test_result, "
                         f"insulation_result, final_inspection_result FROM sim_serials {where} ORDER BY serial_no",
                         params)
        values = defaultdict(list)
        try:
            self.need("sim_inspection_results", "serial_no", "plan_id", "measured_value", "result", "attempt")
            for r in self.rows("SELECT r.serial_no AS serial_no, p.characteristic AS characteristic, p.unit AS unit, "
                               "r.measured_value AS measured_value, r.result AS result, r.attempt AS attempt "
                               "FROM sim_inspection_results r JOIN sim_serials s ON s.serial_no = r.serial_no "
                               f"JOIN sim_inspection_plans p ON p.plan_id = r.plan_id {joined} "
                               "ORDER BY r.serial_no, r.plan_id, r.attempt", params):
                values[r["serial_no"]].append(r)
        except Missing as exc:
            self.skipped.append(f"test report values: {exc}")
        wanted = set()
        for row in rows:
            serial, doc_no = str(row["serial_no"]), str(row.get("test_report_doc") or "").strip()
            if not registry.KEY_PATTERN.match(doc_no):
                continue
            last = {}
            for r in values.get(serial, []):
                last[r["characteristic"]] = r           # the last attempt of each characteristic
            lines = [f"Pump serial: {serial}", f"Order: {row['order_no']}  Item: {row['item_code']}",
                     f"Run test: {_value(row.get('run_test_result'))}  Insulation: "
                     f"{_value(row.get('insulation_result'))}  Final inspection: "
                     f"{_value(row.get('final_inspection_result'))}",
                     *(f"{c}: {_value(float(r['measured_value']) if r['measured_value'] is not None else None)} "
                       f"{r['unit'] or ''} - {r['result']}" for c, r in sorted(last.items())), UNVERIFIED]
            document = self.placeholder(doc_no, "test_report", f"Test report {serial}", lines,
                                        [("serial", serial, None)], _date(row.get("released_at")))
            wanted.add((document.pk, serial))
        self.drop_outdated("serial", wanted, "test_report")

    def seed_supplier_approvals(self, drawings):
        self.need("sim_supplier_parts", "supplier_id", "item_code", "approval_status")
        rows = self.rows("SELECT * FROM sim_supplier_parts ORDER BY supplier_id, item_code")
        for row in rows:
            if str(row.get("approval_status") or "") != "Approved":
                continue
            supplier, item = str(row["supplier_id"]), str(row["item_code"])
            doc_no = f"SPA-{supplier}-{item}"
            if not registry.KEY_PATTERN.match(doc_no) or not registry.KEY_PATTERN.match(f"{supplier}:{item}"):
                continue
            lines = [f"Supplier: {supplier} (fictional)", f"Item: {item} {self.descriptions.get(item, '')}".rstrip(),
                     f"Supplier part number: {_value(row.get('supplier_part_no'))}",
                     f"Supply policy: {_value(row.get('supply_policy'))}",
                     f"Approved on: {_value(_date(row.get('approved_at')))}  Lead time: "
                     f"{_value(row.get('lead_time_days'))} days",
                     "Audit, samples and capability: placeholder - no real supplier was approved."]
            self.placeholder(doc_no, "supplier_approval", f"Supplier approval {supplier} {item}", lines,
                             [("supplier_part", f"{supplier}:{item}", None), ("supplier", supplier, None),
                              ("item", item, None)], _date(row.get("approved_at")))

    def seed_travelers(self, drawings):
        self.need("sim_production_orders", "order_no", "item_code", "order_level", "released_at", "planned_qty",
                  "routing_id")
        rows = self.rows("SELECT order_no, item_code, order_level, released_at, planned_qty, routing_id, bom_id "
                         "FROM sim_production_orders WHERE item_code = %s AND order_level = %s ORDER BY order_no",
                         (TEST_REPORT_PRODUCT, "Finished product"))
        wanted = set()
        for row in rows:
            order_no = str(row["order_no"])
            lines = [f"Production order: {order_no}", f"Item: {row['item_code']} "
                     f"{self.descriptions.get(row['item_code'], '')}".rstrip(),
                     f"Planned quantity: {_value(row.get('planned_qty'))}", f"Route: {_value(row.get('routing_id'))}",
                     f"BOM revision: {_value(row.get('bom_id'))}", f"Released: {_value(_date(row.get('released_at')))}",
                     "Operation sign-offs: placeholder - the operations are in the simulated operation logs."]
            document = self.placeholder(f"TRV-{order_no}", "traveler", f"Traveler {order_no}", lines,
                                        [("production_order", order_no, None)], _date(row.get("released_at")))
            wanted.add((document.pk, order_no))
        self.drop_outdated("production_order", wanted, "traveler")

    # ---------- the summary ----------

    def report(self):
        stored, parts = self.step_parts
        self.stdout.write(f"Cost Estimator parts: {parts}; STEP files in the registry (copied in, now or before): {stored}.")
        made = ", ".join(f"{registry.TYPES[k]}: {v}" for k, v in sorted(self.docs_made.items())) or "none"
        self.stdout.write(f"New documents: {made}.")
        versions = sum(self.versions_made.values())
        self.stdout.write(f"New stored files (versions): {versions}.")
        links = ", ".join(f"{registry.KINDS[k]}: {v}" for k, v in sorted(self.links_made.items())) or "none"
        self.stdout.write(f"New links: {links}.")
        if self.links_removed:
            self.stdout.write("Outdated links removed (records generated again): " + ", ".join(
                f"{registry.KINDS[k]}: {v}" for k, v in sorted(self.links_removed.items())) + ".")
        if self.owners_set:
            self.stdout.write(f"Owner role filled in on {self.owners_set} earlier document(s).")
        totals = Counter(Document.objects.values_list("doc_type", flat=True))
        self.stdout.write("Registry now: " + (", ".join(f"{registry.TYPES[k]}: {v}" for k, v in sorted(totals.items()))
                                              or "empty") + f"; links: {DocumentLink.objects.count()}.")
        for line in self.skipped:
            self.stdout.write(f"Skipped: {line}")
        self.stdout.write(f"Every placeholder is a SYNTHETIC demo document; done at {timezone.localtime():%d-%b-%Y %H:%M}.")
