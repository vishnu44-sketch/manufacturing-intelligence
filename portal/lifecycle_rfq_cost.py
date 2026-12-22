"""22-Dec (owner's request, item 1): the RFQ cost estimate of the Product Lifecycle page - clicking the RFQ stage opens
a popup with the COST ESTIMATE of the RFQs built from the STEP files the Cost Estimator holds, with the SAME rule and
model as the Cost Estimator page (never a second formula):

- a finished product -> its parts with a STEP file: the Cost Estimator's parts (CadPart, the newest revision per item
  code, with its STEP file, geometry, material grade and route) and their "Used in" link (cost_links.links: the
  manufacturing BOM walk of the material plan, qty_per_unit = gross per finished unit, with scrap);
- one part on one RFQ line: batch = ceil(RFQ qty x qty per unit); cost.estimate (the costing rule: material = raw stock
  weight x INR/kg, each operation's setup / batch + run minutes at its hourly rate, paise rounding) with the part's
  own material rate, route and geometry - exactly what /api/cost/estimate gives for that part and batch; at the RFQ /
  line level also the STEP-based ML model's machining (cost.model_prediction) with its held-out error as the range;
- a line's estimate = the sum over its STEP parts of the batch totals ("estimated": direct material + machining of
  the machined STEP parts only - bought-out parts, assembly, overheads and margin are not in it).
A product whose BOM holds no part with a STEP file (or that has no manufacturing BOM) is "Data unavailable - <reason>",
never 0. Read-only: fixed SQL through warehouse.run_select_params (sim_rfqs, dim_customers, dim_products), the app
database for the Cost Estimator's parts / rates / routes; no AI call, nothing written (no CostEstimate row is saved).

GET /api/lifecycle/v2/rfq-cost?{scope}[&status=Won|Lost|Open|No quote][&rfq=RFQ-..[&rfq_line=N]]
  scope = the Lifecycle scope (lifecycle_v2.parse_scope: product= | line= | so=[&fy=], from=, to=)
reply = {"ready", "error", "level": "scope" | "rfq" | "rfq_line", "scope" (lifecycle_v2._scope_reply), "as_of",
         "status": the filter or null, "basis_labels",
         "model": {"label", "trained_at", "mae_inr_per_part", "mae_pct", "basis": "predicted"} | null,
         "kpis": [kpi (lifecycle_v2.kpi shape)],
         "charts": [{"key", "type": "donut" | "bars", "title", "unit", "basis", ... "keys": [click target per category]}],
         "rfqs": [{"rfq_no", "enquiry_date", "status", "customer", "lines", "products", "qty", "quoted_value",
                   "estimate", "covered_lines", "basis", "unavailable"}]           (level scope)
         "rfq": {"rfq_no", "enquiry_date", "quote_no", "quote_date", "status", "lost_reason", "decision_date",
                 "so_number", "customer", "lines": [line]} | null                    (levels rfq / rfq_line)
             line = {"line_no", "product_code", "description", "qty", "quoted_unit_price", "quoted_value",
                     "assumed_unit_cost", "estimate": estimate}
             estimate = {"ok", "basis", "unavailable": reason | null, "total", "per_unit", "material", "machining",
                         "heads": [{"label", "value"}], "parts": [part], "ml": {"machining", "low", "high", "total",
                         "basis": "predicted"} | null}
             part = {"code", "description", "drawing_no", "revision", "step_file", "material_grade", "route",
                     "qty_per_unit", "batch", "per_part", "batch_total", "material", "machining", "heads", "missing",
                     "ml": {"machining_per_part", "mae_inr_per_part", "low", "high", "label", "note"} | null}
         "line": line | null                                                     (level rfq_line)
         "unavailable": [{"reason", "lines", "products"}],
         "drill": {"up": {"label", "params"} | null, "across": [{"label", "sub", "stage" | null, "params"}],
                   "through": [{"label", "href", "page", "record_id"}]},
         "notes": [str], "source": {"tables", "as_of"}}
costing_chart(sc, rfq_rows) - the To Be Costing popup's "Cost composition" when no production-order cost exists (the
owner's 22-Dec feedback): the BOM material cost by item type (bom.explosion, standard costs of the BOM items -
simulated) + the machining of the STEP parts (this module, estimated), or the quote's own cost when no BOM exists;
None only when nothing exists.
"""
import logging
import math
import re
import threading
import time

from . import cost, cost_api, cost_links, production
from . import lifecycle_v2 as v2
from . import lifecycle_v2_sql as q
from .lifecycle import BadRequest, NotFound, Unavailable
from .rag import warehouse

log = logging.getLogger(__name__)

CACHE_SECONDS = 300
MAX_ROWS = 150_000          # the (product, status, qty) groups of all RFQs: ~56 k on the full data
RECENT_RFQS = 12            # the RFQs listed at the scope level
TOP = 10                    # bars in a "by product" / "by part" chart
STATUSES = ("Won", "Lost", "Open", "No quote")
RFQ_NO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
LINE_NO = re.compile(r"\d{1,3}")
BAD_STATUS = "Choose status=Won, Lost, Open or No quote."
BAD_RFQ = "An RFQ number is up to 40 letters, digits or - . _ /."
BAD_LINE = "rfq_line is a line number (1 - 999) and needs rfq=."
NO_RFQ = "There is no RFQ {value}."
NO_LINE = "RFQ {rfq} has no line {line}."
NO_BOM = "no manufacturing bill of materials for this product"
NO_STEP = "no part of this product's bill of materials has a STEP file"
NO_BOM_READ = "the bill of materials can't be read right now"
ZERO_QTY = "the RFQ quantity is 0"
NOT_COSTED = "its STEP parts miss costing inputs"
COVER_NOTE = ("The estimate covers the machined parts with a STEP file (direct material + machining by the Cost "
              "Estimator's costing rule, the same numbers as the Cost Estimator page); bought-out parts, assembly, "
              "overheads and margin are not in it.")
