"""loader/load_gold.py, 22-Dec owner decision: the products of EXCLUDED_CATEGORIES (GCI, YTH-PARTS) and every fact
line of them are left out of ss_gold; every row that stays keeps the id it has without the exclusion.
Pure Python - no MySQL, no input files (the file readers and the master builders are faked)."""
import importlib.util
import inspect
from pathlib import Path

import pytest

LOADER_FILE = Path(__file__).resolve().parents[2] / "loader" / "load_gold.py"
spec = importlib.util.spec_from_file_location("load_gold", LOADER_FILE)
lg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lg)


class Row(dict):
    """A source line: a column the test does not set reads as an empty cell."""
    def __missing__(self, key):
        return None


def _info(table, rows):
    return lg.load_info(table, "test", len(rows) - 1, rows, lg.Fixes(), has_unknown_row=True)


PRODUCTS = [
    {"product_id": -1, "product_code": "UNKNOWN", "product_description": "Unknown product"},
    {"product_id": 1, "product_code": "FG00001", "product_description": "Trochoid pump TX-100-2C 0.4kW (415V 50Hz)",
     "product_category": "Trochoid pumps", "sap_segment": "Trochoid pumps"},
    {"product_id": 2, "product_code": "FG00002", "product_description": "GCI TX-675-3A 0.4kW (415V 50Hz)",
     "product_category": "GCI", "sap_segment": "GCI"},
    {"product_id": 3, "product_code": "FG00003", "product_description": "Some spare 2.2kW",
     "product_category": None, "sap_segment": "YTH-PARTS"},                     # only the SAP segment says it
    {"product_id": 4, "product_code": "FG00004", "product_description": "gci VT-120-2C 1.5kW (415V 50Hz)",
     "product_category": None, "sap_segment": None},                            # only the description says it
    {"product_id": 5, "product_code": "FG00005", "product_description": "Coolant pump PR-550-2C 1.5kW (415V 50Hz)",
     "product_category": "Coolant pumps", "sap_segment": "Coolant pumps"},
]
CUSTOMERS = [{"customer_id": -1, "customer_code": "UNKNOWN", "customer_name": "Unknown customer"},
             {"customer_id": 1, "customer_code": "C001", "customer_name": "Alpha Works"},
             {"customer_id": 2, "customer_code": "C002", "customer_name": "Beta Tools"},       # buys only GCI
             {"customer_id": 3, "customer_code": "C003", "customer_name": "Gamma Plant"}]      # its order: GCI only
SALES_ORDERS = [
    Row({"#": 1, "Posting Date": "02/05/24", "Customer Code": "C001", "Item No": "FG00001", "SO No": 10,
         "Item Description": "Trochoid pump TX-100-2C", "Quantity": 2, "Sales Employee": "Mr. A Kumar"}),
    Row({"#": 2, "Posting Date": "02/05/24", "Customer Code": "C001", "Item No": "FG00002", "SO No": 10,
         "Item Description": "GCI TX-675-3A", "Quantity": 1, "Sales Employee": "Mr. A Kumar"}),
    Row({"#": 3, "Posting Date": "03/05/24", "Customer Code": "C003", "Item No": "FG00003", "SO No": 11,
         "Item Description": "Some spare", "Quantity": 5, "Sales Employee": "Mr. B Rao"}),
    Row({"#": 4, "Posting Date": "04/05/24", "Customer Code": "C001", "Item No": "FG00005", "SO No": 12,
         "Item Description": "Coolant pump PR-550-2C", "Quantity": 3, "Sales Employee": "Mr. A Kumar"}),
]


def _invoice(n, number, so, so_date, code, description, taxable, billing="Alpha Works"):
    return Row({"#": n, "Invoice Date": "20/05/2024", "Invoice Num": number, "SO Num": so, "SO Date": so_date,
                "Customer Billing Name": billing, "Part Code SAP Code": code, "Item Description": description,
                "Quantity": 1, "Taxable Value": taxable, "Total Value": taxable, "Sales Employee": "Mr. A Kumar"})


