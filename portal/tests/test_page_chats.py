"""The page assistant's History (23-Dec): saved chats per page (/api/page-help/chats..., page_chats_api.py,
models.PageChat) - save (one chat per key), list, open, delete, only the person's own, the limits, bad input, no demo
words, the links to a deleted Assistant chat. The Data Catalog's own list and the Assistant's chats are not touched.
No AI call here.
Run with:  python -m pytest -q portal/tests/test_page_chats.py
"""
import json

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from portal import page_chats_api
from portal.models import CatalogChat, Conversation, PageChat

pytestmark = pytest.mark.django_db

KEY = "a1b2c3d4e5f6a7b8"
GREETING = {"kind": "greeting", "text": "You're looking at Machine Maintenance."}
QUESTION = {"id": 2, "role": "user", "kind": "question", "text": "Which machine needs attention?"}
ANSWER = {"id": 3, "role": "assistant", "kind": "answer", "text": "CNC-07:\n- bearing wear", "mode": "page"}
MESSAGES = [GREETING, QUESTION, ANSWER]


def post(client, name, data, **kwargs):
    return client.post(reverse(name, kwargs=kwargs or None), json.dumps(data), content_type="application/json")


def save(client, messages=MESSAGES, key=KEY, **over):
    return post(client, "api_page_chat_save", {
        "key": key, "page": "maintenance", "page_title": "Machine Maintenance", "messages": messages,
        "suggestions": ["What about CNC-08?"], "chat_id": None, **over})


def listed(client):
    return client.get(reverse("api_page_chats")).json()["chats"]


def opened(client, pk):
    return client.get(reverse("api_page_chat", kwargs={"pk": pk}))


def test_sign_in_needed(client):
    assert client.get(reverse("api_page_chats")).status_code == 401
    assert opened(client, 1).status_code == 401
    assert save(client).status_code == 401
    assert post(client, "api_page_chat_delete", {}, pk=1).status_code == 401


def test_a_chat_is_saved_with_its_page_and_first_question(client, user):
    client.force_login(user)
    r = save(client)
    assert r.status_code == 200
    row = r.json()
    assert (row["title"], row["page"], row["page_title"], row["key"]) == (
        "Which machine needs attention?", "maintenance", "Machine Maintenance", KEY)
    c = PageChat.objects.get()
    assert c.user == user and c.suggestions == ["What about CNC-08?"]
    assert c.messages == [{"role": "assistant", "kind": "greeting", "text": GREETING["text"]},
                          {"role": "user", "kind": "question", "text": QUESTION["text"]},
                          {"role": "assistant", "kind": "answer", "text": ANSWER["text"], "mode": "page"}]
    assert not Conversation.objects.exists() and not CatalogChat.objects.exists()


def test_saving_the_same_key_updates_the_chat_and_keeps_its_title_and_page(client, user):
    client.force_login(user)
    pk = save(client).json()["id"]
    more = [{"kind": "question", "text": "And CNC-08?"}, {"kind": "answer", "text": "It runs well.", "mode": "page"}]
    r = save(client, more, page="cost", suggestions=[])
    assert r.json()["id"] == pk and r.json()["title"] == "Which machine needs attention?"
    c = PageChat.objects.get()
    assert (c.page, len(c.messages), c.suggestions) == ("maintenance", 2, [])


def test_list_newest_first_and_open(client, user):
    client.force_login(user)
    first = save(client).json()["id"]
    second = save(client, key="second-chat-1", page="graph").json()["id"]
    assert [c["id"] for c in listed(client)] == [second, first]
    assert "messages" not in listed(client)[0]
    save(client)                                     # continued: on top again
    assert [c["id"] for c in listed(client)] == [first, second]
    one = opened(client, first).json()
    assert len(one["messages"]) == 3 and one["suggestions"] == ["What about CNC-08?"] and one["chat_id"] is None


def test_another_persons_chat_is_not_found(client, user, other):
    client.force_login(other)
    theirs = save(client).json()["id"]
    client.force_login(user)
    assert listed(client) == []
    assert opened(client, theirs).status_code == 404
    assert post(client, "api_page_chat_delete", {}, pk=theirs).status_code == 404
    mine = save(client, [{"kind": "question", "text": "Mine"}]).json()["id"]    # the same key: a chat of my own
    assert mine != theirs
    assert PageChat.objects.get(pk=theirs).title == "Which machine needs attention?"


def test_delete(client, user):
    client.force_login(user)
    pk = save(client).json()["id"]
    assert post(client, "api_page_chat_delete", {}, pk=pk).json() == {"deleted": True}
    assert not PageChat.objects.exists()
    assert post(client, "api_page_chat_delete", {}, pk=pk).status_code == 404


