# SS Manufacturing business rules for ss_gold

How SS Manufacturing counts things, and which ss_gold tables and columns give the right number.
Every rule names the exact tables and columns to use. Amounts are INR unless a rule says otherwise.

## Financial year (FY) - 1 April to 31 March, written '2627'

- SS Manufacturing's financial year runs from 1-Apr to 31-Mar. FY 2026-27 = 01-Apr-2026 to 31-Mar-2027.
- It is stored as `dim_calendar.financial_year` = '2627' (label `dim_calendar.financial_year_label` = 'FY 2026-27'). FY 2025-26 = '2526', FY 2024-25 = '2425'.
- Filter or group a fact by FY through its date key: `JOIN dim_calendar c ON c.date_id = fact_invoice_lines.invoice_date_id WHERE c.financial_year = '2627'` (orders: `fact_sales_order_lines.order_date_id`).
- Quarters inside the FY: `dim_calendar.fiscal_quarter` (1 = Apr-Jun ... 4 = Jan-Mar); month inside the FY: `dim_calendar.fiscal_period` (1 = April).
- A quarter uses calendar dates, not sales months: Q1 of FY 2026-27 = 01-Apr-2026 to 30-Jun-2026 (not 21-Mar to 20-Jun). Always state the quarter's dates in the answer. "Which dates is Q1 of FY 2026-27?" is an SS Manufacturing data question: `SELECT MIN(full_date) AS period_from, MAX(full_date) AS period_to FROM dim_calendar WHERE financial_year = '2627' AND fiscal_quarter = 1`.
- "This FY" / "current FY": `SELECT financial_year FROM dim_calendar WHERE full_date = CURDATE()`.
- The dates of a FY filter (`c.financial_year = '2627'`) are 01-Apr to 31-Mar: return them as `MIN(c.full_date)` / `MAX(c.full_date)` (or the data dates MIN / MAX(invoice_date)), never `MIN(c.sales_period_start)` - the sales month of 1-Apr starts on 21-Mar, so that would show 21-Mar-2026 for FY 2026-27.
- A FY total (not split by sales month) uses `dim_calendar.financial_year`. Invoice data starts on 02-Apr-2024 and the current FY is not over. Return the first and last invoice date of each FY (data_from, data_to), so the answer says which dates each total really covers.

## sales month - which dates a month like 'Oct 2026' covers

- A sales month runs from the 21st of the previous month to the 20th, and is named after the month it ENDS in.
- 'Oct 2026' = 21-Sep-2026 to 20-Oct-2026. 'Sep 2026' = 21-Aug-2026 to 20-Sep-2026. So 06-Oct-2026 and 25-Sep-2026 are both in sales month 'Oct 2026'; 15-Sep-2026 is in 'Sep 2026'.
- Columns: `dim_calendar.sales_month` ('Oct 2026'), `dim_calendar.sales_period_start` (2026-09-21), `dim_calendar.sales_period_end` (2026-10-20), `dim_calendar.sales_period_no` (1 = April ... 12 = March), `dim_calendar.sales_year` ('2627').
- Which sales month is a date: `SELECT sales_month, sales_period_start, sales_period_end FROM dim_calendar WHERE full_date = '2026-10-06'`.
- "This month" / "last month" / "previous month" come from TODAY (CURDATE()), not from the data: this month = the sales month of `dim_calendar WHERE full_date = CURDATE()`; last month = the sales month that ends the day before this month starts (`p.full_date = t.sales_period_start - INTERVAL 1 DAY`). Never find the latest month by sorting sales_month - it is text ('Sep 2026' sorts after 'Mar 2027'); sort months by sales_period_start. Return the month and its first / last date. Use the SQL of the example "What were last month's sales, and which customer bought the most?".
- A period that is not over yet - this month, this quarter, this FY, this year - counts only up to TODAY: `invoice_date <= CURDATE()`, period_to = `LEAST(<period end>, CURDATE())`, and the answer says "so far" with both dates (e.g. "Nov 2026 so far (21-Oct-2026 to 27-Oct-2026)"). Never add data dated after today. Use the SQL of the example "What are our sales this month so far?".
- For sales, invoices, credit notes and sales orders, a month name like "sales in Aug 2026" means the sales month (`dim_calendar.sales_month = 'Aug 2026'`, 21-Jul-2026 to 20-Aug-2026) unless the user says "calendar month" or gives exact dates. Always state the date range in the answer.
- A range of named months ("month by month from Jan 2026 to Oct 2026", "monthly sales Apr to Sep 2026") = sales months, one row per sales month ('Jan 2026' starts on 21-Dec-2025); period_start / period_end are c.sales_period_start / c.sales_period_end, never MIN / MAX of the invoice dates. Use the SQL of the example "Show net sales month by month from Jan 2026 to Oct 2026.".
- Words around a month: "since / from Oct 2026" = on or after the month's FIRST day (21-Sep-2026 - October itself counts); "after Oct 2026" = after its LAST day (20-Oct-2026); "before Oct 2026" = before its first day; "until / up to Oct 2026" = up to its last day. Look the days up by name: `MIN(sales_period_start)` / `MAX(sales_period_end)` `WHERE sales_month = 'Oct 2026'`. Use the SQL of the example "Which customers bought from us between Jan 2026 and Jun 2026 but have bought nothing since Oct 2026?".
- dim_fx_rates.rate_month uses the same naming: the rate window 'Oct 2026' = 21-Sep-2026 to 20-Oct-2026.

## Calendar month (1st to last day) - only when the user asks for it

- `dim_calendar.month_year` = 'Aug 2026' means 01-Aug-2026 to 31-Aug-2026 (the normal calendar month).
- Use it only when the user says "calendar month", "1 to 31 Aug", or gives dates; otherwise sales months are sales months (21st to 20th).
- Alternative: filter the plain date column, e.g. `fact_invoice_lines.invoice_date BETWEEN '2026-08-01' AND '2026-08-31'`.
- Calendar year: `dim_calendar.calendar_year`; calendar quarter: `dim_calendar.calendar_quarter` (1 = Jan-Mar).

## sales year vs financial year in month-by-month reports

- `dim_calendar.sales_year` = '2627' covers the sales months Apr 2026 .. Mar 2027 = 21-Mar-2026 to 20-Mar-2027.
- When a FY is split by sales month, filter `c.sales_year = '2627'` and order by `c.sales_period_no`, so every month is complete (sales month 'Apr 2026' starts on 21-Mar-2026).
- Months of more than one FY (e.g. every month in the data): `GROUP BY` and `ORDER BY c.sales_year, c.sales_period_no` - ordering by `sales_period_no` alone puts Jan 2026 next to Jan 2027.
- When the user asks for a FY total, use `c.financial_year` (1-Apr to 31-Mar).
- The two totals differ by the 21-31 March days: sales_year '2627' includes 21-31 Mar 2026 and leaves out 21-31 Mar 2027; financial_year '2627' does the opposite.

