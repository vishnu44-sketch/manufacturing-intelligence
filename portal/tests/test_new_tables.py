"""New tables (Administration > Documents, new_tables.py / new_tables_api.py): administrators only; the ss_gold tables
without a note; a draft from the table's columns and first rows (ONE call of a FAKE AI, or the blank form when no
model answers); approve / reject / remove; only an APPROVED note counts - in the Assistant's notes (an in-memory
Qdrant with fake embeddings, as test_ingest_light.py), in the data dictionary, in the tables the SQL call shows, in
the schema of the SQL guard and of the MCP get_schema, and in `manage.py ingest_docs`. MySQL is a fake: every SQL it
gets is kept, so the tests see that a typed name never becomes SQL.
Run with:  python -m pytest portal/tests/test_new_tables.py -q"""
import pytest
from django.core.management import call_command
from django.urls import reverse
from langchain_core.embeddings import Embeddings

from portal import new_tables
from portal.lc import memory, pdfs, vectorstore
from portal.management.commands import ingest_docs
from portal.models import AuditLog, TableNote
from portal.rag import agent, sql_guard, store, warehouse
from portal.tests.test_agent import use_fake_ai
from portal.tests.test_views_ask import api_get, api_post

pytestmark = pytest.mark.django_db

NEW = "fact_dispatch_plans"            # a table made after the notes were written
ODD = "Odd-Name"                       # a name the notes cannot hold
NOTED = "dim_customers"                # has its section in docs/data_dictionary.md
TABLES = {  # ss_gold as information_schema lists it: table -> [(column, type, key, comment)]
    NOTED: [("customer_id", "int", "PRI", "Customer key"), ("customer_name", "varchar(200)", "", "")],
    "fact_invoice_lines": [("invoice_id", "bigint", "PRI", ""), ("customer_id", "int", "MUL", "")],
    NEW: [("plan_id", "bigint", "PRI", ""), ("customer_id", "int", "MUL", "Customer of the plan"),
          ("is_urgent", "char(1)", "", ""), ("remarks", "text", "", "")],
    ODD: [("x", "int", "", "")],
}
ROWS = [[1, 16, "Y", "A very long remark " * 10], [2, 17, "N", None]]
DRAFT = ("## fact_dispatch_plans - one planned dispatch\n\nOne row per planned dispatch (to confirm).\n"
         "- `plan_id` BIGINT: Key of the plan.\n- `customer_id` INT: Customer of the plan.\n"
         "- `is_urgent` CHAR(1): 'Y' when the plan is urgent (to confirm).\n- `remarks` TEXT: to confirm\n"
         "Joins: customer_id = dim_customers.customer_id (to confirm)")


class FakeMySQL:
    """The read-only MySQL, faked: only the fixed reads of new_tables.py are answered. Every (sql, params) is kept."""

    def __init__(self):
        self.asked, self.error = [], None

    def run_select_params(self, sql, params=(), max_rows=500):
        self.asked.append((sql, tuple(params)))
        if self.error:
            raise self.error
        if sql == new_tables.TABLES_SQL:
            assert params == (warehouse.database_name(),)
            rows = [[table, len(columns)] for table, columns in sorted(TABLES.items())]
        elif sql == new_tables.COLUMNS_SQL:
            rows = [list(column) for column in TABLES.get(params[1], [])]
        elif "column_name IN (" in sql:
            assert set(sql.split("IN (", 1)[1].split(")", 1)[0].split(", ")) == {"%s"}   # only parameters
            rows = sorted([name, table] for table, columns in TABLES.items() if table != params[1]
                          for name, *_ in columns if name in params[2:])
        elif sql == f"SELECT * FROM `{NEW}` LIMIT 5":
            assert params == () and max_rows == 5
            return {"columns": [c[0] for c in TABLES[NEW]], "rows": ROWS, "truncated": False}
        else:
            raise AssertionError(f"an unexpected SQL reached MySQL: {sql}")
        return {"columns": [], "rows": rows, "truncated": False}

    def samples(self):
        return [sql for sql, _ in self.asked if sql.startswith("SELECT * FROM")]


@pytest.fixture
def mysql(monkeypatch):
    fake = FakeMySQL()
    monkeypatch.setattr(warehouse, "run_select_params", fake.run_select_params)
    monkeypatch.setattr(warehouse, "run_select", lambda *a, **k: pytest.fail("only the fixed reads are used"))
    return fake


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """No approved note of one test is kept for the next; the schema kept per process is this test's own."""
    new_tables.clear_cache()
    monkeypatch.setattr(warehouse, "_schema_kept", [])
    monkeypatch.setattr(warehouse, "_schema_tried", frozenset())
    yield
    new_tables.clear_cache()


class WordEmbeddings(Embeddings):
    """Fake model: a vector from three words, so the dispatch note is the closest to a dispatch question."""

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        text = text.lower()
        return [1.0 + text.count("dispatch"), 1.0 + text.count("customer"), 1.0 + text.count("rule"), 0.5]


