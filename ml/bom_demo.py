"""bom_demo.py - the SYNTHETIC bill-of-materials demonstration dataset (stage 1 of material planning, 10-Dec).

SS Manufacturing has finished goods, raw materials, stock and a sales forecast, but no bill of materials. This
command makes a small, connected DEMONSTRATION dataset and writes it into ss_gold as sim_* tables (the prefix says:
simulated). Every row it writes has synthetic = 'Y'. The BOM quantities, scrap rates, lead times of new items,
suppliers and synthetic stock are PROJECT ASSUMPTIONS - not the engineering data of any real company. The whole
model and every assumption: docs_design/bom_demo_data_model.md.

    venv\\Scripts\\python.exe ml\\bom_demo.py                 every trochoid pump, coolant pump and hydraulic motor
                                                             (1,101 products; the default since 14-Dec), into ss_gold
    venv\\Scripts\\python.exe ml\\bom_demo.py --dry-run       build and check, write nothing
    venv\\Scripts\\python.exe ml\\bom_demo.py --scope pilot   only the 6 pilot products (PILOT_CODES)
    docker compose --profile load run --rm --entrypoint python loader ml/bom_demo.py     (office Docker)

It is NOT a step of ml/run_ml.py and it writes nothing into ml_run_log. It can be run again at any time: its own
sim_* tables (TABLES below, never the machine tables of ml/maintenance.py, never dim_* / fact_* / ml_*) are dropped,
created and filled again; the same input gives exactly the same rows (no random draw depends on the run or on the
scope: each item's numbers come from SEED and its own code).

How the data is made
- Families and templates (TEMPLATES): one reviewed template per product family - Trochoid pump (TP), Coolant pump
  (CP), Hydraulic motor (HM). A template names the component ROLES (casing, rotor set, shaft, cover plate, seal,
  bearing, fasteners, motor, packaging ...), where each role sits (in the finished product or in its subassembly),
  its quantity, unit, scrap and whether the design BOM has it.
- Variants: a finished good of dim_products whose description reads '<family> <series>-<frame>-<suffix> <kW>kW
  (415V 50Hz)'. Its own description gives the series, the frame number, the suffix and the power; the power gives
  the size class (S up to 0.75 kW, M 1.5 - 2.2 kW, L from 3.7 kW). A product that does not read like this is left
  out (never guessed).
- The item of each role is picked by a fixed rule, never by a name that looks alike:
    * a role filled from the EXISTING item master names the material types it may use (e.g. the rotor set of a
      trochoid pump: 'Rotor FC200' or 'Rotor SPCC'); the pool = the loaded items of those types in code order; the
      variant takes pool[frame number mod pool size]. A substitute, where the template allows one, is the next
      item of the pool.
    * a NEW purchased part comes from NEW_PARTS by the variant's power (motor) or size class (bearing, coupling,
      fastener kits, carton); the nameplate is one item.
    * a machined component is one new item per family, role and raw item ('MC-<family><role>-<raw code>'), made
      from that raw item; a subassembly is one new item per family, frame number and size class
      ('SA-<tag>-<frame><size>'), so variants with the same frame and size share it.
- Engineering BOM (as designed): finished product -> subassembly, machined components, purchased parts;
  subassembly -> machined components, purchased parts. No raw stock, no consumables, no packaging, no scrap.
- Manufacturing BOM (what production uses): the same lines with their scrap, plus the raw stock of every machined
  component, the consumables (grease, hydraulic oil, packing tape) and the packaging (carton), and the substitutes.
- Revisions: every BOM is revision 'A' from BASE_DATE. A template may hold a later revision (TP: revision 'B').
- Supply: the lead time and the minimum inventory of an existing item come from the item master (a missing lead
  time: the median of its item group, as ml/reorder_plan.py does); new items get assumed values; suppliers are
  fictional. Stock and open supply of the EXISTING items are not copied: the plan reads them from the stock ledger
  and the item master (the same definitions as ml_reorder_plan). New purchased parts get synthetic stock
  (sim_stock) and some an open order (sim_incoming_supply), sized from the average monthly sales of the last 12
  months of the products that use them. Made items start with no stock (made to order).
- verify() checks the whole dataset before anything is written; a problem stops the run.
"""
import argparse
import math
import random
import re
import sys
from datetime import date, timedelta
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/bom_demo.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from ml import material_plan  # noqa: E402
from ml.db import GOLD_DB, MlTable, check_target, gold_engine, insert_rows, read_frame, run_ddl  # noqa: E402

SEED = 20261210
# the pilot: 2 finished goods per family that have a product forecast, sell every month and differ in size
PILOT_CODES = ("FG01241", "FG00849",      # Trochoid pump 0.75 kW (S) and 7.5 kW (L)
               "FG01581", "FG00653",      # Coolant pump 0.4 kW (S) and 7.5 kW (L)
               "FG02485", "FG02344")      # Hydraulic motor 1.5 kW (M) and 3.7 kW (L)
BASE_DATE = date(2024, 4, 1)              # revision 'A' of every BOM is effective from here (the start of the data)
VALID_UOMS = ("EA", "SET", "KG", "L", "M")
FINISHED, SUBASSEMBLY, MACHINED = "Finished product", "Subassembly", "Machined component"
RAW, PURCHASED, CONSUMABLE = "Raw stock", "Purchased part", "Consumable"
ITEM_TYPES = (FINISHED, SUBASSEMBLY, MACHINED, RAW, PURCHASED, CONSUMABLE)
MAKE, BUY = material_plan.MAKE, material_plan.BUY
EXISTING, NEW = "Existing item", "Synthetic item"
# what may sit under what (parent type -> component types)
ALLOWED_COMPONENTS = {FINISHED: (SUBASSEMBLY, MACHINED, PURCHASED, CONSUMABLE),
                      SUBASSEMBLY: (MACHINED, PURCHASED, CONSUMABLE),
                      MACHINED: (RAW,)}
DESCRIPTION = re.compile(r"^(?P<family>Trochoid pump|Coolant pump|Hydraulic motor) (?P<series>[A-Z]{2})-"
                         r"(?P<frame>\d{3})-(?P<suffix>\d[A-Z]) (?P<kw>\d+(?:\.\d+)?)kW \((?P<supply>[^)]*)\)$")
SIZE_LIMITS = (("S", 0.75), ("M", 2.2), ("L", float("inf")))        # size class = the first limit the kW fits under
SIZE_NAMES = {"S": "small", "M": "medium", "L": "large"}
MAKE_LEAD_DAYS = {SUBASSEMBLY: 3, MACHINED: 7}      # assumed days to make one lot
EXISTING_ORDER_MULTIPLE = 50     # the open supplier quantities of the item master are multiples of 50
DEFAULT_LEAD_TIME = 30           # no lead time anywhere in the item group
DAYS_PER_MONTH = 30.44
DEFAULT_MONTHLY_SALES = 10.0     # a product without sales in the last 12 months

SUPPLIERS = (   # fictional - ss_gold has no supplier data
    ("SUP01", "Synthetic Supplier 01 - castings and blanks"),
    ("SUP02", "Synthetic Supplier 02 - shafts and bar"),
    ("SUP03", "Synthetic Supplier 03 - motors and couplings"),
    ("SUP04", "Synthetic Supplier 04 - bearings and seals"),
    ("SUP05", "Synthetic Supplier 05 - fasteners and nameplates"),
    ("SUP06", "Synthetic Supplier 06 - packaging and consumables"))
# the start of an existing item's material type -> its supplier (every other raw material: SUP01)
SUPPLIER_OF_TYPE = (("Shaft", "SUP02"), ("Seal kit", "SUP04"), ("Packing tape", "SUP06"), ("Grease", "SUP06"),
                    ("Hydraulic oil", "SUP06"), ("Gloves", "SUP06"))
DEFAULT_SUPPLIER = "SUP01"

