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
- `demand_monthly_units.csv` - (10-Dec, ml/demand_forecast.py) the monthly product-demand dataset: invoiced units per
  finished product and complete CALENDAR month (1st to last day, by invoice date - not the 21st-20th sales month), one
  row for every month from the product's first invoice on; a month without an invoice is an explicit 0 (zero_month 'Y').
- `demand_training_rows.csv` - the keys of the training rows of the demand model that makes the forecast: product,
  cutoff_date (the last day of data that row's inputs were built from), months_ahead, target_month and target_units.
  A row's inputs use nothing dated after its cutoff_date.
- `demand_model_comparison.csv` - every method (simple rules, gradient boosting, the selected system) per period
  (SELECTION / FINAL_TEST) and segment with MAE, WAPE % and bias (the rows of the table ml_demand_models).
- `maintenance_readings.csv` - (09-Dec) the SIMULATED machine readings (ml/maintenance.py): run, machine, product, time, air and process temperature, speed, torque, tool wear and the simulated failure_type ('No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure' or 'Overstrain Failure' - the last two since 10-Dec) - what the predictive maintenance model learns from (the held-out runs too).
- `maintenance_model.csv` - its result on the whole runs held out (caught / missed per fault type, normal readings flagged, accuracy); `features` = the 5 readings and, since 10-Dec, temp_gap_k, power_w and strain_minnm computed from the same reading (not columns of maintenance_readings.csv).
