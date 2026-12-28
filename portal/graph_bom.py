"""17-Dec: the manufacturing side of the Knowledge graph - drill down, up and across a product's BOM.

Vishnu: "if I click a product it shows nothing ... bring raw materials, drill down, drill up, drill across - but only
the information related to what I select". The sales graph (knowledge_graph.py) knows only invoice lines, so a
product reached by a drill ended ("End of this path") and a raw material, never sold, was empty. This module reads
the SIMULATED manufacturing records (the generator's BOM: sim_items, sim_bom_headers, sim_mbom_lines, the
suppliers and subcontractors - through portal/bom.py's cached read, read-only) and gives knowledge_graph.py the
links; the path rules and the reply live in knowledge_graph.py.

Cards: a finished product is always the sales graph's own `product:<product_id>` card (sim_items.product_id); every
other BOM item is an `item:<item code>` card (subassembly, machined component, purchased part, raw stock,
consumable); `supplier:<id>` is a supplier (sim_suppliers) or an outside-process subcontractor (sim_subcontractors,
linked to the items whose supply_policy is its supply_policy).
Bands (edges), from the top card:
    MADE_OF      top -> its direct components in the usable MBOM revision in force today (qty per)  - drill DOWN
    USED_IN      top -> the items / products whose usable MBOM lists it (qty per)                  - drill UP
    SUPPLIED_BY  top -> its supplier and, for an outside-process path, the subcontractor
    SUPPLIES     supplier -> the items it supplies
    SHARES_PARTS finished product -> other finished products with MACHINED components in common    - drill ACROSS
                 (anywhere below them: FG -> SA -> MC; the parts made in-house, so a product with the same
                 pump-head parts is a real design sibling - not the bought parts every product has, such as the
                 nameplate or the carton); ranked by how many they share; computed once per BOM read in index()
Everything here is SIMULATED (labelled so); the codes of existing items, the finished products and the sales are
real. bom.Unavailable (MySQL down) becomes warehouse.WarehouseUnavailable, so the graph answers 503 as for the
sales; NotReady = the BOM tables are not generated (the graph then shows no BOM bands, never an error).
"""
import re
import threading
from collections import defaultdict

from . import bom
from .rag import warehouse

BOM_TYPES = ("item", "supplier")
EDGES = ("MADE_OF", "USED_IN", "SUPPLIED_BY", "SUPPLIES", "SHARES_PARTS")
FINISHED, MACHINED = bom.FINISHED, bom.MACHINED
DOWN, UP, ACROSS, SUPPLIED, SUPPLIES = "down", "up", "across", "supplied", "supplies"
MOVE_BAND = {DOWN: "MADE_OF", UP: "USED_IN", ACROSS: "SHARES_PARTS", SUPPLIED: "SUPPLIED_BY", SUPPLIES: "SUPPLIES"}
CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
# 23-Dec (owner: a machined part was taken for a raw material): what an item is, from its stored type only (never read
# from its code) - {sim_items.item_type (a supplier card's supplier_type): (kind, its name, several of them)}. The page
# gives each kind its own colour and icon (graphData.ts, graphLook.ts); a type not listed stays a plain "Item".
KINDS = {"Raw stock": ("raw_material", "Raw material", "raw materials"),
         MACHINED: ("machined_part", "Machined part", "machined parts"),
         "Purchased part": ("purchased_part", "Purchased part", "purchased parts"),
         "Subassembly": ("assembly", "Assembly", "assemblies"),
         "Consumable": ("consumable", "Consumable", "consumables"),
         FINISHED: ("product", "Product", "products"),
         "Supplier": ("supplier", "Supplier", "suppliers"),
         "Subcontractor": ("subcontractor", "Subcontractor", "subcontractors")}
OTHER_KIND = ("item", "Item", "items")
KIND_ORDER = [kind for kind, _, _ in KINDS.values()] + ["item"]
PRODUCT_IDS_SQL = ("SELECT item_code, product_id FROM sim_items WHERE item_type = 'Finished product' "
                   "AND product_id IS NOT NULL ORDER BY item_code")
# 18-Dec (owner): user-visible texts never say demo / simulated / synthetic; the replies keep simulated: true
SIMULATED_NOTE = ("The bill of materials, suppliers and subcontractors are planning records, not an "
                  "engineering-approved BOM.")
