"""The JSON API of the trace of the digital thread (19-Dec, graph_trace.py) - every signed-in user, GET only.

The same rules as api.py (api.api_view: 401 without a sign-in, 405 for another method, JSON errors, never an HTML
page) and the Knowledge graph's error mapping (api._graph_reply: 400 for a value it cannot use, 404 for an unknown
record, 503 with a friendly text when MySQL cannot be read now - never a 500). The reads are in graph_trace.py (its
module text has the reply shapes) - fixed SQL, read-only, no AI call, nothing written.

GET /api/graph/trace?start=claim:CLM-00683&direction=backward|forward[&hop=other_pumps&offset=10&limit=10]
        [&from=2026-09-01&to=2026-09-30]  (from / to: the period of a supplier or work centre start)
GET /api/graph/trace/rank?kind=supplier|work_centre|lot|defect|item&measure=nc|claim[&from=&to=&offset=&limit=]
GET /api/graph/trace/find?q=CLM-006[&limit=10]  (19-Dec, step 3: the ids that start with q, per start type - the
        Knowledge graph page's trace search box; "claim:CLM-006" looks only at claims)
"""
from . import graph_trace
from .api import _graph_reply, api_view


@api_view(["GET"])
def trace(request):
    """{start, direction, period, hops, path, summary, notes, as_of} (graph_trace.trace)."""
    get = request.GET
    return _graph_reply(lambda: graph_trace.trace(get.get("start", ""), get.get("direction", ""), get.get("hop"),
                                                  get.get("offset"), get.get("limit"), get.get("from"), get.get("to")))


@api_view(["GET"])
def rank(request):
    """{kind, measure, period, items, count, measured, unlinked, offset, limit, has_more, path, summary, as_of}."""
    get = request.GET
    return _graph_reply(lambda: graph_trace.rank(get.get("kind", ""), get.get("measure", ""), get.get("from"),
                                                 get.get("to"), get.get("offset"), get.get("limit")))


@api_view(["GET"])
def find(request):
    """{q, type, results [node], counts {type: n}, hint} (graph_trace.find)."""
    get = request.GET
    return _graph_reply(lambda: graph_trace.find(get.get("q", ""), get.get("limit")))