## Sales amounts - which column to SUM (net sales, invoice value, sales value incl. freight)

- Default for "sales", "net sales", "revenue", "turnover", "billing" and "invoice value": `SUM(fact_invoice_lines.net_taxable_value)` - INR, before GST and freight. Credit notes are negative in net_taxable_value, so they subtract automatically. Do not filter document_type for sales totals.
- "Sales value including freight" (the SS Manufacturing sales report figure): `SUM(fact_invoice_lines.net_taxable_value) + SUM(COALESCE(fact_invoice_lines.freight_amount, 0))` (freight is NULL on credit notes).
- "Including GST" / gross: `SUM(fact_invoice_lines.net_line_total_incl_gst)`.
- Quantity sold: `SUM(fact_invoice_lines.net_quantity)`.
- Gross invoiced before credit notes: `SUM(net_taxable_value)` with `document_type = 'INVOICE'`.
- Never SUM `taxable_value`, `quantity` or `line_total_incl_gst` over credit notes - they are positive as printed. Never SUM `invoice_total_incl_gst` (the whole-invoice total is repeated on every line).
- Orders booked are a different number: `fact_sales_order_lines.total_amount` (see the sales order rules).

## Credit notes and debit notes in fact_invoice_lines

- Credit notes are rows of `fact_invoice_lines` with `document_type = 'CREDIT_NOTE'` (`invoice_series = 'CN'`, `source_format = 'CREDIT_NOTE'`). Debit notes are rows with `document_type = 'DEBIT_NOTE'` (`invoice_series = 'DN'`); their net_* values are positive, so they add to sales.
- On a credit note row `quantity`, `taxable_value`, `line_total_incl_gst` and `note_value` are POSITIVE as printed, while `net_quantity`, `net_taxable_value` and `net_line_total_incl_gst` are NEGATIVE. Use the net_* columns for totals.
- `invoice_date` (and `invoice_date_id`) of a credit note = the NOTE date (`note_date`), so the note reduces sales in the month and FY it is issued, not the month of the original invoice.
- `invoice_number` on a note row is the ORIGINAL invoice (same as `original_invoice_number`); the note's own number is `note_number`, e.g. 'SSMI/CN/2627/1' (`note_series` 'CN/2627').
- Customer, product, sales person, SO number, territory and sale_type of a note are copied from the original invoice.
- Count credit notes with `COUNT(DISTINCT note_number) ... WHERE document_type = 'CREDIT_NOTE'`. Count invoices with `COUNT(DISTINCT invoice_number) ... WHERE document_type = 'INVOICE'`.
- Credit note value as a positive number: `SUM(taxable_value) WHERE document_type = 'CREDIT_NOTE'` (= -SUM(net_taxable_value)).
- Debit note value: `SUM(net_taxable_value) WHERE document_type = 'DEBIT_NOTE'`. Count debit notes with `COUNT(DISTINCT note_number) ... WHERE document_type = 'DEBIT_NOTE'`.
- Net sales = invoices - credit notes + debit notes = `SUM(net_taxable_value)` (credit notes are already negative there, debit notes positive). "Were credit notes deducted?" / "how much of the sales were credit notes?" = ONE summary row (invoices, credit notes, debit notes, net sales), not a list of every customer: use the SQL of the example "How much of our net sales were invoices, credit notes and debit notes?" (for one customer, territory or month add that filter).

## JPY conversion with dim_fx_rates (INR to Japanese yen)

- JPY value = INR value x `dim_fx_rates.exchange_rate` of the rate window holding the date (1 INR = exchange_rate JPY).
- Invoices: `JOIN dim_fx_rates f ON f.fx_rate_id = fact_invoice_lines.fx_rate_id` (window of invoice_date), then `ROUND(SUM(il.net_taxable_value * f.exchange_rate), 2)`. Orders: `fact_sales_order_lines.fx_rate_id` (window of the order date).
- Each window is one sales month (21st to 20th); `dim_fx_rates.rate_month` is named like `dim_calendar.sales_month` ('Oct 2026').
- The first rate window starts on 21-Dec-2024 ('Jan 2025'). Sales orders dated before that, and any date outside every window, have `fx_rate_id = -1`, and the -1 row has `exchange_rate` NULL: say "no exchange rate for that date" instead of dropping those rows silently.
- Which rate months exist: `SELECT rate_month, exchange_rate FROM dim_fx_rates WHERE fx_rate_id <> -1` (new months arrive with each load - never assume a last month).
- The rate of one month: `SELECT exchange_rate FROM dim_fx_rates WHERE rate_month = 'Oct 2026'`.
- List rate months straight from `dim_fx_rates`, ordered by `start_date` (latest first = `ORDER BY start_date DESC`). Never join `dim_calendar` to list rate months - that repeats each month once per day.

## Sales orders - SO number + financial year identifies an order

- `fact_sales_order_lines.so_number` RESTARTS every financial year (SO 50 exists in FY 2024-25, FY 2025-26 and FY 2026-27). Never identify or count orders by so_number alone.
- One order = `so_number` + `dim_calendar.financial_year` of `order_date_id` (or so_number + order_date).
- Count orders: `COUNT(DISTINCT s.so_number, c.financial_year)` with `JOIN dim_calendar c ON c.date_id = s.order_date_id`.
- Find one order: `WHERE s.so_number = 50 AND c.financial_year = '2627'`.
- Invoices of an order: `fact_invoice_lines.so_number = fact_sales_order_lines.so_number AND fact_invoice_lines.so_date = fact_sales_order_lines.order_date`.
- Order value before GST = `SUM(fact_sales_order_lines.total_amount)`; GST = `SUM(tax_total)`; ordered quantity = `SUM(quantity)`.
- Name order value columns with the GST basis (open_value_before_gst_inr, ..._incl_gst_inr) so the answer says "before GST". `delivery_date` is the PROMISED delivery date on the order - there is no actual delivery date in ss_gold.
- Order dates start on 02-Apr-2024; the last order date grows with each load: `SELECT MIN(order_date), MAX(order_date) FROM fact_sales_order_lines`.

## Sales order status - open, closed and cancelled orders

