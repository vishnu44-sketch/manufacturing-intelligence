"""run_ml.py - the ONE command of the ML step: read ss_gold, train every scenario, write the ml_* tables.

    venv\\Scripts\\python.exe ml\\run_ml.py          (laptop, from the repo folder)
    python manage.py run_ml                          (the same through Django)
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py   (office Docker, DEPLOY.md)

1. Reads the company data from ss_gold with the ADMIN login of .env (the same settings as loader/load_gold.py):
   invoice lines, sales order lines, customers, products, the calendar and the stock ledger (raw materials). Only data
   dated up to data_to = the newest invoice date (never after today) is used: the models work 'as of the newest
   data', not as of today.
2. Each scenario (forecast, customer_risk, segments, cross_sell, reorder_plan, demand_forecast, maintenance) writes its
   training data as CSV into ml_inputdata/ and trains its model. 09-Dec: maintenance first makes SIMULATED machine
   data (sim_* tables: machines, runs on the products' production days, readings, events) and trains on it.
3. Only when EVERY scenario worked, the result tables are written: DROP + CREATE + INSERT of the ml_* tables,
   (and the sim_* tables of maintenance), only inside ss_gold (db.check_target refuses anything else), plus one
   line per scenario in ml_run_log.
4. Prints a short summary per scenario (rows, key number, seconds).

--dry-run trains and writes the CSV files but writes nothing into MySQL.
--only demand_forecast (10-Dec) trains and writes one scenario alone (its own tables); the tables of the other
scenarios are left as they are. May be given more than once. Its ml_run_log line REPLACES the scenario's line in the
latest run (no new run_id), so 'the latest run = MAX(run_id)' still lists every scenario. After a data load run the
whole pipeline (no --only), so that all results are as of the same data_to.
"""
import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):            # run as a file (python ml/run_ml.py): make "import ml" work
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ml import (cross_sell, customer_risk, db, demand_forecast, forecast, maintenance, reorder_plan,  # noqa: E402
                segments)

# 10-Dec: + demand_forecast (product units per CALENDAR month for material planning; its own 3 tables)
SCENARIOS = [forecast, customer_risk, segments, cross_sell, reorder_plan, demand_forecast, maintenance]


