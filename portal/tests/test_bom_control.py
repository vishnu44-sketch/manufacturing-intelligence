"""BOM control (15-Dec): approval of BOM revisions, engineering changes (ECN), the EBOM -> MBOM map, the supply
policy of every item and the assumptions list of the SYNTHETIC BOM demo (ml/bom_demo.py), and that a revision
which is not approved is never used (ml/material_plan.effective_bom).

The dataset is built from the small made-up item master of test_materials.py. No MySQL, no AI call. Run with:
    python -m pytest -q portal/tests/test_bom_control.py
"""
import datetime
import re

import pytest

from ml import bom_demo, material_plan
from portal.tests.test_materials import SALES, STOCK_DATE, _products

D = datetime.date


@pytest.fixture(scope="module")
def dataset():
    tables = bom_demo.build(_products(), SALES, STOCK_DATE, bom_demo.PILOT_CODES)
    tables.pop("_summary")
    return tables


def _by(rows, key):
    return {row[key]: row for row in rows}


def _broken(dataset, change):
    copy = {name: [dict(row) for row in rows] for name, rows in dataset.items()}
    change(copy)
    return " | ".join(bom_demo.verify(copy))


# ---------- approval and engineering changes ----------

def test_every_revision_is_approved_except_the_one_proposed_change(dataset):
    assert bom_demo.verify(dataset, known_codes={p["product_code"] for p in _products()}) == []
    headers = _by(dataset["sim_bom_headers"], "bom_id")
    proposed = {bom_id for bom_id, h in headers.items() if h["approval_status"] != "Approved"}
    assert proposed == {"EBOM-FG00849-C", "MBOM-FG00849-C"}
    for bom_id, h in headers.items():
        if bom_id in proposed:
            assert (h["approval_status"], h["approved_by"], h["approved_at"], h["status"], h["change_no"]) == (
                "Proposed", None, None, "Proposed", "ECN-0003")
            assert (h["effective_from"], h["effective_to"]) == (D(2027, 4, 1), None)
        else:
            assert h["status"] in ("Released", "Superseded")
            assert h["approved_by"] == {"EBOM": "Design engineer (synthetic)",
                                        "MBOM": "Manufacturing engineer (synthetic)"}[h["bom_type"]]
            assert h["approved_at"] <= h["effective_from"]
    # revision A of everything: ECN-0001; the trochoid pumps' revision B: ECN-0002
    assert {h["change_no"] for h in headers.values() if h["revision"] == "A"} == {"ECN-0001"}
    assert {h["change_no"] for h in headers.values() if h["revision"] == "B"} == {"ECN-0002"}
    assert {h["family_code"] for h in headers.values() if h["revision"] == "B"} == {"TP"}
    # the approved revision B stays the released one (open-ended); the proposed C overlaps it, which is allowed
    b = headers["MBOM-FG00849-B"]
    assert (b["status"], b["effective_to"]) == ("Released", None)


def test_the_engineering_changes_list_exactly_the_revisions_they_release(dataset):
    changes = _by(dataset["sim_engineering_changes"], "change_no")
    assert list(changes) == ["ECN-0001", "ECN-0002", "ECN-0003"]
    headers = dataset["sim_bom_headers"]
    for change_no, c in changes.items():
        mine = sorted(h["bom_id"] for h in headers if h["change_no"] == change_no)
        assert c["affected_bom_ids"].split(", ") == mine and c["affected_bom_count"] == len(mine)
        assert c["source"] == "Project assumption" and c["synthetic"] == "Y"
        assert all(h["effective_from"] == c["effective_from"] for h in headers if h["change_no"] == change_no)
    assert (changes["ECN-0001"]["change_type"], changes["ECN-0001"]["effective_from"]) == ("Initial release",
                                                                                           bom_demo.BASE_DATE)
    assert changes["ECN-0002"]["affected_bom_count"] == 4          # 2 trochoid pumps x (EBOM + MBOM) revision B
    proposed = changes["ECN-0003"]
    assert (proposed["approval_status"], proposed["approved_by"], proposed["approved_at"]) == ("Proposed", None, None)
    assert proposed["affected_bom_ids"] == "EBOM-FG00849-C, MBOM-FG00849-C"
    assert all(c["approved_by"] == "Engineering manager (synthetic)" and c["approved_at"]
               for c in changes.values() if c["approval_status"] == "Approved")


