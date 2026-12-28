"""14-Dec: the production document registry (registry.py, seed_production_documents): safe file names and content
checks, the hand-made placeholder PDF and the seed command (STEP files of the Cost Estimator copied in, placeholders
from a FAKE ss_gold - never the real one - with missing sim_ tables skipped, re-run safe); 15-Dec: the new document
types and link kinds with their migration, the effective date, and the seed's specifications, test procedures,
calibration certificates, test reports, supplier approvals and travelers. 18-Dec: the registry's page and its
/api/registry views were removed, so their tests are gone.
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_registry.py -q -p no:cacheprovider
"""
import hashlib
import io

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.utils import timezone
from pypdf import PdfReader

from portal import registry
from portal.cost import app_data_dir
from portal.models import CadPart, Document, DocumentLink, DocumentVersion
from portal.rag import warehouse

PDF = registry.placeholder_pdf("Test drawing", ["line one"])
PDF_2 = registry.placeholder_pdf("Test drawing", ["line two"])
STEP = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


@pytest.fixture(autouse=True)
def data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATA_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def no_real_warehouse(monkeypatch):
    def refused(*args, **kwargs):
        raise warehouse.WarehouseUnavailable("no MySQL in the tests")
    monkeypatch.setattr(warehouse, "run_select_params", refused)


def _stored(version):
    """The file of a version in the data folder (the database keeps the path relative to it)."""
    return app_data_dir() / version.file_path


# ---------- registry.py ----------

@pytest.mark.parametrize("name", ["../a.pdf", "..\\a.pdf", "dir/a.pdf", "C:a.pdf", "a\x00.pdf", "a\n.pdf", "x..pdf"])
def test_path_tricks_are_refused(name):
    with pytest.raises(registry.Rejected):
        registry.safe_name(name)


@pytest.mark.parametrize("name", ["a.exe", "a.html", "a.svg", "noextension", "", "   "])
def test_other_file_types_are_refused(name):
    with pytest.raises(registry.Rejected):
        registry.safe_name(name)


def test_names_are_made_plain():
    assert registry.safe_name("my drawing (1).PDF") == "my_drawing_1.pdf"
    assert registry.safe_name("CON.txt") == "_CON.txt"
    assert registry.safe_name("__ .pdf") == "file.pdf"
    assert registry.safe_name("Part_A-01.STP") == "Part_A-01.stp"
    assert len(registry.safe_name("x" * 300 + ".docx")) == 85


def test_content_must_match_the_extension():
    registry.check_content(".pdf", PDF[:100], len(PDF))
    registry.check_content(".step", STEP, len(STEP))
    registry.check_content(".txt", "Grüße\n".encode(), 8)
    for ext, head in ((".pdf", b"MZ\x90\x00"), (".png", PDF[:20]), (".docx", PDF[:20]), (".step", b"hello"),
                      (".txt", b"a\x00b"), (".txt", b"\xff\xfe\x00")):
        with pytest.raises(registry.Rejected):
            registry.check_content(ext, head, len(head))
    with pytest.raises(registry.Rejected, match="empty"):
        registry.check_content(".pdf", b"", 0)
    with pytest.raises(registry.Rejected, match="larger"):
        registry.check_content(".pdf", PDF, registry.MAX_BYTES + 1)


def test_the_placeholder_pdf_is_a_valid_one_page_pdf():
    pdf = registry.placeholder_pdf("DRG-FG00849 - Drawing (rev A)", ["Item: FG00849", "Ünicode → ?"])
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) == 1
    text = reader.pages[0].extract_text()
    assert "Synthetic document - demo (SS Manufacturing)" in text
    assert "DRG-FG00849 - Drawing (rev A)" in text and "Item: FG00849" in text
    assert pdf == registry.placeholder_pdf("DRG-FG00849 - Drawing (rev A)", ["Item: FG00849", "Ünicode → ?"])


# ---------- the seed command ----------

def make_part(code, data=STEP, confirmed=False):
    part = CadPart.objects.create(product_code=code, drawing_no=f"SIM-{code}", revision="A",
                                  engineering_confirmed=confirmed)
    if data is not None:
        part.step_file.save(f"{code}_revA.step", ContentFile(data))
    return part


