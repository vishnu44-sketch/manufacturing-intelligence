"""14-Dec: the production document registry's JSON API (/api/registry/...), in the style of api.py (api_view: a sign-in,
JSON errors, a CSRF token on every POST). Every signed-in user reads and downloads; adding a document or a version,
approving and linking are for staff (administrators). The work itself is in registry.py.

Not the /documents page (/api/documents: the company PDFs the chat reads) - this is the registry of production
documents (drawings, STEP models, specifications, work instructions, material certificates, inspection reports).

GET  /api/registry/documents                 the documents (filters: kind + key [+ op_no] = linked to that target,
                                             type, status, owner_role = a part of the owning role (16-Dec), q = text
                                             in doc_no / title / owner role); newest 200 at most; also the doc
                                             types, link kinds and owner roles to choose from
POST /api/registry/documents                 (staff, multipart) a new document with its version 1: file, doc_type,
                                             title, doc_no (optional: DOC-000001 ... when empty), note, owner_role
                                             (optional, the role that owns it), effective_from (optional YYYY-MM-DD;
                                             else the day it is approved), and optionally one link: target_kind,
                                             target_key, op_no
GET  /api/registry/documents/<id>            one document with its versions and links; 16-Dec: link_kinds (the
                                             kinds it is linked to, with counts) and target_kinds (every kind)
POST /api/registry/documents/<id>/versions   (staff, multipart) a new version: file, note, effective_from
POST /api/registry/documents/<id>/links      (staff, JSON) {target_kind, target_key, op_no?, version_no?} - no
                                             version_no = "the latest approved version"
POST /api/registry/links/<id>/delete         (staff) remove one link (the document and its files stay)
POST /api/registry/versions/<id>/approve     (staff) approve; older approved / draft versions become superseded
GET  /api/registry/versions/<id>/download    the file, streamed, after its checksum is checked (?download=1: always
                                             as a download; PDF / PNG / JPG open in the browser otherwise)
POST /api/registry/for-targets               (every user, read-only) {targets: [{kind, key, op_no?}, ...]} -> the
                                             documents of each target in one call (the traceability view)
"""
import datetime
import uuid

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from . import audit, registry, services
from .api import STAFF_ONLY, _body, _error, api_view
from .models import Document, DocumentLink, DocumentVersion

LIST_LIMIT = 200
TARGETS_LIMIT = 200


def _who(user):
    return user.get_username() if user else ""


def _when(moment):
    return timezone.localtime(moment).isoformat() if moment else None


def _version(version):
    if version is None:
        return None
    return {"id": version.pk, "version_no": version.version_no, "status": version.status,
            "file_name": version.file_name, "content_type": version.content_type, "size_bytes": version.size_bytes,
            "sha256": version.sha256, "note": version.note,
            "effective_from": version.effective_from.isoformat() if version.effective_from else None,
            "uploaded_by": _who(version.uploaded_by),
            "uploaded_at": _when(version.uploaded_at), "approved_by": _who(version.approved_by),
            "approved_at": _when(version.approved_at),
            "download_url": f"/api/registry/versions/{version.pk}/download"}


def _document(document, versions, link_count=None):
    latest = max(versions, key=lambda v: v.version_no) if versions else None
    reply = {"id": document.pk, "doc_no": document.doc_no, "doc_type": document.doc_type,
             "doc_type_label": registry.TYPES.get(document.doc_type, document.doc_type), "title": document.title,
             "status": document.status, "synthetic": document.synthetic, "source": document.source,
             "owner_role": document.owner_role, "created_by": _who(document.created_by), "created_at": _when(document.created_at),
             "latest_version": _version(latest), "approved_version": _version(registry.latest_approved(versions))}
    if link_count is not None:
        reply["link_count"] = link_count
    return reply


def _link(link, versions):
    pinned = next((v for v in versions if v.pk == link.version_id), None) if link.version_id else None
    return {"id": link.pk, "target_kind": link.target_kind,
            "target_kind_label": registry.KINDS.get(link.target_kind, link.target_kind), "target_key": link.target_key,
            "op_no": link.op_no, "pinned": bool(link.version_id),
            "pinned_version_no": pinned.version_no if pinned else None,
            "version": _version(registry.resolve_link(link, versions)), "note": link.note,
            "created_by": _who(link.created_by), "created_at": _when(link.created_at)}