# 21-Dec (owner): a shown text never says where the data comes from (no "generated" / data generators)
NOT_READY_NOTE = "The bill of materials is not loaded yet, so no Made of / Used in / Supplied by bands are shown."
_NAME_TAG = re.compile(r"\s*\(synthetic item\)\s*$", re.I)     # the generator's item name tag
_NAME_HEAD = re.compile(r"^\s*synthetic\s+", re.I)              # 'Synthetic Supplier 01 - ...
# 23-Dec (owner): an item shows only its own name - 'Ground pump shaft from Shaft FC200 type 2' -> 'Ground pump shaft'
_MADE_FROM = re.compile(r"^((?:Finished|Machined|Ground)\s[^()]*?)\s+from\s+.+$", re.I)
SEARCH_MAX = 50
_lock = threading.Lock()
_index_cache = {}


class NotReady(Exception):
    """The BOM tables are not generated yet."""


def clear_cache():
    with _lock:
        _index_cache.clear()


def data():
    """portal/bom.py's cached read; NotReady when the BOM is not generated. MySQL down -> WarehouseUnavailable."""
    try:
        found = bom._data()
    except bom.Unavailable as exc:
        raise warehouse.WarehouseUnavailable(str(exc)) from exc
    if not found.get("ready"):
        raise NotReady("The bill of materials is not loaded yet.")
    return found


def product_ids():
    """{finished item code: dim_products.product_id} - one fixed read, kept as long as the BOM read."""
    def make():
        return {str(r["item_code"]): int(r["product_id"]) for r in bom._rows(PRODUCT_IDS_SQL)}
    try:
        return bom._cached(("graph_product_ids",), make)
    except bom.Unavailable as exc:
        raise warehouse.WarehouseUnavailable(str(exc)) from exc


def index():
    """The links of the BOM in force today, built once per BOM read: children / parents (the usable MBOM revision
    in force today, else the newest usable one), suppliers both ways, the finished product <-> product id maps.
    28-Dec: kept until a new data load is seen (knowledge_graph.check_data_version), as the graph's replies: bom.py
    reads its tables again every few minutes, and a click on a product waited for that. No check (tests): as before."""
    from . import knowledge_graph as kg

    day = bom.today()
    if kg.DATA_CHECK_SECONDS:
        generation = kg.check_data_version()
        with _lock:
            hit = _index_cache.get("kept")
        if hit is not None and hit[0] == (generation, day):
            return hit[1]
        bom.clear_cache()  # never an older read of bom.py's kept here for good
        built = _index(data(), day)
        with _lock:
            _index_cache["kept"] = ((generation, day), built)
        return built
    return _index(data(), day)