def test_the_proposed_revision_replaces_only_the_coupling(dataset):
    for table in ("sim_ebom_lines", "sim_mbom_lines"):
        kind = table[4:8].upper()
        lines = {(line["bom_id"], line["role"]): line for line in dataset[table]}
        b = {role: line for (bom_id, role), line in lines.items() if bom_id == f"{kind}-FG00849-B"}
        c = {role: line for (bom_id, role), line in lines.items() if bom_id == f"{kind}-FG00849-C"}
        assert set(b) == set(c)
        changed = {role for role in b if b[role]["component_item_code"] != c[role]["component_item_code"]}
        assert changed == {"Coupling"}
        assert (b["Coupling"]["component_item_code"], c["Coupling"]["component_item_code"]) == ("PP-CPL-L", "PP-CPS-L")
        assert all(b[role]["qty_per"] == c[role]["qty_per"] for role in b)
    # only FG00849 has it; the other trochoid pump of the pilot has revisions A and B only
    assert {h["revision"] for h in dataset["sim_bom_headers"] if h["parent_item_code"] == "FG01241"} == {"A", "B"}
    # the new coupling: in the item master, but no approved BOM uses it -> no use, 0 stock, no open order
    items, planning = _by(dataset["sim_items"], "item_code"), _by(dataset["sim_item_planning"], "item_code")
    assert items["PP-CPS-L"]["item_type"] == "Purchased part" and items["PP-CPS-L"]["supply_policy"] == "Buy"
    assert planning["PP-CPS-L"]["nominal_monthly_use"] == 0 and planning["PP-CPS-L"]["safety_stock"] == 0
    assert _by(dataset["sim_stock"], "item_code")["PP-CPS-L"]["on_hand_qty"] == 0
    assert "PP-CPS-L" not in {s["item_code"] for s in dataset["sim_incoming_supply"]}
    assert planning["PP-CPL-L"]["nominal_monthly_use"] > 0


def test_a_proposed_revision_is_never_used(dataset):
    boms = bom_demo.boms_of(dataset["sim_bom_headers"], dataset["sim_mbom_lines"])
    assert {b["revision"]: b["approval_status"] for b in boms["FG00849"]} == {
        "A": "Approved", "B": "Approved", "C": "Proposed"}
    for day in (D(2027, 4, 1), D(2027, 6, 1), D(2030, 1, 1)):
        assert material_plan.effective_bom(boms, "FG00849", day)["revision"] == "B"
    assert material_plan.effective_bom(boms, "FG00849", D(2026, 12, 31))["revision"] == "A"
    # the whole plan for months after the proposed start: the old coupling is needed, the new one never
    months = [{"month": m, "period_start": D(2027, n, 1), "period_end": D(2027, n, 30)}
              for m, n in (("Apr 2027", 4), ("Jun 2027", 6))]
    items = _by(dataset["sim_items"], "item_code")
    result = material_plan.run(months, {"FG00849": [10.0, 10.0]}, boms, items)
    assert result["products"]["FG00849"]["revisions"] == ["B", "B"]
    assert result["items"]["PP-CPL-L"]["requirement"] == [10.0, 10.0]
    assert "PP-CPS-L" not in result["items"]
    steps = material_plan.path_levels(boms, ["FG00849"], "PP-CPL-L", D(2027, 5, 1))
    assert steps and all(step["revision"] == "B" for step in steps)
    assert material_plan.paths(boms, "FG00849", "PP-CPS-L", D(2027, 5, 1)) == []


def test_effective_bom_treats_a_missing_approval_as_approved():
    line = [{"component": "P", "qty": 1}]
    old = {"FG": [{"revision": "A", "effective_from": D(2024, 1, 1), "effective_to": None, "lines": line}]}
    assert material_plan.effective_bom(old, "FG", D(2026, 1, 1))["revision"] == "A"            # no key at all
    none = {"FG": [{**old["FG"][0], "approval_status": None}]}
    assert material_plan.effective_bom(none, "FG", D(2026, 1, 1))["revision"] == "A"
    only_proposed = {"FG": [{**old["FG"][0], "approval_status": "Proposed"}]}
    assert material_plan.effective_bom(only_proposed, "FG", D(2026, 1, 1)) is None
    assert material_plan.is_approved({"approval_status": "Approved"}) and not material_plan.is_approved(
        {"approval_status": "Proposed"})


