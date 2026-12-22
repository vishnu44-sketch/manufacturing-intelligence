"""22-Dec owner: the model pill of the Data Catalog chat - an administrator picks the AI model that answers (as on the
Assistant page: staff only, '' / 'auto' = the chain's own order, an unknown id is 400); anyone else's "model" is
ignored. The page call is faked (no AI call).
Run with:  python -m pytest -q portal/tests/test_page_help_model.py
"""
import json

import pytest
from django.urls import reverse

from portal import page_help

pytestmark = pytest.mark.django_db

CONTEXT = {"title": "Product Lifecycle", "stages": []}


@pytest.fixture
def asked(monkeypatch):
    seen = []

    def fake_call(page, context, turns, question, on_token=None, model=""):
        seen.append(model)
        if on_token:
            on_token("An answer.")
        return "An answer.", 12, False, "fake-model"
    monkeypatch.setattr(page_help, "_page_call", fake_call)
    return seen


def post(client, name, model):
    body = {"page": "lifecycle", "context": CONTEXT, "question": "What does this page show?", "model": model}
    return client.post(reverse(name), json.dumps(body), content_type="application/json")


@pytest.mark.parametrize("name", ["api_page_help_ask", "api_page_help_ask_stream"])
def test_an_administrator_picks_the_model(client, staff, asked, name):
    client.force_login(staff)
    r = post(client, name, "groq-backup")
    assert r.status_code == 200
    if name.endswith("stream"):
        b"".join(r.streaming_content)
    assert asked == ["groq-backup"]
    assert post(client, name, "no-such-model").status_code == 400


@pytest.mark.parametrize("name", ["api_page_help_ask", "api_page_help_ask_stream"])
def test_anyone_else_always_asks_with_auto(client, user, asked, name):
    client.force_login(user)
    r = post(client, name, "groq-backup")
    if name.endswith("stream"):
        b"".join(r.streaming_content)
    assert r.status_code == 200 and asked == [""]
    assert post(client, name, "no-such-model").status_code == 200    # ignored, not an error


def test_auto_is_the_chains_own_order(client, staff, asked):
    client.force_login(staff)
    post(client, "api_page_help_ask", "auto")
    post(client, "api_page_help_ask", "")
    assert asked == ["", ""]
