"""14-Dec: the production document registry - storing files, versions, approval, links and the synthetic placeholder
PDFs (stage 3 of the production digital thread, docs_design/production_thread_data_model.md section 6).

Not the /documents page (the company PDFs the chat reads): this is the registry of production documents. The API is
registry_api.py, the records are Document / DocumentVersion / DocumentLink in models.py.

The files: <app data folder>/documents/<document id>/v<version no>/<safe name> (cost.app_data_dir(): APP_DATA_DIR, the
same folder as the Cost Estimator's STEP files). A version's file is written once and never overwritten: a new file is
always a new version. The database keeps the path relative to the data folder, so the folder can move (Docker volume).

What a document belongs to is ALWAYS a link row (item, BOM revision, route operation, production order, material lot,
finished lot; 15-Dec also serial, supplier, supplier part, purchase order, outside-processing order, goods receipt,
non-conformance, inspection plan, instrument), never its file name or document number. 15-Dec: every document has an
owner (created_by and / or owner_role), a revision (version_no), a status and an effective date (the version's
effective_from: given at upload, else the day it is approved).
"""
import hashlib
import os
import re
import uuid

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .cost import app_data_dir
from .models import Document, DocumentLink, DocumentVersion

MAX_BYTES = 25 * 1024 * 1024        # 25 MB per file
HEAD_BYTES = 4096                   # the start of the file the content check reads
FOLDER = "documents"
# the file types the registry takes: extension -> the content type it is served with
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".step": "application/step",
    ".stp": "application/step",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain; charset=utf-8",
}
INLINE = (".pdf", ".png", ".jpg", ".jpeg")    # opened in the browser; the rest is always a download
ALLOWED_TEXT = "PDF, STEP (.step / .stp), PNG, JPG, Word (.docx), Excel (.xlsx) or text (.txt)"
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
# a target key / document number: letters, digits and . _ - / : # (no spaces), at most 60
KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:#-]{0,59}$")
KINDS = dict(DocumentLink.KINDS)
TYPES = dict(Document.TYPES)
SYNTHETIC_MARK = "Synthetic document - demo (SS Manufacturing)"


class Rejected(ValueError):
    """The upload / change is not accepted; the message is for the person (a 400)."""


class Conflict(ValueError):
    """It clashes with what is stored (a 409): the same link twice, a document number in use, a file in the way."""


# ---------- files ----------

def documents_dir():
    return app_data_dir() / FOLDER


def safe_name(name):
    """The name a file is stored under: a plain file name (no folder, no '..', no drive, no control character - those
    are refused), an allowed extension, the rest reduced to letters, digits, '.', '_' and '-' (at most 80 + extension).
    Rejected otherwise."""
    if not isinstance(name, str) or not name.strip():
        raise Rejected("The file has no name.")
    name = name.strip()
    if any(ch in name for ch in "/\\:") or ".." in name or any(ord(ch) < 32 for ch in name):
        raise Rejected("The file name must be a plain name (no folders, '..', ':' or control characters).")
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    if ext not in CONTENT_TYPES:
        raise Rejected(f"This file type is not taken. Allowed: {ALLOWED_TEXT}.")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:80] or "file"
    if stem.upper().split(".")[0] in WINDOWS_RESERVED:
        stem = f"_{stem}"
    return stem + ext


