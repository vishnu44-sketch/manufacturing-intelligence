# Synthetic bill-of-materials demo - data model and assumptions

10-Dec. Stage 1 of the material planning feature. This file is a design note: it lives in `docs_design/`, NOT in
`docs/`, because every `docs/*.md` file is cut into pieces and put into the AI's document store by
`python manage.py ingest_docs`. Nothing here is read by the AI.

## 1. What this is, and what it is not

SS Manufacturing (the demo company of this project) has finished goods, raw materials, a stock ledger and a sales
forecast, but no bill of materials, drawings, routes or quality records. To show a planning chain end to end

    forecast finished-good units -> BOM component requirements -> stock and incoming supply -> shortages
    -> suggested purchase quantities and order dates

the project GENERATES a connected demonstration dataset.

- Everything generated is SYNTHETIC. It is a set of project assumptions made for a demonstration. It is not the
  engineering data, the bill of materials or the specification of any real company or product, and must never be
  shown as such.
- Every generated table is named `sim_...`, its table comment starts with "SYNTHETIC", and every row has
  `synthetic = 'Y'`. The API replies say `"synthetic": true`.
- The loaded tables (`dim_*`, `fact_*`) and the ML result tables (`ml_*`) are never changed. The generator only
  drops and creates its own `sim_` tables (12; 14 since 15-Dec, section 9).
- BOM quantities, scrap rates, units, item types, suppliers, lead times of new items and synthetic stock are
  ASSUMPTIONS (section 6 lists every one). The forecast range (low / expected / high) is a different thing: it is
  forecast uncertainty. A scenario changes the demand only; the BOM stays the same in all three.

Code: `ml/bom_demo.py` (the generator and its checks), `ml/material_plan.py` (the sums, pure Python),
`portal/materials.py` + `portal/materials_api.py` (the read-only API), `portal/tests/test_materials.py`.

## 2. The whole model in outline

Stage 1 builds the parts marked "stage 1". The other parts are named here so that later stages fit without
changing what exists. Every later table is also a `sim_` table with `synthetic = 'Y'`.

| Area | Tables | Stage | One row is |
|---|---|---|---|
| Item master | `sim_items` | 1 | an item used in a BOM (existing or new) |
| Families and variants | `sim_product_families`, `sim_family_template_lines`, `sim_product_variants` | 1 | a family, a template role, a finished product in scope |
| BOM headers | `sim_bom_headers` | 1 | a parent item, BOM type (EBOM / MBOM) and revision with effective dates |
| Engineering BOM | `sim_ebom_lines` | 1 | a designed component of a revision |
| Manufacturing BOM | `sim_mbom_lines`, `sim_mbom_substitutes` | 1 | a component production uses (with scrap); an allowed substitute |
| Supply and inventory | `sim_suppliers`, `sim_item_planning`, `sim_stock`, `sim_incoming_supply` | 1 | a supplier; an item's lead time / safety stock / lot rule; synthetic stock; an open order |
| R&D / design records | `sim_design_documents` (drawing or specification number, revision, status, -> item), `sim_engineering_changes` (change number, reason, -> the BOM revisions it released) | later | a document revision; a change |
| Routing | `sim_work_centres`, `sim_routings` (item, revision, effective dates), `sim_routing_operations` (operation no, work centre, setup and run time) | later | a work centre; a route; an operation |
| Quality plan and results | `sim_quality_plans` (item, characteristic, limits, sample size), `sim_quality_results` (production order, characteristic, measured value, pass / fail) | later | a planned check; a measured result |
| Production transactions | `sim_production_orders` (item, quantity, the MBOM revision used), `sim_material_issues`, `sim_scrap`, `sim_production_receipts`, `sim_stock_moves` | later | an order; an issue; a scrap booking; a receipt of finished output |
| Costs | `sim_item_costs` (material / labour / overhead per item and revision) | later | a cost roll-up |

How the later parts hang on stage 1:

- A design document or engineering change points at `sim_items.item_code` and at `sim_bom_headers.bom_id`; the
  `change_note` of a BOM header is the place the change number will go.
- A routing is keyed like a BOM: item + revision + effective dates. The machined components and subassemblies
  already exist as items, so a route can be added without touching the BOM. The simulated machines of
  `sim_machines` (ml/maintenance.py) can become work centres.
- A production order consumes components according to the manufacturing BOM that is effective on its date
  (`material_plan.effective_bom` already picks the revision by date). Issues, scrap and receipts then post to
  `sim_stock_moves`, and the reconciliation rule is: opening stock + receipts - issues - scrap = closing stock per
  item, and finished output x gross BOM quantity = issues + scrap per order. Stage 1 keeps stock as one number per
  item on the stock date; it has NO production transactions (see section 7).
- Costs: stage 1 already rolls the material cost up the manufacturing BOM (`sim_items.std_cost_inr` of a made
  item). Labour and overhead come with the routing.

## 3. Stage 1 tables in detail

All in `ss_gold`. Every table has the column `synthetic CHAR(1) NOT NULL` = 'Y'. Every table and column has a
MySQL COMMENT (the same texts as below, in `ml/bom_demo.py`).

### sim_items - the item master (primary key item_code)

