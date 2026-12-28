# ss_gold data dictionary

Plain-English meaning of every table and column in the MySQL database `ss_gold` (read-only for the AI).
Column meanings are the MySQL column COMMENTs (the source of truth). Amounts are INR unless a column says otherwise.

## ss_gold overview - star schema (fact and dimension tables)

`ss_gold` is a star schema built from the SS Manufacturing files by loader/load_gold.py.
- Fact tables (the numbers): `fact_invoice_lines` (invoice and credit note lines - sales), `fact_sales_order_lines` (sales order lines - orders booked), `fact_stock_ledger` (stock balances and movements, one snapshot per Inventory Audit Report date).
- Dimension tables (the descriptions): `dim_calendar` (one row per day, financial year and sales month), `dim_customers`, `dim_products`, `dim_fx_rates` (INR to JPY rate windows), `dim_sales_people`, `dim_tax_codes` (GST codes on sales orders), `dim_stock_movement_types` (kinds of stock ledger row).
- `load_log`: load history, one row per table per load run (a full load; incremental batches are possible): rows read / inserted / updated / skipped, Unknown keys, cleaning fixes.
- ML results (estimates made by models on the data, rebuilt by `run_ml` after each load; no foreign keys): `ml_sales_forecast` (sales forecast of the next sales months), `ml_forecast_coverage` (how often that forecast's 80 % / 95 % ranges held the actual sales in the backtest), `ml_customer_risk` (customers who might stop buying), `ml_customer_segments` (customer groups by buying behaviour), `ml_cross_sell` (cross-sell: up to 5 products to suggest with each product, from products bought on the same invoice), `ml_cross_sell_backtest` (how accurate those suggestions are), `ml_reorder_plan` (raw-material reorder plan: which raw materials run out, what to reorder), `ml_material_forecast` (raw-material use forecast of the next 3 months), `ml_material_models` (the models compared for that forecast), `ml_demand_forecast` (product demand forecast in units per CALENDAR month for material planning - not the sales forecast, which is in sales months), `ml_demand_models` (the methods compared for it: MAE, WAPE, bias), `ml_demand_coverage` (how often its ranges held the actual units), `ml_run_log` (the ML runs).
- Machine health (Predictive Maintenance, SIMULATED demo data made by `run_ml`, not real machines): `sim_machines`, `sim_production_runs` (which machine made which real product when), `sim_machine_readings`, `sim_machine_events`; the model's results `ml_maintenance_scores` (each reading judged) and `ml_maintenance_models` (its accuracy); since 15-Dec the unusual readings of the Isolation Forest `ml_maintenance_anomaly_scores`, its alarms `ml_maintenance_alarms` and its alarm levels `ml_maintenance_alarm_levels`.
- Production records (SIMULATED demo data made by `python ml/production_demo.py`, not real production data; 18-Dec: for every sold product of the seven families - TP, CP, HM, GC, PP, CU, YP - before: the 77 trochoid pumps; a finished-product order's quantity and date come from a real 'SI' production receipt line of `fact_stock_ledger`, or, for a sold product without any SI receipt, from its real invoiced units of a calendar quarter (anchor_kind 'Simulated: invoiced quarter')): `sim_production_orders`, `sim_production_receipts` (finished lots), `sim_operation_logs`, `sim_material_issues`, `sim_material_lots`, `sim_inspection_results`, `sim_nonconformances`, `sim_routings`, `sim_routing_operations`, `sim_work_centres`, `sim_inspection_plans`; since 15-Dec also `sim_order_requirements` (the frozen BOM of each production order), `sim_serials` (one row per finished unit with its release status), `sim_as_built_lines` (which lot and motor serial went into each unit), `sim_deviations` (substitutes and concessions), `sim_instruments` and `sim_instrument_calibrations`.
- Engineering and purchasing records (SYNTHETIC demo data, not real data of any company): the BOM demo's `sim_items`, `sim_bom_headers` (BOM revisions with their approval), `sim_engineering_changes`, `sim_ebom_mbom_map` (made by `python ml/bom_demo.py`), and the supply paths behind every supplier lot (made by `python ml/supply_demo.py`): `sim_subcontractors`, `sim_supplier_parts`, `sim_purchase_orders`, `sim_purchase_order_lines`, `sim_goods_receipts`, `sim_incoming_inspections`, `sim_outside_process_orders`, `sim_vendor_stock_moves`, `sim_supplier_invoices`.
- Customer lifecycle records (SIMULATED demo data made by `python ml/lifecycle_demo.py`, not real data; 17-Dec): `sim_rfqs` (RFQs and quotes: one won line per real sales order line plus made-up lost / open / not-quoted enquiries), `sim_customer_payments` (one simulated payment per real invoice), `sim_warranty_terms`, `sim_service_tickets` and `sim_warranty_claims` (the delivered units with simulated serials; 18-Dec: every family, before: the trochoid pumps).
- Every fact key column is NOT NULL and has a real FOREIGN KEY to its dimension, so a plain JOIN never loses rows (Unknown keys point to the -1 row).
- Questions about sales / revenue / invoice value use `fact_invoice_lines`; about orders, order intake or open orders use `fact_sales_order_lines`; about stock or inventory value use `fact_stock_ledger`.
- The data changes with every load, so never assume a last date: check it with MIN / MAX on the date columns (business rule 'Data coverage'). As of 28-Dec-2026: sales orders 01-Apr-2024 to 31-Oct-2026; invoices 03-Apr-2024 to 31-Oct-2026; calendar 01-Apr-2024 to 31-Mar-2027.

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
- Service lines (no item code) always have product_id -1; an order or invoice dated outside every rate window has fx_rate_id -1 (no exchange rate). How many -1 keys there are changes with each load: count them with SUM(customer_id = -1) etc.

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
JPY value = INR value x dim_fx_rates.exchange_rate of the window holding the date: join fact_invoice_lines.fx_rate_id = dim_fx_rates.fx_rate_id (or fact_sales_order_lines.fx_rate_id). The first window starts on 01-Apr-2024 ('Apr 2024') and new months arrive with each load; the -1 row has exchange_rate NULL (no rate for that date).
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
- `skipped_rows` INT: Rows read but not written: already in the table with the same values, or exact duplicate lines inside the batch (see fixes). Also (22-Dec) the rows of the products of an excluded category - on a FULL run only those. For facts: source_rows = inserted_rows + updated_rows + skipped_rows.
- `table_rows_after` INT: Rows in the table after this run, not counting the -1 Unknown row.
- `unknown_key_rows` INT: Fact rows of this run where a key that should have matched fell back to -1 (details in fixes).
- `fixes` TEXT: Every cleaning fix with its count, '; ' separated. Rows are never dropped, except (22-Dec owner decision) the products of an excluded category and every line of them.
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
What one row is: one way of suggesting 5 products, checked on the invoices of the last 6 months (test_period, 01-May-2026 - 31-Oct-2026) after learning from the older invoices (train_period, 03-Apr-2024 - 30-Apr-2026): 'Cross-sell rules (top 5)' (used = 'Y', the method of ml_cross_sell) and 'Best sellers (top 5)' (used = 'N': always suggest the 5 best-selling products - the simple rule to beat). For every product of a test invoice with 2 or more products: were its 5 suggestions on that invoice?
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
What one row is: one fictional machine: MC01 CNC Lathe L-01, MC02 CNC Lathe L-02 (CNC lathes), MC03 Machining Centre VMC-03, MC04 Machining Centre VMC-04 (vertical machining centres). An answer about machines never calls the data simulated / demo (business rule 'Machine health'; 18-Dec owner rule).

Columns:
- `machine_id` VARCHAR(10) (primary key): Machine id, e.g. 'MC01'.
- `machine_name` VARCHAR(60): Display name, e.g. 'CNC Lathe L-01'.
- `machine_type` VARCHAR(40): 'CNC lathe' or 'Vertical machining centre'.
- `simulated` CHAR(1): 'Y' always.

## sim_production_runs - SIMULATED production runs: which machine made which product when

Table `sim_production_runs` (SIMULATED demo data). Primary key: `run_id`.
What one row is: one 8-hour run (06:00 or 14:00 start, local time; some of the 24-Dec runs 22:00) of one real finished good on one machine, dated (all but some of the 24-Dec runs) on a day that product had a real 'Production' receipt in fact_stock_ledger. Products: FG01116, FG01656, FG00006 (product_code -> dim_products.product_code). Use it for 'what was machine MC02 producing', 'which machine made FG01116'. Since 15-Dec 14 runs are added after the original runs (one per product and receipt day; on the same run days, another machine or shift): 10 'bearing' runs (a fault the model was never taught) and 4 more 'normal' runs; per scenario the earlier half is the review pool (a technician reviews its alarms, no model trains on it), the later half is held out. Since 24-Dec more runs follow (ids after those) so that each machine has 1 - 2 runs in every 14-day block from 01-Apr-2024 (from its own first run to the last complete block; a lathe busy with production orders all 14 days has none), with the machine's own kinds of scenarios; of these runs the OLDER machine of a type (the one whose first run is earlier: MC01 of the lathes, MC04 of the machining centres) has more fault runs than the newer one (MC02, MC03), slowly more over time - over all runs a little over half of the older machine's runs have a fault, about a third of the newer one's; no model trains on them.

Columns:
- `run_id` VARCHAR(10) (primary key): Run id, e.g. 'R0001' (the original runs in time order, then the 15-Dec runs, then the 24-Dec runs, each group in time order: the newest run is MAX(run_start), not MAX(run_id)).
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `product_code` VARCHAR(30): SAP item code of the real product made, e.g. 'FG01116' (-> dim_products.product_code).
- `product_description` VARCHAR(255): Its description from dim_products.
- `run_start` DATETIME: Start of the run.
- `run_end` DATETIME: End of the run (run_start + 8 hours).
- `scenario` VARCHAR(20): What the simulation put in the run: 'normal', 'tool_wear', 'heat_dissipation', 'power' or 'overstrain' (of the original runs about 40 % normal, 15 % each fault), or 'bearing' (15-Dec: a spindle bearing fault the model was never taught, then a bearing service; only among the runs added since 15-Dec).
- `simulated` CHAR(1): 'Y' always.

## sim_machine_readings - SIMULATED machine readings every 10 minutes (temperatures, speed, torque, tool wear)

Table `sim_machine_readings` (SIMULATED demo data). Primary key: `reading_id`.
What one row is: one reading of a run (48 per run, every 10 minutes): the 5 measurements and the simulated condition. A tool wear failure = tool wear from about 200 min; a heat dissipation failure = process_temp_k - air_temp_k under 8.6 K at under 1,380 rpm; a power failure = power (W) = torque_nm * rotational_speed_rpm * 2 * PI() / 60 outside 3,500 - 9,000 W; an overstrain failure = tool_wear_min * torque_nm above 11,000 minNm (one limit for every product); 15-Dec: a 'Bearing Fault' = a hot, labouring spindle (process_temp_k - air_temp_k 12.5 - 15 K, torque 3 - 6 Nm up) that breaks none of those 4 rules - the Random Forest is never taught it. The model's judgement of the same reading is ml_maintenance_scores, the Isolation Forest's is ml_maintenance_anomaly_scores (same reading_id).

Columns:
- `reading_id` INT (primary key): Reading number.
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `product_code` VARCHAR(30): SAP item code made in the run (-> dim_products.product_code).
- `reading_time` DATETIME: When the reading was taken, inside its run.
- `air_temp_k` DECIMAL(5,1): Air temperature, kelvin (about 296 - 304).
- `process_temp_k` DECIMAL(5,1): Process temperature, kelvin (about 305 - 314; up to about 317 in a bearing fault).
- `rotational_speed_rpm` INT: Spindle speed, rpm (power W = torque_nm * rotational_speed_rpm * 2 * PI() / 60).
- `torque_nm` DECIMAL(5,1): Torque, Nm (tool_wear_min * torque_nm = the overstrain measure, minNm).
- `tool_wear_min` INT: Minutes of cutting since the last tool change.
- `target` TINYINT: 1 = a simulated fault, 0 = normal.
- `failure_type` VARCHAR(30): 'No Failure', 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure', 'Overstrain Failure' or 'Bearing Fault' (15-Dec, the never-taught fault).

## sim_machine_events - SIMULATED machine events: fault alarms, tool replacements, cooling services, drive services, feed reductions, bearing services

Table `sim_machine_events` (SIMULATED demo data). Primary key: `event_id`.
What one row is: one event of a run with a fault: 'Fault flagged' (operator alarm, at the fault), then 'Tool replacement' (tool wear), 'Cooling service' (heat dissipation), 'Drive service' (power), 'Feed reduction' (overstrain: tool replaced, feed rate cut) or 'Bearing service' (bearing fault: bearing replaced, re-lubricated) after the fault, with the readings back to normal. Normal runs have no events.

Columns:
- `event_id` INT (primary key): Event number (in time order within the original, the 15-Dec and the 24-Dec runs; order by event_time).
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `event_time` DATETIME: When it happened.
- `event_type` VARCHAR(30): 'Fault flagged', 'Tool replacement', 'Cooling service', 'Drive service', 'Feed reduction' or 'Bearing service'.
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
- `actual_failure_type` VARCHAR(30): The simulated actual condition ('Bearing Fault' = never taught: the model can only call it 'No Failure' or another fault).
- `in_test` CHAR(1): 'Y' = a held-out run the model never saw in training; 'N' = a training run or a review-pool run of the added runs (not trained on either).
- `model` VARCHAR(40): 'Random Forest'.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_maintenance_models - how accurate the predictive maintenance model is

Table `ml_maintenance_models` (ML results on SIMULATED readings: the model's test). Primary key: `model`.
What one row is: the model (Random Forest on the 5 readings and 3 measures computed from the same reading: temperature gap, power, strain) and its result on whole runs held out from training: per fault type the readings caught / missed and recall %, the normal readings wrongly flagged (false_flag_pct) and accuracy. All _pct columns are ALREADY percentages. The 'Random Forest' row (chosen 'Y') is trained and tested on the 87 original runs only and does not change with reviews. 15-Dec: when technicians confirmed a cause on 8+ alarm readings, an extra row 'Random Forest + reviews' (chosen 'N'): the same model also trained on those readings, tested on ALL held-out runs (original and added; a held-out 'Bearing Fault' reading named with a learned cause counts as right).

Columns:
- `model` VARCHAR(40) (primary key): 'Random Forest' or 'Random Forest + reviews'.
- `chosen` CHAR(1): 'Y' = used for ml_maintenance_scores ('Random Forest'); 'N' = 'Random Forest + reviews'.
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
- `learned_causes` TEXT: Only 'Random Forest + reviews': the causes it learned from the technicians' reviews, comma list, e.g. 'Bearing wear'; NULL for 'Random Forest'.
- `unknown_named_pct` DECIMAL(6,2): Only 'Random Forest + reviews': % of the held-out 'Bearing Fault' readings it names with a learned cause; NULL for 'Random Forest'.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_maintenance_anomaly_scores - unusual machine readings (Isolation Forest): anomaly score, alarm, status and the input furthest from normal

Table `ml_maintenance_anomaly_scores` (ML results on SIMULATED readings, 15-Dec). Primary key: `reading_id`.
What one row is: one reading of sim_machine_readings judged by the Isolation Forest, which learned only the readings the maintenance log calls normal ('No Failure') of the Random Forest's training runs (plus readings technicians reviewed as false alarms). Use it for 'which readings were unusual', 'unknown problems', 'what was furthest from normal'. Combined status: a model names a fault -> 'Known fault'; no named fault but unusual -> 'Unknown problem'; else 'Normal'. Join sim_production_runs on run_id for the product, ml_maintenance_scores on reading_id for the Random Forest.

Columns:
- `reading_id` INT (primary key): -> sim_machine_readings.reading_id.
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `reading_time` DATETIME: When the reading was taken.
- `anomaly_score` DECIMAL(8,4): Isolation Forest anomaly score: higher = more unusual.
- `unusual` CHAR(1): 'Y' = anomaly_score above the threshold of the chosen alarm level (ml_maintenance_alarm_levels.chosen = 'Y'); 'N' = within normal.
- `alarm` CHAR(1): 'Y' = part of an alarm (3 or more unusual readings in a row, ml_maintenance_alarms); 'N' = not.
- `status` VARCHAR(20): 'Known fault', 'Unknown problem' or 'Normal'.
- `named_fault` VARCHAR(80): The fault the Random Forest names, or after reviews a cause the 'Random Forest + reviews' model learned (e.g. 'Bearing wear'), else 'No Failure'.
- `top_input` VARCHAR(30): The input furthest from normal: a model input column, e.g. 'temp_gap_k', 'torque_nm', 'power_w', 'strain_minnm'.
- `top_input_label` VARCHAR(40): top_input in plain words, e.g. 'Temperature gap', 'Torque'.
- `top_input_value` DECIMAL(12,2): The reading's value of top_input.
- `normal_value` DECIMAL(12,2): The median of top_input over the normal training readings.
- `deviation_pct` DECIMAL(8,1): (top_input_value - normal_value) / normal_value x 100, signed (ALREADY a percent).
- `in_test` CHAR(1): 'Y' = a held-out run; 'N' = a training run or a review-pool run.
- `model` VARCHAR(40): 'Isolation Forest'.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_maintenance_alarms - machine alarms: 3 or more unusual readings in a row, for technicians to review

Table `ml_maintenance_alarms` (ML results on SIMULATED readings, 15-Dec). Primary key: `alarm_id`.
What one row is: one alarm of the Isolation Forest at the chosen alarm level = 3 or more unusual readings in a row in one run. status 'Unknown problem' = unusual but no model names a fault: a technician reviews it in the app (confirmed with a cause, or a false alarm); the next `python manage.py run_ml` learns from the reviews. Use it for 'which alarms are open', 'unknown problems on MC02'.

Columns:
- `alarm_id` VARCHAR(40) (primary key): 'A-' + run id + '-' + first reading id, e.g. 'A-R0090-4321'.
- `run_id` VARCHAR(10): -> sim_production_runs.run_id.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id.
- `first_reading_id`, `last_reading_id` INT: -> sim_machine_readings.reading_id of the first and last reading of the alarm.
- `start_time`, `end_time` DATETIME: Times of the first and last reading.
- `readings` INT: Unusual readings in a row (3 or more).
- `top_input` VARCHAR(30): The input furthest from normal at the alarm's most unusual reading.
- `top_input_label` VARCHAR(40): top_input in plain words.
- `deviation_pct` DECIMAL(8,1): How far top_input was from normal at that reading, signed % (ALREADY a percent).
- `max_anomaly_score` DECIMAL(8,4): The highest anomaly score of the alarm's readings.
- `named_fault` VARCHAR(80): The fault named most often on its readings ('No Failure' = no model names one).
- `status` VARCHAR(20): 'Known fault' or 'Unknown problem'.
- `actual_failure_type` VARCHAR(30): The simulated actual condition seen most on its readings (a fault before 'No Failure'): the truth of the demo.
- `in_test` CHAR(1): 'Y' = a held-out run; 'N' = a training run or a review-pool run.
- `run_at` DATETIME: When ml/run_ml.py made this row.

## ml_maintenance_alarm_levels - alarm levels of the Isolation Forest and their test (unknown fault caught, false alarms)

Table `ml_maintenance_alarm_levels` (ML results on SIMULATED readings, 15-Dec). Primary key: `level`.
What one row is: one alarm level - its threshold (a percentile of the normal training readings' anomaly scores) and its result on the HELD-OUT runs only: readings flagged unusual for the 4 known faults (fault_*), the never-taught 'Bearing Fault' (unknown_*) and normal readings (normal_*, false alarms), and runs with an alarm. chosen 'Y' = the level used ('Balanced'). All _pct columns are ALREADY percentages.

Columns:
- `level` VARCHAR(20) (primary key): 'Very sensitive' (95th percentile), 'Sensitive' (97.5), 'Balanced' (99), 'Strict' (99.5) or 'Very strict' (99.9).
- `percentile` DECIMAL(5,2): The percentile used as threshold.
- `threshold` DECIMAL(8,4): Anomaly score above which a reading is unusual.
- `chosen` CHAR(1): 'Y' = the level used for ml_maintenance_anomaly_scores and ml_maintenance_alarms; 'N' = for comparison.
- `trained_on_readings` INT: Readings the Isolation Forest learned from (normal training readings + readings reviewed as false alarms).
- `repeat_needed` INT: Unusual readings in a row that make an alarm (3).
- `fault_readings`, `fault_readings_unusual` INT: Held-out readings with one of the 4 known faults, and those flagged unusual.
- `unknown_readings`, `unknown_readings_unusual` INT: Held-out 'Bearing Fault' readings, and those flagged unusual.
- `normal_readings`, `normal_readings_unusual` INT: Held-out 'No Failure' readings, and those flagged unusual (false alarms).
- `false_alarm_pct` DECIMAL(6,2): normal_readings_unusual / normal_readings, %.
- `unusual_caught_pct` DECIMAL(6,2): fault_readings_unusual / fault_readings, % (the 4 known faults only).
- `fault_runs`, `fault_runs_alarmed` INT: Held-out runs with a known fault, and those with an alarm on at least one fault reading.
- `unknown_runs`, `unknown_runs_alarmed` INT: Held-out 'bearing' runs, and those with an alarm on at least one fault reading.
- `normal_runs`, `normal_runs_alarmed` INT: Held-out 'normal' runs, and those with an alarm (a false alarm).
- `run_at` DATETIME: When ml/run_ml.py made this row.

## sim_production_orders - SIMULATED production orders: finished pumps, subassemblies and machined parts (scrap, yield, rework, planned vs actual cost)

Table `sim_production_orders` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `order_no`.
What one row is: Simulated production orders (order view): one row per order. A finished-product order is anchored on one real 'SI' receipt line of fact_stock_ledger (same quantity and date) or, for a sold product without any SI receipt (18-Dec), on its real invoiced units of one calendar quarter (anchor_kind 'Simulated: invoiced quarter', source_document_no NULL); its subassembly and machined-component orders feed it (parent_order_no). Use it for 'scrap / yield / rework of the production orders', 'planned vs actual material or operation cost', 'which orders fed PO-TP-0001' (parent_order_no, top_order_no). Join sim_production_receipts on order_no for the finished lot; the real SI line is fact_stock_ledger.document_no = source_document_no AND doc_row = source_doc_row.

Columns:
- `order_no` VARCHAR(20) (primary key): Order number 'PO-<family>-NNNN' (finished product, e.g. 'PO-TP-0001'; family TP, CP, HM, GC, PP, CU or YP), 'PO-TP-0001-SA' (its subassembly), 'PO-TP-0001-CS' / -RT / -SH / -CV / -HS (its machined casing, rotor set, shaft, cover plate, housing).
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
- `anchor_kind` VARCHAR(30): 18-Dec: what the tree's finished-product order is anchored on: 'Real SI receipt' (a real fact_stock_ledger SI line: quantity and date) or 'Simulated: invoiced quarter' (a sold product without any real SI receipt: the units it invoiced in a calendar quarter, received 1 - 8 days before the quarter's first invoice - no real receipt exists). The same for every order of the tree.
- `source_document_no` VARCHAR(50): Finished-product order: the real fact_stock_ledger document_no of the SI line, e.g. 'SI 7'; NULL for other orders and for a simulated anchor.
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
- `receipt_doc_no` VARCHAR(50): Receipt document: the real SI document_no (finished product anchored on a real SI line), 'SIM-FGR-<family>-NNNN' (18-Dec: a finished-product order with a simulated anchor - no real receipt document) or 'SIM-GR-00001' (internal receipt).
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
- `deviation_no` VARCHAR(10): -> sim_deviations.deviation_no: the approved deviation that allows a substitute (every issue with substitute_used 'Y'); NULL otherwise.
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
- `owner` VARCHAR(40): Who owns the stock of the lot: 'SS Manufacturing' (every lot).
- `location_code` VARCHAR(10): Where the lot is kept: 'RM-STORE' (supplier deliveries) or 'WIP' (made subassemblies and machined parts). Finished lots: sim_production_receipts.warehouse_code.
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
- `instrument_id` VARCHAR(10): -> sim_instruments.instrument_id it was measured with (of the plan's instrument_kind, at the operation's work centre, calibrated on the result date).
- `serial_no` VARCHAR(24): -> sim_serials.serial_no of the finished pump measured (finished-product orders: every unit at the run test, the sampled pumps at final inspection); NULL for other orders.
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
- `kind` VARCHAR(12): 'machine' (a CNC lathe of sim_machines), 'cnc' (18-Dec: a CNC lathe of a family's turning cell without Machine Health data), 'manual', 'test' or 'inspection'.
- `machine_id` VARCHAR(10): -> sim_machines.machine_id for a machine work centre (MC01 / MC02); NULL otherwise.
- `cell_code` VARCHAR(12): 18-Dec: the CNC turning cell of a lathe, 'CNC-<family>' (e.g. 'CNC-TP' = MC01, MC02, TP03, TP04): an order may turn on any lathe of its family's cell; NULL for other work centres.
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
- `limit_source` VARCHAR(80): Where the limits come from: 'Project assumption - not an approved specification' (every plan: the limits are not from a drawing, a specification or a standard).
- `approval_status` VARCHAR(12): 'Unverified' = nobody has approved the limits (every plan).
- `spec_doc` VARCHAR(80): Document number of the specification the limits should come from: 'SPEC-<item_code>-<op_no 3 digits>'.
- `test_procedure_doc` VARCHAR(80): Test operations (leak test, run test): document number of the test procedure, 'TPR-<item_code>-<op_no 3 digits>'; NULL for inspections.
- `instrument_kind` VARCHAR(30): Kind of instrument it is measured with, e.g. 'Bore gauge', 'Leak tester', 'Insulation tester' (-> sim_instruments.kind).
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_order_requirements - SIMULATED production-order BOM: the frozen requirement lines of every production order (required vs issued)

Table `sim_order_requirements` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `order_no`, `line_no`.
What one row is: SYNTHETIC production-order BOM (frozen requirements): one row per order and MBOM line of the order's BOM revision, copied when the order was released. A later BOM revision (also a proposed one) never changes these rows. Issued quantities are summed from sim_material_issues (bom_line_no), never stored here. Use it for 'the BOM of production order PO-TP-0015', 'required vs issued quantity per line', 'which lines allow a substitute'. Issued per line = SUM(sim_material_issues.qty) WHERE order_no = this order_no AND bom_line_no = line_no (a substitute issue counts as qty / sim_mbom_substitutes.ratio); variance = issued - required_qty. Join sim_production_orders on order_no.

Columns:
- `order_no` VARCHAR(20): -> sim_production_orders.order_no.
- `bom_id` VARCHAR(60): -> sim_bom_headers.bom_id: the order's MBOM revision (= sim_production_orders.bom_id).
- `line_no` SMALLINT: -> sim_mbom_lines.line_no (= sim_material_issues.bom_line_no).
- `component_item_code` VARCHAR(40): -> sim_items.item_code: the component of the line.
- `role` VARCHAR(40): The role of the component, e.g. 'Pump head', 'Motor', 'Raw stock of Casing'.
- `qty_per` DECIMAL(12,4): Quantity per unit made, without scrap (copied from the MBOM line).
- `scrap_pct` DECIMAL(5,2): Planned scrap of the line, % (copied).
- `gross_qty_per` DECIMAL(12,6): qty_per x (1 + scrap_pct / 100) (copied).
- `uom` VARCHAR(5): Unit of the quantities.
- `planned_qty` INT: The order's planned quantity.
- `required_qty` DECIMAL(15,4): planned_qty x gross_qty_per; the raw stock of a machined part is rounded UP to whole pieces (the raw kit the order starts).
- `op_no` SMALLINT: The route operation that uses the line (finished pump: carton and packing tape at packing, op 40; every other line at the first operation).
- `substitute_allowed` CHAR(1): 'Y' = sim_mbom_substitutes allows a substitute for the line (it needs an approved deviation when used).
- `substitute_item_code` VARCHAR(40): -> sim_items.item_code of the allowed substitute; NULL when none.
- `frozen_at` DATETIME: When the requirement was frozen = the order's released_at (event time of the row).
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_serials - SIMULATED pump serial numbers: one row per finished pump with its test results and release status (Released / Held / Scrapped)

Table `sim_serials` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `serial_no`.
What one row is: SYNTHETIC serial numbers of the finished units (18-Dec: every family - pumps, hydraulic motors, coolant units, spare parts): one row per unit started at final assembly (a scrapped pump keeps its serial), with its release decision. Released = every required check passed and no open NC of its order; Held = in stock (received) but not released. Use it for 'how many pumps were released, held or scrapped', 'the release status of SN-TP-0015-001', 'which pumps failed the run test or the insulation check', 'where is pump SN-...' (location_code). Join sim_as_built_lines on serial_no for what the pump is made of and sim_inspection_results on serial_no for its measured values. Status 'Released' means the recorded checks passed; whether its documents exist is checked in the document registry of the app, not in this table.

Columns:
- `serial_no` VARCHAR(24) (primary key): Serial number 'SN-' + the order number without 'PO-' + unit number, e.g. 'SN-TP-0001-001'.
- `order_no` VARCHAR(20): -> sim_production_orders.order_no (a finished-product order).
- `finished_lot_no` VARCHAR(24): -> sim_production_receipts.finished_lot_no of its order.
- `item_code` VARCHAR(40): -> sim_items.item_code: the pump.
- `unit_no` SMALLINT: Unit number in the order (= sim_inspection_results.sample_no at the run test).
- `status` VARCHAR(10): 'Released', 'Held' (received, not released) or 'Scrapped'.
- `assembled_at` DATETIME: When it was assembled at final assembly (op 10; event time of the row).
- `released_at` DATETIME: When it was released (after the receipt and after the order's last NC was closed); NULL when Held or Scrapped.
- `scrap_op_no` SMALLINT: The operation it was scrapped at; NULL when not scrapped.
- `nc_no` VARCHAR(12): -> sim_nonconformances.nc_no behind the status: the scrap NC of a Scrapped pump, the first open NC of its order for a Held one; NULL when Released.
- `run_test_result` VARCHAR(12): Its last run test result over the every-unit characteristics of its finished-product route except insulation (flow, pressure, vibration; a hydraulic motor: efficiency and leakage): 'Pass', 'Fail', 'Not reached' or 'Not required' (18-Dec: spare parts have no run test).
- `insulation_result` VARCHAR(12): Its last insulation check result (every motor-driven unit, at the run test): 'Pass', 'Fail', 'Not reached' or 'Not required' (18-Dec: hydraulic motors and spare parts have no insulation check).
- `final_inspection_result` VARCHAR(20): 'Pass', 'Pass by concession' (a sampled characteristic of final inspection - e.g. the coupling run-out - out of limits, accepted with a deviation), 'Fail' (scrapped at final inspection) or 'Not reached'.
- `leak_test_result` VARCHAR(12): The every-unit test of its subassembly LOT (lot level: subassemblies have no serial; the leak test of a pump head / pump end / pump module, 18-Dec the torque check of a hydraulic motor's rotating group): 'Pass' = every unit received in the lot passed its last test; else 'Fail'; 'Not required' for a spare part (no subassembly).
- `release_note` VARCHAR(255): Why it has its status, in words.
- `required_documents` TEXT: Documents a release needs, '; '-separated: DRG-<item>, the WI- documents of its route, the MTC- certificates of the lots in its as-built (down to the raw stock, lot level) and its test report TR-<serial_no>; NULL when Scrapped.
- `test_report_doc` VARCHAR(30): Document number of its test report 'TR-<serial_no>'; NULL when Scrapped.
- `location_code` VARCHAR(10): Where the pump is: the receipt's warehouse_code (Released and Held); NULL when Scrapped.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_as_built_lines - SIMULATED as-built BOM per pump serial: which lot (and which motor serial) went into each pump

Table `sim_as_built_lines` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `serial_no`, `line`.
What one row is: SYNTHETIC as-built BOM of every finished pump serial: one row per part (and lot) it consumed, allocated from its order's issues first in, first out. Per order, item and lot: as-built + assembly losses = issued. Use it for 'which pumps contain lot LOT-PP-MOT-0750-012', 'what is pump SN-TP-0015-001 made of', 'the motor serial of a pump'. A raw-material lot reaches the pumps through made lots: sim_material_issues.lot_no -> its order_no -> that order's finished lot (sim_production_receipts.finished_lot_no) -> issued again ... up to the subassembly lot, which is the lot_no of the 'Pump head' line here (18-Dec other families: 'Pump end', 'Pump module', 'Rotating group'; a spare part has no subassembly). Below the subassembly the trace is at lot level.

Columns:
- `serial_no` VARCHAR(24): -> sim_serials.serial_no.
- `line` SMALLINT: Line number inside the serial's as-built (1, 2 ...).
- `bom_line_no` SMALLINT: -> sim_order_requirements.line_no of its order: the requirement it fulfils.
- `role` VARCHAR(40): Role of the line, e.g. 'Pump head', 'Motor', 'Coupling'.
- `component_item_code` VARCHAR(40): -> sim_items.item_code consumed (the line's component or its substitute).
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no it came from (a pump head: the made lot of its subassembly order).
- `qty` DECIMAL(15,4): Quantity consumed by this pump from this lot, in the item's unit.
- `uom` VARCHAR(5): Unit of qty.
- `issue_id` VARCHAR(12): -> sim_material_issues.issue_id the quantity was taken from.
- `component_serial` VARCHAR(50): The motor's serial: '<lot_no>-<NNN>' (supplier lot + running number in the lot); NULL for other parts.
- `deviation_no` VARCHAR(10): -> sim_deviations.deviation_no: a substitute's deviation, or the concession on this pump's coupling run-out; NULL otherwise.
- `consumed_at` DATETIME: When the pump used it (its time at the consuming operation; event time of the row).
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_deviations - SIMULATED deviations: substitutes issued and concessions (use as is), with their approval

Table `sim_deviations` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `deviation_no`.
What one row is: SYNTHETIC deviations: one row per approved (or pending) departure from the plan - a substitute issued instead of the BOM component, or a concession to use a non-conforming item as it is ('Use as is' NC). Use it for 'which orders used a substitute', 'open or pending concessions', 'who approved deviation DEV-00012'. sim_material_issues.deviation_no and sim_as_built_lines.deviation_no point here.

Columns:
- `deviation_no` VARCHAR(10) (primary key): Deviation number 'DEV-00001' (in time order).
- `order_no` VARCHAR(20): -> sim_production_orders.order_no it is for.
- `kind` VARCHAR(12): 'Substitute' or 'Concession'.
- `item_code` VARCHAR(40): -> sim_items.item_code: the substitute issued, or the item accepted by concession (the order's item).
- `bom_line_no` SMALLINT: Substitute: the requirement line (-> sim_order_requirements.line_no); NULL for a concession.
- `lot_no` VARCHAR(40): Concession: the lot the NC points at; NULL for a substitute (it covers every lot of the substitute the order issues).
- `nc_no` VARCHAR(12): Concession: -> sim_nonconformances.nc_no ('Use as is'); NULL for a substitute.
- `reason` VARCHAR(255): Why, in words.
- `status` VARCHAR(10): 'Approved' or 'Pending' (a concession whose NC is still open).
- `requested_at` DATETIME: When it was requested (event time of the row).
- `approved_by` VARCHAR(60): Who approved it (a synthetic role, e.g. 'Quality manager (synthetic role)'); NULL when Pending.
- `approved_at` DATETIME: When it was approved (a substitute: before its first issue; a concession: when its NC was closed); NULL when Pending.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_instruments - SIMULATED measuring and test instruments of the inspection and test work centres, with their calibration status

Table `sim_instruments` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `instrument_id`.
What one row is: SYNTHETIC measuring and test instruments of the inspection and test work centres, with their calibration status. Calibration history: sim_instrument_calibrations. Use it for 'which instruments are overdue for calibration', 'which instrument measured result IR-000123' (join sim_inspection_results on instrument_id). Calibration history: sim_instrument_calibrations.

Columns:
- `instrument_id` VARCHAR(10) (primary key): Instrument id, e.g. 'GAU-01', 'MIC-02', 'LEAK-01', 'FLOW-01', 'MEG-01'.
- `instrument_name` VARCHAR(80): What it is.
- `kind` VARCHAR(30): Kind (= sim_inspection_plans.instrument_kind), e.g. 'Bore gauge', 'Insulation tester'.
- `work_centre_code` VARCHAR(12): -> sim_work_centres.work_centre_code where it is used.
- `in_service_from` DATE: First day in use (event time of the row).
- `last_calibrated_on` DATE: Date of its newest calibration.
- `calibration_due` DATE: Its newest calibration is valid until this date.
- `calibration_interval_days` SMALLINT: Days between calibrations (project assumption: 365).
- `status` VARCHAR(20): 'In use' (calibration valid on the stock date) or 'Calibration overdue'.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_instrument_calibrations - SIMULATED calibrations of the instruments: date, validity and calibration certificate

Table `sim_instrument_calibrations` (SIMULATED demo production records made by `python ml/production_demo.py`, not real production data - business rule 'Production records'). Primary key: `calibration_id`.
What one row is: SYNTHETIC calibrations of the instruments: one row per calibration and its validity. A result's instrument must have a calibration valid on the result date. Use it for 'when was MIC-01 calibrated', 'was the instrument calibrated on the result date' (calibrated_on <= the result date <= valid_until).

Columns:
- `calibration_id` VARCHAR(20) (primary key): Calibration id 'CAL-<instrument_id>-<NN>', e.g. 'CAL-GAU-01-03'.
- `instrument_id` VARCHAR(10): -> sim_instruments.instrument_id.
- `calibrated_on` DATE: Date of the calibration (event time of the row); valid from this day.
- `valid_until` DATE: Last day the calibration is valid (calibrated_on + the interval).
- `result` VARCHAR(10): 'Pass'.
- `certificate_doc` VARCHAR(30): Document number of its calibration certificate 'CC-<instrument_id>-<NN>'.
- `source` VARCHAR(160): Where the row comes from: the real fact_stock_ledger SI line it is anchored on, or the generator rule of ml/production_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated production record, not real data of any company), always.

## sim_bom_headers - SYNTHETIC bill-of-materials headers: BOM revisions with effective dates, approval and engineering change

Table `sim_bom_headers` (SYNTHETIC demo engineering data made by `python ml/bom_demo.py`, not real engineering data of any company - business rule 'Production records'). Primary key: `bom_id`.
What one row is: SYNTHETIC bill-of-materials headers: one row per parent item, BOM type and revision, with its effective dates. bom_type 'EBOM' = engineering BOM (as designed, lines in sim_ebom_lines), 'MBOM' = manufacturing BOM (what production uses, lines in sim_mbom_lines). Only an APPROVED revision is ever used; a 'Proposed' one waits for approval. Use it for 'which BOM revisions does FG00849 have', 'is revision C approved', 'which revision was in force on a date'. Only a revision with approval_status 'Approved' is ever used, on and after effective_from; a 'Proposed' revision is never used by production or the material plan. Lines: sim_mbom_lines (manufacturing) and sim_ebom_lines (engineering).

Columns:
- `bom_id` VARCHAR(60) (primary key): BOM id, e.g. 'MBOM-FG00849-A' (type - parent - revision).
- `bom_type` VARCHAR(4): 'EBOM' (engineering, as designed) or 'MBOM' (manufacturing). Never mix the two.
- `parent_item_code` VARCHAR(40): -> sim_items.item_code: the item this BOM makes.
- `revision` VARCHAR(4): Revision letter, 'A', 'B' ...
- `effective_from` DATE: First day the revision is valid (a proposed revision: the day it would start).
- `effective_to` DATE: Last day it is valid; NULL = still valid.
- `base_qty` DECIMAL(12,4): The parent quantity the line quantities are for (always 1).
- `status` VARCHAR(12): 'Released' (the newest approved revision), 'Superseded' (an older approved revision) or 'Proposed' (not approved: never used).
- `family_code` VARCHAR(4): -> sim_product_families.family_code the BOM was made from.
- `change_note` VARCHAR(255): What the revision changed ('First issue' for revision A).
- `approval_status` VARCHAR(10): 'Approved' = may be used on and after effective_from; 'Proposed' = waiting for approval, never used by the material plan or production whatever its dates (15-Dec).
- `approved_by` VARCHAR(60): The role that approved the revision, a synthetic role text: 'Design engineer (synthetic)' for an EBOM, 'Manufacturing engineer (synthetic)' for an MBOM. NULL while proposed.
- `approved_at` DATE: Day the revision was approved (on or before effective_from). NULL while proposed.
- `change_no` VARCHAR(12): -> sim_engineering_changes.change_no: the engineering change that released (or proposes) this revision, e.g. 'ECN-0001'.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (a project assumption, not real engineering data), always.

## sim_engineering_changes - SYNTHETIC engineering changes (ECN): which BOM revisions a change released or proposes, and its approval

Table `sim_engineering_changes` (SYNTHETIC demo engineering data made by `python ml/bom_demo.py`, not real engineering data of any company - business rule 'Production records'). Primary key: `change_no`.
What one row is: SYNTHETIC engineering changes (ECN) of the BOM demo: one row per change that released or proposes BOM revisions - what it changes, why, which BOMs, its approval and from when. sim_bom_headers.change_no points here. A 'Proposed' change is not approved and its revisions are never used. Use it for 'what changed in ECN-0002', 'which changes are waiting for approval' (approval_status 'Proposed'). sim_bom_headers.change_no points here.

Columns:
- `change_no` VARCHAR(12) (primary key): Change number, e.g. 'ECN-0001'.
- `title` VARCHAR(120): What the change does, in one line.
- `reason` VARCHAR(255): Why the change is made (an invented reason).
- `change_type` VARCHAR(30): 'Initial release' (first issue of BOMs), 'Quantity change' (a quantity per parent changes) or 'Part replacement' (a component is replaced by another item).
- `affected_bom_count` INT: Number of BOM revisions (sim_bom_headers rows) the change released or proposes.
- `affected_bom_ids` MEDIUMTEXT: The bom_id of every one of those revisions, comma separated, in bom_id order (the same rows as sim_bom_headers.change_no = this change).
- `approval_status` VARCHAR(10): 'Approved' or 'Proposed' (waiting for approval: its revisions are never used).
- `approved_by` VARCHAR(60): The role that approved the change, a synthetic role text ('Engineering manager (synthetic)'). NULL while proposed.
- `approved_at` DATE: Day the change was approved. NULL while proposed.
- `effective_from` DATE: First day its revisions are valid (a proposed change: the day they would start).
- `source` VARCHAR(30): 'Project assumption': the change is invented for the demonstration.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (a project assumption, not real engineering data), always.

## sim_ebom_mbom_map - SYNTHETIC map from the engineering BOM to the manufacturing BOM: same item, or needed only by manufacturing

Table `sim_ebom_mbom_map` (SYNTHETIC demo engineering data made by `python ml/bom_demo.py`, not real engineering data of any company - business rule 'Production records'). Primary key: `mbom_bom_id`, `mbom_line_no`.
What one row is: SYNTHETIC map from the engineering BOM to the manufacturing BOM: one row per manufacturing BOM line - the design BOM line it is the same item as ('Same item'), or none because production needs it and the design does not have it ('Manufacturing only': raw stock of a machined part, consumables, packaging). Every design BOM line is in exactly one row. Use it for 'which manufacturing BOM lines are not in the design' (relation 'Manufacturing only': raw stock, consumables, packaging) and to match an MBOM line to its EBOM line.

Columns:
- `mbom_bom_id` VARCHAR(60): -> sim_mbom_lines.bom_id (an MBOM).
- `mbom_line_no` SMALLINT: -> sim_mbom_lines.line_no.
- `ebom_bom_id` VARCHAR(60): -> sim_ebom_lines.bom_id: the EBOM of the same parent and revision; NULL for a 'Manufacturing only' line.
- `ebom_line_no` SMALLINT: -> sim_ebom_lines.line_no; NULL for a 'Manufacturing only' line.
- `parent_item_code` VARCHAR(40): -> sim_items.item_code: the parent of both lines.
- `revision` VARCHAR(4): Revision letter of both BOMs.
- `component_item_code` VARCHAR(40): -> sim_items.item_code: the component of both lines.
- `relation` VARCHAR(20): 'Same item' = the same component with the same quantity as the design line (production adds its scrap); 'Manufacturing only' = not in the design BOM.
- `note` VARCHAR(120): In plain words what the line is to the design, e.g. 'Raw stock the machined part is made from'.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (a project assumption, not real engineering data), always.

## sim_items - SYNTHETIC item master of the BOM demo: item type, make or buy, supply policy and standard cost

Table `sim_items` (SYNTHETIC demo engineering data made by `python ml/bom_demo.py`, not real engineering data of any company - business rule 'Production records'). Primary key: `item_code`.
What one row is: SYNTHETIC item master of the bill-of-materials demo: one row per item used in a BOM - the finished products, the existing raw materials / consumables they use (item_origin 'Existing item', -> dim_products) and the new subassemblies, machined components and purchased parts (item_origin 'Synthetic item'). Use it for the description, item type, make or buy, supply policy ('Buy', 'Buy + outside process', 'Buy, direct to subcontractor', 'Make', 'Assemble') and standard cost of any item code used in the sim_ tables.

Columns:
- `item_code` VARCHAR(40) (primary key): Item code: an existing code (e.g. 'FG00849', 'RM0001', 'CO00004') or a new one ('SA-TPH-123L' subassembly, 'MC-TPRT-RM0008' machined component, 'PP-MOT-0750' purchased part).
- `description` VARCHAR(255): Item description (an existing item: from dim_products).
- `item_type` VARCHAR(20): 'Finished product', 'Subassembly', 'Machined component', 'Raw stock', 'Purchased part' or 'Consumable' (the type is a project assumption, also for an existing item).
- `make_or_buy` VARCHAR(4): 'Make' = made in the plant (finished product, subassembly, machined component); 'Buy' = purchased.
- `supply_policy` VARCHAR(30): How the item is supplied (an assumption, 15-Dec): 'Assemble' (finished product, subassembly), 'Make' (machined component), 'Buy' (purchased part, consumable, most raw stock), 'Buy + outside process' (casing / housing blanks: bought, then stress relieved at a vendor before machining) or 'Buy, direct to subcontractor' (shaft bar: the supplier delivers it to a heat-treat subcontractor, who anneals it and delivers it to the plant).
- `uom` VARCHAR(5): Unit of measure of stock and BOM quantities: 'EA' (each: one stock unit) or 'SET'. An assumption for existing items (the item master has no unit).
- `item_origin` VARCHAR(15): 'Existing item' = a loaded item of dim_products; 'Synthetic item' = generated, exists only in the sim_ tables.
- `product_id` INT: -> dim_products.product_id of an existing item; NULL for a synthetic item.
- `family_code` VARCHAR(4): Product family of a finished product / subassembly / machined component: 'TP', 'CP', 'HM', 'PP' or 'CU' (-> sim_product_families); NULL for bought items (shared).
- `role` VARCHAR(40): The template role the item fills, e.g. 'Rotor set', 'Motor', 'Packing tape' (the raw stock of a machined component: 'Raw stock of <role>').
- `material` VARCHAR(100): Material type: of an existing item its description without the number ('Rotor FC200'); of a machined component the type of its raw stock.
- `size_class` VARCHAR(1): 'S', 'M' or 'L' when the item belongs to one size class, else NULL.
- `low_level_code` TINYINT: Deepest BOM level the item is used at: 0 = finished product, 1 = directly in it, 2, 3.
- `std_cost_inr` DECIMAL(15,2): Standard cost per unit, INR: a bought existing item = the item master price; a new bought item = an assumed price; a made item = the material cost of its manufacturing BOM (no labour, no overhead). NULL for a finished product.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (a project assumption, not real engineering data), always.

## sim_subcontractors - SYNTHETIC subcontractors (fictional heat treaters) that process SS Manufacturing's own material

Table `sim_subcontractors` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `vendor_id`.
What one row is: SYNTHETIC subcontractors (fictional heat treaters) that process SS Manufacturing's material: one row per vendor. Use it for 'which subcontractors do outside processing', their service and turnaround days.

Columns:
- `vendor_id` VARCHAR(8) (primary key): Subcontractor id, 'SUB01', 'SUB02' (also a location: material held there).
- `vendor_name` VARCHAR(80): Fictional name, e.g. 'Synthetic Heat Treater 01 - stress relief'.
- `service` VARCHAR(40): The service it does: 'Stress relieving' or 'Annealing'.
- `supply_policy` VARCHAR(40): The supply path it serves: 'Buy + outside process' or 'Buy, direct to subcontractor'.
- `osp_path` VARCHAR(20): Outside-processing path: 'Our material' (we send it) or 'Direct delivery' (the supplier delivers to it).
- `service_share_pct` DECIMAL(5,2): Service rate per good piece as % of the lot price (assumption).
- `turnaround_days_min` SMALLINT: Shortest turnaround, calendar days from dispatch to return.
- `turnaround_days_max` SMALLINT: Longest turnaround; expected return = dispatch + this.
- `valid_from` DATE: First day the vendor is approved (event time of the row).
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_supplier_parts - SYNTHETIC approved supplier parts: which supplier may supply which item, lead time and order quantities

Table `sim_supplier_parts` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `supplier_id`, `item_code`.
What one row is: SYNTHETIC approved supplier parts: one row per supplier and bought item that has supplier deliveries. Use it for 'which supplier supplies RM0008', 'approved supplier parts', 'lead time of a supplier part'.

Columns:
- `supplier_id` VARCHAR(8): -> sim_suppliers.supplier_id (fictional).
- `item_code` VARCHAR(40): -> sim_items.item_code: our item.
- `supplier_part_no` VARCHAR(20): The supplier's part number, '<supplier_id>-PN-<NNNN>', e.g. 'SUP01-PN-0003'.
- `item_description` VARCHAR(255): Our item description (sim_items.description).
- `supply_policy` VARCHAR(40): 'Buy', 'Buy + outside process' or 'Buy, direct to subcontractor'.
- `approval_status` VARCHAR(12): 'Approved'.
- `approved_at` DATE: Day the part was approved, 30 days before its first order (event time of the row).
- `lead_time_days` SMALLINT: Supplier lead time, days (sim_item_planning.lead_time_days).
- `min_order_qty` DECIMAL(15,4): Minimum order quantity (sim_item_planning).
- `order_multiple` DECIMAL(15,4): Order multiple (sim_item_planning).
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_purchase_orders - SYNTHETIC purchase orders (header): material orders to suppliers and outside-processing service orders

Table `sim_purchase_orders` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `po_no`.
What one row is: SYNTHETIC purchase orders (header): one row per order to a supplier (material) or a subcontractor (outside processing service). Lines in sim_purchase_order_lines. Use it for 'open purchase orders', 'purchase orders of a supplier'. Lines: sim_purchase_order_lines.

Columns:
- `po_no` VARCHAR(16) (primary key): Purchase order number 'PO-SUP-00001' (one series for material and service orders, in order-date order).
- `po_kind` VARCHAR(30): 'Material' or 'Outside processing service'.
- `vendor_id` VARCHAR(8): -> sim_suppliers.supplier_id (Material) or sim_subcontractors.vendor_id (service).
- `vendor_kind` VARCHAR(14): 'Supplier' or 'Subcontractor'.
- `order_date` DATE: Day the order was placed (event time of the row).
- `ship_to` VARCHAR(30): Where the goods go: 'SS Manufacturing stores', or the subcontractor id (e.g. 'SUB02') for a direct delivery.
- `line_count` SMALLINT: Number of lines.
- `total_amount_inr` DECIMAL(15,2): Sum of the lines' ordered amounts, INR before tax.
- `status` VARCHAR(8): 'Closed' (every line closed) or 'Open' (a service line still at the vendor).
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_purchase_order_lines - SYNTHETIC purchase order lines: what was ordered, received and invoiced, and the material lot it became

Table `sim_purchase_order_lines` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `po_no`, `line_no`.
What one row is: SYNTHETIC purchase order lines: one material line per supplier delivery (every supplier lot of sim_material_lots has exactly one) and one service line per outside-processing order. Use it for 'the purchase order of lot LOT-RM0008-003' (lot_no), 'ordered vs received vs invoiced'.

Columns:
- `po_no` VARCHAR(16): -> sim_purchase_orders.po_no.
- `line_no` SMALLINT: Line number 1, 2, ... within the order.
- `po_kind` VARCHAR(30): 'Material' or 'Outside processing service'.
- `vendor_id` VARCHAR(8): The order's supplier or subcontractor.
- `item_code` VARCHAR(40): -> sim_items.item_code: the item bought, or the item processed (service).
- `supply_policy` VARCHAR(40): Supply path of the item: 'Buy', 'Buy + outside process', 'Buy, direct to subcontractor'.
- `ordered_qty` DECIMAL(15,4): Quantity ordered (material: = the delivered quantity; service: = the pieces sent).
- `uom` VARCHAR(5): Unit (sim_items.uom).
- `unit_price_inr` DECIMAL(15,2): Price per unit (material) or service rate per piece (service), INR before tax.
- `line_amount_inr` DECIMAL(15,2): ordered_qty x unit_price_inr.
- `order_date` DATE: Order date (= the header's; event time of the row).
- `due_date` DATE: Due date: order date + lead time (material), dispatch + longest turnaround (service).
- `ship_to` VARCHAR(30): 'SS Manufacturing stores' or the subcontractor id (direct delivery).
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no: the lot this line ends in; NULL while the material is still at the vendor.
- `osp_no` VARCHAR(12): -> sim_outside_process_orders.osp_no of the material's outside processing; NULL for a 'Buy' line.
- `received_qty` DECIMAL(15,4): Material: quantity accepted at the receipt; service: good pieces returned (0 while open).
- `invoiced_qty` DECIMAL(15,4): Quantity billed on sim_supplier_invoices (0 while not billed).
- `line_status` VARCHAR(14): 'Closed', 'Closed short' (rejected or lost pieces not supplied again) or 'Open'.
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_goods_receipts - SYNTHETIC goods receipts (GRN): supplier deliveries and returns from subcontractors, accepted and rejected quantities

Table `sim_goods_receipts` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `grn_no`.
What one row is: SYNTHETIC goods receipts: one row per delivery - a supplier delivery to our stores, a supplier delivery received at a subcontractor, or the return of processed material from a subcontractor. The receipt with creates_lot = 'Y' is the one that made the lot in sim_material_lots (accepted_qty = the lot's received_qty). Use it for 'the goods receipt of a lot', 'rejected quantity at receipt', 'deliveries of a supplier'.

Columns:
- `grn_no` VARCHAR(12) (primary key): Goods receipt number 'GRN-00001' (in receipt-time order).
- `grn_kind` VARCHAR(40): 'Supplier delivery', 'Supplier delivery at subcontractor' or 'Return from outside processing'.
- `po_no` VARCHAR(16): -> sim_purchase_order_lines (po_no, line_no) received against.
- `po_line_no` SMALLINT: Line number of that PO line.
- `vendor_id` VARCHAR(8): Who delivered: the supplier, or the subcontractor (a return).
- `item_code` VARCHAR(40): -> sim_items.item_code.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no this material ends in; NULL while it is still at the vendor.
- `creates_lot` CHAR(1): 'Y' = this receipt is the lot of sim_material_lots (its accepted_qty = the lot's received_qty, same time).
- `osp_no` VARCHAR(12): -> sim_outside_process_orders.osp_no when the material is outside processed; NULL otherwise.
- `delivered_qty` DECIMAL(15,4): Quantity delivered (counted).
- `accepted_qty` DECIMAL(15,4): Quantity accepted after incoming inspection.
- `rejected_qty` DECIMAL(15,4): Quantity rejected (delivered = accepted + rejected); returned to the supplier.
- `received_at` DATETIME: When it was received (event time of the row).
- `received_at_location` VARCHAR(30): Where: 'SS Manufacturing stores' or the subcontractor id.
- `owner_after` VARCHAR(30): Owner of the accepted quantity after the receipt: 'SS Manufacturing'.
- `supplier_batch` VARCHAR(20): Supplier's batch / heat number (the lot's supplier_batch).
- `certificate_doc` VARCHAR(60): Material certificate document (the lot's certificate_doc); NULL if none.
- `vendor_delivery_note` VARCHAR(30): The vendor's delivery note number (synthetic).
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_incoming_inspections - SYNTHETIC incoming inspections (IQC) of the goods receipts: sample, result and rejections

Table `sim_incoming_inspections` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `inspection_no`.
What one row is: SYNTHETIC incoming inspections: one row per goods receipt (sample checked, result, rejected quantity and what happened to it). Use it for 'incoming inspection result of a lot or receipt', 'which deliveries had rejections and why'.

Columns:
- `inspection_no` VARCHAR(12) (primary key): Inspection number 'IQC-00001' (= the receipt's number).
- `grn_no` VARCHAR(12): -> sim_goods_receipts.grn_no.
- `item_code` VARCHAR(40): -> sim_items.item_code.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no (NULL while at the vendor).
- `inspected_at` DATETIME: When the inspection ended (event time of the row).
- `inspection_location` VARCHAR(30): 'SS Manufacturing stores' or the subcontractor id (receiving check there).
- `sample_size` INT: Pieces checked (lot-size table; never more than delivered).
- `checks` VARCHAR(160): What was checked.
- `result` VARCHAR(30): 'Accepted' or 'Accepted, part rejected'.
- `rejected_qty` DECIMAL(15,4): Pieces rejected (= the receipt's rejected_qty).
- `reason` VARCHAR(80): Why they were rejected; NULL when none.
- `disposition` VARCHAR(30): 'Returned to supplier' for a rejection; NULL when none.
- `return_doc` VARCHAR(12): Return-to-supplier document 'RTV-00001'; NULL when none.
- `returned_to_supplier_at` DATETIME: When the rejected pieces left for the supplier; NULL when none.
- `inspector_role` VARCHAR(80): 'Incoming quality inspector' or 'Subcontractor receiving check (for SS Manufacturing)'.
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_outside_process_orders - SYNTHETIC outside-processing orders: our material at a subcontractor (sent, returned, lost, still held)

Table `sim_outside_process_orders` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `osp_no`.
What one row is: SYNTHETIC outside-processing orders: SS Manufacturing's material processed at a subcontractor (stress relieving of castings, annealing of shaft bar). Per order sent = returned + loss + held. Open orders (held_qty > 0) are the vendor-held stock at the stock date; their material is not a lot in sim_material_lots yet. Use it for 'material at subcontractors now' (status 'At vendor', held_qty), 'turnaround of outside processing', 'which lot came back from heat treatment'.

Columns:
- `osp_no` VARCHAR(12) (primary key): Outside-processing order number 'OSP-00001' (in dispatch order).
- `osp_path` VARCHAR(20): 'Our material' (received at our stores, then dispatched) or 'Direct delivery' (the supplier delivered it to the vendor).
- `vendor_id` VARCHAR(8): -> sim_subcontractors.vendor_id.
- `item_code` VARCHAR(40): -> sim_items.item_code: the raw stock processed.
- `operation` VARCHAR(40): 'Stress relieving' or 'Annealing'.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no made by the return; NULL while open.
- `material_po_no` VARCHAR(16): -> the material PO line (po_no, material_po_line_no) the material was bought on.
- `material_po_line_no` SMALLINT: Its line number.
- `material_grn_no` VARCHAR(12): -> sim_goods_receipts.grn_no of the material receipt (at our stores or at the vendor).
- `service_po_no` VARCHAR(16): -> the service PO line (service_po_no, service_po_line_no).
- `service_po_line_no` SMALLINT: Its line number.
- `sent_qty` DECIMAL(15,4): Pieces sent to (or delivered at) the vendor.
- `returned_qty` DECIMAL(15,4): Good pieces returned (= the lot's received_qty when closed).
- `loss_qty` DECIMAL(15,4): Pieces lost at the vendor (0 - 1 %).
- `held_qty` DECIMAL(15,4): Pieces still at the vendor (sent = returned + loss + held).
- `loss_reason` VARCHAR(80): Why pieces were lost; NULL when none.
- `dispatch_doc` VARCHAR(12): Our delivery challan 'DC-00001' (for a direct delivery: the challan that books the supplier's delivery to the vendor).
- `return_doc` VARCHAR(12): The vendor's return challan 'RDC-00001'; NULL while open.
- `return_grn_no` VARCHAR(12): -> sim_goods_receipts.grn_no of the return; NULL while open.
- `dispatched_at` DATETIME: When the material reached the vendor's account (dispatch from our stores, or delivery at the vendor) - event time of the row.
- `expected_return_at` DATETIME: dispatched_at + the vendor's longest turnaround.
- `returned_at` DATETIME: When the processed material came back to our stores (= the lot's received_at); NULL while open.
- `status` VARCHAR(12): 'Returned' or 'At vendor' (open).
- `owner` VARCHAR(30): Owner of the material: 'SS Manufacturing' (always - the vendor only processes it).
- `current_location` VARCHAR(30): Where the material is now: the vendor id while held, 'SS Manufacturing stores' after the return.
- `material_unit_price_inr` DECIMAL(15,2): Material price per piece bought (material PO line).
- `service_rate_inr` DECIMAL(15,2): Service rate per good piece returned (service PO line).
- `cost_per_good_unit_inr` DECIMAL(15,2): (material invoice + service invoice) / returned; = the lot's unit_price_inr within rounding. NULL while open.
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_vendor_stock_moves - SYNTHETIC stock moves of bought material between suppliers, subcontractors and our stores (owner and location)

Table `sim_vendor_stock_moves` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `move_no`.
What one row is: SYNTHETIC stock movements of bought material outside and into our stores, with owner and location: deliveries, dispatches to and returns from subcontractors, losses at vendors and rejected pieces returned to suppliers. Vendor-held stock = moves into a vendor location - moves out of it. Use it for 'stock held at vendors' (moves into a vendor location minus moves out of it), 'who owned the material when'.

Columns:
- `move_no` VARCHAR(12) (primary key): Move number 'MV-000001' (in time order).
- `move_type` VARCHAR(40): 'Supplier delivery to us', 'Supplier delivery to subcontractor', 'Dispatch to vendor', 'Return from vendor', 'Loss at vendor', 'Rejected - returned to supplier'.
- `item_code` VARCHAR(40): -> sim_items.item_code.
- `qty` DECIMAL(15,4): Quantity moved (> 0).
- `uom` VARCHAR(5): Unit.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no the material belongs to; NULL while it is not a lot yet.
- `supplier_batch` VARCHAR(20): Supplier's batch / heat number.
- `from_location` VARCHAR(30): Supplier id, subcontractor id or 'SS Manufacturing stores'.
- `to_location` VARCHAR(30): Supplier id, subcontractor id, 'SS Manufacturing stores' or 'Scrapped at vendor'.
- `owner_before` VARCHAR(30): Owner before the move: the supplier id (before delivery) or 'SS Manufacturing'.
- `owner` VARCHAR(30): Owner after the move: 'SS Manufacturing', or the supplier id for rejected pieces returned.
- `moved_at` DATETIME: When (event time of the row).
- `document_no` VARCHAR(12): Document of the move: GRN-, DC-, RDC- or RTV- number.
- `grn_no` VARCHAR(12): -> sim_goods_receipts.grn_no of the delivery it belongs to.
- `osp_no` VARCHAR(12): -> sim_outside_process_orders.osp_no; NULL for a 'Buy' item.
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_supplier_invoices - SYNTHETIC supplier invoices with their three-way match (PO quantity, received, billed)

Table `sim_supplier_invoices` (SYNTHETIC demo purchasing records made by `python ml/supply_demo.py`, not real purchasing data of any company - business rule 'Production records'). Primary key: `invoice_no`.
What one row is: SYNTHETIC supplier invoices with their three-way match (PO quantity / received / billed): one material invoice per material PO line and one service invoice per returned outside-processing order. Use it for 'invoices of a supplier', 'invoices with a difference between PO, receipt and invoice' (match_status).

Columns:
- `invoice_no` VARCHAR(12) (primary key): Our invoice entry number 'SINV-00001' (in invoice-date order).
- `vendor_invoice_ref` VARCHAR(30): The vendor's own invoice number, '<vendor>/INV/<NNNNN>'.
- `invoice_kind` VARCHAR(10): 'Material' or 'Service'.
- `vendor_id` VARCHAR(8): Supplier or subcontractor id.
- `po_no` VARCHAR(16): -> sim_purchase_order_lines (po_no, po_line_no) billed.
- `po_line_no` SMALLINT: Its line number.
- `item_code` VARCHAR(40): -> sim_items.item_code.
- `lot_no` VARCHAR(40): -> sim_material_lots.lot_no; NULL while the material is at the vendor.
- `osp_no` VARCHAR(12): -> sim_outside_process_orders.osp_no; NULL for a 'Buy' item.
- `invoice_date` DATE: Invoice date (event time of the row).
- `po_qty` DECIMAL(15,4): Quantity on the PO line.
- `received_qty` DECIMAL(15,4): Material: delivered quantity; service: pieces sent minus pieces lost = good pieces returned.
- `accepted_qty` DECIMAL(15,4): Material: accepted at incoming inspection; service: good pieces returned.
- `billed_qty` DECIMAL(15,4): Quantity billed (= accepted_qty).
- `unit_price_inr` DECIMAL(15,2): Billed price per unit (= the PO price).
- `amount_inr` DECIMAL(15,2): billed_qty x unit_price_inr, INR before tax.
- `match_status` VARCHAR(30): 'Matched' (PO = received = billed) or 'Matched, difference explained'.
- `match_note` VARCHAR(255): The differences between PO, receipt and invoice, in words; NULL when none.
- `source` VARCHAR(160): Where the row comes from: the sim_material_lots lot it is built behind, or the generator rule of ml/supply_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated purchasing record, not real data of any company), always.

## sim_rfqs - SIMULATED RFQs (enquiries) and quotes: won, lost, open and not quoted, with the quoted price, estimated cost and margin

Table `sim_rfqs` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'Customer lifecycle'). Primary key: `rfq_no`, `rfq_line_no`.
What one row is: SYNTHETIC RFQs (enquiries) and quotes, one row per RFQ LINE: every REAL sales order line has exactly one 'Won' line (same customer, sales person, product, quantity and price before discount); made-up enquiries of the same customers that were 'Lost', 'Open' or got 'No quote' bring the win rate to about 35 - 40 %. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'win rate of a sales person / category / customer' (status 'Won' / decided lines, where decided = status <> 'Open'), 'why did we lose quotes' (lost_reason), 'quoted value', 'open RFQs', 'the RFQ behind sales order 1087'. A won line is the real SO line (sales_order_line_id -> fact_sales_order_lines); lost, open and 'No quote' lines are made up for the same customers and sales people.

Columns:
- `rfq_no` VARCHAR(16) (primary key): RFQ number 'RFQ-2526-000001' (financial year of the enquiry date + running number in enquiry date order). A won RFQ groups the lines of one real sales order; a lost one is a made-up enquiry.
- `rfq_line_no` SMALLINT (primary key): Line of the RFQ (1, 2 ...); a won RFQ in the order of the real SO lines.
- `customer_id` INT: -> dim_customers.customer_id (real key).
- `sales_person_id` INT: -> dim_sales_people.sales_person_id (real key): the sales person of the customer's real order.
- `product_id` INT: -> dim_products.product_id (real key).
- `product_code` VARCHAR(30): -> dim_products.product_code.
- `category` VARCHAR(50): The product's category as the Knowledge graph shows it: COALESCE(product_category, sap_segment, 'Not classified') of dim_products.
- `qty` DECIMAL(15,3): Quantity asked for (a won line: the real ordered quantity).
- `enquiry_date` DATE: When the customer asked - event time of the row (won: 3 - 30 days before the real order date).
- `quote_no` VARCHAR(16): Quote number 'QT-2526-000001' (the RFQ's number); NULL when status = 'No quote'.
- `quote_date` DATE: When we quoted (1 - 7 days after the enquiry); NULL when status = 'No quote'.
- `quoted_unit_price_inr` DECIMAL(15,2): Quoted price per unit, INR. Won: the REAL unit_price of the SO line (before its discount); lost / open: the product's reference price x 0.97 - 1.10 (1.06 - 1.20 when lost on price); NULL for 'No quote'.
- `estimated_unit_cost_inr` DECIMAL(15,2): Estimated cost per unit, INR (see cost_basis); NULL for 'No quote'.
- `cost_basis` VARCHAR(40): 'Simulated order cost' (a won line whose order has calibrated serial costs in sim_order_margins: their cost per serial unit) or 'Assumed margin by category' (the product's reference price x (1 - the category's assumed margin)); NULL for 'No quote'.
- `quoted_margin_pct` DECIMAL(9,2): (quoted_unit_price_inr - estimated_unit_cost_inr) / quoted_unit_price_inr x 100; NULL for 'No quote' or a zero price.
- `status` VARCHAR(10): 'Won' (became the real SO line), 'Lost', 'Open' (no decision yet; only enquiries of the last 60 days before the newest order date) or 'No quote' (we declined to quote).
- `lost_reason` VARCHAR(30): Why it was lost: 'Price', 'Lead time', 'Specification', 'No response' or 'Lost to competitor'; NULL unless status = 'Lost'.
- `decision_date` DATE: When it was decided (won: the real order date); NULL while 'Open'.
- `so_number` INT: Real sales order number of a won line (restarts every financial year: with the order date it names the order); NULL otherwise.
- `sales_order_line_id` INT: -> fact_sales_order_lines.sales_order_line_id of a won line (REAL line); NULL otherwise.
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.

## sim_customer_payments - SIMULATED customer payments per real invoice: due date from the real payment terms, paid date, days late, outstanding

Table `sim_customer_payments` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'Customer lifecycle'). Primary key: `invoice_number`.
What one row is: SYNTHETIC customer payments: one row per REAL invoice (document_type 'INVOICE'; credit and debit notes are left out), with the due date from the real payment terms of its sales order and a simulated payment. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'outstanding amount of a customer' (SUM(invoice_amount_inr - paid_amount_inr) WHERE status IN ('Outstanding', 'Part paid')), 'paid on time %', 'average days late', 'overdue invoices' (status IN ('Outstanding', 'Part paid') AND due_date < the as-of date). The payments are simulated: the real data has NO payments.

Columns:
- `invoice_number` VARCHAR(30) (primary key): -> fact_invoice_lines.invoice_number (REAL invoice).
- `customer_id` INT: -> dim_customers.customer_id (real key).
- `invoice_date` DATE: Real invoice date - event time of the row.
- `invoice_amount_inr` DECIMAL(15,2): REAL amount due: SUM(net_line_total_incl_gst) of the invoice's lines (net value incl. GST), net_taxable_value where that is missing.
- `payment_terms` VARCHAR(50): The REAL payment_terms text of the invoice's sales order, e.g. 'Net-45', '100% ADVANCE', 'Immediate Against Supply'; NULL when the order is not found.
- `terms_days` SMALLINT: Days to pay read from payment_terms: 'Net-N' = N, advance and immediate = 0, anything else or no terms = 30 (default).
- `due_date` DATE: invoice_date + terms_days.
- `paid_date` DATE: When it was paid in full (Part paid: when the part was paid); NULL = nothing paid yet. Never after the as-of date (the newest invoice date).
- `paid_amount_inr` DECIMAL(15,2): Amount received, INR (0 when Outstanding).
- `days_late` SMALLINT: Days paid after the due date (0 when on time); NULL unless paid in full.
- `status` VARCHAR(14): 'Paid on time', 'Paid late', 'Part paid' or 'Outstanding' (as of the newest invoice date). Outstanding INR = invoice_amount_inr - paid_amount_inr.
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.

## sim_warranty_terms - SIMULATED warranty terms per product family: warranty months and when the warranty starts

Table `sim_warranty_terms` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'Customer lifecycle'). Primary key: `family_code`.
What one row is: SYNTHETIC warranty terms: one row per product family of the BOM demo (sim_product_families). Assumed terms, not real contract terms. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'how long is the warranty of a trochoid pump'. Join sim_product_variants.family_code for a product's family. Assumed terms, not real contract terms.

Columns:
- `family_code` VARCHAR(4) (primary key): -> sim_product_families.family_code ('TP', 'CP', 'HM').
- `category` VARCHAR(50): The family's product category, e.g. 'Trochoid pumps'.
- `warranty_months` SMALLINT: Warranty period in months (assumed: trochoid, gear and vane pumps 18, spare parts 6, others 12).
- `starts_from` VARCHAR(20): When the warranty starts: 'Delivery date' (sim_shipments.delivered_at).
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.

## sim_service_tickets - SIMULATED service tickets of delivered pumps: category, severity, first response, site visit, closing and warranty status

Table `sim_service_tickets` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'Customer lifecycle'). Primary key: `ticket_no`.
What one row is: SYNTHETIC service tickets of delivered pumps (serials of sim_serial_allocations in a 'Delivered' sim_shipments row): about 4 - 6 % of the delivered pumps get a ticket, a few two. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'service tickets of a customer / pump / serial', 'open tickets', 'average first response hours', 'tickets in warranty'. Only the delivered units with simulated serials (18-Dec: every family; before: the 77 trochoid pumps) have tickets; join sim_shipments on shipment_no for the delivery.

Columns:
- `ticket_no` VARCHAR(10) (primary key): Ticket number 'TKT-00001' (opened_at order).
- `serial_no` VARCHAR(24): -> sim_serials.serial_no of the pump.
- `product_code` VARCHAR(30): The pump (product code).
- `customer_id` INT: -> dim_customers.customer_id (real key): the customer it was delivered to.
- `shipment_no` VARCHAR(12): -> sim_shipments.shipment_no that delivered the pump.
- `invoice_number` VARCHAR(30): Real invoice the pump was sold on.
- `opened_at` DATETIME: When the customer reported it - event time of the row (after delivery).
- `channel` VARCHAR(20): 'Phone', 'Email', 'Field visit request' or 'Portal'.
- `category` VARCHAR(30): 'Noise', 'Leak', 'Low flow', 'Motor trip', 'Overheating' (product faults), 'Installation query' or 'Spare parts request'.
- `severity` VARCHAR(8): 'Low', 'Medium' or 'High'.
- `first_response_hours` DECIMAL(6,1): Hours from opened_at to the first answer.
- `visit_required` CHAR(1): 'Y' = a service engineer visits the site, 'N' = solved remotely.
- `visit_date` DATE: Day of the visit; NULL without a visit or when the visit is still to come.
- `closed_at` DATETIME: When it was closed; NULL = still open on the as-of date.
- `resolution` VARCHAR(200): What was done, in words; NULL while open.
- `in_warranty` CHAR(1): 'Y' when opened within warranty_months of sim_warranty_terms (the pump's family) after the delivery date, else 'N'.
- `claim_no` VARCHAR(10): -> sim_warranty_claims.claim_no raised from this ticket; NULL when none.
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.

## sim_warranty_claims - SIMULATED warranty claims: failure mode, suspected item and lot of the pump, decision, repair action and cost

Table `sim_warranty_claims` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'Customer lifecycle'). Primary key: `claim_no`.
What one row is: SYNTHETIC warranty claims: raised from in-warranty service tickets that point at a product fault (about half of them), with the suspected item of the pump's as-built and the decision. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'warranty claims of a product / customer', 'accepted claims and their cost', 'which item fails most' (suspected_item_code), 'claims on lot LOT-...'. Join sim_service_tickets on ticket_no, sim_items on suspected_item_code, sim_returns_warranty on return_id.

Columns:
- `claim_no` VARCHAR(10) (primary key): Claim number 'CLM-00001' (claim date order).
- `ticket_no` VARCHAR(10): -> sim_service_tickets.ticket_no it was raised from.
- `serial_no` VARCHAR(24): -> sim_serials.serial_no.
- `product_code` VARCHAR(30): The pump (product code).
- `customer_id` INT: -> dim_customers.customer_id (real key).
- `claim_date` DATE: When the claim was raised (on or after the ticket's day) - event time.
- `failure_mode` VARCHAR(60): The failure, e.g. 'Shaft seal leak', 'Motor winding fault (trips)'.
- `suspected_item_code` VARCHAR(40): -> sim_items.item_code suspected: the unit's motor or coupling (sim_as_built_lines), a seal / bearing / rotor set built right into the unit (18-Dec: a hydraulic motor's seal, a spare part), or the seal, bearing or rotor set of its subassembly (the issues of the subassembly's subassembly order).
- `suspected_lot_no` VARCHAR(40): -> sim_material_lots.lot_no of that item when traceable: the as-built lot (motor, coupling), or the one lot of that item issued to the pump head's order; NULL when more than one lot was issued (not traceable to one).
- `decision` VARCHAR(14): 'Accepted', 'Rejected' or 'Under review' (claims of the last 30 days).
- `reject_reason` VARCHAR(80): Why it was rejected; NULL unless decision = 'Rejected'.
- `repair_action` VARCHAR(20): 'Repair on site', 'Replace part' or 'Replace unit'; NULL unless Accepted.
- `claim_cost_inr` DECIMAL(15,2): Cost of the accepted claim, INR (assumed part / labour prices; a replaced unit at the pump's calibrated cost of sim_cost_calibration); 0 when Rejected, NULL while Under review.
- `return_id` VARCHAR(12): -> sim_returns_warranty.return_id when the same serial came back on a real credit note; NULL otherwise.
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.
## sim_service_visits - SIMULATED after-sale site visits of every delivered unit: installation and commissioning, preventive maintenance, warranty inspection and complaint visits, done or scheduled

Table `sim_service_visits` (SIMULATED demo customer lifecycle records made by `python ml/lifecycle_demo.py`, not real data - business rule 'After-sale visits'). Primary key: `visit_no`.
What one row is: SYNTHETIC after-sale site visits (18-Dec): every unit of sim_serial_allocations whose shipment was delivered (sim_shipments.delivered_at) has at least one visit - installation and commissioning 1 - 10 days after the delivery, preventive maintenance every 6 months up to the data end plus the next one 'Scheduled', one warranty inspection shortly before an ended warranty, and one complaint visit per service ticket with a visit. Units in transit have none. Spare parts (family YP) get only the fitment check (an installation visit) and complaint visits. SYNTHETIC demonstration data made by ml/lifecycle_demo.py (simulated customer lifecycle records, not real data of any company); real rows are only referenced by their keys. Use it for 'service history of a serial / customer', 'next maintenance due', 'visits done this month', 'units not yet commissioned', 'maintenance results'. Every delivered unit has at least one row; a unit in transit has none (its shipment has no delivered_at). Done visits are dated up to the data end (the newest invoice date, 31-Oct-2026); 'Scheduled' rows are planned after it. Join sim_service_tickets on ticket_no (complaint visits), sim_shipments on shipment_no, sim_warranty_terms through the product's family.

Columns:
- `visit_no` VARCHAR(12) (primary key): Visit number 'SV-0000001' (serial_no order, then visit date order).
- `serial_no` VARCHAR(30): -> sim_serials.serial_no of the delivered unit.
- `product_code` VARCHAR(30): The unit's product (product code).
- `customer_id` INT: -> dim_customers.customer_id (real key): the customer it was delivered to.
- `shipment_no` VARCHAR(12): -> sim_shipments.shipment_no that delivered the unit.
- `invoice_number` VARCHAR(30): Real invoice the unit was sold on.
- `visit_type` VARCHAR(32): 'Installation and commissioning' (one per unit; for spare parts the fitment check), 'Preventive maintenance' (every 6 months after commissioning; not for spare parts), 'Warranty inspection' (7 - 21 days before a warranty end that lies before the data end) or 'Complaint visit' (the site visit of a service ticket, see ticket_no).
- `status` VARCHAR(10): 'Done' (visit_date on or before the data end, the newest invoice date) or 'Scheduled' (planned after the data end: the next maintenance, a commissioning or a ticket visit still to come).
- `visit_date` DATE: Day of the visit (planned day when 'Scheduled') - event time of the row; always after the delivery day.
- `engineer` VARCHAR(24): Made-up service engineer label, e.g. 'Service engineer 07' (no real person); mostly the customer's regular engineer.
- `result` VARCHAR(14): 'OK', 'Adjusted' or 'Part replaced' (routine visits about 85 / 12 / 3 %; a complaint visit follows its ticket and warranty claim); NULL when 'Scheduled'.
- `running_hours` DECIMAL(9,1): Estimated running hours of the unit at the visit: days since commissioning x an assumed duty of 4 - 16 hours a day per unit; 0 at commissioning; NULL when 'Scheduled'.
- `next_due_date` DATE: The next preventive maintenance due after this visit (commissioning + 6, 12 ... months); NULL for spare parts (no maintenance plan).
- `ticket_no` VARCHAR(10): -> sim_service_tickets.ticket_no of a 'Complaint visit' (its visit_date is the ticket's visit_date); NULL for the other visit types.
- `in_warranty` CHAR(1): 'Y' when visit_date is within warranty_months of sim_warranty_terms (the unit's family) after the delivery date, else 'N'.
- `source` VARCHAR(200): Where the row comes from: the real row it is built on (by key), or the generator rule of ml/lifecycle_demo.py that made it.
- `synthetic` CHAR(1): 'Y' = this row was generated for the demonstration (simulated record, not real data of any company), always.