def _index(found, day):
    """index() of one BOM read, built once."""
    key = (id(found), day)
    with _lock:
        hit = _index_cache.get(key)
    if hit is not None:
        return hit
    children, parents = defaultdict(dict), defaultdict(dict)
    revision = {}
    for parent, bom_type in list(found["headers_of"]):
        if bom_type != "MBOM":
            continue
        header = bom.effective(found, parent, "MBOM", day) or bom._newest_usable(found, parent, "MBOM")
        if header is None:
            continue
        revision[parent] = header
        for line in found["mbom_lines"].get(header["bom_id"], ()):
            child = line["component_item_code"]
            qty = float(line.get("qty_per") or 0)
            children[parent][child] = children[parent].get(child, 0.0) + qty
            parents[child][parent] = parents[child].get(parent, 0.0) + qty
    suppliers, supplies, names = defaultdict(list), defaultdict(list), {}
    for sid, name in found["supplier"].items():
        names[sid] = (name or sid, "Supplier")
    for vendor in found["vendor_of_path"].values():
        names[vendor["vendor_id"]] = (vendor.get("vendor_name") or vendor["vendor_id"],
                                      f"Outside process: {vendor.get('service') or 'subcontract'}")
    for code, plan in sorted(found["plan"].items()):
        sid = plan.get("supplier_id")
        if sid and code in found["item"]:
            names.setdefault(sid, (sid, "Supplier"))
            suppliers[code].append(sid)
            supplies[sid].append(code)
    for code, item in sorted(found["item"].items()):
        vendor = found["vendor_of_path"].get(item.get("supply_policy"))
        if vendor and vendor["vendor_id"] not in suppliers[code]:
            suppliers[code].append(vendor["vendor_id"])
            supplies[vendor["vendor_id"]].append(code)
    finished = {code for code, i in found["item"].items() if i.get("item_type") == FINISHED}
    pid_of = {code: pid for code, pid in product_ids().items() if code in finished}
    machined = {code for code, i in found["item"].items() if i.get("item_type") == MACHINED}
    below = {}  # item -> the machined components anywhere below it (the whole BOM in force)

    def machined_below(code, path=()):
        if code in below:
            return below[code]
        found_here = set()
        for child in children.get(code, {}):
            if child in path:  # a loop in generated data never recurses forever
                continue
            if child in machined:
                found_here.add(child)
            found_here |= machined_below(child, path + (code,))
        below[code] = frozenset(found_here)
        return below[code]
    parts_of = {code: machined_below(code) for code in finished}
    products_of_part = defaultdict(set)
    for code, parts in parts_of.items():
        for part in parts:
            products_of_part[part].add(code)
    built = {"data": found, "day": day, "children": children, "parents": parents, "revision": revision,
             "suppliers": suppliers, "supplies": supplies, "names": names, "finished": finished,
             "machined_of": parts_of, "products_of_machined": products_of_part,
             "product_of_code": pid_of, "code_of_product": {pid: code for code, pid in pid_of.items()}}
    with _lock:
        _index_cache.clear()
        _index_cache[key] = built  # keeps `found` alive, so its id is never reused while cached
    return built


def ready():
    """True when the BOM is generated (MySQL down still raises)."""
    try:
        index()
        return True
    except NotReady:
        return False


def clean_code(value):
    """An item / supplier code as the data writes it (upper case), or None when it cannot be one."""
    text = str(value or "").strip()
    return text.upper() if CODE.fullmatch(text) else None


# ------------------------------------------------------------------ the cards
def card(code):
    """(kind, key) of the card of a BOM item: ('product', id) for a finished product, else ('item', code)."""
    pid = index()["product_of_code"].get(code)
    return ("product", pid) if pid is not None else ("item", code)


def code_of(kind, key):
    """The BOM item code behind a card (None: not in the BOM); a supplier keeps its id."""
    ix = index()
    if kind == "product":
        try:
            return ix["code_of_product"].get(int(key))
        except (TypeError, ValueError):
            return None
    return key


def known(kind, key):
    ix = index()
    if kind == "item":
        return key in ix["data"]["item"]
    return key in ix["names"]


def plain_name(text):
    """A name as the page shows it (18-Dec): without the generator's ' (synthetic item)' tag or 'Synthetic ' head,
    and a machined part without the raw material it is made from (23-Dec) - only in the reply, the data keeps them."""
    return _MADE_FROM.sub(r"\1", _NAME_HEAD.sub("", _NAME_TAG.sub("", str(text or ""))).strip())


def item_label(code):
    """(label, sub) of an item card."""
    item = index()["data"]["item"].get(code) or {}
    return plain_name(item.get("description")) or code, " · ".join(p for p in (code, type_words(item.get("item_type"))) if p)


def supplier_label(sid):
    name, role = index()["names"].get(sid, (sid, "Supplier"))
    return plain_name(name) or sid, f"{sid} · {role}"


def item_type(code):
    """sim_items.item_type of a BOM item ('Subassembly', 'Raw stock', 'Finished product' ...)."""
    return (index()["data"]["item"].get(code) or {}).get("item_type") or ""


def supplier_type(sid):
    """'Subcontractor' (an outside-process vendor) or 'Supplier'."""
    _, role = index()["names"].get(sid, (sid, "Supplier"))
    return "Subcontractor" if role.startswith("Outside process") else "Supplier"


def type_words(stored):
    """A stored item type in the page's words: 'Raw stock' -> 'Raw material', 'Subassembly' -> 'Assembly' ('Finished
    product' and any type not in KINDS as it is)."""
    return KINDS[stored][1] if stored in KINDS and stored != FINISHED else str(stored or "")