One row per item that appears in any BOM. An existing item (a finished good, raw material or consumable of
`dim_products`) is referenced, not copied: its code, description and `product_id` are the loaded ones, and
`item_origin = 'Existing item'`. A new item exists only here: `item_origin = 'Synthetic item'`, `product_id` NULL,
its description ends with "(synthetic item)".

| Column | Meaning |
|---|---|
| item_code | existing: `FG00849`, `RM0001`, `CO00004`; new: `SA-TPH-123L` (subassembly), `MC-TPRT-RM0008` (machined component), `PP-MOT-0750` (purchased part) |
| description | item description |
| item_type | `Finished product`, `Subassembly`, `Machined component`, `Raw stock`, `Purchased part`, `Consumable` - kept apart, one per item |
| make_or_buy | `Make` (finished product, subassembly, machined component) or `Buy` |
| uom | `EA` or `SET` (valid units: EA, SET, KG, L, M) |
| item_origin | `Existing item` or `Synthetic item` |
| product_id | -> `dim_products.product_id` of an existing item |
| family_code | family of a made item (`TP`, `CP`, `HM`); NULL for bought items |
| role | the template role it fills |
| material | material type (`Rotor FC200`, ...) |
| size_class | `S`, `M`, `L` or NULL |
| low_level_code | deepest BOM level it is used at (0 = finished product ... 3 = raw stock) |
| std_cost_inr | bought: the price; made: material cost of its manufacturing BOM; finished product: NULL |

### sim_product_families (primary key family_code)

`family_code`, `family_name`, `product_category` (the `dim_products.product_category` it covers),
`subassembly_name`, `design_assumption` (one sentence), `template_revision`, `variants` (products in the dataset).

### sim_family_template_lines (primary key family_code, line_no)

The reviewed template: one row per family and component ROLE. `parent_level` (`Finished product` or
`Subassembly`), `role`, `component_type`, `pick_rule` (text of the rule below), `qty_s` / `qty_m` / `qty_l`
(quantity per parent by size class), `uom`, `scrap_pct`, `raw_material_types` and `raw_scrap_pct` (machined
components), `in_engineering_bom` (Y / N), `substitute_allowed` (Y / N).

### sim_product_variants (primary key product_code)