# NEW purchased parts: key -> (how it is chosen, uom, supplier, lead time days, minimum order, order multiple,
#                              {choice: (code suffix, description, unit cost INR)})  - all assumptions
NEW_PARTS = {
    "MOT": ("kw", "EA", "SUP03", 45, 5, 1, {
        0.4: ("0040", "Electric motor 0.4 kW 415 V 50 Hz", 4200),
        0.75: ("0075", "Electric motor 0.75 kW 415 V 50 Hz", 5600),
        1.5: ("0150", "Electric motor 1.5 kW 415 V 50 Hz", 8200),
        2.2: ("0220", "Electric motor 2.2 kW 415 V 50 Hz", 10500),
        3.7: ("0370", "Electric motor 3.7 kW 415 V 50 Hz", 14800),
        7.5: ("0750", "Electric motor 7.5 kW 415 V 50 Hz", 26500)}),
    "CPL": ("size", "EA", "SUP03", 30, 10, 10, {
        "S": ("S", "Shaft coupling, small frame", 320), "M": ("M", "Shaft coupling, medium frame", 480),
        "L": ("L", "Shaft coupling, large frame", 760)}),
    "BRG": ("size", "EA", "SUP04", 30, 100, 50, {
        "S": ("S", "Ball bearing, small frame", 180), "M": ("M", "Ball bearing, medium frame", 260),
        "L": ("L", "Ball bearing, large frame", 420)}),
    "FKH": ("size", "SET", "SUP05", 20, 100, 100, {
        "S": ("S", "Fastener kit, assembly, small frame", 60), "M": ("M", "Fastener kit, assembly, medium frame", 85),
        "L": ("L", "Fastener kit, assembly, large frame", 120)}),
    "FKM": ("size", "SET", "SUP05", 20, 100, 100, {
        "S": ("S", "Fastener kit, mounting, small frame", 45), "M": ("M", "Fastener kit, mounting, medium frame", 60),
        "L": ("L", "Fastener kit, mounting, large frame", 90)}),
    "NPL": (None, "EA", "SUP05", 15, 500, 500, {None: ("01", "Nameplate, blank", 18)}),
    "CTN": ("size", "EA", "SUP06", 15, 100, 50, {
        "S": ("S", "Carton box, small", 70), "M": ("M", "Carton box, medium", 110), "L": ("L", "Carton box, large", 180)}),
}


def by_size(small, medium, large):
    """A template quantity that depends on the size class."""
    return {"S": small, "M": medium, "L": large}


def _line(parent, role, kind, qty=1, uom="EA", scrap=0, ebom=True, substitute=False, **more):
    """One template line. parent 'FG' (the finished product) or 'SA' (its subassembly). kind: 'SA' the
    subassembly itself, 'MC' a machined component (tag, name, raw = material types of its raw stock, raw_scrap),
    'EXISTING' an item of the loaded item master (types, item_type), 'NEW' a new purchased part (part = NEW_PARTS
    key). scrap = % lost in assembly (manufacturing BOM only); ebom False = not in the design BOM (consumables,
    packaging); substitute True = the next item of the pool may replace it."""
    return {"parent": parent, "role": role, "kind": kind, "qty": qty, "uom": uom, "scrap": scrap, "ebom": ebom,
            "substitute": substitute, **more}


def _common_fg_lines():
    """The lines every family has in the finished product: mounting fasteners, nameplate, carton, packing tape."""
    return [
        _line("FG", "Mounting fasteners", "NEW", part="FKM", uom="SET", scrap=1),
        _line("FG", "Nameplate", "NEW", part="NPL", scrap=1),
        _line("FG", "Carton", "NEW", part="CTN", scrap=2, ebom=False),
        _line("FG", "Packing tape", "EXISTING", types=("Packing tape",), item_type=CONSUMABLE,
              qty=by_size(0.03, 0.05, 0.08), scrap=5, ebom=False, substitute=True),
    ]


# The reviewed family templates. Every quantity, scrap rate and material here is a PROJECT ASSUMPTION.
TEMPLATES = {
    "TP": {
        "name": "Trochoid pump", "category": "Trochoid pumps", "sa_tag": "TPH", "sa_name": "Pump head assembly",
        "design": "Internal-gear pump: a trochoid rotor set turns in a cast casing, driven by an electric motor "
                  "through a shaft coupling.",
        "lines": [
            _line("FG", "Pump head", "SA"),
            _line("FG", "Motor", "NEW", part="MOT"),
            _line("FG", "Coupling", "NEW", part="CPL"),
            *_common_fg_lines(),
            _line("SA", "Casing", "MC", tag="CS", name="Machined pump casing", raw=("Casing FC200",), raw_scrap=3),
            _line("SA", "Rotor set", "MC", tag="RT", name="Finished trochoid rotor set",
                  raw=("Rotor FC200", "Rotor SPCC"), raw_scrap=4, substitute=True),
            _line("SA", "Shaft", "MC", tag="SH", name="Ground drive shaft", raw=("Shaft FC200",), raw_scrap=2),
            _line("SA", "Cover plate", "MC", tag="CV", name="Machined cover plate", raw=("Cover plate SUS304",),
                  raw_scrap=2),
            _line("SA", "Seal", "EXISTING", types=("Seal kit SUS304",), item_type=PURCHASED, substitute=True),
            _line("SA", "Bearing", "NEW", part="BRG", qty=2),
            _line("SA", "Assembly fasteners", "NEW", part="FKH", uom="SET", scrap=1),
            _line("SA", "Assembly grease", "EXISTING", types=("Grease",), item_type=CONSUMABLE,
                  qty=by_size(0.01, 0.02, 0.03), scrap=5, ebom=False),
        ],
        # a later revision of the finished product's BOMs (a design change: the design and the production BOM)
        "revisions": [{"revision": "B", "effective_from": date(2027, 1, 1),
                       "note": "Second mounting fastener kit for the added base plate (project assumption).",
                       "qty": {"Mounting fasteners": 2}}],
    },
    "CP": {
        "name": "Coolant pump", "category": "Coolant pumps", "sa_tag": "CPE", "sa_name": "Pump end assembly",
        "design": "Immersion coolant pump: an impeller in an aluminium pump body on the extended shaft of a "
                  "flange-mounted electric motor (no coupling).",
        "lines": [
            _line("FG", "Pump end", "SA"),
            _line("FG", "Motor", "NEW", part="MOT"),
            *_common_fg_lines(),
            _line("SA", "Casing", "MC", tag="CS", name="Machined pump body", raw=("Casing ADC12",), raw_scrap=3),
            _line("SA", "Rotor set", "MC", tag="RT", name="Finished impeller", raw=("Rotor ADC12",), raw_scrap=4,
                  substitute=True),
            _line("SA", "Shaft", "MC", tag="SH", name="Ground pump shaft", raw=("Shaft FC200",), raw_scrap=2),
            _line("SA", "Cover plate", "MC", tag="CV", name="Machined suction cover", raw=("Cover plate ADC12",),
                  raw_scrap=2),
            _line("SA", "Seal", "EXISTING", types=("Seal kit SUS304",), item_type=PURCHASED, substitute=True),
            _line("SA", "Bearing", "NEW", part="BRG", qty=2),
            _line("SA", "Assembly fasteners", "NEW", part="FKH", uom="SET", scrap=1),
            _line("SA", "Assembly grease", "EXISTING", types=("Grease",), item_type=CONSUMABLE,
                  qty=by_size(0.01, 0.02, 0.03), scrap=5, ebom=False),
        ],
    },
    "HM": {
        "name": "Hydraulic motor", "category": "Hydraulic motors", "sa_tag": "HMR",
        "sa_name": "Rotating group assembly",
        "design": "Gerotor-type hydraulic motor: a rotating group (rotor set, output shaft, bearings) in a cast iron "
                  "housing closed by an end cover. No electric motor; the kW in its name is its rated output.",
        "lines": [
            _line("FG", "Rotating group", "SA"),
            _line("FG", "Housing", "MC", tag="HS", name="Machined motor housing", raw=("Cast iron housing blank",),
                  raw_scrap=3),
            _line("FG", "Cover plate", "MC", tag="CV", name="Machined end cover", raw=("Cover plate SUS304",),
                  raw_scrap=2),
            _line("FG", "Seal", "EXISTING", types=("Seal kit SUS304",), item_type=PURCHASED, substitute=True),
            _line("FG", "Assembly fasteners", "NEW", part="FKH", uom="SET", scrap=1),
            _line("FG", "Test oil", "EXISTING", types=("Hydraulic oil",), item_type=CONSUMABLE,
                  qty=by_size(0.02, 0.03, 0.05), scrap=5, ebom=False, substitute=True),
            *_common_fg_lines(),
            _line("SA", "Rotor set", "MC", tag="RT", name="Finished gerotor set", raw=("Rotor FC200", "Rotor SPCC"),
                  raw_scrap=4, substitute=True),
            _line("SA", "Shaft", "MC", tag="SH", name="Ground output shaft", raw=("Shaft FC200",), raw_scrap=2),
            _line("SA", "Bearing", "NEW", part="BRG", qty=2),
        ],
    },
}
FAMILY_OF_NAME = {t["name"]: code for code, t in TEMPLATES.items()}

