"""The Data Catalog page's connection (21-Dec): an admin pastes the catalog address and a read-only token on the page
(catalog_connection.py, /api/catalog/connection...). The token is kept encrypted, never shown again (only its last 4
characters), never in a reply, an error text, the audit log or a log line. The catalog server is a FAKE
(catalog_om._probe_get / _fetch are replaced) - no real server is called.
Run with:  python -m pytest -q portal/tests/test_catalog_connection.py
"""
import json
import logging

import pytest
from django.test import Client
from django.urls import reverse

from portal import catalog_connection, catalog_om
from portal.models import AuditLog, CatalogConnection

pytestmark = pytest.mark.django_db

TOKEN = "eyJbot-token-never-shown-WXYZ"
URL = "http://192.168.1.183:8591"


@pytest.fixture(autouse=True)
def fresh(settings):
    settings.OM_URL = ""
    settings.OM_API_TOKEN = ""
    catalog_om.clear_cache()
    yield
    catalog_om.clear_cache()


class Probe:
    """Stands in for catalog_om._probe_get: answers (status, body); keeps every call."""
    def __init__(self, status=200, body=None):
        self.status, self.body, self.calls = status, body if body is not None else {"data": [{}], "paging": {"total": 30}}, []

    def __call__(self, base, token, path, params):
        self.calls.append((base, token, path, params))
        if self.status is None:
            raise catalog_om.Unreachable(catalog_om.UNREACHABLE)
        return self.status, self.body


@pytest.fixture
def probe(monkeypatch):
    fake = Probe()
    monkeypatch.setattr(catalog_om, "_probe_get", fake)
    return fake


def post(client, name, data):
    return client.post(reverse(name), json.dumps(data), content_type="application/json")


def text(reply):
    return reply.content.decode("utf-8")


# ------------------------------------------------------------------ reading the state
def test_not_connected_by_default(client, user):
    client.force_login(user)
    r = client.get(reverse("api_catalog_connection"))
    assert r.status_code == 200
    assert r.json() == {"source": "none", "connected": False, "can_edit": False, "url": None, "token_hint": None,
                        "updated_at": None, "updated_by": None, "problem": None}


def test_env_settings_are_used_when_nothing_is_saved(client, staff, settings):
    settings.OM_URL, settings.OM_API_TOKEN = URL, TOKEN
    client.force_login(staff)
    body = client.get(reverse("api_catalog_connection")).json()
    assert body["source"] == "settings" and body["connected"] and body["can_edit"]
    assert body["url"] == URL and body["token_hint"] == "••••WXYZ"
    assert TOKEN not in json.dumps(body)


def test_a_normal_user_never_gets_the_address_or_hint(client, user, staff, probe):
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    client.force_login(user)
    body = client.get(reverse("api_catalog_connection")).json()
    assert body["connected"] and body["source"] == "page" and not body["can_edit"]
    assert body["url"] is None and body["token_hint"] is None and body["updated_by"] is None


def test_sign_in_needed(client):
    assert client.get(reverse("api_catalog_connection")).status_code == 401


# ------------------------------------------------------------------ only admins change it
@pytest.mark.parametrize("name", ["api_catalog_connection_test", "api_catalog_connection_save",
                                  "api_catalog_connection_remove"])
def test_changes_are_for_admins_only(client, user, probe, name):
    client.force_login(user)
    assert post(client, name, {"url": URL, "token": TOKEN}).status_code == 403
    assert not CatalogConnection.objects.exists() and probe.calls == []


def test_changes_need_the_csrf_token(staff, probe):
    client = Client(enforce_csrf_checks=True)
    client.force_login(staff)
    assert post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN}).status_code == 403
    assert not CatalogConnection.objects.exists()


# ------------------------------------------------------------------ test connection
def test_test_connection_works_and_saves_nothing(client, staff, probe):
    client.force_login(staff)
    r = post(client, "api_catalog_connection_test", {"url": URL + "/", "token": "Bearer " + TOKEN})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "state": "connected", "message": "Connected. The catalog has 30 tables.",
                        "tables": 30}
    assert probe.calls == [(URL + "/api/v1", TOKEN, "/tables", {"limit": 1})]   # "Bearer " and the "/" are dropped
    assert not CatalogConnection.objects.exists()


@pytest.mark.parametrize("status, state", [(401, "token_refused"), (403, "forbidden"), (500, "error"),
                                           (404, "unreachable"), (None, "unreachable")])
def test_test_connection_says_what_is_wrong(client, staff, probe, status, state):
    probe.status = status
    client.force_login(staff)
    body = post(client, "api_catalog_connection_test", {"url": URL, "token": TOKEN}).json()
    assert body["ok"] is False and body["state"] == state and body["message"]
    assert TOKEN not in json.dumps(body)


@pytest.mark.parametrize("url", ["", "192.168.1.183:8591", "ftp://x:21", "http://", "http://a b:1",
                                 "http://user:pw@host:8591", "http://h/" + "x" * 600])