def _versions_of(documents):
    """{document id: [its versions]} in one read."""
    found = {}
    rows = DocumentVersion.objects.filter(document__in=documents).select_related("uploaded_by", "approved_by")
    for version in rows:
        found.setdefault(version.document_id, []).append(version)
    return found


def _is_staff(request):
    return services.is_admin(request.user)


# ---------- list / detail ----------

@api_view(["GET", "POST"])
def documents(request):
    if request.method == "POST":
        if not _is_staff(request):
            return _error(403, STAFF_ONLY)
        return _create(request)
    params = request.GET
    rows = Document.objects.select_related("created_by")
    kind, key, op_no = params.get("kind", "").strip(), params.get("key", "").strip(), params.get("op_no", "").strip()
    if kind or key or op_no:
        if not kind:
            return _error(400, "Give kind with key (e.g. ?kind=production_order&key=...).")
        try:
            if key:
                kind, key, op_no = registry.clean_target(kind, key, op_no or None)
            elif kind not in registry.KINDS:
                raise registry.Rejected(f"kind must be one of: {', '.join(registry.KINDS)}.")
            elif op_no:
                raise registry.Rejected("Give key with op_no.")
        except registry.Rejected as exc:
            return _error(400, str(exc))
        linked = DocumentLink.objects.filter(registry.target_filter(kind, key or None, op_no or None))
        rows = rows.filter(pk__in=linked.values("document_id"))
    doc_type = params.get("type", "").strip()
    if doc_type:
        if doc_type not in registry.TYPES:
            return _error(400, f"type must be one of: {', '.join(registry.TYPES)}.")
        rows = rows.filter(doc_type=doc_type)
    status = params.get("status", "").strip()
    if status:
        if status not in dict(Document.STATUSES):
            return _error(400, "status must be draft, approved or superseded.")
        rows = rows.filter(status=status)
    owner_role = params.get("owner_role", "").strip()[:80]
    if owner_role:      # 16-Dec: the role that owns the document (a part of it, any case)
        rows = rows.filter(owner_role__icontains=owner_role)
    text = params.get("q", "").strip()[:100]
    if text:
        rows = rows.filter(Q(doc_no__icontains=text) | Q(title__icontains=text) | Q(owner_role__icontains=text))
    total = rows.count()
    page = list(rows.order_by("-created_at", "-pk")[:LIST_LIMIT])
    versions = _versions_of(page)
    counts = {}
    for document_id in DocumentLink.objects.filter(document__in=page).values_list("document_id", flat=True):
        counts[document_id] = counts.get(document_id, 0) + 1
    return JsonResponse({
        "documents": [_document(d, versions.get(d.pk, []), counts.get(d.pk, 0)) for d in page],
        "total": total, "truncated": total > len(page),
        "doc_types": [{"value": v, "label": label} for v, label in Document.TYPES],
        "target_kinds": [{"value": v, "label": label} for v, label in DocumentLink.KINDS],
        "owner_roles": sorted(r for r in Document.objects.exclude(owner_role="").values_list("owner_role", flat=True)
                              .distinct() if r),
        "can_edit": _is_staff(request),
    })


@api_view(["GET"])
def document_detail(request, document_id):
    return _detail_reply(request, get_object_or_404(Document, pk=document_id))


def _detail_reply(request, document, status=200):
    """One document with its versions (oldest first) and links - the reply of the detail and of every change."""
    document = Document.objects.select_related("created_by").get(pk=document.pk)
    versions = _versions_of([document]).get(document.pk, [])
    links = list(document.links.select_related("created_by"))
    counts = {}
    for link in links:
        counts[link.target_kind] = counts.get(link.target_kind, 0) + 1
    return JsonResponse({"document": _document(document, versions, len(links)),
                         "versions": [_version(v) for v in sorted(versions, key=lambda v: v.version_no)],
                         "links": [_link(link, versions) for link in links],
                         # 16-Dec: the kinds this document is linked to (with counts) and every kind a link may have
                         "link_kinds": [{"value": v, "label": label, "count": counts[v]}
                                        for v, label in DocumentLink.KINDS if v in counts],
                         "target_kinds": [{"value": v, "label": label} for v, label in DocumentLink.KINDS],
                         "can_edit": _is_staff(request)}, status=status)


# ---------- upload ----------