# ---------- the tables ----------

SYNTHETIC = ("synthetic", "CHAR(1) NOT NULL", "'Y' = this row was generated for the demonstration (a project "
             "assumption, not real engineering data), always.")
MADE_BY = "SYNTHETIC demonstration data made by ml/bom_demo.py (not real engineering data of any company)."

ITEMS_TABLE = MlTable("sim_items", (
    "SYNTHETIC item master of the bill-of-materials demo: one row per item used in a BOM - the finished products, "
    "the existing raw materials / consumables they use (item_origin 'Existing item', -> dim_products) and the new "
    "subassemblies, machined components and purchased parts (item_origin 'Synthetic item'). " + MADE_BY), [
    ("item_code", "VARCHAR(40) NOT NULL", "Item code: an existing code (e.g. 'FG00849', 'RM0001', 'CO00004') or a new one ('SA-TPH-123L' subassembly, 'MC-TPRT-RM0008' machined component, 'PP-MOT-0750' purchased part)."),
    ("description", "VARCHAR(255) NOT NULL", "Item description (an existing item: from dim_products)."),
    ("item_type", "VARCHAR(20) NOT NULL", "'Finished product', 'Subassembly', 'Machined component', 'Raw stock', 'Purchased part' or 'Consumable' (the type is a project assumption, also for an existing item)."),
    ("make_or_buy", "VARCHAR(4) NOT NULL", "'Make' = made in the plant (finished product, subassembly, machined component); 'Buy' = purchased."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of measure of stock and BOM quantities: 'EA' (each: one stock unit) or 'SET'. An assumption for existing items (the item master has no unit)."),
    ("item_origin", "VARCHAR(15) NOT NULL", "'Existing item' = a loaded item of dim_products; 'Synthetic item' = generated, exists only in the sim_ tables."),
    ("product_id", "INT", "-> dim_products.product_id of an existing item; NULL for a synthetic item."),
    ("family_code", "VARCHAR(4)", "Product family of a finished product / subassembly / machined component: 'TP', 'CP', 'HM' (-> sim_product_families); NULL for bought items (shared)."),
    ("role", "VARCHAR(40)", "The template role the item fills, e.g. 'Rotor set', 'Motor', 'Packing tape' (the raw stock of a machined component: 'Raw stock of <role>')."),
    ("material", "VARCHAR(100)", "Material type: of an existing item its description without the number ('Rotor FC200'); of a machined component the type of its raw stock."),
    ("size_class", "VARCHAR(1)", "'S', 'M' or 'L' when the item belongs to one size class, else NULL."),
    ("low_level_code", "TINYINT NOT NULL", "Deepest BOM level the item is used at: 0 = finished product, 1 = directly in it, 2, 3."),
    ("std_cost_inr", "DECIMAL(15,2)", "Standard cost per unit, INR: a bought existing item = the item master price; a new bought item = an assumed price; a made item = the material cost of its manufacturing BOM (no labour, no overhead). NULL for a finished product."),
    SYNTHETIC,
], primary_key=["item_code"], indexes=["item_type"])

FAMILIES_TABLE = MlTable("sim_product_families", (
    "SYNTHETIC product families of the BOM demo: one row per family template (TP trochoid pump, CP coolant pump, "
    "HM hydraulic motor). " + MADE_BY), [
    ("family_code", "VARCHAR(4) NOT NULL", "'TP', 'CP' or 'HM'."),
    ("family_name", "VARCHAR(40) NOT NULL", "'Trochoid pump', 'Coolant pump' or 'Hydraulic motor'."),
    ("product_category", "VARCHAR(50) NOT NULL", "The dim_products.product_category the family covers."),
    ("subassembly_name", "VARCHAR(60)", "Name of the family's subassembly, e.g. 'Pump head assembly'."),
    ("design_assumption", "VARCHAR(255)", "The assumed design of the family, in one sentence."),
    ("template_revision", "VARCHAR(4) NOT NULL", "Revision of the family template (the newest BOM revision it makes)."),
    ("variants", "INT NOT NULL", "Finished products of the family in this dataset."),
    SYNTHETIC,
], primary_key=["family_code"])

TEMPLATE_TABLE = MlTable("sim_family_template_lines", (
    "SYNTHETIC family templates of the BOM demo: one row per family and component ROLE - where the role sits, how "
    "its item is picked for a variant, its quantity, unit, scrap and whether the design BOM has it. " + MADE_BY), [
    ("family_code", "VARCHAR(4) NOT NULL", "-> sim_product_families.family_code."),
    ("line_no", "SMALLINT NOT NULL", "Line number inside the family template."),
    ("parent_level", "VARCHAR(20) NOT NULL", "'Finished product' or 'Subassembly': where the role sits."),
    ("role", "VARCHAR(40) NOT NULL", "Component role, e.g. 'Casing', 'Rotor set', 'Shaft', 'Seal', 'Bearing', 'Motor', 'Carton'."),
    ("component_type", "VARCHAR(20) NOT NULL", "Item type of the role's item."),
    ("pick_rule", "VARCHAR(255) NOT NULL", "How the item is chosen for a variant (never by a similar name)."),
    ("qty_s", "DECIMAL(12,4) NOT NULL", "Quantity per parent for size class S."),
    ("qty_m", "DECIMAL(12,4) NOT NULL", "Quantity per parent for size class M."),
    ("qty_l", "DECIMAL(12,4) NOT NULL", "Quantity per parent for size class L."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of the quantity."),
    ("scrap_pct", "DECIMAL(5,2) NOT NULL", "Scrap in assembly, % (manufacturing BOM)."),
    ("raw_material_types", "VARCHAR(120)", "A machined component: the material types its raw stock is picked from."),
    ("raw_scrap_pct", "DECIMAL(5,2)", "A machined component: machining scrap of its raw stock, %."),
    ("in_engineering_bom", "CHAR(1) NOT NULL", "'Y' = part of the design; 'N' = production only (consumables, packaging)."),
    ("substitute_allowed", "CHAR(1) NOT NULL", "'Y' = the next item of the pool may replace the picked item (for a machined component: its raw stock)."),
    SYNTHETIC,
], primary_key=["family_code", "line_no"])

VARIANTS_TABLE = MlTable("sim_product_variants", (
    "SYNTHETIC product variants of the BOM demo: one row per finished product in scope with the attributes read "
    "from its own description (series, frame number, suffix, power) and its size class. product_code -> "
    "dim_products.product_code. " + MADE_BY), [
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code of the real finished good, e.g. 'FG00849' (-> dim_products.product_code)."),
    ("product_id", "INT NOT NULL", "-> dim_products.product_id."),
    ("product_description", "VARCHAR(255)", "Its description from dim_products, e.g. 'Trochoid pump PR-123-2C 7.5kW (415V 50Hz)'."),
    ("family_code", "VARCHAR(4) NOT NULL", "-> sim_product_families.family_code."),
    ("series", "VARCHAR(4) NOT NULL", "Series letters of the description, e.g. 'PR'."),
    ("frame_no", "SMALLINT NOT NULL", "Frame number of the description, e.g. 123: the number the item-picking rule uses."),
    ("suffix", "VARCHAR(4) NOT NULL", "Suffix of the description, e.g. '2C'."),
    ("power_kw", "DECIMAL(6,2) NOT NULL", "Power in kW from the description."),
    ("size_class", "VARCHAR(1) NOT NULL", "'S' (up to 0.75 kW), 'M' (1.5 - 2.2 kW) or 'L' (from 3.7 kW)."),
    ("subassembly_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code of its subassembly."),
    ("avg_monthly_sales_12m", "DECIMAL(15,2)", "Average net units invoiced per month in the 12 months before the stock date (sizes the synthetic stock)."),
    ("pilot", "CHAR(1) NOT NULL", "'Y' = one of the stage-1 pilot products."),
    SYNTHETIC,
], primary_key=["product_code"], indexes=["family_code"])

HEADERS_TABLE = MlTable("sim_bom_headers", (
    "SYNTHETIC bill-of-materials headers: one row per parent item, BOM type and revision, with its effective "
    "dates. bom_type 'EBOM' = engineering BOM (as designed, lines in sim_ebom_lines), 'MBOM' = manufacturing BOM "
    "(what production uses, lines in sim_mbom_lines). " + MADE_BY), [
    ("bom_id", "VARCHAR(60) NOT NULL", "BOM id, e.g. 'MBOM-FG00849-A' (type - parent - revision)."),
    ("bom_type", "VARCHAR(4) NOT NULL", "'EBOM' (engineering, as designed) or 'MBOM' (manufacturing). Never mix the two."),
    ("parent_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the item this BOM makes."),
    ("revision", "VARCHAR(4) NOT NULL", "Revision letter, 'A', 'B' ..."),
    ("effective_from", "DATE NOT NULL", "First day the revision is valid."),
    ("effective_to", "DATE", "Last day it is valid; NULL = still valid."),
    ("base_qty", "DECIMAL(12,4) NOT NULL", "The parent quantity the line quantities are for (always 1)."),
    ("status", "VARCHAR(12) NOT NULL", "'Released' (the newest revision) or 'Superseded'."),
    ("family_code", "VARCHAR(4)", "-> sim_product_families.family_code the BOM was made from."),
    ("change_note", "VARCHAR(255)", "What the revision changed ('First issue' for revision A)."),
    SYNTHETIC,
], primary_key=["bom_id"], indexes=["parent_item_code"])

_LINE_COLUMNS = [
    ("bom_id", "VARCHAR(60) NOT NULL", "-> sim_bom_headers.bom_id."),
    ("line_no", "SMALLINT NOT NULL", "Line number inside the BOM."),
    ("parent_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the item made (same as the header)."),
    ("component_item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code: the component."),
    ("role", "VARCHAR(40) NOT NULL", "The template role the component fills, e.g. 'Rotor set'."),
    ("qty_per", "DECIMAL(12,4) NOT NULL", "Quantity of the component per 1 parent, WITHOUT scrap (an assumption)."),
    ("uom", "VARCHAR(5) NOT NULL", "Unit of qty_per (the component's unit)."),
]
EBOM_TABLE = MlTable("sim_ebom_lines", (
    "SYNTHETIC ENGINEERING BOM lines (as designed): one row per BOM revision and designed component - "
    "subassemblies, machined components and purchased parts; no raw stock, consumables, packaging or scrap. "
    + MADE_BY), [*_LINE_COLUMNS, SYNTHETIC], primary_key=["bom_id", "line_no"],
    indexes=["parent_item_code", "component_item_code"])
MBOM_TABLE = MlTable("sim_mbom_lines", (
    "SYNTHETIC MANUFACTURING BOM lines (what production uses): one row per BOM revision and component - the "
    "designed components plus raw stock, consumables and packaging, each with its scrap. Requirement of a component "
    "per parent = qty_per x (1 + scrap_pct / 100). " + MADE_BY), [
    *_LINE_COLUMNS,
    ("scrap_pct", "DECIMAL(5,2) NOT NULL", "Expected scrap, % of qty_per (ALREADY a percent): machining scrap of raw stock, loss in assembly, waste of consumables."),
    ("gross_qty_per", "DECIMAL(12,6) NOT NULL", "qty_per x (1 + scrap_pct / 100): what one parent uses including scrap."),
    ("has_substitute", "CHAR(1) NOT NULL", "'Y' = sim_mbom_substitutes names an item that may replace this component."),
    SYNTHETIC,
], primary_key=["bom_id", "line_no"], indexes=["parent_item_code", "component_item_code"])

SUBSTITUTES_TABLE = MlTable("sim_mbom_substitutes", (
    "SYNTHETIC substitutes of manufacturing BOM lines: one row per BOM line and item that may replace its "
    "component. The material plan does not use substitutes by itself; it shows them. " + MADE_BY), [
    ("bom_id", "VARCHAR(60) NOT NULL", "-> sim_mbom_lines.bom_id."),
    ("line_no", "SMALLINT NOT NULL", "-> sim_mbom_lines.line_no."),
    ("priority", "TINYINT NOT NULL", "1 = the first substitute to use."),
    ("component_item_code", "VARCHAR(40) NOT NULL", "The component of the line (-> sim_items.item_code)."),
    ("substitute_item_code", "VARCHAR(40) NOT NULL", "The item that may replace it (-> sim_items.item_code), of the same item type and material pool."),
    ("ratio", "DECIMAL(8,4) NOT NULL", "Units of the substitute per unit of the component (1 = one for one)."),
    ("note", "VARCHAR(255)", "Why it may be used."),
    SYNTHETIC,
], primary_key=["bom_id", "line_no", "priority"], indexes=["component_item_code", "substitute_item_code"])

SUPPLIERS_TABLE = MlTable("sim_suppliers", (
    "SYNTHETIC suppliers of the BOM demo (fictional - the loaded data has no suppliers): one row per supplier. "
    + MADE_BY), [
    ("supplier_id", "VARCHAR(8) NOT NULL", "Supplier id, e.g. 'SUP01'."),
    ("supplier_name", "VARCHAR(80) NOT NULL", "Fictional name that says what it supplies."),
    SYNTHETIC,
], primary_key=["supplier_id"])

PLANNING_TABLE = MlTable("sim_item_planning", (
    "SYNTHETIC planning data of the BOM demo: one row per component item - supplier, lead time, safety stock, "
    "lot-size rule and unit cost. The *_source columns say what comes from the item master and what is assumed. "
    + MADE_BY), [
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code."),
    ("supplier_id", "VARCHAR(8)", "-> sim_suppliers.supplier_id (fictional); NULL for a made item."),
    ("lead_time_days", "SMALLINT NOT NULL", "Bought: days from order to receipt. Made: assumed days to make a lot."),
    ("lead_time_source", "VARCHAR(30) NOT NULL", "'Item master' (dim_products.lead_time_days), 'Item group median' (not set in the item master) or 'Assumption'."),
    ("safety_stock", "DECIMAL(15,3) NOT NULL", "Stock to keep in reserve (0 for a made item)."),
    ("safety_stock_source", "VARCHAR(30) NOT NULL", "'Item master minimum' (dim_products.minimum_inventory_qty) or 'Assumption'."),
    ("min_order_qty", "DECIMAL(15,3) NOT NULL", "Smallest quantity one order may have (0 for a made item)."),
    ("order_multiple", "DECIMAL(15,3) NOT NULL", "An order is a multiple of this quantity."),
    ("unit_cost_inr", "DECIMAL(15,2)", "Cost per unit, INR (= sim_items.std_cost_inr)."),
    ("unit_cost_source", "VARCHAR(30) NOT NULL", "'Item master', 'Stock ledger', 'Assumption' or 'BOM material cost'."),
    ("nominal_monthly_use", "DECIMAL(15,3)", "Use per month if the products sold like their last 12 months (average sales x BOM quantity with scrap): sizes the synthetic stock and safety stock."),
    SYNTHETIC,
], primary_key=["item_code"])

STOCK_TABLE = MlTable("sim_stock", (
    "SYNTHETIC stock on hand of the NEW (synthetic) bought items on the stock date. The stock of an existing item "
    "is NOT here: it is the 'Closing balance' of the newest stock report in fact_stock_ledger. " + MADE_BY), [
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code (a synthetic item)."),
    ("stock_date", "DATE NOT NULL", "The stock date: the newest fact_stock_ledger.report_date when the data was generated."),
    ("on_hand_qty", "DECIMAL(15,3) NOT NULL", "Quantity on hand (generated: 0.3 - 3 months of nominal use)."),
    ("cover_months", "DECIMAL(6,2)", "The months of nominal use the quantity was generated for."),
    SYNTHETIC,
], primary_key=["item_code"])

SUPPLY_TABLE = MlTable("sim_incoming_supply", (
    "SYNTHETIC open purchase orders of the NEW (synthetic) bought items: one row per open order with its due date. "
    "The open supply of an existing item is NOT here: it is dim_products.ordered_from_supplier_qty. " + MADE_BY), [
    ("supply_id", "VARCHAR(20) NOT NULL", "Order id, e.g. 'SIM-PO-0001'."),
    ("item_code", "VARCHAR(40) NOT NULL", "-> sim_items.item_code (a synthetic item)."),
    ("supplier_id", "VARCHAR(8)", "-> sim_suppliers.supplier_id."),
    ("order_date", "DATE NOT NULL", "When it was ordered (on or before the stock date)."),
    ("due_date", "DATE NOT NULL", "When it is due to arrive."),
    ("open_qty", "DECIMAL(15,3) NOT NULL", "Quantity still to arrive."),
    SYNTHETIC,
], primary_key=["supply_id"], indexes=["item_code"])

TABLES = [ITEMS_TABLE, FAMILIES_TABLE, TEMPLATE_TABLE, VARIANTS_TABLE, HEADERS_TABLE, EBOM_TABLE, MBOM_TABLE,
          SUBSTITUTES_TABLE, SUPPLIERS_TABLE, PLANNING_TABLE, STOCK_TABLE, SUPPLY_TABLE]


# ---------- small helpers ----------

def material_type(description):
    """'Cast iron housing blank 419' -> 'Cast iron housing blank'; 'Rotor FC200 type 1' -> 'Rotor FC200' (the same
    rule as ml/reorder_plan.material_type, copied so this command needs no model library)."""
    name = re.sub(r"\s+", " ", str(description or "")).strip()
    return re.sub(r"\s+(type\s+)?\d+$", "", name, flags=re.I).strip() or name


def size_class(kw):
    return next(name for name, limit in SIZE_LIMITS if kw <= limit)


def parse_variant(description):
    """The attributes a finished good's own description gives, or None when it does not read like a variant:
    {"family_code", "series", "frame_no", "suffix", "power_kw", "size_class"}."""
    found = DESCRIPTION.match(re.sub(r"\s+", " ", str(description or "")).strip())
    if not found:
        return None
    kw = float(found["kw"])
    return {"family_code": FAMILY_OF_NAME[found["family"]], "series": found["series"], "frame_no": int(found["frame"]),
            "suffix": found["suffix"], "power_kw": kw, "size_class": size_class(kw)}


def pick(pool, frame_no, step=0):
    """The item-picking rule: pool[(frame number + step) mod pool size] (step 1 = the substitute)."""
    return pool[(frame_no + step) % len(pool)]


def _qty(line, size):
    return float(line["qty"][size] if isinstance(line["qty"], dict) else line["qty"])


def _rng(*key):
    """A random generator that depends only on SEED and the key (an item code): the same numbers on every run
    and for every scope."""
    return random.Random(f"{SEED}:" + ":".join(str(k) for k in key))


def _median(values):
    values = sorted(values)
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def _number(value):
    """A number of the item master, or None (None / NaN)."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def pick_rule_text(line):
    if line["kind"] == "SA":
        return "The family's subassembly: one per family, frame number and size class."
    if line["kind"] == "MC":
        return ("New machined component, one per family, role and raw item; its raw stock = the existing items of "
                f"{' / '.join(line['raw'])} in code order, item [frame number mod pool size].")
    if line["kind"] == "EXISTING":
        return f"Existing items of {' / '.join(line['types'])} in code order, item [frame number mod pool size]."
    return {"kw": "New purchased part chosen by the variant's power (kW).",
            "size": "New purchased part chosen by the variant's size class (S / M / L).",
            None: "One new purchased part for every variant."}[NEW_PARTS[line["part"]][0]]


def boms_of(headers, lines, bom_type="MBOM"):
    """{parent: [revision, ...]} for material_plan from header and line rows (dicts) of one BOM type."""
    by_id = {}
    for line in lines:
        by_id.setdefault(line["bom_id"], []).append(
            {"component": line["component_item_code"], "qty": float(line["qty_per"]),
             "scrap_pct": float(line.get("scrap_pct") or 0), "uom": line.get("uom")})
    out = {}
    for h in headers:
        if h["bom_type"] == bom_type:
            out.setdefault(h["parent_item_code"], []).append(
                {"revision": h["revision"], "effective_from": h["effective_from"],
                 "effective_to": h.get("effective_to"), "lines": by_id.get(h["bom_id"], [])})
    return out


# ---------- building the dataset ----------

def build(products, monthly_sales, stock_date, codes=PILOT_CODES):
    """The whole dataset as {table name: rows} (+ "_summary": text lines).

    products       the item master rows needed: dicts with product_id, product_code, product_description,
                   item_group, product_category, amount, lead_time_days, minimum_inventory_qty, ledger_unit_cost
    monthly_sales  {product_code: average net units invoiced per month in the last 12 months}
    stock_date     the newest stock report date (the synthetic stock is 'as of' it)
    codes          the finished products in scope (a code that is missing or does not read like a variant of a
                   family is left out and named in the summary); None = every product of the families' categories
    """
    by_code = {p["product_code"]: p for p in products}
    categories = {t["category"] for t in TEMPLATES.values()}
    if codes is None:
        codes = sorted(p["product_code"] for p in products
                       if p.get("item_group") == "Finished goods" and p.get("product_category") in categories)
    # the pools of existing items per material type, in code order; the median lead time per item group
    pools, group_lead = {}, {}
    for p in sorted(products, key=lambda p: p["product_code"]):
        if p.get("item_group") in ("Raw material", "Consumables"):
            pools.setdefault(material_type(p["product_description"]), []).append(p)
            if (_number(p.get("lead_time_days")) or 0) > 0:
                group_lead.setdefault(p["item_group"], []).append(int(p["lead_time_days"]))
    group_lead = {group: int(round(_median(days))) for group, days in group_lead.items()}

    items, planning, variants, skipped = {}, {}, [], []
    headers, ebom, mbom, substitutes = [], [], [], []
    made_boms = {}            # item code -> the lines of its one BOM (subassembly / machined component), to share

    def existing_item(p, item_type, role):
        code = p["product_code"]
        if code in items:
            if items[code]["item_type"] != item_type:
                raise ValueError(f"{code} is used as {items[code]['item_type']} and as {item_type}")
            return code
        kind = material_type(p["product_description"])
        items[code] = {"item_code": code, "description": p["product_description"], "item_type": item_type,
                       "make_or_buy": BUY, "uom": "EA", "item_origin": EXISTING, "product_id": int(p["product_id"]),
                       "family_code": None, "role": role, "material": kind, "size_class": None}
        cost, source = _number(p.get("amount")) or 0.0, "Item master"
        if not cost:
            cost, source = _number(p.get("ledger_unit_cost")) or 0.0, "Stock ledger"
        own = _number(p.get("lead_time_days")) or 0
        planning[code] = {
            "item_code": code,
            "supplier_id": next((s for start, s in SUPPLIER_OF_TYPE if kind.startswith(start)), DEFAULT_SUPPLIER),
            "lead_time_days": int(own) if own > 0 else group_lead.get(p["item_group"], DEFAULT_LEAD_TIME),
            "lead_time_source": "Item master" if own > 0 else "Item group median",
            "safety_stock": _number(p.get("minimum_inventory_qty")) or 0.0,
            "safety_stock_source": "Item master minimum",
            "min_order_qty": float(EXISTING_ORDER_MULTIPLE), "order_multiple": float(EXISTING_ORDER_MULTIPLE),
            "unit_cost_inr": round(cost, 2), "unit_cost_source": source}
        return code

    def new_part(key, v, role):
        by, uom, supplier, lead, minimum, multiple, choices = NEW_PARTS[key]
        choice = {"kw": v["power_kw"], "size": v["size_class"], None: None}[by]
        if choice not in choices:
            raise KeyError(f"No {key} part for {choice}")
        suffix, name, cost = choices[choice]
        code = f"PP-{key}-{suffix}"
        if code not in items:
            items[code] = {"item_code": code, "description": name + " (synthetic item)", "item_type": PURCHASED,
                           "make_or_buy": BUY, "uom": uom, "item_origin": NEW, "product_id": None,
                           "family_code": None, "role": role, "material": None,
                           "size_class": choice if by == "size" else None}
            planning[code] = {"item_code": code, "supplier_id": supplier, "lead_time_days": lead,
                              "lead_time_source": "Assumption", "safety_stock": 0.0,      # set from the use below
                              "safety_stock_source": "Assumption", "min_order_qty": float(minimum),
                              "order_multiple": float(multiple), "unit_cost_inr": float(cost),
                              "unit_cost_source": "Assumption"}
        return code

    def made_item(code, description, item_type, family, role, material, size):
        if code not in items:
            items[code] = {"item_code": code, "description": description + " (synthetic item)",
                           "item_type": item_type, "make_or_buy": MAKE, "uom": "EA", "item_origin": NEW,
                           "product_id": None, "family_code": family, "role": role, "material": material,
                           "size_class": size}
            planning[code] = {"item_code": code, "supplier_id": None, "lead_time_days": MAKE_LEAD_DAYS[item_type],
                              "lead_time_source": "Assumption", "safety_stock": 0.0,
                              "safety_stock_source": "Assumption", "min_order_qty": 0.0, "order_multiple": 1.0,
                              "unit_cost_inr": None, "unit_cost_source": "BOM material cost"}
        return code

    def add_bom(parent, family, lines, revision="A", start=BASE_DATE, end=None, note="First issue",
                status="Released"):
        """One EBOM and one MBOM revision of parent from the resolved lines
        [(component, role, qty, uom, scrap, in_ebom, substitute code or None, substitute note)]."""
        for bom_type, table in (("EBOM", ebom), ("MBOM", mbom)):
            chosen = [row for row in lines if bom_type == "MBOM" or row[5]]
            if not chosen:
                continue          # a machined component has no design BOM: it is one designed part
            bom_id = f"{bom_type}-{parent}-{revision}"
            headers.append({"bom_id": bom_id, "bom_type": bom_type, "parent_item_code": parent,
                            "revision": revision, "effective_from": start, "effective_to": end, "base_qty": 1.0,
                            "status": status, "family_code": family, "change_note": note, "synthetic": "Y"})
            for n, (component, role, qty, uom, scrap, _, substitute, why) in enumerate(chosen, start=1):
                row = {"bom_id": bom_id, "line_no": n * 10, "parent_item_code": parent,
                       "component_item_code": component, "role": role, "qty_per": round(qty, 4), "uom": uom,
                       "synthetic": "Y"}
                if bom_type == "MBOM":
                    row.update({"scrap_pct": float(scrap),
                                "gross_qty_per": round(material_plan.gross_qty(qty, scrap), 6),
                                "has_substitute": "Y" if substitute else "N"})
                    if substitute:
                        substitutes.append({"bom_id": bom_id, "line_no": n * 10, "priority": 1,
                                            "component_item_code": component, "substitute_item_code": substitute,
                                            "ratio": 1.0, "note": why, "synthetic": "Y"})
                table.append(row)

    def resolve(line, v, family):
        """A template line for a variant -> (component, role, qty, uom, scrap, in_ebom, substitute, note)."""
        frame = v["frame_no"]
        qty = _qty(line, v["size_class"])
        if line["kind"] == "SA":
            return (v["subassembly_code"], line["role"], qty, "EA", line["scrap"], True, None, None)
        if line["kind"] == "NEW":
            code = new_part(line["part"], v, line["role"])
            return (code, line["role"], qty, items[code]["uom"], line["scrap"], line["ebom"], None, None)
        if line["kind"] == "EXISTING":
            pool = sorted((p for kind in line["types"] for p in pools.get(kind, ())),
                          key=lambda p: p["product_code"])
            if not pool:
                raise LookupError(f"No existing item of {line['types']} for the role {line['role']}")
            code = existing_item(pick(pool, frame), line["item_type"], line["role"])
            other = None
            if line["substitute"] and len(pool) > 1:
                other = existing_item(pick(pool, frame, 1), line["item_type"], line["role"])
            return (code, line["role"], qty, "EA", line["scrap"], line["ebom"], other,
                    "Next item of the same material pool (project assumption)." if other else None)
        # a machined component, made from one raw item
        pool = sorted((p for kind in line["raw"] for p in pools.get(kind, ())), key=lambda p: p["product_code"])
        if not pool:
            raise LookupError(f"No existing raw item of {line['raw']} for the role {line['role']}")
        raw = pick(pool, frame)
        code = made_item(f"MC-{family}{line['tag']}-{raw['product_code']}",
                         f"{line['name']} from {raw['product_description']}", MACHINED, family, line["role"],
                         material_type(raw["product_description"]), None)
        if code not in made_boms:
            role = f"Raw stock of {line['role']}"
            raw_code = existing_item(raw, RAW, role)
            other = None
            if line["substitute"] and len(pool) > 1:
                other = existing_item(pick(pool, frame, 1), RAW, role)
            made_boms[code] = [(raw_code, role, 1.0, "EA", line["raw_scrap"], False, other,
                                "Next raw item of the same material pool (project assumption)." if other else None)]
            add_bom(code, family, made_boms[code])
        return (code, line["role"], qty, "EA", line["scrap"], True, None, None)

    for code in codes:
        p = by_code.get(code)
        v = parse_variant(p["product_description"]) if p else None
        if not p or v is None or p.get("product_category") != TEMPLATES[v["family_code"]]["category"]:
            skipped.append(code)
            continue
        family, template = v["family_code"], TEMPLATES[v["family_code"]]
        v["subassembly_code"] = f"SA-{template['sa_tag']}-{v['frame_no']:03d}{v['size_class']}"
        items[code] = {"item_code": code, "description": p["product_description"], "item_type": FINISHED,
                       "make_or_buy": MAKE, "uom": "EA", "item_origin": EXISTING, "product_id": int(p["product_id"]),
                       "family_code": family, "role": "Finished product", "material": None,
                       "size_class": v["size_class"]}
        made_item(v["subassembly_code"], f"{template['sa_name']} {v['frame_no']:03d}{v['size_class']} "
                  f"({template['name'].lower()}, {SIZE_NAMES[v['size_class']]} frame)", SUBASSEMBLY, family,
                  next(line["role"] for line in template["lines"] if line["kind"] == "SA"), None, v["size_class"])
        fg_lines = [resolve(line, v, family) for line in template["lines"] if line["parent"] == "FG"]
        sa_lines = [resolve(line, v, family) for line in template["lines"] if line["parent"] == "SA"]
        if v["subassembly_code"] not in made_boms:
            made_boms[v["subassembly_code"]] = sa_lines
            add_bom(v["subassembly_code"], family, sa_lines)
        elif made_boms[v["subassembly_code"]] != sa_lines:     # the rule makes shared subassemblies identical
            raise ValueError(f"{v['subassembly_code']} would get two different BOMs")
        revisions = template.get("revisions", [])
        end = revisions[0]["effective_from"] - timedelta(days=1) if revisions else None
        add_bom(code, family, fg_lines, end=end, status="Superseded" if revisions else "Released")
        for r, revision in enumerate(revisions):
            changed = [(c, role, float(revision["qty"].get(role, qty)), *rest) for c, role, qty, *rest in fg_lines]
            later = revisions[r + 1]["effective_from"] - timedelta(days=1) if r + 1 < len(revisions) else None
            add_bom(code, family, changed, revision=revision["revision"], start=revision["effective_from"],
                    end=later, note=revision["note"], status="Superseded" if later else "Released")
        sales = monthly_sales.get(code)
        variants.append({"product_code": code, "product_id": int(p["product_id"]),
                         "product_description": p["product_description"], **v,
                         "avg_monthly_sales_12m": None if sales is None else round(float(sales), 2),
                         "pilot": "Y" if code in PILOT_CODES else "N", "synthetic": "Y"})

    # levels, nominal use (the newest BOM revision x the average monthly sales), costs, synthetic stock
    level = material_plan.levels(boms_of(headers, mbom))
    newest = {}
    for parent, revisions in boms_of(headers, mbom).items():
        bom = max(revisions, key=lambda b: b["effective_from"])
        newest[parent] = [{**bom, "effective_from": date.min, "effective_to": None}]
    one_month = [{"month": "nominal", "period_start": date(2000, 1, 1), "period_end": date(2000, 1, 31)}]   # any calendar month
    demand = {v["product_code"]: [float(v["avg_monthly_sales_12m"] or DEFAULT_MONTHLY_SALES)] for v in variants}
    nominal = {code: r["requirement"][0]
               for code, r in material_plan.plan(one_month, demand, newest, items).items()}
    for code in sorted(items, key=lambda c: (-level.get(c, 0), c)):      # components before their parents
        item = items[code]
        item["low_level_code"] = level.get(code, 0)
        if item["item_type"] != FINISHED and item["make_or_buy"] == MAKE:
            planning[code]["unit_cost_inr"] = round(sum(
                material_plan.gross_qty(line["qty"], line["scrap_pct"])
                * (planning[line["component"]]["unit_cost_inr"] or 0) for line in newest[code][0]["lines"]), 2)
        item["std_cost_inr"] = planning[code]["unit_cost_inr"] if code in planning else None
        item["synthetic"] = "Y"
    stock, supply = [], []
    for code in sorted(planning):
        rules, use = planning[code], nominal.get(code, 0.0)
        rules["nominal_monthly_use"] = round(use, 3)
        rules["synthetic"] = "Y"
        if items[code]["item_origin"] != NEW or items[code]["make_or_buy"] != BUY:
            continue
        rng = _rng(code)
        # safety stock: half of the use during the lead time; stock: 0.3 - 3 months of use
        rules["safety_stock"] = float(math.ceil(0.5 * use / DAYS_PER_MONTH * rules["lead_time_days"]))
        cover = round(rng.uniform(0.3, 3.0), 2)
        stock.append({"item_code": code, "stock_date": stock_date, "on_hand_qty": float(round(cover * use)),
                      "cover_months": cover, "synthetic": "Y"})
        if rng.random() < 0.5:      # about half of them have an open order of about one month's use
            quantity = material_plan.lot_size(max(use, 1.0), rules["min_order_qty"], rules["order_multiple"])
            due_in = rng.randint(5, max(6, rules["lead_time_days"]))
            supply.append({"item_code": code, "supplier_id": rules["supplier_id"],
                           "order_date": stock_date + timedelta(days=min(0, due_in - rules["lead_time_days"])),
                           "due_date": stock_date + timedelta(days=due_in), "open_qty": quantity, "synthetic": "Y"})
    for n, row in enumerate(supply, start=1):
        row["supply_id"] = f"SIM-PO-{n:04d}"

    template_rows = []
    for family, template in TEMPLATES.items():
        for n, line in enumerate(template["lines"], start=1):
            component_type = {"SA": SUBASSEMBLY, "MC": MACHINED, "NEW": PURCHASED}.get(line["kind"]) or line["item_type"]
            template_rows.append({
                "family_code": family, "line_no": n * 10,
                "parent_level": FINISHED if line["parent"] == "FG" else SUBASSEMBLY, "role": line["role"],
                "component_type": component_type, "pick_rule": pick_rule_text(line),
                "qty_s": _qty(line, "S"), "qty_m": _qty(line, "M"), "qty_l": _qty(line, "L"),
                "uom": line["uom"], "scrap_pct": float(line["scrap"]),
                "raw_material_types": ", ".join(line["raw"]) if line["kind"] == "MC" else None,
                "raw_scrap_pct": float(line["raw_scrap"]) if line["kind"] == "MC" else None,
                "in_engineering_bom": "Y" if line["ebom"] else "N",
                "substitute_allowed": "Y" if line["substitute"] else "N", "synthetic": "Y"})
    family_rows = [{"family_code": family, "family_name": t["name"], "product_category": t["category"],
                    "subassembly_name": t["sa_name"], "design_assumption": t["design"],
                    "template_revision": (t.get("revisions") or [{"revision": "A"}])[-1]["revision"],
                    "variants": sum(v["family_code"] == family for v in variants), "synthetic": "Y"}
                   for family, t in TEMPLATES.items()]
    tables = {
        ITEMS_TABLE.name: [items[code] for code in sorted(items)],
        FAMILIES_TABLE.name: family_rows, TEMPLATE_TABLE.name: template_rows,
        VARIANTS_TABLE.name: sorted(variants, key=lambda v: v["product_code"]),
        HEADERS_TABLE.name: sorted(headers, key=lambda h: h["bom_id"]),
        EBOM_TABLE.name: sorted(ebom, key=lambda r: (r["bom_id"], r["line_no"])),
        MBOM_TABLE.name: sorted(mbom, key=lambda r: (r["bom_id"], r["line_no"])),
        SUBSTITUTES_TABLE.name: sorted(substitutes, key=lambda r: (r["bom_id"], r["line_no"])),
        SUPPLIERS_TABLE.name: [{"supplier_id": s, "supplier_name": name, "synthetic": "Y"} for s, name in SUPPLIERS],
        PLANNING_TABLE.name: [planning[code] for code in sorted(planning)],
        STOCK_TABLE.name: stock, SUPPLY_TABLE.name: supply,
    }
    kinds = {t: sum(i["item_type"] == t for i in items.values()) for t in ITEM_TYPES}
    tables["_summary"] = [
        f"{len(variants)} finished products in {sum(1 for f in family_rows if f['variants'])} families"
        + (f"; left out (not in the item master or not a variant of a family): {', '.join(skipped)}" if skipped else ""),
        "items: " + ", ".join(f"{n} {t.lower()}" for t, n in kinds.items())
        + f" ({sum(i['item_origin'] == NEW for i in items.values())} synthetic, "
          f"{sum(i['item_origin'] == EXISTING for i in items.values())} existing)",
        f"BOMs: {sum(h['bom_type'] == 'EBOM' for h in headers)} engineering ({len(ebom)} lines), "
        f"{sum(h['bom_type'] == 'MBOM' for h in headers)} manufacturing ({len(mbom)} lines), "
        f"{len(substitutes)} substitutes; stock date {stock_date:%d-%b-%Y}: {len(stock)} synthetic stock rows, "
        f"{len(supply)} open orders",
    ]
    return tables


# ---------- the checks ----------

def verify(tables, known_codes=None):
    """The problems of a dataset as text lines ([] = sound): every row marked synthetic, every component in the
    item master, positive quantities, valid units (the component's own), a revision and effective dates without
    overlap, the allowed item types under each parent, design BOMs without raw stock / consumables, a manufacturing
    BOM for every made item, no loops, substitutes of the same type, existing codes really in dim_products
    (known_codes), synthetic stock only for synthetic items."""
    problems = []
    items = {i["item_code"]: i for i in tables[ITEMS_TABLE.name]}
    for table in TABLES:
        rows = tables[table.name]
        unknown = [set(r) - set(table.column_names) for r in rows if set(r) - set(table.column_names)]
        if unknown:
            problems.append(f"{table.name}: values for columns not in the table: {sorted(unknown[0])}")
        if any(r.get("synthetic") != "Y" for r in rows):
            problems.append(f"{table.name}: a row is not marked synthetic")
    for item in items.values():
        if item["item_type"] not in ITEM_TYPES or item["uom"] not in VALID_UOMS:
            problems.append(f"{item['item_code']}: unknown item type or unit")
        if (item["make_or_buy"] == MAKE) != (item["item_type"] in (FINISHED, SUBASSEMBLY, MACHINED)):
            problems.append(f"{item['item_code']}: make / buy does not fit its type {item['item_type']}")
        existing = item["item_origin"] == EXISTING
        if existing != (item["product_id"] is not None) or existing == item["item_code"].startswith(("SA-", "MC-", "PP-")):
            problems.append(f"{item['item_code']}: origin, product_id and code do not agree")
        if existing and known_codes is not None and item["item_code"] not in known_codes:
            problems.append(f"{item['item_code']}: not in dim_products")
    headers = {h["bom_id"]: h for h in tables[HEADERS_TABLE.name]}
    spans = {}
    for h in headers.values():
        if h["bom_type"] not in ("EBOM", "MBOM") or not h["revision"] or h["effective_from"] is None:
            problems.append(f"{h['bom_id']}: no type, revision or effective date")
            continue
        if h["effective_to"] is not None and h["effective_to"] < h["effective_from"]:
            problems.append(f"{h['bom_id']}: ends before it starts")
        if h["parent_item_code"] not in items or items[h["parent_item_code"]]["make_or_buy"] != MAKE:
            problems.append(f"{h['bom_id']}: the parent is not a made item of the item master")
        spans.setdefault((h["bom_type"], h["parent_item_code"]), []).append(h)
    for (bom_type, parent), revisions in spans.items():
        revisions.sort(key=lambda h: h["effective_from"])
        for a, b in zip(revisions, revisions[1:]):
            if a["effective_to"] is None or a["effective_to"] >= b["effective_from"]:
                problems.append(f"{bom_type} of {parent}: revisions {a['revision']} and {b['revision']} overlap")
        if len({h["revision"] for h in revisions}) != len(revisions):
            problems.append(f"{bom_type} of {parent}: a revision letter twice")
    for table, bom_type in ((EBOM_TABLE, "EBOM"), (MBOM_TABLE, "MBOM")):
        seen = set()
        for line in tables[table.name]:
            where = f"{line['bom_id']} line {line['line_no']}"
            h = headers.get(line["bom_id"])
            if not h or h["bom_type"] != bom_type or h["parent_item_code"] != line["parent_item_code"]:
                problems.append(f"{where}: no {bom_type} header for it")
                continue
            parent, component = items.get(line["parent_item_code"]), items.get(line["component_item_code"])
            if component is None or parent is None:
                problems.append(f"{where}: {line['component_item_code']} is not in the item master")
                continue
            if not line["qty_per"] or line["qty_per"] <= 0:
                problems.append(f"{where}: the quantity is not positive")
            if line["uom"] not in VALID_UOMS or line["uom"] != component["uom"]:
                problems.append(f"{where}: the unit {line['uom']} is not the unit of {component['item_code']}")
            if component["item_type"] not in ALLOWED_COMPONENTS.get(parent["item_type"], ()):
                problems.append(f"{where}: a {component['item_type']} cannot sit in a {parent['item_type']}")
            if bom_type == "EBOM" and component["item_type"] in (RAW, CONSUMABLE):
                problems.append(f"{where}: raw stock / a consumable in a design BOM")
            if bom_type == "MBOM" and not 0 <= line["scrap_pct"] < 100:
                problems.append(f"{where}: scrap % out of range")
            if (line["bom_id"], line["component_item_code"]) in seen:
                problems.append(f"{where}: the component is twice in the BOM")
            seen.add((line["bom_id"], line["component_item_code"]))
    lined = {line["bom_id"] for line in tables[EBOM_TABLE.name]} | {line["bom_id"] for line in tables[MBOM_TABLE.name]}
    problems += [f"{bom_id}: a BOM without lines" for bom_id in headers if bom_id not in lined]
    has_mbom = {h["parent_item_code"] for h in headers.values() if h["bom_type"] == "MBOM"}
    problems += [f"{code}: a made item without a manufacturing BOM" for code, i in items.items()
                 if i["make_or_buy"] == MAKE and code not in has_mbom]
    for bom_type, table in (("EBOM", EBOM_TABLE), ("MBOM", MBOM_TABLE)):
        try:
            material_plan.levels(boms_of(headers.values(), tables[table.name], bom_type))
        except material_plan.BomCycle as exc:
            problems.append(str(exc))
    mbom_lines = {(line["bom_id"], line["line_no"]): line for line in tables[MBOM_TABLE.name]}
    for s in tables[SUBSTITUTES_TABLE.name]:
        line = mbom_lines.get((s["bom_id"], s["line_no"]))
        other, component = items.get(s["substitute_item_code"]), items.get(s["component_item_code"])
        if (line is None or other is None or component is None
                or line["component_item_code"] != s["component_item_code"]
                or s["substitute_item_code"] == s["component_item_code"] or s["ratio"] <= 0
                or other["item_type"] != component["item_type"]):
            problems.append(f"{s['bom_id']} line {s['line_no']}: a wrong substitute")
    planned = {p["item_code"] for p in tables[PLANNING_TABLE.name]}
    suppliers = {s["supplier_id"] for s in tables[SUPPLIERS_TABLE.name]}
    problems += [f"{code}: no planning data" for code, i in items.items()
                 if i["item_type"] != FINISHED and code not in planned]
    for p in tables[PLANNING_TABLE.name]:
        bought = items.get(p["item_code"], {}).get("make_or_buy") == BUY
        if p["lead_time_days"] < 0 or p["safety_stock"] < 0 or p["order_multiple"] <= 0:
            problems.append(f"{p['item_code']}: negative planning values")
        if bought != (p["supplier_id"] in suppliers):
            problems.append(f"{p['item_code']}: the supplier does not fit a {'bought' if bought else 'made'} item")
    for name, quantity in ((STOCK_TABLE.name, "on_hand_qty"), (SUPPLY_TABLE.name, "open_qty")):
        for row in tables[name]:
            item = items.get(row["item_code"])
            if item is None or item["item_origin"] != NEW or row[quantity] < 0:
                problems.append(f"{name}: {row['item_code']} is not a synthetic item or has a negative quantity")
    for v in tables[VARIANTS_TABLE.name]:
        if items.get(v["product_code"], {}).get("item_type") != FINISHED or v["subassembly_code"] not in items:
            problems.append(f"{v['product_code']}: the variant is not a finished product with its subassembly")
    return problems


# ---------- reading and writing ----------

def read_inputs(engine):
    """(products, monthly_sales, stock_date) from ss_gold - read only. The stock date and the ledger cost are read
    the way ml/run_ml.py reads them for the reorder plan."""
    stock_date = read_frame(engine, "SELECT MAX(report_date) AS d FROM fact_stock_ledger "
                                    "WHERE report_date <= CURDATE()")["d"].iloc[0]
    if stock_date is None:
        raise SystemExit("ss_gold has no stock report dated up to today - load the data first (loader/load_gold.py).")
    categories = sorted(t["category"] for t in TEMPLATES.values())
    names = ", ".join(f":c{i}" for i in range(len(categories)))
    params = {"stock_date": stock_date, **{f"c{i}": c for i, c in enumerate(categories)}}
    products = read_frame(engine, f"""
        SELECT p.product_id, p.product_code, p.product_description, p.item_group, p.product_category, p.amount,
               p.lead_time_days, p.minimum_inventory_qty, cb.unit_cost AS ledger_unit_cost
        FROM dim_products p
        LEFT JOIN (SELECT sl.product_id, MAX(sl.unit_cost) AS unit_cost
                   FROM fact_stock_ledger sl
                   JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
                   WHERE m.movement_type = 'Closing balance' AND sl.report_date = :stock_date
                   GROUP BY sl.product_id) cb ON cb.product_id = p.product_id
        WHERE p.item_group IN ('Raw material', 'Consumables')
           OR (p.item_group = 'Finished goods' AND p.product_category IN ({names}))""", params)
    products = products.astype(object).where(products.notna(), None).to_dict("records")
    sales = read_frame(engine, f"""
        SELECT p.product_code, SUM(l.net_quantity) / 12 AS monthly
        FROM fact_invoice_lines l JOIN dim_products p ON p.product_id = l.product_id
        WHERE p.product_category IN ({names}) AND l.invoice_date > DATE_SUB(:stock_date, INTERVAL 12 MONTH)
          AND l.invoice_date <= :stock_date
        GROUP BY p.product_code""", params)
    monthly_sales = {r.product_code: max(0.0, float(r.monthly)) for r in sales.itertuples()}
    return products, monthly_sales, (stock_date.date() if hasattr(stock_date, "date") else stock_date)


def write_tables(tables, engine):
    """DROP + CREATE + INSERT of this command's own sim_* tables (TABLES), only inside ss_gold: every table name
    passes db.check_target first and the connection must really be on ss_gold. Nothing else is touched (not
    ml_run_log, not the machine tables of ml/maintenance.py). Returns {table name: rows in the table}."""
    for table in TABLES:
        check_target(GOLD_DB, table.name)
    with engine.begin() as conn:
        check_target(conn.execute(text("SELECT DATABASE()")).scalar(), TABLES[0].name)
        for table in TABLES:
            run_ddl(conn, f"DROP TABLE IF EXISTS `{GOLD_DB}`.`{table.name}`")
            run_ddl(conn, table.create_sql())
            insert_rows(conn, table, tables[table.name])
        return {table.name: conn.execute(text(f"SELECT COUNT(*) FROM `{GOLD_DB}`.`{table.name}`")).scalar()
                for table in TABLES}


def run(scope="all", dry_run=False, out=print):
    """Read ss_gold, build the dataset, check it and (unless dry_run) write it. Returns the tables."""
    engine = gold_engine()
    try:
        products, monthly_sales, stock_date = read_inputs(engine)
        tables = build(products, monthly_sales, stock_date, PILOT_CODES if scope == "pilot" else None)
        for line in tables.pop("_summary"):
            out(line)
        problems = verify(tables, known_codes={p["product_code"] for p in products})
        if problems:
            for problem in problems[:20]:
                out(f"  PROBLEM: {problem}")
            raise SystemExit(f"The dataset has {len(problems)} problem(s) - nothing written.")
        if not tables[VARIANTS_TABLE.name]:
            raise SystemExit("No finished product of the scope was found in dim_products - nothing written.")
        if dry_run:
            out("--dry-run: checked, nothing written to MySQL. Rows: "
                + ", ".join(f"{t.name} {len(tables[t.name])}" for t in TABLES))
        else:
            counts = write_tables(tables, engine)
            out(f"Wrote into {GOLD_DB} (SYNTHETIC demonstration data): "
                + ", ".join(f"{k} {v}" for k, v in counts.items()))
        return tables
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Make the SYNTHETIC bill-of-materials demo dataset (sim_* tables in ss_gold).")
    parser.add_argument("--scope", choices=("pilot", "all"), default="all",
                        help="all = every trochoid pump, coolant pump and hydraulic motor (default since 14-Dec); "
                             "pilot = the 6 pilot products")
    parser.add_argument("--dry-run", action="store_true", help="build and check, write nothing into MySQL")
    args = parser.parse_args()
    run(scope=args.scope, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
