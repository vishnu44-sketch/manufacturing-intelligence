# Example questions with their correct SQL (ss_gold, MySQL 8)

Each example: the question, the correct read-only SELECT, why it is written that way, and the key result
it returned on 28-Dec-2026, on the reduced data (30,000 invoice lines, 03-Apr-2024 to 31-Oct-2026; read-only login).
A newer load changes the totals: reuse the SQL pattern, never copy an Expected
number into an answer - every number in an answer must come from the rows the query returns.

## Q: What were net sales in each sales month of FY 2026-27?

Also asked as: monthly sales for FY 2026-27; month-wise net sales this financial year (sales months, 21st to 20th).

```sql
SELECT c.sales_month,
       MIN(c.sales_period_start) AS period_start,
       MAX(c.sales_period_end) AS period_end,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.sales_year = '2627'
GROUP BY c.sales_period_no, c.sales_month
ORDER BY c.sales_period_no;
```

Why: net sales = SUM(net_taxable_value) (credit notes already negative); a FY split by sales month filters sales_year so each month (21st to 20th) is complete.
Expected: 8 rows - Apr 2026 158,956,832.50; May 2026 132,119,684.30; Jun 2026 152,936,606.40; Jul 2026 133,258,255.00; Aug 2026 128,483,036.00; Sep 2026 140,406,422.73; Oct 2026 157,457,649.75; Nov 2026 50,208,908.00 (Nov 2026: only 21-31 Oct, the data ends on 31-Oct-2026).

## Q: What was the sales value including freight in sales month Sep 2026?

Also asked as: sales incl. freight for Sep 2026; how much did we bill including freight and packing in that month.

```sql
SELECT MIN(c.sales_period_start) AS period_start,
       MAX(c.sales_period_end) AS period_end,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr,
       ROUND(SUM(COALESCE(il.freight_amount, 0)), 2) AS freight_inr,
       ROUND(SUM(il.net_taxable_value) + SUM(COALESCE(il.freight_amount, 0)), 2) AS sales_value_incl_freight_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.sales_month = 'Sep 2026';
```

Why: sales value incl. freight = net_taxable_value + freight_amount (freight is NULL on credit notes); sales month 'Sep 2026' = 21-Aug-2026 to 20-Sep-2026.
Expected: 21-Aug-2026 to 20-Sep-2026: net sales 140,406,422.73 + freight 104,000.00 = 140,510,422.73.

## Q: Who were the top 5 customers by invoice value in Aug 2026?

Also asked as: biggest customers in August 2026; top customers by sales for the month Aug 2026.

```sql
SELECT cu.customer_name,
       ROUND(SUM(il.net_taxable_value), 2) AS invoice_value_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE c.sales_month = 'Aug 2026'
GROUP BY cu.customer_id, cu.customer_name
ORDER BY invoice_value_inr DESC
LIMIT 5;
```

Why: a month name means the sales month (21-Jul-2026 to 20-Aug-2026); invoice value = SUM(net_taxable_value); customer name from dim_customers.
Expected: Crescent Tech Industries Limited 11,497,935.50; Everest Tooling Limited 4,599,476.50; Coral Hydraulics Pvt Ltd 3,722,866.50; Southern Machine Tools Limited 3,195,575.00; Sapphire CNC Systems Pvt Ltd 2,821,325.00.

## Q: What were the total net sales in each financial year?

Also asked as: yearly sales; FY-wise turnover after credit notes; annual revenue per financial year.

```sql
SELECT c.financial_year_label,
       MIN(il.invoice_date) AS data_from,
       MAX(il.invoice_date) AS data_to,
       ROUND(SUM(CASE WHEN il.document_type = 'INVOICE' THEN il.net_taxable_value ELSE 0 END), 2) AS invoiced_inr,
       ROUND(SUM(CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.net_taxable_value ELSE 0 END), 2) AS credit_notes_inr,
       ROUND(SUM(CASE WHEN il.document_type = 'DEBIT_NOTE' THEN il.net_taxable_value ELSE 0 END), 2) AS debit_notes_inr,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
GROUP BY c.financial_year, c.financial_year_label
ORDER BY c.financial_year;
```

Why: a FY total uses dim_calendar.financial_year (1-Apr to 31-Mar) of the invoice date; credit and debit notes count in the FY of the note date, so invoiced + credit notes (negative) + debit notes = net sales. data_from / data_to are the first and last invoice date of each FY in the data: the first FY starts with the data (invoices from 03-Apr-2024) and the current FY is not over, so the answer must say which dates each total covers.
Expected: FY 2024-25 net 1,257,742,482.63 (03-Apr-2024 to 31-Mar-2025; invoiced 1,258,522,807.00, credit notes -798,305.77, debit notes 17,981.40); FY 2025-26 net 1,486,559,357.50 (01-Apr-2025 to 31-Mar-2026; invoiced 1,488,615,944.00, credit notes -2,056,586.50, debit notes 0.00); FY 2026-27 net 991,142,015.18 (01-Apr-2026 to 31-Oct-2026; invoiced 992,750,822.00, credit notes -1,626,408.12, debit notes 17,601.30). FY 2026-27 is not over.

## Q: How many sales orders are open and what is their value?

Also asked as: order backlog; pending orders not yet invoiced; value of open orders.

```sql
SELECT COUNT(DISTINCT s.so_number, c.financial_year) AS open_orders,
       COUNT(*) AS open_order_lines,
       ROUND(SUM(s.total_amount), 2) AS open_value_before_gst_inr,
       ROUND(SUM(s.total_amount + s.tax_total), 2) AS open_value_incl_gst_inr,
       CURDATE() AS as_of_date
FROM fact_sales_order_lines s
JOIN dim_calendar c ON c.date_id = s.order_date_id
WHERE s.status = 'Open'
  AND s.order_date <= CURDATE();
```

Why: an order = so_number + financial year (SO numbers restart every FY); order value before GST = total_amount; only orders dated up to today (an order dated after today is not a real order yet) - the answer says "as of" today's date.
Expected: (28-Dec-2026) 165 open orders, 337 lines, 47,255,333.50 INR before GST (53,677,865.26 incl. GST).

## Q: Which customers have open sales orders, and for how much?

Also asked as: open orders by customer; customer-wise pending order value.

```sql
SELECT cu.customer_name,
       COUNT(DISTINCT s.so_number, c.financial_year) AS open_orders,
       ROUND(SUM(s.total_amount), 2) AS open_value_before_gst_inr,
       CURDATE() AS as_of_date
FROM fact_sales_order_lines s
JOIN dim_calendar c ON c.date_id = s.order_date_id
JOIN dim_customers cu ON cu.customer_id = s.customer_id
WHERE s.status = 'Open'
  AND s.order_date <= CURDATE()
GROUP BY cu.customer_id, cu.customer_name
ORDER BY open_value_before_gst_inr DESC;
```

Why: open = status 'Open', only orders dated up to today; orders counted by so_number + financial year; value before GST.
Expected: (28-Dec-2026) 111 customers; biggest Southern Machine Tools Limited 7 orders 3,687,206.50; Sakura Pump Japan Co., Ltd. 13 orders 3,231,948.50; Prithvi Motors Pvt. Ltd. 3 orders 3,096,640.00.

## Q: Which credit notes (sales returns and rate differences) were issued in FY 2026-27?

Also asked as: list of credit notes this year with customer and value; sales returns / rate differences.

```sql
SELECT il.note_number,
       il.note_date,
       cu.customer_name,
       il.original_invoice_number,
       ROUND(SUM(il.taxable_value), 2) AS credit_taxable_value_inr,
       ROUND(SUM(il.line_total_incl_gst), 2) AS credit_incl_gst_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE il.document_type = 'CREDIT_NOTE'
  AND c.financial_year = '2627'
GROUP BY il.note_number, il.note_date, cu.customer_name, il.original_invoice_number
ORDER BY il.note_date;
```

Why: credit notes are fact_invoice_lines rows with document_type 'CREDIT_NOTE'; their invoice_date is the note date; taxable_value is the positive printed amount (net_taxable_value is the negative one).
Expected: 24 credit note lines in FY 2026-27; the first SSMI/CN/2627/1 on 06-Apr-2026, Pioneer Valves LLC, 199,584.00 (invoice SSMI/E/2526/2327).

## Q: What were export, domestic and service sales in FY 2026-27?

Also asked as: export vs domestic sales; sales split by sale type.

```sql
SELECT il.sale_type,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.financial_year = '2627'
GROUP BY il.sale_type
ORDER BY net_sales_inr DESC;
```