def _upload(request):
    upload = request.FILES.get("file")
    if upload is None:
        raise registry.Rejected(f"Choose a file ({registry.ALLOWED_TEXT}).")
    if upload.size > registry.MAX_BYTES:     # before anything is written
        raise registry.Rejected(f"The file is larger than {registry.MAX_BYTES // (1024 * 1024)} MB.")
    return upload


def _text(request, name, limit, needed=False):
    value = (request.POST.get(name) or "").strip()
    if needed and not value:
        raise registry.Rejected(f"{name} is needed.")
    if len(value) > limit:
        raise registry.Rejected(f"{name} may be at most {limit} characters.")
    return value


def _effective(request):
    """The optional effective date of a new version (YYYY-MM-DD); None = the day it is approved."""
    text = _text(request, "effective_from", 10)
    if not text:
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise registry.Rejected("effective_from must be a date YYYY-MM-DD.") from exc


def _create(request):
    try:
        upload = _upload(request)
        doc_type = _text(request, "doc_type", 30, needed=True)
        if doc_type not in registry.TYPES:
            raise registry.Rejected(f"doc_type must be one of: {', '.join(registry.TYPES)}.")
        title = _text(request, "title", 200, needed=True)
        doc_no = _text(request, "doc_no", 60)
        if doc_no and not registry.KEY_PATTERN.match(doc_no):
            raise registry.Rejected("doc_no must be 1-60 letters, digits or . _ - / : # (no spaces).")
        note = _text(request, "note", 300)
        owner_role = _text(request, "owner_role", 80)
        effective_from = _effective(request)
        target = None
        if request.POST.get("target_kind") or request.POST.get("target_key"):
            target = registry.clean_target(request.POST.get("target_kind", ""), request.POST.get("target_key", ""),
                                           request.POST.get("op_no") or None)
        registry.safe_name(upload.name)       # a wrong file type is refused before the document is made
    except registry.Rejected as exc:
        return _error(400, str(exc))
    if doc_no and Document.objects.filter(doc_no=doc_no).exists():
        return _error(409, f"The document number {doc_no} is already used.")
    version = None
    try:
        with transaction.atomic():
            document = Document.objects.create(doc_no=doc_no or f"NEW-{uuid.uuid4().hex}", doc_type=doc_type,
                                               title=title, source="upload", owner_role=owner_role,
                                               created_by=request.user)
            if not doc_no:
                document.doc_no = registry.new_doc_no()
                document.save(update_fields=["doc_no"])
            version = registry.add_version(document, upload.name, upload.chunks(), request.user, note,
                                           effective_from)
            link = registry.add_link(document, *target, user=request.user) if target else None
    except registry.Rejected as exc:
        return _error(400, str(exc))
    except registry.Conflict as exc:
        if version is not None:
            registry.remove_file(version)
        return _error(409, str(exc))
    except Exception:
        if version is not None:
            registry.remove_file(version)
        raise
    audit.record(request, "registry_uploaded", document.doc_no, id=document.pk, doc_type=doc_type,
                 file=version.file_name, size=version.size_bytes, sha256=version.sha256,
                 link=f"{link.target_kind} {link.target_key}" if link else "")
    return _detail_reply(request, document, status=201)


@api_view(["POST"], staff_only=True)
def add_version(request, document_id):
    document = get_object_or_404(Document, pk=document_id)
    try:
        upload = _upload(request)
        note = _text(request, "note", 300)
        version = registry.add_version(document, upload.name, upload.chunks(), request.user, note,
                                       _effective(request))
    except registry.Rejected as exc:
        return _error(400, str(exc))
    except registry.Conflict as exc:
        return _error(409, str(exc))
    audit.record(request, "registry_version_added", document.doc_no, id=document.pk, version=version.version_no,
                 file=version.file_name, size=version.size_bytes, sha256=version.sha256)
    return _detail_reply(request, document, status=201)


# ---------- approve ----------

@api_view(["POST"], staff_only=True)
def approve(request, version_id):
    version = get_object_or_404(DocumentVersion.objects.select_related("document"), pk=version_id)
    try:
        version, superseded = registry.approve(version, request.user)
    except registry.Rejected as exc:
        return _error(400, str(exc))
    audit.record(request, "registry_approved", version.document.doc_no, id=version.document_id,
                 version=version.version_no, superseded=superseded)
    return _detail_reply(request, version.document)


