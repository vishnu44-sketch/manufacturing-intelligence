# ss_gold data dictionary

Plain-English meaning of every table and column in the MySQL database `ss_gold` (read-only for the AI).
Column meanings are the MySQL column COMMENTs (the source of truth). Amounts are INR unless a column says otherwise.

## ss_gold overview - star schema (fact and dimension tables)

`ss_gold` is a star schema built from the SS Manufacturing files by loader/load_gold.py.
- Fact tables (the numbers): `fact_invoice_lines` (invoice and credit note lines - sales), `fact_sales_order_lines` (sales order lines - orders booked), `fact_stock_ledger` (stock balances and movements, one snapshot per Inventory Audit Report date).
- Dimension tables (the descriptions): `dim_calendar` (one row per day, financial year and sales month), `dim_customers`, `dim_products`, `dim_fx_rates` (INR to JPY rate windows), `dim_sales_people`, `dim_tax_codes` (GST codes on sales orders), `dim_stock_movement_types` (kinds of stock ledger row).
- `load_log`: load history, one row per table per load run (a full load; incremental batches are possible): rows read / inserted / updated / skipped, Unknown keys, cleaning fixes.
- ML results (estimates made by models on the data, rebuilt by `run_ml` after each load; no foreign keys): `ml_sales_forecast` (sales forecast of the next sales months), `ml_forecast_coverage` (how often that forecast's 80 % / 95 % ranges held the actual sales in the backtest), `ml_customer_risk` (customers who might stop buying), `ml_customer_segments` (customer groups by buying behaviour), `ml_cross_sell` (cross-sell: up to 5 products to suggest with each product, from products bought on the same invoice), `ml_cross_sell_backtest` (how accurate those suggestions are), `ml_reorder_plan` (raw-material reorder plan: which raw materials run out, what to reorder), `ml_material_forecast` (raw-material use forecast of the next 3 months), `ml_material_models` (the models compared for that forecast), `ml_demand_forecast` (product demand forecast in units per CALENDAR month for material planning - not the sales forecast, which is in sales months), `ml_demand_models` (the methods compared for it: MAE, WAPE, bias), `ml_demand_coverage` (how often its ranges held the actual units), `ml_run_log` (the ML runs).
- Machine health (Predictive Maintenance, SIMULATED demo data made by `run_ml`, not real machines): `sim_machines`, `sim_production_runs` (which machine made which real product when), `sim_machine_readings`, `sim_machine_events`; the model's results `ml_maintenance_scores` (each reading judged) and `ml_maintenance_models` (its accuracy).
- Production records (SIMULATED demo data made by `python ml/production_demo.py` for the 77 trochoid pumps that have real production receipts, not real production data; only each finished-product order's quantity and date come from a real 'SI' production receipt line of `fact_stock_ledger`): `sim_production_orders`, `sim_production_receipts` (finished lots), `sim_operation_logs`, `sim_material_issues`, `sim_material_lots`, `sim_inspection_results`, `sim_nonconformances`, `sim_routings`, `sim_routing_operations`, `sim_work_centres`, `sim_inspection_plans`.
- Every fact key column is NOT NULL and has a real FOREIGN KEY to its dimension, so a plain JOIN never loses rows (Unknown keys point to the -1 row).
- Questions about sales / revenue / invoice value use `fact_invoice_lines`; about orders, order intake or open orders use `fact_sales_order_lines`; about stock or inventory value use `fact_stock_ledger`.
- The data changes with every load, so never assume a last date: check it with MIN / MAX on the date columns (business rule 'Data coverage'). Loaded on 17-Nov-2026: sales orders 01-Apr-2024 to 31-Oct-2026; invoices 02-Apr-2024 to 31-Oct-2026; calendar 01-Apr-2024 to 31-Mar-2027.

## How the ss_gold tables join (all foreign keys)

Every relationship is a real FOREIGN KEY (17 in total). Join on exactly these columns:
- fact_invoice_lines.customer_id = dim_customers.customer_id
- fact_invoice_lines.fx_rate_id = dim_fx_rates.fx_rate_id
- fact_invoice_lines.invoice_date_id = dim_calendar.date_id
- fact_invoice_lines.note_date_id = dim_calendar.date_id
- fact_invoice_lines.product_id = dim_products.product_id
- fact_invoice_lines.sales_person_id = dim_sales_people.sales_person_id
- fact_sales_order_lines.customer_id = dim_customers.customer_id
- fact_sales_order_lines.delivery_date_id = dim_calendar.date_id
- fact_sales_order_lines.fx_rate_id = dim_fx_rates.fx_rate_id
- fact_sales_order_lines.order_date_id = dim_calendar.date_id
- fact_sales_order_lines.product_id = dim_products.product_id
- fact_sales_order_lines.sales_person_id = dim_sales_people.sales_person_id
- fact_sales_order_lines.tax_code_id = dim_tax_codes.tax_code_id
- fact_stock_ledger.movement_type_id = dim_stock_movement_types.movement_type_id
- fact_stock_ledger.posting_date_id = dim_calendar.date_id
- fact_stock_ledger.product_id = dim_products.product_id
- fact_stock_ledger.report_date_id = dim_calendar.date_id

## Unknown (-1) rows in every dimension

- Every dimension table, including `dim_calendar`, has an Unknown row with id -1: dim_calendar.date_id = -1, dim_customers.customer_id = -1 ('Unknown customer'), dim_products.product_id = -1 ('UNKNOWN'), dim_fx_rates.fx_rate_id = -1 (exchange_rate NULL), dim_sales_people.sales_person_id = -1, dim_tax_codes.tax_code_id = -1, dim_stock_movement_types.movement_type_id = -1.
- A fact row whose code or date was not found gets -1 and is NEVER dropped, so totals stay complete. Keep -1 rows in totals and show them as 'Unknown'.
- -1 is also used where a date does not apply: fact_invoice_lines.note_date_id = -1 on invoice rows (not a note); fact_stock_ledger.posting_date_id = -1 on balance rows.
- Facts keep the source codes in src_* columns (e.g. fact_sales_order_lines.src_customer_code) so a -1 row can be traced.
- Service lines (no item code) always have product_id -1; sales orders dated before 21-Dec-2024 have fx_rate_id -1 (no exchange rate). How many -1 keys there are changes with each load: count them with SUM(customer_id = -1) etc.

## Date columns that join to dim_calendar.date_id

All *_date_id columns hold yyyymmdd as a number (20260920 = 20-Sep-2026) and join to `dim_calendar.date_id`:
- fact_invoice_lines.invoice_date_id = dim_calendar.date_id (invoice date; for credit notes the note date)
- fact_invoice_lines.note_date_id = dim_calendar.date_id (credit / debit note date; -1 on invoice rows)
- fact_sales_order_lines.order_date_id = dim_calendar.date_id (order posting date)
- fact_sales_order_lines.delivery_date_id = dim_calendar.date_id (promised delivery date)
- fact_stock_ledger.report_date_id = dim_calendar.date_id (stock report snapshot date)
- fact_stock_ledger.posting_date_id = dim_calendar.date_id (movement posting date; -1 on balance rows)
Each fact also keeps the plain DATE column (invoice_date, order_date, delivery_date, report_date, posting_date) for simple date filters like `invoice_date BETWEEN '2026-08-01' AND '2026-08-31'`.
Join the calendar to filter or group by calendar month (month_year), financial year (financial_year) or sales month (sales_month).

## dim_calendar - date key, calendar month and financial year columns

Table `dim_calendar` (dimension, incl. the -1 Unknown row). Primary key: `date_id`.
What one row is: One row per day from 01-Apr-2024 to 31-Mar-2027, plus the Unknown row -1. Gives every date its calendar month, Indian financial year (Apr-Mar) and sales month (21st to 20th). Every *_date_id in the facts points here.
Every *_date_id column of the fact tables joins here: join <fact>.<x>_date_id = dim_calendar.date_id, then filter or group on the calendar columns (month_year, financial_year, sales_month ...).
Calendar month ('Sep 2026' = 1st to last day) is month_year; the sales month is a different column (see 'dim_calendar - sales month columns').
Joined from: fact_invoice_lines.invoice_date_id = dim_calendar.date_id; fact_invoice_lines.note_date_id = dim_calendar.date_id; fact_sales_order_lines.delivery_date_id = dim_calendar.date_id; fact_sales_order_lines.order_date_id = dim_calendar.date_id; fact_stock_ledger.posting_date_id = dim_calendar.date_id; fact_stock_ledger.report_date_id = dim_calendar.date_id.

Columns:
- `date_id` INT (primary key): Date key = yyyymmdd as a number (20260920 = 20-Sep-2026). -1 = unknown or not applicable date.
- `full_date` DATE: The calendar date. NULL only on the -1 row.
- `day_of_month` TINYINT: Day of the month, 1-31.
- `day_name` VARCHAR(10): Day name, e.g. Monday.
- `day_of_week` TINYINT: Day of the week, 1 = Monday ... 7 = Sunday.
- `week_of_year` TINYINT: ISO week number, 1-53.
- `month_no` TINYINT: Calendar month number, 1 = January ... 12 = December.
- `month_name` VARCHAR(10): Calendar month name, e.g. September.
- `month_short` VARCHAR(3): Short calendar month name, e.g. Sep.
- `month_year` VARCHAR(8): Calendar month label, e.g. 'Sep 2026' (1st to last day of the month).
- `calendar_quarter` TINYINT: Calendar quarter 1-4 (1 = Jan-Mar).
- `calendar_year` SMALLINT: Calendar year, e.g. 2026.
- `financial_year` VARCHAR(4): Indian financial year (1-Apr to 31-Mar) as SS Manufacturing writes it: '2627' = FY 2026-27 = 01-Apr-2026 to 31-Mar-2027.
- `financial_year_label` VARCHAR(10): Financial year label, e.g. 'FY 2026-27'.
- `fiscal_period` TINYINT: Month number inside the financial year: 1 = April ... 12 = March.
- `fiscal_quarter` TINYINT: Quarter inside the financial year: 1 = Apr-Jun, 2 = Jul-Sep, 3 = Oct-Dec, 4 = Jan-Mar.
- `is_month_end` CHAR(1): 'Y' on the last day of a calendar month, else 'N'.
- `is_weekend` CHAR(1): 'Y' on Saturday and Sunday, else 'N'.

## dim_calendar - sales month columns (21st to 20th)

Table `dim_calendar` (dimension): one row per day (01-Apr-2024 to 31-Mar-2027) plus the Unknown row -1. Primary key: `date_id`.
sales month = 21st of the previous month to the 20th, named after the month it ENDS in: 'Oct 2026' = 21-Sep-2026 to 20-Oct-2026. Filter with dim_calendar.sales_month = 'Oct 2026' after join <fact>.<x>_date_id = dim_calendar.date_id.

Columns:
- `sales_month` VARCHAR(8): sales month of this date, e.g. 'Oct 2026'. A sales month runs from the 21st of the previous month to the 20th and is named after the month it ENDS in (21-Sep-2026 .. 20-Oct-2026 = 'Oct 2026').
- `sales_month_name` VARCHAR(10): Month name of the sales month, e.g. 'October'.
- `sales_month_no` TINYINT: Calendar month number of the sales month (10 for 'Oct 2026').
- `sales_year` VARCHAR(4): Financial year of the sales month, same style as financial_year: '2627' = sales months Apr 2026 .. Mar 2027 (21-Mar-2026 .. 20-Mar-2027).
- `sales_period_no` TINYINT: Position of the sales month in its sales year: 1 = April ... 12 = March.
- `sales_period_start` DATE: First day of the sales month (the 21st of the previous month).
- `sales_period_end` DATE: Last day of the sales month (the 20th).

## dim_customers - keys, names, customer group and country

Table `dim_customers` (dimension, incl. the -1 Unknown row). Primary key: `customer_id`.
What one row is: Customers (dimension). One row per SAP customer from the Customer Master Report, plus customers that exist only in the client's Customer list sheet (no BP code yet), plus the Unknown row -1.
Use dim_customers.customer_name in reports (not the src_/billing names on the facts).
Joined from: fact_invoice_lines.customer_id = dim_customers.customer_id; fact_sales_order_lines.customer_id = dim_customers.customer_id.

Columns:
- `customer_id` INT (primary key): Customer key. -1 = Unknown customer (code or name not found in the master).
- `customer_code` VARCHAR(20): SAP business-partner code (BP code), e.g. 'C0001'. NULL for sheet-only customers (source_system 'CLIENT_SHEET'). 'UNKNOWN' on the -1 row.
- `customer_name` VARCHAR(255): Customer company name.
- `client_customer_code` VARCHAR(20): The client's own customer code from the 'Customer list' sheet (e.g. '50001'), matched on BP code. NULL when the sheet gives none.
- `customer_group` VARCHAR(50): SAP customer group: 'Local Customer', 'Foreign Customer' or 'Customers'.
- `type_of_business` VARCHAR(50): SAP type of business, e.g. 'Company'.
- `city` VARCHAR(100): Bill-to city.
- `zip_code` VARCHAR(20): Bill-to ZIP / PIN code.
- `state` VARCHAR(100): Bill-to state (Indian customers; NULL for foreign customers).
- `country` VARCHAR(100): Bill-to country in plain English, spelling corrected (e.g. 'United Arab Emirates').
- `country_iso_code` VARCHAR(3): ISO 3166 3-letter country code from the client's Country master, e.g. IND, JPN. NULL if the country is not in that master.
- `country_segment` VARCHAR(30): Client's country segment for sales reporting, e.g. '1.JAPAN', '2.ASIA', '3.AMERICA', '4.EUROPE', '5.MIDDLE EAST'.
- `accounts_receivable` VARCHAR(100): Receivables (debtors) ledger: 'Sundry Debtors - India' or 'Sundry Debtors - Foreign'.

## dim_customers - address, tax ids, contacts and source columns

Table `dim_customers` (dimension): one row per customer plus the Unknown row -1. Primary key: `customer_id`.
3 customers come only from the client's Customer list sheet (source_system 'CLIENT_SHEET', no customer_code); they have no orders or invoices yet.

Columns:
- `billing_address` VARCHAR(500): Bill-to street address (master column 'BUILDING/FLOOR/ROOM').
- `gstin` VARCHAR(20): Customer's GST registration number (Indian customers).
- `gst_type` VARCHAR(50): GST registration type, e.g. 'Regular/TDS/ISD'.
- `pan_no` VARCHAR(20): Customer's PAN (Indian income-tax id).
- `mobile_phone` VARCHAR(30): Contact mobile number.
- `email` VARCHAR(150): Contact e-mail address.
- `is_active` CHAR(1): 'Y' = active in SAP, 'N' = inactive. NULL for sheet-only customers.
- `source_system` VARCHAR(20): Where the row comes from: 'CUSTOMER_MASTER' (SAP Customer Master Report) or 'CLIENT_SHEET' (only in the client's Customer list sheet, no BP code yet). 'UNKNOWN' on the -1 row.
- `is_current` CHAR(1): 'Y' = current version (always 'Y'; no history is kept).

## dim_products - keys, codes and product classification

Table `dim_products` (dimension, incl. the -1 Unknown row). Primary key: `product_id`.
What one row is: Products / items (dimension). One row per SAP item from the Item Master, with the client's product classification (PTC_SSMI / PCT_SSMJ sheets) joined on the foreign code, plus the Unknown row -1.
product_category / product_segment_* / middle_class_* are the CLIENT (SS Manufacturing Japan) classification; sap_segment is SAP's own product family. NULL product_category = not classified (show it as 'Not classified', never drop it).
Joined from: fact_invoice_lines.product_id = dim_products.product_id; fact_sales_order_lines.product_id = dim_products.product_id; fact_stock_ledger.product_id = dim_products.product_id.

Columns:
- `product_id` INT (primary key): Product key. -1 = Unknown product (item code not found, or a line without item code such as a service charge).
- `product_code` VARCHAR(30): SAP item number, e.g. 'FG00001'. Prefix: FG = finished goods, RM = raw material, CO = consumables, CA = capital item. 'UNKNOWN' on the -1 row.
- `product_description` VARCHAR(255): Item description from the SAP item master.
- `item_group` VARCHAR(50): SAP item group: 'Finished goods', 'Raw material', 'Consumables' or 'Capital Item'.
- `foreign_code` VARCHAR(50): Client's (SS Manufacturing Japan) product code for the item. 'India - No Foreign Code' when SAP has none.
- `product_category` VARCHAR(50): Client classification - category, e.g. 'Trochoid pumps'. From the PTC_SSMI / PCT_SSMJ row whose product code = foreign_code. NULL = not classified.
- `product_segment_code` VARCHAR(20): Client classification - product segment code, e.g. 'L-01'.
- `product_segment_name` VARCHAR(100): Client classification - product segment name, e.g. 'L-01 Trochoid'.
- `middle_class_code` VARCHAR(20): Client classification - middle segment code, e.g. '194'.
- `middle_class_name` VARCHAR(100): Client classification - middle segment name, e.g. 'Trochoid group'.
- `sales_agency` VARCHAR(10): Which client sheet classified the item: 'SSM-I' (sheet PTC_SSMI) or 'SSMJ' (sheet PCT_SSMJ). NULL = not classified.
- `sap_segment` VARCHAR(50): SAP item master 'Segment' (product family), e.g. 'Trochoid pumps'.
- `sap_product_segment` VARCHAR(20): SAP item master 'Product Segment' code, e.g. 'L-06' (can differ from the client's product_segment_code).
- `hsn_code` VARCHAR(20): HSN code (Indian GST goods classification).

## dim_products - SAP master price, stock quantities and status

Table `dim_products` (dimension): one row per SAP item plus the Unknown row -1. Primary key: `product_id`.
These are values from the SAP item master export, not movements. For stock on a date use fact_stock_ledger (Closing balance rows).

Columns:
- `amount` DECIMAL(15,2): 'Amount' from the SAP item master: the item's price per unit in INR as kept in SAP.
- `in_stock_qty` DECIMAL(15,3): 'In Stock' quantity when the item master was exported (for stock on a date use fact_stock_ledger).
- `ordered_from_supplier_qty` DECIMAL(15,3): 'Order to Supplier' - quantity on open purchase orders.
- `ordered_by_customers_qty` DECIMAL(15,3): 'Order by Customer' - quantity on open customer orders.
- `minimum_inventory_qty` DECIMAL(15,3): Minimum inventory level set in SAP (0 = none).
- `lead_time_days` SMALLINT: Lead time in days. NULL when not set.
- `pricing_unit` VARCHAR(20): SAP pricing unit, e.g. 'Manual'.
- `is_active` CHAR(1): 'Y' = active item, 'N' = inactive.
- `last_updated_on` DATE: Date the item record was last updated in SAP (master column 'Date of Udate').

## dim_fx_rates - INR to JPY exchange rate windows

Table `dim_fx_rates` (dimension, incl. the -1 Unknown row). Primary key: `fx_rate_id`.
What one row is: INR -> JPY exchange rates (dimension). One row per monthly rate window (21st of the previous month to the 20th = one sales month), plus the Unknown row -1. JPY value = INR value x exchange_rate.
JPY value = INR value x dim_fx_rates.exchange_rate of the window holding the date: join fact_invoice_lines.fx_rate_id = dim_fx_rates.fx_rate_id (or fact_sales_order_lines.fx_rate_id). The first window starts on 21-Dec-2024 ('Jan 2025') and new months arrive with each load; the -1 row has exchange_rate NULL (no rate for that date).
Joined from: fact_invoice_lines.fx_rate_id = dim_fx_rates.fx_rate_id; fact_sales_order_lines.fx_rate_id = dim_fx_rates.fx_rate_id.

Columns:
- `fx_rate_id` INT (primary key): Exchange-rate window key. -1 = Unknown (date outside every window).
- `rate_month` VARCHAR(8): Month the rate is for, written like dim_calendar.sales_month, e.g. 'Oct 2026'.
- `start_date` DATE: First day the rate applies (the 21st of the previous month).
- `end_date` DATE: Last day the rate applies (the 20th).
- `from_currency` VARCHAR(3): Currency converted from: 'INR'.
- `to_currency` VARCHAR(3): Currency converted to: 'JPY'.
- `exchange_rate` DECIMAL(12,6): Japanese yen for 1 Indian rupee in this window.
- `remarks` VARCHAR(255): Remark from the rate file, e.g. 'Old Exchange Rate'.

## dim_sales_people - sales persons

Table `dim_sales_people` (dimension, incl. the -1 Unknown row). Primary key: `sales_person_id`.
What one row is: Sales people (dimension). Distinct 'Sales Employee' names from the sales order and invoice files, plus the Unknown row -1.
Report the person with dim_sales_people.sales_person_name. The -1 row is 'Unknown'.
Joined from: fact_invoice_lines.sales_person_id = dim_sales_people.sales_person_id; fact_sales_order_lines.sales_person_id = dim_sales_people.sales_person_id.

Columns:
- `sales_person_id` INT (primary key): Sales person key. -1 = Unknown / not given.
- `sales_person_name` VARCHAR(100): Name without title, e.g. 'Rahul Verma'.
- `name_with_title` VARCHAR(110): Name as written in the files, e.g. 'Mr. Rahul Verma'.
- `designation` VARCHAR(30): Job title: 'Sales Person'.
- `is_current` CHAR(1): 'Y' = current (always 'Y').

## dim_tax_codes - GST tax codes on sales orders

Table `dim_tax_codes` (dimension, incl. the -1 Unknown row). Primary key: `tax_code_id`.
What one row is: GST tax codes used on sales orders (dimension), plus the Unknown row -1. Invoices carry their GST rates and amounts as columns instead.
Only fact_sales_order_lines uses this table. Invoice lines carry their GST as columns (igst_amount, cgst_amount, sgst_amount).
Joined from: fact_sales_order_lines.tax_code_id = dim_tax_codes.tax_code_id.

Columns:
- `tax_code_id` INT (primary key): Tax code key. -1 = Unknown.
- `tax_code` VARCHAR(20): Tax code from the sales order 'TAX Information', spaces removed, upper case, e.g. 'IGST18', 'CSGST18', 'IGST0'.
- `tax_type` VARCHAR(20): 'IGST' = inter-state GST; 'CSGST' = intra-state GST split half CGST + half SGST.
- `tax_rate` DECIMAL(5,2): Total GST rate in percent, e.g. 18.00.
- `tax_description` VARCHAR(100): Meaning in plain English.

## dim_stock_movement_types - kinds of stock ledger row

Table `dim_stock_movement_types` (dimension, incl. the -1 Unknown row). Primary key: `movement_type_id`.
What one row is: Kinds of row in the stock ledger (fixed list, dimension). BALANCE rows are stock balances (Opening / Closing); MOVEMENT rows are stock movements whose type comes from the letters before the document number.
Rows: -1 Unknown; 1 Opening Balance (BALANCE); 2 Closing balance (BALANCE); 3 Purchase (PD, PU, PC); 4 Landed cost (IF); 5 COGS (IN, CN, DN, RE); 6 Inventory transfer (IM); 7 Production (SO, SI, MR). Filter fact_stock_ledger rows by joining fact_stock_ledger.movement_type_id = dim_stock_movement_types.movement_type_id and using movement_type or row_kind.
Joined from: fact_stock_ledger.movement_type_id = dim_stock_movement_types.movement_type_id.

Columns:
- `movement_type_id` INT (primary key): Movement type key. -1 = Unknown document prefix.
- `movement_type` VARCHAR(30): 'Opening Balance', 'Closing balance', 'Purchase', 'Landed cost', 'COGS', 'Inventory transfer' or 'Production'.
- `row_kind` VARCHAR(10): 'BALANCE' = a stock balance row (never add it to movements); 'MOVEMENT' = a stock movement.
- `doc_prefixes` VARCHAR(50): Document prefixes (letters before the number in fact_stock_ledger.document_no) that mean this type, e.g. 'PD, PU, PC'.
- `direction` VARCHAR(10): Usual stock direction: 'IN', 'OUT', 'IN / OUT', or '-' for balances.

## fact_sales_order_lines - what one row is, keys and joins

Table `fact_sales_order_lines` (fact). Primary key: `sales_order_line_id`.
What one row is: Sales order lines (fact). One row per line of the Sales Order Report, nothing dropped. Amounts in INR. SO numbers restart every financial year.
Identify one sales order by so_number + dim_calendar.financial_year of order_date_id (SO numbers restart every financial year). Count orders with COUNT(DISTINCT s.so_number, c.financial_year).
Joins: join fact_sales_order_lines.customer_id = dim_customers.customer_id; join fact_sales_order_lines.delivery_date_id = dim_calendar.date_id; join fact_sales_order_lines.fx_rate_id = dim_fx_rates.fx_rate_id; join fact_sales_order_lines.order_date_id = dim_calendar.date_id; join fact_sales_order_lines.product_id = dim_products.product_id; join fact_sales_order_lines.sales_person_id = dim_sales_people.sales_person_id; join fact_sales_order_lines.tax_code_id = dim_tax_codes.tax_code_id.

Columns:
- `sales_order_line_id` INT (primary key): Sales order line key, in file order.
- `source_row_no` INT: Row number ('#') in Sales Order Report.xlsx, for tracing.
- `order_date_id` INT: Order (posting) date -> dim_calendar.date_id. -1 = date missing or outside the calendar.
- `order_date` DATE: Order posting date (file column 'Posting Date').
- `delivery_date_id` INT: Promised delivery date -> dim_calendar.date_id. -1 = missing / outside the calendar.
- `delivery_date` DATE: Promised delivery date.
- `customer_id` INT: -> dim_customers.customer_id (matched on the customer code). -1 = Unknown.
- `product_id` INT: -> dim_products.product_id (matched on the item number). -1 = no item number (service line) or item not in the master.
- `sales_person_id` INT: -> dim_sales_people.sales_person_id. -1 = Unknown.
- `tax_code_id` INT: -> dim_tax_codes.tax_code_id. -1 = Unknown.
- `fx_rate_id` INT: -> dim_fx_rates.fx_rate_id: the INR->JPY window holding the order date. -1 = order date before the first rate window (21-Dec-2024).

## fact_sales_order_lines - order number, status, quantity and amount columns

Table `fact_sales_order_lines` (fact): one row per sales order line (amounts in INR). Primary key: `sales_order_line_id`.
Order value before GST = SUM(total_amount); GST = SUM(tax_total). Status is the same on every line of an order.

Columns:
- `so_number` INT: Sales order number. Numbers RESTART every financial year: identify an order by so_number + financial year of the order date, never by so_number alone.
- `customer_ref_no` VARCHAR(50): Customer's purchase-order reference, e.g. 'PO/4256/24-25'.
- `status` VARCHAR(20): 'Open' = ordered, not yet (fully) invoiced; 'Closed' = completed; 'Canceled' = cancelled.
- `item_description` VARCHAR(255): Item description on the line (NULL on service lines).
- `hsn_code` VARCHAR(20): HSN code on the line (NULL on service lines).
- `quantity` DECIMAL(15,3): Ordered quantity (0 on service lines).
- `unit_price` DECIMAL(15,2): Price per unit in INR, before discount.
- `discount_pct` DECIMAL(6,2): Line discount in percent.
- `total_amount` DECIMAL(15,2): Line value in INR after discount, before GST (file 'Total (LC)'). Service lines carry the charge here with quantity 0.
- `tax_total` DECIMAL(15,2): GST on the line in INR.
- `payment_terms` VARCHAR(50): Payment terms, e.g. 'Net-30', '100% ADVANCE'.

## fact_sales_order_lines - contact, address, remarks and source (src_) columns

Table `fact_sales_order_lines` (fact): one row per sales order line (amounts in INR). Primary key: `sales_order_line_id`.
src_* columns hold the values exactly as in the file, to trace -1 Unknown keys; use the dimension tables for names in reports.

Columns:
- `contact_person` VARCHAR(100): Customer contact person for the order.
- `contact_number` VARCHAR(30): Customer contact phone number.
- `bill_to_address` VARCHAR(500): Bill-to address on the order.
- `ship_to_address` VARCHAR(500): Ship-to address on the order.
- `remarks` VARCHAR(500): Remarks on the order line.
- `src_customer_code` VARCHAR(20): Customer code exactly as in the file (cleaned), to trace -1 rows.
- `src_customer_name` VARCHAR(255): Customer name as in the file, for tracing (use dim_customers.customer_name in reports).
- `src_product_code` VARCHAR(30): Item number as in the file (NULL on service lines), to trace -1 rows.
- `src_sales_person` VARCHAR(110): Sales employee as written in the file, for tracing.
- `src_tax_code` VARCHAR(30): Tax information as written in the file, e.g. 'IGST 18', for tracing.

## fact_invoice_lines - what one row is, keys and joins

Table `fact_invoice_lines` (fact). Primary key: `invoice_line_id`.
What one row is: Invoice lines and credit / debit note lines (fact). One row per line of Sales Invoice Details (document_type 'INVOICE') plus one row per line of GSTR1_Credit_Debit_Note.csv (document_type 'CREDIT_NOTE' or 'DEBIT_NOTE'). Amounts in INR. Net sales = SUM(net_taxable_value) (credit notes are negative there).
document_type tells invoice lines ('INVOICE') from credit notes ('CREDIT_NOTE') and debit notes ('DEBIT_NOTE'). Count invoices with COUNT(DISTINCT invoice_number) WHERE document_type = 'INVOICE'.
Joins: join fact_invoice_lines.customer_id = dim_customers.customer_id; join fact_invoice_lines.fx_rate_id = dim_fx_rates.fx_rate_id; join fact_invoice_lines.invoice_date_id = dim_calendar.date_id; join fact_invoice_lines.note_date_id = dim_calendar.date_id; join fact_invoice_lines.product_id = dim_products.product_id; join fact_invoice_lines.sales_person_id = dim_sales_people.sales_person_id.

Columns:
- `invoice_line_id` INT (primary key): Invoice line key: invoice lines first (file order), then note lines.
- `source_format` VARCHAR(20): Source file: 'INVOICE_DETAILS' = Sales Invoice Details.xlsx; 'CREDIT_NOTE' / 'DEBIT_NOTE' = GSTR1_Credit_Debit_Note.csv.
- `document_type` VARCHAR(15): 'INVOICE', 'CREDIT_NOTE' (reduces sales, negative net_* values) or 'DEBIT_NOTE' (positive).
- `source_row_no` INT: Row number in the source file ('#' for invoices, data line number for notes), for tracing.
- `invoice_date_id` INT: -> dim_calendar.date_id of invoice_date (for notes: the NOTE date). -1 = missing / outside the calendar.
- `invoice_date` DATE: Invoice date; for credit / debit notes the note date (so a note reduces sales in the month it is issued).
- `customer_id` INT: -> dim_customers.customer_id. Found via the sales order (SO number + financial year), else the billing name; notes use the original invoice's customer. -1 = Unknown.
- `product_id` INT: -> dim_products.product_id (item code; for notes the original invoice line with the same description). -1 = no item (service line) or not found.
- `sales_person_id` INT: -> dim_sales_people.sales_person_id (notes: the original invoice's sales person). -1 = Unknown.
- `fx_rate_id` INT: -> dim_fx_rates.fx_rate_id: the INR->JPY window holding invoice_date. -1 = outside every window.

## fact_invoice_lines - invoice number, sales order, sale type and customer columns

Table `fact_invoice_lines` (fact): one row per invoice line or credit / debit note line (amounts in INR). Primary key: `invoice_line_id`.
Export vs domestic: fact_invoice_lines.sale_type ('Domestic', 'Export', 'Service'). OEM / after-market: fact_invoice_lines.customer_type (often NULL). Link to the sales order with so_number + so_date (= fact_sales_order_lines.order_date).

Columns:
- `invoice_number` VARCHAR(30): Invoice number, e.g. 'SSMI/D/2526/169'. For notes: the ORIGINAL invoice the note corrects.
- `invoice_series` VARCHAR(5): Document series: D = domestic, E = export, S = service, DU = duplicate (from the invoice number); CN = credit note, DN = debit note.
- `transaction_type` VARCHAR(30): Transaction type from the invoice file, e.g. 'GST Tax Invoice'. NULL on note rows.
- `so_number` INT: Sales order number the line was invoiced from (notes: from the original invoice). Restarts every financial year - pair it with so_date.
- `so_date` DATE: Date of that sales order.
- `customer_ref_no` VARCHAR(50): Customer's purchase-order reference.
- `customer_type` VARCHAR(10): 'OEM' or 'AFT' (after-market); often blank.
- `territory` VARCHAR(50): Sales territory, e.g. 'South Region - 1', 'Export'.
- `sale_type` VARCHAR(10): 'Domestic', 'Export' or 'Service' (file 'Type Export/Domestic'; notes: from the original invoice).
- `customer_billing_name` VARCHAR(255): Bill-to customer name as on the document.
- `customer_billing_city` VARCHAR(100): Bill-to city as on the document.
- `place_of_supply_state` VARCHAR(10): GST place of supply, 2-letter state code, e.g. 'KA'. NULL for exports.
- `country` VARCHAR(100): Bill-to country (spelling corrected; notes: from the original invoice).
- `customer_billing_gstin` VARCHAR(20): Customer's billing GSTIN.
- `customer_shipping_gstin` VARCHAR(20): Customer's shipping GSTIN.
- `customer_billing_address` VARCHAR(500): Bill-to address as on the document.
- `customer_shipping_address` VARCHAR(500): Ship-to address as on the document.
- `src_sales_person` VARCHAR(110): Sales employee as written in the invoice file, for tracing (NULL on note rows).
- `remarks` VARCHAR(500): Remarks on the invoice, e.g. 'Based On Sales Orders 182.'.

## fact_invoice_lines - item and quantity columns

Table `fact_invoice_lines` (fact): one row per invoice line or credit / debit note line (amounts in INR). Primary key: `invoice_line_id`.
Use net_quantity for quantity sold (credit notes negative); quantity is as printed (always positive). Service lines have item_type 'S', quantity 0 and product_id -1.

Columns:
- `item_type` VARCHAR(1): 'G' = goods, 'S' = service.
- `src_product_code` VARCHAR(30): SAP item code as in the invoice file ('Part Code SAP Code'), to trace -1 rows. NULL on service lines and on note rows (the note file has no item code).
- `foreign_code` VARCHAR(50): Client's product code as on the invoice line ('Item Foreign Code'); NULL when the item has none.
- `item_description` VARCHAR(255): Item description as on the document.
- `hsn_code` VARCHAR(20): HSN code (goods) as on the document.
- `sac_code` VARCHAR(20): SAC code (services) as on the document.
- `uom` VARCHAR(20): Unit of measure as in SAP, e.g. 'Manual'.
- `quantity` DECIMAL(15,3): Quantity as printed on the document (always positive; see net_quantity).
- `unit_price` DECIMAL(15,2): Price per unit in INR.
- `net_quantity` DECIMAL(15,3): Signed quantity: + for invoices and debit notes, - for credit notes.

## fact_invoice_lines - invoice value: taxable value, net taxable value, freight and totals

Table `fact_invoice_lines` (fact): one row per invoice line or credit / debit note line (amounts in INR). Primary key: `invoice_line_id`.
Use these columns for any question about invoice value, sales value or the amount of an invoice.
Invoice value / net sales (INR, before GST and freight) = SUM(fact_invoice_lines.net_taxable_value) - credit notes are already negative there. taxable_value is as printed (always positive), so never SUM taxable_value over credit notes.
Sales value incl. freight = SUM(net_taxable_value) + SUM(COALESCE(freight_amount, 0)). Incl. GST = SUM(net_line_total_incl_gst). Never SUM invoice_total_incl_gst (repeated on every line).

Columns:
- `taxable_value` DECIMAL(15,2): Taxable value in INR, before GST and freight, as printed (always positive; see net_taxable_value).
- `net_taxable_value` DECIMAL(15,2): Signed taxable value in INR: + for invoices and debit notes, - for credit notes. SUM(net_taxable_value) = net sales before GST and freight.
- `freight_amount` DECIMAL(15,2): Freight / packing charged on the line, INR (NULL on note rows). Sales value = net_taxable_value + freight_amount.
- `freight_detail` VARCHAR(50): What the freight amount is: 'Freight' or 'Packing Charges'.
- `freight_sac_code` VARCHAR(20): SAC code of the freight charge.
- `line_total_incl_gst` DECIMAL(15,2): Line total in INR including GST and freight, as printed (always positive).
- `net_line_total_incl_gst` DECIMAL(15,2): Signed line total incl. GST in INR (- for credit notes).
- `doc_round_off` DECIMAL(15,2): Document-level rounding in INR.
- `invoice_total_incl_gst` DECIMAL(15,2): Total of the WHOLE invoice incl. GST, repeated on every line of the invoice - do not SUM it over lines. NULL on note rows.
- `invoice_discount_pct` DECIMAL(6,2): Invoice-level discount in percent.

## fact_invoice_lines - GST tax columns (IGST, CGST, SGST, cess)

Table `fact_invoice_lines` (fact): one row per invoice line or credit / debit note line (amounts in INR). Primary key: `invoice_line_id`.
GST on invoices = SUM(igst_amount + cgst_amount + sgst_amount). These amounts are positive as printed, also on credit notes - subtract credit note rows (document_type = 'CREDIT_NOTE') yourself if a net figure is needed.

Columns:
- `igst_rate` DECIMAL(5,2): IGST rate in percent (inter-state GST).
- `igst_amount` DECIMAL(15,2): IGST amount in INR.
- `cgst_rate` DECIMAL(5,2): CGST rate in percent (intra-state, central half).
- `cgst_amount` DECIMAL(15,2): CGST amount in INR.
- `sgst_rate` DECIMAL(5,2): SGST rate in percent (intra-state, state half).
- `sgst_amount` DECIMAL(15,2): SGST amount in INR.
- `cess_rate` DECIMAL(5,2): GST cess rate in percent (note rows only; NULL on invoice rows).
- `cess_amount` DECIMAL(15,2): GST cess amount in INR (note rows only).

## fact_invoice_lines - credit / debit note columns

Table `fact_invoice_lines` (fact): one row per invoice line or credit / debit note line (amounts in INR). Primary key: `invoice_line_id`.
Credit note rows: document_type = 'CREDIT_NOTE', invoice_series 'CN', invoice_date = the NOTE date, invoice_number = the ORIGINAL invoice, net_quantity / net_taxable_value / net_line_total_incl_gst negative, quantity / taxable_value positive as printed.

Columns:
- `note_number` VARCHAR(30): Credit / debit note number, e.g. 'SSMI/CN/2526/1' (series prefix + suffix + note no.). NULL on invoice rows.
- `note_series` VARCHAR(20): Note series, e.g. 'CN/2526' (CN + financial year). NULL on invoice rows.
- `note_date_id` INT: -> dim_calendar.date_id of note_date. -1 on invoice rows (not a note) or unknown.
- `note_date` DATE: Date the credit / debit note was issued. NULL on invoice rows.
- `note_value` DECIMAL(15,2): Total value of the note in INR incl. GST, as printed (positive). NULL on invoice rows.
- `original_invoice_number` VARCHAR(30): Invoice the note corrects. NULL on invoice rows.
- `original_invoice_date` DATE: Date of the invoice the note corrects. NULL on invoice rows.
- `issue_reason` VARCHAR(255): Reason given for the note, e.g. 'Rate difference / return - ...'.

## fact_stock_ledger - what one row is, keys and joins

Table `fact_stock_ledger` (fact). Primary key: `stock_ledger_id`.
What one row is: Stock ledger (fact) from the Inventory Audit Report 'as on DDMMYY'. Per item: a Closing balance row, an Opening Balance row, then the movements. Never SUM every row: stock value on a date = SUM(cumulative_value) of the 'Closing balance' rows of that report_date.
One report per Inventory Audit Report file (report_date from the file name 'as on DDMMYY'); new reports arrive with each load - list them with SELECT DISTINCT report_date. Current / latest stock = the newest report: report_date = (SELECT MAX(report_date) FROM fact_stock_ledger). Stock value on a date = SUM(cumulative_value) of the 'Closing balance' rows of that report_date (join dim_stock_movement_types, movement_type = 'Closing balance').
Joins: join fact_stock_ledger.movement_type_id = dim_stock_movement_types.movement_type_id; join fact_stock_ledger.posting_date_id = dim_calendar.date_id; join fact_stock_ledger.product_id = dim_products.product_id; join fact_stock_ledger.report_date_id = dim_calendar.date_id.

Columns:
- `stock_ledger_id` INT (primary key): Stock ledger row key, in file order.
- `source_row_no` INT: Row number ('#') in the inventory file, for tracing.
- `report_date_id` INT: -> dim_calendar.date_id of report_date. -1 = unknown.
- `report_date` DATE: Snapshot date, from the file name 'as on DDMMYY' (200926 = 20-Sep-2026).
- `product_id` INT: -> dim_products.product_id (matched on the item number). -1 = item not in the master.
- `movement_type_id` INT: -> dim_stock_movement_types.movement_type_id. Blank document = Closing balance, 'Opening Balance' = Opening Balance, else the letters before the document number decide.
- `posting_date_id` INT: -> dim_calendar.date_id of posting_date. -1 on balance rows (no posting date) or unknown.
- `posting_date` DATE: Posting date of the movement. NULL on balance rows.
- `system_date` DATE: Date the movement was entered in SAP. NULL on balance rows.

## fact_stock_ledger - document, quantity, cost and value columns

Table `fact_stock_ledger` (fact): one row per stock ledger row of the inventory report (balance or movement). Primary key: `stock_ledger_id`.
Balance rows (Opening Balance / Closing balance) carry the balance in cumulative_qty / cumulative_value; movement rows carry quantity and transaction_value. Never SUM cumulative_value over movement rows or over all rows.

Columns:
- `src_product_code` VARCHAR(30): Item number as in the file, filled down from the item's first row, to trace -1 rows.
- `item_description` VARCHAR(255): Item description (filled down like the item number).
- `document_no` VARCHAR(50): SAP document, e.g. 'PD 578' (prefix + number); 'Opening Balance' on opening rows; NULL on closing-balance rows.
- `doc_row` INT: Line number inside the SAP document.
- `warehouse_code` VARCHAR(10): SAP warehouse code, e.g. '03'. NULL on balance rows.
- `quantity` DECIMAL(15,3): Movement quantity: + = into stock, - = out of stock. NULL on balance rows.
- `unit_cost` DECIMAL(15,4): Cost per unit in INR.
- `transaction_value` DECIMAL(15,2): Value of the movement in INR (+ in, - out); 0 on balance rows.
- `cumulative_qty` DECIMAL(15,3): Running stock quantity after this row (on balance rows: the balance).
- `cumulative_value` DECIMAL(15,2): Running stock value in INR after this row (on balance rows: the balance value).

## load_log - load history per run and table (data quality)

Table `load_log` (run log: one row per table per load run). Primary key: `load_log_id`.
What one row is: Load history: one row per gold table per run of load_gold.py (run 1 = the FULL load from inputdata/, then one run per INCREMENTAL batch). Rows read, inserted / updated / skipped, rows with an Unknown (-1) key, every cleaning fix. A full load starts the history again.
Use it to answer 'when was the data last loaded / how many rows did the last load add, update or skip / how many Unknown keys / what was cleaned'. The latest run = `WHERE run_id = (SELECT MAX(run_id) FROM load_log)`. Not joined to any other table.

Columns:
- `load_log_id` INT (primary key): Log row key.
- `run_id` INT: Load run number: 1 = the full load; each incremental batch run adds 1. The latest run = MAX(run_id).
- `run_type` VARCHAR(12): 'FULL' = every table dropped and rebuilt from inputdata/; 'INCREMENTAL' = one batch folder merged into the existing tables (nothing dropped).
- `batch_name` VARCHAR(100): Folder the run read: 'inputdata' for the full load, e.g. 'batch_001' for a batch.
- `table_name` VARCHAR(64): Gold table this row is about.
- `source_file` VARCHAR(255): Input file(s) the table was built from.
- `source_rows` INT: Data rows read from the source file(s), empty lines not counted (for dim_calendar: days generated; dim_sales_people / dim_tax_codes: distinct names / codes found).
- `loaded_rows` INT: FULL run: rows loaded, not counting the -1 Unknown row. INCREMENTAL run: rows written by the run = inserted_rows + updated_rows.
- `inserted_rows` INT: Rows added by this run (business key not in the table before).
- `updated_rows` INT: Rows already in the table (same business key) whose values changed: updated in place, same id. 0 on a FULL run.
- `skipped_rows` INT: Rows read but not written: already in the table with the same values, or exact duplicate lines inside the batch (see fixes). 0 on a FULL run. For facts: source_rows = inserted_rows + updated_rows + skipped_rows.
- `table_rows_after` INT: Rows in the table after this run, not counting the -1 Unknown row.
- `unknown_key_rows` INT: Fact rows of this run where a key that should have matched fell back to -1 (details in fixes).
- `fixes` TEXT: Every cleaning fix with its count, '; ' separated. Rows are never dropped.
- `loaded_at` DATETIME: When this run loaded the table.

## ml_run_log - the ML runs (when the forecasts and estimates were made)

Table `ml_run_log` (ML results: one row per scenario per run of `python manage.py run_ml`). Primary key: `run_id` + `scenario`.
What one row is: one model run of one scenario: the ml_ table it wrote, the rows written, its key quality number and the newest invoice date the models used (data_to). The models work 'as of' data_to, not as of today; the ml_ result tables hold the LATEST run only and are rebuilt by run_ml after each data load. Their rows are ESTIMATES, not recorded facts (business rule 'ML results').
Use it for 'when were the forecasts made / up to which date / how accurate is the forecast / what data was each model built from' (trained_on). The latest run = `WHERE run_id = (SELECT MAX(run_id) FROM ml_run_log)`. Not joined to any other table.

Columns:
- `run_id` INT: Run number: 1 = the first run of ml/run_ml.py, +1 on every run. The latest run = MAX(run_id).
- `scenario` VARCHAR(30): Scenario: 'sales_forecast', 'customer_risk', 'customer_segments', 'cross_sell' or 'reorder_plan' (before 25-Nov: 'product_pairs', 'stock_runout').
- `result_table` VARCHAR(64): The ml_* table this scenario wrote, e.g. 'ml_sales_forecast'.
- `rows_written` INT: Rows the scenario wrote into its result table in this run.
- `metric_name` VARCHAR(60): Name of the scenario's key number, e.g. 'backtest MAPE % (last 6 months)' for the forecast.
- `metric_value` DECIMAL(18,2): Value of that key number (e.g. 3.85 = a 3.85 % average error).
- `seconds` DECIMAL(9,2): Seconds the scenario took (reading, training and preparing; not the writing).
- `data_to` DATE: Newest invoice date in ss_gold the models used (e.g. 2026-10-31). Results are 'as of' this date.
- `run_at` DATETIME: When this run wrote its results.
- `trained_on` VARCHAR(255): The data this scenario was trained on / built from, in plain English, e.g. '30 complete sales months May 2024 - Oct 2026 (net sales per sales month)' for the forecast, 'invoices 02-Apr-2024 - 31-Oct-2026' for the customer groups, '31 complete months Apr 2024 - Oct 2026 of raw-material use (Production issues in the stock ledger) per material, ...; stock report 31-Oct-2026' for the reorder plan. NULL for runs before 18-Nov-2026.

## ml_sales_forecast - sales forecast for the next 6 sales months (total, every product, every customer)

Table `ml_sales_forecast` (ML results: a FORECAST, not actual sales). Primary key: `forecast_id`.
What one row is: the forecast of one future sales month at one level: 'TOTAL' = the whole company (net sales INR and all units), 'PRODUCT' = one product (units: forecast_units, low_units, high_units; and net sales INR) - every product sold in the last 12 complete sales months, 'CUSTOMER' = one customer (net sales INR only) - every customer that bought in them. All three levels have the same 6 sales months after the newest complete sales month (Nov 2026 to Apr 2027 for the data to 31-Oct-2026). low_* to high_* = the range built for an 80 % target, low_*_95 to high_*_95 = a wider range built for a 95 % target, both wider for months further ahead on the TOTAL rows. 80 % / 95 % are targets, not guarantees: how often the ranges held past actuals is in `ml_forecast_coverage`. ALWAYS filter one level - never add TOTAL, PRODUCT and CUSTOMER rows together. Never add forecast_inr to actual sales.
Use it for 'what will our sales be next month / in the next 3 or 6 months', 'how many units of product X / of coolant pumps will we sell', 'top products / customers in the next months', 'forecast for customer X / for a state'. A product category = SUM of its PRODUCT rows (JOIN dim_products ON product_id); a state / customer group = SUM of its CUSTOMER rows (JOIN dim_customers ON customer_id). No forecast of units per customer, of a product for one customer, of sales persons, or after the last forecast month. One multivariate model (gradient boosting) learns from all products / customers together (own history, open orders, the season, the category's and the company's sales); it is TRAINED on the complete sales months of the past (train_from_month to train_to_month: May 2024 to Oct 2026 = 30 months) and FORECASTS the 6 months after them.

Columns:
- `forecast_id` INT (primary key): Row key: TOTAL rows first (in month order), then the PRODUCT rows, then the CUSTOMER rows.
- `level` VARCHAR(10): 'TOTAL' = the whole company; 'PRODUCT' = one product (units and INR); 'CUSTOMER' = one customer (INR only, forecast_units NULL). Always filter on one level: never add TOTAL, PRODUCT and CUSTOMER rows together.
- `product_id` INT: -> dim_products.product_id on PRODUCT rows; NULL on TOTAL and CUSTOMER rows.
- `product_code` VARCHAR(30): SAP item code on PRODUCT rows, e.g. 'FG00123'; NULL otherwise.
- `product_description` VARCHAR(255): Product description on PRODUCT rows; NULL otherwise.
- `customer_id` INT: -> dim_customers.customer_id on CUSTOMER rows; NULL on TOTAL and PRODUCT rows.
- `customer_code` VARCHAR(20): SAP customer (BP) code on CUSTOMER rows, e.g. 'C0001'; NULL otherwise.
- `customer_name` VARCHAR(255): Customer name on CUSTOMER rows (like dim_customers.customer_name); NULL otherwise.
- `sales_month` VARCHAR(8): The forecast sales month, named like dim_calendar.sales_month, e.g. 'Nov 2026' (21-Oct-2026 .. 20-Nov-2026).
- `period_start` DATE: First day of that sales month (the 21st of the previous month).
- `period_end` DATE: Last day of that sales month (the 20th).
- `horizon_months` TINYINT: How far ahead of the DATA: 1 = the first sales month after the newest complete one, ... 6 = the sixth. Not 'from today': a question's months ahead count from today's sales month (period_end >= CURDATE()).
- `forecast_units` DECIMAL(15,1): Forecast units (like SUM(net_quantity)) on PRODUCT rows; on the TOTAL row all products' units together; NULL on CUSTOMER rows.
- `low_units` DECIMAL(15,1): Low end of the 80 % range of the units (PRODUCT and TOTAL rows). 80 % is the range's target; ml_forecast_coverage has how often it held past actuals.
- `high_units` DECIMAL(15,1): High end of the 80 % range of the units (PRODUCT and TOTAL rows).
- `low_units_95` DECIMAL(15,1): Low end of the wider 95 % range of the units (PRODUCT and TOTAL rows); NULL when the past data could not support a 95 % range.
- `high_units_95` DECIMAL(15,1): High end of the wider 95 % range of the units (PRODUCT and TOTAL rows); NULL when the past data could not support a 95 % range.
- `forecast_inr` DECIMAL(18,2): Forecast net sales in INR, before GST and freight (the model's best guess).
- `low_inr` DECIMAL(18,2): Low end of the 80 % range in INR. 80 % is the target the range low_inr .. high_inr is built for, not a guarantee: how often it held past actuals is in ml_forecast_coverage.
- `high_inr` DECIMAL(18,2): High end of the 80 % range in INR (target 80 %, calibrated on earlier backtest errors; see ml_forecast_coverage for how often it held).
- `low_inr_95` DECIMAL(18,2): Low end of the wider 95 % range in INR (target 95 %, not a guarantee; observed coverage in ml_forecast_coverage, interval_pct = 95). NULL when the past data could not support a 95 % range.
- `high_inr_95` DECIMAL(18,2): High end of the wider 95 % range in INR. NULL when the past data could not support a 95 % range.
- `model_name` VARCHAR(80): Model that made the forecast, e.g. 'Gradient boosting (multivariate, all products together)'.
- `mape_pct` DECIMAL(9,2): Backtest error in % when the model forecast the last 6 complete sales months from the months before: on TOTAL rows the MAPE of the company total, on PRODUCT / CUSTOMER rows the WAPE of all products / customers (SUM of the errors / SUM of the actuals). Lower is better.
- `train_from_month` VARCHAR(8): First sales month the model was trained on (the oldest COMPLETE sales month of the data), e.g. 'May 2024'. The same on every row.
- `train_to_month` VARCHAR(8): Last sales month the model was trained on (the newest COMPLETE sales month), e.g. 'Oct 2026'. The forecast starts with the month after it. The same on every row.
- `train_months` SMALLINT: How many complete sales months the model was trained on (train_from_month .. train_to_month), e.g. 30. The same on every row.
- `data_to` DATE: Newest invoice date the model saw. The forecast is 'as of' this date (the last complete sales month ends on or before it).
- `run_at` DATETIME: When ml/run_ml.py made this forecast.

## ml_forecast_coverage - how often the forecast's 80 % / 95 % ranges held the actual sales (rolling backtest)

Table `ml_forecast_coverage` (ML results: the track record of the forecast's RANGES, not a forecast). Primary key: `coverage_id`.
What one row is: one level ('TOTAL', 'PRODUCT' = all products together, 'CUSTOMER' = all customers together), one measure ('INR', 'UNITS'), one range (interval_pct 80 = low_* .. high_* of ml_sales_forecast, 95 = low_*_95 .. high_*_95) and the months ahead (horizon_months 1..6; 0 = all months ahead together): how many past actuals were inside the range (hits) of how many tested, and the observed coverage % - 70 rows. It comes from a rolling backtest: for each past origin month (Jun 2025 to Sep 2026 for the data to 31-Oct-2026) the same model was trained again on the months up to it only and forecast the 6 months after it; the first 6 origins only set the width of the ranges, the forecasts of the 10 later ones (forecast months Jan 2026 to Oct 2026) are the test - each with the width set from errors known before it was made, so no tested month helped to set the width it is judged with.
Use it for 'how reliable / trustworthy is the forecast range', 'how often did the range hold the actual', 'coverage of the forecast', 'how confident can we be in the forecast', 'is the 80 % (95 %) range right'. interval_pct is the TARGET of the range (what it is built for); coverage_pct is what was OBSERVED on past months - say it as 'in the backtest the range held the actual in <hits> of <tested>'. It is an estimate of how the ranges will do, never a guarantee, and never an 'exact confidence' of a future month; mape_pct and the width of a range are no confidence either. coverage_pct NULL (enough_data 'N'): too few values were tested - give hits and tested and say it is too few to give a percentage, never work one out. The TOTAL has one value per forecast month and month ahead (few: at most 10 per month ahead); PRODUCT / CUSTOMER rows count item-months (many, but of only 10 forecast months, and the items of one month go up and down together; most item-months are months in which the item sold nothing, which the range holds easily - so their coverage is above the target). Always filter level, measure and interval_pct; never add rows of different levels, measures or ranges together.

Columns:
- `coverage_id` INT (primary key): Row key: 1, 2, 3 ... (TOTAL rows first, then PRODUCT, then CUSTOMER).
- `level` VARCHAR(10): 'TOTAL' = the company total, 'PRODUCT' = all products together, 'CUSTOMER' = all customers together (like ml_sales_forecast.level; not one product or customer).
- `measure` VARCHAR(5): 'INR' = the INR range (low_inr .. high_inr), 'UNITS' = the units range (low_units .. high_units; TOTAL and PRODUCT only).
- `interval_pct` TINYINT: The TARGET of the range that was tested: 80 = low_* .. high_*, 95 = low_*_95 .. high_*_95. The target is what the range is built for, not what it achieved - that is coverage_pct.
- `horizon_months` TINYINT: Months ahead of the forecasts tested: 1 .. 6; 0 = all months ahead together.
- `hits` INT: How many tested actuals were inside the range.
- `tested` INT: How many values were tested: TOTAL = one per forecast month and month ahead (few); PRODUCT / CUSTOMER = item-months (one product or customer in one forecast month - many, but from few months, and items of one month move together).
- `tested_months` SMALLINT: How many different forecast months were tested.
- `coverage_pct` DECIMAL(5,1): OBSERVED coverage in the backtest = hits / tested x 100, ALREADY a percent. NULL when too few values were tested (enough_data 'N') - then say 'too few months to say', with hits and tested. Never a guaranteed or exact confidence: it says how often the range held PAST actuals.
- `enough_data` CHAR(1): 'Y' = at least 20 values of at least 6 different forecast months were tested, coverage_pct is given; 'N' = too few to give a percentage.
- `calibrated` CHAR(1): 'Y' = the width of the tested ranges was set from EARLIER backtest errors (each tested forecast used only errors known before it was made); 'N' = not enough history, the ranges are as the model gave them.
- `hits_before` INT: On 80 % rows: how many of the same tested actuals were inside the range BEFORE the calibration of 10-Dec (PRODUCT / CUSTOMER: the two quantile models as they are; TOTAL: the old width from one 6-month backtest). NULL on 95 % rows (there was no 95 % range before).
- `coverage_before_pct` DECIMAL(5,1): hits_before / tested x 100, ALREADY a percent; NULL on 95 % rows and when too few values were tested.
- `width_factor` DECIMAL(9,3): PRODUCT / CUSTOMER rows with horizon_months 1..6: the factor the calibration applies in the CURRENT forecast to the distance between the forecast and the 10 % / 90 % quantile (1 = unchanged, above 1 = wider). NULL on TOTAL rows and for horizon_months 0.
- `band_pct` DECIMAL(9,2): TOTAL rows with horizon_months 1..6: the range of the CURRENT forecast as +/- this % of the forecast. NULL on PRODUCT / CUSTOMER rows and for horizon_months 0.
- `tested_from_month` VARCHAR(8): First forecast sales month that was tested, e.g. 'Jan 2026' (named like dim_calendar.sales_month); NULL when nothing was tested.
- `tested_to_month` VARCHAR(8): Last forecast sales month that was tested, e.g. 'Oct 2026'; NULL when nothing was tested.
- `data_to` DATE: Newest invoice date the models saw.
- `run_at` DATETIME: When ml/run_ml.py made this check.

## ml_customer_risk - customers who might stop buying (churn risk score)

Table `ml_customer_risk` (ML results: an ESTIMATE). Primary key: `customer_id`.
What one row is: one customer with a real buying history (at least 6 invoices over 6 months, some sales in the last 15 months) and a 0-100 risk score of buying less or stopping, as of the newest invoice date (data_to). Not the same as 'customers who stopped buying' (no invoice in the last 3 months - fact_invoice_lines).
Use it for 'which customers might stop buying / are at risk / may churn / are we losing'. Highest risk first: ORDER BY risk_score DESC; give the reason.

Columns:
- `customer_id` INT (primary key): -> dim_customers.customer_id.
- `customer_code` VARCHAR(20): SAP customer code, e.g. 'C0001'.
- `customer_name` VARCHAR(255): Customer name (dim_customers.customer_name).
- `risk_score` DECIMAL(9,2): Risk score 0-100: 40 % sales drop and 40 % fewer sales orders against the customer's normal level, 20 % days since the last invoice against its usual gap; lowered for customers who normally order less than about once a month. Higher = more likely to be lost.
- `risk_level` VARCHAR(10): 'High' (score >= 50), 'Medium' (30-49) or 'Low' (< 30).
- `reason` VARCHAR(500): Why, in plain English, e.g. 'Sales fell 82% (last 3 months vs its normal 3 months); no invoice for 140 days (usually every 20 days)'.
- `last_invoice_date` DATE: Date of the customer's last invoice (on or before data_to).
- `days_since_last_invoice` INT: Days from the last invoice to data_to (the newest invoice date in ss_gold).
- `typical_gap_days` INT: The customer's usual number of days between two invoice dates (median).
- `sales_last_3m_inr` DECIMAL(18,2): Net sales of the last 3 months (the 91 days up to data_to), INR before GST.
- `sales_prev_3m_inr` DECIMAL(18,2): Net sales of the 3 months before those (days 92-182 before data_to), INR.
- `change_pct` DECIMAL(9,2): Change of the last 3 months against the previous 3 months in % (-50 = half). NULL when the previous 3 months had no sales.
- `normal_3m_inr` DECIMAL(18,2): The customer's normal 3-month sales the drop is measured against: the higher of the average 3 months of the 12 months before the last 3 months and the same 3 months a year ago, INR.
- `drop_pct` DECIMAL(9,2): How far the last 3 months are below that normal level, in % (100 = no sales at all, 0 = at or above normal).
- `orders_last_3m` INT: Sales orders (not cancelled; SO number + order date) of the last 3 months (91 days up to data_to).
- `orders_normal_3m` DECIMAL(9,2): The customer's normal number of sales orders per 3 months (the higher of the average of the 12 months before the last 3 months and the same 3 months a year ago).
- `invoices_last_12m` INT: Invoices (distinct invoice numbers) of the last 12 months.
- `invoices_total` INT: Invoices of the customer in all the data.
- `lifetime_sales_inr` DECIMAL(18,2): Net sales of the customer in all the data, INR before GST.
- `run_at` DATETIME: When ml/run_ml.py made this score.

## ml_customer_segments - customer groups by buying behaviour (segments)

Table `ml_customer_segments` (ML results: groups found by a clustering model). Primary key: `customer_id`.
What one row is: one customer with at least one invoice and the group (segment) it was put in by how recently, how often and how much it buys and how long it has bought: 'Big regular buyers', 'Regular buyers', 'Occasional buyers', 'New customers' or 'Lapsed'.
Use it for 'what customer groups / segments / kinds of customers do we have', 'which customers are in group X'. SAP's own customer_group ('Local Customer', 'Foreign Customer') is in dim_customers - use that only when the user says local / foreign / SAP customer group.

Columns:
- `customer_id` INT (primary key): -> dim_customers.customer_id.
- `customer_code` VARCHAR(20): SAP customer code, e.g. 'C0001'.
- `customer_name` VARCHAR(255): Customer name (dim_customers.customer_name).
- `segment_no` TINYINT: Group number 1-5 (1 = Big regular buyers, 2 = Regular buyers, 3 = Occasional buyers, 4 = New customers, 5 = Lapsed).
- `segment_name` VARCHAR(30): Group name: 'Big regular buyers', 'Regular buyers', 'Occasional buyers', 'New customers' or 'Lapsed'.
- `recency_days` INT: Days from the customer's last invoice to data_to (the newest invoice date).
- `invoices` INT: Invoices of the customer in all the data (distinct invoice numbers).
- `sales_inr` DECIMAL(18,2): Net sales of the customer in all the data, INR before GST.
- `tenure_days` INT: Days from the customer's first invoice to data_to.
- `first_invoice_date` DATE: Date of the customer's first invoice.
- `last_invoice_date` DATE: Date of the customer's last invoice.
- `run_at` DATETIME: When ml/run_ml.py made the groups.

## ml_cross_sell - cross-sell suggestions: what to suggest with a product (products bought together, market basket)

Table `ml_cross_sell` (ML results: market-basket analysis of the invoices). Primary key: `product_code` + `suggestion_rank`.
What one row is: one product bought (A: product_code) and one product to suggest with it (B: suggested_code), up to 5 per product ranked by rule_score (suggestion_rank 1 = best). Every invoice is one basket (credit / debit notes and the Unknown product left out); a rule is kept when the two were on at least 2 invoices together, confidence >= 2 % and lift >= 1.05; only suggestions that have stock or are on order (stock report of stock_report_date) are kept. The rules have a DIRECTION: A -> B is not the same row as B -> A (other confidence and rank). evidence 'strong' = on 5 or more invoices, 'weak' = only 2 - 4. The suggestions are purchase associations (bought on the same invoice), not proven technical compatibility.
Use it for 'what should we suggest / cross-sell / upsell with X', 'what else do customers buy with X', 'which products are bought together (most often)', 'market basket', 'product pairs', 'bundles'. With product X: WHERE product_code = 'X' (or product_description LIKE '%...%') ORDER BY suggestion_rank. Which products lead to X being suggested: WHERE suggested_code = 'X'. A product group: product_category LIKE '%coolant pump%'. Overall strongest pairs: ORDER BY pair_invoices DESC with evidence = 'strong', each pair once. support_pct and confidence_pct are ALREADY percents - never multiply them by 100. How good the suggestions are: ml_cross_sell_backtest.

Columns:
- `product_id` INT: -> dim_products.product_id of the product bought (A).
- `product_code` VARCHAR(30): SAP item code of the product bought (A), e.g. 'FG00006'.
- `product_description` VARCHAR(255): Description of the product bought (A).
- `product_category` VARCHAR(50): Client category of the product bought (dim_products.product_category).
- `suggestion_rank` TINYINT: 1 = the best suggestion for this product ... 5.
- `suggested_product_id` INT: -> dim_products.product_id of the suggested product (B).
- `suggested_code` VARCHAR(30): SAP item code of the suggested product (B).
- `suggested_description` VARCHAR(255): Description of the suggested product (B).
- `suggested_category` VARCHAR(50): Client category of the suggested product.
- `pair_invoices` INT: Invoices that had both products.
- `product_invoices` INT: Invoices that had the product bought (A).
- `support_pct` DECIMAL(9,4): pair_invoices / all invoices x 100. ALREADY a percent: 0.0104 = 0.01 % - never multiply it by 100.
- `confidence_pct` DECIMAL(9,2): pair_invoices / product_invoices x 100: of the invoices with the product, this % also had the suggestion. ALREADY a percent (28.57 = 28.57 %).
- `lift` DECIMAL(10,2): How many times more often the two are on one invoice than by chance (1 = chance). A plain ratio, not a percent.
- `rule_score` DECIMAL(12,4): confidence x ln(1 + pair_invoices) x ln(1 + lift): the ranking score.
- `evidence` VARCHAR(10): 'strong' = seen on 5 or more invoices; 'weak' = only 2 - 4 invoices (say so in an answer).
- `suggested_stock` DECIMAL(15,3): Stock of the suggested product in the newest stock report (stock_report_date).
- `suggested_incoming` DECIMAL(15,3): Quantity of the suggested product ordered from the supplier (dim_products.ordered_from_supplier_qty).
- `stock_report_date` DATE: Date of the stock report the stock comes from.
- `data_from` DATE: First invoice date used.
- `data_to` DATE: Last invoice date used.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_cross_sell_backtest - how accurate the cross-sell suggestions are (backtest against the best sellers)

Table `ml_cross_sell_backtest` (ML results: the backtest of the cross-sell rules). Primary key: `method`.
What one row is: one way of suggesting 5 products, checked on the invoices of the last 6 months (test_period, 01-May-2026 - 31-Oct-2026) after learning from the older invoices (train_period, 02-Apr-2024 - 30-Apr-2026): 'Cross-sell rules (top 5)' (used = 'Y', the method of ml_cross_sell) and 'Best sellers (top 5)' (used = 'N': always suggest the 5 best-selling products - the simple rule to beat). For every product of a test invoice with 2 or more products: were its 5 suggestions on that invoice?
Use it for 'how accurate / how good / how reliable are the cross-sell suggestions', 'what is the hit rate', 'is the cross-sell model better than suggesting best sellers'. Give both rows (the rules and the best sellers) with the periods. The _pct columns are ALREADY percents.

Columns:
- `method` VARCHAR(40) (primary key): 'Cross-sell rules (top 5)' (the model used) or 'Best sellers (top 5)' (the simple rule to beat).
- `cases` INT: Product-on-a-test-invoice cases checked (test invoices with 2 or more products, products that have suggestions).
- `hit_rate_pct` DECIMAL(6,2): Hit Rate@5 %: cases where at least one of the 5 suggestions was on the same invoice.
- `precision_pct` DECIMAL(6,2): Precision@5 %: of the 5 suggestions, the % that were on the invoice.
- `recall_pct` DECIMAL(6,2): Recall@5 %: of the other products on the invoice, the % that were suggested.
- `products_with_rules` INT: Products that had suggestions in the training period.
- `train_period` VARCHAR(40): Invoices the rules were learned on, e.g. '02-Apr-2024 - 30-Apr-2026'.
- `test_period` VARCHAR(40): Invoices the rules were checked on, e.g. '01-May-2026 - 31-Oct-2026'.
- `used` CHAR(1): 'Y' = the method used for ml_cross_sell; 'N' = the comparison.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_reorder_plan - raw-material reorder plan (which raw materials run out, what to reorder)

Table `ml_reorder_plan` (ML results: an ESTIMATE from the newest stock report and the ML forecast use of the next 3 months). Primary key: `material_code`.
What one row is: one raw material (item_group 'Raw material', codes RM...): its stock of the newest stock report (report_date) plus what is ordered from suppliers (stock_position), its forecast use (issues to production) of the next 3 calendar months, the days that stock lasts, the run-out date, the safety stock, reorder point and the recommended reorder quantity and value, and a risk_priority. Raw materials are never sold, so their use comes from the 'Production' issues of the stock ledger. Finished goods, consumables and capital items are NOT in it: the stock of any item now or on a past date is fact_stock_ledger.
Use it for 'which items / raw materials will run out of stock soon', 'what should we reorder (first)', 'reorder quantity / value', 'days of stock left / when will we run out of RM0021', 'safety stock / reorder point of a material'. Most urgent first: ORDER BY priority_rank, stock_cover_days. runout_date and order_by_date are counted from report_date, not today: a date before today is already past (the material would have run out / the order is late unless new stock arrived). Always say the report_date. Adding reorder_qty / reorder_value up over materials is right.

Columns:
- `material_id` INT: -> dim_products.product_id of the raw material.
- `material_code` VARCHAR(30) (primary key): SAP item code of the raw material, e.g. 'RM0021'.
- `material_description` VARCHAR(255): Item description, e.g. 'Cast iron housing blank 21'.
- `material_type` VARCHAR(100): The description without its number, e.g. 'Cast iron housing blank', 'Shaft FC200'.
- `risk_priority` VARCHAR(10): 'Critical' = no stock (stock_position 0 or less); 'High' = runs out before a new order can arrive (stock_cover_days <= lead_time_days); 'Medium' = at or below the reorder point - order now; 'Low' = runs out within lead time + 30 days - order at the next review; 'Adequate' = enough stock.
- `priority_rank` TINYINT: 1 Critical, 2 High, 3 Medium, 4 Low, 5 Adequate (ORDER BY priority_rank for the most urgent first).
- `report_date` DATE: Date of the stock report the stock comes from (the newest fact_stock_ledger.report_date).
- `current_stock` DECIMAL(15,3): Stock quantity on report_date (the 'Closing balance' cumulative_qty).
- `incoming_qty` DECIMAL(15,3): Ordered from the supplier, not yet received (dim_products.ordered_from_supplier_qty).
- `reserved_qty` DECIMAL(15,3): Ordered by customers (dim_products.ordered_by_customers_qty; 0 for raw materials).
- `stock_position` DECIMAL(15,3): current_stock + incoming_qty - reserved_qty.
- `lead_time_days` SMALLINT: Supplier lead time in days (dim_products.lead_time_days; when not set in SAP: the median of the raw materials).
- `lead_time_source` VARCHAR(10): 'SAP' = from the item master; 'median' = not set in SAP, the median lead time used.
- `minimum_inventory` DECIMAL(15,3): Minimum inventory level set in SAP (dim_products.minimum_inventory_qty).
- `forecast_qty_3m` DECIMAL(15,3): ML forecast use of the next 3 calendar months (forecast_months), summed.
- `avg_monthly_forecast` DECIMAL(15,3): forecast_qty_3m / 3.
- `avg_daily_demand` DECIMAL(15,4): avg_monthly_forecast / 30.44.
- `recent_monthly_std` DECIMAL(15,3): Standard deviation of the use in the last 6 complete months.
- `lead_time_demand` DECIMAL(15,3): ceil(avg_daily_demand x lead_time_days): the use while an order is on its way.
- `safety_stock` DECIMAL(15,3): ceil(1.65 x recent_monthly_std x sqrt(lead_time_days / 30.44)): extra stock for uneven use.
- `reorder_point` DECIMAL(15,3): max(minimum_inventory, lead_time_demand + safety_stock): order when stock_position falls to this.
- `order_up_to_level` DECIMAL(15,3): max(reorder_point, ceil(lead_time_demand + safety_stock + 30 days of demand)): the level an order fills up to.
- `reorder_qty` DECIMAL(15,3): Recommended order quantity = order_up_to_level - stock_position when stock_position <= reorder_point, else 0.
- `unit_cost` DECIMAL(15,2): Price per unit in INR (dim_products.amount).
- `reorder_value` DECIMAL(15,2): reorder_qty x unit_cost, INR: the estimated value of the recommended order.
- `stock_cover_days` DECIMAL(9,1): Days the stock_position lasts at avg_daily_demand. NULL when no use is forecast.
- `runout_date` DATE: report_date + stock_cover_days: the day the stock runs out at the forecast use (counted from report_date, not today). NULL when no use is forecast.
- `order_by_date` DATE: runout_date - lead_time_days: the last day to order so it arrives before the run-out. NULL when no use is forecast.
- `forecast_months` VARCHAR(60): The 3 months forecast, e.g. 'Nov 2026, Dec 2026, Jan 2027'.
- `model` VARCHAR(60): The model that made the forecast (the winner of the backtest).
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_material_forecast - raw-material use forecast for the next 3 calendar months

Table `ml_material_forecast` (ML results: a FORECAST of the use of raw materials, not actual use). Primary key: `material_code` + `forecast_month`.
What one row is: one raw material and one calendar month of the next 3 after the newest stock report (Nov 2026, Dec 2026, Jan 2027 for the report of 31-Oct-2026): the forecast use (quantity issued to production) with an 80 % range (low_qty to high_qty). Calendar months (1st to last day), not sales months. Made by the model chosen in ml_material_models.
Use it for 'how much raw material will we use next month / in the next 3 months', 'forecast use of RM0021 per month', 'raw-material demand by material type'. Adding forecast_qty up over materials and months is right; NEVER add low_qty / high_qty up over many materials (that is no range of the total). Order months by month_start or months_ahead, never by the month name (it sorts alphabetically). Finished-goods sales forecasts are ml_sales_forecast, never this table.

Columns:
- `material_id` INT: -> dim_products.product_id of the raw material.
- `material_code` VARCHAR(30): SAP item code, e.g. 'RM0021'.
- `material_description` VARCHAR(255): Item description.
- `material_type` VARCHAR(100): The description without its number, e.g. 'Cast iron housing blank'.
- `forecast_month` VARCHAR(10): Calendar month forecast, e.g. 'Nov 2026'.
- `month_start` DATE: First day of the month.
- `month_end` DATE: Last day of the month.
- `months_ahead` TINYINT: 1 = the month after the newest stock report, 2, 3.
- `forecast_qty` DECIMAL(15,3): Forecast use (quantity issued to production) in the month.
- `low_qty` DECIMAL(15,3): Low end of the 80 % range (10 % quantile). Never add low_qty up over many materials.
- `high_qty` DECIMAL(15,3): High end of the 80 % range (90 % quantile). Never add high_qty up over many materials.
- `model` VARCHAR(60): The model that made the forecast.
- `data_to` DATE: The newest stock report date the forecast is made from.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_material_models - the models compared for the raw-material use forecast (accuracy)

Table `ml_material_models` (ML results: the backtest of the raw-material use forecast). Primary key: `model`.
What one row is: one model (Gradient Boosting, Random Forest, Extra Trees, or the simple rule 'Average of the last 6 months') with its error when it forecast the last 3 complete months held back (test_months, e.g. 'Aug 2026 - Oct 2026') from the months before. The lowest WAPE wins (chosen = 'Y') and makes ml_material_forecast and ml_reorder_plan.
Use it for 'which model forecasts raw-material use', 'how accurate is the raw-material forecast / the reorder plan', 'model comparison'. wape_pct and total_error_pct are ALREADY percentages (10.49 = 10.49 %), never multiply them by 100.

Columns:
- `model` VARCHAR(60) (primary key): Model name, e.g. 'Random Forest', 'Average of the last 6 months'.
- `wape_pct` DECIMAL(9,2): WAPE % = sum of |actual - forecast| / sum of actual over every material and test month (lower is better).
- `mae` DECIMAL(15,3): Mean absolute error per material and month, in units.
- `total_error_pct` DECIMAL(9,2): (forecast - actual) / actual of the total use of the test months, % (+ = too high).
- `actual_units` DECIMAL(15,3): Actual use of the test months, all materials.
- `predicted_units` DECIMAL(15,3): Forecast use of the test months, all materials.
- `test_months` VARCHAR(40): The months held back, e.g. 'Aug 2026 - Oct 2026'.
- `chosen` CHAR(1): 'Y' = the model with the lowest WAPE, used for the forecast; 'N' = not chosen.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_demand_forecast - product demand forecast in UNITS per CALENDAR month for material planning (next 6 calendar months)

Table `ml_demand_forecast` (ML results: an estimate, not recorded facts). Primary key: `forecast_id`.
What one row is: one finished product in one future CALENDAR month (1st to last day): the forecast units (forecast_units), the range with an 80 % target (low_units .. high_units) and the wider one with a 95 % target (low_units_95 .. high_units_95), the product's class at the cutoff (volume_class) and the method that made the row. Every product that was ever invoiced has 6 rows (months_ahead 1..6 after train_cutoff); a product the item master marks inactive has 0. Units = invoiced quantity by invoice date (credit notes / returns are not taken off; lines without a product code are left out).
Use it for 'product demand forecast', 'expected demand of a product / a family in the next calendar months', 'how many units must we plan / build' and as the demand input of the material plan. It is NOT the sales forecast: `ml_sales_forecast` is in SALES months (21st to 20th) and also in INR - never join, add or compare the two month by month (a calendar month and a sales month of the same name cover different days). A family = SUM(forecast_units) JOIN dim_products on product_id (or GROUP BY product_family); never add low_units / high_units over many products or months. A range's 80 % / 95 % is its target, never a guarantee: the observed coverage is in `ml_demand_coverage`, the accuracy of the method in `ml_demand_models`. Joins: product_id -> dim_products.

Columns:
- `forecast_id` INT (primary key): Row key: 1, 2, 3 ... (products in product_id order, each with its 6 months).
- `product_id` INT: -> dim_products.product_id of the finished product.
- `product_code` VARCHAR(30): SAP item code, e.g. 'FG00123'.
- `product_description` VARCHAR(255): Product description.
- `product_family` VARCHAR(50): The product's family = dim_products.product_category, e.g. 'Coolant pumps'; NULL when the item master has none.
- `forecast_month` VARCHAR(10): The CALENDAR month forecast, e.g. 'Nov 2026' (01-Nov-2026 .. 30-Nov-2026). Not a sales month.
- `month_start` DATE: First day of that calendar month.
- `month_end` DATE: Last day of that calendar month.
- `months_ahead` TINYINT: 1 = the calendar month after train_cutoff, ... 6 = the sixth.
- `forecast_units` DECIMAL(15,1): Forecast units in the month (the expected value; not a whole number - add the products up before rounding). 0 for a product the item master marks inactive.
- `low_units` DECIMAL(15,1): Low end of the 80 % range (80 % is its target, see ml_demand_coverage). Never add low_units up over many products or months: the sum is far too low.
- `high_units` DECIMAL(15,1): High end of the 80 % range. Never add high_units up over many products or months: the sum is far too high.
- `low_units_95` DECIMAL(15,1): Low end of the wider 95 % range; NULL when the past data could not support a 95 % range.
- `high_units_95` DECIMAL(15,1): High end of the wider 95 % range; NULL when the past data could not support a 95 % range.
- `volume_class` VARCHAR(15): The product's class at train_cutoff: 'high-volume' (sold in at least 9 of the last 12 months), 'intermittent', 'new' (under 6 months since its first invoice), 'dormant' (nothing sold in the last 12 months).
- `method` VARCHAR(100): The method that made this row: the one chosen for the product's class in the backtest (ml_demand_models.chosen = 'Y'), or 'Inactive in the item master: no demand planned'.
- `is_fallback` CHAR(1): 'Y' = made by a fallback rule (the fallback rule for new / dormant products, or 0 for an inactive product), 'N' = made by a compared forecasting method chosen for the product's class.
- `model_version` VARCHAR(40): Version of the forecasting code and the month it was trained to, e.g. 'demand-1.0/2026-10'.
- `train_cutoff` DATE: Last day of data the model saw = the last day of the newest complete calendar month. Nothing dated after it was used.
- `data_to` DATE: Newest invoice date in ss_gold when the forecast was made.
- `run_at` DATETIME: When ml/run_ml.py made this forecast.

## ml_demand_models - the methods compared for the product demand forecast (rolling backtest: MAE, WAPE, bias)

Table `ml_demand_models` (ML results: the backtest of the product demand forecast). Primary key: `model_row_id`.
What one row is: one method (a simple rule such as 'Average of the last 6 months', a gradient boosting model, the fallback rule, or 'Selected system (the chosen method of each class)' = the forecast as it is really made) in one period ('SELECTION' = the target months the method was chosen on, 'FINAL_TEST' = the last 6 complete months, which took no part in the choice) and one segment (all products, months ahead, product family, volume class, or the company total per month) with its MAE, WAPE % and signed bias.
Use it for 'how accurate is the demand forecast', 'which method / model was chosen for the demand forecast', 'demand forecast error by family / by months ahead / for intermittent products', 'is the demand forecast biased'. For the honest accuracy read period = 'FINAL_TEST'; the forecast as used = method 'Selected system (the chosen method of each class)'; the method chosen per class = segment_type 'VOLUME_CLASS' AND chosen = 'Y'. wape_pct and bias_pct are ALREADY percentages (NULL when the actual units are 0). n_months = how many different months the values come from - the same month is forecast from several cutoffs, so say the number of months with a result. Point accuracy only: the ranges are in `ml_demand_coverage`.

Columns:
- `model_row_id` INT (primary key): Row key: 1, 2, 3 ...
- `method` VARCHAR(100): The method, e.g. 'Average of the last 6 months', 'Gradient boosting, one model per month ahead (direct)', or 'Selected system (the chosen method of each class)' = the forecast as it is really made.
- `method_kind` VARCHAR(10): 'baseline' = a simple rule, 'model' = gradient boosting (or its blend), 'fallback' = the fallback rule, 'system' = the selected system.
- `period` VARCHAR(12): 'SELECTION' = the target months the method was chosen on; 'FINAL_TEST' = the last 6 complete months, never used to choose a method or to set a range.
- `segment_type` VARCHAR(15): 'OVERALL', 'HORIZON' (months ahead), 'FAMILY' (product_category), 'VOLUME_CLASS' ('high-volume', 'intermittent', 'new', 'dormant') or 'TOTAL' (all products added up per month first: the error of the company's monthly total).
- `segment` VARCHAR(50): The segment: 'all products'; '1' .. '6'; the family name or '(no category)'; the class; 'company total per month'.
- `n_values` INT: How many values were compared: product-months (TOTAL rows: monthly totals, one per cutoff and month ahead).
- `n_months` SMALLINT: How many DIFFERENT target months those values come from. Forecasts of the same month made at several cutoffs overlap, so n_values looks more solid than it is: this is the number of independent months.
- `actual_units` DECIMAL(15,1): Sum of the actual units of those values.
- `forecast_units` DECIMAL(15,1): Sum of the forecast units of those values.
- `mae` DECIMAL(15,3): Mean absolute error in units per value. NULL when no value was compared.
- `wape_pct` DECIMAL(9,2): WAPE % = SUM(|actual - forecast|) / SUM(actual) x 100, ALREADY a percent (lower is better). NULL when the actual units are 0.
- `bias_units` DECIMAL(15,3): Signed bias in units per value = AVG(forecast - actual): above 0 = forecasts too high.
- `bias_pct` DECIMAL(9,2): Signed bias % = (SUM(forecast) - SUM(actual)) / SUM(actual) x 100, ALREADY a percent (+ = too high). NULL when the actual units are 0.
- `chosen` CHAR(1): 'Y' = the forecast uses this method for this segment (VOLUME_CLASS rows: the method chosen for the class; all other segments: the selected system), else 'N'.
- `period_from_month` VARCHAR(10): First target month of the period, e.g. 'May 2025'.
- `period_to_month` VARCHAR(10): Last target month of the period, e.g. 'Apr 2026'.
- `first_cutoff` DATE: The first cutoff (last day of data) of the forecasts compared in this period.
- `last_cutoff` DATE: The last cutoff of the forecasts compared in this period.
- `data_to` DATE: Newest invoice date in ss_gold when the backtest was made.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_demand_coverage - how often the product demand forecast's 80 % / 95 % ranges held the actual units (final test)

Table `ml_demand_coverage` (ML results: the track record of the demand forecast's RANGES, not a forecast). Primary key: `coverage_id`.
What one row is: one segment (all products, or one volume class), one range (interval_pct 80 = low_units .. high_units of ml_demand_forecast, 95 = low_units_95 .. high_units_95) and the months ahead (1..6; 0 = all together): how many tested actuals of the final test (the last 6 complete months) were inside the range - for all product-months (hits of tested, coverage_pct) and for only those that sold something (hits_sold of tested_sold, coverage_sold_pct).
Use it for 'how reliable is the demand forecast range', 'how often did the demand range hold the actual', 'coverage of the demand forecast'. interval_pct is the TARGET of the range, coverage_pct what was OBSERVED on past months - a track record, never a guaranteed or exact probability for a future month or one product. More than half of the product-months sell nothing and are inside any range that starts at 0, so always give coverage_sold_pct (months that sold) next to coverage_pct. coverage_pct NULL (enough_data 'N') = too few values tested: give hits of tested and say it is too few for a percentage. calibrated 'N' = the earlier errors left the range as the quantile models gave it. above_high = actuals over the high end (the side that matters for a shortage).

Columns:
- `coverage_id` INT (primary key): Row key: 1, 2, 3 ...
- `segment_type` VARCHAR(15): 'OVERALL' = all products, 'VOLUME_CLASS' = one class of products.
- `segment` VARCHAR(50): 'all products' or the class: 'high-volume', 'intermittent', 'new', 'dormant'.
- `interval_pct` TINYINT: The TARGET of the range tested: 80 = low_units .. high_units, 95 = low_units_95 .. high_units_95. Not what it achieved - that is coverage_pct.
- `months_ahead` TINYINT: Months ahead of the forecasts tested: 1 .. 6; 0 = all months ahead together.
- `hits` INT: How many tested actuals were inside the range.
- `tested` INT: How many product-months were tested (many, but from few months, and the products of one month move together).
- `tested_months` SMALLINT: How many different target months were tested.
- `coverage_pct` DECIMAL(5,1): OBSERVED coverage = hits / tested x 100, ALREADY a percent. NULL when too few values were tested (enough_data 'N'). Never a guarantee.
- `hits_sold` INT: Of the tested product-months that SOLD something (actual above 0): how many were inside the range.
- `tested_sold` INT: How many of the tested product-months sold something. The others (actual 0) are inside any range that starts at 0, so they lift coverage_pct without saying much.
- `coverage_sold_pct` DECIMAL(5,1): OBSERVED coverage of only the product-months that sold something = hits_sold / tested_sold x 100, ALREADY a percent; lower than coverage_pct, and the more useful number for a product that does sell. NULL when too few were tested.
- `below_low` INT: Tested actuals under the low end of the range.
- `above_high` INT: Tested actuals over the high end of the range (the side that matters for a shortage).
- `enough_data` CHAR(1): 'Y' = at least 20 values of at least 6 different months were tested, coverage_pct is given; 'N' = too few to give a percentage.
- `calibrated` CHAR(1): 'Y' = the tested ranges had a side made wider or narrower from the backtest errors of the months before the final test; 'N' = nothing tested, or the earlier errors left both sides as the quantile models gave them (both factors 1.000: the calibration did nothing).
- `avg_width_units` DECIMAL(15,2): Average width (high - low) of the tested ranges in units: how sharp the range is.
- `low_factor` DECIMAL(9,3): VOLUME_CLASS rows with months_ahead 1..6: the factor the CURRENT forecast applies to the distance from the forecast down to the low end of the base range (10 % quantile model), set from every error known at the newest month. 1 = unchanged. NULL otherwise.
- `high_factor` DECIMAL(9,3): The same for the distance from the forecast up to the high end (90 % quantile model): above 1 = made wider.
- `tested_from_month` VARCHAR(10): First target month tested, e.g. 'May 2026'; NULL when nothing was tested.
- `tested_to_month` VARCHAR(10): Last target month tested, e.g. 'Oct 2026'.
- `widths_from_errors_to` VARCHAR(10): The tested widths were set from the errors of target months up to this month (the last month of the selection period), e.g. 'Apr 2026'.
- `data_to` DATE: Newest invoice date in ss_gold when the check was made.
- `run_at` DATETIME: When ml/run_ml.py made this check.

## sim_machines - SIMULATED machines of the Predictive Maintenance demo

Table `sim_machines` (SIMULATED demo data, not real machines; made by `python manage.py run_ml`). Primary key: `machine_id`.
What one row is: one fictional machine: MC01 CNC Lathe L-01, MC02 CNC Lathe L-02 (CNC lathes), MC03 Machining Centre VMC-03, MC04 Machining Centre VMC-04 (vertical machining centres). Every answer about machines says the data is simulated (business rule 'Machine health').

Columns:
- `machine_id` VARCHAR(10) (primary key): Machine id, e.g. 'MC01'.
- `machine_name` VARCHAR(60): Display name, e.g. 'CNC Lathe L-01'.
- `machine_type` VARCHAR(40): 'CNC lathe' or 'Vertical machining centre'.
- `simulated` CHAR(1): 'Y' always.

## sim_production_runs - SIMULATED production runs: which machine made which product when

Table `sim_production_runs` (SIMULATED demo data). Primary key: `run_id`.
What one row is: one 8-hour run (06:00 or 14:00 start, local time) of one real finished good on one machine, dated on a day that product had a real 'Production' receipt in fact_stock_ledger. Products: FG01484, FG00542, FG00006 (product_code -> dim_products.product_code). Use it for 'what was machine MC02 producing', 'which machine made FG01484'.

Columns:
- `run_id` VARCHAR(10) (primary key): Run id, e.g. 'R0001' (in time order).
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `product_code` VARCHAR(30): SAP item code of the real product made, e.g. 'FG01484' (-> dim_products.product_code).
- `product_description` VARCHAR(255): Its description from dim_products.
- `run_start` DATETIME: Start of the run.
- `run_end` DATETIME: End of the run (run_start + 8 hours).
- `scenario` VARCHAR(20): What the simulation put in the run: 'normal', 'tool_wear', 'heat_dissipation', 'power' or 'overstrain' (about 40 % normal, 15 % each fault).
- `simulated` CHAR(1): 'Y' always.

## sim_machine_readings - SIMULATED machine readings every 10 minutes (temperatures, speed, torque, tool wear)

Table `sim_machine_readings` (SIMULATED demo data). Primary key: `reading_id`.
What one row is: one reading of a run (48 per run, every 10 minutes): the 5 measurements and the simulated condition. A tool wear failure = tool wear from about 200 min; a heat dissipation failure = process_temp_k - air_temp_k under 8.6 K at under 1,380 rpm; a power failure = power (W) = torque_nm * rotational_speed_rpm * 2 * PI() / 60 outside 3,500 - 9,000 W; an overstrain failure = tool_wear_min * torque_nm above 11,000 minNm (one limit for every product). The model's judgement of the same reading is ml_maintenance_scores (same reading_id).

Columns:
- `reading_id` INT (primary key): Reading number.
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `product_code` VARCHAR(30): SAP item code made in the run (-> dim_products.product_code).
- `reading_time` DATETIME: When the reading was taken, inside its run.
- `air_temp_k` DECIMAL(5,1): Air temperature, kelvin (about 296 - 304).
- `process_temp_k` DECIMAL(5,1): Process temperature, kelvin (about 305 - 314).
- `rotational_speed_rpm` INT: Spindle speed, rpm (power W = torque_nm * rotational_speed_rpm * 2 * PI() / 60).
- `torque_nm` DECIMAL(5,1): Torque, Nm (tool_wear_min * torque_nm = the overstrain measure, minNm).
- `tool_wear_min` INT: Minutes of cutting since the last tool change.
- `target` TINYINT: 1 = a simulated fault, 0 = normal.
- `failure_type` VARCHAR(30): 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure' or 'Overstrain Failure'.

## sim_machine_events - SIMULATED machine events: fault alarms, tool replacements, cooling services, drive services, feed reductions

Table `sim_machine_events` (SIMULATED demo data). Primary key: `event_id`.
What one row is: one event of a run with a fault: 'Fault flagged' (operator alarm, at the fault), then 'Tool replacement' (tool wear), 'Cooling service' (heat dissipation), 'Drive service' (power) or 'Feed reduction' (overstrain: tool replaced, feed rate cut) after the fault, with the readings back to normal. Normal runs have no events.

Columns:
- `event_id` INT (primary key): Event number (time order).
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `event_time` DATETIME: When it happened.
- `event_type` VARCHAR(30): 'Fault flagged', 'Tool replacement', 'Cooling service', 'Drive service' or 'Feed reduction'.
- `outcome` VARCHAR(255): What was seen or done.

## ml_maintenance_scores - predictive maintenance: the model's judgement of every machine reading

Table `ml_maintenance_scores` (ML results on SIMULATED readings). Primary key: `reading_id`.
What one row is: one reading of sim_machine_readings with the model's judgement (predicted_failure_type, fault_probability) next to the simulated actual condition. It judges the reading's condition at that time; it does NOT forecast breakdown dates. Use it for 'which machines showed signs of a problem / tool wear / overheating / power failures / overstrain', 'when was a fault flagged'. Join sim_production_runs on run_id for the product and sim_machines on machine_id for the name.

Columns:
- `reading_id` INT (primary key): -> sim_machine_readings.reading_id.
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `product_code` VARCHAR(30): SAP item code made in the run.
- `reading_time` DATETIME: When the reading was taken.
- `predicted_failure_type` VARCHAR(30): The model's judgement: 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure' or 'Overstrain Failure'.
- `fault_probability` DECIMAL(5,4): 1 - the model's probability of 'No Failure' (0.8123 = 81.23 %).
- `flagged` CHAR(1): 'Y' = the model sees a fault; 'N' = normal.
- `actual_failure_type` VARCHAR(30): The simulated actual condition.
- `in_test` CHAR(1): 'Y' = a held-out run the model never saw in training.
- `model` VARCHAR(40): 'Random Forest'.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_maintenance_models - how accurate the predictive maintenance model is

Table `ml_maintenance_models` (ML results on SIMULATED readings: the model's test). Primary key: `model`.
What one row is: the model (Random Forest on the 5 readings and 3 measures computed from the same reading: temperature gap, power, strain) and its result on whole runs held out from training: per fault type the readings caught / missed and recall %, the normal readings wrongly flagged (false_flag_pct) and accuracy. All _pct columns are ALREADY percentages.

Columns:
- `model` VARCHAR(40) (primary key): 'Random Forest'.
- `chosen` CHAR(1): 'Y' = used for ml_maintenance_scores.
- `features` VARCHAR(120): What it learns from: the 5 readings (air_temp_k, process_temp_k, rotational_speed_rpm, torque_nm, tool_wear_min) and, computed from that same reading only, temp_gap_k (process - air, K), power_w (torque x rpm x 2 pi / 60, W) and strain_minnm (tool wear x torque, minNm).
- `train_runs` INT: Runs it was trained on.
- `test_runs` INT: Whole runs held out to test it.
- `test_readings` INT: Readings of those runs.
- `accuracy_pct` DECIMAL(6,2): % of the held-out readings judged right.
- `normal_readings` INT: Held-out normal readings.
- `false_flags` INT: Normal readings flagged as a fault.
- `false_flag_pct` DECIMAL(6,2): false_flags / normal_readings, %.
- `tool_wear_readings`, `tool_wear_caught`, `tool_wear_missed` INT: Held-out tool wear failure readings, judged right, not judged right.
- `tool_wear_recall_pct` DECIMAL(6,2): tool_wear_caught / tool_wear_readings, %.
- `heat_dissipation_readings`, `heat_dissipation_caught`, `heat_dissipation_missed` INT: The same for heat dissipation failures.
- `heat_dissipation_recall_pct` DECIMAL(6,2): heat_dissipation_caught / heat_dissipation_readings, %.
- `power_readings`, `power_caught`, `power_missed` INT: The same for power failures.
- `power_recall_pct` DECIMAL(6,2): power_caught / power_readings, %.
- `overstrain_readings`, `overstrain_caught`, `overstrain_missed` INT: The same for overstrain failures.
- `overstrain_recall_pct` DECIMAL(6,2): overstrain_caught / overstrain_readings, %.
- `fault_recall_pct` DECIMAL(6,2): All fault readings judged right / all fault readings, %.
- `fault_runs`, `fault_runs_caught` INT: Held-out runs with a fault, and those with at least one fault reading judged right.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## sim_production_orders - SIMULATED production orders: finished pumps, subassemblies and machined parts (scrap, yield, rework, planned vs actual cost)

Table `sim_production_orders` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `order_no`.
What one row is: Simulated production orders (order view): one row per order. A finished-product order is anchored on one real 'SI' receipt line of fact_stock_ledger (same quantity and date); its subassembly and machined-component orders feed it (parent_order_no). Use it for 'scrap / yield / rework of the production orders', 'planned vs actual material or operation cost', 'which orders fed PO-TP-0001' (parent_order_no, top_order_no). Join sim_production_receipts on order_no for the finished lot; the real SI line is fact_stock_ledger.document_no = source_document_no AND doc_row = source_doc_row.

Columns:
- `order_no` VARCHAR(20) (primary key): Order number: 'PO-TP-0001' (finished product), 'PO-TP-0001-SA' (its pump head), 'PO-TP-0001-CS' / -RT / -SH / -CV (its machined casing, rotor set, shaft, cover plate).
- `order_level` VARCHAR(20): 'Finished product', 'Subassembly' or 'Machined component'.
- `item_code` VARCHAR(40): -> sim_items.item_code: the item made.
- `parent_order_no` VARCHAR(20): -> sim_production_orders.order_no of the order this one feeds; NULL for a finished-product order.
- `top_order_no` VARCHAR(20): The finished-product order of the tree (itself for a finished-product order).
- `bom_id` VARCHAR(60): -> sim_bom_headers.bom_id: the MBOM revision effective on order_date.
- `routing_id` VARCHAR(60): -> sim_routings.routing_id: the route revision effective on order_date.
- `planned_qty` INT: Quantity to make (finished product: the real SI quantity).
- `started_qty` INT: Units started at the first operation (machined part: the raw kit incl. machining scrap; replacements of scrapped units included).
- `good_qty` INT: Good units out of the last operation = quantity received.
- `scrap_qty` INT: Units scrapped over all operations (started = good + scrap).
- `rework_qty` INT: Units reworked (they passed afterwards and are in good_qty).
- `order_date` DATE: The date its BOM and route revisions are taken at: the date of the tree's finished-product order (its real SI posting date), the same for every order of the tree.
- `released_at` DATETIME: When the order was released (event time of the row).
- `planned_start` DATETIME: Planned start (backwards from the planned finish with planned times).
- `planned_finish` DATETIME: Planned finish (due).
- `actual_start` DATETIME: Setup start of the first operation.
- `actual_finish` DATETIME: Run end of the last operation.
- `status` VARCHAR(12): 'Closed' (received and settled) or 'Completed' (received in the last 30 days before the stock date or an NC still open).
- `source_document_no` VARCHAR(50): Finished-product order: the real fact_stock_ledger document_no of the SI line, e.g. 'SI 7'; NULL for other orders.
- `source_doc_row` INT: Finished-product order: the real doc_row of that SI line; NULL for other orders.
- `planned_material_cost_inr` DECIMAL(15,2): Good output x gross MBOM quantity x sim_items.std_cost_inr, over the order's BOM lines (material only).
- `actual_material_cost_inr` DECIMAL(15,2): Sum of the order's issues at their lot prices (material only; a made component at its order's material cost per unit).
- `planned_operation_cost_inr` DECIMAL(15,2): Sum over the route of (setup + run minutes per unit x good output) / 60 x hourly rate.
- `actual_operation_cost_inr` DECIMAL(15,2): Sum of the order's operation logs: (setup + run + downtime minutes) / 60 x hourly rate.
- `scrap_material_cost_inr` DECIMAL(15,2): Material in the scrapped units at actual lot prices.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_production_receipts - SIMULATED production receipts: one finished lot per production order

Table `sim_production_receipts` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `finished_lot_no`.
What one row is: Simulated production receipts: one row per order = one finished lot. For a finished-product order the quantity, date and document equal the real SI line of fact_stock_ledger. Use it to go from a finished lot (FL-TP-0001) to its order and back.

Columns:
- `finished_lot_no` VARCHAR(24) (primary key): Finished lot 'FL-' + the order number without 'PO-', e.g. 'FL-TP-0001', 'FL-TP-0001-SA'.
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `item_code` VARCHAR(40): -> sim_items.item_code received.
- `order_level` VARCHAR(20): 'Finished product', 'Subassembly' or 'Machined component'.
- `qty_received` INT: Units received = good output of the order's last operation.
- `received_at` DATETIME: When it was received (event time of the row); a finished product: on the real SI posting date.
- `receipt_doc_no` VARCHAR(50): Receipt document: the real SI document_no (finished product) or 'SIM-GR-00001' (internal receipt).
- `receipt_doc_row` INT: Row of the receipt document (the real doc_row for a finished product).
- `warehouse_code` VARCHAR(10): Store received into: the SI line's warehouse_code, or 'WIP' (made parts).
- `unit_material_cost_inr` DECIMAL(15,2): Actual material cost per unit received.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_operation_logs - SIMULATED operation logs: planned vs actual setup and run time, downtime, scrap and rework per operation

Table `sim_operation_logs` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `log_id`.
What one row is: Simulated operation logs (as built): one row per order and route operation with its times, quantities, scrap, rework, downtime and cost. Only CNC turning has a machine. Use it for 'planned vs actual operation time', 'slowest operations', 'scrap / rework per operation', 'downtime per work centre'. Planned minutes = planned_setup_min + planned_run_min; actual = actual_setup_min + actual_run_min + downtime_min.

Columns:
- `log_id` VARCHAR(12) (primary key): Log id 'OL-000001' (in time order).
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `routing_id` VARCHAR(60): -> sim_routing_operations.routing_id.
- `op_no` SMALLINT: -> sim_routing_operations.op_no.
- `work_centre_code` VARCHAR(12): -> sim_work_centres.work_centre_code where it ran.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id (CNC turning only); NULL for other operations.
- `operator_code` VARCHAR(10): Operator or inspector code (synthetic, e.g. 'OPR-03', 'QC-02').
- `setup_start` DATETIME: Setup start.
- `setup_end` DATETIME: Setup end.
- `run_start` DATETIME: Run start.
- `run_end` DATETIME: Run end: the operation is confirmed (event time of the row).
- `planned_setup_min` DECIMAL(8,2): Planned setup minutes (route).
- `actual_setup_min` DECIMAL(8,2): Actual setup minutes.
- `planned_run_min` DECIMAL(10,2): Planned run minutes for the units it started (input_qty x run_min_per_unit).
- `actual_run_min` DECIMAL(10,2): Actual run minutes (rework included, downtime not).
- `downtime_min` DECIMAL(8,2): Minutes stopped during the run.
- `downtime_reason` VARCHAR(60): Why it stopped; NULL without downtime.
- `input_qty` INT: Units that reached the operation.
- `good_qty` INT: Units passed on (input - scrap; reworked units included).
- `scrap_qty` INT: Units scrapped here.
- `rework_qty` INT: Units reworked here (then passed).
- `scrap_reason` VARCHAR(80): The most frequent scrap defect here, 'code - description'; NULL without scrap (all reasons: sim_nonconformances).
- `planned_cost_inr` DECIMAL(15,2): (planned setup + planned run minutes) / 60 x hourly rate.
- `actual_cost_inr` DECIMAL(15,2): (actual setup + actual run + downtime minutes) / 60 x hourly rate.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_material_issues - SIMULATED material issues: which material lot went into which production order (material variance)

Table `sim_material_issues` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `issue_id`.
What one row is: Simulated material issues (as built): one row per issue of one lot to one order and MBOM line. Per order and line: Normal + Replacement for scrap = units that reached the consuming operation x qty_per; Assembly loss and Rework replacement come on top. Material variance = issued - good output x gross_qty_per. Use it for material variance per order or component (sum qty per order_no, bom_line_no against sim_mbom_lines.gross_qty_per x sim_production_orders.good_qty) and to trace which lots went into an order.

Columns:
- `issue_id` VARCHAR(12) (primary key): Issue id 'MI-000001' (in time order).
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `bom_id` VARCHAR(60): -> sim_mbom_lines.bom_id: the order's MBOM revision.
- `bom_line_no` SMALLINT: -> sim_mbom_lines.line_no: the MBOM line the issue fulfils.
- `item_code` VARCHAR(40): -> sim_items.item_code issued (the line's component, or its substitute).
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no issued from (first in, first out).
- `qty` DECIMAL(15,4): Quantity issued, in the item's unit.
- `uom` VARCHAR(5): Unit of qty.
- `issued_at` DATETIME: When it was issued (event time of the row).
- `op_no` SMALLINT: The route operation that uses the material.
- `reason` VARCHAR(24): 'Normal' (the kit), 'Replacement for scrap' (parts for units that replace scrapped ones), 'Assembly loss' (lost or wasted in use) or 'Rework replacement' (a part replaced in rework, nc_no says which).
- `substitute_used` CHAR(1): 'Y' = the substitute of sim_mbom_substitutes was issued instead of the line's component.
- `nc_no` VARCHAR(12): -> sim_nonconformances.nc_no of a 'Rework replacement'; NULL otherwise.
- `std_unit_cost_inr` DECIMAL(15,2): sim_items.std_cost_inr of the item issued (planned price).
- `unit_cost_inr` DECIMAL(15,2): Actual price per unit = the lot's unit_price_inr.
- `cost_inr` DECIMAL(15,2): qty x unit_cost_inr.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_material_lots - SIMULATED material lots: supplier deliveries and lots made in the plant (traceability)

Table `sim_material_lots` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `lot_no`.
What one row is: Simulated material lots production issues from: one row per supplier delivery of a bought item, and one per lot made in the plant (a subassembly or machined-component order's receipt, lot_no = its finished_lot_no). Use it for 'where was lot LOT-RM0008-003 used' (join sim_material_issues on lot_no) and the supplier of a lot (supplier_id).

Columns:
- `lot_no` VARCHAR(40) (primary key): Lot number: supplier delivery 'LOT-<item_code>-<NNN>' (e.g. 'LOT-RM0008-003'); made lot 'FL-TP-0001-RT' (= sim_production_receipts.finished_lot_no).
- `item_code` VARCHAR(40): -> sim_items.item_code.
- `lot_kind` VARCHAR(20): 'Supplier delivery' or 'Production receipt'.
- `supplier_id` VARCHAR(8): -> sim_suppliers.supplier_id (fictional) of a supplier delivery; NULL for a made lot.
- `source_order_no` VARCHAR(20): -> sim_production_orders.order_no that made the lot; NULL for a supplier delivery.
- `received_at` DATETIME: When the lot was received (event time of the row).
- `received_qty` DECIMAL(15,4): Quantity received, in the item's unit.
- `unit_price_inr` DECIMAL(15,2): Actual price per unit, INR: supplier lot = its price; made lot = its order's actual material cost per good unit.
- `supplier_batch` VARCHAR(20): The supplier's batch / heat number (synthetic); NULL for a made lot.
- `certificate_doc` VARCHAR(60): Document number of its material certificate in the registry, 'MTC-<lot_no>' (raw stock and seals); NULL otherwise.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_inspection_results - SIMULATED inspection results: every measured value, pass or fail (first-pass acceptance)

Table `sim_inspection_results` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `result_id`.
What one row is: Simulated inspection results: one row per order, characteristic (plan), unit or sample and attempt. Every failure is on a non-conformance. First-pass acceptance = results with attempt = 1 and result = 'Pass' / results with attempt = 1. Join sim_inspection_plans on plan_id for the characteristic and limits.

Columns:
- `result_id` VARCHAR(12) (primary key): Result id 'IR-000001'.
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `plan_id` VARCHAR(80): -> sim_inspection_plans.plan_id: what was measured, with its limits.
- `op_no` SMALLINT: The operation that measured it.
- `sample_no` INT: Unit number in the order (every-unit tests) or sample number (1 - sample size).
- `attempt` TINYINT: 1 = first test; 2 = test again after rework.
- `measured_value` DECIMAL(14,4): The measured value, in the plan's unit.
- `result` VARCHAR(4): 'Pass' (inside the plan's limits) or 'Fail'.
- `measured_at` DATETIME: When it was measured (event time of the row).
- `nc_no` VARCHAR(12): -> sim_nonconformances.nc_no of a failure; NULL for a pass.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_nonconformances - SIMULATED non-conformances (NCs): defect codes, scrap / rework / use as is, open and closed

Table `sim_nonconformances` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `nc_no`.
What one row is: Simulated non-conformances: one row per order, operation, defect code and disposition, with the units affected. Use it for 'top scrap reasons', 'recurring defect codes', 'open NCs' (status = 'Open').

Columns:
- `nc_no` VARCHAR(12) (primary key): Non-conformance number 'NC-00001' (in time order).
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `op_no` SMALLINT: The route operation where it was found.
- `item_code` VARCHAR(40): -> sim_items.item_code of the order.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no of the material the defect points at (e.g. the raw lot of a casting defect, the seal lot of a seal leak); NULL when none.
- `defect_code` VARCHAR(8): Defect code, e.g. 'TRN-01', 'LKT-01', 'RUN-02'.
- `defect_description` VARCHAR(120): What the defect is.
- `qty_affected` INT: Units affected.
- `disposition` VARCHAR(12): 'Scrap', 'Rework' or 'Use as is' (accepted by concession).
- `detected_at` DATETIME: When it was found (event time of the row).
- `closed_at` DATETIME: When it was closed; NULL = still open.
- `status` VARCHAR(8): 'Open' or 'Closed'.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_routings - SIMULATED routes (routings): the route revision of each made item

Table `sim_routings` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `routing_id`.
What one row is: Simulated routes (as planned) of the production demo: one row per made item and route revision, keyed like a BOM (item + revision + effective dates). Operations in sim_routing_operations.

Columns:
- `routing_id` VARCHAR(60) (primary key): Route id 'RT-<item_code>-<revision>', e.g. 'RT-MC-TPRT-RM0008-A'.
- `item_code` VARCHAR(40): -> sim_items.item_code: the made item the route makes.
- `revision` VARCHAR(4): Route revision letter, 'A'.
- `effective_from` DATE: First day the revision is valid (event time of the row).
- `effective_to` DATE: Last day it is valid; NULL = still valid.
- `status` VARCHAR(12): 'Approved'.
- `description` VARCHAR(160): The route in words.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_routing_operations - SIMULATED route operations: operation sequence, work centre, planned setup and run minutes, planned scrap

Table `sim_routing_operations` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `routing_id`, `op_no`.
What one row is: Simulated route operations (as planned): one row per route and operation number with its work centre, planned setup and run time and planned scrap.

Columns:
- `routing_id` VARCHAR(60): -> sim_routings.routing_id.
- `op_no` SMALLINT: Operation number: 10, 20, 30, 40 (the order the operations run in).
- `work_centre_code` VARCHAR(12): -> sim_work_centres.work_centre_code: where it is planned.
- `alternate_work_centre_code` VARCHAR(12): -> sim_work_centres: another work centre that may do it (CNC turning: the other lathe); NULL = none.
- `description` VARCHAR(120): What the operation does, e.g. 'CNC turning', 'Leak test'.
- `setup_min` DECIMAL(8,2): Planned setup minutes, once per order.
- `run_min_per_unit` DECIMAL(8,3): Planned run minutes per unit.
- `planned_scrap_pct` DECIMAL(5,2): Planned scrap at this operation, % of the units it starts (machined parts: a share of the MBOM's machining scrap).
- `defect_codes` VARCHAR(255): The defect codes this operation books (scrap and rework), with their meaning.
- `effective_from` DATE: First day valid (the route revision's effective_from; event time of the row).
- `work_instruction_doc` VARCHAR(80): Document number of its work instruction in the document registry: 'WI-<routing_id without RT->-<op_no 3 digits>'.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_work_centres - SIMULATED work centres: CNC lathes, assembly benches, test rigs, inspection, with hourly rates

Table `sim_work_centres` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `work_centre_code`.
What one row is: Simulated work centres of the production demo: one row per work centre (machine, manual bench, test rig, inspection) with its hourly rate.

Columns:
- `work_centre_code` VARCHAR(12) (primary key): Work centre code, e.g. 'CNC-MC01', 'ASSY-PH', 'TEST-LEAK'.
- `work_centre_name` VARCHAR(80): What it is.
- `kind` VARCHAR(12): 'machine' (a CNC lathe of sim_machines), 'manual', 'test' or 'inspection'.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id for a machine work centre (MC01 / MC02); NULL otherwise.
- `hourly_rate_inr` DECIMAL(10,2): Cost of one hour of the work centre, INR (operation cost = minutes / 60 x this rate).
- `hours_per_day` DECIMAL(5,2): Hours available per working day (two shifts, Monday - Saturday).
- `rate_source` VARCHAR(160): Where the rate comes from: the Cost Estimator's demo rate or an assumption.
- `valid_from` DATE: First day the work centre and its rate are valid (event time of the row).
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_inspection_plans - SIMULATED inspection plans: the characteristics measured at each operation with their limits

Table `sim_inspection_plans` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `plan_id`.
What one row is: Simulated inspection plans: one row per item, operation and characteristic measured, with its limits and sampling.

Columns:
- `plan_id` VARCHAR(80) (primary key): Plan id 'IP-<item_code>-<op_no 3 digits>-<n>', e.g. 'IP-FG00849-020-1'.
- `item_code` VARCHAR(40): -> sim_items.item_code: the item inspected.
- `routing_id` VARCHAR(60): -> sim_routings.routing_id.
- `op_no` SMALLINT: -> sim_routing_operations.op_no: the operation that measures it.
- `characteristic` VARCHAR(80): What is measured, e.g. 'Rotor bore diameter', 'Leak rate at 10 bar', 'Flow at rated speed'.
- `unit` VARCHAR(12): Unit of the measured value: 'mm', 'ml/min', 'L/min', 'bar', 'mm/s'.
- `nominal` DECIMAL(14,4): Target value.
- `lower_limit` DECIMAL(14,4): Lowest value that passes.
- `upper_limit` DECIMAL(14,4): Highest value that passes.
- `sampling` VARCHAR(12): 'Every unit' (each unit tested) or 'Sample' (sample_size pieces per order).
- `sample_size` SMALLINT: Pieces measured per order when sampling = 'Sample'; NULL for 'Every unit'.
- `effective_from` DATE: First day the plan is valid (event time of the row).
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.