BATCH_NOTE = "Batch per part = RFQ quantity x the part's quantity per finished unit (from the bill of materials)."
ML_NOTE = "The ML range = the STEP-based model's machining +/- its held-out error per part."
COMPOSITION_FIELDS = ["production-order cost per unit", "assembly labour", "machining of parts without a STEP file",
                      "outside processing cost", "quality cost", "freight cost"]

GROUPS_SQL = ("SELECT r.product_code AS code, r.status AS status, r.qty AS qty, COUNT(*) AS n, "
              "SUM(CASE WHEN r.quote_no IS NOT NULL THEN r.qty * r.quoted_unit_price_inr ELSE 0 END) AS quoted, "
              "SUM(CASE WHEN r.estimated_unit_cost_inr IS NOT NULL THEN r.qty * r.estimated_unit_cost_inr ELSE 0 END)"
              " AS assumed FROM sim_rfqs r WHERE {scope}{dates}{status} GROUP BY r.product_code, r.status, r.qty")
COUNT_SQL = "SELECT COUNT(DISTINCT r.rfq_no) AS rfqs FROM sim_rfqs r WHERE {scope}{dates}{status}"
RECENT_SQL = ("SELECT r.rfq_no, r.rfq_line_no, r.enquiry_date, r.status, r.customer_id, c.customer_code, "
              "c.customer_name, r.product_code, r.qty, r.quoted_unit_price_inr, r.quote_no FROM sim_rfqs r "
              "LEFT JOIN dim_customers c ON c.customer_id = r.customer_id WHERE {scope}{dates}{status} "
              "ORDER BY r.enquiry_date DESC, r.rfq_no DESC, r.rfq_line_no LIMIT %s")
RFQ_SQL = ("SELECT r.rfq_no, r.rfq_line_no, r.enquiry_date, r.quote_no, r.quote_date, r.status, r.lost_reason, "
           "r.decision_date, r.so_number, r.customer_id, c.customer_code, c.customer_name, r.product_code, r.qty, "
           "r.quoted_unit_price_inr, r.estimated_unit_cost_inr, r.cost_basis FROM sim_rfqs r "
           "LEFT JOIN dim_customers c ON c.customer_id = r.customer_id WHERE r.rfq_no = %s ORDER BY r.rfq_line_no")
PRODUCTS_SQL = "SELECT product_code, product_description FROM dim_products WHERE product_code IN ({marks})"
AVG_QTY_SQL = "SELECT AVG(r.qty) AS qty FROM sim_rfqs r WHERE r.product_code = %s AND r.qty > 0"

_cache = {}
_lock = threading.Lock()


def clear_cache():
    """Forget the kept replies (tests; new records show at once)."""
    with _lock:
        _cache.clear()


def _cached(key, make):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = make()
    with _lock:
        _cache[key] = (now, value)
    return value


def _read(sql, params=(), max_rows=MAX_ROWS):
    """([{column: value}], truncated) of one fixed SELECT, read-only. MySQL down / refused -> Unavailable."""
    try:
        result = warehouse.run_select_params(sql, list(params), max_rows)
    except (warehouse.WarehouseUnavailable, warehouse.QueryError) as exc:
        log.warning("Lifecycle RFQ cost: the records could not be read: %s", exc)
        raise Unavailable(q.MYSQL_DOWN) from exc
    rows = [{c.lower(): production._plain(v) for c, v in zip(result["columns"], row)} for row in result["rows"]]
    return rows, bool(result.get("truncated"))


def _money(value):
    return None if value is None else round(float(value), 2)


def _text(value):
    return "" if value is None else str(value).strip()


# ---------------------------------------------------------------------------------------------- the Cost Estimator

def cost_parts():
    """{ITEM CODE: part} of the Cost Estimator's parts - the newest drawing revision per item code (as
    /api/cost/estimate picks a part by its code), with its material rate, route operations and geometry."""
    from .models import CadPart
    rates = cost_api._current_rates()
    out = {}
    for part in CadPart.objects.select_related("route").prefetch_related("route__operations") \
            .order_by("product_code", "-revision", "-pk"):
        code = _text(part.product_code).upper()
        if not code or code in out:
            continue
        rate = rates.get((part.material_grade or "").upper()) if part.material_grade else None
        route = part.route
        out[code] = {
            "code": part.product_code, "part_id": part.pk,
            "description": cost_api._shown(part.description) or part.description,
            "drawing_no": part.drawing_no, "revision": part.revision, "grade": part.material_grade or "",
            "step_file": part.step_file.name.rsplit("/", 1)[-1] if part.step_file else None,
            "material": ({"grade": rate.grade, "density_g_cm3": rate.density_g_cm3, "inr_per_kg": rate.inr_per_kg}
                         if rate else None),
            "operations": [cost_api._operation(op) for op in route.operations.all()] if route else [],
            "route": route.name if route else "", "family": route.part_family if route else "",
            "geometry": cost_api._geometry(part)}
    return out


def _part_estimate(part, batch, memo):
    """cost.estimate of one part for one batch - the same call /api/cost/estimate makes (memo: one per request)."""
    key = (part["part_id"], batch)
    if key not in memo:
        geometry = part["geometry"]
        memo[key] = cost.estimate(part["material"], part["operations"], batch, geometry.get("stock_weight_kg"),
                                  geometry.get("volume_mm3"), grade=part["grade"])
    return memo[key]