def test_a_bad_address_is_refused(client, staff, probe, url):
    client.force_login(staff)
    r = post(client, "api_catalog_connection_test", {"url": url, "token": TOKEN})
    assert r.status_code == 400 and "http://" in r.json()["detail"]
    assert probe.calls == []


def test_no_token_at_all_is_refused(client, staff, probe):
    client.force_login(staff)
    r = post(client, "api_catalog_connection_test", {"url": URL, "token": "  "})
    assert r.status_code == 400 and r.json()["detail"] == catalog_connection.NO_TOKEN


def test_a_token_with_spaces_is_refused(client, staff, probe):
    client.force_login(staff)
    r = post(client, "api_catalog_connection_test", {"url": URL, "token": "abc def"})
    assert r.status_code == 400 and r.json()["detail"] == catalog_connection.BAD_TOKEN


def test_test_with_an_empty_token_uses_the_one_in_use(client, staff, probe, settings):
    settings.OM_URL, settings.OM_API_TOKEN = URL, TOKEN
    client.force_login(staff)
    assert post(client, "api_catalog_connection_test", {"url": URL, "token": ""}).json()["ok"]
    assert probe.calls[0][1] == TOKEN


def test_a_body_that_is_not_an_object_is_refused(client, staff, probe):
    client.force_login(staff)
    r = client.post(reverse("api_catalog_connection_test"), "[1]", content_type="application/json")
    assert r.status_code == 400


# ------------------------------------------------------------------ save and remove
def test_save_keeps_the_token_encrypted_and_the_catalog_uses_it(client, staff, probe):
    client.force_login(staff)
    r = post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] and body["source"] == "page" and body["connected"]
    assert body["token_hint"] == "••••WXYZ" and body["updated_by"] == "boss" and body["url"] == URL
    assert TOKEN not in text(r)
    row = CatalogConnection.objects.get()
    assert row.url == URL and TOKEN not in row.token and row.token_hint == "WXYZ"
    assert catalog_om.base_url() == URL + "/api/v1" and catalog_om._token() == TOKEN and catalog_om.connected()


def test_the_saved_connection_comes_before_env(client, staff, probe, settings):
    settings.OM_URL, settings.OM_API_TOKEN = "http://old.example:8585", "old-env-token-1234"
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    assert catalog_om.base_url() == URL + "/api/v1" and catalog_om._token() == TOKEN


def test_a_failed_check_saves_nothing(client, staff, probe):
    probe.status = 401
    client.force_login(staff)
    r = post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    assert r.status_code == 400 and r.json()["state"] == "token_refused"
    assert TOKEN not in text(r)
    assert not CatalogConnection.objects.exists()


def test_save_with_an_empty_token_keeps_the_saved_one(client, staff, probe):
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    r = post(client, "api_catalog_connection_save", {"url": "http://host.docker.internal:8591", "token": ""})
    assert r.status_code == 200
    assert catalog_om._token() == TOKEN and catalog_om.base_url() == "http://host.docker.internal:8591/api/v1"
    assert probe.calls[-1][1] == TOKEN


def test_remove_goes_back_to_env(client, staff, probe, settings):
    settings.OM_URL, settings.OM_API_TOKEN = "http://env.example:8591", "env-token-abcd"
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    body = post(client, "api_catalog_connection_remove", {}).json()
    assert body["source"] == "settings" and not CatalogConnection.objects.exists()
    assert catalog_om.base_url() == "http://env.example:8591/api/v1"


def test_audit_lines_never_hold_the_token(client, staff, probe):
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    post(client, "api_catalog_connection_remove", {})
    lines = list(AuditLog.objects.filter(action__startswith="catalog_").order_by("pk"))
    assert [a.action for a in lines] == ["catalog_connected", "catalog_disconnected"]
    assert lines[0].details == {"address": URL}
    assert all(TOKEN not in json.dumps(a.details) for a in lines)


def test_a_new_secret_key_asks_for_the_token_again(client, staff, probe, settings):
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    settings.SECRET_KEY = "a-different-secret-key-for-this-test-only-0123456789"
    catalog_om.clear_cache()
    client.force_login(staff)   # the new key also ends the old sign-in
    body = client.get(reverse("api_catalog_connection")).json()
    assert body["problem"] == catalog_connection.UNREADABLE and not body["connected"]
    assert not catalog_om.connected()


def test_the_page_reads_with_the_saved_connection(client, staff, probe, monkeypatch):
    seen = []

    def fetch(path, params):
        seen.append((catalog_om.base_url(), catalog_om._token(), path))
        return 401, None

    monkeypatch.setattr(catalog_om, "_fetch", fetch)
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    r = client.get(reverse("api_catalog_overview"))
    assert r.status_code == 503 and r.json()["state"] == "token_refused"
    assert seen and seen[0][:2] == (URL + "/api/v1", TOKEN)


def test_the_token_never_reaches_a_log_line(client, staff, probe, caplog):
    caplog.set_level(logging.DEBUG)
    probe.status = 500
    client.force_login(staff)
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    probe.status = 200
    post(client, "api_catalog_connection_save", {"url": URL, "token": TOKEN})
    assert TOKEN not in caplog.text
