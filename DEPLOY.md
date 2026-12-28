# Deploying the SS Manufacturing Intelligence Platform

One Docker image runs two services (docker-compose.yml), next to their own Qdrant and MySQL:

- `mi-web` - the website: Django + the built React app, served by gunicorn. Static files (the React
  build and the admin's) are served by WhiteNoise, so DEBUG can be off. http://127.0.0.1:8094
- `mi-mcp` - the MCP server for other chatbots (http://127.0.0.1:8096/mcp), with the optional
  Cloudflare link (see the top of docker-entrypoint.sh).
- `mi-cad` (09-Dec) - the STEP reader of the Cost Estimator page, its own small image from `cad/` (CadQuery).
  No host port: only mi-web calls it. See section 9.

The image builds the React app itself (a Node stage), runs `collectstatic`, and copies `docs/` and
`pdfs/`. Secrets are never in the image: both services read `.env` when they start.

## 1. The .env keys

Already used on the laptop (see .env): `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL`,
`EMBED_MODEL`, `MYSQL_*`, `AI_GOLD_DATABASE`, `AI_DB_USER`, `AI_DB_PASSWORD`, `APP_DB_NAME`,
`APP_DB_USER`, `APP_DB_PASSWORD`, `QDRANT_API_KEY` (needed: it protects the compose Qdrant),
`QDRANT_COLLECTION` (default mi_docs), `QDRANT_PDF_COLLECTION` (default mi_pdfs), `MCP_ACCESS_KEY`, `MCP_AUTH`.
The data database and its read-only user are always `AI_GOLD_DATABASE=ss_gold` and `AI_DB_USER=ss_ai_reader`
(see section 6).

The AI model chain (18-Nov): every AI call (rewrite, route, SQL, answer, documents, general answer, AI chart)
tries these models in turn until one answers - 1) Groq main `GROQ_MODEL` on `GROQ_API_KEY` (id `groq-main`),
2) the same Groq model on a second Groq account's key `GROQ_API_KEY_2` (id `groq-main-2`), 3) the Groq backup
`GROQ_FALLBACK_MODEL` (qwen, id `groq-backup`). The two Groq main keys get the full request, the backup a
smaller one.

- `GROQ_API_KEY_2` (optional) - the API key of a second Groq account. When it is set and the first key's daily
  limit (or its per-minute limit) is reached, the same strong Groq model is asked on this key before the qwen
  backup. Without it the chain is Groq main + the backup, as before.
- Office PC: put `GROQ_API_KEY_2` in the office .env by hand (never in chat or git). An old `GEMINI_API_KEY`
  line in .env is simply not used any more and may be deleted.
- `AI_MODEL_CHAIN` (optional) - the order as ids, e.g. `groq-main,groq-main-2,groq-backup` (an id left out is
  not used).
- A model moves on after: its daily limit (it then rests 10 minutes), busy / unreachable (rests 2 minutes), a
  request too large even when made smaller, or any other error (a wrong key or model name is logged as a
  warning, never the key).
- The answer card names the model that answered and why it was not the first (e.g. "Groq gpt-oss-120b (2nd
  key) - Groq's daily limit on the first key was reached"). Admins can still choose one model in the chat's
  model dropdown (`GET /api/models`, "model" on `/api/ask`): then only that model is asked (no fallback) - when
  it is busy or used up the card says so and suggests Auto. Auto keeps the whole chain. `groq-main-2` is only
  listed when `GROQ_API_KEY_2` is set. Other users always get Auto.

### Company local LLM (optional)

The company's own model on a CPU server (any OpenAI-compatible server, e.g. Ollama) can be used as one more
model, id `local`. It is NOT part of Auto: it answers only when an admin picks "Local (...)" in the chat's model
dropdown. In `.env`:

    LOCAL_LLM_URL=http://10.x.x.x:11434/v1      (the base URL, ending in /v1 - this one is Ollama's)
    LOCAL_LLM_MODEL=llama3.1:8b                 (the model name on that server)
    LOCAL_LLM_API_KEY=...                       (only if the server needs a key)
    LOCAL_LLM_TIMEOUT=300                       (seconds for one AI call; default 300)
    LOCAL_LLM_THINKING=off                      (default off: a thinking model like Qwen3 answers at once;
                                                 with thinking on it can spend every token thinking)

Without `LOCAL_LLM_URL` / `LOCAL_LLM_MODEL` the dropdown shows "Local" greyed out with the reason.

Check it (sends one tiny message, shows the reply and the seconds it took):

    venv\Scripts\python.exe manage.py check_local_llm                (laptop)
    docker compose exec mi-web python manage.py check_local_llm      (office PC)

- The server's context must be at least 16,000 tokens - the app's requests are big. Ollama: set `num_ctx`
  for the model, or `OLLAMA_CONTEXT_LENGTH=16384` for the Ollama server.
- On a CPU an answer can take a few minutes. The page says so while it waits, and it does not give up by
  itself; the answer is saved in History when it is ready. A proxy in front of the site (section 5) may need a
  longer `proxy_read_timeout` (e.g. `900s`) for the local model.
- Keys and addresses only in `.env` (never in chat or git).
- After a `.env` change on the office PC: `docker compose up -d` (the containers read `.env` when they start).

For the website in production:

- `DJANGO_SECRET_KEY` - a long random value; the site does not start without it when DEBUG is off.
- `DJANGO_DEBUG` - the laptop keeps `True`. The `mi-web` container ignores it and runs with DEBUG off
  (`DOCKER_DJANGO_DEBUG`, default False). Never turn DEBUG on for a site other people use.
- `ALLOWED_HOSTS` - the names the site is opened with, comma separated, e.g.
  `mi.example.com,localhost,127.0.0.1`. Missing = `localhost,127.0.0.1` (as before).
- `CSRF_TRUSTED_ORIGINS` - the https address(es) people use, e.g. `https://mi.example.com`.
  Needed for signing in and asking through a public name; missing = none (fine on 127.0.0.1).