def _part_ml(part, batch):
    """The STEP-based model's machining per part (cost.model_prediction), as on the Cost Estimator page, or None."""
    try:
        found = cost.model_prediction(cost.model_features(part["geometry"], part["grade"], part["family"], batch),
                                      part["grade"], part["family"])
    except Exception:       # noqa: BLE001 - a model file that can't be read never breaks the popup
        log.exception("Lifecycle RFQ cost: the machining model failed")
        return None
    if not found:
        return None
    value, mae = found.get("machining_per_part"), found.get("mae_inr_per_part")
    return {"label": found.get("label") or cost.ML_LABEL, "machining_per_part": value, "mae_inr_per_part": mae,
            "low": _money(max(value - mae, 0.0)) if value is not None and mae is not None else None,
            "high": _money(value + mae) if value is not None and mae is not None else None,
            "note": cost_api._shown(found.get("note"))}


def step_links():
    """(ok, {FINISHED PRODUCT: [(part code, qty per finished unit)]}, {made items with a BOM} | None, parts)."""
    parts = cost_parts()
    stepped = [code for code, p in parts.items() if p["step_file"]]
    found = cost_links.links(stepped) if stepped else {}
    if any((link.get("used_in") or {}).get("status") == "unavailable" for link in found.values()):
        return False, {}, None, parts
    by_product = {}
    for code in stepped:
        for product in (found.get(code) or {}).get("used_in", {}).get("products") or []:
            fg = _text(product.get("product_code")).upper()
            if fg:
                by_product.setdefault(fg, []).append((code, float(product.get("qty_per_unit") or 0)))
    parents = None
    try:      # which products have a manufacturing BOM at all (the reason of "no STEP part"); cost_links keeps it
        ok, bom = cost_links._cached(("bom",), cost_links._read_bom)
        parents = {str(k).upper() for k in bom["boms"]} if ok else None
    except Exception:       # noqa: BLE001
        parents = None
    return True, by_product, parents, parts


def line_estimate(code, qty, links, memo, with_ml=False):
    """The STEP-part estimate of one RFQ line (product code, quantity) - see the module text."""
    ok_links, by_product, parents, parts = links
    code = _text(code).upper()
    qty = float(qty or 0)
    reply = {"ok": False, "basis": "missing", "unavailable": None, "total": None, "per_unit": None, "material": None,
             "machining": None, "heads": [], "parts": [], "ml": None}
    if not ok_links:
        reply["unavailable"] = NO_BOM_READ
        return reply
    entries = by_product.get(code) or []
    if not entries:
        reply["unavailable"] = NO_BOM if parents is not None and code not in parents else NO_STEP
        return reply
    if qty <= 0:
        reply["unavailable"] = ZERO_QTY
        return reply
    heads, total, material, ml_machining, ml_low, ml_high, ml_all = {}, 0.0, 0.0, 0.0, 0.0, 0.0, with_ml
    for part_code, per_unit in sorted(entries):
        part = parts[part_code]
        batch = max(1, math.ceil(qty * per_unit - 1e-9))
        est = _part_estimate(part, batch, memo)
        row = {"code": part["code"], "description": part["description"], "drawing_no": part["drawing_no"],
               "revision": part["revision"], "step_file": part["step_file"], "material_grade": part["grade"],
               "route": part["route"], "qty_per_unit": round(per_unit, 4), "batch": batch, "per_part": None,
               "batch_total": None, "material": None, "machining": None, "heads": [], "missing": est["missing"],
               "ml": None}
        if est["ok"]:
            mat = _money(est["material"]["cost_per_part"] * batch)
            ops = [(op["operation"] or f"Operation {op['seq']}", _money(op["cost_per_part"] * batch))
                   for op in est["operations"]]
            row.update(per_part=est["total_per_part"], batch_total=_money(est["batch_total"]), material=mat,
                       machining=_money(est["machining_per_part"] * batch),
                       heads=[{"label": "Material", "value": mat}] + [{"label": k, "value": v} for k, v in ops])
            total += row["batch_total"]
            material += mat
            heads["Material"] = heads.get("Material", 0.0) + mat
            for label, value in ops:
                heads[label] = heads.get(label, 0.0) + value
            if with_ml:
                row["ml"] = _part_ml(part, batch)
                ml = row["ml"] or {}
                if ml.get("machining_per_part") is None:
                    ml_all = False
                else:
                    ml_machining += ml["machining_per_part"] * batch
                    ml_low += (ml["low"] if ml["low"] is not None else ml["machining_per_part"]) * batch
                    ml_high += (ml["high"] if ml["high"] is not None else ml["machining_per_part"]) * batch
        reply["parts"].append(row)
    if not any(p["batch_total"] is not None for p in reply["parts"]):
        reply["unavailable"] = NOT_COSTED
        return reply
    reply.update(ok=True, basis="estimated", total=_money(total), per_unit=_money(total / qty),
                 material=_money(material), machining=_money(total - material),
                 heads=[{"label": k, "value": _money(v)} for k, v in heads.items()])
    if with_ml and ml_all:
        reply["ml"] = {"basis": "predicted", "machining": _money(ml_machining), "low": _money(material + ml_low),
                       "high": _money(material + ml_high), "total": _money(material + ml_machining)}
    return reply


# ---------------------------------------------------------------------------------------------- the request