One row per finished product in scope. `product_code` and `product_id` -> `dim_products`; `product_description`;
`family_code`; `series`, `frame_no`, `suffix`, `power_kw` (read from the product's own description); `size_class`;
`subassembly_code`; `avg_monthly_sales_12m` (net units invoiced per month in the 12 months before the stock date);
`pilot` (Y / N).

### sim_bom_headers (primary key bom_id)

One row per parent item, BOM type and revision. `bom_id` = `<EBOM|MBOM>-<parent>-<revision>`; `bom_type`;
`parent_item_code`; `revision` ('A', 'B'); `effective_from`; `effective_to` (NULL = open); `base_qty` (1);
`status` (`Released` = the newest, `Superseded`); `family_code`; `change_note`.
Revisions of one parent and type never overlap. A machined component has a manufacturing BOM only (it is one
designed part; the design BOM does not go below it).

### sim_ebom_lines - engineering BOM, as designed (primary key bom_id, line_no)

`bom_id`, `line_no`, `parent_item_code`, `component_item_code`, `role`, `qty_per`, `uom`.
Holds subassemblies, machined components and purchased parts. No raw stock, no consumables, no packaging, no scrap.

### sim_mbom_lines - manufacturing BOM, what production uses (primary key bom_id, line_no)

The same columns plus `scrap_pct`, `gross_qty_per` = `qty_per x (1 + scrap_pct / 100)` and `has_substitute`.
Holds the designed lines with their scrap, plus the raw stock of each machined component, the consumables
(grease, hydraulic oil, packing tape) and the packaging (carton).

### sim_mbom_substitutes (primary key bom_id, line_no, priority)

`component_item_code`, `substitute_item_code` (same item type, the next item of the same material pool), `ratio`
(1), `note`. The plan shows substitutes with their stock; it does not use them by itself.

### sim_suppliers (primary key supplier_id)

Six fictional suppliers `SUP01` - `SUP06`, named "Synthetic Supplier NN - <what it supplies>". The loaded data has
no suppliers.

### sim_item_planning (primary key item_code)

One row per component. `supplier_id` (NULL for a made item), `lead_time_days` + `lead_time_source` (`Item master`
/ `Item group median` / `Assumption`), `safety_stock` + `safety_stock_source` (`Item master minimum` /
`Assumption`), `min_order_qty`, `order_multiple`, `unit_cost_inr` + `unit_cost_source` (`Item master` /
`Stock ledger` / `Assumption` / `BOM material cost`), `nominal_monthly_use`.

### sim_stock (primary key item_code) and sim_incoming_supply (primary key supply_id)

Only for NEW bought items. `sim_stock`: `stock_date`, `on_hand_qty`, `cover_months`. `sim_incoming_supply`:
`supply_id` (`SIM-PO-0001`), `item_code`, `supplier_id`, `order_date`, `due_date`, `open_qty`.
The stock and open supply of EXISTING items are not copied; section 5 says where the plan reads them.

## 4. Families, variants and the item-picking rule

### The three family templates

Common to all: mounting fasteners (1 SET, 1 % scrap), nameplate (1, 1 %), carton (1, 2 %, production only),
packing tape (0.03 / 0.05 / 0.08 by size, 5 %, production only, substitute allowed).

- **TP Trochoid pump** - an internal-gear pump with a trochoid rotor set, driven by an electric motor through a
  coupling. Finished product: pump head (subassembly), motor, coupling + the common lines. Pump head assembly:
  casing (machined from `Casing FC200`, 3 % machining scrap), rotor set (from `Rotor FC200` / `Rotor SPCC`, 4 %,
  substitute allowed), shaft (from `Shaft FC200`, 2 %), cover plate (from `Cover plate SUS304`, 2 %), seal
  (existing `Seal kit SUS304`, substitute allowed), 2 bearings, assembly fasteners (1 SET, 1 %), assembly grease
  (0.01 / 0.02 / 0.03, 5 %, production only).
- **CP Coolant pump** - an immersion pump: an impeller in an aluminium body on the shaft of a flange motor (no
  coupling). Finished product: pump end (subassembly), motor + the common lines. Pump end assembly: body (from
  `Casing ADC12`), impeller (role "rotor set", from `Rotor ADC12`, substitute allowed), shaft (from
  `Shaft FC200`), suction cover (from `Cover plate ADC12`), seal, 2 bearings, assembly fasteners, grease.
- **HM Hydraulic motor** - a gerotor-type motor; no electric motor (the kW in its name is taken as its rated
  output). Finished product: rotating group (subassembly), housing (machined from `Cast iron housing blank`, 3 %),
  end cover (from `Cover plate SUS304`, 2 %), seal, assembly fasteners, test oil (existing `Hydraulic oil`, 0.02 /
  0.03 / 0.05, 5 %, production only, substitute allowed) + the common lines. Rotating group assembly: rotor set
  (from `Rotor FC200` / `Rotor SPCC`, substitute allowed), output shaft (from `Shaft FC200`), 2 bearings.

Levels: finished product (0) -> subassembly (1) -> machined component (2) -> raw stock (3). Bought parts sit at
level 1 or 2.

TP also has a later revision: revision B of the finished product's design and production BOM, effective from
2026-12-21 (the first day of the sales month Jan 2027), with 2 mounting fastener kits instead of 1. It is there to
show that a revision with effective dates changes the requirement from its month on.

### Variants

A variant is a finished good of `dim_products` in the family's category whose description reads
`<family name> <series>-<frame>-<suffix> <kW>kW (415V 50Hz)`, e.g. `Trochoid pump PR-123-2C 7.5kW (415V 50Hz)`.
The product's OWN description gives its attributes: series `PR`, frame number `123`, suffix `2C`, power `7.5`.
Size class: S up to 0.75 kW, M 1.5 - 2.2 kW, L from 3.7 kW. A product that does not read like this is left out and
named in the generator's output; nothing is guessed. All 1,101 products of the three categories read like this
today.

### The rule that picks the item of a role

Components are never given to a product because names look alike. The template names the role and where its item
may come from; a fixed rule picks one:

1. **Role filled from the existing item master.** The template names the material types allowed (the item
   description without its number, e.g. `Rotor FC200`, `Seal kit SUS304`, `Packing tape`). The pool is every loaded
   item of those types in item-code order. The variant takes `pool[frame number mod pool size]`. Where the template
   allows a substitute, it is the next item of the pool, `pool[(frame number + 1) mod pool size]`.
2. **New purchased part.** Chosen by the variant's power (motor: one item per kW rating) or size class (bearing,
   coupling, both fastener kits, carton); the nameplate is one item for all.
3. **Machined component.** One new item per family, role and raw item: `MC-<family><role tag>-<raw code>`, made
   from that raw item (picked by rule 1), 1 raw piece per machined piece plus machining scrap.
4. **Subassembly.** One new item per family, frame number and size class: `SA-<tag>-<frame><size>`. Variants with
   the same frame number and size class share it (the generator stops if two variants would give it different
   contents).

Example, `FG00849 Trochoid pump PR-123-2C 7.5kW`: size L; rotor pool = [`RM0001` Rotor FC200 type 1, `RM0008` Rotor
SPCC type 8]; 123 mod 2 = 1 -> raw rotor `RM0008`, substitute `RM0001`; machined rotor set `MC-TPRT-RM0008`; pump
head `SA-TPH-123L`; motor `PP-MOT-0750`; bearings `PP-BRG-L`.

### The pilot

Six finished goods, two per family, each with a product forecast and sales in every one of the last 12 months,
chosen to differ in size (`PILOT_CODES` in `ml/bom_demo.py`):

| Code | Product | Size |
|---|---|---|
| FG01241 | Trochoid pump VT-368-2C 0.75kW | S |
| FG00849 | Trochoid pump PR-123-2C 7.5kW | L |
| FG01581 | Coolant pump CP-594-3A 0.4kW | S |
| FG00653 | Coolant pump CP-166-3A 7.5kW | L |
| FG02485 | Hydraulic motor HM-294-3A 1.5kW | M |
| FG02344 | Hydraulic motor TX-123-2C 3.7kW | L |