@pytest.fixture
def notes_store(monkeypatch, tmp_path):
    """The Assistant's notes as an in-memory Qdrant holding two docs pieces (what ingest_docs built before)."""
    vectorstore.clear()
    pdfs.clear()
    path = tmp_path / "qdrant"
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: WordEmbeddings())
    add, take, search = vectorstore.add_chunks, vectorstore.remove_chunks, vectorstore.search
    monkeypatch.setattr(vectorstore, "add_chunks", lambda chunks: add(chunks, path=path))
    monkeypatch.setattr(vectorstore, "remove_chunks", lambda ids: take(ids, path=path))
    monkeypatch.setattr(vectorstore, "search", lambda question, top_k=5: search(question, top_k, path=path))
    vectorstore.rebuild([
        {"id": "data_dictionary-001", "source": "data_dictionary.md", "kind": "table",
         "heading": "dim_customers - one customer", "text": "customer customer", "embed_text": "customer customer"},
        {"id": "business_rules-001", "source": "business_rules.md", "kind": "rule", "heading": "Sales rule",
         "text": "rule rule", "embed_text": "rule rule"}], path=path)
    yield path
    vectorstore.clear()
    store.close_clients()


@pytest.fixture
def qdrant_down(monkeypatch):
    def down(*args, **kwargs):
        raise store.VectorStoreUnavailable(store.QDRANT_DOWN)
    monkeypatch.setattr(vectorstore, "add_chunks", down)
    monkeypatch.setattr(vectorstore, "remove_chunks", down)


@pytest.fixture
def boss(client, staff):
    client.force_login(staff)
    return client


def stored(path):
    return {piece["id"]: piece for piece in store.all_pieces(path)}


# ---------- who may use it ----------

@pytest.mark.parametrize("name, method", [
    ("api_new_tables", "get"), ("api_new_tables_check", "get"), ("api_new_tables_draft", "post"),
    ("api_new_tables_approve", "post"), ("api_new_tables_reject", "post"), ("api_new_tables_remove", "post"),
    ("api_new_tables_load", "post"), ("api_new_tables_hide", "post"), ("api_new_tables_hide_all", "post"),
    ("api_new_tables_unhide", "post")])
def test_only_a_signed_in_administrator_reaches_it(client, user, mysql, monkeypatch, name, method):
    fake = use_fake_ai(monkeypatch, [DRAFT])
    send = (lambda: api_get(client, name)) if method == "get" else (
        lambda: api_post(client, name, {"table": NEW, "note": DRAFT, "tables": [NEW]}))
    assert send().status_code == 401
    client.force_login(user)
    response = send()
    assert response.status_code == 403 and "administrators" in response.json()["detail"]
    assert not mysql.asked and not fake.calls and not TableNote.objects.exists()


def test_a_post_needs_the_csrf_token_and_the_other_method_is_refused(staff, mysql):
    from django.test import Client

    strict = Client(enforce_csrf_checks=True)
    strict.force_login(staff)
    response = strict.post(reverse("api_new_tables_reject"), data='{"table": "%s"}' % NEW,
                           content_type="application/json")
    assert response.status_code == 403 and "CSRF" in response.json()["detail"]
    assert strict.get(reverse("api_new_tables_draft")).status_code == 405
    assert not TableNote.objects.exists()


# ---------- which tables have no note ----------

def test_the_check_lists_the_tables_without_a_note(boss, mysql):
    reply = api_get(boss, "api_new_tables_check").json()

    assert [t["table"] for t in reply["tables"]] == [ODD, NEW]          # dim_customers / fact_invoice_lines: noted
    new = reply["tables"][1]
    assert new == {"table": NEW, "columns": 4, "can_add": True, "why_not": "", "status": "", "note": "",
                   "by": "", "at": ""}
    assert reply["tables"][0]["can_add"] is False and "capital letters" in reply["tables"][0]["why_not"]
    assert reply["gone"] == [] and reply["hidden"] == [] and reply["table_count"] == 4
    assert mysql.asked == [(new_tables.TABLES_SQL, (warehouse.database_name(),))]   # one fixed read, no AI


def test_the_noted_tables_are_the_sections_of_the_data_dictionary():
    noted = new_tables.docs_tables()
    assert {"dim_customers", "fact_invoice_lines", "ml_sales_forecast"} <= noted
    assert noted == set(memory._file_dictionary())      # the same tables the chat's code reads as its dictionary
    assert NEW not in noted and "ss_gold" not in noted  # "## ss_gold overview - ..." is no table


def test_mysql_down_is_a_friendly_503(boss, mysql):
    mysql.error = warehouse.WarehouseUnavailable("Cannot connect to MySQL as reader: (2003) host 10.0.0.5")
    response = api_get(boss, "api_new_tables_check")
    assert response.status_code == 503 and response.json()["detail"] == new_tables.MYSQL_DOWN
    assert "10.0.0.5" not in response.content.decode()


# ---------- a typed name never becomes SQL ----------

@pytest.mark.parametrize("name", [
    "fact_dispatch_plans` WHERE 1=1 -- ", "fact_dispatch_plans; DROP TABLE dim_customers", "dim_customers`; --",
    "information_schema.tables", "mysql.user", "ss_gold.fact_dispatch_plans", "FACT_DISPATCH_PLANS", "%s", "",
    "x" * 65, "nosuch_table"])
@pytest.mark.parametrize("action", ["api_new_tables_draft", "api_new_tables_approve", "api_new_tables_reject",
                                    "api_new_tables_remove", "api_new_tables_load", "api_new_tables_hide",
                                    "api_new_tables_unhide"])