def _status(params):
    text = (params.get("status", "") or "").strip().lower()
    if not text or text == "all":
        return None
    for s in STATUSES:
        if s.lower() == text:
            return s
    raise BadRequest(BAD_STATUS)


def _where(sc, status):
    """(scope + dates + status SQL pieces, parameters) of the sim_rfqs reads (alias r)."""
    scope_sql, keys = q._filter("rfq", sc["level"])
    dates_sql, dates = q._date_sql("r.enquiry_date", sc)
    params = [sc["keys"][k] for k in keys] + list(dates)
    status_sql = ""
    if status:
        status_sql = " AND r.status = %s"
        params.append(status)
    return {"scope": scope_sql, "dates": dates_sql, "status": status_sql}, params


def _descriptions(codes):
    codes = sorted({_text(c).upper() for c in codes if _text(c)})
    if not codes:
        return {}
    rows, _ = _read(PRODUCTS_SQL.format(marks=", ".join(["%s"] * len(codes))), codes, len(codes) + 5)
    return {_text(r["product_code"]).upper(): _text(r["product_description"]) for r in rows}


def _customer(r):
    code, name = _text(r.get("customer_code")), _text(r.get("customer_name"))
    return {"id": int(v2._n(r.get("customer_id"))) if r.get("customer_id") is not None else None,
            "code": code or None, "name": name or None}


def _model():
    summary = cost_api._model_summary()
    if not summary:
        return None
    return {"label": summary.get("label") or cost.ML_LABEL, "trained_at": summary.get("trained_at"),
            "mae_inr_per_part": summary.get("mae_inr_per_part"), "mae_pct": summary.get("mae_pct"),
            "retrain_needed": bool(summary.get("retrain_needed")), "basis": "predicted"}


def _bars(key, title, unit, basis, categories, series, keys=None, stacked=False, horizontal=False):
    return {"key": key, "type": "bars", "title": title, "unit": unit, "basis": basis, "categories": list(categories),
            "series": series, "stacked": stacked, "horizontal": horizontal, "keys": list(keys or categories)}


def _donut(key, title, heads):
    slices = [h for h in heads if h.get("value")]
    if not slices:
        return None
    return {"key": key, "type": "donut", "title": title, "unit": "inr", "basis": "estimated",
            "slices": [{"label": h["label"], "value": h["value"], "basis": "estimated"} for h in slices],
            "total": _money(sum(h["value"] for h in slices))}


def _cost_link(code):
    return {"label": f"Cost Estimator: {code}", "href": v2.href("cost", part=code), "page": "cost", "record_id": code}


def rfq_cost(params):
    """The /api/lifecycle/v2/rfq-cost reply."""
    sc = v2.parse_scope(params)
    status = _status(params)
    rfq_no = (params.get("rfq", "") or "").strip().upper()
    if rfq_no and not RFQ_NO.fullmatch(rfq_no):
        raise BadRequest(BAD_RFQ)
    line_text = (params.get("rfq_line", "") or "").strip()
    if line_text and (not rfq_no or not LINE_NO.fullmatch(line_text) or int(line_text) < 1):
        raise BadRequest(BAD_LINE)
    key = (v2._key(sc), status, rfq_no, line_text)
    return _cached(key, lambda: _make(sc, status, rfq_no, int(line_text) if line_text else None))


def _base(sc, level, status):
    return {"ready": True, "error": None, "level": level, "scope": v2._scope_reply(sc), "as_of": v2._iso(q.as_of()),
            "status": status, "basis_labels": dict(v2.BASIS_LABELS), "model": _model(), "kpis": [], "charts": [],
            "rfqs": [], "rfq": None, "line": None, "unavailable": [],
            "drill": {"up": None, "across": [], "through": []},
            "notes": [COVER_NOTE, BATCH_NOTE], "source": {"tables": ["sim_rfqs", "dim_customers", "dim_products",
                                                                     "sim_bom_headers", "sim_mbom_lines"],
                                                          "as_of": None}}


def _make(sc, status, rfq_no, line_no):
    if "sim_rfqs" not in q.tables():
        reply = _base(sc, "scope", status)
        reply["kpis"] = [v2.kpi("rfqs", "RFQs", None, "count", "missing",
                                miss=v2.missing("The RFQ records (sim_rfqs) are not in the warehouse.", ["RFQ lines"]))]
        reply["unavailable"] = [{"reason": "the RFQ records are not in the warehouse", "lines": 0, "products": 0}]
        return reply
    links = step_links()
    if rfq_no:
        return _rfq_level(sc, status, rfq_no, line_no, links)
    return _scope_level(sc, status, links)


# ---------------------------------------------------------------------------------------------- level: the scope