def read_inputs(engine):
    """Everything the scenarios need from ss_gold, as DataFrames (+ data_from / data_to as dates)."""
    days = db.read_frame(engine, "SELECT MIN(invoice_date) AS data_from, MAX(invoice_date) AS data_to "
                                 "FROM fact_invoice_lines WHERE invoice_date <= CURDATE()")
    if days.empty or days["data_to"].iloc[0] is None:
        raise SystemExit("ss_gold has no invoice lines dated up to today - load the data first (loader/load_gold.py).")
    data_from, data_to = db.as_date(days["data_from"].iloc[0]), db.as_date(days["data_to"].iloc[0])
    params = {"data_to": data_to}
    inputs = {
        "data_from": data_from,
        "data_to": data_to,
        "calendar": db.read_frame(engine, """
            SELECT full_date, sales_month, sales_period_start, sales_period_end
            FROM dim_calendar WHERE date_id <> -1"""),
        "lines": db.read_frame(engine, """
            SELECT invoice_line_id, document_type, invoice_number, note_number, invoice_date, customer_id,
                   product_id, so_number, so_date, quantity, unit_price, taxable_value, net_quantity,
                   net_taxable_value, original_invoice_number, issue_reason
            FROM fact_invoice_lines WHERE invoice_date <= :data_to""", params),
        "orders": db.read_frame(engine, """
            SELECT so_number, order_date, customer_id, product_id, status, quantity, total_amount
            FROM fact_sales_order_lines WHERE order_date <= :data_to""", params),
        "customers": db.read_frame(engine, """
            SELECT customer_id, customer_code, customer_name FROM dim_customers"""),
        "products": db.read_frame(engine, """
            SELECT product_id, product_code, product_description, item_group, product_category, is_active
            FROM dim_products"""),
        # 25-Nov: the raw materials (reorder_plan.py): their movements in every stock report (DISTINCT - one
        # movement is kept once), the closing stock of the newest report and the planning fields of the item master
        "material_moves": db.read_frame(engine, """
            SELECT DISTINCT sl.product_id, sl.posting_date, sl.document_no, sl.doc_row, sl.warehouse_code,
                   sl.quantity
            FROM fact_stock_ledger sl
            JOIN dim_products p ON p.product_id = sl.product_id
            JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
            WHERE m.row_kind = 'MOVEMENT' AND p.item_group = 'Raw material' AND sl.quantity <> 0
              AND sl.posting_date IS NOT NULL AND sl.report_date <= CURDATE()"""),
        "materials": db.read_frame(engine, """
            SELECT p.product_id AS material_id, p.product_code AS material_code,
                   p.product_description AS material_description,
                   COALESCE(cb.stock_qty, 0) AS current_stock,
                   COALESCE(p.ordered_from_supplier_qty, 0) AS incoming_qty,
                   COALESCE(p.ordered_by_customers_qty, 0) AS reserved_qty,
                   p.lead_time_days, COALESCE(p.minimum_inventory_qty, 0) AS minimum_inventory,
                   COALESCE(NULLIF(p.amount, 0), cb.unit_cost, 0) AS unit_cost
            FROM dim_products p
            LEFT JOIN (SELECT sl.product_id, SUM(sl.cumulative_qty) AS stock_qty, MAX(sl.unit_cost) AS unit_cost
                       FROM fact_stock_ledger sl
                       JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
                       WHERE m.movement_type = 'Closing balance'
                         AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger
                                               WHERE report_date <= CURDATE())
                       GROUP BY sl.product_id) cb ON cb.product_id = p.product_id
            WHERE p.item_group = 'Raw material'"""),
        # 25-Nov: stock of every item in the newest stock report + ordered from supplier (cross_sell.py suggests
        # only products that have stock or are on order)
        "item_stock": db.read_frame(engine, """
            SELECT p.product_id, cb.stock_qty, COALESCE(p.ordered_from_supplier_qty, 0) AS incoming_qty, cb.report_date
            FROM dim_products p
            LEFT JOIN (SELECT sl.product_id, SUM(sl.cumulative_qty) AS stock_qty, MAX(sl.report_date) AS report_date
                       FROM fact_stock_ledger sl
                       JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
                       WHERE m.movement_type = 'Closing balance'
                         AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger
                                               WHERE report_date <= CURDATE())
                       GROUP BY sl.product_id) cb ON cb.product_id = p.product_id
            WHERE p.product_id <> -1"""),
        "material_stock_date": db.as_date(db.read_frame(engine, """
            SELECT MAX(report_date) AS d FROM fact_stock_ledger WHERE report_date <= CURDATE()""")["d"].iloc[0]),
        # finished goods produced (Production receipts of finished goods), DISTINCT like the movements above
        "fg_production": db.read_frame(engine, """
            SELECT DISTINCT sl.product_id, sl.posting_date, sl.document_no, sl.doc_row, sl.warehouse_code,
                   sl.quantity
            FROM fact_stock_ledger sl
            JOIN dim_products p ON p.product_id = sl.product_id
            JOIN dim_stock_movement_types m ON m.movement_type_id = sl.movement_type_id
            WHERE m.movement_type = 'Production' AND p.item_group = 'Finished goods' AND sl.quantity > 0
              AND sl.report_date <= CURDATE()"""),
        # 24-Dec: when the production orders (ml/production_demo.py) keep a machine of maintenance.py busy; None
        # before that generator was run
        "machine_busy": read_machine_busy(engine),
    }
    if not inputs["materials"].empty:
        from ml.reorder_plan import material_type
        inputs["materials"]["material_type"] = inputs["materials"]["material_description"].map(material_type)
    return inputs


def read_machine_busy(engine):
    """The production operations on a machine (machine_id, busy_from, busy_to), None without sim_operation_logs."""
    if db.read_frame(engine, "SELECT TABLE_NAME AS t FROM information_schema.TABLES WHERE TABLE_SCHEMA = :db "
                             "AND TABLE_NAME = 'sim_operation_logs'", {"db": db.GOLD_DB}).empty:
        return None
    return db.read_frame(engine, "SELECT machine_id, setup_start AS busy_from, run_end AS busy_to "
                                 "FROM sim_operation_logs WHERE machine_id IS NOT NULL "
                                 "ORDER BY machine_id, setup_start, log_id")