def test_a_name_that_is_not_one_of_the_tables_is_refused(boss, mysql, monkeypatch, action, name):
    fake = use_fake_ai(monkeypatch, [DRAFT])
    response = api_post(boss, action, {"table": name, "note": DRAFT.replace(NEW, name)})

    assert response.status_code in (400, 404) and response.json()["detail"]
    assert not mysql.samples() and not fake.calls and not TableNote.objects.exists()
    for sql, params in mysql.asked:   # the only reads: the fixed list (the name is never in a SQL text)
        assert sql == new_tables.TABLES_SQL and name not in params


@pytest.mark.parametrize("body", ["[]", "not json", '{"table": 5}', '{"table": ["fact_dispatch_plans"]}', "{}"])
def test_a_body_that_is_not_a_table_name_is_a_400(boss, mysql, body):
    response = boss.post(reverse("api_new_tables_draft"), data=body, content_type="application/json")
    assert response.status_code == 400 and not mysql.asked


def test_a_table_with_an_odd_name_gets_no_sample_read(boss, mysql):
    response = api_post(boss, "api_new_tables_draft", {"table": ODD})
    assert response.status_code == 400 and response.json()["detail"] == new_tables.NAME_NOT_HANDLED
    assert not mysql.samples()
    with pytest.raises(new_tables.BadRequest):
        new_tables.sample_rows("x` y")


def test_a_table_that_has_a_note_gets_no_draft(boss, mysql, monkeypatch):
    fake = use_fake_ai(monkeypatch, [DRAFT])
    response = api_post(boss, "api_new_tables_draft", {"table": NOTED})
    assert response.status_code == 400 and response.json()["detail"] == new_tables.HAS_NOTE
    assert api_post(boss, "api_new_tables_approve", {"table": NOTED, "note": "## dim_customers - x\n\ny"}
                    ).status_code == 400
    assert not fake.calls and not mysql.samples() and not TableNote.objects.exists()


# ---------- the draft ----------

def test_the_ai_writes_one_draft_from_the_columns_and_a_few_rows(boss, staff, mysql, monkeypatch):
    fake = use_fake_ai(monkeypatch, ["```\n# Fact_Dispatch_Plans - one planned dispatch\n" + DRAFT.split("\n", 1)[1]
                                     + "\n## Extra heading\n```"])
    reply = api_post(boss, "api_new_tables_draft", {"table": NEW}).json()

    assert len(fake.calls) == 1                                     # ONE AI call per press
    system, asked = fake.calls[0][0]["content"], fake.calls[0][1]["content"]
    assert "to confirm" in system and "Never invent business rules" in system
    assert "customer_id | INT | MUL | Customer of the plan" in asked and "is_urgent | CHAR(1) | - | -" in asked
    assert "customer_id: dim_customers, fact_invoice_lines" in asked          # the possible joins, lookups first
    assert "1 | 16 | Y | A very long remark A very long remark A…" in asked   # a long value is cut
    assert "2 | 17 | N | NULL" in asked and ("A very long remark " * 3) not in asked
    assert mysql.samples() == [f"SELECT * FROM `{NEW}` LIMIT 5"]

    note = reply["note"]
    assert reply["ai"] is True and reply["message"] == new_tables.AI_DRAFTED
    assert note["note"].startswith("## fact_dispatch_plans - one planned dispatch\n")   # the heading is the table's
    assert "```" not in note["note"] and "\nExtra heading" in note["note"] and note["note"].count("#") == 2
    assert note["status"] == "draft" and note["in_notes"] is False and note["by"] == "boss"
    row = TableNote.objects.get()
    assert (row.table_name, row.status, row.written_by_ai, row.drafted_by) == (NEW, "draft", True, staff)
    assert AuditLog.objects.filter(action="table_note_drafted", target=NEW).count() == 1
    listed = api_get(boss, "api_new_tables").json()
    assert [n["table"] for n in listed["drafts"]] == [NEW] and listed["approved"] == [] and listed["leaving"] == []
    checked = api_get(boss, "api_new_tables_check").json()["tables"][1]
    assert checked["status"] == "draft" and checked["note"] == note["note"]              # still without a note


def test_when_no_model_answers_the_blank_form_with_the_columns_comes(boss, mysql, monkeypatch):
    fake = use_fake_ai(monkeypatch, [agent.AIUnavailable("down"), agent.AIUnavailable("down")])
    reply = api_post(boss, "api_new_tables_draft", {"table": NEW}).json()

    assert reply["ai"] is False and reply["message"] == new_tables.AI_FAILED and fake.calls
    assert reply["note"]["note"].splitlines() == [
        "## fact_dispatch_plans - to confirm: what one row is", "", "To confirm: what this table holds.",
        "- `plan_id` BIGINT: to confirm", "- `customer_id` INT: Customer of the plan",
        "- `is_urgent` CHAR(1): to confirm", "- `remarks` TEXT: to confirm", "Joins: to confirm"]
    assert TableNote.objects.get().written_by_ai is False
    # the blank form can be approved as it is typed over by hand
    assert new_tables.checked_note(NEW, reply["note"]["note"]) == reply["note"]["note"]


def test_an_empty_ai_reply_gives_the_blank_form_too(boss, mysql, monkeypatch):
    use_fake_ai(monkeypatch, [""])
    reply = api_post(boss, "api_new_tables_draft", {"table": NEW}).json()
    assert reply["ai"] is False and "- `plan_id` BIGINT: to confirm" in reply["note"]["note"]


# ---------- approve / reject / remove ----------

