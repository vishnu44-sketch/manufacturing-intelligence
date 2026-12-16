from django.urls import path, re_path

from . import (api, bom_api, cost_api, maintenance_api, materials_api, order_to_sale_api, production_api, registry_api,
               supply_api, views)
from . import assumptions_api
from . import thread_metrics_api

urlpatterns = [
    # the JSON API of the website (the React app in frontend/) - see api.py
    path("api/csrf", api.csrf, name="api_csrf"),
    path("api/login", api.sign_in, name="api_login"),
    path("api/logout", api.sign_out, name="api_logout"),
    path("api/me", api.me, name="api_me"),
    path("api/home", api.home_page, name="api_home"),  # the Home page: headline, KPIs, usage (every user)
    path("api/system", api.system_page, name="api_system"),  # the System page: connections, tables (staff)
    path("api/insights", api.insights_page, name="api_insights"),  # the ML results (every user, read-only)
    path("api/chats", api.chats, name="api_chats"),  # the chat list and the removed chats
    path("api/chats/<int:chat_id>", api.chat_detail, name="api_chat"),
    path("api/chats/<int:chat_id>/rename", api.chat_rename, name="api_chat_rename"),
    path("api/chats/<int:chat_id>/remove", api.chat_remove, name="api_chat_remove"),    # hide from the list
    path("api/chats/<int:chat_id>/restore", api.chat_restore, name="api_chat_restore"),
    path("api/chats/<int:chat_id>/delete", api.chat_delete, name="api_chat_delete"),    # for good, with its questions
    path("api/ask", api.ask, name="api_ask"),
    path("api/ask/stream", api.ask_stream, name="api_ask_stream"),  # the same, streamed while it runs
    path("api/questions/<int:pk>", api.question_detail, name="api_question"),  # one saved answer (no AI call)
    path("api/questions/<int:pk>/rows", api.question_rows, name="api_rows"),
    path("api/questions/<int:pk>/followups", api.question_followups, name="api_followups"),  # 10-Dec: AI, on use
    path("api/suggestions", api.suggested_questions, name="api_suggestions"),  # 10-Dec: the AI's start questions
    path("api/questions/<int:pk>/excel", api.question_excel, name="api_excel"),
    path("api/questions/<int:pk>/chart", api.question_chart, name="api_chart"),  # a chart made by the AI (tokens)
    path("api/questions/<int:pk>/edit", api.question_edit, name="api_edit"),  # ask an edited version
    path("api/questions/<int:pk>/again", api.question_again, name="api_again"),  # History's "Ask again"
    path("api/history", api.history, name="api_history"),
    path("api/models", api.models, name="api_models"),  # the AI models an admin may choose (staff)
    path("api/documents", api.documents, name="api_documents"),  # what the AI can read (staff)
    path("api/data", api.data_tables, name="api_data"),  # records in each MySQL table (staff)
    path("api/sql/schema", api.sql_schema, name="api_sql_schema"),  # the SQL page: tables and columns (staff)
    path("api/sql", api.sql_run, name="api_sql"),  # run one checked SELECT, read-only (staff)
    path("api/sql/excel", api.sql_excel, name="api_sql_excel"),  # the same rows as an .xlsx (staff)
    path("api/sql/saved", api.sql_saved, name="api_sql_saved"),  # saved queries: mine + shared / save one (staff)
    path("api/sql/saved/<int:query_id>", api.sql_saved_change, name="api_sql_saved_change"),  # owner only
    path("api/sql/saved/<int:query_id>/delete", api.sql_saved_delete, name="api_sql_saved_delete"),  # owner only
    path("api/users", api.users, name="api_users"),  # list / add people (staff)
    path("api/users/<int:user_id>", api.user_detail, name="api_user"),
    path("api/users/<int:user_id>/active", api.user_active, name="api_user_active"),
    path("api/users/<int:user_id>/password", api.user_password, name="api_user_password"),
    path("api/audit", api.audit_log, name="api_audit"),  # who did what and when (staff, read-only)
    path("api/graph/search", api.graph_search, name="api_graph_search"),  # the Knowledge graph (every user)
    path("api/graph/node", api.graph_node, name="api_graph_node"),
    path("api/graph/similar", api.graph_similar, name="api_graph_similar"),
    path("api/graph/explain", api.graph_explain_node, name="api_graph_explain"),  # AI sentences on a click (tokens)
    path("api/graph/types", api.graph_types, name="api_graph_types"),  # 09-Dec: the Browse start page's lists
    path("api/graph/browse", api.graph_browse, name="api_graph_browse"),  # 09-Dec: one page of a list
    path("api/graph/path", api.graph_path, name="api_graph_path"),  # 10-Dec: the path as a filter (drill-down)
    # 09-Dec: the Machine Health page (Predictive Maintenance on SIMULATED data, every user, read-only) - maintenance_api.py
    path("api/maintenance", maintenance_api.overview, name="api_maintenance"),
    path("api/maintenance/runs", maintenance_api.runs, name="api_maintenance_runs"),
    path("api/maintenance/run", maintenance_api.run, name="api_maintenance_run"),
    # 15-Dec: the Isolation Forest's alarms (read) and a technician's review of one (POST, every signed-in user; the
    # review is saved in the app database - the ss_gold login stays read-only)
    path("api/maintenance/alarms", maintenance_api.alarms, name="api_maintenance_alarms"),
    path("api/maintenance/review", maintenance_api.review, name="api_maintenance_review"),
    # 10-Dec: the Material planning page (SYNTHETIC bill-of-materials demo, every user, read-only) - materials_api.py
    path("api/materials", materials_api.plan, name="api_materials"),
    # 15-Dec: the BOM views (SYNTHETIC BOM demo: counts, trees, revisions, explosion, raw-material and sourcing
    # requirements, engineering changes; every user, read-only) - bom_api.py
    path("api/bom", bom_api.explosion, name="api_bom"),
    path("api/bom/products", bom_api.products, name="api_bom_products"),
    path("api/bom/changes", bom_api.changes, name="api_bom_changes"),
    # 15-Dec: the supply paths (SIMULATED purchasing and subcontracting records; every user, read-only) - supply_api.py
    path("api/supply", supply_api.overview, name="api_supply"),
    path("api/supply/orders", supply_api.orders, name="api_supply_orders"),
    path("api/supply/lot", supply_api.lot, name="api_supply_lot"),
    path("api/supply/examples", supply_api.examples, name="api_supply_examples"),
    # 14-Dec: the Production page (SIMULATED production records of the trochoid pumps + one real-data check, every user,
    # read-only) - production_api.py
    path("api/production", production_api.overview, name="api_production"),
    path("api/production/material-variance", production_api.material_variance, name="api_production_material"),
    path("api/production/yield", production_api.yields, name="api_production_yield"),
    path("api/production/time", production_api.times, name="api_production_time"),
    path("api/production/quality", production_api.quality, name="api_production_quality"),
    path("api/production/cost", production_api.cost, name="api_production_cost"),
    path("api/production/lots", production_api.lots, name="api_production_lots"),
    path("api/production/trace", production_api.trace, name="api_production_trace"),
    # 15-Dec: the production-order BOM, the pumps (serials) with their release gate, the forwards trace of a lot
    path("api/production/order", production_api.order, name="api_production_order"),
    # 16-Dec: the production orders of every level to pick (bounded list)
    path("api/production/orders", production_api.orders, name="api_production_orders"),
    # 16-Dec: the register of the thread's project assumptions (sim_assumptions; every user, read-only)
    path("api/thread/assumptions", assumptions_api.register, name="api_thread_assumptions"),
    path("api/production/serials", production_api.serials, name="api_production_serials"),
    path("api/production/serial", production_api.serial, name="api_production_serial"),
    path("api/production/affected", production_api.affected, name="api_production_affected"),
    # 16-Dec: customer order to sale (SIMULATED handoffs, allocations, shipments, returns, maintenance work orders,
    # capacity on REAL orders, invoices and credit notes; every user, read-only) - order_to_sale_api.py
    path("api/order-to-sale", order_to_sale_api.overview, name="api_order_to_sale"),
    path("api/order-to-sale/orders", order_to_sale_api.orders, name="api_order_to_sale_orders"),
    path("api/order-to-sale/order", order_to_sale_api.order, name="api_order_to_sale_order"),
    path("api/order-to-sale/example", order_to_sale_api.example, name="api_order_to_sale_example"),
    path("api/order-to-sale/maintenance", order_to_sale_api.maintenance, name="api_order_to_sale_maintenance"),
    path("api/order-to-sale/capacity", order_to_sale_api.capacity, name="api_order_to_sale_capacity"),
    # 16-Dec: thread metrics - cost rollup by element, dashboard metrics with their formulas, make-or-buy (SIMULATED
    # thread + REAL freight; every user, read-only) - thread_metrics_api.py
    path("api/thread/cost", thread_metrics_api.cost, name="api_thread_cost"),
    path("api/thread/metrics", thread_metrics_api.metrics, name="api_thread_metrics"),
    path("api/thread/make-or-buy", thread_metrics_api.make_or_buy, name="api_thread_make_or_buy"),
    path("api/thread/definitions", thread_metrics_api.definitions, name="api_thread_definitions"),
    # 09-Dec: the Cost Estimator page (CAD cost estimation, every signed-in user) - see cost_api.py
    path("api/cost/parts", cost_api.parts, name="api_cost_parts"),
    path("api/cost/options", cost_api.options, name="api_cost_options"),
    path("api/cost/estimate", cost_api.estimate, name="api_cost_estimate"),
    path("api/cost/step", cost_api.step, name="api_cost_step"),  # a STEP file -> geometry (the mi-cad service)
    path("api/cost/history", cost_api.history, name="api_cost_history"),
    # 14-Dec: the production document registry (read: every user; add / approve / link: staff) - registry_api.py.
    # Not /api/documents (the company PDFs the chat reads).
    path("api/registry/documents", registry_api.documents, name="api_registry_documents"),
    path("api/registry/documents/<int:document_id>", registry_api.document_detail, name="api_registry_document"),
    path("api/registry/documents/<int:document_id>/versions", registry_api.add_version,
         name="api_registry_add_version"),
    path("api/registry/documents/<int:document_id>/links", registry_api.add_link, name="api_registry_add_link"),
    path("api/registry/links/<int:link_id>/delete", registry_api.remove_link, name="api_registry_remove_link"),
    path("api/registry/versions/<int:version_id>/approve", registry_api.approve, name="api_registry_approve"),
    path("api/registry/versions/<int:version_id>/download", registry_api.download, name="api_registry_download"),
    path("api/registry/for-targets", registry_api.for_targets, name="api_registry_for_targets"),
    re_path(r"^api(?:/(?P<rest>.*))?$", api.not_found),  # any other API address: JSON 404
    # every other address (not the admin, not a static file) is a page of the React app
    path("", views.react_app, name="react_app"),
    re_path(r"^(?!(?:admin|static|api)(?:/|$))(?P<rest>.+)$", views.react_app),
]