- `fact_sales_order_lines.status`: 'Open' = ordered, not yet (fully) invoiced; 'Closed' = completed; 'Canceled' = cancelled (spelt with one L).
- Open orders / order backlog / pending orders: `WHERE s.status = 'Open' AND s.order_date <= CURDATE()`; value = `SUM(s.total_amount)` before GST (add `tax_total` for incl. GST). Only orders dated up to TODAY: the data also has test orders dated after today, which are not real orders yet. Return `CURDATE() AS as_of_date` and say "as of today" with the date (e.g. "as of 02-Nov-2026").
- Order intake / orders booked: leave out cancelled lines with `s.status <> 'Canceled'`.
- The status is the same on every line of one order.
- Overdue open lines: `status = 'Open' AND delivery_date < CURDATE()`.
- Sales orders start on 01-Apr-2024 and invoices on 02-Apr-2024, so orders and their invoices are both in ss_gold.

## Export, domestic and service sales; invoice series

- Split sales with `fact_invoice_lines.sale_type`: 'Domestic', 'Export' or 'Service'. Credit notes carry the sale_type of their original invoice, so the split stays correct after credit notes.
- `fact_invoice_lines.invoice_series` comes from the invoice number ('SSMI/D/2526/169' -> 'D'): D = domestic, E = export, S = service, DU = duplicate; CN = credit note, DN = debit note.
- Prefer sale_type over invoice_series for export vs domestic (a credit note has series CN but keeps the original sale_type).
- Sales territory: `fact_invoice_lines.territory` ('Export', 'South Region - 1', 'South Region - 2', 'South Region', 'North-East-West Region', 'West Region - Gujarat', 'West Region - Maharashtra').
- Foreign vs local customers: `dim_customers.customer_group` ('Foreign Customer', 'Local Customer', 'Customers'); country: `dim_customers.country`, `dim_customers.country_segment`.

## Unknown (-1) keys - keep them in totals

- An Unknown key (-1) means the code or date was not found in the master. The row is kept and points to the -1 'Unknown' row of the dimension.
- Never drop -1 rows from totals: a normal JOIN keeps them (the -1 row exists in every dimension). Do not add `WHERE customer_id <> -1` unless the user asks to leave Unknown out. Exception: when COUNTING customers (e.g. new customers), the Unknown customer is not one customer - leave it out of the count and show its sales separately (see 'New customers'). In a LIST of customers (e.g. who stopped buying) just leave it out - never add an 'Unknown customer' row. Show them as 'Unknown customer' / 'UNKNOWN' product.
- Check for Unknown keys with `SUM(customer_id = -1)` / `SUM(product_id = -1)` on fact_invoice_lines or fact_sales_order_lines; trace them with the src_* columns (src_customer_code, src_product_code).
- Service lines (no item code) always have product_id -1; sales orders dated before 21-Dec-2024 have fx_rate_id -1 (no exchange rate). Count the Unknown keys in the data with the SUM(... = -1) query above - never assume a fixed number.

## Names in a question - customer, product or sales person written partly or differently

- Users type names partly or differently ('Everest Engineering', 'allied castings', 'Anand'). Never filter with `customer_name = '<the user's words>'`: match with `cu.customer_name LIKE '%<words>%'` (case does not matter in ss_gold).
- Start from dim_customers and LEFT JOIN the fact (put the period filter inside the ON), so every matching customer is listed - with 0 when it has no sales - and return `COUNT(*) OVER () AS customers_matched`.
- When several customers match, the answer names each one with its own amount; never add them up silently as if they were one customer.
- The same for products (`p.product_description LIKE '%...%'` or `p.product_code`) and sales people (`sp.sales_person_name LIKE '%...%'`).
- If nothing matches, say that no customer / product / person with that name was found (not "no sales").

## Customers - names, groups, country segment and sheet-only customers