@pytest.mark.parametrize("note, problem", [
    ("", new_tables.NOTE_EMPTY), ("   \n ", new_tables.NOTE_EMPTY),
    ("## fact_dispatch_plans - one plan", new_tables.NOTE_EMPTY),
    ("One row per plan.\n- `plan_id` BIGINT: key", new_tables.FIRST_LINE.format(table=NEW)),
    ("## dim_customers - one customer\n\ntext", new_tables.FIRST_LINE.format(table=NEW)),
    ("## fact_dispatch_plans - \n\ntext", new_tables.FIRST_LINE.format(table=NEW)),
    ("## fact_dispatch_plans - one plan\n\ntext\n## dim_customers - changed\n- `customer_id` INT: wrong",
     new_tables.ONE_HEADING),
    ("## fact_dispatch_plans - one plan\n\n" + "x" * 8000, new_tables.NOTE_TOO_LONG.format(most=8000))])
def test_a_note_that_cannot_be_saved_is_refused(boss, mysql, notes_store, note, problem):
    response = api_post(boss, "api_new_tables_approve", {"table": NEW, "note": note})
    assert response.status_code == 400 and response.json()["detail"] == problem
    assert not TableNote.objects.filter(status="approved").exists() and len(stored(notes_store)) == 2


def test_approve_saves_the_corrected_note_and_loads_it_into_the_notes(boss, staff, mysql, monkeypatch, notes_store):
    use_fake_ai(monkeypatch, [DRAFT])
    api_post(boss, "api_new_tables_draft", {"table": NEW})
    assert len(stored(notes_store)) == 2                       # a draft is not in the Assistant's notes
    corrected = DRAFT.replace("(to confirm).\n-", "for a customer.\r\n-")

    reply = api_post(boss, "api_new_tables_approve", {"table": NEW, "note": corrected}).json()

    assert reply["loaded"] is True and reply["message"] == new_tables.LOADED
    assert reply["note"]["status"] == "approved" and reply["note"]["in_notes"] is True
    row = TableNote.objects.get()
    assert row.note == corrected.replace("\r\n", "\n") and row.decided_by == staff and row.in_notes
    pieces = stored(notes_store)
    piece = pieces["approved_table-fact_dispatch_plans"]
    assert len(pieces) == 3 and piece["kind"] == "table" and piece["source"] == new_tables.SOURCE
    assert piece["heading"] == "fact_dispatch_plans - one planned dispatch"
    assert piece["text"].startswith("Data dictionary (ss_gold table and columns): fact_dispatch_plans - one planned "
                                    "dispatch\n\nOne row per planned dispatch for a customer.")
    assert pieces["data_dictionary-001"]["text"] == "customer customer"          # the other notes are untouched
    assert AuditLog.objects.filter(action="table_note_approved", target=NEW).count() == 1
    hits = vectorstore.search("dispatch plans for dispatch")
    assert hits[0]["heading"].startswith(NEW) and hits[0]["kind"] == "table"     # the chat's search finds it
    assert [t["table"] for t in api_get(boss, "api_new_tables_check").json()["tables"]] == [ODD]   # no longer new
    assert api_post(boss, "api_new_tables_draft", {"table": NEW}).json()["detail"] == new_tables.APPROVED_ALREADY


def test_qdrant_down_keeps_the_approval_and_load_now_tries_again(boss, mysql, monkeypatch, notes_store):
    add = vectorstore.add_chunks
    monkeypatch.setattr(vectorstore, "add_chunks",
                        lambda chunks: (_ for _ in ()).throw(store.VectorStoreUnavailable(store.QDRANT_DOWN)))

    reply = api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT}).json()

    assert reply["loaded"] is False and reply["note"]["status"] == "approved" and reply["note"]["in_notes"] is False
    assert "approved and saved" in reply["message"] and store.QDRANT_DOWN in reply["message"]
    assert "Load now" in reply["message"] and len(stored(notes_store)) == 2
    assert api_get(boss, "api_new_tables").json()["approved"][0]["in_notes"] is False

    again = api_post(boss, "api_new_tables_load", {"table": NEW}).json()        # still down
    assert again["loaded"] is False and TableNote.objects.get().in_notes is False
    monkeypatch.setattr(vectorstore, "add_chunks", add)                           # Qdrant is back
    again = api_post(boss, "api_new_tables_load", {"table": NEW}).json()
    assert again["loaded"] is True and again["message"] == new_tables.LOADED and TableNote.objects.get().in_notes
    assert "approved_table-fact_dispatch_plans" in stored(notes_store)


def test_a_notes_store_that_was_never_built_says_so(boss, mysql, monkeypatch):
    vectorstore.clear()
    monkeypatch.setattr(vectorstore, "add_chunks",
                        lambda chunks: (_ for _ in ()).throw(RuntimeError(store.STORE_EMPTY)))
    reply = api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT}).json()
    assert reply["loaded"] is False and store.STORE_EMPTY in reply["message"]
    monkeypatch.setattr(vectorstore, "add_chunks", lambda chunks: (_ for _ in ()).throw(ValueError("http://x:6333")))
    reply = api_post(boss, "api_new_tables_load", {"table": NEW}).json()
    assert new_tables.STORE_DOWN in reply["message"] and "6333" not in reply["message"]


