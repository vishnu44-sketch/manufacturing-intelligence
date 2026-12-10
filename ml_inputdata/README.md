# ml_inputdata - the input files of the ML models

`ml/run_ml.py` writes these CSV files on every run (they are not in git: `ml_inputdata/*.csv` in .gitignore).
They hold exactly what each model was trained on: only the parts of the company data each model needs, read from
ss_gold (the cleaned inputdata/ files) up to the newest invoice date (data_to). The results are not here - they go
into the ml_* tables in ss_gold.

- `forecast_monthly_sales.csv` - net sales per sales month (21st to 20th): sales_month, period_start,
  period_end, net_sales_inr, complete / used_for_training (only complete months train the forecast).
- `forecast_product_monthly_units.csv` - units sold (net_quantity) per product and complete sales month (the
  multivariate forecast's main input; it also uses net sales, customers, open orders and the category per month).
- `forecast_rolling_backtest.csv` - (10-Dec) the company total's rolling backtest: for each past origin month (the
  model trained on the months up to it only) and month ahead 1..6 the forecast, the actual and the error in % of the
  forecast, in INR and units. The total's 80 % / 95 % ranges are calibrated from these errors and tested on the
  origins marked test_origin 'Y' (the result: the table ml_forecast_coverage).
- `customer_features.csv` - one row per customer: invoices, last / first invoice, sales of the last 3 months,
  the 3 before, the 12 before, the same 3 months a year ago, orders, typical gap (the risk score's inputs).
- `customer_rfm.csv` - one row per customer: recency_days, invoices, sales_inr, tenure_days (the KMeans groups).
- `cross_sell_all_rules.csv` - every cross-sell rule A -> B (invoices as baskets) with support, confidence, lift and rule score.
- `cross_sell_top5.csv` - the top 5 suggestions per product (only products with stock or on order).
- `raw_material_monthly_use.csv` - use per raw material per complete calendar month (Production issues of the stock ledger) - what the reorder_plan model learns from.
- `raw_material_monthly_forecast.csv` - the forecast use of the next 3 months per raw material, with the 80 % range.
- `raw_material_reorder_plan.csv` - the reorder plan per raw material (stock, open purchase orders, lead time, safety stock, reorder point, reorder quantity and value, days of stock left, risk priority).
- `raw_material_model_comparison.csv` - the models compared in the backtest (WAPE on the last 3 complete months).
- `maintenance_readings.csv` - (09-Dec) the SIMULATED machine readings (ml/maintenance.py): run, machine, product, time, air and process temperature, speed, torque, tool wear and the simulated failure_type - what the predictive maintenance model learns from (the held-out runs too).
- `maintenance_model.csv` - its result on the whole runs held out (caught / missed per fault type, normal readings flagged, accuracy).