def run(dry_run=False, out=print, only=None, maintenance_reviews=None):
    """Train every scenario and (unless dry_run) write the results. Returns the summary per scenario.
    only = scenario names (10-Dec): train and write just those - the other scenarios' tables are left as they are.
    maintenance_reviews (15-Dec): the technicians' alarm reviews from the app database (python manage.py run_ml passes
    them; standalone none): [{"run_id", "first_reading_id", "last_reading_id", "verdict", "cause"}] (ml/maintenance.py)."""
    started = time.time()
    engine = db.gold_engine()
    try:
        inputs = read_inputs(engine)
        inputs["maintenance_reviews"] = maintenance_reviews or []
        data_to = inputs["data_to"]
        run_at = datetime.now().replace(microsecond=0)
        out(f"Read ss_gold in {time.time() - started:.1f} s: {len(inputs['lines']):,} invoice lines, "
            f"{len(inputs['orders']):,} order lines, data {inputs['data_from']:%d-%b-%Y} .. {data_to:%d-%b-%Y} "
            f"(the models work as of {data_to:%d-%b-%Y})")
        results, log_rows, summaries = [], [], []
        scenarios = [s for s in SCENARIOS if not only or s.SCENARIO in only]
        unknown = set(only or ()) - {s.SCENARIO for s in SCENARIOS}
        if unknown:
            raise SystemExit(f"No such scenario: {', '.join(sorted(unknown))}. "
                             f"The scenarios: {', '.join(s.SCENARIO for s in SCENARIOS)}.")
        for scenario in scenarios:
            began = time.time()
            rows, (metric_name, metric_value), lines = scenario.run(inputs, data_to, run_at, db.save_csv)
            # a scenario with several tables (reorder_plan) gives {MlTable: rows}; its TABLE is the main one
            tables = rows if isinstance(rows, dict) else {scenario.TABLE: rows}
            rows = tables[scenario.TABLE]
            seconds = round(time.time() - began, 2)
            # the data the scenario was trained on / built from, in plain English (ml_run_log.trained_on)
            trained_on = scenario.trained_on(inputs, data_to, rows) if hasattr(scenario, "trained_on") else None
            results.extend(tables.items())
            log_rows.append({"scenario": scenario.SCENARIO, "result_table": scenario.TABLE.name,
                             "rows_written": len(rows), "metric_name": metric_name,
                             "metric_value": metric_value, "seconds": seconds, "data_to": data_to,
                             "run_at": run_at, "trained_on": trained_on})
            summaries.append((scenario.SCENARIO, scenario.TABLE.name, len(rows), metric_name, metric_value,
                              seconds, lines))
            out(f"\n[{scenario.SCENARIO}] -> {scenario.TABLE.name}: {len(rows)} rows, "
                f"{metric_name} = {metric_value}, {seconds} s")
            if trained_on:
                out(f"  trained on / built from: {trained_on}")
            for line in lines:
                out(f"  {line}")
        if dry_run:
            out("\n--dry-run: nothing written to MySQL (the CSV files are in ml_inputdata/).")
        else:
            # --only: the scenario's line replaces its line in the latest run (the other scenarios stay listed)
            counts, run_id = db.write_results(results, log_rows, engine, **({"same_run": True} if only else {}))
            out(f"\nWrote run {run_id} into {db.GOLD_DB}: " + ", ".join(f"{k} {v}" for k, v in counts.items())
                + " + ml_run_log")
        out(f"Training data: {db.DATA_DIR}  |  total {time.time() - started:.1f} s")
        return summaries
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Train the ML scenarios on ss_gold and write the ml_* tables.")
    parser.add_argument("--dry-run", action="store_true", help="train and write the CSV files, but not MySQL")
    parser.add_argument("--only", action="append", metavar="SCENARIO",
                        help="train and write only this scenario (e.g. demand_forecast); may be given more than "
                             "once. The other scenarios' tables are left as they are")
    args = parser.parse_args()
    run(dry_run=args.dry_run, only=args.only)


if __name__ == "__main__":
    main()