def test_reject_leaves_the_table_without_a_note(boss, staff, mysql, monkeypatch, notes_store):
    use_fake_ai(monkeypatch, [DRAFT])
    api_post(boss, "api_new_tables_draft", {"table": NEW})

    reply = api_post(boss, "api_new_tables_reject", {"table": NEW})

    assert reply.status_code == 200 and reply.json()["message"] == new_tables.REJECTED
    row = TableNote.objects.get()
    assert row.status == "rejected" and row.decided_by == staff and not row.in_notes
    assert len(stored(notes_store)) == 2 and new_tables.approved_names() == frozenset()
    listed = api_get(boss, "api_new_tables").json()
    assert listed == {"approved": [], "drafts": [], "leaving": []}
    checked = api_get(boss, "api_new_tables_check").json()["tables"][1]
    assert checked["table"] == NEW and checked["status"] == "rejected" and checked["note"] == ""
    assert AuditLog.objects.filter(action="table_note_rejected", target=NEW).count() == 1
    # a table nobody drafted can be rejected too; an approved one cannot
    TableNote.objects.all().delete()
    assert api_post(boss, "api_new_tables_reject", {"table": NEW}).status_code == 200
    api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT})
    assert api_post(boss, "api_new_tables_reject", {"table": NEW}).json()["detail"] == new_tables.APPROVED_ALREADY


# ---------- hide / unhide: only the admin's list ----------

def listed(client):
    reply = api_get(client, "api_new_tables_check").json()
    return [t["table"] for t in reply["tables"]], [t["table"] for t in reply["hidden"]]


def test_a_rejected_table_is_still_listed_and_hide_takes_it_out(boss, mysql):
    """What the owner saw: Reject is kept, but the table comes again with every check. Hide is what stops that."""
    api_post(boss, "api_new_tables_reject", {"table": NEW})
    assert listed(boss) == ([ODD, NEW], [])
    assert api_post(boss, "api_new_tables_hide", {"table": NEW}).status_code == 200
    assert listed(boss) == ([ODD], [NEW])
    assert TableNote.objects.get().status == "rejected"      # the decision is kept as it was


def test_hide_takes_a_table_out_of_the_list_and_it_stays_out(boss, staff, mysql, notes_store):
    reply = api_post(boss, "api_new_tables_hide", {"table": NEW})

    assert reply.status_code == 200 and reply.json() == {"table": NEW, "message": new_tables.HIDDEN}
    row = TableNote.objects.get()
    assert (row.table_name, row.hidden, row.status, row.note, row.in_notes) == (NEW, True, "", "", False)
    assert row.hidden_by_name == "boss" and row.hidden_at is not None
    for _ in range(2):                                        # every new check: not listed, not counted
        checked = api_get(boss, "api_new_tables_check").json()
        assert [t["table"] for t in checked["tables"]] == [ODD] and checked["table_count"] == 4
        assert checked["hidden"] == [{"table": NEW, "columns": 4, "can_add": True, "why_not": "", "status": "",
                                      "note": "", "by": "boss", "at": checked["hidden"][0]["at"]}]
        assert checked["hidden"][0]["at"]
    assert api_get(boss, "api_new_tables").json() == {"approved": [], "drafts": [], "leaving": []}
    assert AuditLog.objects.filter(action="table_hidden", target=NEW).count() == 1
    # nothing changed for the Assistant: the notes store as it was, no approved table, no AI call, no sample read
    assert len(stored(notes_store)) == 2 and new_tables.approved_names() == frozenset()
    assert not mysql.samples() and all(sql == new_tables.TABLES_SQL for sql, _ in mysql.asked)


def test_a_table_with_an_odd_name_can_be_hidden_too(boss, mysql):
    assert api_post(boss, "api_new_tables_hide", {"table": ODD}).status_code == 200
    assert listed(boss) == ([NEW], [ODD])
    assert all(sql == new_tables.TABLES_SQL for sql, _ in mysql.asked)   # the name was only compared


def test_a_table_that_has_a_note_cannot_be_hidden(boss, mysql):
    response = api_post(boss, "api_new_tables_hide", {"table": NOTED})
    assert response.status_code == 400 and response.json()["detail"] == new_tables.HAS_NOTE
    TableNote.objects.create(table_name=NEW, note=DRAFT, status="approved")
    assert api_post(boss, "api_new_tables_hide", {"table": NEW}).json()["detail"] == new_tables.HAS_NOTE
    assert not TableNote.objects.filter(hidden=True).exists()


def test_unhide_lists_the_table_again(boss, mysql):
    api_post(boss, "api_new_tables_hide", {"table": NEW})

    reply = api_post(boss, "api_new_tables_unhide", {"table": NEW})

    assert reply.status_code == 200 and reply.json() == {"table": NEW, "message": new_tables.UNHIDDEN}
    checked = api_get(boss, "api_new_tables_check").json()
    assert checked["hidden"] == [] and checked["tables"][1] == {
        "table": NEW, "columns": 4, "can_add": True, "why_not": "", "status": "", "note": "", "by": "", "at": ""}
    assert AuditLog.objects.filter(action="table_unhidden", target=NEW).count() == 1
    response = api_post(boss, "api_new_tables_unhide", {"table": NEW})       # not hidden now
    assert response.status_code == 404 and response.json()["detail"] == new_tables.NOT_HIDDEN
    assert AuditLog.objects.filter(action="table_unhidden").count() == 1