- `DJANGO_BEHIND_HTTPS_PROXY=on` - when a proxy or tunnel ends https in front of the site.
- `DJANGO_SECURE_COOKIES` - with DEBUG off the sign-in cookies go only over https (browsers still allow
  them on http://localhost and 127.0.0.1). `off` only for a test over plain http from another machine.

Docker only (in .env or the shell): `DOCKER_MYSQL_ROOT_PASSWORD` (needed: the admin password of the MySQL
container - a long random value), `DOCKER_MYSQL_HOST` (default `mysql` = the MySQL container; another
server's name to use that one instead), `MI_MYSQL_PORT` (3307: MySQL on 127.0.0.1 of this PC, for a MySQL tool),
`MI_WEB_PORT` (8094), `MI_MCP_PORT` (8096), `MI_WEB_WORKERS` (1) and `MI_WEB_THREADS` (8),
`PUBLIC_LINK` / `CLOUDFLARE_TUNNEL_TOKEN` (the MCP link only), `MI_MIGRATE=off` / `MI_INGEST=off`
(skip the start-up steps below).

The search model's load (21-Dec, optional, in .env): `EMBED_BATCH` (default 8) = notes per model run in
`ingest_docs` / `ingest_pdfs` (smaller = less memory, a little slower), `EMBED_THREADS` (default 2) = CPU threads
of the search model, in the ingest commands and in the running website / MCP server. Before 21-Dec the model ran
all ~200 notes in one go on every core (over 6 GB of memory), and the run was killed on the shared Docker host.

The Data Catalog page (21-Dec, optional, in .env): `OM_URL`, `OM_API_TOKEN`, `OM_TIMEOUT` - see section 12.

## 2. Build and start

    docker compose build
    docker compose up -d
    docker compose logs -f mi-web mi-mcp

At the first start the container that gets there first runs `migrate`, then builds the search
indexes when they are empty: `ingest_docs` (the SQL notes) and `ingest_pdfs` (the PDFs). That takes a
few minutes and downloads the search model once (~210 MB, kept in the model_cache volume). The other
container waits for it (a lock in the app_data volume). After a change to `docs/` or `pdfs/`, build the
index again. On the shared Docker host run it as a one-off container, at a quiet time (its memory is not
added to the running website's container, and if it is stopped the website keeps running):

    docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_docs
    docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_pdfs

`ingest_docs` prints the chunks per file, `Vector DB: Qdrant - http://qdrant:6333`,
`Embedding: BAAI/bge-base-en-v1.5, 8 texts per batch, 2 threads`, then `embedded 8 / 201` ...
`embedded 201 / 201`, `Done: 201 new, 0 changed, 0 removed, 0 unchanged - 201 chunks in Qdrant -
http://qdrant:6333 (collection mi_docs) in ... s` and `Peak memory: ... MB`. From 24-Dec a later run does only
what changed: it embeds and writes the new and the changed notes, deletes the ones that are gone and leaves the
rest alone (nothing changed = done in seconds, the search model is not loaded); the first run after this update
does every note once. `ingest_docs --full` embeds everything and writes the whole collection again, as before.
Every needed vector is made before anything is written or deleted: a run that fails while
embedding prints a `CommandError: Embedding failed after ... The old collection was kept.` line and the chat
keeps working on the old notes. Even lighter (slower): add `-e EMBED_BATCH=4 -e EMBED_THREADS=1` after `--rm`.
(`docker compose exec mi-web python manage.py ingest_docs` also works, but runs inside the website's container.)

Check: http://127.0.0.1:8094/ shows the sign-in page, http://127.0.0.1:8094/admin/ the admin sign-in.
Make the first staff user with `docker compose exec mi-web python manage.py createsuperuser` (only when
the History database has none yet).

Others reach the site only through an https proxy or a tunnel pointed at port 8094 (the compose file
publishes it on 127.0.0.1 only). Then set `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and
`DJANGO_BEHIND_HTTPS_PROXY=on`.

## 3. MySQL in Docker (branch docker-mysql)

The compose file runs MySQL 8.4 itself (service `mysql`), so the PC needs only Docker - no MySQL install.

- The data files are in the Docker volume `mysql_data`. They stay when the containers stop, when the PC
  restarts, after `docker compose down` and after an update of the app. They are deleted only when the
  volume itself is removed.
- On every start the small service `mysql-setup` runs `docker/mysql-setup/databases-and-users.sh`: it makes
  the data schema (`AI_GOLD_DATABASE`), the app's schema (`APP_DB_NAME`) with its user (`APP_DB_USER`, all
  rights there only) and the read-only AI user (`AI_DB_USER`, SELECT on the data schema only), when they are
  missing. Names and passwords come from `.env`; it drops nothing, and a password changed in `.env` reaches
  MySQL at the next `docker compose up -d`. (`DOCKER_MYSQL_ROOT_PASSWORD` itself is fixed at the first start.)
- `mi-web` and `mi-mcp` start only after MySQL answers and that setup ended well. MySQL is reachable from the containers as
  `mysql:3306` and from this PC as `127.0.0.1:3307` (`MI_MYSQL_PORT`) - never from other machines.

### First start on a new PC (e.g. the office computer)

1. Install Docker Desktop and Git. `git clone` the repo, `git checkout docker-mysql`.
2. Copy by hand (they are not in git): `.env` and the folders `inputdata/` and `inputdata_batches/batch_001/`.
   In `.env` add `DOCKER_MYSQL_ROOT_PASSWORD=<a long random value>`; `QDRANT_API_KEY` and `DJANGO_SECRET_KEY`
   must be set, and the data database and its read-only user must be `AI_GOLD_DATABASE=ss_gold` and
   `AI_DB_USER=ss_ai_reader` (with `AI_DB_PASSWORD`).
3. `docker compose up -d --build` - builds the image, starts MySQL, Qdrant, the website and the MCP server.
   The first start takes a few minutes (the search indexes are built once).
4. Load the data once: `docker compose --profile load run --rm loader` (fills `ss_gold` from `inputdata/`),
   then the batch: `docker compose --profile load run --rm loader --batch inputdata_batches/batch_001`.
   Then build the search indexes again (one-off containers, see section 2):
   `docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_docs` and
   `docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_pdfs`.
5. Make the first sign-in: `docker compose exec mi-web python manage.py createsuperuser`.
6. Open http://127.0.0.1:8094.

Later: `docker compose up -d` starts everything again; after a `git pull`, `docker compose up -d --build`.

### Backup and restore (the chats, history and users)

`ss_gold` can always be made again with the loader; the app's schema cannot. Back it up before updates:

    docker compose exec mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqldump -uroot --single-transaction --databases "$APP_DB_NAME" > /backups/app_$(date +%Y%m%d_%H%M).sql'

The file is written into `backups/` next to the compose file (not in git). Restore one:

    docker compose exec mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot < /backups/<file>.sql'

### Another MySQL server instead

Set `DOCKER_MYSQL_HOST` (and `DOCKER_MYSQL_PORT`) to that server. Its admin must make the same two users for
the address the containers come from - the app user with all rights on the app schema only, the AI user with
SELECT on the data schema only (never more). A MySQL installed on this PC: `DOCKER_MYSQL_HOST=host.docker.internal`.
The `mysql` container still starts; it is simply not used.

## 4. Static files and DEBUG - good to know

- `npm run build` (frontend/) writes the React app into `portal/static/portal/app/`;
  `python manage.py collectstatic` copies every static file into `staticfiles/` (both not in git).
  The image does both itself.
- With DEBUG off, WhiteNoise serves `/static/...` from `staticfiles/` (gzip, and Vite's hashed files
  are cached for a year). With DEBUG on (the laptop's runserver) it reads them from the app folders.
  So after a new React build on the laptop with DEBUG off, run collectstatic again.
- Every address that is not `/api/`, `/admin/` or `/static/` gets the React page (also with DEBUG off);
  the view reads `portal/static/portal/app/index.html`, which the image holds.
- The image name is `manufacturing-intelligence:latest` (was `manufacturing-intelligence-mcp`).

## 5. The streamed answer (Ask page) and proxies

The Ask page asks through `POST /api/ask/stream`: the reply is one JSON object per line
(`application/x-ndjson`) sent while the question runs - each step as it starts, then the answer piece by
piece, then the finished card. `/api/ask` (one JSON reply) is still there: the page falls back to it when
the stream cannot be used, and the MCP server and the eval use the plain path anyway.

- gunicorn (`mi-web`: 1 worker, 8 threads, the gthread worker) sends each line as it is written; nothing
  to set. One streamed question keeps one of the 8 threads busy until it ends - the same as `/api/ask`.
  `--timeout 300` is gunicorn's check that the worker is alive, not a limit per request.
- WhiteNoise only serves `/static/...`; it does not touch the API. Django has no GZip middleware here (with
  one, Django still compresses a stream line by line).
- The stream says `X-Accel-Buffering: no` and `Cache-Control: no-cache`, so nginx passes each line on at once.
  Another proxy in front of port 8094 must not buffer the reply either, e.g. nginx without that header:
  `location /api/ask/stream { proxy_pass http://127.0.0.1:8094; proxy_buffering off; proxy_read_timeout 300s; }`
  (Apache: `SetEnv proxy-sendchunked 1` and no `mod_deflate` on that address). A proxy that buffers does no
  harm: the steps and the answer then arrive together at the end, as with `/api/ask`.
- When the browser closes or reloads the page during a stream, the question still runs to the end and is
  saved in History (as with `/api/ask`); only nothing more is sent.

## 6. The company data: the database ss_gold and the loader

The data questions read SS Manufacturing's (synthetic) sales, stock and master data from the MySQL database
`ss_gold`, through the read-only user `ss_ai_reader` (SELECT on ss_gold only). `loader/load_gold.py` builds
ss_gold from the input files and writes into no other database, so another project's database on the same
MySQL server is never touched. A sales month runs from the 21st of the previous month to the 20th
(`dim_calendar.sales_month`, e.g. 21-Sep-2026 .. 20-Oct-2026 = 'Oct 2026').

1. The input files are not in git. Copy them next to `manage.py`: the folder `inputdata/` (the base files)
   and the folder `inputdata_batches/batch_001/` (one incremental batch).
2. In `.env` (the loader stops when the names are different):

       AI_GOLD_DATABASE=ss_gold
       AI_DB_USER=ss_ai_reader
       AI_DB_PASSWORD=<a password for the read-only user>

3. Load, on the laptop (the MySQL admin login is `MYSQL_USER` / `MYSQL_PASSWORD` in `.env`):

       venv\Scripts\python.exe loader\load_gold.py
       venv\Scripts\python.exe loader\load_gold.py --batch inputdata_batches\batch_001

   The first command drops and rebuilds every ss_gold table from `inputdata/` and makes / updates
   'ss_ai_reader'@'localhost'; the second merges the batch (nothing dropped; running it twice changes nothing).
   `load_log` shows each run. Then build the search indexes again: `python manage.py ingest_docs` and
   `python manage.py ingest_pdfs`.

22-Dec (owner decision): the product categories GCI and YTH-PARTS are not loaded (`EXCLUDED_CATEGORIES` in
`loader/load_gold.py`): their products (client category, SAP segment, or a description starting with the name) and
every sales order line, invoice / note line and stock row of them are dropped and counted (load_log.fixes, skipped_rows;
the loader prints the counts and how many customers are left without an invoice line). Every row that stays keeps
its id, so the sim_* / ml_* tables still match. After pulling this change, load again and rebuild the derived data, in
this order: the full load and the batch (above, or section 3 point 4 on the office PC), then the generators of section
7 in their order (`ml/bom_demo.py` first, then `ml/run_ml.py --only maintenance`, production, supply, order-to-sale,
lifecycle, assumptions register), then the whole `ml/run_ml.py`, then `ingest_docs` and a restart of mi-web / mi-mcp.
Every total, chart and ML number changes (about a third of the net sales were these two categories).

## 7. ML: forecast, customers at risk, groups, cross-sell, raw-material reorder plan

`ml/run_ml.py` reads ss_gold, trains six small models (scikit-learn, statsmodels) and writes their results back
into ss_gold as `ml_*` tables (only ml_* tables, only inside ss_gold - it refuses anything else). The raw-material
reorder plan (25-Nov) writes three tables: `ml_reorder_plan`, `ml_material_forecast` and `ml_material_models`; it
replaces the old stock run-out estimate. The cross-sell suggestions (25-Nov, market-basket analysis of the invoices)
write two tables: `ml_cross_sell` and `ml_cross_sell_backtest`; they replace the old products-bought-together
table `ml_product_pairs`. The sales forecast (10-Dec) writes two tables: `ml_sales_forecast` (now also with the wider
95 % range: `low_inr_95`, `high_inr_95`, `low_units_95`, `high_units_95`) and `ml_forecast_coverage` (how often the
80 % / 95 % ranges held the actual sales in a rolling backtest: hits, tested, observed coverage % - the range's
80 % / 95 % is its target, never a guarantee). All the ml_* result tables: `ml_sales_forecast`, `ml_forecast_coverage`,
`ml_customer_risk`, `ml_customer_segments`,
`ml_cross_sell`, `ml_cross_sell_backtest`, `ml_reorder_plan`, `ml_material_forecast`, `ml_material_models`,
`ml_demand_forecast`, `ml_demand_models`, `ml_demand_coverage`, plus
`ml_run_log`. run_ml drops the tables of retired models itself (`RETIRED_TABLES` in
`ml/db.py`: `ml_stock_runout`, `ml_invoice_alerts`, `ml_product_pairs`), so no manual DROP is needed after pulling this change. The ML Dashboard
page (`/api/insights`) and the AI read them as the read-only user. It also writes each model's training data
as CSV into `ml_inputdata/` (the ML's input files, next to `inputdata/`; not in git; `ml_inputdata/README.md` says what each file is). The models work "as of" the
newest invoice date (ml_run_log.data_to), not today. One run takes about 13 minutes on the laptop (run 10, 10-Dec: sales
forecast 687 s, reorder plan 76 s, the rest about 1-6 s each; ml_run_log.seconds). Before 10-Dec it took 3-4 minutes
(sales forecast 120-150 s): the forecast now trains the same model again for 16 past origin months (the rolling
backtest that checks and sets its ranges; `ROLL_START` in `ml/forecast.py` - a later start is quicker but tests
fewer months). The product demand forecast (10-Dec, `ml/demand_forecast.py`: units per finished product and CALENDAR
month for material planning; tables `ml_demand_forecast`, `ml_demand_models`, `ml_demand_coverage`) adds about 10-14
minutes more (566 s on an idle laptop, 804 s with other work running: it trains its models again for 18 past cutoff months), so a whole run is now about
23-27 minutes. That step alone: `python ml/run_ml.py --only demand_forecast` (add `--dry-run` to train without writing;
its ml_run_log line replaces the scenario's line in the latest run; the other ml_* tables are left as they are). On the
Docker office PC: `docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py --only demand_forecast`.
Use `--only` for a first fill or a retrain on unchanged data; after a data load run the whole pipeline, so every
result is as of the same data_to, and run it once a calendar month has closed (the demand forecast uses complete
calendar months only: data to 31-Oct gives Nov-Apr; data to 15-Nov still gives Nov-Apr). The material plan reads
`ml_demand_forecast`, so run its step after this one. Run it again after every data load (full or batch). After pulling this change run it once: the
ML Dashboard shows the forecast without the range check until `ml_forecast_coverage` is there.

On the laptop (the MySQL admin login of `.env`, like the loader):

    venv\Scripts\python.exe ml\run_ml.py          (or: venv\Scripts\python.exe manage.py run_ml)
    venv\Scripts\python.exe ml\run_ml.py --dry-run   (train + CSV files only, nothing written to MySQL)

In the office Docker (branch docker-mysql), after the data load, with the loader service's admin settings:

    docker compose build
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py
    docker compose restart mi-web mi-mcp

- `docker compose build` once after pulling this change: the image must hold `ml/` and the two new libraries.
- `--entrypoint python` because the loader service's own entrypoint is `loader/load_gold.py`.
- The CSV files land in `ml_inputdata/` on this PC (the loader service mounts it), next to `inputdata/`.
- The restart only after the FIRST run (when the ml_* tables are new - also the first run that writes the
  three reorder plan tables and the two cross-sell tables): the AI's list of allowed tables is read once per process. The ML Dashboard page reads the tables fresh and needs no restart.

Where the ML questions are asked (09-Dec): in the Assistant, the same chat as every other question - there is no
separate ML Insights chat any more. The AI's SQL step itself recognises an ML question (it replies
`ML_QUESTION: <kind>`, no keyword rules); the app then asks the same question again at once with ML help (more
notes searched, every ml_ table shown, a short ML note) and answers it with SQL, table and chart. Only ML questions
cost this one extra AI call. Old `/insights` links open the Assistant, old ML Insights chats open there and still get
ML help, and old answers with the "ask it in ML Insights" status stay in History with an "ask again" button. The
MCP server answers ML questions the same way. The ML Dashboard page stays; its "Ask about this" buttons ask in the
Assistant. On the office PC this change needs only the usual update (pull, `docker compose up -d --build`,
`ingest_docs`); `ml/run_ml.py` need not run again - the ml_* tables stay as they are.

Predictive Maintenance (09-Dec, the Machine Health page `/api/maintenance`): run_ml's step `maintenance`
(`ml/maintenance.py`, about 2 s) first makes SIMULATED machine data - 4 machines, about 370 runs of FG01116, FG01656
and FG00006 on their real production days (24-Dec: and other working days, so that each machine has 1 - 2 runs in every
14 days) (22-Dec: FG01116 and FG01656 replace FG01484 and FG00542), 48 readings each, fault events - and writes it as `sim_machines`,
`sim_production_runs`, `sim_machine_readings`, `sim_machine_events` (the only non-ml_ tables run_ml may write; the same
data on every run), then trains its model and writes `ml_maintenance_scores` and `ml_maintenance_models`. The office
command is unchanged: after pulling, `docker compose build`, then
`docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py`, then
`docker compose restart mi-web mi-mcp` (the AI must see the 6 new tables) and `ingest_docs` (the new docs pieces).
10-Dec: the simulation has 4 fault types (Tool Wear, Heat Dissipation, Power, Overstrain Failure) - after pulling, run
the step again (`... loader ml/run_ml.py --only maintenance`) and `ingest_docs`; until then the page shows the older
run's two fault types.
24-Dec: more machine runs (one or two per machine and 14 days) for the 14-day failure forecast. After pulling and
building, in this order (the first avoids the production orders' busy times, so `ml/production_demo.py` need not run
again; the second makes one maintenance work order per fault again, a few seconds):

    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py --only maintenance
    docker compose --profile load run --rm --entrypoint python loader ml/order_to_sale_demo.py --work-orders-only

then `docker compose exec mi-web python manage.py ingest_docs` and `docker compose restart mi-web mi-mcp`.
24-Dec (later the same day): the older machine of each type (MC01, MC04) now has more fault runs than the newer one
(MC02, MC03) - only the runs of the 14-day blocks changed, the models are the same. After pulling and building run
the same two commands in the same order, then `ingest_docs` and the restart as above.

Production records (14-Dec, stage 2 of the production digital thread, `docs_design/production_thread_data_model.md`):
`ml/production_demo.py` makes SIMULATED production records of every TP trochoid pump of the BOM demo that has real
receipts (77 pumps since 14-Dec; `--scope pilot` = only the first pilot FG00849 and FG01241) - one
finished-product order per real `SI` receipt line (1,316), their pump head and machined-part orders, routes, work
centres, lots, issues, operation logs, inspections, non-conformances and receipts - and writes them as 11 `sim_`
tables (`sim_work_centres`, `sim_routings`, `sim_routing_operations`, `sim_inspection_plans`,
`sim_production_orders`, `sim_material_lots`, `sim_material_issues`, `sim_operation_logs`,
`sim_inspection_results`, `sim_nonconformances`, `sim_production_receipts`; every row `synthetic = 'Y'`; the same
rows on every run). It is not a step of run_ml and writes nothing into `ml_run_log`. Run it AFTER `ml/bom_demo.py`
and the run_ml step `maintenance` (it reads their tables, never changes them), and again after a data load (new
`SI` lines give new orders). It checks the six reconciliation rules first and writes nothing when one fails; add
`--dry-run` to check without writing. About 2 - 3 minutes (7,856 orders, about 1.4 lakh inspection results); the
BOM demo must cover every trochoid pump first (`ml/bom_demo.py`, whose default is now all 1,101 products of the three
families).

    venv\Scripts\python.exe ml\production_demo.py --dry-run
    venv\Scripts\python.exe ml\production_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py

The chat and the data dictionary do not know these tables yet (stage 4), so no restart or `ingest_docs` is needed
for them now.

18-Dec: the simulated data covers EVERY sold product of the seven families (not only the 77 trochoid pumps).
`ml/bom_demo.py` now makes 4,120 products in 7 families; `ml/production_demo.py` (default `--scope all`) makes one
finished-product order per real `SI` line plus, for a sold product without any SI receipt, one order per invoiced
calendar quarter (146,182 orders, 318,645 serials, 2.3 million as-built lines, 2.2 million inspection results). It
builds in chunks, checks each one and writes into staging tables that replace the old tables only at the end, so a
failed run leaves the old data as it was. ss_gold grows from about 0.6 GB to about 3.8 GB (have 5 GB free on the
MySQL disk). Run the generators in this order, each after the one before has finished (laptop times; the office PC
may differ); the dry runs are optional checks that write nothing:

    docker compose --profile load run --rm --entrypoint python loader ml/bom_demo.py                  (about 20 s)
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py --only maintenance (about 5 s)
    docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py --dry-run (about 11 min)
    docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py           (about 20 min)
    docker compose --profile load run --rm --entrypoint python loader ml/supply_demo.py               (about 1.5 min)
    docker compose --profile load run --rm --entrypoint python loader ml/order_to_sale_demo.py        (about 5 min)
    docker compose --profile load run --rm --entrypoint python loader ml/lifecycle_demo.py            (about 6.5 min)
    docker compose --profile load run --rm --entrypoint python loader ml/assumptions_register.py      (a few seconds)

About 35 minutes in all; the largest step needs about 1.1 - 1.4 GB of RAM in the loader container. Then run
`ingest_docs` (new data dictionary and business rule pieces) and `docker compose restart mi-web mi-mcp`.

18-Dec (page speed, with the full data; 19-Dec: the Analytics & ML Insights page is removed, an old /analytics address
opens the Product Lifecycle): the Product Lifecycle and Analytics & ML Insights pages no longer read the
big sim_ tables whole. One product / order / serial reads only its own rows (its order trees, BOM tree, serials,
allocations and shipments, by key on indexed columns); the company-wide numbers are worked out by MySQL as sums
(GROUP BY / COUNT / SUM, one query per KPI family). The 30 s limit per SELECT is unchanged; each page module still
keeps its reads a few minutes (in-process cache, 300 s). Four new indexes for these reads (`sim_material_issues`,
`sim_operation_logs`, `sim_inspection_results`, `sim_as_built_lines`; list in
`docs_design/production_thread_data_model.md` section 13.5) are part of `ml/production_demo.py`: on the office PC they
come with the next generator run - nothing to add by hand.

The new app code needs the full generator data: started before it, the pages show "not generated yet". So on the
office PC update in this order:

    git pull
    docker compose build                (the new image; the running mi-web / mi-mcp keep the old code meanwhile)
    (the eight generator steps above, in that order, each after the one before has finished)
    docker compose up -d                (mi-web and mi-mcp now start with the new code)
    docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_docs   (at a quiet time, section 2)

Have about 5 GB free on the MySQL disk and about 1.4 GB of free RAM for the loader container (the office PC shares
Docker with other apps). The first page loads after the update are the slowest (the caches are empty).

Customer lifecycle records (17-Dec, `docs_design/lifecycle_model.md`): `ml/lifecycle_demo.py` makes SIMULATED RFQs and
quotes (one won line per real sales order line plus made-up lost / open / not-quoted enquiries, win rate about
35 - 40 %), one simulated payment per real invoice, warranty terms per product family, and service tickets and
warranty claims of the delivered trochoid pumps (18-Dec: of the delivered units of every family), as 5 `sim_` tables
(`sim_rfqs`, `sim_customer_payments`, `sim_warranty_terms`, `sim_service_tickets`, `sim_warranty_claims`; every row
`synthetic = 'Y'`; the same rows on every run). It is not a step of run_ml and writes nothing into `ml_run_log`. Run
it AFTER `ml/order_to_sale_demo.py` (it reads sim_order_margins, sim_serial_allocations, sim_shipments,
sim_returns_warranty and the production tables, never changes them), and again after a data load (new orders and
invoices give new RFQs and payments). It checks its rules first and writes nothing when one fails; add `--dry-run` to
check without writing. About 1 - 2 minutes (about 2.6 lakh RFQ lines).

18-Dec: it also makes `sim_service_visits` - the after-sale visits of every delivered unit (installation and
commissioning, preventive maintenance every 6 months with the next one 'Scheduled', a warranty inspection, the
complaint visits of the tickets), about 11 lakh rows (~0.4 GB with its indexes). They are built, checked and inserted
in chunks into `sim_service_visits_build`, which replaces `sim_service_visits` only when every check holds. The whole
run now takes about 6.5 minutes on the laptop (dry run about 1.5 minutes), at most about 1 GB of RAM. The new index
`ix_sim_serial_allocations_customer_id` is declared in `ml/order_to_sale_demo.py`: it comes with the next run of that
generator (or once by hand: `ALTER TABLE sim_serial_allocations ADD INDEX ix_sim_serial_allocations_customer_id
(customer_id)`, a few seconds).

    venv\Scripts\python.exe ml\lifecycle_demo.py --dry-run
    venv\Scripts\python.exe ml\lifecycle_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/lifecycle_demo.py

The Knowledge graph reads these tables (RFQ, plan, shipment, serial, ticket and claim cards); without them it simply
shows no lifecycle bands. After the first run on the office PC run `ingest_docs` (the new data dictionary and
business rule pieces) and `docker compose restart mi-web mi-mcp`.

## 8. Before a demo: test each model

The golden questions (`portal/evals/questions.py`) are asked with ONE model of the chain - as an admin's model
choice, so no other model answers - graded against our own SQL and scored in `eval_results/scores.csv`.
Nothing goes into History. On the laptop (Qdrant running; add `--memory-store` when it is not):

    venv\Scripts\python.exe manage.py run_eval quick --model groq-main      (15 questions, the Assistant)
    venv\Scripts\python.exe manage.py run_eval ml --model groq-main-2       (10 ML questions, asked in the Assistant)
    venv\Scripts\python.exe manage.py run_eval ml --model groq-backup --ids N32 N33   (only these + their chat)

- `--model`: `groq-main` (= `main`, the default), `groq-main-2` (needs `GROQ_API_KEY_2`), `groq-backup`
  (= `backup`). A model not set up in .env (or not in `AI_MODEL_CHAIN`) is refused before anything is asked.
- Token cost (estimate): about 7,000 tokens a question, 11,000 a follow-up - `quick` about 105,000, `ml` about
  85,000. A run stops before 70 % of a model's daily 200,000 Groq tokens (minus what the app used in the last
  24 hours), so a Groq model gets ONE set a day - run it the day before the demo, not on the day. Each Groq
  key has its own daily tokens, so `groq-main-2` can get its own set on the same day.
- Read the result lines: FAIL / PARTIAL with the reason (e.g. `missing 53.7`, `says 'you can ask me'`); the
  answers are in `eval_results/<set>_<model>_<date>.json`. A model with FAILs in `ml` should not be the one
  chosen for a demo of the ML answers.
- The golden questions that were asked in ML Insights chats are asked in the Assistant since 09-Dec, so each ML
  question there also costs the one extra AI call of the ML rerun (section 7).

## 9. CAD Cost Estimation: the Cost Estimator page and the STEP reader (mi-cad)

09-Dec. The Cost Estimator answers "what would this part cost to make with this material, route and batch size?".
The costing rule (`portal/cost.py`): material = raw stock weight per part x INR/kg (else volume x density); each
operation = setup minutes / batch + run minutes per part, in hours x the hourly rate; machining = their sum; per
part = material + machining; batch = per part x batch quantity. Direct costs only (no overheads or margin).

- Records (the History database, migration `0022_cost_estimation`): `CadPart` (item code + drawing revision + STEP
  file + geometry + raw stock), `MaterialRate`, `CostRoute` / `CostOperation`, `CostEstimate` (each person's
  estimates), `CostModelRun` (the model's trainings). Everything the demo fills is marked simulated.
- The STEP files and the model file live in the app's data folder: `/app/data` in Docker (the app_data volume:
  `cad_files/` and `cost_model/cost_model.joblib`), `data/` next to `manage.py` on the laptop (not in git).
  `APP_DATA_DIR` in `.env` moves it.
- The STEP reader is its own small service `mi-cad` (`cad/service.py` + `cad/Dockerfile`: python 3.11-slim with
  CadQuery / OpenCascade from pip wheels - no conda). It has NO host port: only `mi-web` calls it, at
  `CAD_SERVICE_URL` (compose sets `http://mi-cad:8000`). It accepts `.step` / `.stp` up to 20 MB, reads each file
  in a temporary folder in a child process with a 60 s limit (`CAD_PARSE_TIMEOUT`), and keeps nothing. Its image is
  large (over 1 GB: OpenCascade + VTK); it needs no `.env`, no volume and no database.
- When mi-cad is not running (or not built) the page says "The STEP reader is not running - enter the geometry by
  hand" and still estimates from typed geometry. On the laptop it can run without Docker from its own Python
  environment (never the website's venv): `pip install -r cad/requirements.txt` there, then
  `python cad/service.py --host 127.0.0.1 --port 8044` (the website looks for it at that address).
- Whole pumps (23-Dec, migration `0029_cost_pumps`): one STEP file with many bodies, or up to 40 part files chosen
  together (20 MB each, 60 MB in all), are read by `POST /assembly` of mi-cad (up to 180 s, `CAD_ASSEMBLY_TIMEOUT`)
  and kept per person as `CostPump` + `CostPumpPart`, with the files in `cad_files/pumps/<user>/`. Only the person sees
  them; the newest 10 are kept. mi-cad and mi-web must be rebuilt together: an older mi-cad reads single parts only.

- Market prices (23-Dec, migration `0031_market_prices`): `portal/market_prices.json` holds researched prices (materials
  per kg by stock form, bearings, motors, couplings, screws, seals, valves), each with its sources and the day it was
  read. The page labels them "Market price", "Estimate, to be confirmed" (a weak source, or the nearest size) or "Your
  price" (typed over it). Nothing is fetched from the web by the app. Machine rates per hour stay the company's own.
- To refresh the prices: replace `portal/market_prices.json` with a newer file of the same shape and keys, run the tests
  (`portal/tests/test_cost_prices.py`), rebuild mi-web (the file is part of the image; on the laptop restart the server),
  then run `seed_cost_demo` - it checks the file first and puts the material prices into `MaterialRate`. A rate entered
  for real (simulated = False) is never overwritten and always wins. Prices typed for a pump stay; saved estimates keep
  their numbers; every pump shows the new prices the next time it is opened.

First time, and after pulling the market prices (office PC; the migrations run when mi-web starts):

    docker compose build mi-web mi-cad
    docker compose up -d
    docker compose exec mi-web python manage.py seed_cost_demo      (material prices, simulated routes and parts; safe to repeat)
    docker compose exec mi-web python manage.py train_cost_model    (1-2 minutes; RM0011 kept back for the demo)

On the laptop:

    venv\Scripts\python.exe manage.py migrate
    venv\Scripts\python.exe manage.py seed_cost_demo
    venv\Scripts\python.exe manage.py train_cost_model

- `seed_cost_demo` checks the item codes in ss_gold (read-only user); `--no-item-check` skips that. It never
  overwrites a row entered for real (simulated = False).
- The model's labels come from the costing rule with simulated rates and times, so its error (MAE, INR per part,
  whole designs held out) shows how closely it reproduces the rule - not real job costs. Train it again after the
  rates or routes change. The catalog's STEP files are in `portal/cost_samples/`. The
  whole pumps to upload by hand are in `data/pump_step_files/` on the laptop only, not in git.
  `reader_results.json.gz` holds the reader's drawings and 3D models of the catalog files, shown when mi-cad is off.
- After new catalog STEP files (23-Dec) run `seed_cost_demo`, then `train_cost_model`, once: the seed replaces the
  stored files that differ, and never those of a part entered for real.
- Only this service is added to the shared Docker: one more container, no port on the office PC, no change to
  the other apps.

## 10. Production document registry (14-Dec)

Records in the History database (migration 0024_document_registry); files in the app data folder under documents/
(Docker: /app/data/documents on the app_data volume; laptop: data/documents). This is not the Documents page (the
chat's company PDFs). 18-Dec: the registry's own page and its /api/registry addresses were removed; the records and
this seed stay, because the Product Lifecycle page checks a pump's test report in the registry.

Office PC (after `ml/production_demo.py` has written its sim_ tables):

    docker compose exec mi-web python manage.py migrate
    docker compose exec mi-web python manage.py seed_production_documents

Laptop:

    venv\Scripts\python.exe manage.py migrate
    venv\Scripts\python.exe manage.py seed_production_documents

Run seed_cost_demo first, so the STEP files exist to copy in. Run the seed again after ml/production_demo.py has
written its sim_ tables, to add the work instructions, material certificates and the order and lot links. It is safe
to repeat; after the records were generated again (14-Dec: all 77 trochoid pumps, the orders numbered anew) it moves
its own order and lot links to the right drawing and says how many it removed. With all pumps it registers about
1,100 placeholder documents and 16,000 links (a few minutes); with the records of every product (section 13) about
23,000 documents and 153,000 links (about 45 minutes). --no-warehouse registers only the STEP files.

## 11. Page chat assistant (18-Dec)

The round robot button on every signed-in page (POST /api/page-help/start and /api/page-help/ask). Nothing to
configure and no migration: it uses the same Groq keys and model chain (GROQ_API_KEY, GROQ_API_KEY_2,
GROQ_FALLBACK_MODEL, AI_MODEL_CHAIN) as the Assistant. The greeting and its 3 suggestions cost 0 tokens; a question
about the page is one short AI call (~700 tokens); a new data question is handed to the Assistant and costs what an
Assistant question costs (it is saved in History). Each user may ask 10 times a minute. After an update just rebuild
(`docker compose up -d --build`). Design: docs_design/page_help.md.

19-Dec: the panel's answer is streamed word by word through `POST /api/page-help/ask/stream` (Server-Sent Events,
`text/event-stream`); `/api/page-help/ask` stays and the panel falls back to it when the stream cannot be used. Nothing
to configure: gunicorn sends each event as it is written, the reply says `X-Accel-Buffering: no` and
`Cache-Control: no-cache`, and Django has no GZip middleware. A proxy in front of port 8094 must not buffer or
compress `text/event-stream` either, e.g. nginx: `location /api/page-help/ask/stream { proxy_pass
http://127.0.0.1:8094; proxy_buffering off; proxy_read_timeout 300s; }` (Apache: no `mod_deflate` on that address).
A buffering proxy does no harm: the whole answer then appears at once at the end. One streamed question keeps one of
mi-web's 8 threads busy until it ends (as on the Ask page); a question handed to the Assistant still runs to the end
and is saved in History when the browser leaves during the stream.

19-Dec: every suggested question (chip) is written by the AI through `POST /api/page-help/suggest` (one small call,
~700-900 tokens, at most 20 a minute per user, apart from the 10 asks); the greeting itself still costs 0 tokens and
nothing needs configuring - with no AI model answering, the panel simply shows no chips.

## 12. Data Catalog page (21-Dec)

The Data Catalog page (/catalog, every signed-in user) shows what the office OpenMetadata server holds - its
services, the tables by layer (bronze BRZ_, silver SLV_, gold DIM_ / FCT_ / RPT_), the data quality rules with their
results, history and failed records, each table's columns, description and dbt SQL, and the lineage from the Excel
files to the Power BI report pages. It only READS (GET requests to the OpenMetadata REST API, `<OM_URL>/api/v1/...`,
cached 60 seconds); its page robot answers from the same catalog data (the AI model chain as in section 11).

In `.env` (never in chat or git):

    OM_URL=http://host.docker.internal:8591     (OpenMetadata on this PC; or http://<its office IP>:8591)
    OM_API_TOKEN=...                            (the read-only bot's JWT token - without or with "Bearer ")
    OM_TIMEOUT=15                               (optional: seconds per call, default 15)

- Without `OM_URL` (or without the token) the page says "The data catalog is not connected yet" and the robot says
  so too - nothing else changes.
- The token: in OpenMetadata, Settings -> Bots -> Add bot (e.g. `mi-catalog-reader`), give it a role with only
  view rights (e.g. a new role with a policy that allows ViewAll / ViewBasic, ViewTests and "View Test Case Failed
  Rows Sample" - nothing that edits), save, and copy its token (JWT). NEVER use or regenerate `ingestion-bot`: the
  Airflow pipelines run with that token, a new one would stop them.
- The token stays on the server: it is sent only to OpenMetadata, never to the browser, never written to a log or an
  error text. A wrong / expired token shows "The data catalog refused the access token"; a token without the right
  to read failed records shows that note in the rule's drawer.
- mi-web reads the three keys from `.env` (env_file); mi-mcp does not need them. After a change:
  `docker compose up -d --build mi-web` (a new .env alone: `docker compose up -d mi-web`).
- Check (signed in, in the browser): http://127.0.0.1:8094/api/catalog/overview - `"connected": true` with the
  table and rule counts; `"state": "not_connected"` = OM_URL / token missing in the container's .env;
  503 `"state": "unreachable"` = the address cannot be reached from the container (try the office IP instead of
  host.docker.internal); `"token_refused"` = the token is wrong; `"forbidden"` = the bot's role lacks a view right.
  From the PC itself: `docker compose exec mi-web python -c "import httpx,os; print(httpx.get(os.environ['OM_URL'] +
  '/api/v1/system/version', timeout=10).status_code)"` (200 = reachable; it sends no token).

## 13. The reduced demo data set (28-Dec, owner decision)

The Knowledge graph and the Lifecycle page are slow on the full data, and a demo does not need all of it.
`ml/small_data.py` reduces ss_gold itself (no second database, no setting to switch): at most 30,000 invoice / note
lines (about 14,400 whole invoices), the customers and products of those invoices, and the stock ledger worked out again
for them. Every month keeps the same share of its lines, so growth and season stay. The rest is DROPPED from ss_gold; the
full data comes back only by loading `inputdata/` again (below). History, chats, users and reviews (`APP_DB_NAME`) are
not touched.

Before: `inputdata/` must be on this PC (it is the way back). Then, one after the other, each after the one before has
finished (the pages show "not generated yet" until the generators have run; do it at a quiet time):

    git pull
    docker compose build
    docker compose --profile load run --rm --entrypoint python loader ml/small_data.py --dry-run     (shows what stays, writes nothing)
    docker compose --profile load run --rm --entrypoint python loader ml/small_data.py
    docker compose --profile load run --rm --entrypoint python loader ml/bom_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py --only maintenance
    docker compose --profile load run --rm --entrypoint python loader ml/production_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/supply_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py --only reorder_plan
    docker compose --profile load run --rm --entrypoint python loader ml/order_to_sale_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/lifecycle_demo.py
    docker compose --profile load run --rm --entrypoint python loader ml/assumptions_register.py
    docker compose --profile load run --rm --entrypoint python loader ml/run_ml.py
    docker compose up -d
    docker compose restart mi-web mi-mcp
    docker compose exec mi-web python manage.py ingest_docs

- Optional: `docker compose exec mi-web python manage.py seed_production_documents` (section 10) makes the document
  registry match the new orders. No page shows it today; `validate_thread` check 7 does. About 45 minutes on the laptop
  (28-Dec: 19,400 new documents, 149,000 links), and it prints nothing until its summary at the end. The pages work
  while it runs. If it stops, run it again: it goes on where it was.
- The choice is the same on every PC with the same `inputdata/` (fixed seed). A second run is refused: `load_log` then
  has a run of run_type 'REDUCED'. Data that is already at 30,000 lines or less is refused too.
- Safe when it stops: the new tables are built as `<table>__new` and checked together, then one RENAME swaps them. An
  error before the swap leaves the live tables as they were. Stopped after the swap: run the command once more (it drops
  the left-over `__old` tables and says the data is already reduced), then go on with the generators.
- It drops the sim_* and ml_* tables of the old data (not the run history `ml_run_log`): the steps after it make them
  again.
- On the laptop the same commands with `venv\Scripts\python.exe ml\small_data.py` and so on; then restart the server.

Back to the full data: section 6 (`docker compose --profile load run --rm loader`, and the batch if one was loaded), then
the generators and `ml/run_ml.py` in the order above, without `ml/small_data.py`.