# ---------- links ----------

@api_view(["POST"], staff_only=True)
def add_link(request, document_id):
    document = get_object_or_404(Document, pk=document_id)
    data = _body(request)
    if data is None:
        return _error(400, "Send a JSON object.")
    try:
        kind, key, op_no = registry.clean_target(data.get("target_kind"), data.get("target_key"), data.get("op_no"))
        version = None
        number = data.get("version_no")
        if number not in (None, ""):
            if isinstance(number, bool) or not str(number).isdigit():
                raise registry.Rejected("version_no must be a whole number (or empty for the latest approved).")
            version = document.versions.filter(version_no=int(number)).first()
            if version is None:
                raise registry.Rejected(f"This document has no version {number}.")
        note = data.get("note") or ""
        if not isinstance(note, str):
            raise registry.Rejected("note must be text.")
        link = registry.add_link(document, kind, key, op_no, version, request.user, note)
    except registry.Rejected as exc:
        return _error(400, str(exc))
    except registry.Conflict as exc:
        return _error(409, str(exc))
    audit.record(request, "registry_linked", document.doc_no, id=document.pk, link=link.pk, kind=kind, key=key,
                 op_no=op_no, version=version.version_no if version else "latest approved")
    return _detail_reply(request, document, status=201)


@api_view(["POST"], staff_only=True)
def remove_link(request, link_id):
    link = get_object_or_404(DocumentLink.objects.select_related("document"), pk=link_id)
    document = link.document
    details = {"id": document.pk, "link": link.pk, "kind": link.target_kind, "key": link.target_key,
               "op_no": link.op_no}
    link.delete()
    audit.record(request, "registry_unlinked", document.doc_no, **details)
    return _detail_reply(request, document)


# ---------- download ----------

@api_view(["GET"])
def download(request, version_id):
    version = get_object_or_404(DocumentVersion.objects.select_related("document"), pk=version_id)
    try:
        path = registry.stored_path(version)
    except registry.Rejected:
        return _error(404, "The stored file could not be found.")
    if not path.is_file():
        return _error(404, "The stored file is missing - ask an administrator.")
    if registry.file_sha256(path) != version.sha256:
        return _error(409, "The stored file no longer matches its checksum - ask an administrator.")
    ext = "." + version.file_name.rsplit(".", 1)[-1].lower()
    attachment = request.GET.get("download") == "1" or ext not in registry.INLINE
    audit.record(request, "registry_downloaded", version.document.doc_no, id=version.document_id,
                 version=version.version_no)
    response = FileResponse(open(path, "rb"), content_type=version.content_type, as_attachment=attachment,
                            filename=version.file_name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- documents for many targets in one call (the traceability view) ----------

@api_view(["POST"])
def for_targets(request):
    data = _body(request)
    if data is None or not isinstance(data.get("targets"), list):
        return _error(400, "Send {\"targets\": [{\"kind\": ..., \"key\": ..., \"op_no\": ...}, ...]}.")
    if len(data["targets"]) > TARGETS_LIMIT:
        return _error(400, f"At most {TARGETS_LIMIT} targets in one call.")
    targets = []
    try:
        for item in data["targets"]:
            if not isinstance(item, dict):
                raise registry.Rejected("Each target must be an object {kind, key, op_no?}.")
            targets.append(registry.clean_target(item.get("kind"), item.get("key"), item.get("op_no")))
    except registry.Rejected as exc:
        return _error(400, str(exc))
    if not targets:
        return JsonResponse({"targets": []})
    where = Q()
    for kind, key, _op in targets:
        where |= Q(target_kind=kind, target_key=key)
    links = list(DocumentLink.objects.filter(where).select_related("document", "created_by"))
    documents = {link.document_id: link.document for link in links}
    versions = _versions_of(list(documents.values()))
    reply = []
    for kind, key, op_no in targets:
        found = []
        for link in links:
            if link.target_kind != kind or link.target_key != key:
                continue
            if op_no is not None and link.op_no not in (None, op_no):
                continue
            own = versions.get(link.document_id, [])
            found.append({**_link(link, own), "document": _document(documents[link.document_id], own)})
        reply.append({"kind": kind, "key": key, "op_no": op_no, "documents": found})
    return JsonResponse({"targets": reply})