def test_hide_all_hides_the_listed_tables_and_only_those(boss, mysql, notes_store):
    api_post(boss, "api_new_tables_hide", {"table": ODD})                     # hidden before: not hidden twice
    AuditLog.objects.all().delete()

    reply = api_post(boss, "api_new_tables_hide_all", {"tables": [NEW, ODD, NOTED, "nosuch_table", "x` --"]})

    assert reply.status_code == 200 and reply.json() == {"hidden": [NEW], "message": new_tables.HIDDEN}
    assert listed(boss) == ([], [ODD, NEW])
    assert sorted(TableNote.objects.values_list("table_name", flat=True)) == [ODD, NEW]   # no row for the others
    assert [a.target for a in AuditLog.objects.filter(action="table_hidden")] == [NEW]
    assert len(stored(notes_store)) == 2 and all(sql == new_tables.TABLES_SQL for sql, _ in mysql.asked)
    again = api_post(boss, "api_new_tables_hide_all", {"tables": [NEW, ODD]})  # nothing left to hide
    assert again.status_code == 400 and again.json()["detail"] == new_tables.NOTHING_TO_HIDE


def test_hide_all_of_the_whole_list(boss, mysql):
    names, _ = listed(boss)
    reply = api_post(boss, "api_new_tables_hide_all", {"tables": names}).json()
    assert reply == {"hidden": sorted(names), "message": new_tables.HIDDEN_ALL.format(count=2)}
    assert listed(boss) == ([], [ODD, NEW])
    assert AuditLog.objects.filter(action="table_hidden").count() == 2      # one line per table


@pytest.mark.parametrize("body", ["[]", "not json", "{}", '{"tables": "fact_dispatch_plans"}', '{"tables": [5]}',
                                  '{"tables": [["fact_dispatch_plans"]]}'])
def test_hide_all_needs_a_list_of_names(boss, mysql, body):
    response = boss.post(reverse("api_new_tables_hide_all"), data=body, content_type="application/json")
    assert response.status_code == 400 and not TableNote.objects.exists()


def test_hide_with_mysql_down_is_a_friendly_503(boss, mysql):
    mysql.error = warehouse.WarehouseUnavailable("Cannot connect to MySQL as reader: (2003) host 10.0.0.5")
    for name, body in [("api_new_tables_hide", {"table": NEW}), ("api_new_tables_hide_all", {"tables": [NEW]})]:
        response = api_post(boss, name, body)
        assert response.status_code == 503 and response.json()["detail"] == new_tables.MYSQL_DOWN
    assert not TableNote.objects.exists()


def test_hiding_a_table_keeps_its_draft_and_unhide_brings_it_back(boss, mysql, monkeypatch):
    use_fake_ai(monkeypatch, [DRAFT])
    api_post(boss, "api_new_tables_draft", {"table": NEW})

    api_post(boss, "api_new_tables_hide", {"table": NEW})

    row = TableNote.objects.get()
    assert row.hidden and row.status == "draft" and row.note == DRAFT
    assert api_get(boss, "api_new_tables").json()["drafts"] == []           # not waiting for a decision any more
    assert api_get(boss, "api_new_tables_check").json()["hidden"][0]["status"] == "draft"
    api_post(boss, "api_new_tables_unhide", {"table": NEW})
    assert [n["table"] for n in api_get(boss, "api_new_tables").json()["drafts"]] == [NEW]
    assert api_get(boss, "api_new_tables_check").json()["tables"][1]["note"] == DRAFT


def test_a_hidden_table_whose_note_is_approved_is_a_noted_table(boss, mysql, notes_store, monkeypatch):
    monkeypatch.setattr(warehouse, "schema", lambda: SCHEMA)
    api_post(boss, "api_new_tables_hide", {"table": NEW})
    assert new_tables.approved_names() == frozenset() and NEW not in memory.data_dictionary()

    reply = api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT}).json()

    assert reply["loaded"] is True and reply["note"]["status"] == "approved"
    row = TableNote.objects.get()
    assert row.status == "approved" and row.hidden is False and row.in_notes
    assert "approved_table-fact_dispatch_plans" in stored(notes_store)
    assert new_tables.approved_names() == {NEW} and NEW in memory.data_dictionary()
    assert listed(boss) == ([ODD], [])                                      # neither new nor hidden
    assert [n["table"] for n in api_get(boss, "api_new_tables").json()["approved"]] == [NEW]


def test_hiding_changes_nothing_the_assistant_sees(boss, mysql, monkeypatch, notes_store):
    """Hidden = out of the admin's list only: the schema of the SQL guard / the MCP, the dictionary, the picked
    tables and the notes store are the same with a hidden table as without."""
    monkeypatch.setattr(warehouse, "schema", lambda: SCHEMA)
    before = (warehouse.allowed_tables(), warehouse.schema_text(), memory.data_dictionary(),
              agent.schema_for_prompt(f"sales by customer and {NEW}", []), stored(notes_store))
    names_before = agent._picked_tables(f"how many {NEW} rows by customer sales", [], set(SCHEMA))

    api_post(boss, "api_new_tables_hide_all", {"tables": [NEW, ODD]})
    new_tables.clear_cache()

    assert TableNote.objects.filter(hidden=True).count() == 2
    assert (warehouse.allowed_tables(), warehouse.schema_text(), memory.data_dictionary(),
            agent.schema_for_prompt(f"sales by customer and {NEW}", []), stored(notes_store)) == before
    assert agent._picked_tables(f"how many {NEW} rows by customer sales", [], set(SCHEMA)) == names_before
    assert new_tables.approved_names() == frozenset() and new_tables.approved_chunks() == []
    # a table that is in ss_gold can be queried as before, hidden or not
    assert NEW in sql_guard.check_sql(f"SELECT COUNT(*) FROM {NEW}", warehouse.allowed_tables())


