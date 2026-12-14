"""14-Dec: the production document registry (registry.py, registry_api.py, seed_production_documents): safe file names
and content checks, the hand-made placeholder PDF, the API (who may do what, uploads, versions never overwritten,
approval and superseding, links, filters, downloads with checksum, documents for many targets), and the seed command
(STEP files of the Cost Estimator copied in, placeholders from a FAKE ss_gold - never the real one - with missing sim_
tables skipped, re-run safe).
Run with:  APP_DB_NAME= venv/Scripts/python.exe -m pytest portal/tests/test_registry.py -q -p no:cacheprovider
"""
import hashlib
import io
import json

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from pypdf import PdfReader

from portal import registry
from portal.models import AuditLog, CadPart, Document, DocumentLink, DocumentVersion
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


def upload(client, name="drawing.pdf", data=PDF, **fields):
    body = {"doc_type": "drawing", "title": "Rotor drawing", **fields, "file": SimpleUploadedFile(name, data)}
    return client.post(reverse("api_registry_documents"), body)


def new_document(client, **fields):
    reply = upload(client, **fields)
    assert reply.status_code == 201, reply.json()
    return reply.json()


def post_json(client, url, body):
    return client.post(url, json.dumps(body), content_type="application/json")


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


# ---------- who may do what ----------

def test_without_sign_in_everything_is_401(client):
    for url in (reverse("api_registry_documents"), reverse("api_registry_document", args=[1]),
                reverse("api_registry_download", args=[1])):
        assert client.get(url).status_code == 401
    assert post_json(client, reverse("api_registry_for_targets"), {"targets": []}).status_code == 401
    assert upload(client).status_code == 401


def test_a_user_reads_but_only_staff_change(client, user, staff):
    client.force_login(staff)
    doc = new_document(client)
    version_id = doc["versions"][0]["id"]
    client.force_login(user)
    listed = client.get(reverse("api_registry_documents")).json()
    assert [d["doc_no"] for d in listed["documents"]] == [doc["document"]["doc_no"]] and listed["can_edit"] is False
    assert client.get(reverse("api_registry_document", args=[doc["document"]["id"]])).status_code == 200
    assert client.get(reverse("api_registry_download", args=[version_id])).status_code == 200
    doc_id = doc["document"]["id"]
    refused = [
        upload(client),
        client.post(reverse("api_registry_add_version", args=[doc_id]), {"file": SimpleUploadedFile("b.pdf", PDF_2)}),
        client.post(reverse("api_registry_approve", args=[version_id])),
        post_json(client, reverse("api_registry_add_link", args=[doc_id]), {"target_kind": "item", "target_key": "X1"}),
    ]
    assert [r.status_code for r in refused] == [403, 403, 403, 403]
    client.force_login(staff)
    link = post_json(client, reverse("api_registry_add_link", args=[doc_id]),
                     {"target_kind": "item", "target_key": "X1"}).json()["links"][0]
    client.force_login(user)
    assert client.post(reverse("api_registry_remove_link", args=[link["id"]])).status_code == 403
    assert Document.objects.count() == 1 and DocumentVersion.objects.count() == 1 and DocumentLink.objects.count() == 1


def test_a_change_needs_the_csrf_token(staff):
    client = Client(enforce_csrf_checks=True)
    client.force_login(staff)
    reply = upload(client)
    assert reply.status_code == 403 and "CSRF" in reply.json()["detail"]
    assert Document.objects.count() == 0


def test_wrong_methods_are_405(client, staff):
    client.force_login(staff)
    assert client.get(reverse("api_registry_approve", args=[1])).status_code == 405
    assert client.get(reverse("api_registry_for_targets")).status_code == 405
    assert client.post(reverse("api_registry_download", args=[1])).status_code == 405


# ---------- upload and versions ----------