def kind_fields(stored):
    """{item_type, item_kind, type_name} of an item / supplier card, from its stored type."""
    kind, name, _ = KINDS.get(stored, OTHER_KIND)
    return {"item_type": stored, "item_kind": kind, "type_name": name}


def kinds_of(edge, others):
    """{kind: how many} of the cards of a band, in KIND_ORDER."""
    counts = defaultdict(int)
    for other in others:
        stored = supplier_type(other) if edge == "SUPPLIED_BY" else item_type(other)
        counts[KINDS.get(stored, OTHER_KIND)[0]] += 1
    return {kind: counts[kind] for kind in KIND_ORDER if counts[kind]}


def _kind_words(kinds, one_by_one=False):
    """'assemblies', 'products and assemblies'; one_by_one: a single one as one ('supplier')."""
    words = {kind: (one.lower(), many) for kind, one, many in [*KINDS.values(), OTHER_KIND]}
    said = [words[kind][0 if one_by_one and count == 1 else 1] for kind, count in kinds.items()]
    return said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"


def heading(edge, code, kinds):
    """What a band of the card `code` (an item or a supplier) holds, in plain words: 'Made from raw material', 'Used in
    assemblies', 'Used in products and assemblies', 'Parts it contains'."""
    said = _kind_words(kinds, edge == "SUPPLIED_BY")
    if edge == "MADE_OF":
        return "Made from raw material" if set(kinds) == {"raw_material"} else "Parts it contains"
    if edge == "USED_IN":
        return f"Made into {said}" if set(kinds) == {"machined_part"} else f"Used in {said}"
    if edge == "SUPPLIED_BY":
        return said[0].upper() + said[1:]
    if edge == "SUPPLIES":
        return f"{'Processes' if supplier_type(code) == 'Subcontractor' else 'Supplies'} {said}"
    return "Products sharing machined parts"


def facts(kind, key):
    """The top card's facts ([{label, value}]): an item (or a finished product, by its code) or a supplier."""
    ix = index()
    if kind == "supplier":
        _, role = ix["names"].get(key, (key, "Supplier"))
        return [{"label": "Role", "value": role},
                {"label": "Items supplied", "value": str(len(ix["supplies"].get(key, ())))}]
    item = ix["data"]["item"].get(key) or {}
    header = ix["revision"].get(key)
    rows = [{"label": "Item code", "value": key},
            {"label": "Item type", "value": type_words(item.get("item_type")) or "-"},
            {"label": "Make or buy", "value": item.get("make_or_buy") or "-"},
            {"label": "Supply path", "value": item.get("supply_policy") or "-"}]
    if header:
        rows.append({"label": "BOM in force", "value": f"{header['bom_id']} (rev {header.get('revision') or '-'})"})
    if item.get("material"):
        rows.append({"label": "Material", "value": str(item["material"])})
    if item.get("std_cost_inr") is not None:
        rows.append({"label": "Standard cost", "value": f"INR {float(item['std_cost_inr']):,.2f}"})
    rows.append({"label": "Components", "value": str(len(ix["children"].get(key, {})))})
    rows.append({"label": "Used in", "value": str(len(ix["parents"].get(key, {})))})
    return rows


def has_bom(code):
    """True when the item has components, parents or a supplier in the BOM in force."""
    ix = index()
    return bool(code and (ix["children"].get(code) or ix["parents"].get(code) or ix["suppliers"].get(code)))


# ------------------------------------------------------------------ the links
def shared(a, b):
    """The machined components (made in-house) two finished products have in common, anywhere below them."""
    ix = index()
    return ix["machined_of"].get(a, frozenset()) & ix["machined_of"].get(b, frozenset())


def machined_count(code):
    """How many machined components are anywhere below a finished product."""
    return len(index()["machined_of"].get(code, ()))