SIM_TABLES = {
    "sim_items": ["item_code", "description"],
    "sim_bom_headers": ["bom_id", "bom_type", "parent_item_code", "family_code"],
    "sim_routings": ["routing_id", "item_code", "revision"],
    "sim_routing_operations": ["routing_id", "op_no", "work_centre_code", "description", "work_instruction_doc"],
    "sim_material_lots": ["lot_no", "item_code", "supplier_id", "received_date", "received_qty", "lot_kind",
                          "certificate_doc"],
    "sim_production_orders": ["order_no", "item_code"],
    "sim_production_receipts": ["finished_lot_no", "order_no", "item_code"],
}


class FakeGold:
    """A fake ss_gold for the seed command: only the given sim_ tables exist."""

    def __init__(self, tables):
        self.tables = tables

    def __call__(self, sql, params=(), max_rows=500):
        def reply(columns, rows):
            return {"columns": columns, "rows": [list(r) for r in rows], "truncated": False}
        if "information_schema.tables" in sql:
            return reply(["name"], [(t,) for t in self.tables])
        if "information_schema.columns" in sql:
            return reply(["t", "c"], [(t, c) for t in self.tables for c in SIM_TABLES[t]])
        if "FROM sim_items" in sql:
            return reply(["item_code", "description"], [("FG00849", "Trochoid pump PR-123-2C"),
                                                        ("MC-TPRT-RM0008", "Finished trochoid rotor set")])
        if "FROM sim_bom_headers" in sql:
            assert params == ("TP",)
            return reply(["parent_item_code"], [("FG00849",), ("SA-TPH-123L",)])
        if "FROM sim_routings" in sql:
            return reply(["routing_id", "item_code"], [("RT-FG00849-A", "FG00849"),
                                                       ("RT-MC-TPRT-RM0008-A", "MC-TPRT-RM0008")])
        if "FROM sim_routing_operations" in sql:
            return reply(["routing_id", "op_no", "description", "work_centre_code", "work_instruction_doc"], [
                ("RT-FG00849-A", 10, "Mount pump head and motor", "ASSY-FIN", "WI-FG00849-A-010"),
                ("RT-FG00849-A", 20, "Run test", "TEST-RUN", None),
                ("RT-MC-TPRT-RM0008-A", 20, "CNC turning", "CNC-MC01", "WI-MC-TPRT-RM0008-A-020")])
        if "FROM sim_material_lots" in sql:
            return reply(["lot_no", "item_code", "supplier_id", "received_date", "received_qty", "lot_kind",
                          "certificate_doc"], [
                ("LOT-RM0008-001", "RM0008", "S01", "2024-04-02", 100, "Supplier delivery", "MTC-LOT-RM0008-001"),
                ("LOT-RM0008-002", "RM0008", "S01", "2024-05-02", 80, "Supplier delivery", "MTC-LOT-RM0008-002"),
                ("FL-TP-0001-RT", "MC-TPRT-RM0008", None, "2024-04-05", 10, "Production receipt", None)])
        if "FROM sim_production_orders" in sql:
            return reply(["order_no", "item_code"], [("PO-TP-0001", "FG00849"), ("PO-TP-0001-RT", "MC-TPRT-RM0008"),
                                                     ("PO-TP-0001-SA", "SA-TPH-123L")])
        if "FROM sim_production_receipts" in sql:
            return reply(["finished_lot_no", "item_code"], [("FL-TP-0001", "FG00849"),
                                                            ("FL-TP-0001-RT", "MC-TPRT-RM0008")])
        raise AssertionError(f"unexpected SQL: {sql}")


def run_seed(*args):
    out = io.StringIO()
    call_command("seed_production_documents", *args, stdout=out)
    return out.getvalue()


def counts():
    return (sorted(Document.objects.values_list("doc_no", flat=True)), DocumentVersion.objects.count(),
            sorted(DocumentLink.objects.values_list("target_kind", "target_key", "op_no")))


def test_seed_with_ss_gold_down_registers_only_the_step_files(db, data_folder):
    make_part("RM0001", confirmed=True)
    make_part("RM0002")
    make_part("RM0003", data=None)
    text = run_seed()
    assert "STEP files in the registry (copied in, now or before): 2" in text and "could not be read" in text
    assert "RM0003 rev A has no STEP file" in text
    step1 = Document.objects.get(doc_no="STEP-RM0001-A")
    assert step1.doc_type == "step" and step1.status == "approved" and step1.synthetic is True
    assert Document.objects.get(doc_no="STEP-RM0002-A").status == "draft"      # engineering has not confirmed it
    version = step1.versions.get()
    copied = _stored(version)
    assert copied.read_bytes() == STEP and (data_folder / "cad_files" / "steps" / "RM0001_revA.step").exists()
    assert version.file_name == "RM0001_revA.step" and version.sha256 == hashlib.sha256(STEP).hexdigest()
    assert counts()[2] == [("item", "RM0001", None), ("item", "RM0002", None)]
    before = counts()
    run_seed()
    assert counts() == before