INVOICES = [
    _invoice(1, "SS/A/001", 10, "02/05/2024", "FG00001", "Trochoid pump TX-100-2C", 1000),
    _invoice(2, "SS/A/001", 10, "02/05/2024", "FG00002", "GCI TX-675-3A", 2000),
    _invoice(3, "SS/A/002", None, None, "FG00004", "gci VT-120-2C", 3000, billing="Beta Tools"),
    _invoice(4, "SS/A/003", 11, "03/05/2024", "FG00003", "Some spare", 4000, billing="Someone else"),
    _invoice(5, "SS/A/003", 11, "03/05/2024", None, "Freight charges", 50, billing="Someone else"),
    _invoice(6, "SS/A/004", None, None, "FG09999", "YTH-PARTS TX-325-3A 2.2kW", 70),   # code not in the master
    _invoice(7, "SS/A/005", 12, "04/05/2024", "FG00005", "Coolant pump PR-550-2C", 900),
]
NOTES = [Row({"Type_Credit_or_Debit": "C", "CreditDebitNote_Date": "25-05-2024", "Invoice_Number": "SS/A/001",
              "Item_Description": "GCI TX-675-3A", "CreditDebitNote_Number": "1", "Item_Quantity": 1,
              "Item_Taxable_Value": 2000, "Line_Total_Include_GST": 2000, "Customer_Billing_Name": "Alpha Works"}),
         Row({"Type_Credit_or_Debit": "C", "CreditDebitNote_Date": "26-05-2024", "Invoice_Number": "SS/A/001",
              "Item_Description": "Trochoid pump TX-100-2C", "CreditDebitNote_Number": "2", "Item_Quantity": 1,
              "Item_Taxable_Value": 100, "Line_Total_Include_GST": 100, "Customer_Billing_Name": "Alpha Works"})]
STOCK = [Row({"#": 1, "Item No.": "FG00001", "Description": "Trochoid pump", "Document": "Opening Balance"}),
         Row({"#": 2, "Item No.": None, "Document": "SI 5", "Posting Date": "10/05/24", "Quantity": 4}),
         Row({"#": 3, "Item No.": "FG00002", "Description": "GCI TX-675-3A", "Document": "Opening Balance"}),
         Row({"#": 4, "Item No.": None, "Document": "IN 7", "Posting Date": "11/05/24", "Quantity": -1}),
         Row({"#": 5, "Item No.": "FG00005", "Description": "Coolant pump", "Document": "Opening Balance"})]


@pytest.fixture
def fake_files(monkeypatch, tmp_path):
    """build_full reads these lines instead of the Excel / CSV files; one stock report file."""
    (tmp_path / "Inventory Audit Report as on 311026.xlsx").write_bytes(b"")
    sources = {lg.SALES_ORDER_FILE: SALES_ORDERS, lg.INVOICE_FILE: INVOICES}
    monkeypatch.setattr(lg, "read_excel", lambda path, *a, **k: Path(path).name)
    monkeypatch.setattr(lg, "records", lambda name, fixes: [Row(r) for r in sources.get(name, STOCK)])
    monkeypatch.setattr(lg, "read_notes_csv", lambda path, fixes: [Row(r) for r in NOTES])
    monkeypatch.setattr(lg, "build_customers", lambda src: ([dict(c) for c in CUSTOMERS],
                                                            _info("dim_customers", CUSTOMERS)))
    monkeypatch.setattr(lg, "build_products", lambda src: ([dict(p) for p in PRODUCTS],
                                                           _info("dim_products", PRODUCTS)))
    fx = [{"fx_rate_id": -1}]
    monkeypatch.setattr(lg, "build_fx_rates", lambda src: (fx, _info("dim_fx_rates", fx)))
    return lg.Source(tmp_path)


def _build(src, excluded=lg.EXCLUDED_CATEGORIES, monkeypatch=None):
    monkeypatch.setattr(lg, "EXCLUDED_CATEGORIES", excluded)
    return lg.build_full(src)


# ---------- the rule ----------
@pytest.mark.parametrize("value, expected", [
    ("GCI", True), ("gci", True), ("YTH-PARTS", True), (" YTH-PARTS ", True), ("GCI TX-675-3A 0.4kW", True),
    ("YTH-PARTS VT-118-2C", True), ("GCIX pump", False), ("Trochoid pumps", False), ("Coolant pump GCI", False),
    (None, False), ("", False)])
