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

Run it with:  venv\\Scripts\\python.exe ml\\run_ml.py   (or: python manage.py run_ml)
db.py holds the table definitions' class, the MySQL connection and the safety checks of every write.
"""
