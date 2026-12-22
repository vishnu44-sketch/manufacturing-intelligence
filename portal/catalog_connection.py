"""21-Dec: the Data Catalog page's connection - the OpenMetadata address and read-only bot token an admin pastes on the
page (models.CatalogConnection, one row), else OM_URL / OM_API_TOKEN of .env (nopsite/settings.py).

The token is kept ENCRYPTED in the app database (Fernet, key made from SECRET_KEY - a new SECRET_KEY makes the saved
token unreadable: the page then asks for it again). It is never logged, never in a reply or an error text; the page
only gets its last 4 characters. catalog_om.base_url() / _token() read current() - cached CACHE_SECS in this process
(clear_cache(); another web worker sees a change within CACHE_SECS).

current()            {"url", "token", "source": "page" | "settings" | "none"}
status(can_edit)     the page's view of it: {"source", "connected", "url" (admins only), "token_hint" (admins only),
                      "updated_at", "updated_by", "can_edit"}
check(url, token)    tries the address + token (catalog_om.probe) -> {"ok", "state", "message", "tables"}
save(url, token, user) / remove()
"""
import base64
import hashlib
import logging
import re
import threading
import time
import urllib.parse

from django.conf import settings

log = logging.getLogger(__name__)

CACHE_SECS = 15
URL_CHARS = 500
TOKEN_CHARS = 8000
PK = 1

BAD_URL = "Type the catalog address, starting with http:// or https:// (for example http://192.168.1.183:8591)."
NO_TOKEN = "Paste the read-only access token."
BAD_TOKEN = "The access token is too long or has spaces in it - copy it again from the catalog."
UNREADABLE = "The saved catalog token could not be read (the site's secret key changed) - paste the token again."

_cache = {}
_lock = threading.Lock()


class BadInput(Exception):
    """400: str() is the friendly text."""


def clear_cache():
    with _lock:
        _cache.clear()


def _fernet():
    from cryptography.fernet import Fernet
    secret = str(getattr(settings, "SECRET_KEY", "") or "")
    key = hashlib.sha256(b"mi-data-catalog-token\0" + secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _encrypt(token):
    return _fernet().encrypt(token.encode("utf-8")).decode("ascii")


def _decrypt(saved):
    from cryptography.fernet import InvalidToken
    try:
        return _fernet().decrypt(saved.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        log.warning("Catalog: the saved token could not be decrypted (the secret key changed?)")
        return None


def clean_url(url):
    """The address as typed, checked: http(s)://host[:port][/path]; BadInput otherwise."""
    url = str(url or "").strip().rstrip("/")
    parts = urllib.parse.urlsplit(url) if url else None
    if (not parts or parts.scheme not in ("http", "https") or not parts.hostname or len(url) > URL_CHARS
            or re.search(r"\s", url) or parts.username or parts.password):
        raise BadInput(BAD_URL)
    return url


def clean_token(token):
    """The token without a leading "Bearer "; '' when none was pasted; BadInput when it cannot be a token."""
    token = re.sub(r"^bearer\s+", "", str(token or "").strip(), flags=re.I)
    if token and (len(token) > TOKEN_CHARS or re.search(r"\s", token)):
        raise BadInput(BAD_TOKEN)
    return token


def _row():
    """The saved row or None (None also when the app database cannot be read - the page then uses .env)."""
    from .models import CatalogConnection
    try:
        return CatalogConnection.objects.filter(pk=PK).first()
    except Exception as exc:  # e.g. the app database is down, or a test without database access
        log.debug("Catalog: the saved connection could not be read (%s)", type(exc).__name__)
        return None


def _saved():
    """{"url", "token", "readable", "row"} of the saved connection, cached CACHE_SECS; None when nothing is saved."""
    now = time.monotonic()
    with _lock:
        hit = _cache.get("saved")
        if hit and now - hit[0] < CACHE_SECS:
            return hit[1]
    row = _row()
    saved = None
    if row is not None and row.url and row.token:
        token = _decrypt(row.token)
        saved = {"url": row.url, "token": token or "", "readable": token is not None, "row": row}
    with _lock:
        _cache["saved"] = (now, saved)
    return saved


def current():
    """The address and token the catalog client uses now: the page's saved ones, else .env's."""
    saved = _saved()
    if saved:
        return {"url": saved["url"], "token": saved["token"], "source": "page"}
    url = str(getattr(settings, "OM_URL", "") or "").strip()
    token = str(getattr(settings, "OM_API_TOKEN", "") or "").strip()
    if url or token:
        return {"url": url, "token": token, "source": "settings"}
    return {"url": "", "token": "", "source": "none"}


def _hint(token):
    return "••••" + token[-4:] if len(token) >= 8 else "••••"


def status(can_edit):
    saved = _saved()
    now = current()
    reply = {"source": now["source"], "connected": bool(now["url"] and now["token"]), "can_edit": bool(can_edit),
             "url": None, "token_hint": None, "updated_at": None, "updated_by": None, "problem": None}
    if saved and not saved["readable"]:
        reply["problem"] = UNREADABLE
    if can_edit:
        reply["url"] = now["url"] or None
        reply["token_hint"] = _hint(now["token"]) if now["token"] else None
        if saved:
            row = saved["row"]
            reply["updated_at"] = row.updated_at.isoformat() if row.updated_at else None
            reply["updated_by"] = row.updated_by.get_username() if row.updated_by else None
    return reply


def check(url, token):
    """Tries the address and token: {"ok", "state", "message", "tables"}. An empty token = the one in use now."""
    from . import catalog_om
    url = clean_url(url)
    token = clean_token(token) or clean_token(current()["token"])
    if not token:
        raise BadInput(NO_TOKEN)
    return catalog_om.probe(url, token)


def save(url, token, user):
    """Saves the address and token (an empty token keeps the one saved before) after a successful check().
    Returns the check's reply; nothing is saved when it is not ok."""
    from .models import CatalogConnection
    url = clean_url(url)
    token = clean_token(token)
    if not token:
        saved = _saved()
        token = saved["token"] if saved and saved["readable"] else ""
    if not token:
        raise BadInput(NO_TOKEN)
    result = check(url, token)
    if result["ok"]:
        CatalogConnection.objects.update_or_create(
            pk=PK, defaults={"url": url, "token": _encrypt(token), "token_hint": token[-4:] if len(token) >= 8 else "",
                             "updated_by": user if getattr(user, "pk", None) else None})
        _changed()
    return result


def remove():
    """Forgets the saved connection (the page then uses .env's OM_URL / OM_API_TOKEN, if any). True when one was saved."""
    from .models import CatalogConnection
    deleted, _ = CatalogConnection.objects.filter(pk=PK).delete()
    _changed()
    return bool(deleted)


def _changed():
    from . import catalog_om
    clear_cache()
    catalog_om.clear_cache()