Why: fact_invoice_lines.sale_type splits Domestic / Export / Service (credit notes keep the original invoice's sale_type).
Expected: Domestic 787,918,111.13; Export 202,293,904.05; Service 930,000.00.

## Q: How did each sales person perform in FY 2026-27?

Also asked as: sales person performance; sales by salesman; which sales person sold the most; sales employee ranking.

```sql
SELECT sp.sales_person_name,
       COUNT(DISTINCT CASE WHEN il.document_type = 'INVOICE' THEN il.invoice_number END) AS invoices,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_sales_people sp ON sp.sales_person_id = il.sales_person_id
WHERE c.financial_year = '2627'
GROUP BY sp.sales_person_id, sp.sales_person_name
ORDER BY net_sales_inr DESC;
```

Why: sales by person = net_taxable_value per fact_invoice_lines.sales_person_id; invoices counted only on INVOICE rows.
Expected: 31 rows (30 sales people + Unknown); top Divya Nair 464 invoices 137,261,929.00; Rahul Verma 374 invoices 118,106,172.73; Karthik Menon 384 invoices 109,117,652.50.

## Q: What were net sales by product category in FY 2026-27?

Also asked as: sales by product group; category-wise sales; which pump category sells most.

```sql
SELECT COALESCE(p.product_category, 'Not classified') AS category,
       ROUND(SUM(il.net_quantity), 3) AS net_quantity,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_products p ON p.product_id = il.product_id
WHERE c.financial_year = '2627'
GROUP BY COALESCE(p.product_category, 'Not classified')
ORDER BY net_sales_inr DESC;
```

Why: product_category is the client classification; NULL (not classified, incl. service lines with product_id -1) is shown as 'Not classified', never dropped.
Expected: 6 categories: Not classified 321,128,489.95 (7,893 units); Procon Pumps 168,386,896.00 (3,009 units); Trochoid pumps 144,266,632.98 (3,080 units); Coolant pumps 123,741,114.25 (3,089 units); Coolant Units 117,066,139.50 (2,682 units); Hydraulic motors 116,552,742.50 (3,060 units).

## Q: What is the stock value as on 30-Sep-2026?

Also asked as: inventory value on 30 Sep 2026; closing stock value on a given report date.

```sql
SELECT sl.report_date,
       COUNT(*) AS items,
       ROUND(SUM(sl.cumulative_qty), 3) AS stock_qty,
       ROUND(SUM(sl.cumulative_value), 2) AS stock_value_inr
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
WHERE t.movement_type = 'Closing balance'
  AND sl.report_date = '2026-09-30'
GROUP BY sl.report_date;
```

Why: stock value on a date = SUM(cumulative_value) of the 'Closing balance' rows of that report_date only (never SUM every row).
Expected: 1,362 items, stock quantity 84,045, stock value 275,339,467.39 INR.

## Q: What is our current stock value (latest stock report)?

Also asked as: how much stock do we hold; current inventory value; latest closing stock; stock value now.

```sql
SELECT sl.report_date,
       COUNT(*) AS items,
       ROUND(SUM(sl.cumulative_qty), 3) AS stock_qty,
       ROUND(SUM(sl.cumulative_value), 2) AS stock_value_inr
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
WHERE t.movement_type = 'Closing balance'
  AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger)
GROUP BY sl.report_date;
```

Why: "current" / "latest" stock, or stock without a date, = the newest stock report (MAX(report_date)); new reports arrive with each load, so never hard-code a report date here. The answer names the report date used.
Expected: report 31-Oct-2026 - 1,363 items, 84,474 units, stock value 269,286,179.73 INR (stock reports are quarterly: 30-Jun, 30-Sep, 31-Dec, 31-Mar, plus 31-Oct-2026).

## Q: What was the COGS (cost of goods sold) in the stock report as on 30-Sep-2026?

Also asked as: COGS in the 30-Sep-2026 stock report; COGS rate per item on a given report date.

```sql
SELECT COUNT(*) AS cogs_rows,
       ROUND(COALESCE(SUM(-sl.transaction_value), 0), 2) AS cogs_value_inr,
       ROUND(SUM(-sl.transaction_value) / NULLIF(SUM(-sl.quantity), 0), 2) AS cogs_rate_per_unit
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
WHERE t.movement_type = 'COGS'
  AND sl.report_date = '2026-09-30';
```

Why: COGS = movements whose document prefix is IN / CN / DN / RE (movement_type 'COGS'); COGS value = SUM(-transaction_value), rate = SUM(-transaction_value) / SUM(-quantity).
Expected: 1,034 COGS rows, 244,389,175.24 INR, 30,679.03 per unit.

## Q: What were net sales in Japanese yen for each sales month of FY 2026-27?

Also asked as: sales in JPY; yen value of monthly sales; convert sales from INR to JPY.

```sql
SELECT c.sales_month,
       f.exchange_rate,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr,
       ROUND(SUM(il.net_taxable_value * f.exchange_rate), 2) AS net_sales_jpy
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_fx_rates f ON f.fx_rate_id = il.fx_rate_id
WHERE c.sales_year = '2627'
GROUP BY c.sales_period_no, c.sales_month, f.exchange_rate
ORDER BY c.sales_period_no;
```

Why: JPY = INR x dim_fx_rates.exchange_rate of the window holding the invoice date (fact_invoice_lines.fx_rate_id); each window is one sales month.
Expected: 8 rows - Apr 2026 rate 1.69, 268,637,046.93 JPY; May 2026 rate 1.79, 236,494,234.90 JPY; Jun 2026 rate 1.64, 250,816,034.50 JPY; Jul 2026 rate 1.72, 229,204,198.60 JPY; Aug 2026 rate 1.65, 211,997,009.40 JPY; Sep 2026 rate 1.69, 237,286,854.41 JPY; Oct 2026 rate 1.79, 281,849,193.05 JPY; Nov 2026 rate 1.74, 87,363,499.92 JPY (Nov 2026: 21-31 Oct only).

## Q: How much did we invoice in foreign currency this year, and what is it in INR?

Also asked as: export invoices in foreign currency; how much did we bill foreign customers this year; export sales in INR and in yen; foreign currency sales this financial year; how much of our billing is in foreign currency.

```sql
WITH fy AS (
  SELECT financial_year, financial_year_label FROM dim_calendar WHERE full_date = CURDATE()
)
SELECT fy.financial_year_label,
       MIN(il.invoice_date) AS data_from,
       MAX(il.invoice_date) AS data_to,
       COUNT(DISTINCT CASE WHEN il.document_type = 'INVOICE' THEN il.invoice_number END) AS export_invoices,
       ROUND(SUM(il.net_taxable_value), 2) AS export_sales_inr,
       ROUND(SUM(il.net_taxable_value * f.exchange_rate), 2) AS export_sales_jpy,
       ROUND(SUM(CASE WHEN f.exchange_rate IS NULL THEN il.net_taxable_value ELSE 0 END), 2) AS inr_without_jpy_rate
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN fy ON fy.financial_year = c.financial_year
JOIN dim_fx_rates f ON f.fx_rate_id = il.fx_rate_id
WHERE il.sale_type = 'Export'
  AND il.invoice_date <= CURDATE()
GROUP BY fy.financial_year_label;
```

Why: ss_gold keeps every amount in INR - there is no invoice currency column - so "invoiced in foreign currency" = the export sales (fact_invoice_lines.sale_type = 'Export'), never all sales. "This year" = the current FY (financial_year of CURDATE()), counted up to today; data_from / data_to say which dates it covers. The only rate in the data is INR to JPY (dim_fx_rates of each invoice date's window), so export_sales_jpy is that conversion; the currency each export invoice was billed in (USD, JPY ...) is not stored - the answer gives the INR value and the JPY conversion and says so. inr_without_jpy_rate = export sales on dates with no rate window.
Expected: (28-Dec-2026) FY 2026-27, 01-Apr-2026 to 31-Oct-2026: 727 export invoices, 202,293,904.05 INR = 347,357,348.08 JPY; 0.00 INR without a rate.

## Q: Are there invoice or sales order lines with an Unknown customer or Unknown product?

Also asked as: unknown customer check; lines with missing master data (-1 keys); data quality of customer and product codes.

```sql
SELECT 'fact_invoice_lines' AS fact_table,
       COUNT(*) AS total_lines,
       SUM(customer_id = -1) AS unknown_customer_lines,
       SUM(product_id = -1) AS unknown_product_lines
FROM fact_invoice_lines
UNION ALL
SELECT 'fact_sales_order_lines', COUNT(*), SUM(customer_id = -1), SUM(product_id = -1)
FROM fact_sales_order_lines;
```

Why: a code not found in the master gets key -1 (Unknown) and the row is kept; count them with SUM(key = -1).
Expected: invoice lines 30,000 (2 Unknown customer, 604 Unknown product); sales order lines 29,549 (6 Unknown customer, 639 Unknown product).

## Q: What was the order intake (sales orders booked, excluding cancelled) in each financial year?

Also asked as: order booking per year; orders received per financial year; value of orders booked.

```sql
SELECT c.financial_year_label,
       COUNT(DISTINCT s.so_number, c.financial_year) AS orders,
       ROUND(SUM(s.total_amount), 2) AS order_value_inr
FROM fact_sales_order_lines s
JOIN dim_calendar c ON c.date_id = s.order_date_id
WHERE s.status <> 'Canceled'
GROUP BY c.financial_year, c.financial_year_label
ORDER BY c.financial_year;
```

Why: order intake = SUM(total_amount) of fact_sales_order_lines by order date, without 'Canceled' lines; orders counted by so_number + financial year.
Expected: FY 2024-25 4,720 orders 1,291,960,869.50; FY 2025-26 5,531 orders 1,501,422,661.00; FY 2026-27 3,454 orders 990,618,380.50 (FY 2026-27: orders to 31-Oct-2026).

## Q: What were net sales by country segment in FY 2026-27?

Also asked as: sales by region of the world; Japan / Asia / America / Europe / Middle East sales.

```sql
SELECT COALESCE(cu.country_segment, 'Unknown') AS segment,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE c.financial_year = '2627'
GROUP BY COALESCE(cu.country_segment, 'Unknown')
ORDER BY segment;
```

Why: the client's country segment is dim_customers.country_segment, joined through fact_invoice_lines.customer_id.
Expected: 1.JAPAN 68,354,138.50; 2.ASIA 817,161,203.13; 3.AMERICA 36,918,350.30; 4.EUROPE 16,977,578.00; 5.MIDDLE EAST 31,694,553.25; 8.OTHER 8,211,713.50; Unknown 11,824,478.50.

## Q: What were the sales of the state Karnataka in FY 2026-27?

Also asked as: karnataka sales how much in fy 26-27; how much did Tamil Nadu buy this year; total sales of one state in a financial year; sales to the customers of a state (one total, not per customer).

```sql
SELECT cu.state,
       MIN(il.invoice_date) AS data_from,
       MAX(il.invoice_date) AS data_to,
       COUNT(DISTINCT il.customer_id) AS customers,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr,
       COUNT(*) OVER () AS states_matched
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE c.financial_year = '2627'
  AND il.invoice_date <= CURDATE()
  AND cu.state LIKE '%Karnataka%'
GROUP BY cu.state;
```

Why: a state's sales = the customer's bill-to state, dim_customers.state (full names; never place_of_supply_state). "How much" asks for a total: ONE row per matching state - GROUP BY cu.state, never by customer (a list of customers is not the state's total). LIKE '%...%' matches the typed name; states_matched says how many states matched. "fy 26-27" = financial_year '2627'; for "this year" use the FY of today: `c.financial_year = (SELECT financial_year FROM dim_calendar WHERE full_date = CURDATE())`. A FY that is not over counts up to today (invoice_date <= CURDATE()); data_from / data_to say which dates the total covers.
Expected: Karnataka, FY 2026-27 (01-Apr-2026 to 31-Oct-2026): 98 customers, net sales 140,512,710.00; 1 state matched.

## Q: How much did OEM and after-market (AFT) customers buy in FY 2026-27?

Also asked as: OEM vs aftermarket sales; sales by customer type; how much did OEM customers buy compared to after-market customers in each quarter / month (add c.fiscal_quarter or the month to the SELECT and GROUP BY).

```sql
SELECT COALESCE(il.customer_type, 'Not given') AS oem_or_aft,
       COUNT(*) AS invoice_line_count,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.financial_year = '2627'
GROUP BY COALESCE(il.customer_type, 'Not given')
ORDER BY net_sales_inr DESC;
```

Why: OEM / AFT is fact_invoice_lines.customer_type and is often blank - blanks are shown as 'Not given', not dropped, also when the user names only OEM and AFT (never filter customer_type IN ('OEM', 'AFT')): 'Not given' is more than half of the sales, and the answer mentions it.
Expected: Not given 521,333,458.68 (3,912 lines); OEM 256,274,012.00 (2,018 lines); AFT 213,534,544.50 (1,574 lines).

## Q: Show the lines of sales order 50 of FY 2026-27.

Also asked as: details of SO 50; what was ordered on sales order number 50 this year.

```sql
SELECT s.so_number,
       s.order_date,
       s.status,
       cu.customer_name,
       p.product_code,
       s.item_description,
       s.quantity,
       s.unit_price,
       s.discount_pct,
       s.total_amount,
       s.tax_total
FROM fact_sales_order_lines s
JOIN dim_calendar c ON c.date_id = s.order_date_id
JOIN dim_customers cu ON cu.customer_id = s.customer_id
JOIN dim_products p ON p.product_id = s.product_id
WHERE s.so_number = 50
  AND c.financial_year = '2627'
ORDER BY s.sales_order_line_id;
```

Why: SO numbers restart every FY (the same number can belong to another order in another FY, e.g. SO 14 exists in FY 2024-25, FY 2025-26 and FY 2026-27), so the FY must be in the filter.
Expected: 2 lines, order date 02-Apr-2026, status Closed, Pioneer Precision Components LLP - FG02231 12,500.00; FG00654 250,000.00 (order total 262,500.00 before GST).

## Q: How many invoices were issued in calendar month August 2026 (1 to 31 Aug), and for what value?

Also asked as: invoice count in August 2026; number of invoices raised from 1 to 31 Aug 2026.

```sql
SELECT COUNT(DISTINCT il.invoice_number) AS invoices,
       ROUND(SUM(il.net_taxable_value), 2) AS invoiced_value_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE il.document_type = 'INVOICE'
  AND c.month_year = 'Aug 2026';
```

Why: the user asked for the calendar month, so dim_calendar.month_year (1st to last day) is used instead of the sales month; invoices are counted on INVOICE rows only.
Expected: 509 invoices, 138,001,416.00 INR.

## Q: Which 5 items had the highest stock value on 30-Sep-2026?

Also asked as: top items by stock value; most valuable items in stock; biggest inventory items.

```sql
SELECT sl.report_date,
       p.product_code,
       p.product_description,
       sl.cumulative_qty AS stock_qty,
       sl.cumulative_value AS stock_value_inr
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
JOIN dim_products p ON p.product_id = sl.product_id
WHERE t.movement_type = 'Closing balance'
  AND sl.report_date = '2026-09-30'
ORDER BY sl.cumulative_value DESC
LIMIT 5;
```

Why: the stock of each item on the report date is its 'Closing balance' row (cumulative_qty / cumulative_value). report_date is returned so the answer names the stock report ("as of the stock report 30-Sep-2026").
Expected: stock report 30-Sep-2026: RM0130 Cast iron housing blank 130 2,629,095.06; RM0194 Cast iron housing blank 194 2,475,631.74; RM0396 Cast iron housing blank 396 2,399,064.91; FG01116 Procon Pump PR-317-3A 7.5kW 2,284,954.62; CO00242 Packing tape 242 2,164,755.13.

## Q: Which products have the most stock right now?

Also asked as: items with the highest stock quantity now; biggest stock today; what do we have most of in stock; current stock per item; top items in the latest stock report.

```sql
SELECT sl.report_date,
       p.product_code,
       p.product_description,
       p.item_group,
       sl.cumulative_qty AS stock_qty,
       ROUND(sl.cumulative_value, 2) AS stock_value_inr
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
JOIN dim_products p ON p.product_id = sl.product_id
WHERE t.movement_type = 'Closing balance'
  AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger)
ORDER BY sl.cumulative_qty DESC
LIMIT 10;
```

Why: "right now" / "current" stock = the newest stock report (MAX(report_date)), never today; each item's stock is its 'Closing balance' row. report_date is returned so the answer says "as of the stock report 31-Oct-2026". item_group shows raw materials and consumables apart from finished goods (for finished goods only add AND p.item_group = 'Finished goods'); for the most stock VALUE order by sl.cumulative_value DESC.
Expected: stock report 31-Oct-2026: RM0128 Cast iron housing blank 128 409 units (53,369.06); RM0135 Cast iron housing blank 135 371 units (2,676,196.55); RM0233 Cast iron housing blank 233 368 units (117,505.10); CO00070 Packing tape 70 361 units (411,292.06); RM0001 Rotor FC200 type 1 357 units (112,360.82) ... (the top 10 are raw materials and consumables).

## Q: How did each customer's sales grow or drop this year compared with last year?

Also asked as: compare each customer's growth this year vs last year; customer-wise sales growth; which customers grew or declined compared with last year; new and lost customers compared with last year.

```sql
WITH coverage AS (
  SELECT MIN(CASE WHEN il.invoice_date < '2026-04-01' THEN il.invoice_date END) AS last_from,
         MAX(CASE WHEN il.invoice_date < '2026-04-01' THEN il.invoice_date END) AS last_to,
         MIN(CASE WHEN il.invoice_date >= '2026-04-01' THEN il.invoice_date END) AS this_from,
         MAX(CASE WHEN il.invoice_date >= '2026-04-01' THEN il.invoice_date END) AS this_to
  FROM fact_invoice_lines il
  WHERE il.invoice_date BETWEEN '2025-04-01' AND '2027-03-31'
),
compare_window AS (
  SELECT GREATEST(last_from, this_from - INTERVAL 1 YEAR) AS last_start,
         LEAST(last_to, this_to - INTERVAL 1 YEAR) AS last_end
  FROM coverage
),
per_customer AS (
  SELECT il.customer_id,
         SUM(CASE WHEN il.invoice_date BETWEEN w.last_start AND w.last_end
                  THEN il.net_taxable_value ELSE 0 END) AS last_year_inr,
         SUM(CASE WHEN il.invoice_date BETWEEN w.last_start + INTERVAL 1 YEAR AND w.last_end + INTERVAL 1 YEAR
                  THEN il.net_taxable_value ELSE 0 END) AS this_year_inr
  FROM fact_invoice_lines il
  CROSS JOIN compare_window w
  GROUP BY il.customer_id
  HAVING last_year_inr <> 0 OR this_year_inr <> 0
),
classified AS (
  SELECT p.customer_id, cu.customer_name, p.last_year_inr, p.this_year_inr,
         CASE WHEN p.last_year_inr = 0 THEN 'New (no sales last year)'
              WHEN p.this_year_inr = 0 THEN 'Lost (no sales this year)'
              ELSE 'Both years' END AS customer_status,
         CASE WHEN p.last_year_inr > 0
              THEN ROUND((p.this_year_inr - p.last_year_inr) / p.last_year_inr * 100, 2) END AS growth_pct
  FROM per_customer p
  JOIN dim_customers cu ON cu.customer_id = p.customer_id
),
ranked AS (
  SELECT cl.customer_name, cl.last_year_inr, cl.this_year_inr, cl.customer_status, cl.growth_pct,
         ROW_NUMBER() OVER (PARTITION BY cl.customer_status ORDER BY cl.growth_pct DESC, cl.customer_name) AS top_growth_no,
         ROW_NUMBER() OVER (PARTITION BY cl.customer_status ORDER BY cl.growth_pct ASC, cl.customer_name) AS low_growth_no,
         ROW_NUMBER() OVER (PARTITION BY cl.customer_status ORDER BY cl.last_year_inr DESC, cl.customer_name) AS last_year_no,
         ROW_NUMBER() OVER (PARTITION BY cl.customer_status ORDER BY cl.this_year_inr DESC, cl.customer_name) AS this_year_no
  FROM classified cl
),
labelled AS (
  SELECT r.*,
         CASE WHEN r.customer_status = 'Both years' AND r.top_growth_no = 1 THEN 'Highest growth'
              WHEN r.customer_status = 'Both years' AND r.low_growth_no = 1
                   THEN CASE WHEN r.growth_pct < 0 THEN 'Biggest decline' ELSE 'Lowest growth' END
              WHEN r.customer_status = 'Lost (no sales this year)' AND r.last_year_no = 1 THEN 'Biggest lost customer'
              WHEN r.customer_status = 'New (no sales last year)' AND r.this_year_no = 1 THEN 'Biggest new customer'
         END AS highlight
  FROM ranked r
)
SELECT lb.highlight,
       lb.customer_name,
       ROUND(lb.last_year_inr, 2) AS last_year_sales_inr,
       ROUND(lb.this_year_inr, 2) AS this_year_sales_inr,
       lb.customer_status,
       lb.growth_pct,
       SUM(lb.customer_status = 'New (no sales last year)') OVER () AS new_customers,
       SUM(lb.customer_status = 'Lost (no sales this year)') OVER () AS lost_customers,
       SUM(lb.customer_status = 'Both years') OVER () AS customers_in_both_years,
       w.last_start AS last_year_from,
       w.last_end AS last_year_to,
       w.last_start + INTERVAL 1 YEAR AS this_year_from,
       w.last_end + INTERVAL 1 YEAR AS this_year_to
FROM labelled lb
CROSS JOIN compare_window w
ORDER BY CASE lb.highlight WHEN 'Highest growth' THEN 1 WHEN 'Biggest decline' THEN 2 WHEN 'Lowest growth' THEN 2
                           WHEN 'Biggest lost customer' THEN 3 WHEN 'Biggest new customer' THEN 4 ELSE 5 END,
         lb.growth_pct DESC, lb.this_year_inr DESC;
```

Why: this year / last year = the current FY (2026-27) and the previous FY (2025-26). The two FYs have data for different lengths of time, so the query compares the SAME dates in both years (the dates where both have data, shifted by one year) and returns those four dates. Growth % only where last year > 0, with both amounts shown; 'New' / 'Lost' customers are counted with window functions instead of being dropped. The `highlight` column is worked out in SQL with ROW_NUMBER() per customer_status ('Highest growth' and 'Biggest decline' among the both-years customers, 'Biggest lost customer' by last year's sales, 'Biggest new customer' by this year's sales), and those rows come first - the answer names them from the labels, never by scanning the list.
Expected: (28-Dec-2026) this year 01-Apr-2026 to 31-Oct-2026 vs the same dates last year (01-Apr-2025 to 31-Oct-2025): 489 customers in both years, 308 new, 114 lost; highest growth Neptune CNC Systems Pvt. Ltd. 2,500.00 -> 1,008,155.00; biggest decline Redwood CNC Systems Private Limited 1,918,552.00 -> 5,000.00; biggest lost Crescent Fluid Power LLP 6,146,364.00 -> 0.00; biggest new Quantum Power Systems Co., Ltd. 4,104,175.00. The list is cut at 500 rows.

## Q: How much did Allied Castings buy in Aug 2026?

Also asked as: sales to Everest Engineering this year; how much did we sell to Everest Engineering in FY 2026-27; sales to <part of a customer name> this financial year; how much did <part of a customer name> buy; sales of a customer whose name is typed partly; customer name search.

```sql
SELECT cu.customer_name,
       ROUND(COALESCE(SUM(il.net_taxable_value), 0), 2) AS net_sales_inr,
       COUNT(*) OVER () AS customers_matched
FROM dim_customers cu
LEFT JOIN fact_invoice_lines il
       ON il.customer_id = cu.customer_id
      AND il.invoice_date_id IN (SELECT c.date_id FROM dim_calendar c WHERE c.sales_month = 'Aug 2026')
WHERE cu.customer_name LIKE '%Allied Castings%'
GROUP BY cu.customer_id, cu.customer_name
ORDER BY net_sales_inr DESC;
```

Why: the user's name is partial, so LIKE '%...%' finds every customer whose name contains it; starting from dim_customers with a LEFT JOIN keeps matching customers without sales (0); customers_matched tells the answer how many customers the name matched, so it names each one instead of adding them up. For a whole financial year use `c.financial_year = '2627'` inside the same ON - still one row per matching customer.
Expected: 2 customers matched - Allied Castings Limited 551,950.00; Allied Castings Pvt Ltd 0.00.

## Q: Which product categories did Sakura Pump buy, and what was the sales value of each?

Also asked as: sales value of each product category for <part of a customer name>; category-wise sales of a customer; what does <customer> buy by category; sales per product category to one customer; which categories does <customer> buy most.

```sql
SELECT cu.customer_name,
       COALESCE(p.product_category, 'Not classified') AS product_category,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr,
       (SELECT COUNT(*) FROM dim_customers m
        WHERE m.customer_id <> -1 AND m.customer_name LIKE '%Sakura Pump%') AS customers_matched,
       (SELECT MIN(invoice_date) FROM fact_invoice_lines) AS data_from,
       (SELECT MAX(invoice_date) FROM fact_invoice_lines WHERE invoice_date <= CURDATE()) AS data_to
FROM fact_invoice_lines il
JOIN dim_customers cu ON cu.customer_id = il.customer_id
JOIN dim_products p ON p.product_id = il.product_id
WHERE cu.customer_name LIKE '%Sakura Pump%'
  AND il.invoice_date <= CURDATE()
GROUP BY cu.customer_id, cu.customer_name, COALESCE(p.product_category, 'Not classified')
ORDER BY cu.customer_name, net_sales_inr DESC;
```

Why: "the value of each category" = ONE ROW PER CATEGORY, the sales summed (net_taxable_value) and ordered by value - never one row per product or invoice line. The customer's name is typed partly, so LIKE '%...%' and the matching customer is ADDED to the groups (GROUP BY the customer and the category): every matching customer keeps its own categories, and customers_matched says how many customers the name matched. An empty category is shown as 'Not classified', never dropped. No period asked = all invoices up to today (invoice_date <= CURDATE()); data_from / data_to say which dates the totals cover. The same shape for another group of one customer (per sale type, per sales person, per sales month): swap the category column for that group.
Expected: 1 customer matched, 6 rows for Sakura Pump Japan Co., Ltd. (03-Apr-2024 to 31-Oct-2026): Procon Pumps 51,735,836.00; Not classified 37,674,286.00; Trochoid pumps 23,965,181.00; Hydraulic motors 12,844,113.50; Coolant pumps 10,918,235.00; Coolant Units 9,873,079.00.

## Q: What is our COGS (cost of goods sold) now, in the latest stock report?

Also asked as: cost of goods sold now; current COGS; COGS value and rate in the newest stock report.

```sql
SELECT r.report_date,
       COUNT(sl.stock_ledger_id) AS cogs_rows,
       ROUND(COALESCE(SUM(-sl.quantity), 0), 3) AS cogs_qty,
       ROUND(COALESCE(SUM(-sl.transaction_value), 0), 2) AS cogs_value_inr,
       ROUND(SUM(-sl.transaction_value) / NULLIF(SUM(-sl.quantity), 0), 2) AS cogs_rate_per_unit_inr
FROM (SELECT MAX(report_date) AS report_date FROM fact_stock_ledger) r
LEFT JOIN fact_stock_ledger sl
       ON sl.report_date = r.report_date
      AND sl.movement_type_id IN (SELECT t.movement_type_id FROM dim_stock_movement_types t
                                  WHERE t.movement_type = 'COGS')
GROUP BY r.report_date;
```

Why: "now" / "current" = the newest stock report (MAX(report_date)); COGS = movements with movement_type 'COGS', value SUM(-transaction_value). The LEFT JOIN from the report date returns one row even when that report has no COGS rows (then 0).
Expected: report 31-Oct-2026 - 351 COGS rows, 2,752 units, 88,922,870.97 INR, 32,312.09 per unit.

## Q: What was the purchase value in the latest stock report?

Also asked as: purchases in the newest stock report; how much stock did we buy; value of stock purchases (PD, PU, PC) now; purchase value in the 30-Sep-2026 stock report (use that report_date instead of MAX).

```sql
SELECT r.report_date,
       COUNT(sl.stock_ledger_id) AS purchase_rows,
       MIN(sl.posting_date) AS first_purchase_date,
       MAX(sl.posting_date) AS last_purchase_date,
       ROUND(COALESCE(SUM(sl.quantity), 0), 3) AS purchased_qty,
       ROUND(COALESCE(SUM(sl.transaction_value), 0), 2) AS purchase_value_inr
FROM (SELECT MAX(report_date) AS report_date FROM fact_stock_ledger) r
LEFT JOIN fact_stock_ledger sl
       ON sl.report_date = r.report_date
      AND sl.movement_type_id IN (SELECT t.movement_type_id FROM dim_stock_movement_types t
                                  WHERE t.movement_type = 'Purchase')
GROUP BY r.report_date;
```

Why: purchase value = what came INTO stock by purchase in that report: SUM(transaction_value) of the movement rows with movement_type 'Purchase' (document prefixes PD / PU / PC). It is NOT the stock value: the closing stock value (cumulative_value of the 'Closing balance' rows) is what is in stock on the report date, not what was bought - never answer a purchase question with it. "Latest" = the newest report (MAX(report_date)). Purchase orders, suppliers and purchase prices are not in ss_gold, only these stock purchase movements. The answer names the report date and the posting dates of the purchases (first_purchase_date to last_purchase_date); the LEFT JOIN gives one row (0) when the report has no purchases.
Expected: report 31-Oct-2026 - 377 purchase rows posted 01-Oct-2026 to 05-Oct-2026, 66,496 units, purchase value 134,719,714.60 INR (the closing stock value of the same report, 269,286,179.73, is a different number).

## Q: When was the data last loaded, and how many rows did that load add?

Also asked as: last data load; when was ss_gold refreshed; what did the last load add, update or skip; data freshness; load history.

```sql
SELECT l.run_id,
       l.run_type,
       l.batch_name,
       MAX(l.loaded_at) AS loaded_at,
       COUNT(*) AS tables_loaded,
       SUM(l.inserted_rows) AS inserted_rows,
       SUM(l.updated_rows) AS updated_rows,
       SUM(l.skipped_rows) AS skipped_rows,
       GROUP_CONCAT(CONCAT(l.table_name, ' +', l.inserted_rows) ORDER BY l.table_name SEPARATOR '; ') AS inserted_per_table
FROM load_log l
WHERE l.run_id = (SELECT MAX(run_id) FROM load_log)
GROUP BY l.run_id, l.run_type, l.batch_name;
```

Why: load_log has one row per table per load run; the latest run = MAX(run_id). Totals per run come from SUM over its tables, and inserted_per_table names each table with its own count, so the answer never lists bare numbers. On a FULL run inserted_rows = the rows loaded.
Expected: (28-Dec-2026) run 2 REDUCED on 28-Dec-2026, 6 tables: 0 rows inserted, 0 updated, 86,652 skipped. That run added nothing: it kept a smaller set of the rows of run 1 (the FULL load), and skipped_rows = the rows it left out.

## Q: How much GST did we collect in Jan 2026?

Also asked as: GST in Jan 2026; total GST (IGST + CGST + SGST + cess) for a month; net GST after credit notes; tax collected in a sales month.

```sql
SELECT MIN(c.sales_period_start) AS period_start,
       MAX(c.sales_period_end) AS period_end,
       ROUND(SUM(CASE WHEN il.document_type = 'CREDIT_NOTE' THEN -1 ELSE 1 END
                 * (COALESCE(il.igst_amount, 0) + COALESCE(il.cgst_amount, 0)
                    + COALESCE(il.sgst_amount, 0) + COALESCE(il.cess_amount, 0))), 2) AS net_gst_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.sales_month = 'Jan 2026';
```

Why: a month name means the sales month (here 21-Dec-2025 to 20-Jan-2026), also for GST; GST = igst + cgst + sgst + cess; these amounts are positive as printed on credit notes too, so credit note rows are subtracted (CASE ... THEN -1).
Expected: 21-Dec-2025 to 20-Jan-2026: net GST 17,624,827.17 INR.

## Q: What were the INR to JPY rates for the last 6 rate months?

Also asked as: exchange rate trend; last 6 months of INR to JPY rates; latest exchange rates; how did the yen rate move.

```sql
SELECT last6.rate_month,
       last6.start_date,
       last6.end_date,
       last6.exchange_rate
FROM (SELECT f.rate_month, f.start_date, f.end_date, f.exchange_rate
      FROM dim_fx_rates f
      WHERE f.fx_rate_id <> -1
      ORDER BY f.start_date DESC
      LIMIT 6) AS last6
ORDER BY last6.start_date;
```

Why: rate months come straight from dim_fx_rates (one row per rate month), newest 6 by start_date, then shown oldest first; joining dim_calendar would repeat each month once per day.
Expected: Jun 2026 1.64; Jul 2026 1.72; Aug 2026 1.65; Sep 2026 1.69; Oct 2026 1.79; Nov 2026 1.74 (the last window is 21-Oct-2026 to 31-Oct-2026).

## Q: What were total net sales this year and last year, and how much did they grow?

Also asked as: last year and current year revenue; revenue growth % compared with last year; how much did our sales increase this year; last year vs this year revenue; profit percentage this year vs last year (profit itself is not in the data - give the revenue growth and say so).

```sql
WITH coverage AS (
  SELECT MIN(CASE WHEN il.invoice_date < '2026-04-01' THEN il.invoice_date END) AS last_from,
         MAX(CASE WHEN il.invoice_date < '2026-04-01' THEN il.invoice_date END) AS last_to,
         MIN(CASE WHEN il.invoice_date >= '2026-04-01' THEN il.invoice_date END) AS this_from,
         MAX(CASE WHEN il.invoice_date >= '2026-04-01' THEN il.invoice_date END) AS this_to,
         SUM(CASE WHEN il.invoice_date < '2026-04-01' THEN il.net_taxable_value ELSE 0 END) AS last_fy_inr,
         SUM(CASE WHEN il.invoice_date >= '2026-04-01' THEN il.net_taxable_value ELSE 0 END) AS this_fy_inr
  FROM fact_invoice_lines il
  WHERE il.invoice_date BETWEEN '2025-04-01' AND '2027-03-31'
),
compare_window AS (
  SELECT GREATEST(last_from, this_from - INTERVAL 1 YEAR) AS last_start,
         LEAST(last_to, this_to - INTERVAL 1 YEAR) AS last_end
  FROM coverage
),
same_dates AS (
  SELECT SUM(CASE WHEN il.invoice_date <= w.last_end THEN il.net_taxable_value ELSE 0 END) AS last_inr,
         SUM(CASE WHEN il.invoice_date >= w.last_start + INTERVAL 1 YEAR THEN il.net_taxable_value ELSE 0 END) AS this_inr
  FROM fact_invoice_lines il
  CROSS JOIN compare_window w
  WHERE il.invoice_date BETWEEN w.last_start AND w.last_end
     OR il.invoice_date BETWEEN w.last_start + INTERVAL 1 YEAR AND w.last_end + INTERVAL 1 YEAR
)
SELECT cv.last_from AS fy2526_data_from, cv.last_to AS fy2526_data_to, ROUND(cv.last_fy_inr, 2) AS fy2526_sales_inr,
       cv.this_from AS fy2627_data_from, cv.this_to AS fy2627_data_to, ROUND(cv.this_fy_inr, 2) AS fy2627_sales_inr,
       w.last_start AS same_dates_last_year_from, w.last_end AS same_dates_last_year_to,
       w.last_start + INTERVAL 1 YEAR AS same_dates_this_year_from, w.last_end + INTERVAL 1 YEAR AS same_dates_this_year_to,
       ROUND(sd.last_inr, 2) AS same_dates_last_year_inr, ROUND(sd.this_inr, 2) AS same_dates_this_year_inr,
       ROUND((sd.this_inr - sd.last_inr) / NULLIF(sd.last_inr, 0) * 100, 2) AS revenue_growth_pct
FROM coverage cv
CROSS JOIN compare_window w
CROSS JOIN same_dates sd;
```

Why: "this year" / "last year" = the current and the previous FY. The query gives BOTH: each FY's total with the dates the data covers (the current FY is not over), and a fair growth % on the SAME dates in both years (the dates where both years have data, shifted by one year), calculated in SQL (revenue_growth_pct). The answer gives the two FY totals with their dates first, then the same-dates growth. When the user said "profit %", the reply also has the line "MISSING: true profit - the SS Manufacturing data has selling prices but not the cost of the items sold", and the answer calls the % revenue growth, never profit.
Expected: (28-Dec-2026) FY 2025-26 1,486,559,357.50 (01-Apr-2025 to 31-Mar-2026); FY 2026-27 991,142,015.18 (01-Apr-2026 to 31-Oct-2026); same dates 01-Apr..31-Oct: 805,876,589.00 last year vs 991,142,015.18 this year = +22.99%.

## Q: How did our sales grow quarter by quarter over the last two financial years?

Also asked as: quarterly sales growth; sales of each quarter this year and last year; quarter-wise sales and growth compared with the same quarter a year before; year-on-year growth by quarter.

```sql
WITH this_fy AS (
  SELECT t.financial_year AS this_fy,
         (SELECT p.financial_year FROM dim_calendar p WHERE p.full_date = t.full_date - INTERVAL 1 YEAR) AS last_fy
  FROM dim_calendar t
  WHERE t.full_date = CURDATE()
),
data_end AS (
  SELECT LEAST(MAX(invoice_date), CURDATE()) AS data_to FROM fact_invoice_lines
),
quarters AS (
  SELECT c.financial_year, c.financial_year_label, c.fiscal_quarter,
         MIN(c.full_date) AS quarter_from, MAX(c.full_date) AS quarter_to
  FROM dim_calendar c
  CROSS JOIN this_fy f
  WHERE c.financial_year IN (f.this_fy, f.last_fy)
  GROUP BY c.financial_year, c.financial_year_label, c.fiscal_quarter
),
q AS (
  SELECT qu.financial_year, qu.financial_year_label, qu.fiscal_quarter, qu.quarter_from, qu.quarter_to,
         LEAST(qu.quarter_to, d.data_to) AS data_to
  FROM quarters qu
  CROSS JOIN data_end d
  WHERE qu.quarter_from <= d.data_to
),
sales AS (
  SELECT q.financial_year, q.fiscal_quarter,
         SUM(CASE WHEN il.invoice_date BETWEEN q.quarter_from AND q.data_to
                  THEN il.net_taxable_value ELSE 0 END) AS sales_inr,
         SUM(CASE WHEN il.invoice_date BETWEEN q.quarter_from - INTERVAL 1 YEAR AND q.data_to - INTERVAL 1 YEAR
                  THEN il.net_taxable_value ELSE 0 END) AS year_before_inr
  FROM q
  JOIN fact_invoice_lines il ON il.invoice_date BETWEEN q.quarter_from - INTERVAL 1 YEAR AND q.data_to
  GROUP BY q.financial_year, q.fiscal_quarter
)
SELECT q.financial_year_label,
       q.fiscal_quarter,
       q.quarter_from,
       q.quarter_to,
       q.data_to,
       CASE WHEN q.data_to = q.quarter_to THEN 'complete' ELSE 'not complete - data only up to data_to' END AS quarter_status,
       ROUND(s.sales_inr, 2) AS net_sales_inr,
       q.quarter_from - INTERVAL 1 YEAR AS year_before_from,
       q.data_to - INTERVAL 1 YEAR AS year_before_to,
       ROUND(s.year_before_inr, 2) AS same_quarter_year_before_inr,
       ROUND((s.sales_inr - s.year_before_inr) / NULLIF(s.year_before_inr, 0) * 100, 2) AS growth_pct
FROM q
JOIN sales s ON s.financial_year = q.financial_year AND s.fiscal_quarter = q.fiscal_quarter
ORDER BY q.quarter_from;
```

Why: "the last two financial years" = the current FY (financial_year of CURDATE()) and the FY before it (the FY of the same day one year earlier) - never fixed years. A quarter is the FY quarter by calendar dates (dim_calendar.fiscal_quarter: Q1 = 1-Apr to 30-Jun), one row per quarter that has started, in date order, net sales = SUM(net_taxable_value). Each quarter's growth is against the SAME quarter one year before (its dates shifted by one year, so the FY before the two years is read too), calculated in SQL - never one same-dates window for the whole year and never quarter against the previous quarter unless the user asks for that. The quarter the data ends in is not complete: quarter_status and data_to say so, and it is compared with the same dates a year before (year_before_from to year_before_to), never with a whole quarter. growth_pct is already a percent (25.48 = 25.48 %). The answer names each quarter with its dates.
Expected: (28-Dec-2026) 7 rows: FY 2025-26 Q1 353,428,127.00 (+32.01 %); FY 2025-26 Q2 324,400,593.30 (+7.28 %); FY 2025-26 Q3 364,194,260.70 (+9.25 %); FY 2025-26 Q4 444,536,376.50 (+25.48 %); FY 2026-27 Q1 423,719,379.70 (+19.89 %); FY 2026-27 Q2 414,067,385.73 (+27.64 %); FY 2026-27 Q3 not complete (01-Oct-2026 to 31-Oct-2026) 153,355,249.75 vs 128,047,868.70 on 01-Oct-2025 to 31-Oct-2025 (+19.76 %).

## Q: How many customers make up half of our sales this financial year?

Also asked as: how many customers give us 50 % of our revenue; customer concentration; how many top customers make 80 % of sales (change total_inr / 2 to total_inr * 0.8); Pareto of customers; do a few customers make most of our sales.

```sql
WITH fy AS (
  SELECT financial_year, financial_year_label FROM dim_calendar WHERE full_date = CURDATE()
),
period_lines AS (
  SELECT il.customer_id, il.invoice_date, il.net_taxable_value
  FROM fact_invoice_lines il
  JOIN dim_calendar c ON c.date_id = il.invoice_date_id
  JOIN fy ON fy.financial_year = c.financial_year
  WHERE il.invoice_date <= CURDATE()
),
per_customer AS (
  SELECT customer_id, SUM(net_taxable_value) AS sales_inr
  FROM period_lines
  WHERE customer_id <> -1
  GROUP BY customer_id
),
ranked AS (
  SELECT customer_id, sales_inr,
         ROW_NUMBER() OVER (ORDER BY sales_inr DESC, customer_id) AS rank_no,
         SUM(sales_inr) OVER (ORDER BY sales_inr DESC, customer_id ROWS UNBOUNDED PRECEDING) AS running_inr,
         SUM(sales_inr) OVER () AS total_inr
  FROM per_customer
)
SELECT fy.financial_year_label,
       (SELECT MIN(invoice_date) FROM period_lines) AS data_from,
       (SELECT MAX(invoice_date) FROM period_lines) AS data_to,
       MIN(CASE WHEN r.running_inr >= r.total_inr / 2 THEN r.rank_no END) AS customers_making_half,
       COUNT(*) AS customers_buying,
       ROUND(MIN(CASE WHEN r.running_inr >= r.total_inr / 2 THEN r.rank_no END) * 100 / COUNT(*), 2) AS pct_of_customers,
       ROUND(MAX(r.total_inr), 2) AS customers_sales_inr,
       ROUND(MAX(r.total_inr) / 2, 2) AS half_of_sales_inr,
       (SELECT ROUND(COALESCE(SUM(net_taxable_value), 0), 2) FROM period_lines WHERE customer_id = -1) AS unknown_customer_sales_inr
FROM ranked r
CROSS JOIN fy
GROUP BY fy.financial_year_label;
```

Why: "how many customers make up half of the sales" = rank the customers by their sales (biggest first), add them up with a running SUM() OVER (ORDER BY ...) and count how many it takes to reach half of the total: ONE summary row with that count (customers_making_half) - never a list of the top customers, and it can be calculated (never MISSING). "This financial year" = the FY of CURDATE(), counted up to today. The Unknown customer (-1) is not a customer: it is left out of the ranking and its sales are shown apart (unknown_customer_sales_inr). pct_of_customers is already a percent. The answer says e.g. "55 of the 797 customers who bought in FY 2026-27 (01-Apr-2026 to 31-Oct-2026) make up half of the sales".
Expected: (28-Dec-2026) FY 2026-27, 01-Apr-2026 to 31-Oct-2026: 55 of 797 customers (6.90 %) make up half (495,508,187.59) of 991,016,375.18 INR; Unknown customer 125,640.00 left out.

## Q: How many new customers did we get in FY 2026-27, and how much did they buy?

Also asked as: new customers this year and their revenue; how many customers bought from us for the first time; first-time customers this year; revenue from new customers.

```sql
WITH fy AS (
  SELECT MIN(c.full_date) AS fy_start, MAX(c.full_date) AS fy_end
  FROM dim_calendar c
  WHERE c.financial_year = '2627'
),
first_invoice AS (
  SELECT il.customer_id, MIN(il.invoice_date) AS first_invoice_date
  FROM fact_invoice_lines il
  GROUP BY il.customer_id
),
period_sales AS (
  SELECT il.customer_id, SUM(il.net_taxable_value) AS sales_inr
  FROM fact_invoice_lines il
  JOIN fy ON il.invoice_date BETWEEN fy.fy_start AND fy.fy_end
  GROUP BY il.customer_id
)
SELECT fy.fy_start AS period_from,
       fy.fy_end AS period_to,
       (SELECT MIN(d.invoice_date) FROM fact_invoice_lines d) AS invoice_history_starts,
       SUM(ps.customer_id <> -1 AND fi.first_invoice_date >= fy.fy_start) AS new_customers,
       ROUND(SUM(CASE WHEN ps.customer_id <> -1 AND fi.first_invoice_date >= fy.fy_start
                      THEN ps.sales_inr ELSE 0 END), 2) AS new_customers_sales_inr,
       SUM(ps.customer_id <> -1) AS customers_buying,
       ROUND(SUM(ps.sales_inr), 2) AS all_sales_inr,
       ROUND(SUM(CASE WHEN ps.customer_id = -1 THEN ps.sales_inr ELSE 0 END), 2) AS unknown_customer_sales_inr
FROM fy
CROSS JOIN period_sales ps
JOIN first_invoice fi ON fi.customer_id = ps.customer_id
GROUP BY fy.fy_start, fy.fy_end;
```

Why: a new customer = the customer's FIRST invoice line in the data falls in the period; their sales = net sales in the period. Always return invoice_history_starts (where the invoice data starts, 03-Apr-2024): "first" is checked against all invoices since that date (a customer who bought only before it looks new). The answer says e.g. "176 customers bought for the first time in FY 2026-27 (checked against all invoices since 03-Apr-2024, where our data starts)" - never that the period's data starts on that date. The Unknown customer (-1) is not counted as a customer; its sales are shown separately (unknown_customer_sales_inr). customers_buying and all_sales_inr show how big the new customers are compared with everyone who bought.
Expected: 01-Apr-2026 to 31-Mar-2027, invoice_history_starts 03-Apr-2024: 176 new customers, 65,309,420.50 INR, out of 797 customers buying and 991,142,015.18 INR.

## Q: Which customers stopped buying from us?

Also asked as: customers who have not bought for a while; lapsed or inactive customers; customers with no orders in the last 3 months; which customers we lost; which of last year's top 20 customers have not bought in the last 3 months (keep only the previous FY's top 20 customers by net sales - same cut-off from MAX(invoice_date)).

```sql
WITH latest AS (
  SELECT MAX(invoice_date) AS newest_invoice_date,
         MAX(invoice_date) - INTERVAL 3 MONTH AS cutoff_date
  FROM fact_invoice_lines
),
per_customer AS (
  SELECT il.customer_id,
         MAX(il.invoice_date) AS last_invoice_date,
         SUM(il.net_taxable_value) AS sales_inr
  FROM fact_invoice_lines il
  WHERE il.customer_id <> -1
  GROUP BY il.customer_id
)
SELECT cu.customer_name,
       pc.last_invoice_date,
       ROUND(pc.sales_inr, 2) AS sales_in_data_inr,
       l.cutoff_date AS no_invoice_on_or_after,
       DATEDIFF(l.newest_invoice_date, l.cutoff_date) AS days_before_newest_invoice,
       l.newest_invoice_date,
       COUNT(*) OVER () AS stopped_customers
FROM per_customer pc
JOIN dim_customers cu ON cu.customer_id = pc.customer_id
CROSS JOIN latest l
WHERE pc.last_invoice_date < l.cutoff_date
ORDER BY pc.sales_inr DESC;
```

Why: "stopped buying" = the customer bought before but has no invoice in the last 3 months of the data: no invoice on or after no_invoice_on_or_after (the newest invoice date minus 3 months; days_before_newest_invoice = how many days that is), unless the user gives another period (then change INTERVAL 3 MONTH). The newest invoice date comes from the data (MAX(invoice_date)), never a fixed date. The Unknown customer (-1) is not a customer. Biggest customers first; stopped_customers is the count of all of them (also when the list is longer than the rows shown). The answer says e.g. "388 customers bought before but have no invoice on or after 31-Jul-2026 (92 days before the newest invoice, 31-Oct-2026)" and that the period can be changed.
Expected: newest invoice 31-Oct-2026, no invoice on or after 31-Jul-2026 (92 days before): 388 customers; biggest Aurora Fluid Power Limited (last invoice 19-Jun-2026, 30,817,899.50 in the data).

## Q: How many items have zero stock right now?

Also asked as: items out of stock; zero stock items now; what is out of stock right now; items with no stock in the latest stock report; negative stock items; which items ran out of stock / were out of stock / had zero stock in a past month or on a past date (use the stock report(s) dated in that period, sl.report_date IN (...), instead of MAX - never the ML tables ml_reorder_plan / ml_material_forecast, which estimate the future run-out of raw materials).

```sql
SELECT sl.report_date,
       SUM(sl.cumulative_qty = 0) AS zero_stock_items,
       SUM(sl.cumulative_qty < 0) AS negative_stock_items,
       COUNT(*) AS items_in_report
FROM fact_stock_ledger sl
JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
WHERE t.movement_type = 'Closing balance'
  AND sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger)
GROUP BY sl.report_date;
```

Why: "right now" = the newest stock report (MAX(report_date)); count the 'Closing balance' rows of that report by cumulative_qty = 0 (and < 0 for negative stock). Always return report_date - the answer must say which stock report was used.
Expected: report 31-Oct-2026: 150 items with zero stock, 0 negative, 1,363 items in the report.

## Q: What were last month's sales, and which customer bought the most?

Also asked as: last month sales and the top customer; which customer gave us the most revenue last month; previous month net sales.

```sql
WITH last_month AS (
  SELECT p.sales_month, p.sales_period_start, p.sales_period_end
  FROM dim_calendar t
  JOIN dim_calendar p ON p.full_date = t.sales_period_start - INTERVAL 1 DAY
  WHERE t.full_date = CURDATE()
),
customer_sales AS (
  SELECT cu.customer_name, SUM(il.net_taxable_value) AS sales_inr
  FROM fact_invoice_lines il
  JOIN last_month lm ON il.invoice_date BETWEEN lm.sales_period_start AND lm.sales_period_end
  JOIN dim_customers cu ON cu.customer_id = il.customer_id
  GROUP BY cu.customer_id, cu.customer_name
)
SELECT lm.sales_month AS sales_month,
       lm.sales_period_start AS period_from,
       lm.sales_period_end AS period_to,
       (SELECT ROUND(SUM(sales_inr), 2) FROM customer_sales) AS net_sales_inr,
       cs.customer_name AS top_customer,
       ROUND(cs.sales_inr, 2) AS top_customer_sales_inr
FROM last_month lm
LEFT JOIN customer_sales cs ON TRUE
ORDER BY cs.sales_inr DESC
LIMIT 1;
```

Why: "last month" is worked out from TODAY (CURDATE()) in dim_calendar - never from the newest invoice and never by sorting sales_month, which is text ('Sep 2026' sorts after 'Mar 2027'). Last month = the sales month that ends the day before today's sales month starts: on 12-Oct-2026 today is in 'Oct 2026', so last month = 'Sep 2026' (21-Aug-2026 to 20-Sep-2026). For "this month" use the SQL of the example "What are our sales this month so far?" (only up to today). The answer states the month and its dates.
Expected: (28-Dec-2026) 1 row: Dec 2026 (21-Nov-2026 to 20-Dec-2026), net sales and top customer NULL - the data ends on 31-Oct-2026, so there are no invoices for that month: say so, never "0 sales".

## Q: What are our sales this month so far?

Also asked as: current month sales; this month's net sales; sales of the running month; how much did we sell this month; MTD (month to date) sales; sales so far this month; this month top customer.

```sql
WITH this_month AS (
  SELECT sales_month, sales_period_start, LEAST(sales_period_end, CURDATE()) AS so_far_to
  FROM dim_calendar
  WHERE full_date = CURDATE()
)
SELECT tm.sales_month AS sales_month,
       tm.sales_period_start AS period_from,
       tm.so_far_to AS period_to,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_so_far_inr,
       COUNT(DISTINCT CASE WHEN il.document_type = 'INVOICE' THEN il.invoice_number END) AS invoices_so_far
FROM this_month tm
LEFT JOIN fact_invoice_lines il ON il.invoice_date BETWEEN tm.sales_period_start AND tm.so_far_to
GROUP BY tm.sales_month, tm.sales_period_start, tm.so_far_to;
```

Why: this month is not over yet, so it counts only from its first day up to TODAY (CURDATE()) - never to the month's last day: data dated after today must not be counted. The answer says "so far" with both dates, e.g. "In sales month Nov 2026 so far (21-Oct-2026 to 27-Oct-2026) net sales were ...". For a top customer, a product or a split, keep the same dates (invoice_date BETWEEN period_from AND period_to).
Expected: (28-Dec-2026) 1 row: Jan 2027, 21-Dec-2026 to 28-Dec-2026: net sales NULL, 0 invoices - the data ends on 31-Oct-2026, so there is no data for this month yet: say so, never "0 sales".

## Q: Who are our new customers this month so far?

Also asked as: new customers this month; who is our new customer in this month; first-time buyers this month; how many new customers did we get this month; the biggest new customer this month; new customers month to date.

```sql
WITH this_month AS (
  SELECT sales_month, sales_period_start, LEAST(sales_period_end, CURDATE()) AS so_far_to
  FROM dim_calendar
  WHERE full_date = CURDATE()
),
first_invoice AS (
  SELECT il.customer_id, MIN(il.invoice_date) AS first_invoice_date
  FROM fact_invoice_lines il
  WHERE il.customer_id <> -1
  GROUP BY il.customer_id
),
month_sales AS (
  SELECT il.customer_id, SUM(il.net_taxable_value) AS sales_inr
  FROM fact_invoice_lines il
  JOIN this_month tm ON il.invoice_date BETWEEN tm.sales_period_start AND tm.so_far_to
  GROUP BY il.customer_id
)
SELECT tm.sales_month AS sales_month,
       tm.sales_period_start AS period_from,
       tm.so_far_to AS period_to,
       cu.customer_name,
       fi.first_invoice_date,
       ROUND(ms.sales_inr, 2) AS sales_so_far_inr,
       COUNT(*) OVER () AS new_customers,
       (SELECT MIN(d.invoice_date) FROM fact_invoice_lines d) AS invoice_history_starts
FROM this_month tm
JOIN first_invoice fi ON fi.first_invoice_date BETWEEN tm.sales_period_start AND tm.so_far_to
JOIN month_sales ms ON ms.customer_id = fi.customer_id
JOIN dim_customers cu ON cu.customer_id = fi.customer_id
ORDER BY ms.sales_inr DESC, cu.customer_name;
```

Why: this month is not over yet, so the month counts only up to TODAY (LEAST(sales_period_end, CURDATE())) - invoices dated after today must not be counted, neither as a first invoice nor as sales. A new customer = the customer's FIRST invoice line in the data falls in the period (see "How many new customers did we get in FY 2026-27"); the Unknown customer (-1) is not a customer. One row per new customer, the biggest sales first, with the count of all of them in new_customers (COUNT(*) OVER (), so it is right even when only the first 500 rows are shown). The answer says "so far" with both dates and that "first" is checked against all invoices since invoice_history_starts.
Expected: (28-Dec-2026) 0 rows: the data ends on 31-Oct-2026, so this sales month (Jan 2027) has no invoices yet - say so, never "no new customers".

## Q: Who were our new customers last month?

Also asked as: new customers in the previous month; first-time buyers last month; how many new customers did we get last month; the biggest new customer last month.

```sql
WITH last_month AS (
  SELECT p.sales_month, p.sales_period_start, p.sales_period_end
  FROM dim_calendar t
  JOIN dim_calendar p ON p.full_date = t.sales_period_start - INTERVAL 1 DAY
  WHERE t.full_date = CURDATE()
),
first_invoice AS (
  SELECT il.customer_id, MIN(il.invoice_date) AS first_invoice_date
  FROM fact_invoice_lines il
  WHERE il.customer_id <> -1
  GROUP BY il.customer_id
),
month_sales AS (
  SELECT il.customer_id, SUM(il.net_taxable_value) AS sales_inr
  FROM fact_invoice_lines il
  JOIN last_month lm ON il.invoice_date BETWEEN lm.sales_period_start AND lm.sales_period_end
  GROUP BY il.customer_id
)
SELECT lm.sales_month AS sales_month,
       lm.sales_period_start AS period_from,
       lm.sales_period_end AS period_to,
       cu.customer_name,
       fi.first_invoice_date,
       ROUND(ms.sales_inr, 2) AS sales_inr,
       COUNT(*) OVER () AS new_customers,
       (SELECT MIN(d.invoice_date) FROM fact_invoice_lines d) AS invoice_history_starts
FROM last_month lm
JOIN first_invoice fi ON fi.first_invoice_date BETWEEN lm.sales_period_start AND lm.sales_period_end
JOIN month_sales ms ON ms.customer_id = fi.customer_id
JOIN dim_customers cu ON cu.customer_id = fi.customer_id
ORDER BY ms.sales_inr DESC, cu.customer_name;
```

Why: "last month" is the sales month before today's one, worked out from CURDATE() in dim_calendar (as in "What were last month's sales"). It is over, so its whole period counts. A new customer = the customer's FIRST invoice line in the data falls in that month; one row per new customer, the biggest first, with the count of all of them in new_customers.
Expected: (28-Dec-2026) 0 rows: the data ends on 31-Oct-2026, so last month (sales month Dec 2026) has no invoices - say so, never "no new customers".

## Q: Show net sales month by month from Jan 2026 to Oct 2026.

Also asked as: monthly sales from Jan 2026 to Oct 2026; month by month sales between two months; month-wise net sales from Apr 2026 to Sep 2026 after credit and debit notes; monthly sales trend from one month to another; sales of each month in a range of months.

```sql
SELECT c.sales_month,
       c.sales_period_start AS period_start,
       c.sales_period_end AS period_end,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
WHERE c.sales_period_start >= (SELECT MIN(sales_period_start) FROM dim_calendar WHERE sales_month = 'Jan 2026')
  AND c.sales_period_end <= (SELECT MAX(sales_period_end) FROM dim_calendar WHERE sales_month = 'Oct 2026')
GROUP BY c.sales_month, c.sales_period_start, c.sales_period_end
ORDER BY c.sales_period_start;
```

Why: a range of named months is a range of sales months (21st to 20th), one row per sales month: 'Jan 2026' starts on 21-Dec-2025 and 'Oct 2026' ends on 20-Oct-2026. The first and last month are looked up by name (no date arithmetic). period_start / period_end are the sales month's own dates from dim_calendar - never MIN / MAX of the invoice dates. Order by sales_period_start, never by the month text. net_taxable_value already has credit notes negative and debit notes positive. Use calendar months (c.month_year) only when the user says "calendar month" or gives exact dates.
Expected: 10 rows - Jan 2026 133,555,201.50; Feb 2026 135,642,192.00; Mar 2026 155,618,782.00; Apr 2026 158,956,832.50; May 2026 132,119,684.30; Jun 2026 152,936,606.40; Jul 2026 133,258,255.00; Aug 2026 128,483,036.00; Sep 2026 140,406,422.73; Oct 2026 157,457,649.75; from Jan 2026 (21-Dec-2025 to 20-Jan-2026) to Oct 2026 (21-Sep-2026 to 20-Oct-2026); highest Apr 2026, lowest Aug 2026.

## Q: Which month had our highest sales ever, and which had the lowest?

Also asked as: best and worst month ever; our record sales month; the month with the lowest sales; highest and lowest monthly sales in all the data; peak sales month.

```sql
WITH bounds AS (
  SELECT MIN(invoice_date) AS data_from, LEAST(MAX(invoice_date), CURDATE()) AS data_to FROM fact_invoice_lines
),
months AS (
  SELECT c.sales_month, c.sales_period_start, c.sales_period_end,
         SUM(il.net_taxable_value) AS net_sales_inr
  FROM fact_invoice_lines il
  JOIN dim_calendar c ON c.date_id = il.invoice_date_id
  WHERE il.invoice_date <= CURDATE()
  GROUP BY c.sales_month, c.sales_period_start, c.sales_period_end
),
flagged AS (
  SELECT m.*,
         GREATEST(m.sales_period_start, b.data_from) AS data_from_in_month,
         LEAST(m.sales_period_end, b.data_to) AS data_to_in_month,
         CASE WHEN m.sales_period_start >= b.data_from AND m.sales_period_end <= b.data_to THEN 1 ELSE 0 END AS complete_month
  FROM months m
  CROSS JOIN bounds b
),
ranked AS (
  SELECT f.*,
         ROW_NUMBER() OVER (ORDER BY f.net_sales_inr DESC) AS high_no,
         ROW_NUMBER() OVER (ORDER BY f.net_sales_inr ASC) AS low_no,
         ROW_NUMBER() OVER (PARTITION BY f.complete_month ORDER BY f.net_sales_inr ASC) AS low_in_kind_no,
         COUNT(*) OVER () AS months_in_data
  FROM flagged f
)
SELECT CASE WHEN r.high_no = 1 THEN 'Highest month'
            WHEN r.low_no = 1 THEN 'Lowest month'
            ELSE 'Lowest complete month' END AS highlight,
       r.sales_month,
       r.sales_period_start AS period_start,
       r.sales_period_end AS period_end,
       r.data_from_in_month,
       r.data_to_in_month,
       CASE WHEN r.complete_month = 1 THEN 'complete' ELSE 'part month (data only from data_from_in_month to data_to_in_month)' END AS month_status,
       ROUND(r.net_sales_inr, 2) AS net_sales_inr,
       r.months_in_data
FROM ranked r
WHERE r.high_no = 1 OR r.low_no = 1 OR (r.complete_month = 1 AND r.low_in_kind_no = 1)
ORDER BY CASE WHEN r.high_no = 1 THEN 1 WHEN r.low_no = 1 THEN 2 ELSE 3 END;
```

Why: "ever" = every sales month in the data (a month is the sales month, 21st to 20th), net sales = SUM(net_taxable_value). ONE query: net sales per sales month, then ROW_NUMBER() from the top and from the bottom labels the rows in a `highlight` column - never two SELECTs glued with UNION ALL, where an ORDER BY / LIMIT without brackets sorts the whole result and loses one of the two months. The first and the last month of the data can be part months (the data starts on MIN(invoice_date) and ends on MAX(invoice_date)): month_status and data_from_in_month / data_to_in_month say so, and the lowest COMPLETE month is labelled too, so the answer says e.g. "lowest Apr 2024 (a part month: data only from 03-Apr-2024); the lowest complete month was May 2024".
Expected: 32 sales months: highest Apr 2026 (21-Mar-2026 to 20-Apr-2026) 158,956,832.50; lowest Apr 2024 47,075,226.50 (part month, data from 03-Apr-2024 to 20-Apr-2024); lowest complete month May 2024 (21-Apr-2024 to 20-May-2024) 94,760,207.00.

## Q: Which customers bought from us between Jan 2026 and Jun 2026 but have bought nothing since Oct 2026?

Also asked as: customers who bought in one period but not since a month; customers who bought earlier but have not bought since Oct 2026; bought in H1 but nothing after that; customers missing since a month.

```sql
WITH bounds AS (
  SELECT (SELECT MIN(sales_period_start) FROM dim_calendar WHERE sales_month = 'Jan 2026') AS bought_from,
         (SELECT MAX(sales_period_end) FROM dim_calendar WHERE sales_month = 'Jun 2026') AS bought_to,
         (SELECT MIN(sales_period_start) FROM dim_calendar WHERE sales_month = 'Oct 2026') AS nothing_since
),
per_customer AS (
  SELECT il.customer_id,
         SUM(CASE WHEN il.invoice_date BETWEEN b.bought_from AND b.bought_to THEN il.net_taxable_value ELSE 0 END) AS sales_in_period,
         SUM(il.document_type = 'INVOICE' AND il.invoice_date BETWEEN b.bought_from AND b.bought_to) AS invoices_in_period,
         SUM(il.document_type = 'INVOICE' AND il.invoice_date >= b.nothing_since) AS invoices_since,
         MAX(CASE WHEN il.document_type = 'INVOICE' THEN il.invoice_date END) AS last_invoice_date
  FROM fact_invoice_lines il
  CROSS JOIN bounds b
  WHERE il.customer_id <> -1
  GROUP BY il.customer_id
)
SELECT b.bought_from, b.bought_to, b.nothing_since AS no_invoice_on_or_after,
       cu.customer_name, pc.last_invoice_date,
       ROUND(pc.sales_in_period, 2) AS sales_in_period_inr,
       COUNT(*) OVER () AS matching_customers
FROM per_customer pc
JOIN dim_customers cu ON cu.customer_id = pc.customer_id
CROSS JOIN bounds b
WHERE pc.invoices_in_period > 0 AND pc.invoices_since = 0
ORDER BY pc.sales_in_period DESC;
```

Why: month names are sales months, looked up by name: "between Jan 2026 and Jun 2026" = 21-Dec-2025 to 20-Jun-2026; "nothing since Oct 2026" = no invoice on or after the FIRST day of Oct 2026 (21-Sep-2026) - October itself counts, so never compare with the month's last day. Buying = an INVOICE line; a later credit / debit note is not a purchase. The Unknown customer (-1) is not a customer and gets no row. The answer states the three dates and matching_customers.
Expected: 404 customers bought 21-Dec-2025 to 20-Jun-2026 and have no invoice on or after 21-Sep-2026; biggest Saraswati Fluid Power Private Limited 9,027,346.00 (last invoice 09-Sep-2026).

## Q: Which customers bought in FY 2024-25 but not in FY 2025-26?

Also asked as: customers who bought in one financial year but not in the next; customers of one FY missing in the next; customers we had in FY 2024-25 who did not buy in FY 2025-26; how many customers did not come back the next financial year.

```sql
WITH per_customer AS (
  SELECT il.customer_id,
         SUM(il.document_type = 'INVOICE' AND c.financial_year = '2425') AS invoices_fy2425,
         SUM(il.document_type = 'INVOICE' AND c.financial_year = '2526') AS invoices_fy2526,
         SUM(CASE WHEN c.financial_year = '2425' THEN il.net_taxable_value ELSE 0 END) AS sales_fy2425,
         MAX(CASE WHEN il.document_type = 'INVOICE' THEN il.invoice_date END) AS last_invoice_date
  FROM fact_invoice_lines il
  JOIN dim_calendar c ON c.date_id = il.invoice_date_id
  WHERE il.customer_id <> -1
  GROUP BY il.customer_id
)
SELECT (SELECT MIN(full_date) FROM dim_calendar WHERE financial_year = '2425') AS bought_fy_from,
       (SELECT MAX(full_date) FROM dim_calendar WHERE financial_year = '2425') AS bought_fy_to,
       (SELECT MIN(full_date) FROM dim_calendar WHERE financial_year = '2526') AS not_bought_fy_from,
       (SELECT MAX(full_date) FROM dim_calendar WHERE financial_year = '2526') AS not_bought_fy_to,
       cu.customer_name,
       pc.last_invoice_date,
       ROUND(pc.sales_fy2425, 2) AS sales_fy2425_inr,
       COUNT(*) OVER () AS matching_customers
FROM per_customer pc
JOIN dim_customers cu ON cu.customer_id = pc.customer_id
WHERE pc.invoices_fy2425 > 0 AND pc.invoices_fy2526 = 0
ORDER BY pc.sales_fy2425 DESC;
```

Why: a FY is filtered with dim_calendar.financial_year ('2425' = 01-Apr-2024 to 31-Mar-2025, '2526' = 01-Apr-2025 to 31-Mar-2026) through invoice_date_id - never build its dates from MIN(sales_period_start) / MAX(sales_period_end) WHERE financial_year = ...: that gives 21-Mar-2024 to 20-Apr-2025, a month too much at each end, and the two years overlap. The FY dates in the answer are MIN / MAX(full_date). Buying = an INVOICE line; a credit / debit note is not a purchase. The Unknown customer (-1) is not a customer and gets no row. last_invoice_date is the customer's newest invoice in all the data, so a date after the second FY shows the customer came back later. Biggest FY 2024-25 sales first; matching_customers is the count of all of them (also when only the first 500 rows are shown) - "how many" questions answer with it.
Expected: 70 customers bought in FY 2024-25 (01-Apr-2024 to 31-Mar-2025) and not in FY 2025-26 (01-Apr-2025 to 31-Mar-2026); biggest Matrix Tooling Limited 2,778,199.50 (last invoice 30-Nov-2024), then Prime Auto Components LLP 1,896,982.00 (last invoice 10-Aug-2026: came back later).

## Q: How many active customers did we invoice in Oct 2026?

Also asked as: active customers in Oct 2026; number of active customers who bought in a month; how many customers did we bill in a month; count of customers invoiced in a month (a "how many" question = this one count row; "which / list the customers" = one row per customer with COUNT(*) OVER () as the count).

```sql
SELECT MIN(c.sales_period_start) AS period_from,
       MAX(c.sales_period_end) AS period_to,
       COUNT(DISTINCT CASE WHEN il.customer_id <> -1 AND cu.is_active = 'Y' THEN il.customer_id END) AS active_customers_invoiced,
       COUNT(DISTINCT CASE WHEN il.customer_id <> -1 AND COALESCE(cu.is_active, 'N') <> 'Y' THEN il.customer_id END) AS inactive_customers_invoiced,
       COUNT(DISTINCT CASE WHEN il.customer_id <> -1 THEN il.customer_id END) AS customers_invoiced,
       ROUND(SUM(CASE WHEN il.customer_id <> -1 AND cu.is_active = 'Y' THEN il.net_taxable_value ELSE 0 END), 2) AS active_customers_invoiced_inr,
       ROUND(SUM(CASE WHEN il.customer_id = -1 THEN il.net_taxable_value ELSE 0 END), 2) AS unknown_customer_invoiced_inr,
       ROUND(SUM(il.net_taxable_value), 2) AS invoiced_inr,
       (SELECT COUNT(*) FROM dim_customers WHERE customer_id <> -1 AND is_active = 'Y') AS active_customers_in_master
FROM fact_invoice_lines il
JOIN dim_calendar c ON c.date_id = il.invoice_date_id
JOIN dim_customers cu ON cu.customer_id = il.customer_id
WHERE c.sales_month = 'Oct 2026'
  AND il.document_type = 'INVOICE';
```

Why: "how many customers" is a COUNT, answered by ONE summary row - never a list of the customers (a list is cut at 500 rows, so its length is not the count). A customer is counted once with COUNT(DISTINCT il.customer_id). Active = dim_customers.is_active = 'Y' (CHAR(1) 'Y' / 'N', NULL for sheet-only customers - never 1 / 0). Invoiced = the 'INVOICE' rows (a credit note is not a sale to count). A month name is the sales month: 'Oct 2026' = 21-Sep-2026 to 20-Oct-2026. The Unknown customer (-1) is not a customer: it is left out of the counts and its invoiced value is shown separately (unknown_customer_invoiced_inr). active_customers_in_master = all active customers in the customer master, bought or not, for "how many active customers do we have".
Expected: Oct 2026 (21-Sep-2026 to 20-Oct-2026): 302 active customers invoiced, 0 inactive, 302 customers in all (Unknown customer left out: 116,640.00); invoiced 157,974,419.00, of which active customers 157,857,779.00; 955 active customers in the master.

## Q: Which items had the biggest increase in stock value between 30-Jun-2026 and 31-Oct-2026?

Also asked as: stock value change per item between two stock reports; items whose stock grew the most; compare stock of two report dates; which items' inventory dropped the most (ORDER BY increase_inr ASC).

```sql
WITH v AS (
  SELECT sl.product_id,
         SUM(CASE WHEN sl.report_date = '2026-06-30' THEN sl.cumulative_value END) AS value_before,
         SUM(CASE WHEN sl.report_date = '2026-10-31' THEN sl.cumulative_value END) AS value_after
  FROM fact_stock_ledger sl
  JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
  WHERE t.movement_type = 'Closing balance' AND sl.report_date IN ('2026-06-30', '2026-10-31')
  GROUP BY sl.product_id
)
SELECT p.product_code, p.product_description,
       ROUND(v.value_before, 2) AS stock_value_before_inr,
       ROUND(v.value_after, 2) AS stock_value_after_inr,
       ROUND(v.value_after - v.value_before, 2) AS increase_inr,
       (SELECT COUNT(*) FROM v WHERE value_before IS NOT NULL AND value_after IS NOT NULL) AS items_in_both_reports,
       (SELECT COUNT(*) FROM v WHERE value_before IS NULL) AS items_only_in_newer_report,
       (SELECT COUNT(*) FROM v WHERE value_after IS NULL) AS items_only_in_older_report
FROM v
JOIN dim_products p ON p.product_id = v.product_id
WHERE v.value_before IS NOT NULL AND v.value_after IS NOT NULL
ORDER BY increase_inr DESC
LIMIT 5;
```

Why: stock on a date = the 'Closing balance' rows of that report. Only items in BOTH reports can be compared - an item can be missing from one report - so return items_in_both_reports and the items found in one report only, and the answer says e.g. "1,354 items are in both stock reports (9 are only in the 31-Oct-2026 report)".
Expected: 1,354 items in both reports, 9 only in the newer one, 0 only in the older one; biggest increase FG01656 Trochoid pump GX-280-1B 7.5kW from 1,030,511.09 to 2,957,311.59 (+1,926,800.50), then CO00045 (+1,872,051.38) and RM0135 (+1,295,335.91).

## Q: Which items were in stock on 31-Oct-2026 but had no sales between 01-May-2026 and 31-Oct-2026?

Also asked as: unsold stock; slow-moving or dead stock; items in stock with no sales; stock not sold since a date; non-moving inventory; finished goods in stock but not sold.

```sql
WITH stock AS (
  SELECT sl.product_id, sl.cumulative_qty, sl.cumulative_value, p.product_code, p.product_description, p.item_group
  FROM fact_stock_ledger sl
  JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
  JOIN dim_products p ON p.product_id = sl.product_id
  WHERE t.movement_type = 'Closing balance' AND sl.report_date = '2026-10-31'
    AND sl.cumulative_qty > 0 AND sl.product_id <> -1
),
unsold AS (
  SELECT st.product_id, st.cumulative_qty, st.cumulative_value, st.product_code, st.product_description, st.item_group
  FROM stock st
  WHERE NOT EXISTS (SELECT 1 FROM fact_invoice_lines il
                    WHERE il.product_id = st.product_id AND il.invoice_date BETWEEN '2026-05-01' AND '2026-10-31')
),
summary AS (
  SELECT (SELECT COUNT(*) FROM stock WHERE item_group = 'Finished goods') AS finished_goods_in_stock,
         (SELECT COUNT(*) FROM unsold WHERE item_group = 'Finished goods') AS finished_goods_without_sales,
         (SELECT COUNT(*) FROM unsold WHERE COALESCE(item_group, '') <> 'Finished goods') AS other_items_not_sold
)
SELECT sm.finished_goods_in_stock, sm.finished_goods_without_sales, sm.other_items_not_sold,
       sm.finished_goods_in_stock - sm.finished_goods_without_sales AS finished_goods_sold_in_period,
       CONCAT(CASE WHEN sm.finished_goods_without_sales = 0 THEN 'every finished good in stock was sold in the period'
                   ELSE 'the finished goods listed had no sales in the period' END,
              '; the ', sm.other_items_not_sold, ' other items in stock are raw materials, consumables and ',
              'capital items, which are not for sale') AS finished_goods_result,
       u.product_code, u.product_description, u.cumulative_qty AS stock_qty,
       ROUND(u.cumulative_value, 2) AS stock_value_inr
FROM summary sm
LEFT JOIN unsold u ON u.item_group = 'Finished goods'
ORDER BY u.cumulative_value DESC;
```

Why: only finished goods are sold - raw materials, consumables and capital items are never invoiced, so listing them as "unsold" is noise. The rows are the finished goods in stock with no invoice in the period (biggest stock value first); the summary columns always come back (one row with empty item columns when every finished good sold), so the answer can say e.g. "404 of the 420 finished goods in stock were sold in this period and 16 were not; the 793 other items in stock are raw materials, consumables and capital items, which are not for sale". finished_goods_sold_in_period and finished_goods_result say the same as a plain count and a sentence, so 0 without sales is never read as "no sales" (27-Oct: it was). Dates the user gives are exact dates.
Expected: 420 finished goods in stock on 31-Oct-2026: 404 sold and 16 without sales from 01-May-2026 (biggest FG01494 Hydraulic motor PR-304-1B 3.7kW, 366,971.43); 793 other items not sold.

## Q: Which finished goods have stock but no sales in the last 90 days, and what is that stock worth?

Also asked as: finished goods not sold in the last 90 days; value of unsold finished goods stock; dead stock of the last 3 months and its value; items in stock with no sales recently and how much they are worth (for another period change INTERVAL 90 DAY).

```sql
WITH latest AS (
  SELECT MAX(report_date) AS report_date FROM fact_stock_ledger
),
stock AS (
  SELECT sl.product_id, sl.report_date, sl.cumulative_qty, sl.cumulative_value, p.product_code, p.product_description
  FROM fact_stock_ledger sl
  JOIN latest l ON l.report_date = sl.report_date
  JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
  JOIN dim_products p ON p.product_id = sl.product_id
  WHERE t.movement_type = 'Closing balance'
    AND sl.cumulative_qty > 0
    AND p.item_group = 'Finished goods'
),
unsold AS (
  SELECT st.*
  FROM stock st
  WHERE NOT EXISTS (SELECT 1 FROM fact_invoice_lines il
                    WHERE il.product_id = st.product_id
                      AND il.document_type = 'INVOICE'
                      AND il.invoice_date BETWEEN st.report_date - INTERVAL 90 DAY AND st.report_date)
)
SELECT l.report_date,
       l.report_date - INTERVAL 90 DAY AS no_sales_from,
       (SELECT COUNT(*) FROM stock) AS finished_goods_in_stock,
       COUNT(u.product_id) OVER () AS items_without_sales,
       ROUND(COALESCE(SUM(u.cumulative_value) OVER (), 0), 2) AS total_stock_value_inr,
       u.product_code,
       u.product_description,
       u.cumulative_qty AS stock_qty,
       ROUND(u.cumulative_value, 2) AS stock_value_inr
FROM latest l
LEFT JOIN unsold u ON TRUE
ORDER BY u.cumulative_value DESC;
```

Why: stock is counted on the newest stock report ('Closing balance' rows of MAX(report_date)), so "the last 90 days" = the 90 days up to that report date (report_date - INTERVAL 90 DAY to report_date) - never today and never sales months. Only finished goods are sold, so only they are checked; no sales = no 'INVOICE' line of the item in those days (a credit note is not a sale). One row per item, biggest stock value first, and the totals come from SQL: items_without_sales (COUNT() OVER ()) and total_stock_value_inr (SUM() OVER ()) - "what is it worth" is that total, never added up from the rows by hand. The LEFT JOIN from the report keeps one row when every finished good sold (items_without_sales 0). For dates the user gives use the example "Which items were in stock on 31-Oct-2026 but had no sales between 01-May-2026 and 31-Oct-2026?". The answer names the report date and no_sales_from.
Expected: stock report 31-Oct-2026, no sales from 02-Aug-2026: 59 of 420 finished goods in stock, worth 8,684,233.42 in all; biggest FG01540 Hydraulic motor CP-117-1B 3.7kW 10 units 984,723.73, then FG02276 646,711.88.

## Q: How much of our net sales were invoices, credit notes and debit notes?

Also asked as: were credit notes deducted from sales; net sales = invoices minus credit notes plus debit notes; how much of the sales were credit notes or sales returns; check that net sales include the credit and debit notes; how much of a customer's, territory's or month's sales were credit notes (add that filter - a customer name with LIKE, grouped by the customer as the names rule says).

```sql
SELECT MIN(il.invoice_date) AS data_from,
       MAX(il.invoice_date) AS data_to,
       ROUND(SUM(CASE WHEN il.document_type = 'INVOICE' THEN il.net_taxable_value ELSE 0 END), 2) AS invoices_inr,
       ROUND(SUM(CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.taxable_value ELSE 0 END), 2) AS credit_notes_inr,
       ROUND(SUM(CASE WHEN il.document_type = 'DEBIT_NOTE' THEN il.net_taxable_value ELSE 0 END), 2) AS debit_notes_inr,
       ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr,
       COUNT(DISTINCT CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.note_number END) AS credit_note_count,
       COUNT(DISTINCT CASE WHEN il.document_type = 'DEBIT_NOTE' THEN il.note_number END) AS debit_note_count
FROM fact_invoice_lines il;
```

Why: net sales already include the notes - net_taxable_value is negative on credit notes and positive on debit notes - so net_sales_inr = invoices_inr - credit_notes_inr + debit_notes_inr (credit notes shown as a positive amount from taxable_value). ONE summary row answers "were the notes deducted?"; never list every customer for it (hundreds of rows, cut at 500). data_from / data_to say which dates the totals cover.
Expected: 03-Apr-2024 to 31-Oct-2026: net sales 3,735,443,855.31 = invoices 3,739,889,573.00 - credit notes 4,481,300.39 (75 notes) + debit notes 35,582.70 (4 notes).

## Q: What were credit notes as a percent of sales, month by month, for the last 6 months?

Also asked as: credit note value as a % of sales by month; sales returns as a percentage of invoices for the last 6 months; monthly credit note ratio; how big were the credit notes compared with sales each month (for the last 3 or 12 months change LIMIT 6).

```sql
WITH data_end AS (
  SELECT MAX(invoice_date) AS data_to FROM fact_invoice_lines
),
last6 AS (
  SELECT DISTINCT c.sales_month, c.sales_period_start, c.sales_period_end
  FROM dim_calendar c
  CROSS JOIN data_end d
  WHERE c.sales_period_end <= d.data_to
  ORDER BY c.sales_period_start DESC
  LIMIT 6
)
SELECT m.sales_month,
       m.sales_period_start AS period_start,
       m.sales_period_end AS period_end,
       ROUND(SUM(CASE WHEN il.document_type = 'INVOICE' THEN il.net_taxable_value ELSE 0 END), 2) AS invoices_inr,
       ROUND(SUM(CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.taxable_value ELSE 0 END), 2) AS credit_notes_inr,
       COUNT(DISTINCT CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.note_number END) AS credit_note_count,
       ROUND(SUM(CASE WHEN il.document_type = 'CREDIT_NOTE' THEN il.taxable_value ELSE 0 END)
             / NULLIF(SUM(CASE WHEN il.document_type = 'INVOICE' THEN il.net_taxable_value ELSE 0 END), 0) * 100, 2)
         AS credit_notes_pct_of_invoices,
       d.data_to
FROM last6 m
CROSS JOIN data_end d
LEFT JOIN fact_invoice_lines il ON il.invoice_date BETWEEN m.sales_period_start AND m.sales_period_end
GROUP BY m.sales_month, m.sales_period_start, m.sales_period_end, d.data_to
ORDER BY m.sales_period_start;
```

Why: "the last 6 months" in a month-by-month report = the last 6 COMPLETE sales months (21st to 20th) up to the end of the data: the newest sales months whose last day (sales_period_end) is on or before the newest invoice date, MAX(invoice_date) - worked out from the data, never from CURDATE() and never from fixed dates; the sales month the data ends in is not over (only part of it has invoices) and is left out. One row per sales month with its own dates, ordered by sales_period_start (never by the month text). Credit notes as a positive amount = SUM(taxable_value) of the 'CREDIT_NOTE' rows (= -SUM(net_taxable_value)); the percent = credit notes / invoiced value (the 'INVOICE' rows) x 100, calculated in SQL - credit_notes_pct_of_invoices is already a percent (0.33 = 0.33 %), never multiply it by 100. The answer names the months with their dates and says the data ends on data_to.
Expected: data to 31-Oct-2026, 6 rows May 2026 (21-Apr-2026 to 20-May-2026) to Oct 2026 (21-Sep-2026 to 20-Oct-2026): May 2026 4,320.00 of 132,106,403.00 = 0.00 %; Jun 2026 0.00 %; Jul 2026 0.02 %; Aug 2026 0.25 %; Sep 2026 0.01 %; Oct 2026 516,769.25 (6 notes) of 157,974,419.00 = 0.33 %.

## Q: Which dates does Q1 of FY 2026-27 cover?

Also asked as: dates of quarter 1 / Q2 / Q3 / Q4 of this FY; does a quarter use calendar dates or sales months; which quarter definition does the app use; is Q1 April to June or 21-Mar to 20-Jun (for Q2 use fiscal_quarter = 2 and the sales months Jul, Aug and Sep 2026; Q3 = Oct-Dec; Q4 = Jan-Mar 2027).

```sql
SELECT 'Q1 of FY 2026-27 (the quarter Manufacturing Intelligence uses)' AS quarter_meaning,
       MIN(c.full_date) AS period_from,
       MAX(c.full_date) AS period_to
FROM dim_calendar c
WHERE c.financial_year = '2627' AND c.fiscal_quarter = 1
UNION ALL
SELECT 'sales months Apr, May and Jun 2026', MIN(c.sales_period_start), MAX(c.sales_period_end)
FROM dim_calendar c
WHERE c.sales_month IN ('Apr 2026', 'May 2026', 'Jun 2026');
```

Why: Manufacturing Intelligence's quarter is the FY quarter by calendar dates (dim_calendar.fiscal_quarter: Q1 = 1-Apr to 30-Jun), and every answer about a quarter states its dates; the sales months of the same quarter start on the 21st, so they are shown next to it. A question about which dates a period covers is an SS Manufacturing data question - answer it from dim_calendar, never with NO_SQL.
Expected: Q1 of FY 2026-27 = 01-Apr-2026 to 30-Jun-2026 (used by Manufacturing Intelligence); sales months Apr-Jun 2026 = 21-Mar-2026 to 20-Jun-2026.

## Q: Which items are below their minimum inventory level right now?

Also asked as: items below minimum stock; items under the reorder level; which items need reordering; stock below the safety stock; items short of their minimum quantity.

```sql
WITH latest AS (
  SELECT MAX(report_date) AS report_date FROM fact_stock_ledger
),
stock AS (
  SELECT sl.product_id, sl.cumulative_qty AS stock_qty
  FROM fact_stock_ledger sl
  JOIN latest l ON l.report_date = sl.report_date
  JOIN dim_stock_movement_types t ON t.movement_type_id = sl.movement_type_id
  WHERE t.movement_type = 'Closing balance'
)
SELECT l.report_date,
       COUNT(p.product_id) AS items_with_a_minimum_set,
       COALESCE(SUM(COALESCE(s.stock_qty, 0) < p.minimum_inventory_qty), 0) AS items_below_minimum,
       GROUP_CONCAT(CASE WHEN COALESCE(s.stock_qty, 0) < p.minimum_inventory_qty THEN p.product_code END
                    ORDER BY p.product_code SEPARATOR ', ') AS items_below_minimum_codes
FROM latest l
LEFT JOIN dim_products p ON p.product_id <> -1 AND p.minimum_inventory_qty > 0
LEFT JOIN stock s ON s.product_id = p.product_id
GROUP BY l.report_date;
```

Why: the minimum level IS in the SS Manufacturing data: dim_products.minimum_inventory_qty, the minimum set in SAP, where 0 means no minimum is set for that item - never write a MISSING line for it. Compare it with the stock of the newest stock report ('Closing balance' rows; an item with no closing row has 0 stock). ONE summary row, also when nothing is below: items_with_a_minimum_set tells "no item has a minimum set in SAP" (0) apart from "every item is above its minimum". Always return report_date.
Expected: report 31-Oct-2026: 1,295 items with a minimum set, 284 below their minimum (CO00001, CO00006, CO00013 ...).

## Q: What will our sales be next month?

Also asked as: sales forecast for next month; expected / projected sales next month; how much will we sell next month (the whole company, in INR); revenue prediction for the coming month.

```sql
WITH f AS (
  SELECT sales_month, period_start, period_end, forecast_inr, low_inr, high_inr, forecast_units, mape_pct, model_name,
         data_to
  FROM ml_sales_forecast
  WHERE level = 'TOTAL'
  ORDER BY period_start
  LIMIT 1
)
SELECT f.sales_month,
       f.period_start,
       f.period_end,
       f.forecast_inr,
       f.low_inr,
       f.high_inr,
       f.forecast_units,
       f.mape_pct,
       f.model_name,
       f.data_to,
       (SELECT ROUND(SUM(il.net_taxable_value), 2) FROM fact_invoice_lines il
        WHERE il.invoice_date BETWEEN f.period_start AND LEAST(f.period_end, CURDATE())) AS actual_so_far_inr,
       (SELECT MAX(il.invoice_date) FROM fact_invoice_lines il
        WHERE il.invoice_date BETWEEN f.period_start AND LEAST(f.period_end, CURDATE())) AS actual_to
FROM f;
```

Why: a forecast is in the ML results (ml_sales_forecast, an estimate made by run_ml from the invoices up to data_to) - never NO_DATA. level = 'TOTAL' = the whole company; "next month" = the first forecast sales month (the sales month after the newest complete one in the data). The answer calls it a forecast and gives forecast_inr with its range (low_inr to high_inr: built for an 80 % target, not a guarantee - how often it held past actuals is in ml_forecast_coverage), the model's average error (mape_pct %), the sales month's dates and data_to. When that month has already started, its actual sales so far (actual_so_far_inr, invoices up to actual_to) are given next to the forecast - never added to it.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) sales month Nov 2026 (21-Oct-2026 to 20-Nov-2026): forecast 157,786,000 = about 15.8 Cr (range 13.4 - 18.2 Cr), 3,562 units, mape_pct 5.36; actual so far 50,208,908.00 (invoices up to 31-Oct-2026).

## Q: What are the sales forecasts for the next 3 months?

Also asked as: sales forecast for the next 3 sales months / next quarter; what will sales be in the coming months; forecast vs actual this month; the company's forecast for the next 6 months (LIMIT 6; the whole company); from this month to the next 4 months (LIMIT 5); next month only (LIMIT 1 OFFSET 1).

```sql
WITH actual AS (
  SELECT f.sales_month,
         ROUND(SUM(il.net_taxable_value), 2) AS actual_so_far_inr,
         MAX(il.invoice_date) AS actual_to
  FROM ml_sales_forecast f
  JOIN fact_invoice_lines il ON il.invoice_date BETWEEN f.period_start AND f.period_end
  WHERE f.level = 'TOTAL'
    AND il.invoice_date <= CURDATE()
  GROUP BY f.sales_month
)
SELECT f.sales_month,
       f.period_start,
       f.period_end,
       f.forecast_inr,
       f.low_inr,
       f.high_inr,
       f.forecast_units,
       f.mape_pct,
       f.data_to,
       a.actual_so_far_inr,
       a.actual_to,
       SUM(f.forecast_inr) OVER () AS forecast_inr_all_months
FROM (SELECT * FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 3) f
LEFT JOIN actual a ON a.sales_month = f.sales_month
ORDER BY f.period_start;
```

Why: the level 'TOTAL' rows are the 6 sales months after the data (Nov 2026 to Apr 2027). Months ahead count from TODAY's sales month (period_end >= CURDATE(); months already over left out): "next 3 months" = this month and the 2 after it. Another number: change the LIMIT; fewer rows than asked = not forecast - say so. One row per month with its range and the months added up (forecast_inr_all_months) - adding the forecast months is right when the answer names them. A forecast month that already has invoices (sales month Nov 2026: invoices of 21-31 Oct only) also gets its actual so far, in its own column - never added to forecast_inr.
Expected: (today 28-Dec-2026 = sales month Jan 2027, data to 31-Oct-2026) 3 rows, mape_pct 5.36 - Jan 2027 about 16.2 Cr (13.6 - 18.7); Feb 2027 about 16.5 Cr (13.7 - 19.3); Mar 2027 about 18.4 Cr (15.0 - 21.9); the 3 months about 51.1 Cr; no actual so far (NULL: no invoices after 31-Oct-2026). More months (LIMIT 5 or 6) add only Apr 2027 17.5 Cr: it is the last forecast month.

## Q: What will our total sales be in 2027?

Also asked as: sales of next year; total sales of 2027; forecast for the whole year; next 12 months forecast; full-year forecast.

```sql
SELECT f.sales_month, f.period_start, f.period_end,
       ROUND(f.forecast_inr, 2) AS forecast_inr,
       ROUND(f.low_inr, 2) AS low_inr,
       ROUND(f.high_inr, 2) AS high_inr,
       f.mape_pct, f.data_to,
       COUNT(*) OVER () AS forecast_months_in_period
FROM ml_sales_forecast f
WHERE f.level = 'TOTAL' AND f.period_end >= '2027-01-01' AND f.period_start <= '2027-12-31'
ORDER BY f.period_start;
```

Why: there are no actual sales after data_to (31-Oct-2026), and the forecast covers only the next 6 sales months (Nov 2026 to Apr 2027) - so a year question gets the forecast months INSIDE the year, one row per month, with range, accuracy and data_to, and forecast_months_in_period says how many. The answer names those months with their amounts and says the rest of the year is not forecast; never call those months the year's total, and the data date is data_to, never a period end.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 4 rows, mape_pct 5.36 - sales months Jan 2027 to Apr 2027 are forecast in 2027: Jan 2027 about 16.2 Cr (13.6 - 18.7); Feb 2027 about 16.5 Cr (13.7 - 19.3); Mar 2027 about 18.4 Cr (15.0 - 21.9); Apr 2027 about 17.5 Cr (14.0 - 20.9); May to Dec 2027 are not forecast and have no actual sales yet.

## Q: What is the sales forecast for March 2027?

Also asked as: predict sales for Mar 2027; expected sales in Feb 2027; how much will we sell in March 2027; sales of a future month; forecast for one month; and for Aug 2027? (change the sales_month).

```sql
SELECT f.sales_month,
       f.period_start,
       f.period_end,
       ROUND(f.forecast_inr, 2) AS forecast_inr,
       ROUND(f.low_inr, 2) AS low_inr,
       ROUND(f.high_inr, 2) AS high_inr,
       f.forecast_units,
       f.mape_pct,
       f.horizon_months,
       f.data_to
FROM ml_sales_forecast f
WHERE f.level = 'TOTAL' AND f.sales_month = 'Mar 2027'
ORDER BY f.period_start;
```

Why: a month after data_to (31-Oct-2026) has no actual sales - it is in the future, so it is answered from the forecast, never "no data". A month name is its sales month, written like 'Mar 2027' ('March 2027' = sales_month 'Mar 2027', 21-Feb-2027 to 20-Mar-2027). Company sales = level 'TOTAL'. One row per month asked (several months: sales_month IN (...)), with the range, mape_pct and data_to. No row = that month is not forecast (only Nov 2026 to Apr 2027 are; e.g. Aug 2027) - say so plainly.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 1 row: Mar 2027 (21-Feb-2027 to 20-Mar-2027) forecast 184,272,829 = about 18.4 Cr (range 15.0 - 21.9 Cr), 4,144 units, mape_pct 5.36, horizon 5 months. Aug 2027 gives no row: not forecast.

## Q: How often did the 80 % range hold the actual sales?

Also asked as: how reliable is the sales forecast range; can we trust the forecast; how confident can we be in the forecast; coverage of the forecast range; how often was the actual inside the range; is the 95 % range calibrated; confidence interval of the forecast (WHERE c.interval_pct = 95 for the 95 % range only); the same for products (c.level = 'PRODUCT', measure 'UNITS' or 'INR') or customers (c.level = 'CUSTOMER', measure 'INR').

```sql
SELECT c.level,
       c.measure,
       c.interval_pct,
       c.horizon_months,
       c.hits,
       c.tested,
       c.tested_months,
       c.coverage_pct,
       c.enough_data,
       c.coverage_before_pct,
       c.band_pct,
       c.width_factor,
       c.tested_from_month,
       c.tested_to_month,
       c.data_to
FROM ml_forecast_coverage c
WHERE c.level = 'TOTAL' AND c.measure = 'INR'
ORDER BY c.interval_pct, c.horizon_months;
```

Why: ml_forecast_coverage is the track record of the forecast's ranges in a rolling backtest (the model trained again for each past origin month on the months before it only; each tested forecast got its width from errors known before it was made). interval_pct is the TARGET of the range (80 = low_inr to high_inr, 95 = low_inr_95 to high_inr_95); hits of tested and coverage_pct are what was OBSERVED on past months. horizon_months 0 = all months ahead together, 1 to 6 = that many months ahead. coverage_pct NULL (enough_data 'N') = too few values tested: the answer gives hits of tested and says it is too few to give a percentage - it never works one out. The answer says "in the backtest the range held the actual in <hits> of <tested>", calls 80 % / 95 % the target, and never calls any of it a guarantee or an exact confidence of a future month. band_pct = the +/- % of the current TOTAL forecast per month ahead (width_factor is for PRODUCT / CUSTOMER rows). Company total in INR by default; one level and one measure at a time.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 14 rows, forecast months tested Jan 2026 to Oct 2026 (10 months). 80 % range, all months ahead: held 31 of 39 = 79 % (the old range before calibration: 74 %); per month ahead (1 to 6) too few to give a percentage: 9 of 10; 7 of 9; 6 of 8; 5 of 6; 2 of 4; 2 of 2; current width +/- 15.14 % (1 month ahead) to +/- 19.69 % (6 months ahead). 95 % range, all months ahead: held 33 of 36 = 92 % (forecast months Feb 2026 to Oct 2026); current width +/- 21.02 % to +/- 27.33 %.

## Q: What is the product demand forecast for the next 6 months?

Also asked as: demand forecast per calendar month; forecast demand in units for material planning; expected demand next month; demand plan for the next quarter; how many units should we plan to build.

```sql
SELECT d.forecast_month,
       d.month_start,
       d.month_end,
       d.months_ahead,
       COUNT(*) AS products,
       ROUND(SUM(d.forecast_units), 0) AS forecast_units,
       MAX(d.train_cutoff) AS train_cutoff,
       MAX(d.data_to) AS data_to
FROM ml_demand_forecast d
GROUP BY d.forecast_month, d.month_start, d.month_end, d.months_ahead
ORDER BY d.month_start;
```

Why: the product DEMAND forecast is ml_demand_forecast: units per finished product and CALENDAR month (month_start to month_end, 1st to last day), made for material planning from the invoices up to train_cutoff. It is not ml_sales_forecast (sales months 21st to 20th, also INR) - the two are never joined or added; the answer says "calendar month" and the dates. The company's demand of a month = SUM(forecast_units) over the products; low_units / high_units are per product and are NOT summed (the sum of the low ends is far too low, of the high ends far too high) - for one product add its low_units and high_units columns and a WHERE on product_code. It is an estimate: per product the demand is small and irregular, the accuracy is in ml_demand_models (period 'FINAL_TEST') and how often the ranges held in ml_demand_coverage.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026, train cutoff 31-Oct-2026) 6 rows, 1,201 products each: Nov 2026 (01-Nov-2026 to 30-Nov-2026) 3,573 units; Dec 2026 3,443; Jan 2027 3,587; Feb 2027 3,640; Mar 2027 3,687; Apr 2027 (01-Apr-2027 to 30-Apr-2027) 3,472.

## Q: Which customers will buy the most in the next quarter?

Also asked as: top 5 customers in the next 3 months; my top customer next month; forecast per customer; how much will Lotus Hydraulics buy in the next 6 months; customer-wise sales forecast; expected sales of customer X.

```sql
SELECT f.customer_id,
       f.customer_name,
       MIN(f.period_start) AS period_start,
       MAX(f.period_end) AS period_end,
       ROUND(SUM(f.forecast_inr), 2) AS forecast_inr,
       ROUND(SUM(f.low_inr), 2) AS low_inr,
       ROUND(SUM(f.high_inr), 2) AS high_inr,
       COUNT(*) AS forecast_months,
       MAX(f.mape_pct) AS mape_pct,
       MAX(f.data_to) AS data_to
FROM ml_sales_forecast f
JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 3) m ON m.sales_month = f.sales_month
WHERE f.level = 'CUSTOMER'
GROUP BY f.customer_id, f.customer_name
ORDER BY forecast_inr DESC
LIMIT 5;
```

Why: level 'CUSTOMER' has every customer that bought in the last 12 complete sales months, one row per customer and month, in INR (forecast_units is NULL: there is no unit forecast per customer). The months come from TODAY's sales month (m: LIMIT 3 = this month and the 2 after it; "next month" = LIMIT 1 OFFSET 1). Each customer's months are added up (SUM per customer), the answer names the months, and the range of one customer's months added up (low_inr to high_inr) is a wide, careful range. One named customer: WHERE f.customer_name LIKE '%Lotus Hydraulics%' with one row per month instead. mape_pct on CUSTOMER rows = the backtest error of all customers' 6-month totals - customers buy in jumps, so give it as "about X % average error per customer".
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 5 rows for 21-Dec-2026 to 20-Mar-2027 (sales months Jan to Mar 2027): Crescent Tech Industries Limited about 2.58 Cr (1.26 - 3.44); Sakura Pump Japan Co., Ltd. about 1.69 Cr (1.18 - 3.32); Tejas Metal Works Private Limited about 1.51 Cr (0.71 - 1.95); Coral Hydraulics Pvt Ltd about 1.33 Cr (0.87 - 1.71); Lotus Hydraulics Limited about 0.99 Cr (0.86 - 1.68); mape_pct 64.30.

## Q: What is the sales forecast for Procon Pump PR-317 next month?

Also asked as: forecast for product FG01116; how many units of this product will we sell next month / in the next 6 months; how much of this product will we sell (units and INR); product-wise sales forecast.

```sql
SELECT f.product_code,
       f.product_description,
       f.sales_month,
       f.period_start,
       f.period_end,
       f.forecast_units,
       f.low_units,
       f.high_units,
       f.forecast_inr,
       f.low_inr,
       f.high_inr,
       f.mape_pct,
       f.data_to,
       COUNT(*) OVER () AS matches
FROM ml_sales_forecast f
JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 1 OFFSET 1) m ON m.sales_month = f.sales_month
WHERE f.level = 'PRODUCT'
  AND (f.product_description LIKE '%Procon Pump PR-317%' OR f.product_code LIKE '%Procon Pump PR-317%')
ORDER BY f.forecast_units DESC;
```

Why: level 'PRODUCT' has every product sold in the last 12 complete sales months, one row per product and month (Nov 2026 to Apr 2027): units (forecast_units, low_units to high_units) and INR (forecast_inr = the units x the product's recent price). "Next month" = the month after TODAY's sales month (m: LIMIT 1 OFFSET 1); for the next N months use LIMIT N (from this month) and ORDER BY f.product_code, f.period_start. Match the typed name with LIKE on the description and the code, one row per product. No row = the product had no sale in the last 12 complete months, so it is not forecast - say so.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 1 row: FG01116 Procon Pump PR-317-3A 7.5kW (415V 50Hz), sales month Feb 2027: about 29 units (0 - 36), INR 4,201,484.47 = about 0.42 Cr (0.00 - 0.52 Cr). All 6 forecast months: Nov 2026 31; Dec 2026 33; Jan 2027 28; Feb 2027 29; Mar 2027 32; Apr 2027 31 units.

## Q: What are the top 2 products we will sell in the next 6 months?

Also asked as: next 6 month top 2 products can be sold; how many units will our top products sell in the next 6 months; best sellers next quarter; which products will sell the most next month; top 5 products by sales value in the next 6 months (rank by SUM(f.forecast_inr) then).

```sql
SELECT f.product_code,
       f.product_description,
       MIN(f.period_start) AS period_start,
       MAX(f.period_end) AS period_end,
       ROUND(SUM(f.forecast_units), 1) AS forecast_units,
       ROUND(SUM(f.low_units), 1) AS low_units,
       ROUND(SUM(f.high_units), 1) AS high_units,
       ROUND(SUM(f.forecast_inr), 2) AS forecast_inr,
       COUNT(*) AS forecast_months,
       MAX(f.data_to) AS data_to
FROM ml_sales_forecast f
JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 6) m ON m.sales_month = f.sales_month
WHERE f.level = 'PRODUCT'
GROUP BY f.product_code, f.product_description
ORDER BY forecast_units DESC
LIMIT 2;
```

Why: the ML forecast HAS units per product (level 'PRODUCT'): each product's units over the months asked = SUM(forecast_units) per product, ranked. The months come from TODAY's sales month (m: LIMIT 6 = this month and the 5 after it, as many as are forecast; "next quarter" = LIMIT 3; "next month" = LIMIT 1 OFFSET 1). "How many / sold / best sellers" ranks by units; "sales value / revenue / INR" by SUM(forecast_inr). The answer calls them the ML forecast, names the months, gives each product with its code, units and range - never actual past sales as the forecast.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 2 rows, 4 forecast months left (Jan to Apr 2027): FG02256 Coolant pump PR-550-2C 1.5kW about 275 units (143 - 353), INR 0.18 Cr; FG02485 Hydraulic motor HM-294-3A 1.5kW about 262 units (167 - 356), INR 0.12 Cr.

## Q: How many coolant pumps will we sell in the next 6 months?

Also asked as: how many coolant pumps will be sold in next 6 months; count / number / units / pieces / quantity of a product group (coolant pumps, hydraulic motors, Procon pumps ...) in the next 3 / 6 months; how many hydraulic motors should we produce next month; coolant pump sales forecast in rupees; category-wise forecast.

```sql
SELECT f.sales_month,
       f.period_start,
       f.period_end,
       ROUND(SUM(f.forecast_units), 1) AS forecast_units,
       ROUND(SUM(f.forecast_inr), 2) AS forecast_inr,
       COUNT(DISTINCT f.product_id) AS products_forecast,
       ROUND(SUM(SUM(f.forecast_units)) OVER (), 1) AS forecast_units_all_months,
       ROUND(SUM(SUM(f.forecast_inr)) OVER (), 2) AS forecast_inr_all_months,
       MAX(f.data_to) AS data_to
FROM ml_sales_forecast f
JOIN dim_products p ON p.product_id = f.product_id
JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 6) m ON m.sales_month = f.sales_month
WHERE f.level = 'PRODUCT'
  AND p.product_category LIKE '%coolant pump%'
GROUP BY f.sales_month, f.period_start, f.period_end
ORDER BY f.period_start;
```

Why: a product group = the SUM of its products' forecast rows (level 'PRODUCT' JOIN dim_products on product_id; match the user's words in the singular with LIKE: '%coolant pump%' finds 'Coolant pumps', not 'Coolant Units'; '%hydraulic motor%' finds 'Hydraulic motors'). One row per forecast month plus the months added up; products_forecast says how many products of the group are forecast (sold in the last 12 complete months). Give the units (and INR) as the ML forecast with the months. Do not add up low_units / high_units over many products - that is not a range of the group; give the forecast and the model's accuracy instead. Never use the 'TOTAL' rows (the whole company) for a group.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 4 rows, 156 coolant pump products: Jan 2027 about 452 units (2.02 Cr); Feb 2027 about 459 units (2.05 Cr); Mar 2027 about 540 units (2.31 Cr); Apr 2027 about 509 units (2.19 Cr); about 1,959 units in these 4 months (8.56 Cr) - Apr 2027 is the last forecast month, so 6 months ahead are not all forecast: say so. (Actual in the last 6 complete months, May to Oct 2026: 2,605 units.)

## Q: What is the sales forecast by state for the next quarter?

Also asked as: state-wise forecast; which state will buy the most next quarter; forecast for Maharashtra; export vs domestic forecast (dim_customers.country); forecast by customer group.

```sql
SELECT COALESCE(cu.state, cu.country, 'Unknown') AS state,
       MIN(f.period_start) AS period_start,
       MAX(f.period_end) AS period_end,
       ROUND(SUM(f.forecast_inr), 2) AS forecast_inr,
       COUNT(DISTINCT f.customer_id) AS customers_forecast,
       MAX(f.data_to) AS data_to
FROM ml_sales_forecast f
JOIN dim_customers cu ON cu.customer_id = f.customer_id
JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 3) m ON m.sales_month = f.sales_month
WHERE f.level = 'CUSTOMER'
GROUP BY COALESCE(cu.state, cu.country, 'Unknown')
ORDER BY forecast_inr DESC
LIMIT 10;
```

Why: a state, country or customer group = the SUM of its customers' forecast rows (level 'CUSTOMER' JOIN dim_customers on customer_id), in INR - there is no unit forecast per customer or state. These sums cover the customers that are forecast (bought in the last 12 complete months), so they add up to a little less than the 'TOTAL' forecast (which also has new customers) - say so when comparing. Do not add up low_inr / high_inr over many customers.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 10 rows, 21-Dec-2026 to 20-Mar-2027 (sales months Jan to Mar 2027): Maharashtra about 7.3 Cr; Karnataka about 6.5 Cr; Telangana about 6.4 Cr; Tamil Nadu about 4.3 Cr; Haryana about 4.2 Cr ... (customers abroad come under their own state or country, e.g. Japan 3.2 Cr).

## Q: How many units will Lotus Hydraulics buy next quarter?

Also asked as: how many pumps will customer X order in the next 3 months; units per customer next month; how many coolant pumps will Sakura Pump buy next quarter; quantity forecast of a customer or a state.

```sql
WITH data_end AS (
  SELECT MAX(invoice_date) AS data_to FROM fact_invoice_lines
),
months AS (
  SELECT DISTINCT c.sales_month, c.sales_period_start, c.sales_period_end
  FROM dim_calendar c
  CROSS JOIN data_end d
  WHERE c.sales_period_end <= d.data_to
  ORDER BY c.sales_period_start DESC
  LIMIT 6
),
named AS (
  SELECT cu.customer_id, cu.customer_name
  FROM dim_customers cu
  WHERE cu.customer_name LIKE '%Lotus Hydraulics%'
),
forecast AS (
  SELECT f.customer_id, ROUND(SUM(f.forecast_inr), 2) AS forecast_inr_next_3_months
  FROM ml_sales_forecast f
  JOIN named n ON n.customer_id = f.customer_id
  JOIN (SELECT sales_month FROM ml_sales_forecast WHERE level = 'TOTAL' AND period_end >= CURDATE() ORDER BY period_start LIMIT 3) m ON m.sales_month = f.sales_month
  WHERE f.level = 'CUSTOMER'
  GROUP BY f.customer_id
)
SELECT n.customer_id,
       n.customer_name,
       m.sales_month,
       m.sales_period_start AS period_start,
       m.sales_period_end AS period_end,
       ROUND(COALESCE(SUM(il.net_quantity), 0), 3) AS actual_units_sold,
       ROUND(COALESCE(SUM(il.net_taxable_value), 0), 2) AS actual_net_sales_inr,
       fc.forecast_inr_next_3_months,
       d.data_to,
       'no unit forecast per customer - units are ACTUAL past sales; the forecast is INR' AS forecast_note
FROM named n
CROSS JOIN months m
CROSS JOIN data_end d
LEFT JOIN forecast fc ON fc.customer_id = n.customer_id
LEFT JOIN fact_invoice_lines il ON il.customer_id = n.customer_id
  AND il.invoice_date BETWEEN m.sales_period_start AND m.sales_period_end
GROUP BY n.customer_id, n.customer_name, m.sales_month, m.sales_period_start, m.sales_period_end,
         fc.forecast_inr_next_3_months, d.data_to
ORDER BY n.customer_name, m.sales_period_start;
```

Why: customer forecasts (level 'CUSTOMER') are in INR only - there is NO forecast of units per customer or state, and none of one product for one customer. So the answer says plainly there is no unit forecast for a customer, gives the customer's INR forecast for the months asked (the ML forecast), and the ACTUAL units of the last 6 complete sales months labelled as past sales - never the past units as a forecast, never a product's forecast (all customers together) as this customer's. A typed name can match several customers: one row per customer and month (GROUP BY its id and name), each with its own forecast.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 6 rows - 1 customer matches: Lotus Hydraulics Limited (actual units May to Oct 2026: 72; 72; 116; 50; 143; 75; INR forecast for the next 3 months, Jan to Mar 2027, about 0.99 Cr).

## Q: Which customers might stop buying from us?

Also asked as: customers at risk; churn risk; which customers are we likely to lose; customers whose buying is dropping; at-risk customers.

```sql
SELECT r.customer_name,
       r.risk_score,
       r.risk_level,
       r.reason,
       r.last_invoice_date,
       r.days_since_last_invoice,
       r.sales_last_3m_inr,
       r.sales_prev_3m_inr,
       r.change_pct,
       r.lifetime_sales_inr,
       SUM(r.risk_level = 'High') OVER () AS high_risk_customers,
       (SELECT MAX(l.data_to) FROM ml_run_log l) AS data_to
FROM ml_customer_risk r
ORDER BY r.risk_score DESC, r.lifetime_sales_inr DESC
LIMIT 20;
```

Why: "might stop buying" is a prediction: the risk score of ml_customer_risk (0-100, an estimate from recency, frequency and the sales trend up to data_to), highest first, with the reason. high_risk_customers = how many customers are 'High' in all (not only the 20 rows). Not the same as "Which customers stopped buying from us?" (no invoice in the last 3 months - fact_invoice_lines).
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 77 High-risk customers (18 with risk 100.00); first Aurora Fluid Power Limited (risk 100.00, last invoice 19-Jun-2026, 134 days, lifetime 30,817,899.50), then Tejas Fabricators Pvt. Ltd. and Sunrise Fluid Power Pvt Ltd.

## Q: What customer groups do we have?

Also asked as: customer segments; kinds of customers by buying behaviour; group our customers; customer clusters; which segment is the biggest.

```sql
SELECT s.segment_no,
       s.segment_name,
       COUNT(*) AS customers,
       ROUND(SUM(s.sales_inr), 2) AS segment_sales_inr,
       ROUND(AVG(s.sales_inr), 2) AS avg_sales_per_customer_inr,
       ROUND(AVG(s.invoices), 1) AS avg_invoices,
       ROUND(AVG(s.recency_days), 0) AS avg_days_since_last_invoice
FROM ml_customer_segments s
GROUP BY s.segment_no, s.segment_name
ORDER BY segment_sales_inr DESC;
```

Why: customer groups by buying behaviour (how recently, how often, how much) are the segments of ml_customer_segments, found by a clustering model - one row per segment with its customers and sales. SAP's own customer_group ('Local Customer' / 'Foreign Customer', dim_customers) only when the user says local / foreign / SAP group. The customers of one segment: SELECT customer_name, sales_inr ... WHERE segment_name = '...'.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 5 groups: Big regular buyers 75 customers, 2,188,049,798.23; Regular buyers 256 customers, 1,001,201,570.88; Occasional buyers 322 customers, 383,867,960.70; Lapsed 97 customers, 81,960,403.00; New customers 215 customers, 80,238,482.50.

## Q: What should we suggest to a customer who buys FG00006?

Also asked as: what can we cross-sell with FG00006; what else do customers buy with FG00006; upsell for Coolant pump PR-543-2C; which products go with FG00006; what to offer with this product; recommendations for a product.

```sql
SELECT cs.product_code,
       cs.product_description,
       cs.suggestion_rank,
       cs.suggested_code,
       cs.suggested_description,
       COALESCE(cs.suggested_category, 'Not classified') AS suggested_category,
       cs.pair_invoices,
       cs.product_invoices,
       cs.confidence_pct,
       cs.lift,
       cs.evidence,
       cs.suggested_stock,
       cs.suggested_incoming,
       cs.stock_report_date,
       cs.data_to
FROM ml_cross_sell cs
WHERE cs.product_code = 'FG00006'
ORDER BY cs.suggestion_rank;
```

Why: the cross-sell suggestions of one product are the rows of ml_cross_sell with product_code = that product (the product bought, A), best first by suggestion_rank (1 to 5, ranked by rule_score). A name instead of a code: WHERE cs.product_description LIKE '%PR-543-2C%'. confidence_pct = of the invoices with FG00006, the % that also had the suggestion (ALREADY a percent: 5.00 = 5.00 %, never x 100); lift = how many times more often than by chance. Say whether each suggestion is 'strong' (5 or more invoices) or 'weak' (2 - 4), give its stock (stock report of stock_report_date) and call them products customers bought on the same invoice - purchase associations, not proven technical compatibility. The direction matters: these are the suggestions FOR FG00006, not the products that suggest it (suggested_code = 'FG00006').
Expected: (run of 28-Dec-2026, invoices 03-Apr-2024 to 31-Oct-2026, stock report 31-Oct-2026) 5 rows, all strong, FG00006 on 380 invoices: 1 FG00020 Trochoid pump VT-924-3A 2.2kW (19 invoices, confidence 5.00 %, lift 8.02, stock 10), 2 FG02434 Coolant pump PR-688-2C 0.4kW (15, 3.95 %, lift 6.73, stock 7 + 3 on order), 3 FG02595 Trochoid pump TX-312-1B 7.5kW (14, 3.68 %, 7.59), then 2 more.

## Q: Which products are bought together?

Also asked as: which products are bought together most often; products often bought together; strongest cross-sell rules; top product pairs; market basket; association rules; bundles we could offer.

```sql
WITH rules AS (
  SELECT cs.*,
         ROW_NUMBER() OVER (PARTITION BY LEAST(cs.product_code, cs.suggested_code),
                                         GREATEST(cs.product_code, cs.suggested_code)
                            ORDER BY cs.confidence_pct DESC) AS pair_row,
         COUNT(*) OVER () AS suggestion_rows,
         SUM(cs.evidence = 'strong') OVER () AS strong_suggestions
  FROM ml_cross_sell cs
)
SELECT r.product_code,
       r.product_description,
       r.suggested_code,
       r.suggested_description,
       r.pair_invoices,
       r.confidence_pct,
       r.lift,
       r.support_pct,
       r.evidence,
       r.suggested_stock,
       r.suggestion_rows,
       r.strong_suggestions,
       r.data_to
FROM rules r
WHERE r.pair_row = 1 AND r.evidence = 'strong'
ORDER BY r.pair_invoices DESC, r.lift DESC
LIMIT 10;
```

Why: ml_cross_sell has each pair in both directions (A -> B, B -> A), so each pair is kept once (the direction with the higher confidence), strong rules only (5+ invoices). Most often = most invoices with both (pair_invoices); support_pct and confidence_pct are ALREADY percents (0.6956 = 0.70 %, never x 100); lift above 1 = more often than by chance. Purchase associations, not proven compatibility. suggestion_rows / strong_suggestions = the whole table, not only the 10 shown.
Expected: (run of 28-Dec-2026) 10 rows of 2,553 suggestions (590 strong): first FG00580 with FG01116 on 96 invoices (confidence 30.38 %, lift 10.35).

## Q: What can we cross-sell to customers who buy coolant pumps?

Also asked as: cross-sell for coolant pumps; what do coolant pump buyers also buy; products to suggest with hydraulic motors / coolant units / Procon pumps; basket of a product category; upsell for a product group.

```sql
WITH pumps AS (
  SELECT cs.*
  FROM ml_cross_sell cs
  WHERE cs.product_category LIKE '%coolant pump%'
)
SELECT p.suggested_code,
       p.suggested_description,
       COALESCE(p.suggested_category, 'Not classified') AS suggested_category,
       COUNT(*) AS coolant_pumps_suggesting_it,
       SUM(p.pair_invoices) AS pair_invoices,
       ROUND(AVG(p.confidence_pct), 2) AS avg_confidence_pct,
       ROUND(AVG(p.lift), 2) AS avg_lift,
       SUM(p.evidence = 'strong') AS strong_rules,
       MAX(p.suggested_stock) AS suggested_stock,
       (SELECT COUNT(DISTINCT x.product_code) FROM pumps x) AS coolant_pumps_with_suggestions
FROM pumps p
GROUP BY p.suggested_code, p.suggested_description, p.suggested_category
ORDER BY coolant_pumps_suggesting_it DESC, pair_invoices DESC
LIMIT 10;
```

Why: a product group is the category of the product bought (product_category, the client classification; match the user's words in the singular with LIKE: '%coolant pump%' finds 'Coolant pumps', not 'Coolant Units'). Unclassified products (product_category NULL, e.g. FG00006) are not in the group - say so if the user names one. One row per suggested product: how many coolant pumps suggest it and on how many invoices in all (pair_invoices added up over those rules), with the average confidence and lift - never add confidence_pct or lift up. strong_rules = how many of those rules are strong; say when a suggestion rests mostly on weak rules (2 - 4 invoices). A suggestion may itself be a coolant pump.
Expected: (run of 28-Dec-2026) 10 rows, 120 coolant pumps have suggestions: first FG02256 Coolant pump PR-550-2C 1.5kW (Not classified) suggested for 19 coolant pumps on 110 invoices (avg confidence 20.24 %, 6 strong rules, stock 65), then FG00006 for 11 (1 strong rule).

## Q: For which products is FG00020 suggested?

Also asked as: which products lead to FG00020 being suggested; FG00020 is bought with which products; where does FG00020 come up as a cross-sell; who should we offer FG00020 to (by product).

```sql
SELECT cs.product_code,
       cs.product_description,
       COALESCE(cs.product_category, 'Not classified') AS product_category,
       cs.suggestion_rank,
       cs.suggested_code,
       cs.suggested_description,
       cs.pair_invoices,
       cs.product_invoices,
       cs.confidence_pct,
       cs.lift,
       cs.evidence,
       COUNT(*) OVER () AS products_suggesting_it
FROM ml_cross_sell cs
WHERE cs.suggested_code = 'FG00020'
ORDER BY cs.suggestion_rank, cs.rule_score DESC
LIMIT 20;
```

Why: the direction matters - the products that point TO FG00020 are the rows with suggested_code = 'FG00020' (the products bought, A), not product_code = 'FG00020' (that would be what to suggest WITH FG00020). Ordered by the rank FG00020 has in each product's list (1 = its best suggestion), then by rule_score. Name each product with its evidence: a weak rule (2 - 4 invoices, e.g. 2 invoices of 7) can have a very high confidence and lift only because the product is rare - say so.
Expected: (run of 28-Dec-2026) 6 products suggest FG00020 Trochoid pump VT-924-3A 2.2kW; 4 have it as their first suggestion: FG02434 Coolant pump PR-688-2C 0.4kW (22 invoices of 81, confidence 27.16 %, lift 43.59, strong), FG00790 (2 of 7, 28.57 %, weak), FG02169 (2 of 19, weak) and FG00006 (19 of 380, confidence 5.00 %, strong).

## Q: How many products have cross-sell suggestions?

Also asked as: how many products have suggestions; how many cross-sell rules are strong; how many suggestions are weak; how big is the cross-sell table; how many different products are suggested.

```sql
SELECT COUNT(DISTINCT cs.product_code) AS products_with_suggestions,
       COUNT(*) AS suggestions,
       SUM(cs.evidence = 'strong') AS strong_suggestions,
       SUM(cs.evidence = 'weak') AS weak_suggestions,
       COUNT(DISTINCT CASE WHEN cs.evidence = 'strong' THEN cs.product_code END) AS products_with_a_strong_suggestion,
       COUNT(DISTINCT cs.suggested_code) AS different_products_suggested,
       MIN(cs.data_from) AS data_from,
       MAX(cs.data_to) AS data_to,
       MAX(cs.stock_report_date) AS stock_report_date
FROM ml_cross_sell cs;
```

Why: one row per product bought and suggestion (at most 5 per product), so the products are COUNT(DISTINCT product_code) and the suggestions are the rows. evidence 'strong' = on 5 or more invoices together, 'weak' = 2 - 4 - most suggestions are weak, so the answer says how many are strong. Only suggestions with stock or on order (stock report of stock_report_date) are in the table; the invoices used are data_from to data_to.
Expected: (run of 28-Dec-2026) 835 products have suggestions; 2,553 suggestions: 590 strong and 1,963 weak; 252 products have at least one strong suggestion; 417 different products are suggested; invoices 03-Apr-2024 to 31-Oct-2026, stock report 31-Oct-2026.

## Q: How accurate are the cross-sell suggestions?

Also asked as: how good is the cross-sell model; hit rate of the suggestions; is cross-sell better than suggesting best sellers; how reliable are the product recommendations; backtest of the cross-sell rules; precision and recall of the suggestions.

```sql
SELECT b.method,
       b.used,
       b.cases,
       b.hit_rate_pct,
       b.precision_pct,
       b.recall_pct,
       b.products_with_rules,
       b.train_period,
       b.test_period
FROM ml_cross_sell_backtest b
ORDER BY b.used DESC;
```

Why: the cross-sell rules were learned on the older invoices (train_period) and checked on the invoices of the last 6 months (test_period): for every product on a test invoice with 2 or more products, were its 5 suggestions on that invoice? Hit Rate@5 = cases with at least one right suggestion, Precision@5 = the share of the 5 suggestions that were right, Recall@5 = the share of the other products on the invoice that were suggested (all ALREADY percents, never x 100). used = 'Y' is the method of ml_cross_sell; 'Best sellers (top 5)' (always suggest the 5 best-selling products) is the simple rule to beat - give both so the user sees the gain.
Expected: (run of 28-Dec-2026) 2 rows on 4,271 cases (760 products with rules), trained 03-Apr-2024 - 30-Apr-2026, tested 01-May-2026 - 31-Oct-2026: Cross-sell rules (top 5) Hit Rate@5 24.80 %, Precision@5 7.79 %, Recall@5 15.56 %; Best sellers (top 5) 14.21 %, 2.99 %, 6.95 %.

## Q: Which items will run out of stock soon?

Also asked as: which raw materials may run out; raw materials running out of stock soon; stock-out risk; materials at risk of running out; which materials are critical / high priority; items that will run short before a new order arrives.

```sql
WITH plan AS (
  SELECT r.*,
         SUM(r.risk_priority = 'Critical') OVER () AS critical_materials,
         SUM(r.risk_priority = 'High') OVER () AS high_materials,
         SUM(r.risk_priority = 'Medium') OVER () AS medium_materials,
         SUM(r.risk_priority = 'Low') OVER () AS low_materials,
         COUNT(*) OVER () AS raw_materials_planned
  FROM ml_reorder_plan r
)
SELECT p.material_code,
       p.material_description,
       p.risk_priority,
       p.report_date,
       p.current_stock,
       p.incoming_qty,
       p.forecast_qty_3m,
       p.stock_cover_days,
       p.runout_date,
       DATEDIFF(p.runout_date, CURDATE()) AS runout_days_from_today,
       p.lead_time_days,
       p.order_by_date,
       p.reorder_qty,
       p.critical_materials,
       p.high_materials,
       p.medium_materials,
       p.low_materials,
       p.raw_materials_planned
FROM plan p
WHERE p.risk_priority IN ('Critical', 'High', 'Medium')
ORDER BY p.priority_rank, p.stock_cover_days, p.material_code
LIMIT 50;
```

Why: the run-out estimate is made for RAW MATERIALS only, from the ML reorder plan (ml_reorder_plan, an estimate): the stock of the newest stock report (report_date) plus what is ordered from suppliers, used up at the ML forecast use of the next 3 months. Most urgent first: priority_rank (1 Critical = no stock, 2 High = runs out before a new order can arrive, 3 Medium = at or below the reorder point - order now), then the fewest days of stock (stock_cover_days). runout_date is counted from report_date, not today: runout_days_from_today < 0 = the date is already past - say the material would have run out by then unless new stock arrived; order_by_date before today = the order is already late. The counts are taken BEFORE the filter, so they hold for all the materials: the list is cut at 50, so the answer says e.g. "64 materials are High and 34 Medium (0 Critical); the 50 most urgent are shown", never "the full list", and names the 138 Low ones (run out within the lead time + 30 days) as the next to watch. Always say the report_date. Finished goods have no run-out estimate: their stock now is in fact_stock_ledger (see "How many items have zero stock right now?").
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) stock report 31-Oct-2026: 0 Critical, 64 High, 34 Medium, 138 Low of 465 raw materials; 50 rows; first RM0033 Cast iron housing blank 33 (stock 30, 11.2 days, runs out 11-Nov-2026 = runout_days_from_today -47 on 28-Dec-2026: already past; order_by_date 20-Oct-2026), then RM0451, RM0026, RM0003 Cover plate SUS304 type 3.

## Q: Which raw materials should we reorder first?

Also asked as: what to reorder now; what should we order; reorder list; purchase suggestions; recommended order quantities; which orders are late; what do we need to buy.

```sql
WITH plan AS (
  SELECT r.*,
         COUNT(*) OVER () AS materials_to_reorder,
         SUM(r.reorder_qty) OVER () AS total_reorder_qty,
         SUM(r.reorder_value) OVER () AS total_reorder_value_inr,
         SUM(r.order_by_date < CURDATE()) OVER () AS orders_already_late
  FROM ml_reorder_plan r
  WHERE r.reorder_qty > 0
)
SELECT p.material_code,
       p.material_description,
       p.risk_priority,
       p.report_date,
       p.stock_position,
       p.reorder_point,
       p.reorder_qty,
       p.unit_cost,
       p.reorder_value,
       p.runout_date,
       p.lead_time_days,
       p.order_by_date,
       GREATEST(DATEDIFF(CURDATE(), p.order_by_date), 0) AS days_past_order_by_date,
       p.materials_to_reorder,
       p.total_reorder_qty,
       p.total_reorder_value_inr,
       p.orders_already_late
FROM plan p
ORDER BY p.priority_rank, p.order_by_date, p.stock_cover_days, p.material_code
LIMIT 20;
```

Why: the recommended order of each raw material is ml_reorder_plan.reorder_qty (> 0 only when the stock position is at or below the reorder point; it fills up to order_up_to_level) and its value reorder_value = reorder_qty x unit_cost (INR). Most urgent first: priority_rank, then the earliest order_by_date (the last day an order arrives before the run-out; before today = already late, days_past_order_by_date). The totals (materials_to_reorder, total_reorder_qty, total_reorder_value_inr, orders_already_late) are of ALL the materials to reorder, not only the 20 rows shown. These are model recommendations (estimates), not purchase orders - say the report_date of the stock used.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 98 materials to reorder, 11,019 units, INR 37,378,240.00, all 98 order_by_dates already past on 28-Dec-2026; first RM0021 Cast iron housing blank 21 (High, reorder 207 x 2,500.00 = 517,500.00, order by 13-Oct-2026 = 76 days late), then RM0452, RM0278, RM0419.

## Q: What is the total reorder value and quantity by priority?

Also asked as: how much do we need to spend on raw materials; total reorder value; how many units to reorder; reorder budget; reorder value of the high priority materials; how many materials are critical / high / medium / low / adequate.

```sql
WITH priorities AS (
  SELECT 1 AS priority_rank, 'Critical' AS risk_priority
  UNION ALL SELECT 2, 'High'
  UNION ALL SELECT 3, 'Medium'
  UNION ALL SELECT 4, 'Low'
  UNION ALL SELECT 5, 'Adequate'
)
SELECT p.risk_priority,
       COUNT(r.material_code) AS raw_materials,
       COALESCE(SUM(r.reorder_qty > 0), 0) AS materials_to_reorder,
       ROUND(COALESCE(SUM(r.reorder_qty), 0), 0) AS reorder_qty,
       ROUND(COALESCE(SUM(r.reorder_value), 0), 2) AS reorder_value_inr,
       ROUND(SUM(COALESCE(SUM(r.reorder_qty), 0)) OVER (), 0) AS total_reorder_qty,
       ROUND(SUM(COALESCE(SUM(r.reorder_value), 0)) OVER (), 2) AS total_reorder_value_inr,
       (SELECT MAX(x.report_date) FROM ml_reorder_plan x) AS report_date
FROM priorities p
LEFT JOIN ml_reorder_plan r ON r.risk_priority = p.risk_priority
GROUP BY p.priority_rank, p.risk_priority
ORDER BY p.priority_rank;
```

Why: one row per priority of ml_reorder_plan, ALL five priorities also when one has no material (Critical 0 is an answer, not missing data), with the totals of all priorities in their own columns. Adding reorder_qty and reorder_value up over materials is right (they are recommended order amounts); only Critical / High / Medium materials have a reorder_qty (Low and Adequate are above their reorder point). reorder_value is at the item master price (unit_cost) in INR. Say the report_date.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 5 rows: Critical 0; High 64 materials, 8,117 units, 28,861,870.00; Medium 34 materials, 2,902 units, 8,516,370.00; Low 138 and Adequate 229 with nothing to reorder; total 11,019 units, INR 37,378,240.00; report 31-Oct-2026.

## Q: When will RM0021 run out of stock?

Also asked as: days of stock left for RM0021; how long will the stock of Cast iron housing blank 21 last; stock cover of a raw material; run-out date of a material; when must we order RM0021; reorder point and safety stock of RM0021.

```sql
SELECT r.material_code,
       r.material_description,
       r.risk_priority,
       r.report_date,
       r.current_stock,
       r.incoming_qty,
       r.stock_position,
       r.forecast_months,
       r.forecast_qty_3m,
       r.avg_daily_demand,
       r.stock_cover_days,
       r.runout_date,
       DATEDIFF(r.runout_date, CURDATE()) AS runout_days_from_today,
       r.lead_time_days,
       r.order_by_date,
       r.safety_stock,
       r.reorder_point,
       r.reorder_qty,
       r.reorder_value
FROM ml_reorder_plan r
WHERE r.material_code = 'RM0021';
```

Why: one raw material's row of ml_reorder_plan: stock_cover_days = days the stock position (stock of the report + incoming) lasts at the forecast daily use (avg_daily_demand); runout_date = report_date + those days, counted from report_date, not today (runout_days_from_today < 0 = already past: it would have run out by then unless new stock arrived); order_by_date = runout_date - lead_time_days. A material named by its description: WHERE r.material_description = 'Cast iron housing blank 21' (LIKE '%housing blank 21%' also matches 210-219: one row per match). A finished-goods code (FG...) has no row: there is no run-out estimate for finished goods - give its stock from the newest stock report (fact_stock_ledger) instead.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 1 row: RM0021 Cast iron housing blank 21, High; stock 48 on 31-Oct-2026, nothing incoming; forecast use Nov 2026 - Jan 2027 364.093 (3.99 a day); 12.0 days, runs out 12-Nov-2026 (-46 days on 28-Dec-2026: already past); lead time 30 days, order by 13-Oct-2026; safety stock 15, reorder point 135; reorder 207 units = 517,500.00.

## Q: How much raw material will we use in the next 3 months?

Also asked as: raw-material use forecast; raw-material demand next quarter; material consumption forecast per month; how much raw material will production need; forecast raw-material requirement in units and value.

```sql
SELECT f.forecast_month,
       f.month_start,
       f.month_end,
       COUNT(*) AS raw_materials,
       ROUND(SUM(f.forecast_qty), 0) AS forecast_use_qty,
       ROUND(SUM(f.forecast_qty * p.unit_cost), 2) AS forecast_use_value_inr,
       ROUND(SUM(SUM(f.forecast_qty)) OVER (), 0) AS forecast_use_qty_3_months,
       ROUND(SUM(SUM(f.forecast_qty * p.unit_cost)) OVER (), 2) AS forecast_use_value_inr_3_months,
       MIN(f.data_to) AS stock_report_date,
       (SELECT m.model FROM ml_material_models m WHERE m.chosen = 'Y') AS model,
       (SELECT m.wape_pct FROM ml_material_models m WHERE m.chosen = 'Y') AS model_wape_pct
FROM ml_material_forecast f
JOIN ml_reorder_plan p ON p.material_code = f.material_code
GROUP BY f.forecast_month, f.month_start, f.month_end
ORDER BY f.month_start;
```

Why: ml_material_forecast holds the ML forecast use (quantity issued to production) of every raw material for the next 3 CALENDAR months (months_ahead 1-3, after the newest stock report) - not sales months. Adding forecast_qty up over materials and months is right; low_qty / high_qty are NEVER added up over many materials (that is no range of the total) - give the total with the model's backtest error (model_wape_pct) instead. The value is at the item master price (unit_cost of ml_reorder_plan), INR. Months are ordered by month_start (never by the month name, which sorts alphabetically). Raw materials are never in ml_sales_forecast (that is finished-goods sales).
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 3 rows, 465 materials each: Nov 2026 39,042 units (108,905,690.33); Dec 2026 38,140 units (106,691,702.92); Jan 2027 36,679 units (102,649,087.14); 3 months 113,861 units, 318,246,480.39; Gradient Boosting, WAPE 10.43 %.

## Q: What is the use forecast of RM0021 for the next 3 months?

Also asked as: forecast of a raw material per month; how much RM0021 will we use in Nov 2026 / next month; expected consumption of Cast iron housing blank 21; raw-material forecast with its range.

```sql
SELECT f.material_code,
       f.material_description,
       f.forecast_month,
       f.month_start,
       f.month_end,
       f.forecast_qty,
       f.low_qty,
       f.high_qty,
       SUM(f.forecast_qty) OVER (PARTITION BY f.material_code) AS forecast_qty_3_months,
       f.model,
       f.data_to AS stock_report_date
FROM ml_material_forecast f
WHERE f.material_code = 'RM0021'
ORDER BY f.month_start;
```

Why: one raw material's forecast use per calendar month (ml_material_forecast) with its 80 % range (low_qty to high_qty: for ONE material and ONE month the range is right; its 3-month total has no range). "Next month" = months_ahead = 1 (WHERE f.months_ahead = 1). A finished-goods product's forecast is ml_sales_forecast (level 'PRODUCT'), never this table.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 3 rows: RM0021 Nov 2026 122.739 (110.585 to 149.734); Dec 2026 123.163 (103.119 to 141.268); Jan 2027 118.192 (101.485 to 135.063); 364.094 in the 3 months; Gradient Boosting.

## Q: What is the raw-material use forecast by material type?

Also asked as: forecast use of cast iron housing blanks; raw-material demand per material type; which kind of raw material will we use most; forecast of shafts / rotors / casings / cover plates.

```sql
WITH by_type AS (
  SELECT f.material_type,
         f.forecast_month,
         f.month_start,
         COUNT(*) AS raw_materials,
         SUM(f.forecast_qty) AS forecast_use_qty
  FROM ml_material_forecast f
  GROUP BY f.material_type, f.forecast_month, f.month_start
)
SELECT b.material_type,
       b.forecast_month,
       b.month_start,
       b.raw_materials,
       ROUND(b.forecast_use_qty, 0) AS forecast_use_qty,
       ROUND(SUM(b.forecast_use_qty) OVER (PARTITION BY b.material_type), 0) AS type_forecast_use_qty_3_months
FROM by_type b
ORDER BY type_forecast_use_qty_3_months DESC, b.material_type, b.month_start;
```

Why: material_type is the description without its number ('Cast iron housing blank', 'Shaft FC200', 'Rotor ADC12' ...) - the way to group raw materials. One row per type and month (SUM of forecast_qty), with the type's 3-month total in its own column; months by month_start. One type only: WHERE f.material_type = 'Shaft FC200' (or LIKE '%Shaft%' for every shaft type). Never add low_qty / high_qty up for a type.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 30 rows (10 types x 3 months); Cast iron housing blank 450 materials: Nov 2026 37,675; Dec 2026 36,811; Jan 2027 35,407 (109,893 in 3 months); then Shaft FC200 (2 materials, 625).

## Q: Which model was chosen for the raw-material use forecast?

Also asked as: how accurate is the raw-material forecast; raw-material model comparison; which algorithm forecasts raw-material use; WAPE of the reorder plan models; was machine learning better than a simple average.

```sql
SELECT m.model,
       m.chosen,
       m.wape_pct,
       m.mae,
       m.total_error_pct,
       m.actual_units,
       m.predicted_units,
       m.test_months,
       m.run_at
FROM ml_material_models m
ORDER BY m.wape_pct, m.mae;
```

Why: ml_material_models compares the models of the raw-material use forecast on the last 3 complete months held back (test_months): the lowest WAPE wins (chosen = 'Y') and makes ml_material_forecast and ml_reorder_plan. wape_pct and total_error_pct are ALREADY percentages (10.43 = 10.43 %); total_error_pct below 0 = the forecast was too low. 'Average of the last 6 months' is the simple rule the models must beat. The sales forecast's accuracy is ml_sales_forecast.mape_pct - a different model.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 4 rows, test months Aug 2026 - Oct 2026: Gradient Boosting WAPE 10.43 % (chosen 'Y'); Random Forest 10.81 %; Extra Trees 10.89 %; Average of the last 6 months 11.58 %; actual use 107,415 units.

## Q: Show two line charts: the last 6 months' sales and last month's sales day by day

Also asked as: create 2 line charts, one for the last 6 months sales and another for last month day-wise sales; two charts in one answer; one graph of monthly sales and another of daily sales; a chart for each of two periods.

```sql
WITH data_end AS (
  SELECT MAX(invoice_date) AS data_to FROM fact_invoice_lines
),
last6 AS (
  SELECT DISTINCT c.sales_month, c.sales_period_start, c.sales_period_end
  FROM dim_calendar c
  CROSS JOIN data_end d
  WHERE c.sales_period_end <= d.data_to
  ORDER BY c.sales_period_start DESC
  LIMIT 6
),
last_month AS (
  SELECT p.sales_month, p.sales_period_start, p.sales_period_end
  FROM dim_calendar t
  JOIN dim_calendar p ON p.full_date = t.sales_period_start - INTERVAL 1 DAY
  WHERE t.full_date = CURDATE()
),
last_month_days AS (
  SELECT lm.sales_month, c.full_date
  FROM last_month lm
  CROSS JOIN data_end d
  JOIN dim_calendar c ON c.full_date BETWEEN lm.sales_period_start AND LEAST(lm.sales_period_end, d.data_to)
)
SELECT 'last 6 months' AS series,
       m.sales_month AS label,
       m.sales_period_start AS period_start,
       m.sales_period_end AS period_end,
       ROUND(COALESCE(SUM(il.net_taxable_value), 0), 2) AS net_sales_inr
FROM last6 m
LEFT JOIN fact_invoice_lines il ON il.invoice_date BETWEEN m.sales_period_start AND m.sales_period_end
GROUP BY m.sales_month, m.sales_period_start, m.sales_period_end
UNION ALL
SELECT CONCAT('last month by day (', md.sales_month, ')'),
       DATE_FORMAT(md.full_date, '%Y-%m-%d'),
       md.full_date,
       md.full_date,
       ROUND(COALESCE(SUM(il.net_taxable_value), 0), 2)
FROM last_month_days md
LEFT JOIN fact_invoice_lines il ON il.invoice_date = md.full_date
GROUP BY md.sales_month, md.full_date
ORDER BY series, period_start;
```

Why: two (or more) charts in one question = ONE result with ONE value column for all the charts (UNION ALL of the parts), the chart's name in a `series` column and a `label` that differs on every row of a chart - here the sales month for one chart and the invoice date (YYYY-MM-DD) for the other - never one value column per chart (net_sales_inr for one, daily_sales_inr for the other, half empty) and never the month name repeated on the daily rows. The page draws one chart per series; the CHART line names those columns: "CHART: line | value: net_sales_inr | label: label | series: series". "The last 6 months" = the last 6 COMPLETE sales months (21st to 20th) up to the data end, MAX(invoice_date); "last month" = the sales month before today's (CURDATE()), as in "What were last month's sales" - its days run only up to the data end, and days without invoices show 0 (dim_calendar days, LEFT JOIN). The whole union is sorted by series and period_start (no LIMIT, so no part is cut); a part with its own ORDER BY / LIMIT goes in parentheses. The answer names both periods with their dates and says the data ends on the last day shown.
Expected: (28-Dec-2026, data to 31-Oct-2026) 6 rows: 'last 6 months' May 2026 132,119,684.30; Jun 2026 152,936,606.40; Jul 2026 133,258,255.00; Aug 2026 128,483,036.00; Sep 2026 140,406,422.73; Oct 2026 157,457,649.75; no rows for 'last month by day' - last month (Dec 2026) starts after the data ends on 31-Oct-2026, so the second chart has nothing to show: say so. When the data reaches into last month, that chart gets one row per day (label = the date, 0 on days without invoices).

## Q: Which machines showed signs of a problem and what were they producing?

Also asked as: which machines showed tool wear in October; what was machine MC02 producing when it flagged a fault; which machine is overheating; machine health; predictive maintenance alerts per machine and product.

```sql
SELECT m.machine_id,
       m.machine_name,
       r.product_code,
       r.product_description,
       COUNT(DISTINCT s.run_id) AS flagged_runs,
       SUM(s.predicted_failure_type = 'Tool Wear Failure') AS tool_wear_readings,
       SUM(s.predicted_failure_type = 'Heat Dissipation Failure') AS heat_dissipation_readings,
       SUM(s.predicted_failure_type = 'Power Failure') AS power_readings,
       SUM(s.predicted_failure_type = 'Overstrain Failure') AS overstrain_readings,
       MIN(s.reading_time) AS first_flag_time,
       MAX(s.reading_time) AS last_flag_time,
       MAX(s.fault_probability) AS max_fault_probability
FROM ml_maintenance_scores s
JOIN sim_production_runs r ON r.run_id = s.run_id
JOIN sim_machines m ON m.machine_id = s.machine_id
WHERE s.flagged = 'Y'
GROUP BY m.machine_id, m.machine_name, r.product_code, r.product_description
ORDER BY m.machine_id, flagged_runs DESC, r.product_code;
```

Why: the machine data is SIMULATED (the answer does not say so). flagged = 'Y' = the model judged a reading a fault; the run (sim_production_runs) gives the real product made (product_code -> dim_products). The fault types: 'Tool Wear Failure', 'Heat Dissipation Failure', 'Power Failure', 'Overstrain Failure'. One fault type only: WHERE s.predicted_failure_type = 'Tool Wear Failure'; one machine: m.machine_id = 'MC02'; a month: s.reading_time >= '2026-10-01' AND s.reading_time < '2026-11-01'. The model judges readings; it does not forecast breakdowns.
Expected: (run of 28-Dec-2026, data to 31-Oct-2026) 12 rows, every machine (MC01 - MC04) with all 3 products (FG00006 Coolant pump PR-543-2C 2.2kW, FG01656 Trochoid pump GX-280-1B 7.5kW and FG01116 Procon Pump PR-317-3A 7.5kW); one row per machine and product with its flagged runs, the readings per fault type and the first / last flag time, e.g. MC01 FG00006: 19 flagged runs, 11 tool wear, 26 heat dissipation, 22 power and 41 overstrain readings.

## Q: How accurate is the predictive maintenance model?

Also asked as: how good is the machine health model; how many faults did the maintenance model catch or miss; how often does it flag normal readings; tool wear recall; heat dissipation recall.

```sql
SELECT mm.model,
       mm.chosen,
       mm.train_runs,
       mm.test_runs,
       mm.test_readings,
       mm.accuracy_pct,
       mm.tool_wear_caught,
       mm.tool_wear_missed,
       mm.tool_wear_recall_pct,
       mm.heat_dissipation_caught,
       mm.heat_dissipation_missed,
       mm.heat_dissipation_recall_pct,
       mm.power_caught,
       mm.power_missed,
       mm.power_recall_pct,
       mm.overstrain_caught,
       mm.overstrain_missed,
       mm.overstrain_recall_pct,
       mm.normal_readings,
       mm.false_flags,
       mm.false_flag_pct,
       mm.fault_runs,
       mm.fault_runs_caught,
       mm.run_at
FROM ml_maintenance_models mm
ORDER BY mm.chosen DESC, mm.model;
```

Why: the model was tested on whole runs it never saw (test_runs) of the SIMULATED machine data (the answer does not say so): fault readings caught / missed per fault type, normal readings wrongly flagged (false_flag_pct) and accuracy - all _pct ALREADY percents.
Expected: (run of 28-Dec-2026) Random Forest, 64 runs trained, 20 held out (960 readings): accuracy 99.79 %; tool wear 17 caught, 1 missed (94.44 %); heat dissipation 13 caught, 0 missed (100.00 %); power 15 caught, 0 missed (100.00 %); overstrain 21 caught, 0 missed (100.00 %); 1 of 893 normal readings flagged (0.11 %); 12 of 12 fault runs caught.