def _scope_level(sc, status, links):
    reply = _base(sc, "scope", status)
    reply["source"]["as_of"] = reply["as_of"]
    pieces, params = _where(sc, status)
    groups, truncated = _read(GROUPS_SQL.format(**pieces), params)
    count_rows, _ = _read(COUNT_SQL.format(**pieces), params, 2)
    rfqs = int(v2._n((count_rows or [{}])[0].get("rfqs")))
    memo, per_line = {}, {}
    lines = covered = 0
    qty_covered = quoted = quoted_covered = est_total = 0.0
    heads, by_product, by_status, by_part, gaps = {}, {}, {}, {}, {}
    for g in groups:
        code, qty, n = _text(g.get("code")).upper(), v2._n(g.get("qty")), int(v2._n(g.get("n")))
        lines += n
        quoted += v2._n(g.get("quoted"))
        if (code, qty) not in per_line:
            per_line[(code, qty)] = line_estimate(code, qty, links, memo)
        est = per_line[(code, qty)]
        if not est["ok"]:
            gap = gaps.setdefault(est["unavailable"], {"lines": 0, "products": set()})
            gap["lines"] += n
            gap["products"].add(code)
            continue
        covered += n
        qty_covered += qty * n
        quoted_covered += v2._n(g.get("quoted"))
        est_total += est["total"] * n
        for h in est["heads"]:
            heads[h["label"]] = heads.get(h["label"], 0.0) + h["value"] * n
        p = by_product.setdefault(code, {"estimate": 0.0, "lines": 0})
        p["estimate"] += est["total"] * n
        p["lines"] += n
        by_status[g.get("status")] = by_status.get(g.get("status"), 0.0) + est["total"] * n
        for part in est["parts"]:
            if part["batch_total"] is not None:
                by_part[part["code"]] = by_part.get(part["code"], 0.0) + part["batch_total"] * n
    products_covered = len(by_product)
    none = v2.missing("No RFQ line in this scope has a product with a STEP part.",
                      ["STEP file of a part in the product's bill of materials"])
    reply["kpis"] = [
        v2.kpi("rfqs", "RFQs", rfqs if lines else None, "count", "simulated", f"{v2._count(lines)} RFQ lines",
               miss=v2.missing(f"No RFQ records for {sc['words']}.", ["RFQ lines"])),
        v2.kpi("covered", "RFQ lines with a STEP estimate", covered if lines else None, "count", "estimated",
               f"{v2._count(products_covered)} products with STEP parts",
               miss=v2.missing(f"No RFQ records for {sc['words']}.", ["RFQ lines"])),
        v2.kpi("coverage", "Coverage", v2._pct(covered, lines), "pct", "estimated",
               f"{v2._count(covered)} of {v2._count(lines)} lines",
               miss=v2.missing(f"No RFQ records for {sc['words']}.", ["RFQ lines"])),
        v2.kpi("estimate", "Estimated STEP-part cost", est_total if covered else None, "inr", "estimated",
               "material + machining of the STEP parts, all covered lines", miss=none),
        v2.kpi("per_unit", "Average STEP-part cost per unit", est_total / qty_covered if qty_covered else None,
               "inr", "estimated", f"over {v2.fmt(qty_covered, 'qty')} units asked for", miss=none),
        v2.kpi("share", "STEP-part cost / quoted value", v2._pct(est_total, quoted_covered) if covered else None,
               "pct", "estimated", f"quoted value of the covered lines {v2.inr_short(quoted_covered)}", miss=none)]
    reply["unavailable"] = [{"reason": k, "lines": v["lines"], "products": len(v["products"])}
                            for k, v in sorted(gaps.items(), key=lambda kv: -kv[1]["lines"])]
    if truncated:
        reply["notes"].append("Only the first RFQ groups were read; narrow the date range for the complete figures.")
    charts = [_donut("heads", "Cost heads of the STEP parts",
                     [{"label": k, "value": _money(v)} for k, v in sorted(heads.items(), key=lambda kv: -kv[1])])]
    top = sorted(by_product.items(), key=lambda kv: (-kv[1]["estimate"], kv[0]))[:TOP]
    if top and sc["level"] == "all":
        charts.append(_bars("products", "Estimate by product (top 10) - click a bar for its RFQs", "inr", "estimated",
                            [c for c, _ in top], [{"name": "STEP-part estimate", "basis": "estimated",
                                                   "values": [_money(v["estimate"]) for _, v in top]}],
                            horizontal=True))
    shown = [s for s in STATUSES if s in by_status]
    if shown:
        charts.append(_bars("status", "Estimate by RFQ result - click a bar to list those RFQs", "inr", "estimated",
                            shown, [{"name": "STEP-part estimate", "basis": "estimated",
                                     "values": [_money(by_status[s]) for s in shown]}]))
    parts_top = sorted(by_part.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP]
    if parts_top:
        charts.append(_bars("parts", "Estimate by STEP part - click a bar to open it in the Cost Estimator", "inr",
                            "estimated", [c for c, _ in parts_top],
                            [{"name": "STEP-part estimate", "basis": "estimated",
                              "values": [_money(v) for _, v in parts_top]}], horizontal=True))
    reply["charts"] = [c for c in charts if c]
    reply["rfqs"] = _recent(sc, status, links, memo, pieces, params)
    # the drills
    if sc["level"] != "all":
        up = {"label": "All products", "params": v2._params({**sc, "level": "all", "order_no": None, "serial": None,
                                                            "lot": None})}
        reply["drill"]["up"] = up
    reply["drill"]["across"] = [
        {"label": "To Be Costing stage", "sub": "the quoted margin and cost of the same scope", "stage": "costing",
         "params": v2._params(sc, stage="costing")},
        {"label": "RFQ stage", "sub": "win rate and lost reasons of the same scope", "stage": "rfq",
         "params": v2._params(sc, stage="rfq")}]
    reply["drill"]["through"] = [_cost_link(c) for c, _ in parts_top[:5]] or [
        {"label": "Cost Estimator", "href": v2.href("cost"), "page": "cost", "record_id": None}]
    return reply


