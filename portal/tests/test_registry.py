"""14-Dec: the production document registry (registry.py, registry_api.py, seed_production_documents): safe file names
and content checks, the hand-made placeholder PDF, the API (who may do what, uploads, versions never overwritten,
approval and superseding, links, filters, downloads with checksum, documents for many targets), and the seed command
(STEP files of the Cost Estimator copied in, placeholders from a FAKE ss_gold - never the real one - with missing sim_
tables skipped, re-run safe); 15-Dec: the new document types and link kinds with their migration, the owner role and
effective date, and the seed's specifications, test procedures, calibration certificates, test reports, supplier
approvals and travelers.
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
from django.utils import timezone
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


def test_new_types_kinds_owner_role_and_effective_date(client, staff, user):
    client.force_login(staff)
    reply = new_document(client, doc_type="test_report", title="Test report SN-TP-0001-001",
                         doc_no="TR-SN-TP-0001-001", owner_role="Test bay", effective_from="2026-12-01",
                         target_kind="serial", target_key="SN-TP-0001-001")
    document = reply["document"]
    assert document["doc_type"] == "test_report" and document["doc_type_label"] == "Test report"
    assert document["owner_role"] == "Test bay" and document["latest_version"]["effective_from"] == "2026-12-01"
    assert reply["links"][0]["target_kind"] == "serial" and reply["links"][0]["target_kind_label"] == "Serial number"
    detail = post_json(client, reverse("api_registry_approve", args=[document["latest_version"]["id"]]), {}).json()
    assert detail["document"]["approved_version"]["effective_from"] == "2026-12-01"        # given: kept
    link = post_json(client, reverse("api_registry_add_link", args=[document["id"]]),
                     {"target_kind": "supplier_part", "target_key": "SUP01:RM0008"})
    assert link.status_code == 201
    plain = new_document(client, doc_type="calibration_certificate", title="CC")["document"]
    approved = post_json(client, reverse("api_registry_approve", args=[plain["latest_version"]["id"]]), {}).json()
    assert approved["document"]["approved_version"]["effective_from"] == timezone.localdate().isoformat()
    for kind in NEW_KINDS:
        reply = post_json(client, reverse("api_registry_add_link", args=[plain["id"]]),
                          {"target_kind": kind, "target_key": "KEY-1"})
        assert reply.status_code == 201, kind
    listed = client.get(reverse("api_registry_documents")).json()
    assert set(NEW_TYPES) <= {t["value"] for t in listed["doc_types"]}
    assert set(NEW_KINDS) <= {k["value"] for k in listed["target_kinds"]}
    found = client.get(reverse("api_registry_documents"), {"kind": "serial", "key": "SN-TP-0001-001"}).json()
    assert [d["doc_no"] for d in found["documents"]] == ["TR-SN-TP-0001-001"]
    assert client.get(reverse("api_registry_documents"), {"type": "traveler"}).status_code == 200
    targets = post_json(client, reverse("api_registry_for_targets"),
                        {"targets": [{"kind": "instrument", "key": "KEY-1"}]}).json()["targets"]
    assert [d["document"]["doc_no"] for d in targets[0]["documents"]] == [plain["doc_no"]]


def test_the_list_filters_by_owner_role_and_the_detail_names_its_link_kinds(client, staff, user):
    """16-Dec: ?owner_role= (a part of it, any case), q also finds the owner role; the list offers the owner roles;
    the detail says which kinds the document is linked to (with counts) and every kind a link may have."""
    client.force_login(staff)
    report = new_document(client, doc_type="test_report", title="Report", doc_no="TR-SN-TP-0001-001",
                          owner_role="Test bay (synthetic role)", target_kind="serial", target_key="SN-TP-0001-001")
    new_document(client, data=PDF_2, doc_type="drawing", title="Drawing", doc_no="DRG-FG00849",
                 owner_role="Design engineering (synthetic role)")
    new_document(client, data=registry.placeholder_pdf("x"), doc_type="specification", title="No owner",
                 doc_no="SPEC-X")
    for kind, key in (("serial", "SN-TP-0001-002"), ("production_order", "PO-TP-0001")):
        assert post_json(client, reverse("api_registry_add_link", args=[report["document"]["id"]]),
                         {"target_kind": kind, "target_key": key}).status_code == 201
    client.force_login(user)
    url = reverse("api_registry_documents")

    def numbers(params):
        reply = client.get(url, params)
        assert reply.status_code == 200, reply.json()
        return sorted(d["doc_no"] for d in reply.json()["documents"])
    assert numbers({"owner_role": "test bay"}) == ["TR-SN-TP-0001-001"]
    assert numbers({"owner_role": "synthetic role"}) == ["DRG-FG00849", "TR-SN-TP-0001-001"]
    assert numbers({"owner_role": "quality"}) == []
    assert numbers({"q": "design engineering"}) == ["DRG-FG00849"]
    assert numbers({"owner_role": "Test bay", "type": "drawing"}) == []
    assert client.get(url).json()["owner_roles"] == ["Design engineering (synthetic role)",
                                                     "Test bay (synthetic role)"]
    detail = client.get(reverse("api_registry_document", args=[report["document"]["id"]])).json()
    assert detail["link_kinds"] == [{"value": "production_order", "label": "Production order", "count": 1},
                                    {"value": "serial", "label": "Serial number", "count": 2}]
    assert {"value": "material_lot", "label": "Material lot"} in detail["target_kinds"]
    assert len(detail["links"]) == 3 and detail["document"]["link_count"] == 3


@pytest.mark.parametrize("fields, message", [
    ({"effective_from": "15-12-2026"}, "effective_from"), ({"owner_role": "x" * 81}, "owner_role"),
    ({"doc_type": "invoice"}, "doc_type"), ({"target_kind": "serials", "target_key": "SN-1"}, "kind")])
def test_bad_new_fields_are_400(client, staff, fields, message):
    client.force_login(staff)
    reply = upload(client, **fields)
    assert reply.status_code == 400 and message in reply.json()["detail"]
    assert Document.objects.count() == 0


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
    report = registry.stored_path(DocumentVersion.objects.get(document__doc_no="TR-SN-TP-0001-002")).read_bytes()
    words = PdfReader(io.BytesIO(report)).pages[0].extract_text()
    assert "Synthetic document - demo (SS Manufacturing)" in words and "Flow at rated speed: 120 L/min - Pass" in words
    spec = registry.stored_path(DocumentVersion.objects.get(document__doc_no="SPEC-FG00849-020")).read_bytes()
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
