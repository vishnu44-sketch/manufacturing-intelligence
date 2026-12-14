"""ml - the machine-learning step of the SS Manufacturing Intelligence Platform.

It reads the company data in ss_gold, trains five small, explainable models and writes their results
back into ss_gold as ml_* tables (the AI and the Insights page read them as the read-only user):

  forecast.py        sales forecast for the next 6 sales months: total, every product (units), every customer  -> ml_sales_forecast,
                     ml_forecast_coverage (10-Dec: how often its 80 % / 95 % ranges held the actual, rolling backtest)
  customer_risk.py   customers who buy less or stopped, with a 0-100 risk score          -> ml_customer_risk
  segments.py        customer groups (KMeans on recency / frequency / money)              -> ml_customer_segments
  cross_sell.py      market basket: top 5 products to suggest with each product (invoices) -> ml_cross_sell,
                     ml_cross_sell_backtest
  reorder_plan.py    raw-material use forecast (3 months) and reorder plan                 -> ml_reorder_plan,
                     ml_material_forecast, ml_material_models
  demand_forecast.py (10-Dec) product DEMAND in units per CALENDAR month for the next 6 months, for material
                     planning (not the sales forecast: that one is in sales months 21st-20th): simple rules and
                     gradient boosting compared in a rolling backtest, the method chosen per product class, a final
                     test kept apart, 80 % / 95 % ranges                              -> ml_demand_forecast,
                     ml_demand_models, ml_demand_coverage
  maintenance.py     (09-Dec) machine health on SIMULATED machine data (sim_* tables): a Random Forest judges each
                     reading - No Failure, Tool Wear, Heat Dissipation, Power or Overstrain Failure (10-Dec: the
                     last two added), tested on whole runs held out   -> ml_maintenance_scores, ml_maintenance_models

Not steps of run_ml (own commands, SYNTHETIC demo data, sim_* tables):
  production_demo.py (14-Dec) simulated production records of the TP trochoid pumps, one order per real SI receipt
                     line, checked against the six reconciliation rules  -> sim_production_orders, sim_material_lots,
                     sim_material_issues, sim_operation_logs, ... (11 tables; python ml/production_demo.py --dry-run)

One scenario alone:  venv\\Scripts\\python.exe ml\\run_ml.py --only demand_forecast

Run it with:  venv\\Scripts\\python.exe ml\\run_ml.py   (or: python manage.py run_ml)
db.py holds the table definitions' class, the MySQL connection and the safety checks of every write.
"""
