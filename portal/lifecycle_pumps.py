"""The short, fixed list of pumps behind the "Select product" button of the Product Lifecycle page (23-Dec, owner: the
page follows ONE pump from RFQ to Warranty and a button changes it). THE LIST LIVES HERE ONLY: change PUMPS to change
the button; the first code is the pump the page opens with.

Chosen because each one has records in all 11 stages (checked on ss_gold on 23-Dec). The names come from dim_products; a
code that is not there is left out. Read-only, fixed SQL, no AI call.

GET /api/lifecycle/v2/pumps -> pumps() = {"ready", "error", "default": code | None, "pumps": [{"code", "name"}]}
"""
from . import lifecycle_v2 as v2
from . import lifecycle_v2_sql as q
from .stage_analysis import plain

PUMPS = ("FG01656",      # Trochoid pump, the default: the highest net sales
         "FG01116",      # Procon pump
         "FG01633",      # Procon pump
         "FG00644",      # Trochoid pump
         "FG01429",      # Procon pump
         "FG00653")      # Coolant pump, for variety
PUMPS_SQL = ("SELECT p.product_code AS code, MAX(p.product_description) AS name FROM dim_products p "
             f"WHERE p.product_code IN ({', '.join(['%s'] * len(PUMPS))}) GROUP BY p.product_code")


def pumps():
    names = v2._cached(("pumps",), lambda: {r["code"]: plain(r.get("name") or "") for r in q.rows(PUMPS_SQL, PUMPS)})
    found = [{"code": code, "name": names[code]} for code in PUMPS if code in names]
    return {"ready": True, "error": None, "default": found[0]["code"] if found else None, "pumps": found}