def test_seed_without_the_production_tables_makes_drawings_from_the_bom(db, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeGold(["sim_items", "sim_bom_headers"]))
    text = run_seed()
    docs, versions, links = counts()
    assert docs == ["DRG-FG00849", "DRG-SA-TPH-123L"] and versions == 2
    assert links == [("item", "FG00849", None), ("item", "SA-TPH-123L", None)]
    for table in ("sim_routings", "sim_routing_operations", "sim_material_lots", "sim_production_orders",
                  "sim_production_receipts"):
        assert f"Skipped: {table} is not in ss_gold yet" in text, table
    pdf = _stored(DocumentVersion.objects.get(document__doc_no="DRG-FG00849")).read_bytes()
    text = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert "Synthetic document - demo (SS Manufacturing)" in text and "Trochoid pump PR-123-2C" in text


def test_seed_with_all_tables_links_everything_once(db, monkeypatch):
    make_part("RM0008")
    monkeypatch.setattr(warehouse, "run_select_params", FakeGold(list(SIM_TABLES)))
    text = run_seed()
    docs, versions, links = counts()
    assert docs == ["DRG-FG00849", "DRG-MC-TPRT-RM0008", "MTC-LOT-RM0008-001", "MTC-LOT-RM0008-002",
                    "STEP-RM0008-A", "WI-FG00849-A-010", "WI-FG00849-A-020", "WI-MC-TPRT-RM0008-A-020"]
    assert versions == 8
    assert links == sorted([
        ("item", "RM0008", None), ("item", "FG00849", None), ("item", "MC-TPRT-RM0008", None),
        ("route_operation", "RT-FG00849-A", 10), ("route_operation", "RT-FG00849-A", 20),
        ("route_operation", "RT-MC-TPRT-RM0008-A", 20),
        ("material_lot", "LOT-RM0008-001", None), ("material_lot", "LOT-RM0008-002", None),
        ("production_order", "PO-TP-0001", None), ("production_order", "PO-TP-0001-RT", None),
        ("finished_lot", "FL-TP-0001", None), ("finished_lot", "FL-TP-0001-RT", None)])
    assert "production_order: no drawing for 1 item(s): SA-TPH-123L" in text
    pinned = DocumentLink.objects.filter(target_kind__in=("production_order", "finished_lot"))
    assert all(link.version_id and link.version.version_no == 1 for link in pinned)
    placeholders = Document.objects.exclude(doc_type="step")
    assert all(d.synthetic and d.status == "approved" for d in placeholders)
    wi = Document.objects.get(doc_no="WI-MC-TPRT-RM0008-A-020")
    assert wi.doc_type == "work_instruction" and "CNC turning" in wi.title
    before = counts()
    second = run_seed()
    assert counts() == before and "New documents: none." in second and "New links: none." in second


class RenumberedGold(FakeGold):
    """The records generated again (14-Dec: every trochoid pump): PO-TP-0001 / FL-TP-0001 now belong to another item."""

    def __call__(self, sql, params=(), max_rows=500):
        if "FROM sim_production_orders" in sql:
            return {"columns": ["order_no", "item_code"], "truncated": False,
                    "rows": [["PO-TP-0001", "MC-TPRT-RM0008"], ["PO-TP-0002", "FG00849"]]}
        if "FROM sim_production_receipts" in sql:
            return {"columns": ["finished_lot_no", "item_code"], "truncated": False,
                    "rows": [["FL-TP-0001", "MC-TPRT-RM0008"], ["FL-TP-0002", "FG00849"]]}
        return super().__call__(sql, params, max_rows)


