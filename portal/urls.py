from django.urls import path, re_path

from . import api, catalog_api, cost_api, cost_pump_api, graph_trace_api, lifecycle_api, maintenance_api, page_chats_api, page_help_api, price_list_api, views
from . import new_tables_api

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
    # 24-Dec: New tables (staff, new_tables_api.py): ss_gold tables without a note -> an AI draft -> approve / reject
    path("api/new-tables", new_tables_api.notes, name="api_new_tables"),
    path("api/new-tables/check", new_tables_api.check, name="api_new_tables_check"),
    path("api/new-tables/draft", new_tables_api.draft, name="api_new_tables_draft"),
    path("api/new-tables/approve", new_tables_api.approve, name="api_new_tables_approve"),
    path("api/new-tables/reject", new_tables_api.reject, name="api_new_tables_reject"),
    path("api/new-tables/hide", new_tables_api.hide, name="api_new_tables_hide"),          # only the admin's list
    path("api/new-tables/hide-all", new_tables_api.hide_all, name="api_new_tables_hide_all"),
    path("api/new-tables/unhide", new_tables_api.unhide, name="api_new_tables_unhide"),
    path("api/new-tables/remove", new_tables_api.remove, name="api_new_tables_remove"),
    path("api/new-tables/load", new_tables_api.load, name="api_new_tables_load"),
    path("api/graph/search", api.graph_search, name="api_graph_search"),  # the Knowledge graph (every user)
    path("api/graph/node", api.graph_node, name="api_graph_node"),
    path("api/graph/similar", api.graph_similar, name="api_graph_similar"),
    path("api/graph/explain", api.graph_explain_node, name="api_graph_explain"),  # AI sentences on a click (tokens)
    path("api/graph/types", api.graph_types, name="api_graph_types"),  # 09-Dec: the Browse start page's lists
    path("api/graph/browse", api.graph_browse, name="api_graph_browse"),  # 09-Dec: one page of a list
    path("api/graph/path", api.graph_path, name="api_graph_path"),  # 10-Dec: the path as a filter (drill-down)
    path("api/graph/lifecycle", api.graph_lifecycle, name="api_graph_lifecycle"),  # 17-Dec: the guided chain
    path("api/graph/lifecycle/has_bom", api.graph_lifecycle_has_bom, name="api_graph_lifecycle_has_bom"),
    # 19-Dec: the trace of the digital thread (backward / forward hop by hop, with its path) and the ranking of
    # suppliers / work centres / lots / defect codes by NCs and claims (every user, read-only) - graph_trace_api.py
    path("api/graph/trace", graph_trace_api.trace, name="api_graph_trace"),
    path("api/graph/trace/rank", graph_trace_api.rank, name="api_graph_trace_rank"),
    path("api/graph/trace/find", graph_trace_api.find, name="api_graph_trace_find"),  # 19-Dec: the trace search box
    # 09-Dec: the Machine Health page (Predictive Maintenance on SIMULATED data, every user, read-only) - maintenance_api.py
    path("api/maintenance", maintenance_api.overview, name="api_maintenance"),
    path("api/maintenance/runs", maintenance_api.runs, name="api_maintenance_runs"),
    path("api/maintenance/run", maintenance_api.run, name="api_maintenance_run"),
    # 15-Dec: the Isolation Forest's alarms (read) and a technician's review of one (POST, every signed-in user; the
    # review is saved in the app database - the ss_gold login stays read-only)
    path("api/maintenance/alarms", maintenance_api.alarms, name="api_maintenance_alarms"),
    path("api/maintenance/review", maintenance_api.review, name="api_maintenance_review"),
    # 22-Dec: the Machines flow - machine types, machines, categories and a category's runs (maintenance_machines.py)
    path("api/maintenance/machines", maintenance_api.machines, name="api_maintenance_machines"),
    path("api/maintenance/machine/runs", maintenance_api.machine_runs, name="api_maintenance_machine_runs"),
    # 09-Dec: the Cost Estimator page (CAD cost estimation, every signed-in user) - see cost_api.py
    path("api/cost/parts", cost_api.parts, name="api_cost_parts"),
    path("api/cost/options", cost_api.options, name="api_cost_options"),
    path("api/cost/estimate", cost_api.estimate, name="api_cost_estimate"),
    path("api/cost/step", cost_api.step, name="api_cost_step"),  # a STEP file -> geometry (the mi-cad service)
    path("api/cost/history", cost_api.history, name="api_cost_history"),
    path("api/cost/drawing", cost_api.drawing, name="api_cost_drawing"),  # 22-Dec: a part's 2D drawing
    path("api/cost/operations", cost_api.operations, name="api_cost_operations"),  # 22-Dec: operations per part
    path("api/cost/mesh", cost_api.mesh, name="api_cost_mesh"),  # 22-Dec: a part's 3D model (the design view)
    # 28-Dec: the Price list page (staff only): every price the Cost Estimator uses - see price_list.py
    path("api/cost/price-list", price_list_api.prices, name="api_cost_price_list"),
    path("api/cost/price-list/<str:group>/<int:pk>", price_list_api.price, name="api_cost_price"),
    # 23-Dec: whole pumps (an assembly STEP or several part files), each person's own - see cost_pump_api.py
    path("api/cost/pumps", cost_pump_api.pumps, name="api_cost_pumps"),
    path("api/cost/pumps/<int:pk>", cost_pump_api.pump, name="api_cost_pump"),
    path("api/cost/pumps/<int:pk>/model", cost_pump_api.model, name="api_cost_pump_model"),
    path("api/cost/pumps/<int:pk>/drawing", cost_pump_api.drawing, name="api_cost_pump_drawing"),
    path("api/cost/pumps/<int:pk>/pictures", cost_pump_api.pictures, name="api_cost_pump_pictures"),
    path("api/cost/pumps/<int:pk>/prices", cost_pump_api.prices, name="api_cost_pump_prices"),
    path("api/cost/pumps/<int:pk>/trial", cost_pump_api.trial, name="api_cost_pump_trial"),   # 28-Dec: nothing stored
    path("api/cost/pumps/<int:pk>/parts/<int:seq>", cost_pump_api.part, name="api_cost_pump_part"),
    path("api/cost/pumps/<int:pk>/parts/<int:seq>/mesh", cost_pump_api.part_mesh, name="api_cost_pump_part_mesh"),
    # 18-Dec: the Product Lifecycle page (8 stages RFQ -> Delivery and the raw material flow of a product or sales
    # order line, each fact with its source; every user, read-only) - lifecycle_api.py
    path("api/lifecycle", lifecycle_api.view, name="api_lifecycle"),
    path("api/lifecycle/search", lifecycle_api.search, name="api_lifecycle_search"),
    # 19-Dec: the Lifecycle page v2 (analysis first: 11 stages, popup, drill) - lifecycle_v2.py
    path("api/lifecycle/v2/overview", lifecycle_api.v2_overview, name="api_lifecycle_v2_overview"),
    path("api/lifecycle/v2/stage", lifecycle_api.v2_stage, name="api_lifecycle_v2_stage"),
    path("api/lifecycle/v2/pumps", lifecycle_api.v2_pumps, name="api_lifecycle_v2_pumps"),  # 23-Dec: Select product
    path("api/lifecycle/v2/drill", lifecycle_api.v2_drill, name="api_lifecycle_v2_drill"),
    # 22-Dec: the RFQ cost estimate popup (STEP files, the Cost Estimator's rule and model) - lifecycle_rfq_cost.py
    path("api/lifecycle/v2/rfq-cost", lifecycle_api.v2_rfq_cost, name="api_lifecycle_v2_rfq_cost"),
    # 22-Dec: the customer ML popups (segments | buyers | basket) - lifecycle_customers_ml.py
    path("api/lifecycle/v2/ml/<slug:model>", lifecycle_api.v2_customer_ml, name="api_lifecycle_v2_customer_ml"),
    # 22-Dec: machine maintenance prediction (lifecycle_machines.py) and quality at every stage (lifecycle_quality.py)
    path("api/lifecycle/v2/machines", lifecycle_api.v2_machines, name="api_lifecycle_v2_machines"),
    path("api/lifecycle/v2/quality", lifecycle_api.v2_quality, name="api_lifecycle_v2_quality"),
    # 21-Dec: the Data Catalog page (what the office OpenMetadata server holds; every user, read-only, GET only) -
    # catalog_api.py. A name is a fully qualified name (it may hold dots and quotes; the page sends it URL-encoded)
    path("api/catalog/connection", catalog_api.connection, name="api_catalog_connection"),
    path("api/catalog/connection/test", catalog_api.connection_test, name="api_catalog_connection_test"),
    path("api/catalog/connection/save", catalog_api.connection_save, name="api_catalog_connection_save"),
    path("api/catalog/connection/remove", catalog_api.connection_remove, name="api_catalog_connection_remove"),
    path("api/catalog/chats", catalog_api.chats, name="api_catalog_chats"),
    path("api/catalog/chats/save", catalog_api.chat_save, name="api_catalog_chat_save"),
    path("api/catalog/chats/<int:pk>", catalog_api.chat, name="api_catalog_chat"),
    path("api/catalog/chats/<int:pk>/delete", catalog_api.chat_delete, name="api_catalog_chat_delete"),
    path("api/catalog/records.xlsx", catalog_api.records_excel, name="api_catalog_records_excel"),
    path("api/catalog/overview", catalog_api.overview, name="api_catalog_overview"),
    path("api/catalog/quality", catalog_api.quality, name="api_catalog_quality"),
    path("api/catalog/quality/<path:fqn>", catalog_api.rule, name="api_catalog_rule"),
    path("api/catalog/tables", catalog_api.tables, name="api_catalog_tables"),
    path("api/catalog/table/<path:fqn>", catalog_api.table, name="api_catalog_table"),
    path("api/catalog/lineage/<path:fqn>", catalog_api.lineage, name="api_catalog_lineage"),
    path("api/catalog/column-lineage/<path:fqn>", catalog_api.column_lineage, name="api_catalog_column_lineage"),
    # 18-Dec: the page chat assistant (robot button on every page; every signed-in user, POST) - page_help_api.py
    path("api/page-help/start", page_help_api.start, name="api_page_help_start"),  # greeting, no AI call
    path("api/page-help/suggest", page_help_api.suggest, name="api_page_help_suggest"),  # 19-Dec: the AI's chips
    path("api/page-help/ask", page_help_api.ask, name="api_page_help_ask"),  # page answer or Assistant hand-over
    path("api/page-help/ask/stream", page_help_api.ask_stream, name="api_page_help_ask_stream"),  # the same, streamed (SSE)
    # 23-Dec: the page assistant's History (each person's own saved chats) - page_chats_api.py
    path("api/page-help/chats", page_chats_api.chats, name="api_page_chats"),
    path("api/page-help/chats/save", page_chats_api.save, name="api_page_chat_save"),
    path("api/page-help/chats/<int:pk>", page_chats_api.chat, name="api_page_chat"),
    path("api/page-help/chats/<int:pk>/delete", page_chats_api.delete, name="api_page_chat_delete"),
    re_path(r"^api(?:/(?P<rest>.*))?$", api.not_found),  # any other API address: JSON 404
    # every other address (not the admin, not a static file) is a page of the React app
    path("", views.react_app, name="react_app"),
    re_path(r"^(?!(?:admin|static|api)(?:/|$))(?P<rest>.+)$", views.react_app),
]
