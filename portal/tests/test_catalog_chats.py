"""The Data Catalog's Chat tab - saved chats (21-Dec): New chat, the "Chats" list, open and delete
(/api/catalog/chats..., catalog_api.py, models.CatalogChat). Each person sees only their own; the Assistant's chats
(Conversation) are not touched. No AI call here.
Run with:  python -m pytest -q portal/tests/test_catalog_chats.py
"""
import json

import pytest
from django.urls import reverse

from portal.models import CatalogChat, Conversation

pytestmark = pytest.mark.django_db

MESSAGES = [
    {"id": 1, "role": "assistant", "kind": "greeting", "text": "You're looking at the Data Catalog.", "title": "Data Catalog"},
    {"id": 2, "role": "user", "kind": "question", "text": "Which rules failed and why?"},
    {"id": 3, "role": "assistant", "kind": "answer", "text": "4 rules have problems:\n- R002 - SLV_SALES_ORDERS: ...",
     "mode": "page"},
]


def post(client, name, data, **kwargs):
    return client.post(reverse(name, kwargs=kwargs or None), json.dumps(data), content_type="application/json")


def save(client, messages=MESSAGES, pk=None, suggestions=("What is R002?",)):
    return post(client, "api_catalog_chat_save", {"id": pk, "messages": messages, "suggestions": list(suggestions)})


def test_sign_in_needed(client):
    assert client.get(reverse("api_catalog_chats")).status_code == 401
    assert save(client).status_code == 401


def test_a_new_chat_is_saved_with_its_first_question_as_title(client, user):
    client.force_login(user)
    r = save(client)
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Which rules failed and why?" and body["questions"] == 1
    c = CatalogChat.objects.get()
    assert c.user == user and c.suggestions == ["What is R002?"]
    assert c.messages == [{"role": "assistant", "kind": "greeting", "text": "You're looking at the Data Catalog."},
                          {"role": "user", "kind": "question", "text": "Which rules failed and why?"},
                          {"role": "assistant", "kind": "answer", "text": MESSAGES[2]["text"]}]
    assert not Conversation.objects.exists()   # the Assistant's chats are not touched


def test_saving_again_updates_the_same_chat(client, user):
    client.force_login(user)
    pk = save(client).json()["id"]
    more = MESSAGES + [{"role": "user", "kind": "question", "text": "What is R002?"},
                       {"role": "assistant", "kind": "answer", "text": "R002 checks ship dates."}]
    r = save(client, more, pk=pk, suggestions=[])
    assert r.json()["id"] == pk and r.json()["questions"] == 2
    assert CatalogChat.objects.count() == 1 and len(CatalogChat.objects.get().messages) == 5


def test_the_list_and_one_chat(client, user):
    client.force_login(user)
    first = save(client).json()["id"]
    second = save(client, [{"kind": "question", "text": "Where does FCT_SALES come from?"}]).json()["id"]
    chats = client.get(reverse("api_catalog_chats")).json()["chats"]
    assert [c["id"] for c in chats] == [second, first]       # newest first
    one = client.get(reverse("api_catalog_chat", kwargs={"pk": first})).json()
    assert one["title"] == "Which rules failed and why?" and len(one["messages"]) == 3
    assert one["suggestions"] == ["What is R002?"]


def test_errors_and_empty_lines_are_not_saved_and_texts_are_cut(client, user):
    client.force_login(user)
    messages = [{"kind": "error", "text": "The AI is busy."}, {"kind": "question", "text": "  "},
                {"kind": "question", "text": "x" * 7000}, {"kind": "answer", "text": 5}, "junk"]
    save(client, messages)
    saved = CatalogChat.objects.get().messages
    assert [m["kind"] for m in saved] == ["question"] and len(saved[0]["text"]) == 6000
    assert CatalogChat.objects.get().title.endswith("…") and len(CatalogChat.objects.get().title) <= 80


def test_an_answer_keeps_its_lineage_drawing(client, user):
    client.force_login(user)
    messages = [MESSAGES[1], {**MESSAGES[2], "lineage": {"fqn": "svc.db.s.FCT_SALES", "name": "FCT_SALES"}},
                {"kind": "question", "text": "And X?", "lineage": {"fqn": "q.x"}},
                {"kind": "answer", "text": "No.", "lineage": {"fqn": 5}}]
    save(client, messages)
    saved = CatalogChat.objects.get().messages
    assert saved[1]["lineage"] == {"fqn": "svc.db.s.FCT_SALES", "name": "FCT_SALES"}
    assert "lineage" not in saved[2] and "lineage" not in saved[3]


def test_nothing_to_save_without_a_question(client, user):
    client.force_login(user)
    r = save(client, MESSAGES[:1])
    assert r.status_code == 400 and "ask a question first" in r.json()["detail"]
    assert save(client, "not a list").status_code == 400
    assert save(client, MESSAGES, pk="abc").status_code == 400
    assert not CatalogChat.objects.exists()


def test_another_persons_chat_is_not_found(client, user, other):
    client.force_login(other)
    theirs = save(client).json()["id"]
    client.force_login(user)
    assert client.get(reverse("api_catalog_chat", kwargs={"pk": theirs})).status_code == 404
    assert save(client, pk=theirs).status_code == 404
    assert post(client, "api_catalog_chat_delete", {}, pk=theirs).status_code == 404
    assert client.get(reverse("api_catalog_chats")).json()["chats"] == []
    assert CatalogChat.objects.get(pk=theirs).messages   # untouched


def test_delete(client, user):
    client.force_login(user)
    pk = save(client).json()["id"]
    assert post(client, "api_catalog_chat_delete", {}, pk=pk).json() == {"deleted": True}
    assert not CatalogChat.objects.exists()


def test_only_get_and_post(client, user):
    client.force_login(user)
    assert client.delete(reverse("api_catalog_chats")).status_code == 405
    assert client.get(reverse("api_catalog_chat_save")).status_code == 405