def _recent(sc, status, links, memo, pieces, params):
    rows, _ = _read(RECENT_SQL.format(**pieces), params + [RECENT_RFQS * 6], RECENT_RFQS * 6 + 1)
    out, order = {}, []
    for r in rows:
        no = r["rfq_no"]
        if no not in out:
            if len(order) >= RECENT_RFQS:
                continue
            order.append(no)
            out[no] = {"rfq_no": no, "enquiry_date": v2._iso(r.get("enquiry_date")), "status": r.get("status"),
                       "customer": _customer(r), "lines": 0, "products": [], "qty": 0.0, "quoted_value": 0.0,
                       "estimate": None, "covered_lines": 0, "basis": "missing", "unavailable": None}
        item = out[no]
        qty = v2._n(r.get("qty"))
        item["lines"] += 1
        item["qty"] += qty
        if r.get("quote_no") is not None:
            item["quoted_value"] += qty * v2._n(r.get("quoted_unit_price_inr"))
        code = _text(r.get("product_code")).upper()
        if code not in item["products"]:
            item["products"].append(code)
        est = line_estimate(code, qty, links, memo)
        if est["ok"]:
            item["covered_lines"] += 1
            item["estimate"] = _money((item["estimate"] or 0) + est["total"])
            item["basis"] = "estimated"
        elif not item["unavailable"]:
            item["unavailable"] = est["unavailable"]
    for item in out.values():
        item["quoted_value"] = _money(item["quoted_value"])
        item["qty"] = round(item["qty"], 3)
        if item["covered_lines"]:
            item["unavailable"] = None
    return [out[no] for no in order]


# ---------------------------------------------------------------------------------------------- levels: RFQ, line

def _line_json(r, desc, links, memo):
    qty = v2._n(r.get("qty"))
    price = v2._num(r.get("quoted_unit_price_inr")) if r.get("quote_no") is not None else None
    return {"line_no": int(v2._n(r.get("rfq_line_no"))), "product_code": r.get("product_code"),
            "description": desc.get(_text(r.get("product_code")).upper(), ""), "qty": round(qty, 3),
            "quoted_unit_price": _money(price), "quoted_value": _money(price * qty) if price is not None else None,
            "assumed_unit_cost": _money(v2._num(r.get("estimated_unit_cost_inr"))),
            "estimate": line_estimate(r.get("product_code"), qty, links, memo, with_ml=True)}


def _rfq_level(sc, status, rfq_no, line_no, links):
    rows, _ = _read(RFQ_SQL, [rfq_no], 50)
    if not rows:
        raise NotFound(NO_RFQ.format(value=rfq_no))
    level = "rfq_line" if line_no else "rfq"
    reply = _base(sc, level, status)
    reply["source"]["as_of"] = reply["as_of"]
    reply["notes"].append(ML_NOTE)
    memo = {}
    desc = _descriptions([r.get("product_code") for r in rows])
    head = rows[0]
    lines = [_line_json(r, desc, links, memo) for r in rows]
    reply["rfq"] = {"rfq_no": head["rfq_no"], "enquiry_date": v2._iso(head.get("enquiry_date")),
                    "quote_no": head.get("quote_no"), "quote_date": v2._iso(head.get("quote_date")),
                    "status": head.get("status"), "lost_reason": head.get("lost_reason"),
                    "decision_date": v2._iso(head.get("decision_date")),
                    "so_number": int(v2._n(head["so_number"])) if head.get("so_number") is not None else None,
                    "customer": _customer(head), "lines": lines}
    scope_params = v2._params(sc)
    codes = list(dict.fromkeys(_text(ln["product_code"]).upper() for ln in lines if ln["product_code"]))
    part_codes = list(dict.fromkeys(p["code"] for ln in lines for p in ln["estimate"]["parts"]))
    if line_no:
        line = next((ln for ln in lines if ln["line_no"] == line_no), None)
        if line is None:
            raise NotFound(NO_LINE.format(rfq=rfq_no, line=line_no))
        reply["line"] = line
        _line_view(reply, line)
        reply["drill"]["up"] = {"label": f"RFQ {rfq_no}", "params": {**scope_params, "rfq": rfq_no}}
        codes = [_text(line["product_code"]).upper()]
        part_codes = [p["code"] for p in line["estimate"]["parts"]]
    else:
        _rfq_view(reply, lines)
        reply["drill"]["up"] = {"label": "All RFQs of this scope", "params": scope_params}
    reply["drill"]["across"] = [
        {"label": f"Other RFQs of {code}", "sub": "the same product's RFQs and their estimate", "stage": None,
         "params": {"product": code}} for code in codes[:3] if code] + [
        {"label": "To Be Costing stage", "sub": f"quoted margin and cost of {codes[0] if codes else 'this product'}",
         "stage": "costing", "params": {"product": codes[0], "stage": "costing"} if codes else {"stage": "costing"}}]
    reply["drill"]["through"] = [_cost_link(c) for c in part_codes[:6]] + [
        {"label": f"Knowledge graph at RFQ {rfq_no}", "href": v2.href("graph", step=f"rfq:{rfq_no}"), "page": "graph",
         "record_id": f"rfq:{rfq_no}"}]
    return reply


