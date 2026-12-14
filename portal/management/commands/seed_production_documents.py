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
   The sim_ tables are read from ss_gold (read-only user, warehouse.run_select_params). A table that is not there is
   skipped and named in the summary.

python manage.py seed_production_documents                    all of the above
python manage.py seed_production_documents --no-warehouse     only the STEP files (no ss_gold read)

Safe to run again: a document is found by its number, a link by (document, version, target), so nothing is doubled
and no stored file is touched again. When the production records were generated again (e.g. 14-Dec: from the 2 pilot
pumps to every trochoid pump, which numbers the orders anew), a link this command made earlier from an order or a
finished lot to a drawing that is no longer its item's drawing is removed; links made by a person are never touched.
"""
from collections import Counter

from django.core.management.base import BaseCommand
from django.utils import timezone

from portal import registry
from portal.models import CadPart, Document, DocumentLink

PILOT_FAMILY = "TP"
SOURCE = "seed_production_documents"
MAX_ROWS = 50000
STEP_SOURCE = "Copied from the Cost Estimator"


class Missing(Exception):
    """A sim_ table (or a column it needs) is not in ss_gold."""


class Command(BaseCommand):
    help = "Register the Cost Estimator's STEP files and the synthetic placeholder documents (re-run safe)."

    def add_arguments(self, parser):
        parser.add_argument("--no-warehouse", action="store_true",
                            help="do not read ss_gold: only the Cost Estimator's STEP files")

    def handle(self, *args, **options):
        self.docs_made, self.versions_made, self.links_made = Counter(), Counter(), Counter()
        self.links_removed = Counter()
        self.skipped = []
        # a document already linked to a target (pinned or not) is not linked to it again
        self.existing_links = set(DocumentLink.objects.values_list("document_id", "target_kind", "target_key", "op_no"))
        self.seed_step_files()
        if options["no_warehouse"]:
            self.skipped.append("everything from ss_gold (--no-warehouse)")
        else:
            self.seed_from_warehouse()
        self.report()

    # ---------- helpers ----------

    def document(self, doc_no, doc_type, title, synthetic, source):
        document = Document.objects.filter(doc_no=doc_no).first()
        if document is None:
            document = Document.objects.create(doc_no=doc_no, doc_type=doc_type, title=title[:200],
                                               synthetic=synthetic, source=source[:200])
            self.docs_made[doc_type] += 1
        return document

    def first_version(self, document, name, data, approve, note):
        """Version 1 when the document has none yet (an existing document keeps its versions as they are)."""
        version = document.versions.order_by("-version_no").first()
        if version is None:
            version = registry.add_version(document, name, [data], None, note)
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

    def placeholder(self, doc_no, doc_type, title, lines, links):
        document = self.document(doc_no, doc_type, title, True, f"{SOURCE}: synthetic placeholder")
        pdf = registry.placeholder_pdf(f"{doc_no} - {title}"[:80], [f"Document type: {registry.TYPES[doc_type]}",
                                                                   *lines])
        self.first_version(document, f"{doc_no}.pdf", pdf, approve=True,
                           note="Synthetic placeholder, approved by the seed command")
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
            self.skipped.append(f"more than {MAX_ROWS} rows in one read - only the first {MAX_ROWS} were used")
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
            except (warehouse.WarehouseUnavailable, warehouse.QueryError):
                self.skipped.append("item descriptions (sim_items could not be read)")
        drawings = self.seed_drawings()
        for step in (self.seed_work_instructions, self.seed_certificates, self.link_orders, self.link_finished_lots):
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

    def drop_outdated(self, kind, wanted):
        """Remove this command's own links of a kind whose (document, target) is no longer wanted (the order or lot
        now belongs to another item). Returns how many were removed."""
        old = [(pk, doc, key) for pk, doc, key in DocumentLink.objects.filter(target_kind=kind, note=SOURCE)
               .values_list("pk", "document_id", "target_key") if (doc, key) not in wanted]
        if old:
            DocumentLink.objects.filter(pk__in=[pk for pk, _, _ in old]).delete()
            for _, doc, key in old:
                self.existing_links.discard((doc, kind, key, None))
            self.links_removed[kind] += len(old)
        return len(old)

    def link_pinned(self, drawings, rows, key_col, kind):
        self.drop_outdated(kind, {(drawings[row["item_code"]][0].pk, str(row[key_col])) for row in rows
                                  if row["item_code"] in drawings and drawings[row["item_code"]][1] is not None})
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
        totals = Counter(Document.objects.values_list("doc_type", flat=True))
        self.stdout.write("Registry now: " + (", ".join(f"{registry.TYPES[k]}: {v}" for k, v in sorted(totals.items()))
                                              or "empty") + f"; links: {DocumentLink.objects.count()}.")
        for line in self.skipped:
            self.stdout.write(f"Skipped: {line}")
        self.stdout.write(f"Every placeholder is a SYNTHETIC demo document; done at {timezone.localtime():%d-%b-%Y %H:%M}.")