def test_upload_stores_the_file_once_with_its_checksum(client, staff, data_folder):
    client.force_login(staff)
    reply = new_document(client, name="Rotor drawing (A).pdf", doc_no="DRG-TEST-1", note="first issue",
                         target_kind="item", target_key="MC-TPRT-RM0008")
    doc, (version,) = reply["document"], reply["versions"]
    assert doc["doc_no"] == "DRG-TEST-1" and doc["status"] == "draft" and doc["doc_type_label"] == "Drawing"
    assert version["version_no"] == 1 and version["status"] == "draft" and version["note"] == "first issue"
    assert version["file_name"] == "Rotor_drawing_A.pdf" and version["size_bytes"] == len(PDF)
    assert version["sha256"] == hashlib.sha256(PDF).hexdigest() and version["uploaded_by"] == "boss"
    stored = data_folder / "documents" / str(doc["id"]) / "v1" / "Rotor_drawing_A.pdf"
    assert stored.read_bytes() == PDF
    assert DocumentVersion.objects.get().file_path == f"documents/{doc['id']}/v1/Rotor_drawing_A.pdf"
    assert [(l["target_kind"], l["target_key"], l["pinned"]) for l in reply["links"]] == [
        ("item", "MC-TPRT-RM0008", False)]
    assert list((data_folder / "documents" / str(doc["id"])).glob(".upload-*")) == []   # no temporary file left
    line = AuditLog.objects.get(action="registry_uploaded")
    assert line.target == "DRG-TEST-1" and line.details["sha256"] == version["sha256"]


def test_an_upload_without_a_number_gets_the_next_doc_number(client, staff):
    client.force_login(staff)
    assert new_document(client)["document"]["doc_no"] == "DOC-000001"
    assert new_document(client, data=PDF_2)["document"]["doc_no"] == "DOC-000002"