def test_remove_takes_an_approved_note_out_again(boss, mysql, notes_store):
    api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT})
    assert len(stored(notes_store)) == 3 and new_tables.approved_names() == {NEW}

    reply = api_post(boss, "api_new_tables_remove", {"table": NEW}).json()

    assert reply["unloaded"] is True and reply["message"] == new_tables.REMOVED
    row = TableNote.objects.get()
    assert row.status == "removed" and not row.in_notes and row.note == DRAFT      # the text is kept
    assert set(stored(notes_store)) == {"data_dictionary-001", "business_rules-001"}
    assert new_tables.approved_names() == frozenset() and NEW not in memory.data_dictionary()
    assert AuditLog.objects.filter(action="table_note_removed", target=NEW).count() == 1
    assert api_post(boss, "api_new_tables_remove", {"table": NEW}).status_code == 404   # nothing approved now
    assert [t["status"] for t in api_get(boss, "api_new_tables_check").json()["tables"]] == ["", "removed"]


def test_remove_with_qdrant_down_counts_nowhere_and_can_be_tried_again(boss, mysql, monkeypatch, notes_store):
    api_post(boss, "api_new_tables_approve", {"table": NEW, "note": DRAFT})
    take = vectorstore.remove_chunks
    monkeypatch.setattr(vectorstore, "remove_chunks",
                        lambda ids: (_ for _ in ()).throw(store.VectorStoreUnavailable(store.QDRANT_DOWN)))

    reply = api_post(boss, "api_new_tables_remove", {"table": NEW}).json()

    assert reply["unloaded"] is False and "still in the Assistant's notes" in reply["message"]
    assert new_tables.approved_names() == frozenset()                    # the code no longer counts it
    listed = api_get(boss, "api_new_tables").json()
    assert listed["approved"] == [] and [n["table"] for n in listed["leaving"]] == [NEW]
    monkeypatch.setattr(vectorstore, "remove_chunks", take)
    again = api_post(boss, "api_new_tables_load", {"table": NEW}).json()
    assert again["message"] == new_tables.REMOVED and "approved_table-fact_dispatch_plans" not in stored(notes_store)
    assert api_get(boss, "api_new_tables").json()["leaving"] == []
    assert api_post(boss, "api_new_tables_load", {"table": NEW}).json()["detail"] == new_tables.NOTHING_TO_LOAD


# ---------- only an approved note counts in the chat's code ----------

SCHEMA = {NOTED: ["customer_id", "customer_name"], "fact_invoice_lines": ["invoice_id", "customer_id"],
          "dim_calendar": ["date_id"], "fact_stock_ledger": ["product_id"], NEW: ["plan_id", "customer_id", "is_urgent", "remarks"]}
NOTE_HIT = {"kind": "table", "heading": "fact_dispatch_plans - one planned dispatch", "text": DRAFT, "source": "x"}
SALES = "total sales by customer"   # picks fact_invoice_lines + dim_customers, so not every table is shown


def keep(status):
    TableNote.objects.create(table_name=NEW, note=DRAFT, status=status)
    new_tables.clear_cache()


@pytest.mark.parametrize("status", ["draft", "rejected", "removed"])
def test_a_note_that_is_not_approved_counts_nowhere(monkeypatch, status):
    monkeypatch.setattr(warehouse, "schema", lambda: SCHEMA)
    plain = memory.data_dictionary()
    keep(status)

    assert new_tables.approved_names() == frozenset() and new_tables.approved_chunks() == []
    assert memory.data_dictionary() is plain and NEW not in plain             # the file's dictionary, untouched
    assert NEW not in agent.yes_no_columns()
    # (its note is not in the Assistant's notes, so no search can retrieve it: no hit)
    assert NEW not in agent._picked_tables(f"how many {NEW} rows by customer sales", [], set(SCHEMA))
    schema, full = agent.schema_for_prompt(f"sales by customer and {NEW}", [])
    assert not full and f"{NEW}:" not in schema


def test_an_approved_table_is_known_to_the_chat(monkeypatch):
    monkeypatch.setattr(warehouse, "schema", lambda: SCHEMA)
    before = dict(memory._file_dictionary())
    keep("approved")

    assert new_tables.approved_names() == {NEW}
    dictionary = memory.data_dictionary()
    assert dictionary[NEW]["customer_id"] == "Customer of the plan."
    assert {t: c for t, c in dictionary.items() if t != NEW} == before          # every existing note as it was
    assert memory.data_dictionary() is dictionary                               # made once, not per call
    assert agent.yes_no_columns()[NEW] == {"is_urgent"}                         # its 'Y' / 'N' column is checked
    # the SQL call shows its columns when its note was retrieved, or when the question names it
    schema, full = agent.schema_for_prompt(SALES, [NOTE_HIT])
    assert not full and f"{NEW}: plan_id, customer_id, is_urgent, remarks" in schema
    assert NEW in agent._picked_tables(f"sales and {NEW} by customer", [], set(SCHEMA))
    assert NEW not in agent._picked_tables(SALES, [], set(SCHEMA))              # other questions: as before
    assert NEW not in agent._picked_tables(f"sales in my_{NEW}_x", [], set(SCHEMA))
    # the SQL guard lets a query on it through, and refuses a table that is in no list
    cleaned = sql_guard.check_sql(f"SELECT COUNT(*) FROM {NEW} WHERE is_urgent = 'Y'", warehouse.allowed_tables())
    assert NEW in cleaned
    with pytest.raises(sql_guard.GuardError):
        sql_guard.check_sql("SELECT * FROM fact_other_plans", warehouse.allowed_tables())


