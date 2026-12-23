"""The page assistant's saved chats (23-Dec) - its "History": each person's own, kept per page (models.PageChat).
The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, the CSRF token on a POST, JSON
errors). No AI call here. The Data Catalog's docked Chat tab keeps its own list (catalog_api.py /api/catalog/chats...).

GET  /api/page-help/chats              {"chats": [{id, key, page, page_title, title, updated_at}]} newest first
GET  /api/page-help/chats/<id>         the row + {messages: [{role, kind, text, mode?, link?, trace_link?, lineage?}],
                                        suggestions, chat_id}
POST /api/page-help/chats/save         {key, page, page_title, messages, suggestions, chat_id} -> the row
    key = the panel's own name for the chat (letters, digits, "-"; made with its first question): saving the same key
    again updates that chat, so a save that is sent twice never makes two. Its page and title (the first question)
    stay as first saved. 400: no key, an unknown page, no question yet, a bad field, a body over MAX_BODY_BYTES.
POST /api/page-help/chats/<id>/delete  {"deleted": true}

Another person's chat is "not found" (404). A user keeps the newest PageChat.KEPT chats, a chat its last MOST_MESSAGES
messages. A message keeps only what the panel shows: its text (assistant texts without demo words, as page_help's
replies) and its link - a data answer's rows are NOT kept (its link opens them on the Assistant). chat_id and the
/c/<id> links are left out on reading once that Assistant chat was deleted.
"""
import re

from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone

from . import page_help
from .api import _body, _error, api_view
from .catalog_api import CHAT_KINDS, CHAT_TEXT_CHARS, _chat_lineage, _chat_title
from .models import Conversation, PageChat

MAX_BODY_BYTES = 512 * 1024
LINK_CHARS = 500
_KEY = re.compile(r"[A-Za-z0-9-]{8,40}")
_CHAT_LINK = re.compile(r"/c/([0-9]{1,18})")
MODES = ("page", "data", "trace")
ROW = ("pk", "key", "page", "page_title", "title", "updated_at")   # never the messages: the list stays light


def _text(value, most):
    """A text cut to `most` characters, without half characters (a cut emoji), which the database refuses."""
    return value.strip()[:most].encode("utf-8", "ignore").decode("utf-8") if isinstance(value, str) else ""


def _messages(raw, page):
    if not isinstance(raw, list):
        raise page_help.BadRequest("messages must be a list.")
    kept = []
    for m in raw:
        kind = m.get("kind") if isinstance(m, dict) else None
        if not isinstance(kind, str) or kind not in CHAT_KINDS:
            continue
        text = _text(m.get("text"), CHAT_TEXT_CHARS)
        mode = m["mode"] if kind == "answer" and m.get("mode") in MODES else ""
        if kind != "question":   # only a page / trace answer keeps the page's basis words (page_help.BASIS_PAGES)
            text = page_help.no_demo_words(text, page if mode in ("page", "trace") else None)
        if not text:
            continue
        message = {"role": CHAT_KINDS[kind], "kind": kind, "text": text}
        if kind == "answer":
            link, trace = _text(m.get("link"), LINK_CHARS), _text(m.get("trace_link"), LINK_CHARS)
            lineage = _chat_lineage(m)
            message.update({k: v for k, v in (
                ("mode", mode), ("link", link if _CHAT_LINK.fullmatch(link) else ""),
                ("trace_link", trace if trace.startswith("/graph?") else ""), ("lineage", lineage)) if v})
        kept.append(message)
    return kept[-PageChat.MOST_MESSAGES:]


def _row(chat):
    return {"id": chat.pk, "key": chat.key, "page": chat.page, "page_title": chat.page_title, "title": chat.title,
            "updated_at": chat.updated_at.isoformat()}


def _own(request, pk):
    return get_object_or_404(PageChat, pk=pk, user=request.user)


def _still_there(user, ids):
    """Which of these Assistant chats are still the user's (not deleted)."""
    ids = {i for i in ids if i and 0 < i < 2 ** 63}   # a bigger number is no chat (and no database number)
    return set(Conversation.objects.visible().filter(user=user, pk__in=ids).values_list("pk", flat=True)) if ids else set()


@api_view(["GET"])
def chats(request):
    rows = PageChat.objects.filter(user=request.user).only(*ROW)[:PageChat.KEPT]
    return JsonResponse({"chats": [_row(c) for c in rows]})


@api_view(["GET"])
def chat(request, pk):
    c = _own(request, pk)
    linked = [int(_CHAT_LINK.fullmatch(m["link"]).group(1)) if m.get("link") else None for m in c.messages]
    there = _still_there(request.user, [c.assistant_chat, *linked])
    messages = [{k: v for k, v in m.items() if k != "link" or to in there} for m, to in zip(c.messages, linked)]
    return JsonResponse({**_row(c), "messages": messages, "suggestions": c.suggestions,
                         "chat_id": c.assistant_chat if c.assistant_chat in there else None})


@api_view(["POST"])
def save(request):
    if len(request.body or b"") > MAX_BODY_BYTES:
        return _error(400, "This chat is too long to save.")
    data = _body(request)
    if data is None:
        return _error(400, "Send the chat as a JSON object.")
    key, assistant_chat, raw = data.get("key"), data.get("chat_id"), data.get("suggestions")
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        return _error(400, "key must be 8 to 40 letters, digits or dashes.")
    if assistant_chat is not None and (isinstance(assistant_chat, bool) or not isinstance(assistant_chat, int)):
        return _error(400, "chat_id must be a chat number or null.")
    try:
        page = page_help.check_page(data.get("page"))
        messages = _messages(data.get("messages"), page)
    except page_help.BadRequest as exc:
        return _error(400, str(exc))
    if not any(m["kind"] == "question" for m in messages):
        return _error(400, "Nothing to save yet - ask a question first.")
    suggestions = [page_help.no_demo_words(_text(s, 200), page) for s in raw] if isinstance(raw, list) else []
    changes = {"messages": messages, "suggestions": [s for s in suggestions if s][:3], "updated_at": timezone.now(),
               "assistant_chat": assistant_chat if _still_there(request.user, [assistant_chat]) else None}
    c, made = PageChat.objects.update_or_create(
        user=request.user, key=key, defaults=changes,
        create_defaults={**changes, "page": page, "page_title": _text(data.get("page_title"), 120),
                         "title": _chat_title(messages)})
    if made:   # the oldest ones over the limit go
        extra = list(PageChat.objects.filter(user=request.user).values_list("pk", flat=True)[PageChat.KEPT:])
        if extra:
            PageChat.objects.filter(pk__in=extra).delete()
    return JsonResponse(_row(c))


@api_view(["POST"])
def delete(request, pk):
    _own(request, pk).delete()
    return JsonResponse({"deleted": True})
