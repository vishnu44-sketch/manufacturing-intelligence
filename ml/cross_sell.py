"""cross_sell.py - market-basket analysis for cross-selling: which products to suggest with a product
(replaces product_pairs.py, 25-Nov).

Every invoice is one basket (invoice date + invoice number; credit / debit notes and the Unknown product -1 are
left out). For every two products A and B on the same invoice, in both directions A -> B:
  pair_invoices    invoices that have both
  support_pct      pair_invoices / all invoices x 100                      (ALREADY a percent)
  confidence_pct   pair_invoices / invoices with A x 100 = 'of the invoices with A, this % also had B'
  lift             confidence / (invoices with B / all invoices): how many times more often than by chance
  rule_score       confidence x ln(1 + pair_invoices) x ln(1 + lift)  - ranks the suggestions
Kept: pair_invoices >= 2, confidence >= 2 %, lift >= 1.05. evidence = 'strong' (on 5 or more invoices) or
'weak' (2 - 4 invoices). Each product keeps its top 5 suggestions (by rule_score) among the products that have
stock or are on order (newest stock report + ordered from supplier).

Backtest: the rules learned on the invoices up to 6 months before data_to are checked on the invoices of the
last 6 months: for each product of a test invoice with 2+ products, are its top 5 suggestions on that invoice?
Hit Rate@5 (at least one is), Precision@5, Recall@5 - compared with suggesting the 5 best-selling products.
"""
from collections import Counter
from itertools import combinations

import numpy as np
import pandas as pd

from .db import MlTable, as_date, day_text

SCENARIO = "cross_sell"
MIN_PAIR_INVOICES = 2
MIN_CONFIDENCE = 0.02
MIN_LIFT = 1.05
STRONG_INVOICES = 5
TOP_N = 5
TEST_MONTHS = 6
RULES = "Cross-sell rules (top 5)"
BEST_SELLERS = "Best sellers (top 5)"