The expansion is a parameter: `python ml/bom_demo.py --scope all` builds every trochoid pump, coolant pump and
hydraulic motor (1,101 products, about 2,900 items and 18,000 manufacturing BOM lines in a dry run) from the same
templates. The pilot's rows are identical in both scopes: no number depends on which other products are in scope
(the random draws of an item are seeded by `SEED` and the item's own code).

*14-Dec:* all three families are now the default (`python ml/bom_demo.py` writes the 1,101 products: 2,946 items,
5,312 BOM headers, 18,003 manufacturing BOM lines); `--scope pilot` builds only the six above. With them the
material plan has about 1,770 components; 41 of the 1,101 products have no demand forecast (they never sold), so
nothing is planned for them; the plan names them in a note ('product_never_sold', severity info), not as a missing
input. A product without a forecast that did sell is still an input missing. The plan of a scenario is kept 10 minutes on the server
(`portal/materials.py CACHE_SECONDS`), and the page shows the first 50 products and 100 components with a search
box and a "Show more" button.

## 5. The material-requirements calculation

`ml/material_plan.py` (pure Python; its module text has every rule), used by the API (`portal/materials.py`).
Nothing is stored: the plan is worked out on every request from the tables, the demand forecast and the stock, so a
new forecast run or stock report shows at once.

    product demand forecast (units per CALENDAR month)
    -> minus finished-goods stock and scheduled receipts            = planned production
    -> through the multi-level manufacturing BOM (revision by date, units checked, scrap)   = gross requirement
    -> minus usable stock (on hand - reserved) and incoming supply, month by month          = net requirement
    -> one suggested order per month (lot-size rule) with its need-by and order-by date

1. **Demand and months.** The only demand source is `ml_demand_forecast` (ML step `demand_forecast`): units per
   finished product and CALENDAR month (1st to the last day), the same months purchasing uses. `forecast_units`
   (scenario expected), `low_units` (low), `high_units` (high). The sales-month forecast (`ml_sales_forecast`, 21st to
   20th) is never used in its place and the two month definitions are never mixed: months that are not whole
   calendar months are refused (`MonthMismatch`; the reply says `month_definition`). A month that ended on or
   before the stock date is not planned again (its demand is already in the stock figure).
2. **Scenarios are planning cases.** `low` / `high` put EVERY product at the lower / upper bound of its own 80 %
   forecast range at the same time. That is NOT an 80 % range of a component's requirement: products do not all
   miss their forecast in the same direction, so the sum of the products' bounds is not a calibrated interval for a
   component. The reply (`scenario_note`) and the page say so. The scenario changes only the demand; the BOM is the
   same in all three.
3. **Planned production (finished goods first).** `available = finished stock left + scheduled receipts of the
   month`; `planned production = max(0, demand - available)`. Finished stock = the `Closing balance` of the newest
   stock report (it has rows for finished goods: 820 of the 4,120 finished goods on the laptop, all 6 pilot
   products); a product that is not in the report has no stock; a report without any finished-goods row makes the
   finished stock "unknown" (said on the page, the whole demand is then planned). Scheduled receipt =
   `dim_products.ordered_from_supplier_qty`, one lead time after the stock date (30 days when the master has none).
   Open customer orders (`ordered_by_customers_qty`) are shown as reserved but NOT taken off the finished stock:
   they are deliveries the forecast already counts.
4. **Explosion.** For each month the manufacturing BOM revision effective on the month's first day is used, at
   every level. A line needs `qty_per x (1 + scrap_pct / 100) x unit factor` per parent built. Unit factor = 1 when
   the line's unit is the item's unit, else a known conversion (`UNIT_CONVERSIONS`: g/kg, ml/l, mm/cm/m). A line
   whose unit does not match and has no conversion is an ERROR: its quantity is not added and the component gets no
   recommendation. Items are worked level by level, parents first; a loop in the BOM is refused (`BomCycle`).
5. **Made items** (subassembly, machined component): their own stock is used first, then they are built lot for lot
   in the same month; only the quantity built goes down to their components.
6. **Bought items, month by month (without any new order).** `usable stock = on hand - reserved`;
   `available = stock left from the month before + supply arriving in the month`;
   `shortage = max(0, requirement - available)`.
   - Existing item: stock on hand = the `Closing balance` `cumulative_qty` of the newest stock report
     (`fact_stock_ledger.report_date` up to today), summed over warehouses; `as_of` = that report date.
     Incoming = `dim_products.ordered_from_supplier_qty` (no due date in the master: one lead time after the stock
     date). Reserved = `dim_products.ordered_by_customers_qty`. The same definitions as `ml_reorder_plan`.
   - New item: `sim_stock.on_hand_qty` and the open orders of `sim_incoming_supply` by their due date.
   - A supply due before the first month counts in the first month; one due after the last month is not used.
7. **Suggested orders: one per month that needs one** (not one for the whole horizon).
   `net requirement = max(0, requirement + safety stock - stock left after the earlier orders - supply)`;
   **lot-size rule:** rounded UP to the order multiple, never under the minimum order quantity; what an order rounds
   up stays for the later months. `need-by date` = the first day of the month - the make time of the made items
   above the component (never before the stock date); `order-by date = need-by date - supplier lead time`.
   `suggested_order_qty` = the sum of the orders; `order_by_date` / `need_by_date` = those of the first order.
8. **Lead times between BOM levels** are modelled on the DATES (the need-by date moves earlier by the make lead
   times of the parents, longest path), not on the month a requirement falls in: months are too coarse for a 3 or
   7 day shift.
9. **Status.** `Input missing` = a required input is not there: NO order and no shortage is shown; `Shortage` = a
   month's requirement is not covered by usable stock and incoming supply; `Order now` = covered, but under the
   safety stock; `OK`. A made item is `OK` (it shows `make_qty`) unless an input is missing. `order_overdue` = the
   order-by date is before the stock date.
10. **Missing inputs (shown, never papered over).** No demand forecast, wrong month definition or a BOM loop:
    `ready` false, no numbers at all. A stock report more than `STALE_STOCK_DAYS` = 45 days older than the data of
    the demand forecast: requirements are shown, but no shortage and no order for any bought item. A product
    without forecast rows or without a BOM, a BOM component missing from the item master, a unit without a
    conversion, a bought item without planning data or without a stock figure: named in `inputs.issues`; the item
    is `Input missing`.
11. **Trace / drilldown.** Every requirement is pegged to the finished product and BOM path it comes from. The
    detail reply (`?item=`) gives per product the forecast rows (`forecast_id`, method, model version), finished
    stock used and planned production; per path the revision, quantity and scrap of every level; the stock,
    reserved and incoming supply; the netting month by month and the orders - with `checks` that each step adds up
    to the next.
12. **Substitutes** are shown with what they could spare; the plan never switches to one by itself.

### Worked example (also in the tests)

BOM: FG -> 1 SA + 2 P1 (5 % scrap); SA -> 1 MC + 2 P2; MC -> 1 R (4 % scrap). Demand 10 / 20 / 30 units.

- P1 = 2 x 1.05 x (10, 20, 30) = 21 / 42 / 63. P2 = 2 x (10, 20, 30) = 20 / 40 / 60. R = 1.04 x (10, 20, 30) =
  10.4 / 20.8 / 31.2.
- R with 15 in stock and 25 arriving in month 2: month 1: 15 - 10.4 = 4.6 left; month 2: 4.6 + 25 - 20.8 = 8.8
  left; month 3: 8.8 - 31.2 -> 22.4 short, 0 left.
- With 14 SA in stock: SA built = 0 / 16 / 30, so R = 0 / 16.64 / 31.2 and P2 = 0 / 32 / 60; P1 is not under the
  subassembly and stays 21 / 42 / 63.
- Stock 100, needs 30 / 40 / 50, safety stock 10, minimum order 50, multiple 25, lead time 30 days: months 1 and 2
  need nothing (100 - 30 - 40 = 30 left, over the safety stock); month 3: net requirement = 50 + 10 - 30 = 30 ->
  order 50, needed by the first day of month 3, order 30 days before; 30 is left after it.
- Finished stock 25 and 10 units arriving in month 2, demand 10 / 20 / 30: production 0 / 0 / 25 (stock used
  10 / 20 / 5 of 25 + 10).

## 6. The engineering and planning assumptions

Every one of these is a project assumption, not a fact about any real product.

Product structure
1. The three families are built as described in section 4 (pump head / pump end / rotating group as the one
   subassembly; the listed roles and no others).
2. A hydraulic motor has no electric motor; the kW in its description is treated as its rated output and only
   sets its size class.
3. A coolant pump has no coupling (flange motor, extended shaft); a trochoid pump has one.
4. Size class from power: S up to 0.75 kW, M 1.5 - 2.2 kW, L from 3.7 kW.
5. The frame number in a description identifies the hydraulic / mechanical size; products with the same family,
   frame number and size class share one subassembly whatever their series letters and suffix.
6. The series letters and the suffix do not change the BOM.

Items and materials
7. The existing "Raw material" items named Casing, Cover plate, Rotor, Shaft and Cast iron housing blank are raw
   stock (castings / blanks) that are machined; `Seal kit SUS304` is a purchased part used as it is; packing tape,
   grease and hydraulic oil are consumables; gloves are not in any BOM.
8. Materials per role: TP casing FC200, rotor FC200 or SPCC, shaft FC200, cover SUS304; CP body ADC12, impeller
   ADC12, shaft FC200, cover ADC12; HM housing cast iron blank, rotor FC200 or SPCC, shaft FC200, end cover SUS304.
9. Which item of a material pool a variant uses is set by `frame number mod pool size` - an arbitrary but fixed
   and documented rule, not an engineering fit.
10. One raw piece makes one machined piece (plus scrap). The same raw item can feed machined components of
    different families and sizes.
11. Units: every existing item is counted in `EA` = one stock unit of the stock ledger (the item master has no
    unit of measure; for tape, grease and oil one unit is one roll / container). Fastener kits are `SET`.
12. New items (subassemblies, machined components, motors, couplings, bearings, fastener kits, nameplate,
    cartons) do not exist in the loaded data; their codes, descriptions and prices are invented.

Quantities and scrap
13. Quantity per parent: 1 of each structural part; 2 bearings; 1 fastener kit per assembly and per mounting;
    1 nameplate; 1 carton; packing tape 0.03 / 0.05 / 0.08, grease 0.01 / 0.02 / 0.03, test oil 0.02 / 0.03 / 0.05
    stock units by size S / M / L.
14. Scrap: machining scrap of raw stock 4 % (rotor), 3 % (casing, housing), 2 % (shaft, cover plate); loss in
    assembly 1 % (fastener kits, nameplate), 2 % (carton); waste of consumables 5 %; 0 % for the rest.
    Gross quantity = quantity x (1 + scrap %).
15. The engineering BOM has no scrap, raw stock, consumables or packaging; the manufacturing BOM has all of them.
16. Substitutes are one for one (ratio 1) and are the next item of the same material pool.
17. Revisions: every BOM is revision A from 2024-04-01 (the start of the loaded data). The TP family's finished
    product BOMs get revision B from 2026-12-21 with 2 mounting fastener kits (an invented design change).

Supply
18. Suppliers are fictional; each material group has one.
19. Existing items: lead time = `dim_products.lead_time_days`; when it is not set, the median lead time of the
    item group (the reorder plan's rule). Safety stock = `dim_products.minimum_inventory_qty`. Unit cost =
    `dim_products.amount`, or the stock ledger's unit cost when the amount is 0. Order multiple and minimum order
    quantity 50 (the open supplier quantities in the item master are multiples of 50).
20. New bought items: lead time 45 days (motors), 30 (couplings, bearings), 20 (fastener kits), 15 (nameplate,
    cartons); assumed prices; assumed minimum order quantities and multiples (motors 5 / 1, couplings 10 / 10,
    bearings 100 / 50, fastener kits 100 / 100, nameplate 500 / 500, cartons 100 / 50). Safety stock = half of the
    nominal use during the lead time.
21. Nominal monthly use of an item = average monthly net sales of the last 12 months of the products that use it
    x the gross BOM quantity. Synthetic stock of a new bought item = 0.3 to 3 months of nominal use (a seeded
    draw per item); about half of them have one open order of about one month's use, due 5 days to one lead time
    after the stock date.
22. Made items (subassemblies, machined components) have no stock on the stock date: made to order, lot for lot.
    Their lead times (3 and 7 days) move the need-by date of the components under them earlier.
23. The open supplier quantity of an existing item has no due date in the item master: it is taken to arrive one
    lead time after the stock date.

Planning
24. Production = demand - finished-goods stock - scheduled receipts, built in the calendar month of the demand.
    Open customer orders are part of the forecast demand and are not taken off the finished stock again.
25. Month buckets are the CALENDAR months of the demand forecast (`ml_demand_forecast`). A month that ended on or
    before the stock date is skipped; a month the stock date falls inside is planned whole against that stock.
26. Components are needed in the month their parent is built; the make time of the parents moves only the need-by
    and order-by dates earlier, not the month.
27. One suggested order per month that needs one; a stock report more than 45 days older than the forecast's data
    is treated as out of date (no order is suggested).
28. Costs of made items are material only (no labour, no overhead).

## 7. Limits of stage 1 (say these when the plan is shown)

- The plan sees only the demand of the products in scope. An existing raw material is also used by products that
  are not in the pilot, so its stock looks more comfortable than it is until the scope is widened. The existing
  usage-based reorder plan (`ml_reorder_plan`) is unchanged and remains the plan for the real raw-material use.
- There are no production orders, issues, scrap bookings or receipts yet, so "stock, receipts, issues, scrap and
  output reconcile" cannot be shown from transactions. What reconciles in stage 1 is the calculation: requirement =
  planned production x gross BOM quantity through every level (the API's `drilldown` gives it per finished product),
  and stock + incoming - requirement = projected stock, shortage.
- The synthetic stock is "as of" the stock date at generation time. After a new stock report is loaded, run the
  generator again so the new items' stock has the same date as the ledger's.
- The AI chat does not know these tables: `sim_` tables are not named in its SQL prompt unless a question picks
  them, and no data-dictionary text exists for them yet.

## 8. Running it

    venv\Scripts\python.exe ml\bom_demo.py --dry-run        build and check, write nothing
    venv\Scripts\python.exe ml\bom_demo.py                  all three families (1,101 products; default since 14-Dec)
    venv\Scripts\python.exe ml\bom_demo.py --scope pilot    only the six pilot products

The plan needs the product DEMAND forecast (`ml_demand_forecast`: `python ml/run_ml.py`, or only that step with
`--only demand_forecast`); without it the page says the input is missing. The generator itself does not read the
forecast. It is safe to run again: its 14 tables (12 before 15-Dec) are dropped, created and filled again, and the
same input gives the same rows. It writes with the admin login of `.env` through the same guard as the ML step
(`ml/db.py check_target`: only `ml_*` / `sim_*` tables, only inside `ss_gold`); it writes no line into
`ml_run_log`. `verify()` checks the whole dataset first and nothing is written when it finds a problem.

## 9. 15-Dec: approval, engineering changes, EBOM -> MBOM map, supply policy

Two new tables (14 in all now) and new columns. Everything is still SYNTHETIC: every row has `synthetic = 'Y'`,
every table comment starts with "SYNTHETIC", every column has a MySQL COMMENT (in `ml/bom_demo.py`).

A correction to the text above: revision B of the trochoid pumps starts on **2027-01-01** (`TP_REVISION_B_FROM`),
not on 2026-12-21 as sections 4 and 6 say. The code and the tests have used 2027-01-01 since 14-Dec.

### Approval of a BOM revision (new columns of sim_bom_headers)

- `approval_status`: `Approved` or `Proposed`. Only an approved revision is ever used.
- `approved_by`: a synthetic ROLE, not a person: `Design engineer (synthetic)` for an EBOM, `Manufacturing engineer
  (synthetic)` for an MBOM. NULL while proposed.
- `approved_at`: the day it was approved (on or before `effective_from`). NULL while proposed.
- `change_no`: -> `sim_engineering_changes.change_no`, the change that released (or proposes) the revision.
- `status` keeps its meaning for approved revisions (`Released` = the newest approved one, `Superseded` = older)
  and is `Proposed` for a revision that is not approved yet.

Every revision that existed before 15-Dec is approved.

### sim_engineering_changes (primary key change_no)

`change_no`, `title`, `reason`, `change_type` (`Initial release`, `Quantity change`, `Part replacement`),
`affected_bom_count`, `affected_bom_ids` (comma-separated bom_ids, the same rows as `sim_bom_headers.change_no`),
`approval_status`, `approved_by` (`Engineering manager (synthetic)`, NULL while proposed), `approved_at`,
`effective_from`, `source` (`Project assumption`). The changes (`ENGINEERING_CHANGES` in the code):

- **ECN-0001** - initial release: every revision A (all families, EBOM and MBOM, subassemblies and machined
  components too). Approved 2024-03-25, effective 2024-04-01.
- **ECN-0002** - the trochoid pumps' revision B (2 mounting fastener kits instead of 1). Approved 2026-11-20,
  effective 2027-01-01.
- **ECN-0003** - a PROPOSED change of one product only, `FG00849 Trochoid pump PR-123-2C 7.5kW`: revision C of its
  EBOM and MBOM, effective from 2027-04-01 if it is approved. It replaces the plain shaft coupling `PP-CPL-L` by a
  new spacer coupling `PP-CPS-L` ("Spacer shaft coupling, large frame", an invented part). The reason given: a
  spacer coupling lets the motor be taken off for service without moving the pump head. Everything else is the same
  as revision B (also the 2 mounting fastener kits). Approved by and approved at are empty.

Why a coupling: it sits directly in the finished product, so the change touches one product and nothing shared
(a seal change would sit in the pump head subassembly, which other variants share).

The new coupling `PP-CPS-L` is in the item master with an assumed price, but no approved BOM uses it: its nominal
use is 0, so it has 0 synthetic stock and no open order.

### A proposed revision is never used

- `material_plan.effective_bom` skips every revision whose `approval_status` is not `Approved`, whatever its dates
  (`material_plan.is_approved`). A revision WITHOUT the key (older data, small test BOMs) counts as approved.
  So FG00849 keeps using revision B in April 2027 and later; the plan never needs `PP-CPS-L`.
- `bom_demo.boms_of` passes `approval_status` on. The generator's own sums (nominal use, the material cost of made
  items) use the newest APPROVED revision.
- A reader that builds the revisions itself must select `approval_status` and pass it in the revision dict
  (or leave proposed revisions out); otherwise a proposed revision looks approved.
- `verify()` rules: approved revisions of one parent and BOM type never overlap (a proposed one may overlap - here C
  overlaps the open-ended B); revision letters are unique; `Released` is the newest approved revision and only it;
  an approved revision has its approver and a date on or before its start, a proposed one has neither; every header
  names a change that lists it, with the same approval and start date; no loops (the old check, over every revision).

### sim_ebom_mbom_map (primary key mbom_bom_id, mbom_line_no)

One row per manufacturing BOM line: `mbom_bom_id`, `mbom_line_no`, `ebom_bom_id`, `ebom_line_no`,
`parent_item_code`, `revision`, `component_item_code`, `relation`, `note`.

- `Same item`: the line is the same component, with the same quantity, as one design BOM line of the same parent
  and revision; production only adds its scrap (the note says how much).
- `Manufacturing only`: production needs it, the design does not have it; the EBOM side is NULL. The note says
  what it is: "Raw stock the machined part is made from", "Consumable used in production" or "Packaging".
- `verify()`: every MBOM line is in the map once; every EBOM line maps to exactly one MBOM line of the same parent,
  revision and component; a `Manufacturing only` line is not a component of the design BOM.

### Supply policy (new column sim_items.supply_policy)

`make_or_buy` stays as it was. The supply policy says more about HOW the item comes in:

- `Assemble` - finished product, subassembly.
- `Make` - machined component.
- `Buy` - purchased part, consumable and most raw stock (rotor and cover plate blanks).
- `Buy + outside process` - raw stock whose material type is `Casing FC200`, `Casing ADC12` or `Cast iron housing
  blank`: bought, then sent to a vendor for stress relieving before it is machined.
- `Buy, direct to subcontractor` - raw stock of material type `Shaft FC200`: the bar supplier delivers it straight
  to a heat-treat subcontractor, who anneals it and delivers it to the plant.

In the code: `SUPPLY_POLICY_BY_MATERIAL` (material type -> policy, raw stock only), `OUTSIDE_PROCESS_BY_MATERIAL`
(material type -> 'Stress relieving' / 'Annealing'), `SUPPLY_POLICY_BY_TYPE` and the function
`supply_policy(item_row_or_type, material=None)`. The material rule is for raw stock only: a casing machined from
`Casing FC200` is still `Make`.

### The assumptions list

`ASSUMPTIONS` in `ml/bom_demo.py`: one entry per assumption, `{"id": "BOM-01", "area", "statement", "source",
"approval_status": "Unverified"}`. BOM-01 - BOM-28 are the 28 assumptions of section 6 (same numbers; BOM-17 with
the 2027-01-01 date); BOM-29 - BOM-38 are new: approval roles, the three changes, a proposed revision is never used,
the item only a proposed revision uses, the EBOM -> MBOM map rule and the supply policies. `source` is `Project
assumption`, or `Item master` / `Sales history` where the rule is applied to loaded data. A later step writes the
assumptions of every module into one register table; this generator does not write them.

### Numbers of a dry run on 15-Dec (all 1,101 products)

2,947 items (one more: `PP-CPS-L`), 5,314 BOM headers (2,524 EBOM, 2,790 MBOM; two more: revision C), 18,010 MBOM
lines, 3 engineering changes (ECN-0001: 4,546 BOMs, ECN-0002: 766, ECN-0003: 2, proposed), 18,010 map rows
(13,711 `Same item`, 4,299 `Manufacturing only`). Supply policy: 2,140 Assemble, 266 Make, 291 Buy,
248 Buy + outside process, 2 Buy, direct to subcontractor.

## 10. 18-Dec: every family (all sold products)

The owner chose on 18-Dec to build the full set, not a sample: the BOM demo now covers every finished product of the
seven categories, and the production, supply, order-to-sale and service records are made for every sold product.

Four family templates were added to the three of section 4 (`FAMILIES` in `ml/bom_demo.py`):

- **GC - Cast-iron gear pump** (category GCI): subassembly 'Gear pump head assembly' (tag GCH) with a machined
  housing from a cast iron housing blank, the rotor set (gear pair), shaft, cover plate, seal and two bearings; the
  finished pump adds the motor, coupling, nameplate and packing.
- **PP - Rotary vane pump** (category Procon Pumps): subassembly tag PVH with a bought vane set and relief valve
  besides the machined body, rotor, shaft and end plate.
- **CU - Coolant unit** (category Coolant Units): subassembly 'Pump module assembly' (tag CUM); the finished unit
  adds the motor, a tank, a filter, a level gauge and a hose kit (all bought).
- **YP - Spare part** (category YTH-PARTS): no subassembly; one part picked by frame number mod 7 (rotor set, shaft,
  casing, cover plate - machined; seal kit, bearing pair, motor - bought), plus a part tag, a carton and packing tape.

**22-Dec owner decision:** the categories GCI and YTH-PARTS are no longer loaded into ss_gold
(`loader/load_gold.py` `EXCLUDED_CATEGORIES`), so the GC and YP templates were removed from `TEMPLATES`: five families
remain (TP, CP, HM, PP, CU). BOM-39 now names the five families, BOM-41 drops the gear pump materials and BOM-42 (the
spare part rule) became the rule that only loaded categories get a family. The code for a family without a
subassembly and for an OPTION line stays (no family uses it).

A finished good without a category belongs to the family its description names (BOM-40). A seventh fictional
supplier, SUP07, supplies tanks, filters and hoses. New assumptions BOM-39 - BOM-43 (all Unverified).

Numbers of the 18-Dec run (data to 31-Oct-2026): 4,120 products in 7 families, 8,678 items, 101 template lines,
16,451 BOM headers, 44,626 EBOM lines, 57,981 MBOM lines (and map rows), 8,614 substitutes, 4,558 planning rows;
about 19 s. The rows of the 1,101 products of the first three families did not change, except the low-level codes
(173 items now used deeper), the counts of the engineering changes, the nominal use and safety stock of shared
bought items, and the renumbered incoming supply.

### 10.1 How the app reads it (18-Dec, speed)

The Bill of materials page and `/api/bom` are gone since 18-Dec; `portal/bom.py` is called by the Product Lifecycle
page (through journey.py) and the Knowledge graph (`graph_bom.py`). With 16,451 headers and 57,981 MBOM lines,
`explosion()` of one product reads only that product's BOM tree: the headers of the made items under it, their lines,
substitutes and EBOM-MBOM map, and the items, variants and planning rows they name - by key, in chunks of 400 keys.
The whole-table read is kept only for the product list and the Knowledge graph's BOM. The 30 s limit per SELECT is
unchanged; reads are kept `CACHE_SECONDS` (300 s).