def test_excluded_name(value, expected):
    assert lg.excluded_name(value) is expected


def test_one_named_constant_holds_the_two_categories():
    assert lg.EXCLUDED_CATEGORIES == ("GCI", "YTH-PARTS")
    assert "GCI" not in lg.EXCLUDED_FIX and "YTH" not in lg.EXCLUDED_FIX       # load_log.fixes never names them


def test_drop_excluded_products_keeps_the_ids_of_the_rest():
    rows = [dict(p) for p in PRODUCTS]
    info = _info("dim_products", rows)
    kept, ids, codes = lg.drop_excluded_products(rows, info)
    assert [p["product_id"] for p in kept] == [-1, 1, 5]                       # the Unknown row stays
    assert ids == {2, 3, 4} and codes == {"FG00002", "FG00003", "FG00004"}
    assert info["loaded_rows"] == 2 and info["excluded_rows"] == 3
    assert info["fixes"].counts == {lg.EXCLUDED_FIX: 3}


# ---------- the whole in-memory build ----------
def test_excluded_products_and_every_line_of_them_are_dropped(fake_files, monkeypatch):
    rows, infos, excluded = _build(fake_files, monkeypatch=monkeypatch)
    assert [p["product_code"] for p in rows["dim_products"]] == ["UNKNOWN", "FG00001", "FG00005"]
    assert excluded["product_ids"] == {2, 3, 4}
    assert [line["sales_order_line_id"] for line in rows["fact_sales_order_lines"]] == [1, 4]
    invoice_lines = rows["fact_invoice_lines"]
    # kept: FG00001, the freight line (no item code), FG00005 and the credit note of FG00001; never an Unknown row
    assert [(line["invoice_line_id"], line["product_id"]) for line in invoice_lines] == [(1, 1), (5, -1), (7, 5),
                                                                                          (9, 1)]
    assert not any(lg.excluded_name(line["item_description"]) for line in invoice_lines)
    assert [(s["stock_ledger_id"], s["src_product_code"]) for s in rows["fact_stock_ledger"]] == [
        (1, "FG00001"), (2, "FG00001"), (5, "FG00005")]
    by_table = {info["table_name"]: info for info in infos}
    for table, kept, dropped in (("dim_products", 2, 3), ("fact_sales_order_lines", 2, 2),
                                 ("fact_invoice_lines", 4, 5), ("fact_stock_ledger", 3, 2)):
        info = by_table[table]
        assert (info["loaded_rows"], info["excluded_rows"]) == (kept, dropped), table
        assert info["fixes"].counts[lg.EXCLUDED_FIX] == dropped, table
        assert "dropped_rows" not in info
    assert by_table["fact_invoice_lines"]["source_rows"] == len(INVOICES) + len(NOTES)


def test_kept_rows_are_exactly_the_rows_of_a_load_without_the_exclusion(fake_files, monkeypatch):
    rows, _, _ = _build(fake_files, monkeypatch=monkeypatch)
    base, base_infos, base_excluded = _build(fake_files, excluded=(), monkeypatch=monkeypatch)
    assert base_excluded["product_ids"] == set() and all(i["excluded_rows"] == 0 for i in base_infos)
    keys = {"dim_customers": "customer_id", "dim_products": "product_id", "dim_sales_people": "sales_person_id",
            "dim_tax_codes": "tax_code_id", "fact_sales_order_lines": "sales_order_line_id",
            "fact_invoice_lines": "invoice_line_id", "fact_stock_ledger": "stock_ledger_id"}
    for table, pk in keys.items():
        same_id = {r[pk]: r for r in base[table]}
        assert all(same_id[r[pk]] == r for r in rows[table]), table
    assert len(base["fact_invoice_lines"]) == len(INVOICES) + len(NOTES)


def test_a_line_keeps_its_customer_found_through_an_order_whose_lines_were_all_dropped(fake_files, monkeypatch):
    rows, _, _ = _build(fake_files, monkeypatch=monkeypatch)
    freight = next(line for line in rows["fact_invoice_lines"] if line["item_description"] == "Freight charges")
    assert freight["customer_id"] == 3                       # via SO 11 (its only line: a YTH-PARTS product)