def _rfq_view(reply, lines):
    ok = [ln for ln in lines if ln["estimate"]["ok"]]
    total = sum(ln["estimate"]["total"] for ln in ok)
    qty = sum(ln["qty"] for ln in ok)
    quoted = sum(ln["quoted_value"] or 0 for ln in ok)
    none = v2.missing("No line of this RFQ has a product with a STEP part.",
                      ["STEP file of a part in the product's bill of materials"])
    ml = [ln["estimate"]["ml"] for ln in ok if ln["estimate"]["ml"]]
    reply["kpis"] = [
        v2.kpi("lines", "RFQ lines", len(lines), "count", "simulated",
               f"{v2.fmt(sum(ln['qty'] for ln in lines), 'qty')} units asked for"),
        v2.kpi("covered", "Lines with a STEP estimate", len(ok), "count", "estimated", f"of {len(lines)} lines"),
        v2.kpi("estimate", "Estimated STEP-part cost", total if ok else None, "inr", "estimated",
               "material + machining, all covered lines", miss=none),
        v2.kpi("per_unit", "STEP-part cost per unit", total / qty if qty else None, "inr", "estimated",
               f"over {v2.fmt(qty, 'qty')} units", miss=none),
        v2.kpi("quoted", "Quoted value", sum(ln["quoted_value"] or 0 for ln in lines)
               if any(ln["quoted_value"] is not None for ln in lines) else None, "inr", "simulated",
               f"STEP-part cost = {v2.fmt(v2._pct(total, quoted), 'pct')} of the covered lines' quote" if quoted else None,
               miss=v2.missing("This RFQ was not quoted.", ["quoted unit price"])),
        v2.kpi("ml_total", "ML estimate (material + ML machining)",
               sum(m["total"] for m in ml) if ml and len(ml) == len(ok) else None, "inr", "predicted",
               (f"range {v2.inr_short(sum(m['low'] for m in ml))} - {v2.inr_short(sum(m['high'] for m in ml))}")
               if ml and len(ml) == len(ok) else None,
               miss=v2.missing("The STEP-based model has no estimate for these parts.", ["trained machining model"]))]
    heads = {}
    for ln in ok:
        for h in ln["estimate"]["heads"]:
            heads[h["label"]] = heads.get(h["label"], 0.0) + h["value"]
    charts = [_donut("heads", "Cost heads of this RFQ", [{"label": k, "value": _money(v)} for k, v in heads.items()])]
    if ok:
        cats = [f"Line {ln['line_no']} {ln['product_code']}" for ln in ok]
        keys = [str(ln["line_no"]) for ln in ok]
        charts.append(_bars("lines", "Material and machining per line - click a line for its parts", "inr",
                            "estimated", cats, [
                                {"name": "Material", "basis": "estimated",
                                 "values": [ln["estimate"]["material"] for ln in ok]},
                                {"name": "Machining", "basis": "estimated",
                                 "values": [ln["estimate"]["machining"] for ln in ok]}], keys=keys, stacked=True))
        priced = [ln for ln in ok if ln["quoted_unit_price"]]
        if priced:
            charts.append(_bars("share", "STEP-part cost per unit as % of the quoted unit price", "pct", "estimated",
                                [f"Line {ln['line_no']} {ln['product_code']}" for ln in priced],
                                [{"name": "STEP-part cost / quoted price", "basis": "estimated",
                                  "values": [v2._pct(ln["estimate"]["per_unit"], ln["quoted_unit_price"])
                                             for ln in priced]}], keys=[str(ln["line_no"]) for ln in priced]))
    reply["charts"] = [c for c in charts if c]
    reply["unavailable"] = [{"reason": ln["estimate"]["unavailable"], "lines": 1, "products": 1,
                             "line_no": ln["line_no"], "product_code": ln["product_code"]}
                            for ln in lines if not ln["estimate"]["ok"]]


def _line_view(reply, line):
    est = line["estimate"]
    none = v2.missing(f"Data unavailable - {est['unavailable']}." if est["unavailable"] else "No STEP estimate.",
                      ["STEP file of a part in the product's bill of materials"])
    ml = est["ml"]
    reply["kpis"] = [
        v2.kpi("qty", "Quantity asked for", line["qty"], "qty", "simulated", f"{line['product_code']}"),
        v2.kpi("estimate", "Estimated STEP-part cost", est["total"], "inr", "estimated",
               f"{len([p for p in est['parts'] if p['batch_total'] is not None])} STEP parts", miss=none),
        v2.kpi("per_unit", "STEP-part cost per unit", est["per_unit"], "inr", "estimated",
               f"material {v2.inr_short(est['material'])}, machining {v2.inr_short(est['machining'])}"
               if est["ok"] else None, miss=none),
        v2.kpi("quoted_price", "Quoted unit price", line["quoted_unit_price"], "inr", "simulated",
               f"STEP-part cost = {v2.fmt(v2._pct(est['per_unit'], line['quoted_unit_price']), 'pct')} of it"
               if est["ok"] and line["quoted_unit_price"] else None,
               miss=v2.missing("This RFQ line was not quoted.", ["quoted unit price"])),
        v2.kpi("ml_total", "ML estimate (material + ML machining)", ml["total"] if ml else None, "inr", "predicted",
               f"range {v2.inr_short(ml['low'])} - {v2.inr_short(ml['high'])}" if ml else None,
               miss=v2.missing("The STEP-based model has no estimate for these parts.", ["trained machining model"]))]
    charts = [_donut("heads", f"Cost heads of line {line['line_no']}", est["heads"])]
    parts = [p for p in est["parts"] if p["batch_total"] is not None]
    if parts:
        labels = list(dict.fromkeys(h["label"] for p in parts for h in p["heads"]))
        charts.append(_bars("part_heads", "Cost heads per STEP part (batch) - click a part to open it in the Cost "
                                          "Estimator", "inr", "estimated", [p["code"] for p in parts],
                            [{"name": label, "basis": "estimated",
                              "values": [next((h["value"] for h in p["heads"] if h["label"] == label), None)
                                         for p in parts]} for label in labels], stacked=True))
        with_ml = [p for p in parts if (p["ml"] or {}).get("machining_per_part") is not None]
        if with_ml:
            charts.append(_bars("rule_vs_ml", "Machining per part: costing rule vs STEP-based ML", "inr", "mixed",
                                [p["code"] for p in with_ml], [
                                    {"name": "Costing rule", "basis": "estimated",
                                     "values": [_money(p["machining"] / p["batch"]) for p in with_ml]},
                                    {"name": "STEP-based ML", "basis": "predicted",
                                     "values": [p["ml"]["machining_per_part"] for p in with_ml]}]))
    reply["charts"] = [c for c in charts if c]
    if not est["ok"]:
        reply["unavailable"] = [{"reason": est["unavailable"], "lines": 1, "products": 1,
                                 "line_no": line["line_no"], "product_code": line["product_code"]}]