def test_a_path_in_the_sent_file_name_never_leaves_the_registry_folder(client, staff, data_folder):
    client.force_login(staff)
    boundary = "XXBOUNDARYXX"
    parts = []
    for name, value in (("doc_type", "drawing"), ("title", "Sneaky")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="../../../evil.pdf"\r\n'
                 f"Content-Type: application/pdf\r\n\r\n".encode() + PDF + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    reply = client.generic("POST", reverse("api_registry_documents"), b"".join(parts),
                           content_type=f"multipart/form-data; boundary={boundary}")
    assert reply.status_code == 201, reply.json()
    version = DocumentVersion.objects.get()
    path = registry.stored_path(version)
    assert (data_folder / "documents").resolve() in path.parents and path.name == "evil.pdf"
    assert not (data_folder.parent / "evil.pdf").exists()


@pytest.mark.parametrize("name,data,fields,message", [
    (None, None, {}, "Choose a file"),
    ("run.exe", b"MZ\x90", {}, "not taken"),
    ("page.html", b"<html>", {}, "not taken"),
    ("fake.pdf", b"MZ\x90\x00 not a pdf", {}, "does not match"),
    ("empty.pdf", b"", {}, "empty"),
    ("a.pdf", PDF, {"title": ""}, "title is needed"),
    ("a.pdf", PDF, {"doc_type": "poster"}, "doc_type must be"),
    ("a.pdf", PDF, {"doc_no": "has space"}, "doc_no must be"),
    ("a.pdf", PDF, {"target_kind": "customer", "target_key": "C1"}, "kind must be"),
    ("a.pdf", PDF, {"target_kind": "item", "target_key": "X1", "op_no": "10"}, "only for a route operation"),
    ("a.pdf", PDF, {"target_kind": "route_operation", "target_key": "RT-1", "op_no": "ten"}, "whole number"),
    ("a.pdf", PDF, {"target_kind": "item", "target_key": "../etc"}, "key must be"),
])
def test_bad_uploads_are_400_and_store_nothing(client, staff, data_folder, name, data, fields, message):
    client.force_login(staff)
    body = {"doc_type": "drawing", "title": "T", **fields}
    if name is not None:
        body["file"] = SimpleUploadedFile(name, data)
    reply = client.post(reverse("api_registry_documents"), body)
    assert reply.status_code == 400 and message in reply.json()["detail"], reply.json()
    assert Document.objects.count() == 0 and DocumentVersion.objects.count() == 0
    assert not any(p.is_file() for p in (data_folder / "documents").rglob("*")) if (data_folder / "documents").exists() \
        else True


def test_a_too_big_file_is_refused(client, staff, monkeypatch):
    monkeypatch.setattr(registry, "MAX_BYTES", 100)
    client.force_login(staff)
    reply = upload(client)
    assert reply.status_code == 400 and "larger" in reply.json()["detail"]
    assert Document.objects.count() == 0


def test_a_used_document_number_is_409(client, staff):
    client.force_login(staff)
    new_document(client, doc_no="DRG-1")
    reply = upload(client, data=PDF_2, doc_no="DRG-1")
    assert reply.status_code == 409 and Document.objects.count() == 1


def test_a_new_version_never_overwrites_the_old_file(client, staff, data_folder):
    client.force_login(staff)
    doc_id = new_document(client, name="rotor.pdf")["document"]["id"]
    url = reverse("api_registry_add_version", args=[doc_id])
    same = client.post(url, {"file": SimpleUploadedFile("rotor.pdf", PDF)})
    assert same.status_code == 400 and "same as version 1" in same.json()["detail"]
    reply = client.post(url, {"file": SimpleUploadedFile("rotor.pdf", PDF_2), "note": "rev B"})
    assert reply.status_code == 201
    assert [(v["version_no"], v["note"]) for v in reply.json()["versions"]] == [(1, ""), (2, "rev B")]
    folder = data_folder / "documents" / str(doc_id)
    assert (folder / "v1" / "rotor.pdf").read_bytes() == PDF and (folder / "v2" / "rotor.pdf").read_bytes() == PDF_2
    assert client.post(url, {"file": SimpleUploadedFile("x.exe", b"MZ")}).status_code == 400
    assert client.post(url, {}).status_code == 400
    assert client.post(reverse("api_registry_add_version", args=[999]),
                       {"file": SimpleUploadedFile("a.pdf", PDF)}).status_code == 404
    assert AuditLog.objects.filter(action="registry_version_added").count() == 1


# ---------- approval ----------

def test_approving_supersedes_the_older_versions(client, staff):
    client.force_login(staff)
    doc = new_document(client)
    doc_id, v1 = doc["document"]["id"], doc["versions"][0]["id"]
    approved = client.post(reverse("api_registry_approve", args=[v1])).json()
    assert approved["document"]["status"] == "approved" and approved["versions"][0]["approved_by"] == "boss"
    assert approved["document"]["approved_version"]["version_no"] == 1
    client.post(reverse("api_registry_add_version", args=[doc_id]), {"file": SimpleUploadedFile("b.pdf", PDF_2)})
    v2 = DocumentVersion.objects.get(document_id=doc_id, version_no=2).pk
    reply = client.post(reverse("api_registry_approve", args=[v2])).json()
    assert [(v["version_no"], v["status"]) for v in reply["versions"]] == [(1, "superseded"), (2, "approved")]
    assert reply["document"]["approved_version"]["version_no"] == 2
    again = client.post(reverse("api_registry_approve", args=[v1]))
    assert again.status_code == 400 and "superseded" in again.json()["detail"]
    twice = client.post(reverse("api_registry_approve", args=[v2]))
    assert twice.status_code == 400 and "already approved" in twice.json()["detail"]
    assert client.post(reverse("api_registry_approve", args=[999])).status_code == 404
    assert AuditLog.objects.filter(action="registry_approved").count() == 2


def test_an_older_draft_cannot_be_approved_after_a_newer_one(client, staff):
    client.force_login(staff)
    doc_id = new_document(client)["document"]["id"]
    client.post(reverse("api_registry_add_version", args=[doc_id]), {"file": SimpleUploadedFile("b.pdf", PDF_2)})
    v1, v2 = DocumentVersion.objects.filter(document_id=doc_id).order_by("version_no")
    v2_ok, _ = registry.approve(v2)
    v1.refresh_from_db()
    assert v1.status == "superseded"     # an older draft is dead once a newer version is approved
    reply = client.post(reverse("api_registry_approve", args=[v1.pk]))
    assert reply.status_code == 400


# ---------- links ----------

def test_links_latest_approved_and_pinned(client, staff):
    client.force_login(staff)
    doc = new_document(client)
    doc_id = doc["document"]["id"]
    url = reverse("api_registry_add_link", args=[doc_id])
    latest = post_json(client, url, {"target_kind": "item", "target_key": "FG00849"})
    assert latest.status_code == 201
    link = latest.json()["links"][0]
    assert link["pinned"] is False and link["version"] is None      # nothing approved yet
    pinned = post_json(client, url, {"target_kind": "production_order", "target_key": "PO-TP-0001", "version_no": 1})
    assert pinned.status_code == 201
    client.post(reverse("api_registry_approve", args=[doc["versions"][0]["id"]]))
    detail = client.get(reverse("api_registry_document", args=[doc_id])).json()
    by_kind = {l["target_kind"]: l for l in detail["links"]}
    assert by_kind["item"]["version"]["version_no"] == 1
    assert by_kind["production_order"]["pinned"] is True and by_kind["production_order"]["pinned_version_no"] == 1
    assert post_json(client, url, {"target_kind": "item", "target_key": "FG00849"}).status_code == 409
    bad = [
        post_json(client, url, {"target_kind": "item", "target_key": "FG00849", "version_no": 7}),
        post_json(client, url, {"target_kind": "item", "target_key": "FG00849", "version_no": "x"}),
        post_json(client, url, {"target_kind": "bom", "target_key": "MBOM-FG00849-A"}),
        post_json(client, url, {"target_kind": "item", "target_key": ""}),
        post_json(client, url, {"target_kind": "item", "target_key": 5}),
        post_json(client, url, {"target_kind": "route_operation", "target_key": "RT-FG00849-A", "op_no": 0}),
        client.post(url, "[1, 2]", content_type="application/json"),
    ]
    assert [r.status_code for r in bad] == [400] * 7
    assert post_json(client, reverse("api_registry_add_link", args=[999]),
                     {"target_kind": "item", "target_key": "X"}).status_code == 404
    removed = client.post(reverse("api_registry_remove_link", args=[by_kind["item"]["id"]]))
    assert removed.status_code == 200 and [l["target_kind"] for l in removed.json()["links"]] == ["production_order"]
    assert client.post(reverse("api_registry_remove_link", args=[by_kind["item"]["id"]])).status_code == 404
    assert Document.objects.count() == 1 and DocumentVersion.objects.count() == 1   # the document stays
    assert AuditLog.objects.filter(action="registry_linked").count() == 2
    assert AuditLog.objects.filter(action="registry_unlinked").count() == 1


def test_the_list_filters_by_target_type_status_and_text(client, staff, user):
    client.force_login(staff)
    a = new_document(client, doc_no="WI-FG00849-A-020", title="Assemble", doc_type="work_instruction",
                     target_kind="route_operation", target_key="RT-FG00849-A", op_no="20")
    b = new_document(client, data=PDF_2, doc_no="SPEC-1", title="Whole route spec", doc_type="specification",
                     target_kind="route_operation", target_key="RT-FG00849-A")
    c = new_document(client, data=registry.placeholder_pdf("c"), doc_no="MTC-LOT-1", doc_type="material_certificate",
                     target_kind="material_lot", target_key="LOT-RM0008-003")
    client.post(reverse("api_registry_approve", args=[c["versions"][0]["id"]]))
    client.force_login(user)
    url = reverse("api_registry_documents")

    def numbers(params):
        reply = client.get(url, params)
        assert reply.status_code == 200, reply.json()
        return sorted(d["doc_no"] for d in reply.json()["documents"])
    assert numbers({}) == ["MTC-LOT-1", "SPEC-1", "WI-FG00849-A-020"]
    assert numbers({"kind": "route_operation", "key": "RT-FG00849-A", "op_no": "20"}) == ["SPEC-1", "WI-FG00849-A-020"]
    assert numbers({"kind": "route_operation", "key": "RT-FG00849-A", "op_no": "30"}) == ["SPEC-1"]
    assert numbers({"kind": "route_operation", "key": "RT-FG00849-A"}) == ["SPEC-1", "WI-FG00849-A-020"]
    assert numbers({"kind": "material_lot", "key": "LOT-RM0008-003"}) == ["MTC-LOT-1"]
    assert numbers({"kind": "material_lot"}) == ["MTC-LOT-1"]
    assert numbers({"kind": "production_order", "key": "PO-TP-0001"}) == []
    assert numbers({"type": "specification"}) == ["SPEC-1"]
    assert numbers({"status": "approved"}) == ["MTC-LOT-1"]
    assert numbers({"q": "assem"}) == ["WI-FG00849-A-020"]
    for bad in ({"kind": "customer", "key": "C1"}, {"key": "X"}, {"type": "poster"}, {"status": "old"},
                {"kind": "item", "op_no": "10"}, {"kind": "item", "key": "X", "op_no": "10"}):
        assert client.get(url, bad).status_code == 400, bad
    reply = client.get(url).json()
    assert {d["doc_no"]: d["link_count"] for d in reply["documents"]} == {"MTC-LOT-1": 1, "SPEC-1": 1,
                                                                          "WI-FG00849-A-020": 1}
    assert {"value": "route_operation", "label": "Route operation"} in reply["target_kinds"]
    assert a["document"]["id"] != b["document"]["id"]


# ---------- downloads ----------

def test_download_streams_the_file_with_its_type(client, staff, user):
    client.force_login(staff)
    pdf = new_document(client, name="rotor.pdf")["versions"][0]
    step = new_document(client, name="rotor.step", data=STEP, doc_type="step")["versions"][0]
    client.force_login(user)
    reply = client.get(pdf["download_url"])
    assert reply.status_code == 200 and reply.streaming
    assert b"".join(reply.streaming_content) == PDF
    assert reply["Content-Type"] == "application/pdf" and reply["Content-Disposition"].startswith("inline")
    assert reply["X-Content-Type-Options"] == "nosniff"
    forced = client.get(pdf["download_url"] + "?download=1")
    assert forced["Content-Disposition"].startswith("attachment") and 'filename="rotor.pdf"' in forced[
        "Content-Disposition"]
    b"".join(forced.streaming_content)
    reply = client.get(step["download_url"])
    assert reply["Content-Type"] == "application/step" and reply["Content-Disposition"].startswith("attachment")
    assert b"".join(reply.streaming_content) == STEP
    assert AuditLog.objects.filter(action="registry_downloaded").count() == 3
    assert client.get(reverse("api_registry_download", args=[999])).status_code == 404


def test_a_changed_or_missing_file_is_not_served(client, staff, data_folder):
    client.force_login(staff)
    version = new_document(client, name="rotor.pdf")["versions"][0]
    path = registry.stored_path(DocumentVersion.objects.get(pk=version["id"]))
    path.write_bytes(PDF_2)
    reply = client.get(version["download_url"])
    assert reply.status_code == 409 and "checksum" in reply.json()["detail"]
    path.unlink()
    assert client.get(version["download_url"]).status_code == 404
    row = DocumentVersion.objects.get(pk=version["id"])
    row.file_path = "../../outside.pdf"     # a stored path that would leave the registry folder
    row.save()
    assert client.get(version["download_url"]).status_code == 404


# ---------- documents for many targets ----------

def test_documents_for_many_targets_in_one_call(client, staff, user):
    client.force_login(staff)
    drawing = new_document(client, doc_no="DRG-FG00849", target_kind="item", target_key="FG00849")
    client.post(reverse("api_registry_approve", args=[drawing["versions"][0]["id"]]))
    post_json(client, reverse("api_registry_add_link", args=[drawing["document"]["id"]]),
              {"target_kind": "production_order", "target_key": "PO-TP-0001", "version_no": 1})
    client.post(reverse("api_registry_add_version", args=[drawing["document"]["id"]]),
                {"file": SimpleUploadedFile("b.pdf", PDF_2)})
    wi = new_document(client, data=registry.placeholder_pdf("wi"), doc_no="WI-FG00849-A-020",
                      doc_type="work_instruction", target_kind="route_operation", target_key="RT-FG00849-A",
                      op_no="20")
    client.force_login(user)
    url = reverse("api_registry_for_targets")
    reply = post_json(client, url, {"targets": [
        {"kind": "item", "key": "FG00849"}, {"kind": "production_order", "key": "PO-TP-0001"},
        {"kind": "route_operation", "key": "RT-FG00849-A", "op_no": 20},
        {"kind": "route_operation", "key": "RT-FG00849-A", "op_no": 30},
        {"kind": "finished_lot", "key": "FL-TP-0001"}]})
    assert reply.status_code == 200
    found = {(t["kind"], t["op_no"]): t["documents"] for t in reply.json()["targets"]}
    item = found[("item", None)][0]
    assert item["document"]["doc_no"] == "DRG-FG00849" and item["version"]["version_no"] == 1
    assert item["document"]["latest_version"]["version_no"] == 2     # v2 is a draft: the link still shows v1
    order = found[("production_order", None)][0]
    assert order["pinned"] is True and order["version"]["version_no"] == 1
    op20 = found[("route_operation", 20)][0]
    assert op20["document"]["doc_no"] == "WI-FG00849-A-020" and op20["version"] is None   # not approved yet
    assert found[("route_operation", 30)] == [] and found[("finished_lot", None)] == []
    assert wi["document"]["status"] == "draft"
    for bad in ({}, {"targets": "x"}, {"targets": [1]}, {"targets": [{"kind": "x", "key": "y"}]},
                {"targets": [{"kind": "item", "key": "A"}] * 201}):
        assert post_json(client, url, bad).status_code == 400, bad
    assert post_json(client, url, {"targets": []}).json() == {"targets": []}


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
    copied = registry.stored_path(version)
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
    pdf = registry.stored_path(DocumentVersion.objects.get(document__doc_no="DRG-FG00849")).read_bytes()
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