def relation(prev, cur):
    """How step cur follows step prev, both ('item', code) or ('supplier', id) (a product as its item code):
    DOWN / UP / ACROSS / SUPPLIED / SUPPLIES, or None when cur is not linked to prev."""
    ix = index()
    (pk, pkey), (ck, ckey) = prev, cur
    if pk == "item" and ck == "item":
        if ckey in ix["children"].get(pkey, {}):
            return DOWN
        if ckey in ix["parents"].get(pkey, {}):
            return UP
        if pkey in ix["finished"] and ckey in ix["finished"] and pkey != ckey and shared(pkey, ckey):
            return ACROSS
        return None
    if pk == "item" and ck == "supplier":
        return SUPPLIED if ckey in ix["suppliers"].get(pkey, ()) else None
    if pk == "supplier" and ck == "item":
        return SUPPLIES if ckey in ix["supplies"].get(pkey, ()) else None
    return None


def band_rows(edge, code):
    """[(other code or supplier id, qty or shared count or None)] of one band of the top card, sorted: MADE_OF /
    USED_IN / SUPPLIES by code, SHARES_PARTS by most shared parts first, SUPPLIED_BY supplier first."""
    ix = index()
    if edge == "MADE_OF":
        return sorted(ix["children"].get(code, {}).items())
    if edge == "USED_IN":
        return sorted(ix["parents"].get(code, {}).items())
    if edge == "SUPPLIED_BY":
        return [(sid, None) for sid in ix["suppliers"].get(code, ())]
    if edge == "SUPPLIES":
        return [(c, None) for c in sorted(ix["supplies"].get(code, ()))]
    if edge == "SHARES_PARTS":  # machined components in common, anywhere below (not the common bought parts)
        counts = defaultdict(int)
        for part in ix["machined_of"].get(code, ()):
            for other in ix["products_of_machined"].get(part, ()):
                if other != code:
                    counts[other] += 1
        return sorted(counts.items(), key=lambda r: (-r[1], r[0]))
    return []


# ------------------------------------------------------------------ the search box
ITEM_WORDS = {           # a word (or two) that means a kind of BOM card: (card type, the item types it means)
    # 23-Dec: "parts" are the machined AND the purchased ones (it listed only the purchased)
    **dict.fromkeys(("raw material", "raw materials", "raw stock"), ("item", ("Raw stock",))),
    **dict.fromkeys(("component", "components"), ("item", ("Subassembly", "Machined component", "Purchased part"))),
    **dict.fromkeys(("assembly", "assemblies", "subassembly", "subassemblies", "sub assembly", "sub assemblies"),
                    ("item", ("Subassembly",))),
    **dict.fromkeys(("machined part", "machined parts", "machined component", "machined components"),
                    ("item", ("Machined component",))),
    **dict.fromkeys(("purchased part", "purchased parts"), ("item", ("Purchased part",))),
    **dict.fromkeys(("part", "parts"), ("item", ("Machined component", "Purchased part"))),
    **dict.fromkeys(("consumable", "consumables"), ("item", ("Consumable",))),
    **dict.fromkeys(("bom item", "bom items"), ("item", None)),
    **dict.fromkeys(("supplier", "suppliers", "subcontractor", "subcontractors", "vendor", "vendors"),
                    ("supplier", None)),
}


def find(text, kinds=BOM_TYPES, item_types=None):
    """[(kind, key, label, sub)] of the items (not finished products: those are product cards) and suppliers whose
    code or name holds every word of text (any case; '' = all of them), codes that start with the text first, then
    by code - Python over the kept BOM read, no SQL. NotReady -> []."""
    try:
        ix = index()
    except NotReady:
        return []
    words = str(text or "").lower().split()
    whole = " ".join(words)
    hits = []
    if "item" in kinds:
        for code, item in ix["data"]["item"].items():
            if code in ix["finished"] or (item_types and item.get("item_type") not in item_types):
                continue
            hay = (f"{code} {item.get('description') or ''} {item.get('item_type') or ''} "
                   f"{type_words(item.get('item_type'))}").lower()
            if all(w in hay for w in words):
                hits.append((not code.lower().startswith(whole), "item", code, *item_label(code)))
    if "supplier" in kinds:
        for sid, (name, role) in ix["names"].items():
            hay = f"{sid} {name} {role}".lower()
            if all(w in hay for w in words):
                hits.append((not sid.lower().startswith(whole), "supplier", sid, *supplier_label(sid)))
    hits.sort(key=lambda h: (h[0], h[2]))
    return [h[1:] for h in hits]