def test_verify_finds_broken_approvals_and_changes(dataset):
    def approved_overlap(t):          # two APPROVED revisions that overlap
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "MBOM-FG00849-A")["effective_to"] = None

    def proposed_c_approved(t):       # approving C without closing B: now two approved revisions overlap
        for h in t["sim_bom_headers"]:
            if h["revision"] == "C":
                h.update(approval_status="Approved", approved_by="Design engineer (synthetic)",
                         approved_at=D(2027, 3, 1), status="Released")

    def same_letter(t):
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "MBOM-FG00849-C")["revision"] = "B"

    def no_change(t):
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "MBOM-FG00849-A")["change_no"] = "ECN-9999"

    def proposed_with_approver(t):
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "EBOM-FG00849-C")["approved_by"] = "Someone"

    def approved_without_date(t):
        next(h for h in t["sim_bom_headers"] if h["bom_id"] == "EBOM-FG00849-A")["approved_at"] = None

    def change_list(t):
        t["sim_engineering_changes"][2]["affected_bom_ids"] = "MBOM-FG00849-C"

    assert "MBOM of FG00849: revisions A and B overlap" in _broken(dataset, approved_overlap)
    assert "revisions B and C overlap" in _broken(dataset, proposed_c_approved)
    assert "a revision letter twice" in _broken(dataset, same_letter)
    assert "no engineering change 'ECN-9999'" in _broken(dataset, no_change)
    assert "a proposed revision has no approval yet" in _broken(dataset, proposed_with_approver)
    assert "an approved revision needs approved by" in _broken(dataset, approved_without_date)
    assert "ECN-0003: the affected BOMs are not the headers that name it" in _broken(dataset, change_list)


# ---------- the EBOM -> MBOM map ----------

def test_every_design_line_maps_to_one_production_line(dataset):
    mapping = dataset["sim_ebom_mbom_map"]
    mbom = {(line["bom_id"], line["line_no"]): line for line in dataset["sim_mbom_lines"]}
    ebom = {(line["bom_id"], line["line_no"]): line for line in dataset["sim_ebom_lines"]}
    assert sorted((m["mbom_bom_id"], m["mbom_line_no"]) for m in mapping) == sorted(mbom)      # each MBOM line once
    same = [m for m in mapping if m["relation"] == "Same item"]
    assert sorted((m["ebom_bom_id"], m["ebom_line_no"]) for m in same) == sorted(ebom)         # each EBOM line once
    for m in same:
        design, made = ebom[(m["ebom_bom_id"], m["ebom_line_no"])], mbom[(m["mbom_bom_id"], m["mbom_line_no"])]
        assert design["component_item_code"] == made["component_item_code"] == m["component_item_code"]
        assert design["qty_per"] == made["qty_per"] and design["parent_item_code"] == made["parent_item_code"]
        assert m["ebom_bom_id"].split("-", 1)[1] == m["mbom_bom_id"].split("-", 1)[1]           # parent + revision
    items = _by(dataset["sim_items"], "item_code")
    only = [m for m in mapping if m["relation"] == "Manufacturing only"]
    assert all(m["ebom_bom_id"] is None and m["ebom_line_no"] is None for m in only)
    assert {items[m["component_item_code"]]["item_type"] for m in only} == {"Raw stock", "Consumable",
                                                                           "Purchased part"}
    fg = {m["component_item_code"]: m for m in mapping if m["mbom_bom_id"] == "MBOM-FG00849-A"}
    assert fg["PP-CTN-L"]["note"] == "Packaging" and fg["PP-CTN-L"]["relation"] == "Manufacturing only"
    assert fg["PP-FKM-L"]["relation"] == "Same item" and "1 % scrap" in fg["PP-FKM-L"]["note"]
    raw = next(m for m in mapping if m["mbom_bom_id"] == "MBOM-MC-TPRT-RM0008-A")
    assert (raw["component_item_code"], raw["relation"], raw["note"]) == (
        "RM0008", "Manufacturing only", "Raw stock the machined part is made from")


def test_verify_finds_a_broken_map(dataset):
    def missing(t):
        t["sim_ebom_mbom_map"] = [m for m in t["sim_ebom_mbom_map"]
                                  if (m["mbom_bom_id"], m["mbom_line_no"]) != ("MBOM-FG00849-A", 10)]

    def twice(t):          # a second MBOM line claims the same EBOM line
        rows = [m for m in t["sim_ebom_mbom_map"] if m["mbom_bom_id"] == "MBOM-FG00849-A"]
        first, carton = rows[0], next(m for m in rows if m["relation"] == "Manufacturing only")
        carton.update(relation="Same item", ebom_bom_id=first["ebom_bom_id"], ebom_line_no=first["ebom_line_no"])

    def designed_as_only(t):
        m = next(m for m in t["sim_ebom_mbom_map"] if m["relation"] == "Same item")
        m.update(relation="Manufacturing only", ebom_bom_id=None, ebom_line_no=None)

    assert "MBOM-FG00849-A line 10: the MBOM line is not in the EBOM -> MBOM map" in _broken(dataset, missing)
    assert "not the same item" in _broken(dataset, twice)
    text = _broken(dataset, designed_as_only)
    assert "'Manufacturing only', but the design BOM has the component" in text and "maps to 0 MBOM lines" in text