def test_customers_stay_with_their_ids_and_those_left_without_sales_are_reported(fake_files, monkeypatch):
    rows, _, excluded = _build(fake_files, monkeypatch=monkeypatch)
    assert [c["customer_id"] for c in rows["dim_customers"]] == [-1, 1, 2, 3]
    assert excluded["customers_without_sales"] == [2]


def test_the_full_load_writes_the_built_rows_and_the_batch_load_drops_the_same_lines():
    full = inspect.getsource(lg.load_full)
    assert "build_full(src)" in full and "write_gold(table_rows, infos)" in full
    batch = inspect.getsource(lg.load_batch)
    assert batch.count("exclude=exclude") == 3 and "plan_products(rows, gold_rows, base_excluded, info)" in batch
    assert 'info["excluded_rows"]' in batch          # counted: inserted + updated + skipped + excluded = read


# ---------- the incremental (--batch) path ----------
def _product(product_id, code, description, category=None):
    return {"product_id": product_id, "product_code": code, "product_description": description,
            "product_category": category, "sap_segment": category}


def test_a_batch_gives_the_kept_products_the_ids_of_a_load_without_the_exclusion():
    base = [_product(-1, "UNKNOWN", "Unknown"), _product(1, "FG00001", "Trochoid pump A", "Trochoid pumps"),
            _product(2, "FG00002", "GCI TX-1", "GCI"), _product(3, "FG00003", "YTH-PARTS VT-1", "YTH-PARTS")]
    gold_without = [base[0], base[1]]                       # ss_gold after the 22-Dec full load: 2 and 3 not loaded
    batch = [_product(1, "FG00001", "Trochoid pump A2", "Trochoid pumps"),     # changed
             _product(2, "FG00003", "YTH-PARTS VT-1", "YTH-PARTS"),            # an excluded base product sent again
             _product(3, "FG00010", "GCI CP-9", "GCI"),                        # a new excluded product
             _product(4, "FG00011", "Coolant pump B", "Coolant pumps")]        # a new product
    info = _info("dim_products", [{"product_id": -1}] + batch)
    planned, duplicates, max_old_id, codes = lg.plan_products(batch, gold_without, base[2:], info)
    # without the exclusion: ss_gold holds ids 1 - 3, FG00010 gets 4 and FG00011 gets 5
    plain, _, plain_max = lg.plan_dimension(lg.PRODUCTS, batch, base, False)
    assert {p["product_code"]: p["product_id"] for p in plain} == {"FG00001": 1, "FG00003": 3, "FG00010": 4,
                                                                   "FG00011": 5}
    assert [(p["product_code"], p["product_id"]) for p in planned] == [("FG00001", 1), ("FG00011", 5)]
    assert (duplicates, max_old_id, plain_max) == (0, 3, 3)
    assert codes == {"FG00003", "FG00010"} and info["excluded_rows"] == 2
    assert info["fixes"].counts[lg.EXCLUDED_FIX] == 2


def test_a_batch_line_of_an_excluded_product_is_dropped_even_without_its_product_in_ss_gold():
    fixes = lg.Fixes()
    exclude = lg.excluded_line(set(), {"FG00010"})
    lookups = {"customer_by_code": {"C001": 1}, "product_by_code": {"FG00011": 5}, "sales_person": {},
               "tax_code": {}, "fx_windows": []}
    source = [Row({"#": 1, "Posting Date": "02/05/26", "Customer Code": "C001", "Item No": "FG00010", "SO No": 50,
                   "Item Description": "GCI CP-9"}),
              Row({"#": 2, "Posting Date": "02/05/26", "Customer Code": "C001", "Item No": "FG00099", "SO No": 50,
                   "Item Description": "YTH-PARTS PR-2 spare"}),                 # code unknown, description says it
              Row({"#": 3, "Posting Date": "02/05/26", "Customer Code": "C001", "Item No": "FG00011", "SO No": 50,
                   "Item Description": "Coolant pump B"})]
    rows, info = lg.build_sales_order_lines(source, lookups, fixes, batch=True, exclude=exclude)
    assert [(r["sales_order_line_id"], r["product_id"]) for r in rows] == [(3, 5)]
    assert info["excluded_rows"] == 2 and len(info["dropped_rows"]) == 2 and info["source_rows"] == 3