# ---------------------------------------------------------------------------------------------- To Be Costing

def _bom_split(code):
    """[(label, value per unit)] of the bought items of the product's BOM by item type (bom.explosion at qty 1,
    the BOM items' standard costs) - [] when there is no BOM or it can't be read."""
    from . import bom
    try:
        found = bom.explosion(product=code, qty="1")
    except Exception:       # noqa: BLE001 - no BOM, a read error: the chart goes on without it
        log.info("Lifecycle RFQ cost: no BOM split for %s", code, exc_info=True)
        return []
    split = {}
    for line in (found.get("explosion") or {}).get("lines") or []:
        if line.get("make_or_buy") == "Buy" and line.get("value_inr") is not None:
            label = {"Purchased part": "Purchased parts", "Raw stock": "Raw stock",
                     "Consumable": "Consumables"}.get(line.get("item_type"), line.get("item_type") or "Other items")
            split[label] = split.get(label, 0.0) + float(line["value_inr"])
    return [(k, _money(v)) for k, v in sorted(split.items(), key=lambda kv: -kv[1]) if v]


def _step_machining(code, qty):
    """(machining per finished unit of the STEP parts, number of STEP parts) at the quantity, or (None, 0)."""
    est = line_estimate(code, qty, step_links(), {})
    if not est["ok"]:
        return None, 0
    return _money(est["machining"] / qty), len([p for p in est["parts"] if p["batch_total"] is not None])


def costing_chart(sc, rfq_rows):
    """The To Be Costing "Cost composition" built from the data that exists when no production-order cost does (owner
    22-Dec). Per finished unit: the BOM's bought items by type (standard costs - simulated) + the machining of the
    STEP parts (the Cost Estimator - estimated); the total, the average quoted price and the margin beside it; the
    missing heads as a short note ("missing"). Only the quote's own cost when no product is in scope / no BOM.
    None when nothing exists. Never raises."""
    try:
        return _costing_chart(sc, rfq_rows)
    except Unavailable:
        return None
    except Exception:       # noqa: BLE001 - the stage popup must still answer
        log.exception("Lifecycle RFQ cost: the costing composition failed")
        return None


def _costing_chart(sc, rfq_rows):
    cost_n = v2._sum(rfq_rows, "cost_n")
    quote_cost = v2._sum(rfq_rows, "cost_sum") / cost_n if cost_n else None
    price = v2._sum(rfq_rows, "price_sum") / cost_n if cost_n else None
    parts = []
    note_fields = list(COMPOSITION_FIELDS)
    code = (sc.get("product") or {}).get("code")
    if code:
        for label, value in _bom_split(code):
            parts.append({"label": f"{label} (BOM standard cost)", "value": value, "basis": "simulated"})
        qty = v2._n((sc.get("line") or {}).get("qty"))
        if not qty:
            rows, _ = _read(AVG_QTY_SQL, [code], 2)
            qty = max(1, round(v2._n((rows or [{}])[0].get("qty")))) if rows and rows[0].get("qty") else 1
        machining, n = _step_machining(code, qty)
        if machining:
            parts.append({"label": f"Machining of {n} STEP part{'s' if n != 1 else ''} (Cost Estimator)",
                          "value": machining, "basis": "estimated"})
    if parts:
        known = sum(p["value"] for p in parts)
        if quote_cost is not None and quote_cost > known + 0.005:
            # the quote's estimated cost holds more than the heads found: the rest is shown, not hidden in a margin
            parts.append({"label": "Rest of the quote's estimated cost (not split in the records)",
                          "value": _money(quote_cost - known), "basis": "estimated"})
        total = _money(sum(p["value"] for p in parts))
        basis = "estimated" if any(p["basis"] == "estimated" for p in parts) else "simulated"
        title = "Cost per finished unit from the BOM and the STEP estimate, and the average quoted price"
        if quote_cost is not None:
            note = (f"No production-order cost is recorded for {sc['words']}; the quote's own estimated cost is "
                    f"{v2.inr_short(quote_cost)} per unit.")
        else:
            note = f"No production-order cost is recorded for {sc['words']}."
    elif quote_cost is not None:
        parts = [{"label": "Estimated unit cost of the quotes", "value": _money(quote_cost), "basis": "estimated"}]
        if price is not None and price > quote_cost:
            parts.append({"label": "Quoted margin", "value": _money(price - quote_cost), "basis": "estimated"})
        total, basis = _money(quote_cost), "estimated"
        title = "Quoted cost and margin per unit (the quotes' estimated cost)"
        note = f"No production-order cost or product BOM in this scope ({sc['words']})."
        note_fields = ["production-order cost per unit", "material vs machining split"] + COMPOSITION_FIELDS[3:]
    else:
        return None
    return {"type": "composition", "title": title, "unit": "inr", "basis": basis, "parts": parts, "total": total,
            "price": _money(price) if price else None,
            "margin_pct": round((price - total) / price * 100, 1) if price and total is not None else None,
            "missing": v2.missing(note, note_fields)}