def test_a_data_answer_keeps_its_link_not_its_rows(client, user, other):
    client.force_login(user)
    chat = Conversation.objects.create(user=user, title="Top customers")
    answer = {"kind": "answer", "mode": "data", "text": "Customer 1 bought most.", "link": f"/c/{chat.pk}",
              "rows": {"headers": ["Customer"], "rows": [["Customer 1"]]}, "records": [{"rule": "R1"}],
              "lineage": {"fqn": "a.b", "name": "b"}}
    pk = save(client, [QUESTION, answer], chat_id=chat.pk).json()["id"]
    one = opened(client, pk).json()
    assert one["chat_id"] == chat.pk
    assert one["messages"][1] == {"role": "assistant", "kind": "answer", "mode": "data", "text": "Customer 1 bought most.",
                                  "link": f"/c/{chat.pk}", "lineage": {"fqn": "a.b", "name": "b"}}
    chat.deleted_at = timezone.now()                 # the Assistant chat was deleted: no dead link, no 404 on asking
    chat.save()
    one = opened(client, pk).json()
    assert one["chat_id"] is None and "link" not in one["messages"][1]
    theirs = Conversation.objects.create(user=other, title="Theirs")
    save(client, [QUESTION], chat_id=theirs.pk)
    assert PageChat.objects.get().assistant_chat is None


def test_only_links_of_the_app_are_kept(client, user):
    client.force_login(user)
    save(client, [QUESTION, {**ANSWER, "link": "https://elsewhere.example/c/1", "trace_link": "javascript:alert(1)"},
                  {**ANSWER, "mode": "trace", "trace_link": "/graph?trace=claim:CLM-1&dir=forward", "link": "/c/1/../x"}])
    _, first, second = PageChat.objects.get().messages
    assert "link" not in first and "trace_link" not in first
    assert second["trace_link"] == "/graph?trace=claim:CLM-1&dir=forward" and "link" not in second


def test_no_demo_words_and_the_lifecycle_keeps_its_basis_words(client, user):
    client.force_login(user)
    answers = [QUESTION, {**ANSWER, "text": "3 simulated orders are late."},
               {**ANSWER, "mode": "data", "text": "4 simulated orders are open."}]
    save(client, answers, suggestions=["How many simulated orders are late?"])
    save(client, answers, key="lifecycle-chat", page="lifecycle")
    life, plain = PageChat.objects.all()
    assert "simulated" not in json.dumps([plain.messages, plain.suggestions]).lower()
    assert life.messages[1]["text"] == "3 simulated orders are late."
    assert "simulated" not in life.messages[2]["text"]           # a data answer is the Assistant's: cleaned everywhere


def test_errors_and_junk_are_left_out_and_texts_are_cut(client, user):
    client.force_login(user)
    save(client, [{"kind": "error", "text": "Busy."}, {"kind": ["x"], "text": "x"}, "junk", {"kind": "answer", "text": 5},
                  {"kind": "question", "text": "x" * 7000}, {"kind": "question", "text": "half \ud83d"}],
         suggestions=["a", 5, "", "b", "c", "d"], page_title="T" * 500)
    c = PageChat.objects.get()
    assert [len(m["text"]) for m in c.messages] == [6000, 5]
    assert len(c.title) <= 80 and len(c.page_title) == 120 and c.suggestions == ["a", "b", "c"]


def test_the_message_and_chat_limits(client, user, other, monkeypatch):
    monkeypatch.setattr(PageChat, "KEPT", 3)
    client.force_login(other)
    save(client)
    client.force_login(user)
    save(client, [{"kind": "question", "text": f"q{i}"} for i in range(80)], key="chat-number-0")
    assert len(PageChat.objects.get(user=user).messages) == PageChat.MOST_MESSAGES
    for i in range(1, 5):
        save(client, key=f"chat-number-{i}")
    assert [c["key"] for c in listed(client)] == ["chat-number-4", "chat-number-3", "chat-number-2"]
    assert PageChat.objects.filter(user=user).count() == 3 and PageChat.objects.filter(user=other).count() == 1


def test_bad_input(client, user):
    client.force_login(user)
    assert client.post(reverse("api_page_chat_save"), "[1]", content_type="application/json").status_code == 400
    r = save(client, [GREETING])
    assert r.status_code == 400 and "ask a question first" in r.json()["detail"]
    for bad in ({"messages": "no list"}, {"key": None}, {"key": "x"}, {"key": "../../../etc"}, {"page": "nope"},
                {"page": None}, {"chat_id": "12"}, {"chat_id": True}, {"page_title": "x" * page_chats_api.MAX_BODY_BYTES}):
        assert save(client, **bad).status_code == 400, bad
    assert save(client, chat_id=10 ** 30).status_code == 200      # no such chat: saved without it
    assert PageChat.objects.get().assistant_chat is None


def test_methods_and_csrf(client, user):
    client.force_login(user)
    assert client.delete(reverse("api_page_chats")).status_code == 405
    assert client.get(reverse("api_page_chat_save")).status_code == 405
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user)
    assert save(strict).status_code == 403