def test_seed_again_after_new_records_moves_its_own_outdated_links_only(db, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", FakeGold(list(SIM_TABLES)))
    run_seed()
    pump = Document.objects.get(doc_no="DRG-FG00849")
    rotor = Document.objects.get(doc_no="DRG-MC-TPRT-RM0008")
    registry.add_link(pump, "production_order", "PO-TP-0001-SA", note="linked by a person")      # not the seed's
    monkeypatch.setattr(warehouse, "run_select_params", RenumberedGold(list(SIM_TABLES)))
    text = run_seed()
    order_links = {(l.document_id, l.target_key) for l in DocumentLink.objects.filter(target_kind="production_order")}
    assert order_links == {(rotor.pk, "PO-TP-0001"), (pump.pk, "PO-TP-0002"), (pump.pk, "PO-TP-0001-SA")}
    lot_links = {(l.document_id, l.target_key) for l in DocumentLink.objects.filter(target_kind="finished_lot")}
    assert lot_links == {(rotor.pk, "FL-TP-0001"), (pump.pk, "FL-TP-0002")}
    assert "Outdated links removed (records generated again): Finished lot: 2, Production order: 2." in text
    before = counts()
    again = run_seed()
    assert counts() == before and "Outdated links removed" not in again and "New links: none." in again


class CountingGold(FakeGold):
    """62,000 orders (28-Dec: more than the old limit of 50,000 rows per read); cuts the reply at max_rows as MySQL's
    reader does. Only the last order has a drawing."""

    total = 62000

    def __call__(self, sql, params=(), max_rows=500):
        if "FROM sim_production_orders" in sql:
            rows = [[f"PO-TP-{n:05d}", "NO-DRAWING"] for n in range(1, self.total)] + [["PO-TP-99999", "FG00849"]]
            return {"columns": ["order_no", "item_code"], "rows": rows[:max_rows], "truncated": len(rows) > max_rows}
        return super().__call__(sql, params, max_rows)


def test_seed_reads_every_order_and_never_removes_links_after_a_cut_read(db, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", CountingGold(list(SIM_TABLES)))
    run_seed()
    last = DocumentLink.objects.filter(target_kind="production_order", target_key="PO-TP-99999")
    assert last.count() == 1
    monkeypatch.setattr("portal.management.commands.seed_production_documents.MAX_ROWS", 1000)
    text = run_seed()
    assert last.count() == 1 and "Outdated links removed" not in text
    assert "Skipped: a read of more than 1000 rows - nothing was made or removed from it" in text


# ---------- 15-Dec: more document types and link kinds, owner role, effective date, the seed's new documents ----------

NEW_TYPES = ("requirement", "supplier_approval", "traveler", "nonconformance_report", "test_report", "release_record",
             "packing_record", "test_procedure", "calibration_certificate", "purchase_order")
NEW_KINDS = ("serial", "supplier", "supplier_part", "purchase_order", "outside_process_order", "goods_receipt",
             "nonconformance", "inspection_plan", "instrument")


def test_every_model_change_has_its_migration(db):
    out = io.StringIO()
    call_command("makemigrations", "portal", check=True, dry_run=True, stdout=out)     # SystemExit when one is missing
    assert set(NEW_TYPES) <= set(registry.TYPES) and set(NEW_KINDS) <= set(registry.KINDS)


def test_the_migration_makes_approved_versions_effective_from_their_approval_day(db, staff):
    from importlib import import_module

    from django.apps import apps
    document = Document.objects.create(doc_no="DRG-OLD", doc_type="drawing", title="Old")
    version = registry.add_version(document, "old.pdf", [PDF])
    registry.approve(version)
    DocumentVersion.objects.filter(pk=version.pk).update(effective_from=None)
    import_module("portal.migrations.0025_registry_release_documents").approved_versions_are_effective(apps, None)
    version.refresh_from_db()
    assert version.effective_from == timezone.localtime(version.approved_at).date()


THREAD_TABLES = {
    **SIM_TABLES,
    "sim_production_orders": ["order_no", "item_code", "order_level", "released_at", "planned_qty", "routing_id",
                              "bom_id"],
    "sim_inspection_plans": ["plan_id", "item_code", "routing_id", "op_no", "characteristic", "unit", "lower_limit",
                             "upper_limit", "effective_from", "spec_doc", "test_procedure_doc"],
    "sim_instruments": ["instrument_id", "instrument_name"],
    "sim_instrument_calibrations": ["calibration_id", "instrument_id", "calibrated_on", "valid_until", "result",
                                    "certificate_doc"],
    "sim_serials": ["serial_no", "order_no", "item_code", "status", "test_report_doc", "released_at",
                    "run_test_result", "insulation_result", "final_inspection_result"],
    "sim_inspection_results": ["serial_no", "plan_id", "measured_value", "result", "attempt"],
    "sim_supplier_parts": ["supplier_id", "item_code", "supplier_part_no", "supply_policy", "approval_status",
                           "approved_at", "lead_time_days"],
}


class ThreadGold(FakeGold):
    """FakeGold with the 15-Dec tables: plans, calibrations, released pumps of FG00849, supplier parts, travelers."""

    released = ("SN-TP-0001-001", "SN-TP-0001-002")
    travelers = ("PO-TP-0001",)

    def __call__(self, sql, params=(), max_rows=500):
        def reply(columns, rows):
            return {"columns": columns, "rows": [list(r) for r in rows], "truncated": False}
        if "information_schema.columns" in sql:
            return reply(["t", "c"], [(t, c) for t in self.tables for c in THREAD_TABLES[t]])
        if "FROM sim_inspection_results" in sql:
            assert params == ("FG00849", "Released")
            return reply(["serial_no", "characteristic", "unit", "measured_value", "result", "attempt"], [
                (s, "Flow at rated speed", "L/min", 119.0 + n, "Pass", 1) for n, s in enumerate(self.released)])
        if "FROM sim_inspection_plans" in sql:
            return reply(THREAD_TABLES["sim_inspection_plans"], [
                ("IP-FG00849-020-1", "FG00849", "RT-FG00849-A", 20, "Flow at rated speed", "L/min", 114, 132,
                 "2024-04-01", "SPEC-FG00849-020", "TPR-FG00849-020"),
                ("IP-FG00849-020-5", "FG00849", "RT-FG00849-A", 20, "Insulation resistance", "MOhm", 1, 1000,
                 "2024-06-01", "SPEC-FG00849-020", "TPR-FG00849-020"),
                ("IP-MC-TPRT-RM0008-020-1", "MC-TPRT-RM0008", "RT-MC-TPRT-RM0008-A", 20, "Rotor bore", "mm", 20, 20.02,
                 "2024-04-01", "SPEC-MC-TPRT-RM0008-020", None)])
        if "FROM sim_instrument_calibrations" in sql:
            return reply(THREAD_TABLES["sim_instrument_calibrations"], [
                ("CAL-FLOW-01-01", "FLOW-01", "2024-01-05", "2025-01-04", "Pass", "CC-FLOW-01-01")])
        if "FROM sim_instruments" in sql:
            return reply(["instrument_id", "instrument_name"], [("FLOW-01", "Flow meter")])
        if "FROM sim_serials" in sql:
            assert params == ("FG00849", "Released")
            return reply(THREAD_TABLES["sim_serials"], [
                (s, "PO-TP-0001", "FG00849", "Released", f"TR-{s}", "2024-05-10 18:00:00", "Pass", "Pass", "Pass")
                for s in self.released])
        if "FROM sim_supplier_parts" in sql:
            return reply(THREAD_TABLES["sim_supplier_parts"], [
                ("SUP01", "RM0008", "SUP01-PN-0001", "Buy", "Approved", "2024-03-01", 21),
                ("SUP02", "RM0009", "SUP02-PN-0001", "Buy", "Proposed", "2024-03-01", 30)])
        if "FROM sim_production_orders" in sql and "order_level" in sql:
            assert params == ("FG00849", "Finished product")
            return reply(["order_no", "item_code", "order_level", "released_at", "planned_qty", "routing_id",
                          "bom_id"], [(o, "FG00849", "Finished product", "2024-05-01 08:00:00", 10, "RT-FG00849-A",
                                       "MBOM-FG00849-A") for o in self.travelers])
        return super().__call__(sql, params, max_rows)


def test_seed_makes_the_15_dec_documents_with_owner_and_effective_date(db, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", ThreadGold(list(THREAD_TABLES)))
    text = run_seed()
    docs, versions, links = counts()
    new = {"SPEC-FG00849-020", "SPEC-MC-TPRT-RM0008-020", "TPR-FG00849-020", "CC-FLOW-01-01", "TR-SN-TP-0001-001",
           "TR-SN-TP-0001-002", "SPA-SUP01-RM0008", "TRV-PO-TP-0001"}
    assert new <= set(docs) and "SPA-SUP02-RM0009" not in docs                       # a proposed part: none
    assert versions == len(docs)
    for kind, key, op_no in [("inspection_plan", "IP-FG00849-020-1", None), ("inspection_plan", "IP-FG00849-020-5", None),
                             ("route_operation", "RT-FG00849-A", 20), ("instrument", "FLOW-01", None),
                             ("serial", "SN-TP-0001-001", None), ("serial", "SN-TP-0001-002", None),
                             ("supplier_part", "SUP01:RM0008", None), ("supplier", "SUP01", None),
                             ("item", "RM0008", None), ("production_order", "PO-TP-0001", None)]:
        assert (kind, key, op_no) in links, (kind, key)
    types = dict(Document.objects.filter(doc_no__in=new).values_list("doc_no", "doc_type"))
    assert types == {"SPEC-FG00849-020": "specification", "SPEC-MC-TPRT-RM0008-020": "specification",
                     "TPR-FG00849-020": "test_procedure", "CC-FLOW-01-01": "calibration_certificate",
                     "TR-SN-TP-0001-001": "test_report", "TR-SN-TP-0001-002": "test_report",
                     "SPA-SUP01-RM0008": "supplier_approval", "TRV-PO-TP-0001": "traveler"}
    # every document: an owner, a revision, a status and an effective date
    for document in Document.objects.exclude(doc_type="step"):
        version = document.versions.get()
        assert document.owner_role and document.status == "approved" and document.synthetic, document.doc_no
        assert version.version_no == 1 and version.status == "approved" and version.effective_from, document.doc_no
    effective = dict(DocumentVersion.objects.filter(document__doc_no__in=new)
                     .values_list("document__doc_no", "effective_from"))
    assert effective["CC-FLOW-01-01"].isoformat() == "2024-01-05"
    assert effective["TR-SN-TP-0001-001"].isoformat() == "2024-05-10"
    assert effective["SPEC-FG00849-020"].isoformat() == "2024-04-01"                  # the earliest plan
    assert effective["SPA-SUP01-RM0008"].isoformat() == "2024-03-01"
    report = _stored(DocumentVersion.objects.get(document__doc_no="TR-SN-TP-0001-002")).read_bytes()
    words = PdfReader(io.BytesIO(report)).pages[0].extract_text()
    assert "Synthetic document - demo (SS Manufacturing)" in words and "Flow at rated speed: 120 L/min - Pass" in words
    spec = _stored(DocumentVersion.objects.get(document__doc_no="SPEC-FG00849-020")).read_bytes()
    assert "not an approved specification" in PdfReader(io.BytesIO(spec)).pages[0].extract_text()
    # the drawing of the order is still pinned; the traveler is a second link of the order
    order_docs = set(DocumentLink.objects.filter(target_kind="production_order", target_key="PO-TP-0001")
                     .values_list("document__doc_no", flat=True))
    assert order_docs == {"DRG-FG00849", "TRV-PO-TP-0001"}
    assert "New documents:" in text and "Test report: 2" in text
    before = counts()
    again = run_seed()
    assert counts() == before and "New documents: none." in again and "New links: none." in again


class RegeneratedThreadGold(ThreadGold):
    """The records generated again: SN-TP-0001-002 is no longer released, the FG00849 order is now PO-TP-0002."""

    released = ("SN-TP-0001-001",)
    travelers = ("PO-TP-0002",)


def test_seed_again_moves_its_own_test_report_and_traveler_links_only(db, monkeypatch):
    monkeypatch.setattr(warehouse, "run_select_params", ThreadGold(list(THREAD_TABLES)))
    run_seed()
    report = Document.objects.get(doc_no="TR-SN-TP-0001-002")
    registry.add_link(report, "serial", "SN-TP-0001-099", note="linked by a person")
    monkeypatch.setattr(warehouse, "run_select_params", RegeneratedThreadGold(list(THREAD_TABLES)))
    text = run_seed()
    serial_links = set(DocumentLink.objects.filter(target_kind="serial").values_list("document__doc_no", "target_key"))
    assert serial_links == {("TR-SN-TP-0001-001", "SN-TP-0001-001"), ("TR-SN-TP-0001-002", "SN-TP-0001-099")}
    travelers = set(DocumentLink.objects.filter(document__doc_type="traveler")
                    .values_list("document__doc_no", "target_key"))
    assert travelers == {("TRV-PO-TP-0002", "PO-TP-0002")}
    # the drawing's pinned order links are untouched (PO-TP-0001 still belongs to FG00849 there)
    assert DocumentLink.objects.filter(document__doc_no="DRG-FG00849", target_key="PO-TP-0001").exists()
    assert "Outdated links removed (records generated again): Production order: 1, Serial number: 1." in text
    assert Document.objects.filter(doc_no="TR-SN-TP-0001-002").exists()               # documents are never deleted