def test_picking_is_as_before_without_an_approved_note(monkeypatch):
    monkeypatch.setattr(warehouse, "schema", lambda: SCHEMA)
    hits = [{"kind": "table", "heading": "dim_customers - one customer", "text": "x"}]
    assert agent._picked_tables(SALES, hits, set(SCHEMA)) == {"dim_calendar", "dim_customers", "fact_invoice_lines"}


def test_a_table_made_after_the_start_reaches_the_schema_only_when_approved(monkeypatch):
    """warehouse.schema() is read once per process: a table made later is not in it. An approved note makes it read
    information_schema once more - for the SQL guard, the schema text and the MCP get_schema."""
    from portal import mcp_server

    old = {name: columns for name, columns in SCHEMA.items() if name != NEW}
    reads = []
    monkeypatch.setattr(warehouse, "_schema_now", lambda: reads.append(1) or (old if len(reads) == 1 else SCHEMA))

    assert NEW not in warehouse.schema() and NEW not in warehouse.schema() and len(reads) == 1
    keep("draft")
    assert NEW not in warehouse.allowed_tables() and len(reads) == 1            # a draft changes nothing
    TableNote.objects.update(status="approved")
    new_tables.clear_cache()
    assert NEW in warehouse.allowed_tables() and len(reads) == 2                # read once more
    assert f"{NEW}: plan_id" in warehouse.schema_text() and len(reads) == 2     # and kept again
    assert mcp_server.get_schema([NEW]).startswith(f"{NEW}: plan_id, customer_id")


def test_an_approved_table_that_was_dropped_is_not_read_again_and_again(monkeypatch):
    old = {name: columns for name, columns in SCHEMA.items() if name != NEW}
    reads = []
    monkeypatch.setattr(warehouse, "_schema_now", lambda: reads.append(1) or old)
    keep("approved")
    for _ in range(3):
        assert NEW not in warehouse.allowed_tables()
    assert len(reads) == 2      # the first read + ONE more try


def test_a_failed_extra_read_keeps_the_schema(monkeypatch):
    old = {name: columns for name, columns in SCHEMA.items() if name != NEW}
    monkeypatch.setattr(warehouse, "_schema_kept", [old])
    monkeypatch.setattr(warehouse, "_schema_now",
                        lambda: (_ for _ in ()).throw(warehouse.WarehouseUnavailable("down")))
    keep("approved")
    assert warehouse.schema() is old


def test_the_check_names_an_approved_table_that_is_gone(boss, mysql):
    TableNote.objects.create(table_name="fact_old_plans", note="## fact_old_plans - x\n\ny", status="approved")
    assert api_get(boss, "api_new_tables_check").json()["gone"] == ["fact_old_plans"]


# ---------- ingest_docs ----------

def test_ingest_docs_adds_the_approved_notes_and_no_other(monkeypatch, capsys):
    TableNote.objects.create(table_name=NEW, note=DRAFT, status="approved", in_notes=False)
    TableNote.objects.create(table_name="fact_a", note="## fact_a - a\n\ndraft", status="draft")
    TableNote.objects.create(table_name="fact_b", note="## fact_b - b\n\nrejected", status="rejected")
    TableNote.objects.create(table_name="fact_c", note="## fact_c - c\n\nremoved", status="removed", in_notes=True)
    built = []
    monkeypatch.setattr(ingest_docs, "sync", lambda chunks, progress=None, plan=None: built.extend(chunks) or {
        "new": len(chunks), "changed": 0, "removed": 0, "unchanged": 0, "embed": len(chunks), "full": "",
        "total": len(chunks)})

    call_command("ingest_docs")

    ours = [chunk for chunk in built if chunk["source"] == new_tables.SOURCE]
    assert [chunk["id"] for chunk in ours] == ["approved_table-fact_dispatch_plans"]
    assert ours[0]["kind"] == "table" and ours[0]["heading"] == "fact_dispatch_plans - one planned dispatch"
    assert built[-1] is ours[0] and len(built) > 50                   # after every piece of docs/*.md
    assert [c["id"] for c in built[:-1]] == [c["id"] for c in ingest_docs.load_docs(ingest_docs.settings.BASE_DIR / "docs")]
    assert f"  {new_tables.SOURCE}: 1" in capsys.readouterr().out
    assert TableNote.objects.get(table_name=NEW).in_notes is True       # it is in the rebuilt collection
    assert TableNote.objects.get(table_name="fact_c").in_notes is False  # and the removed one is out


def test_ingest_docs_stops_when_the_approved_notes_cannot_be_read(monkeypatch):
    from django.core.management.base import CommandError

    monkeypatch.setattr(new_tables, "approved_chunks", lambda: (_ for _ in ()).throw(RuntimeError("no table")))
    monkeypatch.setattr(ingest_docs, "rebuild", lambda *a, **k: pytest.fail("nothing may be rebuilt"))
    monkeypatch.setattr(ingest_docs, "sync", lambda *a, **k: pytest.fail("nothing may be changed"))
    with pytest.raises(CommandError, match="approved table notes could not be read"):
        call_command("ingest_docs")