TABLE = MlTable("ml_cross_sell", (
    "Cross-sell suggestions (ML, market-basket analysis of invoices): for each product, up to 5 products that "
    "customers bought on the same invoice, ranked by rule_score (rank 1 = best), with support, confidence and lift; "
    "only suggestions that have stock or are on order. Made by ml/run_ml.py."), [
    ("product_id", "INT NOT NULL", "-> dim_products.product_id of the product bought (A)."),
    ("product_code", "VARCHAR(30) NOT NULL", "SAP item code of the product bought (A), e.g. 'FG00006'."),
    ("product_description", "VARCHAR(255)", "Description of the product bought (A)."),
    ("product_category", "VARCHAR(50)", "Client category of the product bought (dim_products.product_category)."),
    ("suggestion_rank", "TINYINT NOT NULL", "1 = the best suggestion for this product ... 5."),
    ("suggested_product_id", "INT NOT NULL", "-> dim_products.product_id of the suggested product (B)."),
    ("suggested_code", "VARCHAR(30)", "SAP item code of the suggested product (B)."),
    ("suggested_description", "VARCHAR(255)", "Description of the suggested product (B)."),
    ("suggested_category", "VARCHAR(50)", "Client category of the suggested product."),
    ("pair_invoices", "INT", "Invoices that had both products."),
    ("product_invoices", "INT", "Invoices that had the product bought (A)."),
    ("support_pct", "DECIMAL(9,4)", "pair_invoices / all invoices x 100. ALREADY a percent: 0.0104 = 0.01 % - never multiply it by 100."),
    ("confidence_pct", "DECIMAL(9,2)", "pair_invoices / product_invoices x 100: of the invoices with the product, this % also had the suggestion. ALREADY a percent (28.57 = 28.57 %)."),
    ("lift", "DECIMAL(10,2)", "How many times more often the two are on one invoice than by chance (1 = chance). A plain ratio, not a percent."),
    ("rule_score", "DECIMAL(12,4)", "confidence x ln(1 + pair_invoices) x ln(1 + lift): the ranking score."),
    ("evidence", "VARCHAR(10)", "'strong' = seen on 5 or more invoices; 'weak' = only 2 - 4 invoices (say so in an answer)."),
    ("suggested_stock", "DECIMAL(15,3)", "Stock of the suggested product in the newest stock report (stock_report_date)."),
    ("suggested_incoming", "DECIMAL(15,3)", "Quantity of the suggested product ordered from the supplier (dim_products.ordered_from_supplier_qty)."),
    ("stock_report_date", "DATE", "Date of the stock report the stock comes from."),
    ("data_from", "DATE", "First invoice date used."),
    ("data_to", "DATE", "Last invoice date used."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["product_code", "suggestion_rank"], indexes=["suggested_code", "product_id"])

BACKTEST_TABLE = MlTable("ml_cross_sell_backtest", (
    "How good the cross-sell suggestions are (ML backtest): rules learned on the older invoices, checked on the "
    "invoices of the last 6 months; compared with suggesting the 5 best sellers. Made by ml/run_ml.py."), [
    ("method", "VARCHAR(40) NOT NULL", "'Cross-sell rules (top 5)' (the model used) or 'Best sellers (top 5)' (the simple rule to beat)."),
    ("cases", "INT", "Product-on-a-test-invoice cases checked (test invoices with 2 or more products, products that have suggestions)."),
    ("hit_rate_pct", "DECIMAL(6,2)", "Hit Rate@5 %: cases where at least one of the 5 suggestions was on the same invoice."),
    ("precision_pct", "DECIMAL(6,2)", "Precision@5 %: of the 5 suggestions, the % that were on the invoice."),
    ("recall_pct", "DECIMAL(6,2)", "Recall@5 %: of the other products on the invoice, the % that were suggested."),
    ("products_with_rules", "INT", "Products that had suggestions in the training period."),
    ("train_period", "VARCHAR(40)", "Invoices the rules were learned on, e.g. '02-Apr-2024 - 30-Apr-2026'."),
    ("test_period", "VARCHAR(40)", "Invoices the rules were checked on, e.g. '01-May-2026 - 31-Oct-2026'."),
    ("used", "CHAR(1)", "'Y' = the method used for ml_cross_sell; 'N' = the comparison."),
    ("run_at", "DATETIME", "When ml/run_ml.py made this row."),
], primary_key=["method"])

TABLES = [TABLE, BACKTEST_TABLE]


def invoice_baskets(lines):
    """One row per (basket, product, invoice_date): basket = invoice date + invoice number; invoices only."""
    x = lines[(lines["product_id"] != -1) & (lines["document_type"].astype(str).str.upper() == "INVOICE")].copy()
    x["invoice_date"] = pd.to_datetime(x["invoice_date"])
    x["basket"] = x["invoice_date"].dt.strftime("%Y-%m-%d") + "|" + x["invoice_number"].astype(str)
    return x[["basket", "invoice_date", "product_id"]].drop_duplicates(["basket", "product_id"]).reset_index(drop=True)


def build_rules(baskets, min_pair=MIN_PAIR_INVOICES, min_confidence=MIN_CONFIDENCE, min_lift=MIN_LIFT):
    """All rules A -> B that pass the thresholds (see the module text), best first per product."""
    items, pairs = Counter(), Counter()
    for products in baskets.groupby("basket")["product_id"].apply(lambda v: sorted(set(v))):
        items.update(products)
        pairs.update(combinations(products, 2))
    total = baskets["basket"].nunique()
    rows = []
    for (a, b), together in pairs.items():
        if together < min_pair:
            continue
        for x, y in ((a, b), (b, a)):
            confidence = together / items[x]
            lift = confidence / (items[y] / total)
            if confidence >= min_confidence and lift >= min_lift:
                rows.append((x, y, together, items[x], 100 * together / total, 100 * confidence, lift,
                             confidence * np.log1p(together) * np.log1p(lift)))
    columns = ["product_id", "suggested_product_id", "pair_invoices", "product_invoices", "support_pct",
               "confidence_pct", "lift", "rule_score"]
    rules = pd.DataFrame(rows, columns=columns)
    if not rules.empty:
        rules = rules.sort_values(["product_id", "rule_score"], ascending=[True, False]).reset_index(drop=True)
    return rules, items


def top_n(rules, n=TOP_N, allowed=None):
    """The best n suggestions per product (allowed: the products that may be suggested, None = all)."""
    if rules.empty:
        return rules.assign(suggestion_rank=pd.Series(dtype=int))
    kept = rules if allowed is None else rules[rules["suggested_product_id"].isin(allowed)]
    kept = kept.sort_values(["product_id", "rule_score"], ascending=[True, False]).groupby("product_id").head(n).copy()
    kept["suggestion_rank"] = kept.groupby("product_id").cumcount() + 1
    return kept.reset_index(drop=True)


def score(test_baskets, lookup):
    """Hit Rate@5, Precision@5, Recall@5 (in %) and the number of cases; lookup: product -> suggestions."""
    precision, recall, hits = [], [], []
    for basket in test_baskets:
        if len(basket) < 2:
            continue
        for product in basket:
            suggested = lookup.get(product, [])[:TOP_N]
            if not suggested:
                continue
            others = basket - {product}
            right = set(suggested) & others
            precision.append(len(right) / len(suggested))
            recall.append(len(right) / len(others))
            hits.append(bool(right))
    pct = lambda values: round(100 * float(np.mean(values)), 2) if values else None
    return {"cases": len(hits), "hit_rate_pct": pct(hits), "precision_pct": pct(precision), "recall_pct": pct(recall)}


def split_date(data_to, months=TEST_MONTHS):
    """The last day of training: the end of the month 6 months before data_to's month (31-Oct-2026 -> 30-Apr-2026)."""
    return (pd.Timestamp(data_to).to_period("M") - months).end_time.normalize()


def backtest(baskets, data_to):
    """Rules learned up to split_date, checked on the later invoices; also the 5 best sellers (on the same
    products). Returns the two result dicts and the periods."""
    end = split_date(data_to)
    train, test = baskets[baskets["invoice_date"] <= end], baskets[baskets["invoice_date"] > end]
    rules, items = build_rules(train)
    best = top_n(rules)
    lookup = {p: g["suggested_product_id"].tolist() for p, g in best.groupby("product_id")}
    test_baskets = test.groupby("basket")["product_id"].apply(set)
    sellers = [p for p, _ in items.most_common(TOP_N + 1)]
    baseline = {p: [s for s in sellers if s != p][:TOP_N] for p in lookup}
    periods = (f"{day_text(train['invoice_date'].min())} - {day_text(end)}",
               f"{day_text(test['invoice_date'].min())} - {day_text(test['invoice_date'].max())}")
    return score(test_baskets, lookup), score(test_baskets, baseline), len(lookup), periods


def trained_on(inputs, data_to, rows):
    if not rows:
        return None
    baskets = invoice_baskets(inputs["lines"])
    return (f"invoices {day_text(baskets['invoice_date'].min())} - {day_text(baskets['invoice_date'].max())} "
            f"({baskets['basket'].nunique():,} invoices, credit / debit notes left out)")


def run(inputs, data_to, run_at, save_csv):
    baskets = invoice_baskets(inputs["lines"])
    if baskets.empty:
        return {TABLE: [], BACKTEST_TABLE: []}, ("Hit Rate@5 %", None), ["no invoices found"]
    rules_result, baseline_result, covered, (train_period, test_period) = backtest(baskets, data_to)

    rules, _ = build_rules(baskets)
    stock = inputs["item_stock"]
    available = set(stock.loc[stock["stock_qty"].fillna(0) + stock["incoming_qty"].fillna(0) > 0, "product_id"])
    final = top_n(rules, allowed=available if len(stock) else None)
    save_csv(rules, "cross_sell_all_rules.csv")

    products = inputs["products"].set_index("product_id")
    stock_by = stock.set_index("product_id")
    dates = pd.to_datetime(stock["report_date"]).dropna() if len(stock) else pd.Series(dtype="datetime64[ns]")
    report_date = as_date(dates.max()) if len(dates) else None
    first, last = as_date(baskets["invoice_date"].min()), as_date(baskets["invoice_date"].max())
    get = lambda frame, column, key: None if key not in frame.index or pd.isna(frame[column].get(key)) \
        else frame[column].get(key)
    rows = []
    for r in final.itertuples():
        a, b = int(r.product_id), int(r.suggested_product_id)
        rows.append({
            "product_id": a, "product_code": get(products, "product_code", a),
            "product_description": get(products, "product_description", a),
            "product_category": get(products, "product_category", a), "suggestion_rank": int(r.suggestion_rank),
            "suggested_product_id": b, "suggested_code": get(products, "product_code", b),
            "suggested_description": get(products, "product_description", b),
            "suggested_category": get(products, "product_category", b),
            "pair_invoices": int(r.pair_invoices), "product_invoices": int(r.product_invoices),
            "support_pct": round(float(r.support_pct), 4), "confidence_pct": round(float(r.confidence_pct), 2),
            "lift": round(float(r.lift), 2), "rule_score": round(float(r.rule_score), 4),
            "evidence": "strong" if r.pair_invoices >= STRONG_INVOICES else "weak",
            "suggested_stock": None if get(stock_by, "stock_qty", b) is None else round(float(stock_by["stock_qty"][b]), 3),
            "suggested_incoming": None if get(stock_by, "incoming_qty", b) is None
            else round(float(stock_by["incoming_qty"][b]), 3),
            "stock_report_date": report_date, "data_from": first, "data_to": last, "run_at": run_at})
    save_csv(pd.DataFrame(rows).drop(columns=["run_at"]) if rows else pd.DataFrame(), "cross_sell_top5.csv")

    backtest_rows = [
        {"method": RULES, **rules_result, "products_with_rules": covered, "train_period": train_period,
         "test_period": test_period, "used": "Y", "run_at": run_at},
        {"method": BEST_SELLERS, **baseline_result, "products_with_rules": covered, "train_period": train_period,
         "test_period": test_period, "used": "N", "run_at": run_at}]
    sizes = baskets.groupby("basket")["product_id"].nunique()
    strong = sum(1 for r in rows if r["evidence"] == "strong")
    summary = [
        f"{len(sizes):,} invoices ({100 * (sizes > 1).mean():.1f} % with 2+ products), {len(rules):,} rules; "
        f"{len({r['product_id'] for r in rows}):,} products get suggestions ({len(rows):,} rows, {strong:,} strong)",
        f"backtest {test_period}: rules Hit Rate@5 {rules_result['hit_rate_pct']} %, Precision@5 "
        f"{rules_result['precision_pct']} %, Recall@5 {rules_result['recall_pct']} % on {rules_result['cases']:,} "
        f"cases; best sellers Hit Rate@5 {baseline_result['hit_rate_pct']} %"]
    return ({TABLE: rows, BACKTEST_TABLE: backtest_rows},
            ("Hit Rate@5 % (backtest, last 6 months)", rules_result["hit_rate_pct"]), summary)