- Report customers by `dim_customers.customer_name`, grouped by `dim_customers.customer_id` (not `fact_invoice_lines.customer_billing_name` or `fact_sales_order_lines.src_customer_name`).
- Join: `fact_invoice_lines.customer_id = dim_customers.customer_id` or `fact_sales_order_lines.customer_id = dim_customers.customer_id`.
- `dim_customers.source_system`: 'CUSTOMER_MASTER' = SAP customers from the Customer Master Report (customer_code like 'C0001'); 'CLIENT_SHEET' = customers that exist only in the client's Customer list sheet (no customer_code, no orders or invoices yet); 'UNKNOWN' = the -1 row. Count customers with `COUNT(*) ... WHERE customer_id <> -1`.
- `dim_customers.customer_group`: 'Local Customer', 'Foreign Customer' or 'Customers'. Country: `dim_customers.country`, `country_iso_code`, `country_segment` ('1.JAPAN', '2.ASIA', '3.AMERICA', '4.EUROPE', '5.MIDDLE EAST', '8.OTHER'; NULL = not in the client's Country master).
- The customer of an invoice line was found through its sales order (SO number + financial year).

## Sales by state (Karnataka, Telangana ...) - the customer's state, not the GST code

- A state's sales, "which state bought the most", "Karnataka sales" = the customer's bill-to state: JOIN dim_customers and use `dim_customers.state`, which holds full names ('Karnataka', 'Telangana', 'Tamil Nadu'). Foreign customers have no state (NULL).
- Never use `fact_invoice_lines.place_of_supply_state` for a state's sales: it holds only the 2-letter GST place-of-supply code ('KA', 'TS') and is NULL on exports, so a LIKE '%Karnataka%' on it finds nothing. Use it only when the user asks about the GST place of supply.

## Products - product category, SAP segment and item group

- `dim_products.product_category` is the CLIENT (SS Manufacturing Japan) classification from sheets PTC_SSMI / PCT_SSMJ: 'Trochoid pumps', 'GCI', 'Coolant pumps', 'YTH-PARTS', 'Coolant Units', 'Hydraulic motors', 'Procon Pumps'. NULL = not classified (every raw material, consumable and capital item, plus the finished goods the client has not classified): show it as `COALESCE(p.product_category, 'Not classified')`, never drop it. 'Not classified' is by far the biggest group (most invoice lines), so "which category sold the most" returns the top 5 categories (LIMIT 5, not 1) and the answer names the top real category as well as the Not classified amount.
- `dim_products.sap_segment` is SAP's own product family with the same names, filled for every finished-goods item. Use it when the user says "product family" or "SAP segment".
- `dim_products.item_group` / product_code prefix: FG = 'Finished goods', RM = 'Raw material', CO = 'Consumables', CA = 'Capital Item'.
- Only finished goods are sold: raw materials, consumables and capital items are never on an invoice. "Items with no sales", unsold / slow-moving / dead stock = finished goods only, with a count of the other items in stock (not for sale). Use the SQL of the example "Which items were in stock on 20-Mar-2027 but had no sales between 21-Sep-2026 and 20-Mar-2027?".
- Join: `fact_invoice_lines.product_id = dim_products.product_id` (also fact_sales_order_lines, fact_stock_ledger). Service lines have product_id -1 (they land in 'Not classified').

## Stock value on a date - Closing balance rows only

- `fact_stock_ledger` holds, per item, a 'Closing balance' row, an 'Opening Balance' row, then the movements. Never SUM every row.
- Stock value on a date = `SUM(fact_stock_ledger.cumulative_value)` of the rows with `dim_stock_movement_types.movement_type = 'Closing balance'` and `fact_stock_ledger.report_date` = that date (join `fact_stock_ledger.movement_type_id = dim_stock_movement_types.movement_type_id`). Stock quantity: `SUM(cumulative_qty)` of the same rows.
- Opening stock = the same on 'Opening Balance' rows.
- There is one stock report per Inventory Audit Report file, and new reports arrive with each load. List them with `SELECT DISTINCT report_date FROM fact_stock_ledger ORDER BY report_date`.
- "Current stock", "latest stock", "stock now" or a stock question without a date = the NEWEST report: `sl.report_date = (SELECT MAX(report_date) FROM fact_stock_ledger)`. Always return report_date so the answer can say which report was used.
- Every stock query (stock value, stock quantity, the items with the most stock, zero stock ...) SELECTs `sl.report_date`, and the answer says the report date: "as of the stock report 31-Oct-2026". "Right now" / "current" stock = as of the newest stock report, never today's date. Use the SQL of the example "Which products have the most stock right now?".
- Zero / negative stock now: count the 'Closing balance' rows of the newest report with cumulative_qty = 0 (and < 0), and return report_date (example "How many items have zero stock right now?").
- For a date that has no report, say there is no stock report for that date and name the report dates that exist.
- `dim_products.in_stock_qty` is the item master export, not stock on a date.
- Stock balances have no warehouse: `warehouse_code` ('02', '03') is only on movement rows and NULL on 'Closing balance' / 'Opening Balance' rows. "Stock value by warehouse" cannot be answered: give the total stock value and write MISSING: stock value per warehouse - the stock report gives balances per item only.
- Comparing two stock reports (stock change per item): only items in BOTH reports can be compared (an item can be missing from one report; the reports are quarterly). Return items_in_both_reports and the items found in one report only, and say it in the answer. Use the SQL of the example "Which items had the biggest increase in stock value between 30-Jun-2026 and 31-Oct-2026?".
- Check for the 30-Sep-2026 report: opening 614,290,206.21 + purchases 526,286,557.60 + landed cost 2,538,562.15 + production 127,216,078.83 - COGS 669,299,878.23 + unknown 222.45 = closing 601,031,749.01.

## Stock movements, the movement map and COGS

- Movement map (letters before the number in `fact_stock_ledger.document_no`): PD / PU / PC = Purchase; IF = Landed cost; IN / CN / DN / RE = COGS; IM = Inventory transfer; SO / SI / MR = Production. Stored in `dim_stock_movement_types` (movement_type, doc_prefixes, row_kind).
- Movements are rows with `dim_stock_movement_types.row_kind = 'MOVEMENT'`; `quantity` + = into stock, - = out; `transaction_value` in INR.
- COGS value = `SUM(-transaction_value)` of rows with movement_type = 'COGS'. COGS rate per item = `ROUND(SUM(-transaction_value) / SUM(-quantity), 2)` of the COGS rows, grouped by product.
- Always filter COGS by report_date (the newest report when no date is given) - each report has its own movements.
- 'SI <number>' documents count as Production in SS Manufacturing's map, never as COGS - never relabel SI rows as COGS. Each report has its own COGS rows: compute them for the report asked, never assume 0.

## OEM and after-market (AFT) sales

- OEM / AFT is `fact_invoice_lines.customer_type`: 'OEM' or 'AFT' (after-market). It is NULL on most lines - show it as `COALESCE(customer_type, 'Not given')`, never drop those lines. Keep the 'Not given' row also when the user names only OEM and AFT - it is more than half of the sales.
- It is not a column of `dim_customers`.

## Sales people - who sold what

- Sales by person: `fact_invoice_lines.sales_person_id = dim_sales_people.sales_person_id`, report `dim_sales_people.sales_person_name`, amount `SUM(fact_invoice_lines.net_taxable_value)`. Credit notes carry the sales person of the original invoice.
- Orders booked by person: `fact_sales_order_lines.sales_person_id`.
- List the sales people with `SELECT sales_person_name FROM dim_sales_people WHERE sales_person_id <> -1` (the -1 row is 'Unknown'); new people arrive with each load.

## GST on invoices and sales orders

- Invoice GST: `fact_invoice_lines.igst_amount` (inter-state; 0 on exports), `cgst_amount` + `sgst_amount` (intra-state halves), `cess_amount` (note rows only). Rates in igst_rate / cgst_rate / sgst_rate (percent).
- These GST amounts are positive as printed, also on credit notes: subtract rows with `document_type = 'CREDIT_NOTE'` for a net figure.
- A month name in a GST question means the sales month (`c.sales_month`, 21st of the previous month to the 20th), the same as for sales; use the calendar month only when the user says "calendar month" or gives exact dates.
- Sales order GST: `fact_sales_order_lines.tax_total`; the code via `fact_sales_order_lines.tax_code_id = dim_tax_codes.tax_code_id` (e.g. 'IGST18', 'CSGST18', 'IGST0', 'IGST12', 'CSGST12').

## Growth and comparisons - this year vs last year (a fair comparison)

- "This year" / "last year" = the current financial year (`dim_calendar.financial_year` of CURDATE()) and the one before it, unless the user names the years, months or dates.
- The two years usually have data for different lengths of time (the newest data stops before the year ends). Comparing two whole FYs would then compare about 7 months with 12 and give meaningless growth. Compare the SAME dates in both years instead: the dates where both years have data, shifted by one year - use the SQL of the example "How did each customer's sales grow or drop this year compared with last year?".
- Return the four dates used (last_year_from, last_year_to, this_year_from, this_year_to) so the answer can say exactly which dates were compared.
- Growth % = (this year - last year) / last year x 100, only when last year > 0. Return BOTH amounts next to every growth %, so a growth from a tiny base (e.g. INR 2,500) is visible.
- Customers with no sales last year are 'New' (no growth %); customers with no sales this year are 'Lost' (-100 %). Never leave them out silently: return how many are new, lost and in both years.
- The highest growth, the biggest decline, the biggest lost and the biggest new customer are labelled IN SQL in a `highlight` column (ROW_NUMBER() per customer_status) and those rows come first - use the example's SQL. The answer names them from the labels.
- When the user names the periods (e.g. "Jan-Mar 2026 vs Jan-Mar 2025", "Aug 2026 vs Aug 2025"), compare exactly those periods (month names = sales months) and still return the new / lost counts.
- If the query returns no rows, the two years have no dates with data in common: say so and suggest naming the months to compare.
- The same rules apply to growth by product, sales person, country or category.

## New customers and customers who stopped buying

- A new customer in a period = a customer whose FIRST invoice line in ss_gold (MIN(fact_invoice_lines.invoice_date) over all their lines) falls inside that period. Their sales = their net sales (SUM(net_taxable_value)) in that period. Use the SQL of the example "How many new customers did we get in FY 2026-27, and how much did they buy?".
- Invoice data starts on 02-Apr-2024, so "new" means "no invoice in the data before the period": a customer who last bought before the data starts also looks new. Always SELECT the first invoice date of all the data as invoice_history_starts; the answer says e.g. "876 customers bought for the first time in FY 2026-27 (checked against all invoices since 02-Apr-2024, where our data starts)" - never that the period's data starts on that date.
- The Unknown customer (-1) is not one customer: leave it out of the new-customer count and their sales, and return its sales in the period separately (unknown_customer_sales_inr) so nothing is hidden. Also return how many customers bought in the period (customers_buying) and all sales (all_sales_inr), so the new customers can be seen as a share.
- This is not the same as 'New (no sales last year)' in a growth comparison, which compares the same dates of two years.
- Customers who stopped buying (lapsed, inactive): no invoice in the last 3 months of the data - their last invoice is before the newest invoice date (MAX(invoice_date)) minus 3 months - unless the user gives another period. List them biggest first with their last invoice date and their sales, plus the cut-off date (no_invoice_on_or_after) and how many days before the newest invoice it is; the answer says e.g. "786 customers bought before but have no invoice on or after 20-Dec-2026 (90 days before the newest invoice, 20-Mar-2027)". Use the SQL of the example "Which customers stopped buying from us?". (In a growth comparison 'Lost' means no sales on the same dates this year - a different question.)
- "Last year and this year revenue": give each FY's total with the dates the data covers AND the same-dates growth - use the SQL of the example "What were total net sales this year and last year, and how much did they grow?".

## ML results (forecast, risk, groups, cross-sell, raw-material reorder plan) - estimates from the ml_ tables

- These questions ARE answered from the data - never NO_DATA or MISSING for them: sales forecast of the next months - of the company, a product, a product category, a customer, a state or customer group -> `ml_sales_forecast`; how often that forecast's ranges held the actual sales in the backtest (how reliable / trustworthy the range is, its coverage, 'how confident are we') -> `ml_forecast_coverage`; the product DEMAND forecast in units per calendar month for material planning -> `ml_demand_forecast` (its accuracy -> `ml_demand_models`, how often its ranges held -> `ml_demand_coverage`); customers who might stop buying (at risk, churn) -> `ml_customer_risk`; customer groups / segments by buying behaviour -> `ml_customer_segments`; products bought together, what to suggest / cross-sell / upsell with a product, what else customers buy with X, market basket, product pairs, bundles -> `ml_cross_sell`; how good / accurate the cross-sell suggestions are -> `ml_cross_sell_backtest`; items / raw materials that will run out of stock soon, what to reorder, reorder quantity and value, days of stock left of a raw material -> `ml_reorder_plan`; raw-material use forecast of the next 3 months (total, per month, per material, per material type) -> `ml_material_forecast`; which model made that forecast and how accurate it is -> `ml_material_models`; which machines show signs of a fault (tool wear, heat dissipation) on SIMULATED machine data -> `ml_maintenance_scores`, how accurate that model is -> `ml_maintenance_models`; unusual readings / unknown problems found by the Isolation Forest -> `ml_maintenance_anomaly_scores`, its alarms (3+ unusual readings in a row) -> `ml_maintenance_alarms`, its alarm levels and their false alarms -> `ml_maintenance_alarm_levels` (rule 'Machine health').
- They are ESTIMATES made by models on the data up to `data_to` (31-Oct-2026 for the load of 17-Nov-2026), rebuilt by `python manage.py run_ml` after each load (`ml_run_log`: run_at, data_to). Always call them a forecast / estimate, never recorded facts, and read them as they are (no new SQL maths on top).
- Forecast (one multivariate model, 24-Nov): `ml_sales_forecast` has three levels with the SAME 6 sales months after the newest complete one in the data (Nov 2026 to Apr 2027 for the data to 31-Oct-2026): 'TOTAL' = the company (one row per month: forecast_inr and forecast_units), 'PRODUCT' = every product sold in the last 12 complete sales months (units: forecast_units, low_units, high_units; and INR: forecast_inr, low_inr, high_inr), 'CUSTOMER' = every customer that bought in them (INR only, forecast_units NULL). ALWAYS filter one level (level = 'TOTAL' / 'PRODUCT' / 'CUSTOMER') - never add rows of different levels together. Give the forecast with its 80 % range (low to high), the months it covers with their dates (period_start to period_end), data_to, and the model accuracy (mape_pct). Months ahead count from TODAY's sales month (period_end >= CURDATE(); months already over are left out): "next 3 months" / "next quarter" = this month and the 2 after it; "this month to the next 4" = 5 months; "next month" = the one after this month. Adding a product's or customer's months up is right (e.g. its units in the next 6 months = SUM(forecast_units) over those months), naming the months.
- Forecast ranges (10-Dec): low_* to high_* is built for an 80 % TARGET, low_*_95 to high_*_95 (low_inr_95, high_inr_95, low_units_95, high_units_95) for a 95 % target - wider; NULL when the past data cannot support it. A target is what the range is built for, not a promise: never write 'we are 80 % sure / confident' or 'the actual will be in the range', and never call the range, its width, mape_pct or the accuracy a 'confidence score' or an exact probability. How often the ranges really held PAST actuals is measured in `ml_forecast_coverage`: a rolling backtest (the same model trained again for each past origin month on the months before it only; the width of every tested forecast set only from errors known before it was made) gives hits, tested and coverage_pct per level, measure, interval_pct (80 / 95 = the target) and horizon_months (1..6 months ahead; 0 = all together). Say it as observed: 'in the backtest the 80 % range held the actual in 32 of 39 monthly values (82 %)' - an estimate of how the range will do, never a guarantee for a future month. coverage_pct NULL (enough_data 'N') = too few values were tested: give hits and tested and say it is too few to give a percentage - never work a percentage out yourself. The TOTAL has one value per forecast month and month ahead (few); PRODUCT / CUSTOMER rows count item-months (many, but of few months, and items of one month move together; most are months in which the item sold nothing, which its range holds easily, so their coverage is above the target). Always filter level, measure and interval_pct; never add rows of different levels, measures or ranges.
- Product demand forecast (10-Dec, for material planning): `ml_demand_forecast` = forecast UNITS of every finished product per CALENDAR month (1st to last day, by invoice date) for the 6 calendar months after the newest complete one (Nov 2026 to Apr 2027 for the data to 31-Oct-2026), with the range low_units .. high_units (80 % target) and low_units_95 .. high_units_95 (95 % target). Use it only when the question names the demand forecast / demand plan / forecast demand; a plain 'sales forecast' stays with `ml_sales_forecast`. The two are NEVER joined, added or compared month by month: the sales forecast is in SALES months (21st to 20th) - 'Nov 2026' there is 21-Oct-2026 to 20-Nov-2026, here 01-Nov-2026 to 30-Nov-2026 - so always say 'calendar month' with the dates (month_start, month_end). Units = invoiced quantity (credit notes / returns not taken off, lines without a product code left out); a product the item master marks inactive has 0; is_fallback 'Y' = made by a fallback rule. Per product demand is mostly small and irregular (more than half of the product-months sell nothing), so a single product's forecast is rough - say so, and give the family / company sum for planning questions (SUM(forecast_units); never add up low_units / high_units over products or months). Accuracy: `ml_demand_models` (period 'FINAL_TEST' = the last 6 months kept apart; method 'Selected system (the chosen method of each class)' = the forecast as made; say n_months, the number of different months behind a number). Ranges: `ml_demand_coverage` - give coverage_sold_pct (months that sold) next to coverage_pct, both as observed on past months, never as a guarantee.
- Groups of the forecast: a product category / group (e.g. coolant pumps) = SUM of the level 'PRODUCT' rows JOIN dim_products on product_id WHERE the category matches; a state / country / customer group = SUM of the level 'CUSTOMER' rows JOIN dim_customers on customer_id. Such sums cover the products / customers that are forecast (sold in the last 12 complete months) - for the whole company use the 'TOTAL' rows (they also include new products). Never add up low_* / high_* over many products or customers (that is no range of the group): give the group's forecast and the model's accuracy. There is NO forecast of: units per customer or per state (customer forecasts are INR), a product for one customer (no product x customer forecast), sales persons, a product or customer with no sale in the last 12 complete months, and months after the last forecast month - say so plainly and, if useful, give actual sales of the last complete months labelled as actual. A month name = its sales month ('March 2027' = sales_month 'Mar 2027', 21-Feb-2027 to 20-Mar-2027).
- A forecast month that already has actual sales (sales month Nov 2026 = 21-Oct-2026 to 20-Nov-2026 has invoices for 21-31 Oct only): also give the actual so far from fact_invoice_lines, as its own column, never added to forecast_inr. Never sum forecast_inr with actual sales.
- Raw-material reorder plan (25-Nov, replaces the old stock run-out estimate): made for RAW MATERIALS only (codes RM..., item_group 'Raw material') - they are never sold, so their use is the 'Production' issues of the stock ledger, forecast by an ML model for the next 3 calendar months (Nov 2026 to Jan 2027 for the stock report of 31-Oct-2026). `ml_reorder_plan` = one row per raw material: stock of the newest stock report (report_date) + incoming from suppliers = stock_position, the forecast use, days of stock left (stock_cover_days), runout_date, order_by_date (runout_date - lead time), safety stock, reorder point, the recommended reorder_qty and reorder_value (INR, at the item master price) and risk_priority: 'Critical' (no stock), 'High' (runs out before a new order can arrive), 'Medium' (at or below the reorder point - order now), 'Low' (runs out within lead time + 30 days), 'Adequate'. Most urgent first: ORDER BY priority_rank, stock_cover_days. `ml_material_forecast` = the forecast use per raw material and calendar month (forecast_qty, 80 % range low_qty to high_qty). `ml_material_models` = the models compared on the last 3 complete months held back (chosen = 'Y' is the one used; wape_pct, lower is better).
- Run-out and order dates are counted from report_date, NOT from today: a runout_date before today is already past - say the material would have run out by then unless new stock arrived; an order_by_date before today = the order is already late. Always say the report_date of the stock used. When a list is cut (LIMIT), keep the count columns so the answer gives the totals (e.g. "65 materials are High and 33 Medium; the 50 most urgent are shown").
- Adding up reorder_qty, reorder_value and forecast_qty over materials and months is right. NEVER add up low_qty / high_qty over many materials (that is no range of a total): give the total with the model's WAPE. Order forecast months by month_start / months_ahead, never by the month name (text sorts alphabetically).
- Finished goods, consumables and capital items have NO run-out estimate and no reorder plan: their stock now (zero stock, stock value) or on a past date always comes from the stock ledger `fact_stock_ledger` (the stock report(s) of that date). For "which finished goods will run out", say plainly that the run-out estimate covers raw materials only, and give the finished goods' stock of the newest stock report and, if useful, their sales forecast in units (ml_sales_forecast, level 'PRODUCT'). Raw materials are never in ml_sales_forecast.
- Customer risk: highest risk_score first, with risk_level and the reason.
- Cross-sell (25-Nov, replaces the old product pairs of sales orders): `ml_cross_sell` is a market-basket analysis of the INVOICES (every invoice = one basket; credit / debit notes left out). One row = one product bought (A: product_code) and one product to suggest with it (B: suggested_code), ranked suggestion_rank 1 (best, by rule_score) to 5; a product has at most 5 suggestions. The rules have a DIRECTION: A -> B is not B -> A (other confidence, other rank). "What to suggest / sell with X", "what else do customers buy with X" -> WHERE product_code = 'X' ORDER BY suggestion_rank; "which products lead to X being suggested", "X is suggested with which products" -> WHERE suggested_code = 'X'. A name typed by the user: product_description LIKE '%...%' (or suggested_description). A product group (e.g. coolant pumps) -> product_category LIKE '%coolant pump%' (the client classification; unclassified products have NULL and are not in it). "Which products are bought together (most often)" overall: the strongest rules by pair_invoices with evidence = 'strong', each pair once (A -> B and B -> A are two rows - keep the one with the higher confidence).
- Cross-sell numbers: pair_invoices = invoices with both products; confidence_pct = of the invoices with A, the % that also had B; lift = how many times more often than by chance (1 = chance); support_pct = % of all invoices with both. evidence 'strong' = on 5 or more invoices, 'weak' = only 2 - 4 invoices - always say when a suggestion is weak. Only products that have stock or are on order are suggested (suggested_stock / suggested_incoming from the stock report of stock_report_date, 31-Oct-2026). The suggestions are purchase associations (customers bought them on the same invoice), NOT proven technical compatibility or a bundle the company sells - say so when the user asks what fits or goes with a product.
- How good the cross-sell suggestions are -> `ml_cross_sell_backtest`: rules learned on the invoices up to 30-Apr-2026 were checked on the invoices of 01-May-2026 to 31-Oct-2026: 'Cross-sell rules (top 5)' (used = 'Y': Hit Rate@5 19.38 %, Precision@5 5.86 %, Recall@5 9.04 % on 16,367 cases) against simply suggesting the 5 best sellers ('Best sellers (top 5)', used = 'N': 16.23 %, 3.47 %, 5.47 %). Give both, so the user sees the rules beat the simple rule.
- Columns ending in _pct (support_pct, confidence_pct, hit_rate_pct, mape_pct, change_pct ...) are ALREADY percentages - write the value with a % sign as it is, never multiply it by 100: support_pct 0.1031 = 0.10 % of all invoices; confidence_pct 4.25 = 4.25 %. lift is a plain ratio (9.71 times), not a percent.
- A forecast covers only its months (the next 6 sales months after data_to: Nov 2026 to Apr 2027). "Total sales in 2027", "next year", "next 12 months": no actual sales exist after data_to - name the forecast months inside the period with their amounts and say the rest of the period is not forecast (2027: Jan 2027 to Apr 2027 are forecast, May to Dec 2027 are not). Never give the forecast months as a year total. The data date is data_to, never a period end.
- Training period vs forecast months: the forecast model is TRAINED on the complete sales months of the past (`ml_sales_forecast.train_from_month` to `train_to_month`, `train_months`: May 2024 to Oct 2026 = 30 months) and FORECASTS the 6 sales months after them (Nov 2026 to Apr 2027). "Is it trained for 6 months?" - no: trained on 30 months, forecasts 6. What the other ML results were built from: `ml_run_log.trained_on` of the latest run.
- When an ml_ table is missing or empty, say the ML results are not ready yet (an admin must run `python manage.py run_ml`) - never guess a forecast from past sales.

## Machine health (Predictive Maintenance) - SIMULATED machine data in the sim_ tables

- The machines, runs, readings and events (`sim_machines`, `sim_production_runs`, `sim_machine_readings`, `sim_machine_events`) are SIMULATED demo data made by `run_ml`, not real machine data: EVERY answer about them says so (e.g. "in the simulated machine data, ...").
- A run links to the real product by `product_code` (-> `dim_products.product_code`; the run already has product_description); what a machine was producing = `sim_production_runs` of that machine (join on run_id).
- `ml_maintenance_scores` = the model's judgement of each reading (flagged = 'Y', predicted_failure_type, fault_probability) next to the simulated actual_failure_type; "showed signs of a problem / flagged a fault" = flagged = 'Y'. `ml_maintenance_models` = its accuracy on whole runs held out (caught / missed per fault type, false_flag_pct, accuracy_pct - already percents). The model learns from the 5 readings and 3 measures computed from the same reading (temperature gap, power, strain - no later readings, no product or machine).
- The model judges a reading's condition at that time; it does NOT forecast breakdown dates or when a machine will fail - say so if asked.
- The conditions (failure_type, predicted_failure_type, actual_failure_type): 'No Failure', 'Tool Wear Failure' (tool wear about 200 - 240 min), 'Heat Dissipation Failure' (process_temp_k - air_temp_k under 8.6 K at under 1,380 rpm), 'Power Failure' (torque_nm * rotational_speed_rpm * 2 * PI() / 60 outside 3,500 - 9,000 W: too little or too much power) and 'Overstrain Failure' (tool_wear_min * torque_nm above 11,000 minNm - one limit for every product). A random failure (no sign in the readings) is not simulated. 'Power problems' = 'Power Failure', 'overload / overstrain' = 'Overstrain Failure' or an overload 'Power Failure' - name the type used.

## Production records (production orders, scrap, yield, operation times, inspections, NCs, lots) - SIMULATED demo data in the sim_ tables

- The production records (`sim_production_orders`, `sim_production_receipts`, `sim_operation_logs`, `sim_material_issues`, `sim_material_lots`, `sim_inspection_results`, `sim_nonconformances`, `sim_routings`, `sim_routing_operations`, `sim_work_centres`, `sim_inspection_plans`) are SIMULATED demo data made by `python ml/production_demo.py` for the 77 trochoid pumps that have real production receipts (e.g. FG00849, FG00817), not real production data: EVERY answer from them says so (e.g. "in the simulated production records, ..."). Suppliers, lots, operators, defects and inspection values are synthetic.
- Only one thing is real: each finished-product order (order_level 'Finished product') has the quantity and date of one real 'SI' production receipt line of `fact_stock_ledger` (source_document_no = document_no, source_doc_row = doc_row). Its subassembly and machined-component orders feed it (parent_order_no, top_order_no); finished lot 'FL-TP-0001' = order 'PO-TP-0001' (sim_production_receipts).
- The real stock ledger has NO production orders: no document holds both an issue (MR) and a receipt (SI), so the real data cannot say which material went into which product. Real questions ("production value of SI receipts", "raw materials issued in Oct 2026", "which products did we produce most") are answered from `fact_stock_ledger`, never from the sim_ tables.
- The records always reconcile (checked before they are written): received + scrap = started per order; each operation's input = the good output of the one before; issued from a lot <= received into it and never before it was received; every issue at its lot's price, the order's material cost = its issues; operations in order between the order's start and finish, no two orders on one CNC machine at once; every key resolves to the BOM and route revision effective on order_date.
- Scrap % = scrap_qty / started_qty; yield % = good_qty / started_qty; first-pass yield % = (good_qty - rework_qty) / started_qty (per operation: (input_qty - scrap_qty - rework_qty) / input_qty). Reworked units passed afterwards and are in good_qty.
- Material variance = issued - good output x gross BOM quantity (sim_mbom_lines.gross_qty_per) per order and BOM line; in INR = actual_material_cost_inr - planned_material_cost_inr = quantity part ((issued - planned) x the standard price) + price part (lot prices against standard prices). A substitute counts as qty / ratio of the line's component.
- Operation time: planned = planned_setup_min + planned_run_min; actual = actual_setup_min + actual_run_min + downtime_min; time efficiency % = planned / actual x 100 (under 100 = slower than planned).
- Quality: first-pass acceptance % = results with attempt = 1 and result = 'Pass' / results with attempt = 1. Every 'Fail' has a non-conformance (nc_no). An open NC = status 'Open'; a recurring defect code = one on 2 or more NCs.
- Cost: planned = planned material + planned operations ((setup + run per unit x good output) / 60 x the work centre's hourly_rate_inr); actual = issues at lot prices + booked minutes (setup + run + downtime) / 60 x rate. scrap_material_cost_inr is already part of the actual material. Cost per finished unit = the finished-product order's material + the operation costs of its whole order tree (top_order_no), / good_qty.
- No work in progress: every simulated order is anchored on a receipt that has already happened, so all are 'Closed' or 'Completed'.
- Since 15-Dec the simulated records also have: the frozen BOM of every production order (`sim_order_requirements`: required_qty per line; issued = the order's sim_material_issues on bom_line_no = line_no, a substitute as qty / ratio; a later or proposed BOM revision never changes these lines), one serial number per finished pump (`sim_serials`, 'SN-TP-0015-001': status 'Released', 'Held' or 'Scrapped'), what each pump is made of (`sim_as_built_lines`: lot and motor serial per part; below the pump head the trace is per lot), approved substitutes and concessions (`sim_deviations`) and the instruments with their calibrations. Every inspection limit is an unverified project assumption (sim_inspection_plans.limit_source), not an approved specification.
- A pump is released only when its run test, insulation check, final inspection and its pump head lot's leak test passed and no NC of its order is open (sim_serials). The app's Production page also checks the required documents (sim_serials.required_documents) in its document registry; that check is not in ss_gold.
- The purchasing records behind the supplier lots (`sim_purchase_orders`, `sim_purchase_order_lines`, `sim_goods_receipts`, `sim_incoming_inspections`, `sim_outside_process_orders`, `sim_vendor_stock_moves`, `sim_supplier_invoices`, `sim_supplier_parts`, `sim_subcontractors`) are SYNTHETIC too: the real data still has no purchase orders or supplier invoices (see 'What is NOT in the SS Manufacturing data').

## What is NOT in the SS Manufacturing data - profit, payments, purchases, people

- Users are business people and often ask for things ss_gold does not hold. Answer every part that CAN be answered; for the rest, say plainly what is missing and why - never refuse the whole question.
- **Profit, margin, gross profit %, cost of sales per invoice**: NOT available - invoices and orders carry selling prices only, not what the sold items cost. (The stock ledger has movement costs and COGS per stock report, but they are not linked to invoices.) Offer: net sales, sales growth, average selling price, COGS value in a stock report. When the user asks for a profit % or profit growth BETWEEN two periods (e.g. this year vs last year), answer with the revenue of both periods and the revenue growth % (column revenue_growth_pct, calculated in SQL; this year vs last year on the same dates - see the example "What were total net sales this year and last year, and how much did they grow?") and add the MISSING line for true profit. The answer calls it revenue growth, never profit.
- **Payments received, outstanding / receivables, ageing, overdue payments**: NOT available - there is no payment data. Offer: invoiced value, open sales orders (orders not yet invoiced).
- **Purchase orders, suppliers, purchase prices**: NOT available as orders - only stock purchase movements (document prefixes PD / PU / PC) with their values in the stock ledger.
- **Unusual / anomalous invoices (odd prices or quantities, large credit notes, invoice alerts)**: NOT available - the app has no check for them. Offer: the invoices or credit notes of a period, a product's average selling price.
- **Employees, salaries, targets, budgets, competitors, market share**: NOT available. (Sales FORECASTS are available as model estimates: see 'ML results'.) Sales people exist only as names on orders and invoices (dim_sales_people).
- Mixed question example: "last year vs this year revenue and the profit percentage" -> answer the revenue comparison (same dates in both years) and add: "Profit % cannot be calculated: the SS Manufacturing data has selling prices but not the cost of the items sold."

## Data coverage - which dates have data

- ss_gold changes with every load (a full load; incremental batches are possible), so never assume a fixed last date - check the data itself:
  - invoices and notes: `SELECT document_type, MIN(invoice_date), MAX(invoice_date) FROM fact_invoice_lines GROUP BY document_type`
  - sales orders: `SELECT MIN(order_date), MAX(order_date) FROM fact_sales_order_lines`
  - stock reports: `SELECT DISTINCT report_date FROM fact_stock_ledger`
  - exchange rates: `SELECT rate_month FROM dim_fx_rates WHERE fx_rate_id <> -1`
  - load history: `load_log` (one row per table per run: run_type 'FULL' / 'INCREMENTAL', batch_name, loaded_at)
- The data loaded on 17-Nov-2026: sales orders 01-Apr-2024 to 31-Oct-2026; invoices 02-Apr-2024 to 31-Oct-2026; quarterly stock reports 30-Jun-2024 to 31-Oct-2026; no data after 31-Oct-2026. dim_calendar covers 01-Apr-2024 to 31-Mar-2027 (a date outside it has date_id -1).
- When a query for a period returns no rows, say there is no data for that period in ss_gold instead of reporting 0 sales.

## Writing the SQL for ss_gold (MySQL 8)

- Write ONE read-only SELECT (WITH ... SELECT is fine) on ss_gold tables only.
- Table names: dimensions start with dim_ (dim_calendar, dim_customers, dim_products, dim_fx_rates, dim_sales_people, dim_tax_codes, dim_stock_movement_types), facts with fact_ (fact_invoice_lines, fact_sales_order_lines, fact_stock_ledger); load_log has no prefix; ML results (estimates) start with ml_ (ml_sales_forecast, ml_customer_risk, ml_customer_segments, ml_cross_sell, ml_cross_sell_backtest, ml_reorder_plan, ml_material_forecast, ml_material_models, ml_maintenance_scores, ml_maintenance_models, ml_run_log); SIMULATED machine data starts with sim_ (sim_machines, sim_production_runs, sim_machine_readings, sim_machine_events). Column names have no prefix.
- Join dimensions on the foreign-key columns; join `dim_calendar` on the *_date_id column for months, sales months and financial years.
- Text values are exact: status 'Open' / 'Closed' / 'Canceled'; document_type 'INVOICE' / 'CREDIT_NOTE' / 'DEBIT_NOTE'; movement_type 'Closing balance' (small b) / 'Opening Balance'; sale_type 'Domestic' / 'Export' / 'Service'; financial_year '2627'; sales_month 'Oct 2026'.
- Dates as 'YYYY-MM-DD'; date keys as yyyymmdd numbers (20260920). Today = CURDATE().
- Money: `ROUND(SUM(...), 2)`. Top N: `ORDER BY ... DESC LIMIT N`.
- When an answer must name both the top and the bottom of a long list (highest and lowest, best and worst), label those rows in SQL in a `highlight` column (ROW_NUMBER() OVER (ORDER BY ...) = 1 from each end) and order the labelled rows first, so the answer never has to search the list.
- Do not use reserved words as aliases (lines, rows, order, group, year, range...): write order_lines, net_sales_inr.