# ---------- supply policy ----------

def test_the_supply_policy_rules():
    assert bom_demo.SUPPLY_POLICY_BY_MATERIAL == {
        "Casing FC200": "Buy + outside process", "Casing ADC12": "Buy + outside process",
        "Cast iron housing blank": "Buy + outside process", "Shaft FC200": "Buy, direct to subcontractor"}
    policy = bom_demo.supply_policy
    assert policy("Raw stock", "Casing FC200") == "Buy + outside process"
    assert policy({"item_type": "Raw stock", "material": "Cast iron housing blank"}) == "Buy + outside process"
    assert policy({"item_type": "Raw stock", "material": "Shaft FC200"}) == "Buy, direct to subcontractor"
    assert policy("Raw stock", "Rotor FC200") == "Buy" and policy("Raw stock") == "Buy"
    assert policy({"item_type": "Machined component", "material": "Casing FC200"}) == "Make"      # raw stock only
    assert policy("Finished product") == policy("Subassembly") == "Assemble"
    assert policy("Purchased part") == policy("Consumable") == "Buy"
    with pytest.raises(ValueError):
        policy("Tool")


def test_every_item_has_its_supply_policy(dataset):
    items = dataset["sim_items"]
    assert all(i["supply_policy"] == bom_demo.supply_policy(i) for i in items)
    by_code = _by(items, "item_code")
    assert by_code["RM0006"]["supply_policy"] == "Buy + outside process"           # Casing FC200 type 6
    assert by_code["RM0002"]["supply_policy"] == "Buy, direct to subcontractor"    # Shaft FC200 type 2
    assert by_code["RM0008"]["supply_policy"] == "Buy"                             # Rotor SPCC
    assert by_code["MC-TPCS-RM0011"]["supply_policy"] == "Make"
    assert by_code["SA-TPH-123L"]["supply_policy"] == by_code["FG00849"]["supply_policy"] == "Assemble"
    assert {i["supply_policy"] for i in items} == set(bom_demo.SUPPLY_POLICIES)
    assert all((i["supply_policy"] in ("Assemble", "Make")) == (i["make_or_buy"] == "Make") for i in items)

    def wrong(t):
        next(i for i in t["sim_items"] if i["item_code"] == "RM0006")["supply_policy"] = "Buy"
    assert "RM0006: the supply policy 'Buy' does not fit" in _broken(dataset, wrong)


# ---------- tables and assumptions ----------

def test_new_tables_and_columns_are_described_and_synthetic(dataset):
    names = [t.name for t in bom_demo.TABLES]
    assert len(names) == 14 and {"sim_engineering_changes", "sim_ebom_mbom_map"} <= set(names)
    for table in bom_demo.TABLES:
        assert table.comment.startswith("SYNTHETIC") and "synthetic" in table.column_names
        assert all(comment.strip() for _, _, comment in table.columns)
        sql = table.create_sql()
        assert sql.count("COMMENT") == len(table.columns) + 1
        assert all(row["synthetic"] == "Y" for row in dataset[table.name]) and dataset[table.name]
    assert {"approval_status", "approved_by", "approved_at", "change_no"} <= set(bom_demo.HEADERS_TABLE.column_names)
    assert "supply_policy" in bom_demo.ITEMS_TABLE.column_names


def test_the_assumptions_list(dataset):
    rows = bom_demo.ASSUMPTIONS
    ids = [a["id"] for a in rows]
    assert ids == [f"BOM-{n:02d}" for n in range(1, len(rows) + 1)] and len(rows) >= 38
    for a in rows:
        assert set(a) == {"id", "area", "statement", "source", "approval_status"}
        assert a["approval_status"] == "Unverified" and a["area"] and len(a["statement"]) > 20
        assert a["source"] in ("Project assumption", "Item master", "Stock ledger", "Sales history")
    text = " ".join(a["statement"] for a in rows)
    for needed in ("ECN-0001", "ECN-0002", "ECN-0003", "PP-CPS-L", "Buy + outside process",
                   "Buy, direct to subcontractor", "Manufacturing only", "2027-01-01"):
        assert needed in text
    assert re.fullmatch(r"BOM-\d{2}", rows[-1]["id"])