def check_content(ext, head, size):
    """The file's first bytes must fit its extension (a renamed file is refused); at most MAX_BYTES; not empty."""
    if size == 0:
        raise Rejected("The file is empty.")
    if size > MAX_BYTES:
        raise Rejected(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    ok = {
        ".pdf": lambda: head.startswith(b"%PDF-"),
        ".png": lambda: head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": lambda: head.startswith(b"\xff\xd8\xff"),
        ".jpeg": lambda: head.startswith(b"\xff\xd8\xff"),
        ".docx": lambda: head.startswith(b"PK\x03\x04"),
        ".xlsx": lambda: head.startswith(b"PK\x03\x04"),
        ".step": lambda: b"ISO-10303-21" in head[:2048],
        ".stp": lambda: b"ISO-10303-21" in head[:2048],
        ".txt": lambda: _plain_text(head),
    }[ext]()
    if not ok:
        raise Rejected(f"The file's content does not match its {ext} extension.")


def _plain_text(head):
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        return exc.start >= len(head) - 3 and len(head) == HEAD_BYTES   # only a character cut at the end of the head
    return True


def _write_temp(folder, chunks):
    """The chunks into a temporary file in the document's folder: (path, size, sha256, head). Too big -> Rejected
    (the temporary file is removed)."""
    folder.mkdir(parents=True, exist_ok=True)
    temp = folder / f".upload-{uuid.uuid4().hex}.part"
    digest, size, head = hashlib.sha256(), 0, b""
    try:
        with open(temp, "xb") as out:
            for chunk in chunks:
                size += len(chunk)
                if size > MAX_BYTES:
                    raise Rejected(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
                if len(head) < HEAD_BYTES:
                    head += chunk[:HEAD_BYTES - len(head)]
                digest.update(chunk)
                out.write(chunk)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return temp, size, digest.hexdigest(), head


def add_version(document, name, chunks, user=None, note="", effective_from=None):
    """Store a new version of the document: checks the name and content, writes the file once (never over another),
    computes size and SHA-256, and adds the version row (draft). The same file as the latest version is refused.
    Rejected / Conflict for the person; the new DocumentVersion back."""
    stored = safe_name(name)
    ext = os.path.splitext(stored)[1]
    folder = documents_dir() / str(document.pk)
    temp, size, sha256, head = _write_temp(folder, chunks)
    final = None
    try:
        check_content(ext, head, size)
        with transaction.atomic():
            locked = Document.objects.select_for_update().get(pk=document.pk)
            last = locked.versions.order_by("-version_no").first()
            if last and last.sha256 == sha256:
                raise Rejected(f"This file is the same as version {last.version_no} - nothing was added.")
            number = (last.version_no if last else 0) + 1
            target = folder / f"v{number}" / stored
            if target.exists():
                raise Conflict("A file is already stored for this version - nothing was overwritten.")
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(temp, target)     # same disk; never replaces (checked above, and Windows refuses anyway)
            final = target
            return DocumentVersion.objects.create(
                document=locked, version_no=number, status="draft",
                file_path=f"{FOLDER}/{document.pk}/v{number}/{stored}", file_name=stored,
                content_type=CONTENT_TYPES[ext], size_bytes=size, sha256=sha256, note=(note or "")[:300],
                uploaded_by=user if user is not None and user.pk else None, uploaded_at=timezone.now(),
                effective_from=effective_from)
    except BaseException:
        if final is not None:
            final.unlink(missing_ok=True)
        raise
    finally:
        temp.unlink(missing_ok=True)


def remove_file(version):
    """Only for a version whose database row was rolled back (an upload that failed after the file was written)."""
    try:
        stored_path(version).unlink(missing_ok=True)
    except (OSError, Rejected):
        pass


def stored_path(version):
    """The absolute path of a version's file - always inside <data>/documents (Rejected if the stored path would lead
    anywhere else)."""
    root = documents_dir().resolve()
    path = (app_data_dir() / version.file_path).resolve()
    if root not in path.parents:
        raise Rejected("The stored path is outside the registry folder.")
    return path


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# ---------- approval ----------

def approve(version, user=None):
    """Approve one version: the older approved (and older draft) versions become superseded, the document 'approved'.
    A superseded version, an approved one, or one older than an approved version cannot be approved (Rejected). A
    version without an effective date is in force from the day it is approved."""
    with transaction.atomic():
        document = Document.objects.select_for_update().get(pk=version.document_id)
        version = DocumentVersion.objects.get(pk=version.pk)
        if version.status == "approved":
            raise Rejected(f"Version {version.version_no} is already approved.")
        if version.status == "superseded":
            raise Rejected(f"Version {version.version_no} is superseded - upload it again as a new version.")
        newer = document.versions.filter(status="approved", version_no__gt=version.version_no).first()
        if newer:
            raise Rejected(f"A newer version (v{newer.version_no}) is already approved.")
        now = timezone.now()
        older = list(document.versions.filter(version_no__lt=version.version_no, status__in=("approved", "draft")))
        document.versions.filter(pk__in=[v.pk for v in older]).update(status="superseded", superseded_at=now)
        version.status, version.approved_at = "approved", now
        version.approved_by = user if user is not None and user.pk else None
        version.effective_from = version.effective_from or timezone.localdate(now)
        version.save(update_fields=["status", "approved_at", "approved_by", "effective_from"])
        if document.status != "approved":
            document.status = "approved"
            document.save(update_fields=["status"])
        return version, [v.version_no for v in older]


# ---------- links ----------

def clean_target(kind, key, op_no=None):
    """(kind, key, op_no) checked: a known kind, a key of letters / digits / . _ - / : # (at most 60), an op_no (a
    whole number 1 - 99999) only for a route operation. Rejected otherwise."""
    if not isinstance(kind, str) or kind not in KINDS:
        raise Rejected(f"kind must be one of: {', '.join(KINDS)}.")
    if not isinstance(key, str) or not KEY_PATTERN.match(key.strip()):
        raise Rejected("key must be 1-60 letters, digits or . _ - / : # (no spaces).")
    key = key.strip()
    if op_no in (None, ""):
        return kind, key, None
    if kind != "route_operation":
        raise Rejected("op_no is only for a route operation.")
    if isinstance(op_no, bool):
        raise Rejected("op_no must be a whole number.")
    if isinstance(op_no, str):
        if not op_no.strip().isdigit():
            raise Rejected("op_no must be a whole number.")
        op_no = int(op_no.strip())
    if not isinstance(op_no, int) or not 1 <= op_no <= 99999:
        raise Rejected("op_no must be a whole number from 1 to 99999.")
    return kind, key, op_no


def target_filter(kind, key=None, op_no=None):
    """The Q for the links of one target. A route operation with an op_no also matches the links to the whole route
    (no op_no); without an op_no it matches the route and all its operations."""
    q = Q(target_kind=kind)
    if key is not None:
        q &= Q(target_key=key)
    if op_no is not None:
        q &= Q(op_no=op_no) | Q(op_no__isnull=True)
    return q


def add_link(document, kind, key, op_no=None, version=None, user=None, note=""):
    """One link row; the same link twice is a Conflict."""
    if version is not None and version.document_id != document.pk:
        raise Rejected("That version belongs to another document.")
    same = DocumentLink.objects.filter(document=document, target_kind=kind, target_key=key, op_no=op_no,
                                       version=version)
    if same.exists():
        raise Conflict("This link is already there.")
    return DocumentLink.objects.create(document=document, version=version, target_kind=kind, target_key=key,
                                       op_no=op_no, note=(note or "")[:200],
                                       created_by=user if user is not None and user.pk else None)


def latest_approved(document_versions):
    """The approved version with the highest number from a list of versions (None when none is approved)."""
    approved = [v for v in document_versions if v.status == "approved"]
    return max(approved, key=lambda v: v.version_no) if approved else None


def resolve_link(link, document_versions):
    """The version a link points to: its pinned version, else the latest approved one (None when none)."""
    if link.version_id:
        return next((v for v in document_versions if v.pk == link.version_id), link.version)
    return latest_approved(document_versions)


# ---------- the synthetic placeholder PDF (no PDF library: a minimal valid PDF written by hand) ----------

def _pdf_text(value):
    text = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(value))
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def placeholder_pdf(title, lines=()):
    """A one-page A4 PDF: the synthetic-document banner (top, and again at the foot), the title and a few lines.
    Plain PDF 1.4 with the standard Helvetica fonts - every reader opens it; the same input gives the same bytes."""
    ops = ["0.85 0.1 0.1 RG 2 w 36 36 523 770 re S",                       # a red frame
           "BT /F2 18 Tf 0.75 0.05 0.05 rg 56 770 Td (" + _pdf_text(SYNTHETIC_MARK) + ") Tj ET",
           "BT /F2 15 Tf 0 0 0 rg 56 720 Td (" + _pdf_text(title[:80]) + ") Tj ET"]
    y = 690
    for line in list(lines)[:30]:
        ops.append(f"BT /F1 11 Tf 0 0 0 rg 56 {y} Td (" + _pdf_text(str(line)[:95]) + ") Tj ET")
        y -= 18
    ops.append("BT /F1 9 Tf 0.4 0.4 0.4 rg 56 52 Td (" + _pdf_text(
        SYNTHETIC_MARK + " - not a real engineering or production document.") + ") Tj ET")
    stream = "\n".join(ops).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        b"<< /Title (" + _pdf_text(f"{title} - {SYNTHETIC_MARK}").encode("ascii") + b") /Producer (registry.py) >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def new_doc_no():
    """A free automatic document number DOC-000001 ... (for an upload without one)."""
    last = Document.objects.filter(doc_no__regex=r"^DOC-[0-9]{6}$").order_by("-doc_no").values_list("doc_no", flat=True)
    number = int(last[0][4:]) + 1 if last else 1
    while Document.objects.filter(doc_no=f"DOC-{number:06d}").exists():
        number += 1
    return f"DOC-{number:06d}"
