import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


class ConversationQuerySet(models.QuerySet):
    def visible(self):
        """The chats that were not deleted (a deleted chat is kept for the audit log, but nobody sees it)."""
        return self.filter(deleted_at__isnull=True)


class Conversation(models.Model):
    """One Manufacturing Intelligence chat (like a ChatGPT conversation): the questions a user asked in it, listed on
    the left of the Ask page. A chat is only made with its first question, so no empty chats pile up.
    "Remove from list" only hides it (archived) - its questions stay in History; "Delete" hides the
    chat AND its questions everywhere for the user (soft delete, 03-Nov): the rows stay, so the audit
    log never loses what was asked; staff still open those questions from the Audit page."""

    TITLE_CHARS = 60  # the list shows the first question, cut to about this length

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="conversations")
    title = models.CharField(max_length=200)                  # first question, or what the user renamed it to
    created_at = models.DateTimeField(default=timezone.now)   # time of the first question
    updated_at = models.DateTimeField(default=timezone.now)   # time of the last question (list order)
    archived = models.BooleanField(default=False)             # "Remove from list": hidden, still in History
    # 17-Nov: "ml" = a chat of the ML Insights page (its questions are answered from the ml_ tables first);
    # '' = a chat of the Assistant. Set by the chat's first question, kept for every follow-up.
    # 09-Dec: ML Insights is merged into the Assistant (an ML question gets the ML help there): new chats are '';
    # an old "ml" chat keeps its mode and still answers as before
    mode = models.CharField(max_length=10, blank=True, default="")
    # "Delete": when and by whom (empty = not deleted); a deleted chat and its questions are hidden for good
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    objects = ConversationQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at", "-pk"]  # most recently used first

    def __str__(self):
        return self.title

    @classmethod
    def title_from(cls, text):
        """'Top 5 customers by invoice value in Aug 2026?' - one line, at most TITLE_CHARS
        characters, cut at a word with an ellipsis when it is longer."""
        line = " ".join((text or "").split()) or "New chat"
        if len(line) <= cls.TITLE_CHARS:
            return line
        cut = line[:cls.TITLE_CHARS - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
        return (cut or line[:cls.TITLE_CHARS - 1]) + "…"


class QuestionQuerySet(models.QuerySet):
    def visible(self):
        """The questions the user still sees: not in a deleted chat (questions outside a chat count too).
        The AI usage counts every question (usage.py) - tokens of a deleted chat were still used."""
        return self.filter(Q(conversation__isnull=True) | Q(conversation__deleted_at__isnull=True))


class Question(models.Model):
    """One question a user asked on the Manufacturing Intelligence page, with what came back. It is the audit trail of the
    questions: a deleted chat only hides its questions, they are never removed by the app."""

    # how the question ended
    STATUS_CHOICES = [
        ("ok", "Answered"),        # SQL ran, rows + answer shown
        ("docs", "From documents"),  # answered from the company PDFs (the pages are the sources), no SQL
        ("nodata", "No data"),     # an SS Manufacturing business question, but its data is not in ss_gold (e.g. profit)
        ("general", "General answer"),  # not about the data or documents ("who are you", "what is GST?"): the AI
                                        # answered it itself - no SQL, no rows (17-Nov)
        ("refused", "Refused"),    # a request to change data or to bend the rules - no SQL was run
        ("to_ml", "Ask in ML Insights"),  # 23-Nov: an ML question asked in the Assistant (the AI replied ML_QUESTION):
                                          # the card sends it to ML Insights - no SQL was run, no rows. 09-Dec:
                                          # old saved answers only - the Assistant now asks it again with the ML help

        ("error", "Failed"),       # no working SQL after 3 tries, or a service was down
        ("memory", "Saved to memory"),  # old "Remember that ..." rows only (user memory removed 19-Nov): kept so
                                        # they still display; nothing new is saved with it
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="questions")
    # the chat it was asked in; deleting a chat in the app only hides its questions (empty only for
    # questions saved outside a chat, e.g. by tools)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, null=True, blank=True,
                                     related_name="questions")
    text = models.TextField()                       # the question as typed
    sql = models.TextField(blank=True)              # the SQL that was run (only when it ran)
    answer = models.TextField(blank=True)           # the short answer shown
    rows_count = models.IntegerField(null=True, blank=True)  # rows the SQL returned
    secs = models.FloatField(null=True, blank=True)          # how long it took
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="ok")
    error = models.TextField(blank=True)            # what went wrong (for the admin), never a secret
    sources = models.JSONField(default=list, blank=True)  # the docs pieces used: [{heading, kind, ...}]
    tries = models.PositiveSmallIntegerField(default=0)   # how many SQL attempts the AI needed
    model = models.CharField(max_length=100, blank=True, default="")  # Groq model that answered
    # Groq tokens as Groq reported them (empty for questions saved before tokens were counted)
    sql_tokens = models.PositiveIntegerField(null=True, blank=True)     # SQL step, all tries together
    answer_tokens = models.PositiveIntegerField(null=True, blank=True)  # answer-writing step
    total_tokens = models.PositiveIntegerField(null=True, blank=True)   # both steps
    created_at = models.DateTimeField(auto_now_add=True)
    # "Edit" on the Ask page (like ChatGPT): the edited question is a NEW row that takes this one's
    # place in the chat; this one is then hidden from the chat but stays in History, marked edited
    replaced_by = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="replaces")
    chat_order = models.DateTimeField(null=True, blank=True)  # its place in the chat (empty = created_at)
    # a follow-up question ('and for Sep?') written out on its own, as the AI understood it with the
    # chat's earlier questions ('' = the question was understood on its own)
    understood_as = models.TextField(blank=True, default="")
    # seconds per step, e.g. {"embed": 0.05, "sql_ai": 6.5, "mysql": 0.8, "wait": 45.0} (agent.STEP_NAMES);
    # empty for questions saved before the steps were timed (02-Nov)
    step_secs = models.JSONField(null=True, blank=True)
    # the chart the SQL call's "CHART: <kind>" line named, asked for or suggested by the AI ("bar", "hbar", "pie" ...
    # agent.CHART_KINDS); 'none' = the AI said no chart helps (19-Nov: the Ask page shows the table first);
    # '' = no CHART line, or saved before 17-Nov - the Ask page then picks the chart itself
    chart_kind = models.CharField(max_length=20, blank=True, default="")
    # 19-Nov: the result columns the CHART line names to draw, e.g. {"value": "stock_qty", "label": "product_code"}
    # (+ "series"; agent.chart_columns_line). The Ask page uses them when the rows have those columns, else picks the
    # columns itself; empty = none named, or saved before 19-Nov
    chart_columns = models.JSONField(null=True, blank=True)
    # 10-Dec: the 3 follow-up questions the AI suggested under this answer (portal/suggestions.py) - asked once,
    # kept, so a chat opened again shows the same ones; [] = none asked for yet, or the AI could not write them
    followups = models.JSONField(default=list, blank=True)
    # 18-Nov: why another AI model than the chain's first answered ("chosen by you", "Groq's daily limit was reached",
    # the backup model's plain note) - saved so a reopened card says the same; '' = the first model answered, or the
    # question was saved before this field (the card then says it from the model name: api._model_fields)
    model_note = models.CharField(max_length=200, blank=True, default="")

    objects = QuestionQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]  # newest first

    def __str__(self):
        return self.text[:80]

    @property
    def total_tokens_text(self):
        """'4,517' for the History table, '-' when not counted."""
        return "-" if self.total_tokens is None else f"{self.total_tokens:,}"


# 19-Nov: the user memory feature was removed (no code reads or writes this model any more); the model is kept
# only so no data or table is dropped - removing it (and its table) is a separate later decision.
class UserMemory(models.Model):
    """One fact a user asked the app to remember (like ChatGPT's "Memory"), e.g. "I only work with export
    sales" - the old Memory page's rows (unused since 19-Nov)."""

    MAX_CHARS = 300  # one memory is a short sentence

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memories")
    text = models.CharField(max_length=MAX_CHARS)             # the fact, cleaned ("I only work with export sales")
    created_at = models.DateTimeField(default=timezone.now)
    # the question that said "Remember that ..." (empty when added on the Memory page, or that question was deleted)
    question = models.ForeignKey(Question, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="memories")

    class Meta:
        ordering = ["-created_at", "-pk"]  # newest first

    def __str__(self):
        return self.text[:80]


class SavedQuery(models.Model):
    """One SQL an administrator saved on the SQL page (like a saved script in MySQL Workbench), kept in the app's
    own database - never in ss_gold. Only text: saving never runs the SQL and never checks it; it is checked by the
    SQL guard and run read-only only when someone presses Run. Only the owner changes or deletes it; when shared,
    the other administrators see it too (and can "Save as" their own copy). The SQL is at most
    sql_page.MAX_SQL_CHARS (20,000) characters - checked by the views."""

    MAX_NAME_CHARS = 120
    MAX_PER_USER = 200  # saved queries one person can keep

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_queries")
    name = models.CharField(max_length=MAX_NAME_CHARS)  # unique per owner, whatever the case (checked by the views)
    sql = models.TextField()
    shared = models.BooleanField(default=False)          # True: the other administrators see it under "Shared"
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]  # the latest change first
        constraints = [models.UniqueConstraint(fields=["owner", "name"], name="saved_query_name_per_owner")]

    def __str__(self):
        return self.name


class AuditLog(models.Model):
    """One line of the audit log: who did what and when (sign-ins, people, chats, memories, Excel files,
    MCP calls) - written only by portal/audit.py, read by staff on the Audit page. Read-only: the app
    never changes or deletes a line, and the Django admin only shows them. The questions themselves are
    not copied here - the Question table is their audit trail (a line points to one by its id).
    `details` is a small JSON with what changed - never a password, hash or key."""

    # the action codes, with the plain words the Audit page shows
    ACTIONS = [
        ("login_ok", "Signed in"),
        ("login_failed", "Sign-in failed"),
        ("logout", "Signed out"),
        ("user_created", "Person added"),
        ("user_changed", "Person changed"),
        ("user_roles_changed", "Admin rights changed"),
        ("user_activated", "Person switched on"),
        ("user_deactivated", "Person switched off"),
        ("password_reset", "Password reset"),
        ("chat_renamed", "Chat renamed"),
        ("chat_removed", "Chat removed from list"),
        ("chat_restored", "Chat restored"),
        ("chat_deleted", "Chat deleted"),
        ("question_edited", "Question edited"),
        ("ask_again", "Question asked again"),
        ("memory_added", "Memory added"),
        ("memory_deleted", "Memory deleted"),
        ("memory_delete_all", "All memories deleted"),
        ("excel_downloaded", "Excel downloaded"),
        ("mcp_run_sql", "MCP: SQL run"),
        ("mcp_search_notes", "MCP: notes searched"),
        ("mcp_search_documents", "MCP: documents searched"),
        ("mcp_get_schema", "MCP: schema read"),
        ("sql_run", "SQL page: query run"),
        ("sql_excel", "SQL page: Excel downloaded"),
        ("sql_saved", "SQL page: query saved"),
        ("sql_saved_changed", "SQL page: saved query changed"),
        ("sql_saved_shared", "SQL page: saved query shared / made private"),
        ("sql_saved_deleted", "SQL page: saved query deleted"),
        # 14-Dec: the production document registry (its API was removed on 18-Dec; older audit rows keep these actions)
        ("registry_uploaded", "Registry: document added"),
        ("registry_version_added", "Registry: new version added"),
        ("registry_approved", "Registry: version approved"),
        ("registry_linked", "Registry: link added"),
        ("registry_unlinked", "Registry: link removed"),
        ("registry_downloaded", "Registry: file downloaded"),
        # 15-Dec: a technician's review of a Machine Health alarm (maintenance_api.py)
        ("maintenance_reviewed", "Machine Health: alarm reviewed"),
        # 21-Dec: an admin connected / disconnected the Data Catalog page (catalog_api.py; never the token)
        ("catalog_connected", "Data Catalog: connection saved"),
        ("catalog_disconnected", "Data Catalog: connection removed"),
        # 24-Dec: the note of a new ss_gold table (new_tables_api.py): only an approved one reaches the Assistant
        ("table_note_drafted", "New tables: draft note written"),
        ("table_note_approved", "New tables: note approved"),
        ("table_note_rejected", "New tables: table rejected"),
        ("table_note_removed", "New tables: note removed"),
        # hidden = only out of the admin's "no note" list; nothing changes for the Assistant
        ("table_hidden", "New tables: table hidden from the list"),
        ("table_unhidden", "New tables: table shown in the list again"),
    ]
    USER_AGENT_CHARS = 200

    created_at = models.DateTimeField(default=timezone.now)
    # who did it (empty: a failed sign-in, an MCP call, or the person was deleted later - username still says who)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")
    username = models.CharField(max_length=150, blank=True)   # a copy, so the line stays readable
    action = models.CharField(max_length=30, choices=ACTIONS)
    target = models.CharField(max_length=100, blank=True)     # what it was done to: "chat 12", "user 5", "memory 3"
    details = models.JSONField(default=dict, blank=True)      # small, never a secret
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=USER_AGENT_CHARS, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]  # newest first
        indexes = [models.Index(fields=["created_at"], name="audit_time_idx"),
                   models.Index(fields=["action"], name="audit_action_idx")]

    def __str__(self):
        return f"{self.created_at:%d %b %Y %H:%M} {self.username or '-'} {self.action} {self.target}"

    def save(self, *args, **kwargs):
        """Only new lines are written: a line already saved is never changed."""
        if self.pk is not None and not self._state.adding:
            raise PermissionError("An audit log line cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("An audit log line cannot be deleted.")


# ---------- 09-Dec: CAD Cost Estimation (the Cost Estimator page; the rule and the model are in portal/cost*.py) ----------

class CadFileStorage(FileSystemStorage):
    """09-Dec: the stored STEP files, in the app's data folder (cost.app_data_dir()/cad_files) - read every time,
    so a test (or the Docker volume /app/data) decides where they go. Never served as a static or media URL."""

    @property
    def base_location(self):
        from .cost import app_data_dir
        return str(app_data_dir() / "cad_files")

    @property
    def location(self):
        return os.path.abspath(self.base_location)


def cad_file_storage():
    return CadFileStorage()


class CostRoute(models.Model):
    """09-Dec: one manufacturing route (ordered operations) for a part family. simulated = demo values, not a
    route engineering confirmed."""
    name = models.CharField(max_length=120, unique=True)
    part_family = models.CharField(max_length=60, blank=True)
    simulated = models.BooleanField(default=True)
    source = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CostOperation(models.Model):
    """09-Dec: one step of a route: setup minutes per batch, run minutes per part and the hourly rate (INR)."""
    route = models.ForeignKey(CostRoute, on_delete=models.CASCADE, related_name="operations")
    seq = models.PositiveIntegerField()
    operation = models.CharField(max_length=80)          # e.g. 'CNC turning'
    work_centre = models.CharField(max_length=80, blank=True)
    setup_min_per_batch = models.FloatField()
    run_min_per_part = models.FloatField()
    hourly_rate_inr = models.FloatField()
    source = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["route", "seq"]
        constraints = [models.UniqueConstraint(fields=["route", "seq"], name="cost_operation_seq_per_route")]

    def __str__(self):
        return f"{self.route.name} {self.seq} {self.operation}"


class MaterialRate(models.Model):
    """09-Dec: a material grade's density and INR/kg on a rate date (the newest date is the one used). 23-Dec: per stock
    form, as a bar and a casting cost differently ('' = any form); a rate entered for real (simulated=False) wins over
    a seeded one (cost_prices.Rates)."""
    grade = models.CharField(max_length=30)              # FC200, ADC12, SUS304 ...
    form = models.CharField(max_length=10, blank=True, default="", db_default="")   # 'casting' | 'bar' | 'plate' | ''
    description = models.CharField(max_length=100, blank=True)
    density_g_cm3 = models.FloatField()
    inr_per_kg = models.FloatField()
    rate_date = models.DateField()
    source = models.CharField(max_length=200, blank=True)
    simulated = models.BooleanField(default=True)

    class Meta:
        ordering = ["grade", "-rate_date"]
        constraints = [models.UniqueConstraint(fields=["grade", "form", "rate_date"], name="material_rate_per_form_date")]

    def __str__(self):
        return f"{self.grade} {self.inr_per_kg} INR/kg ({self.rate_date})"


class PriceListEntry(models.Model):
    """28-Dec: one price of the Cost Estimator's price list (price_list.py), first filled from the market prices read on
    23-Dec (migration 0035). key says what it is (cost_prices.py). price = what a cost uses, market_price = the one read
    from the web, which stays with its low / high / sources when staff change the price. Materials are costed with
    MaterialRate and machines with CostOperation: their entries here are the market reading shown next to those."""
    MATERIAL, BOUGHT, MACHINE = "material", "bought", "machine"
    KINDS = [(MATERIAL, "Material"), (BOUGHT, "Bought part"), (MACHINE, "Machine rate")]
    MARKET, CONFIRMED = "market", "confirmed"
    STATUSES = [(MARKET, "Market price"), (CONFIRMED, "Confirmed price")]

    key = models.CharField(max_length=60, unique=True)          # bearing_6206, sus304_bar, rate_vmc ...
    name = models.CharField(max_length=120)
    specification = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS)
    unit = models.CharField(max_length=20)                      # INR/piece, INR/kg, INR/hour
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)     # null = none was found
    market_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    low = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    high = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    gst_included = models.BooleanField(null=True, blank=True)   # null = not stated by every source
    price_date = models.CharField(max_length=80, blank=True)    # as the sources say it, also a range
    read_on = models.DateField()
    confidence = models.CharField(max_length=10)                # high | medium | low | not found
    basis = models.TextField(blank=True)                        # how the price was chosen
    quantity = models.CharField(max_length=200, blank=True)     # per piece, per kg in small orders ...
    sources = models.JSONField(default=list, blank=True)        # [{title, url, price, note, read_on}]
    status = models.CharField(max_length=10, choices=STATUSES, default=MARKET)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    updated_by_name = models.CharField(max_length=150, blank=True)      # a copy, so the row stays readable
    updated_at = models.DateTimeField(null=True, blank=True)    # null = nobody changed it since it was read

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return f"{self.name}: {self.price} {self.unit}"


class PriceChange(models.Model):
    """28-Dec: one change on the price list: a PriceListEntry, a MaterialRate or a CostOperation's hourly rate."""
    ENTRY, MATERIAL_RATE, MACHINE_RATE = "entry", "material_rate", "machine_rate"
    KINDS = [(ENTRY, "Price list"), (MATERIAL_RATE, "Material rate"), (MACHINE_RATE, "Machine rate")]
    MAX_NOTE_CHARS = 300

    kind = models.CharField(max_length=15, choices=KINDS)
    row_id = models.PositiveBigIntegerField()                   # the id in that kind's own table
    name = models.CharField(max_length=200)                     # a copy, so the line stays readable
    old_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    new_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    old_status = models.CharField(max_length=10)                # market | confirmed | to_confirm (price_list.STATUSES)
    new_status = models.CharField(max_length=10)
    note = models.CharField(max_length=MAX_NOTE_CHARS, blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    changed_by_name = models.CharField(max_length=150, blank=True)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_at", "-pk"]
        indexes = [models.Index(fields=["kind", "row_id"], name="price_change_row_idx")]

    def __str__(self):
        return f"{self.name}: {self.old_price} -> {self.new_price}"


class CadPart(models.Model):
    """09-Dec: an item (dim_products.product_code) with its drawing revision, STEP file, geometry and raw stock.
    Units: mm, mm2, mm3, kg. simulated = a POC solid / demo values, not engineering's drawing."""
    product_code = models.CharField(max_length=30)
    description = models.CharField(max_length=200, blank=True)
    drawing_no = models.CharField(max_length=60, blank=True)
    revision = models.CharField(max_length=20, blank=True)
    material_grade = models.CharField(max_length=30, blank=True)
    route = models.ForeignKey(CostRoute, on_delete=models.SET_NULL, null=True, blank=True, related_name="parts")
    step_file = models.FileField(upload_to="steps/", storage=cad_file_storage, blank=True, max_length=200)
    volume_mm3 = models.FloatField(null=True, blank=True)
    surface_area_mm2 = models.FloatField(null=True, blank=True)
    length_mm = models.FloatField(null=True, blank=True)
    width_mm = models.FloatField(null=True, blank=True)
    height_mm = models.FloatField(null=True, blank=True)
    finished_weight_kg = models.FloatField(null=True, blank=True)
    stock_form = models.CharField(max_length=100, blank=True)   # e.g. 'Casting', 'Round bar 35 mm'
    stock_weight_kg = models.FloatField(null=True, blank=True)  # raw stock issued per part
    engineering_confirmed = models.BooleanField(default=False)
    simulated = models.BooleanField(default=True)
    source = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["product_code", "revision"]
        constraints = [models.UniqueConstraint(fields=["product_code", "drawing_no", "revision"],
                                               name="cad_part_per_drawing_revision")]

    def __str__(self):
        return f"{self.product_code} {self.drawing_no} rev {self.revision}"


class CostEstimate(models.Model):
    """09-Dec: one estimate a person made on the Cost Estimator page (the history): what went in, what came out."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    part = models.ForeignKey(CadPart, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    product_code = models.CharField(max_length=30, blank=True)
    material_grade = models.CharField(max_length=30, blank=True)
    batch_qty = models.PositiveIntegerField(default=1)
    total_per_part = models.FloatField(null=True, blank=True)
    batch_total = models.FloatField(null=True, blank=True)
    inputs = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict, blank=True)
    simulated = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class CostPump(models.Model):
    """23-Dec: a whole pump someone uploaded on the Cost Estimator (an assembly STEP, or several part files): the
    person's own, with what the STEP reader made of it. Its files are in <cad_files>/<folder> (cost_pump.py): the STEP
    files, pump.json (drawings, 3D model) and part_<seq>.json. The folder goes with the row (signals below)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    name = models.CharField(max_length=120)
    source = models.CharField(max_length=10)                    # 'assembly' (one file) | 'files' (part files together)
    file_names = models.JSONField(default=list)
    folder = models.CharField(max_length=120)                   # pumps/<user id>/<random name>
    bodies = models.PositiveIntegerField(default=0)
    volume_mm3 = models.FloatField(default=0)
    size_mm = models.JSONField(default=list)                    # [length, width, height]
    warnings = models.JSONField(default=list, blank=True)
    batch_qty = models.PositiveIntegerField(default=20)         # pumps made together

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.name} ({self.bodies} bodies)"


class CostPumpPart(models.Model):
    """23-Dec: one different part of a CostPump and how often it is in it, with what the person chose for it. An empty
    material / route = the matched item's own."""
    pump = models.ForeignKey(CostPump, on_delete=models.CASCADE, related_name="parts")
    seq = models.PositiveIntegerField()                         # 1, 2, ... in the file's order
    name = models.CharField(max_length=120)
    file_name = models.CharField(max_length=120, blank=True)
    quantity = models.PositiveIntegerField(default=1)           # per pump
    geometry = models.JSONField(default=dict)                   # volume, area, length, width, height (mm)
    features = models.JSONField(null=True, blank=True)
    item_code = models.CharField(max_length=30, blank=True)
    make_or_buy = models.CharField(max_length=4, blank=True)    # 'make' | 'buy' | '' not decided
    material_grade = models.CharField(max_length=30, blank=True)
    route = models.ForeignKey(CostRoute, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    stock_weight_kg = models.FloatField(null=True, blank=True)  # typed raw stock per part
    own_rate_inr_kg = models.FloatField(null=True, blank=True)  # typed material price, INR per kg (null = the rate's)
    unit_price = models.FloatField(null=True, blank=True)       # typed price of a bought part, INR each (null = market)
    motor_poles = models.PositiveSmallIntegerField(null=True, blank=True)   # 2 | 4 chosen for a motor (null = 4 assumed)
    price_typed = models.BooleanField(default=False, db_default=False)   # False with a price: filled in before 23-Dec's market prices
    unit_weight_kg = models.FloatField(null=True, blank=True)   # a bought part's weight, when typed

    class Meta:
        ordering = ["pump", "seq"]
        constraints = [models.UniqueConstraint(fields=["pump", "seq"], name="cost_pump_part_seq")]

    def __str__(self):
        return f"{self.pump_id}/{self.seq} {self.name} x{self.quantity}"


@receiver(post_delete, sender=CostPump)
def delete_pump_files(sender, instance, **kwargs):
    """A pump's files go with it, also when its user is deleted."""
    from .cost_pump import remove_folder
    remove_folder(instance.folder)


class CostModelRun(models.Model):
    """09-Dec: one training of the machining-cost model (train_cost_model): its metrics and the model file."""
    trained_at = models.DateTimeField(default=timezone.now)
    cases = models.PositiveIntegerField(default=0)
    designs = models.PositiveIntegerField(default=0)
    test_designs = models.PositiveIntegerField(default=0)
    mae_inr_per_part = models.FloatField(null=True, blank=True)
    model_file = models.CharField(max_length=300, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-trained_at", "-pk"]


class DailySuggestions(models.Model):
    """10-Dec: the day's questions the AI wrote for the start screens (portal/suggestions.py): the Assistant's starter
    cards, its ML questions, the ML Dashboard's "Ask about this" and the Home page's examples - one row per day, made
    once (in the background) from that day's facts; a page shows the newest row at once."""
    day = models.DateField(unique=True)
    questions = models.JSONField(default=dict)   # {"sales": "...", "forecast": "...", "examples": ["...", ...]}
    model = models.CharField(max_length=100, blank=True, default="")
    tokens = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-day"]

    def __str__(self):
        return f"Suggestions {self.day}"


# ---------- 14-Dec: the production document registry (stage 3 of the production digital thread) ----------
# Not the /documents page (the company PDFs the chat reads): these are the production documents - drawings, STEP
# models, specifications, work instructions, material certificates, inspection reports - with their versions and
# links. The files are in the app's data folder (registry.py: <data>/documents/<document id>/v<no>/<safe name>), never
# overwritten; what a document belongs to is ALWAYS a DocumentLink row, never its file name or its doc_no.

class Document(models.Model):
    """One registry document. status: 'approved' when one of its versions is approved, else 'draft'; 'superseded' is
    kept for a document replaced by another one (not set by this stage's API). Every document has an owner: the
    person who added it (created_by) and / or the role that owns it (owner_role, e.g. 'Quality engineer'); its
    revision is the version number, its effective date the version's effective_from (15-Dec)."""
    TYPES = [
        ("drawing", "Drawing"),
        ("step", "STEP model"),
        ("specification", "Specification"),
        ("work_instruction", "Work instruction"),
        ("material_certificate", "Material certificate"),
        ("inspection_report", "Inspection report"),
        # 15-Dec: the release gate, the quality controls and the supply paths
        ("requirement", "Requirement"),
        ("supplier_approval", "Supplier approval"),
        ("traveler", "Traveler"),
        ("nonconformance_report", "Non-conformance report"),
        ("test_report", "Test report"),
        ("release_record", "Release record"),
        ("packing_record", "Packing record"),
        ("test_procedure", "Test procedure"),
        ("calibration_certificate", "Calibration certificate"),
        ("purchase_order", "Purchase order"),
    ]
    STATUSES = [("draft", "Draft"), ("approved", "Approved"), ("superseded", "Superseded")]

    doc_no = models.CharField(max_length=60, unique=True)   # the document number people quote (DRG-..., WI-..., DOC-000012)
    doc_type = models.CharField(max_length=30, choices=TYPES)
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=STATUSES, default="draft")
    synthetic = models.BooleanField(default=False)          # a generated demo placeholder / a simulated POC file
    source = models.CharField(max_length=200, blank=True)   # 'upload', or what the seed command made it from
    owner_role = models.CharField(max_length=80, blank=True)  # 15-Dec: the role that owns it (text, e.g. a department)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["doc_no"]

    def __str__(self):
        return f"{self.doc_no} {self.title}"


class DocumentVersion(models.Model):
    """One stored file of a document. Never overwritten or deleted: a new file is a new version. status: draft, then
    approved; approving a version marks the older approved (and older draft) versions superseded."""
    STATUSES = [("draft", "Draft"), ("approved", "Approved"), ("superseded", "Superseded")]

    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="versions")
    version_no = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=STATUSES, default="draft")
    file_path = models.CharField(max_length=300)        # relative to the app's data folder: documents/<id>/v<no>/<name>
    file_name = models.CharField(max_length=120)        # the safe stored name (shown and used for the download)
    content_type = models.CharField(max_length=120)
    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    note = models.CharField(max_length=300, blank=True)
    # 15-Dec: the first day this version is in force (set when it is approved, unless given before)
    effective_from = models.DateField(null=True, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["document", "version_no"]
        constraints = [models.UniqueConstraint(fields=["document", "version_no"], name="registry_version_no_once")]

    def __str__(self):
        return f"{self.document.doc_no} v{self.version_no}"


class DocumentLink(models.Model):
    """What a document belongs to: an item code, a BOM revision (bom_id), a route operation (routing_id + op_no; no
    op_no = the whole route), a production order, a material lot or a finished lot; 15-Dec also a pump serial, a
    supplier, a supplier part ('<supplier_id>:<item_code>'), a purchase order, an outside-processing order, a goods
    receipt, a non-conformance, an inspection plan or an instrument. version empty = 'the latest approved version'; a
    version = pinned to that one (e.g. the drawing version an order was made to)."""
    KINDS = [
        ("item", "Item"),
        ("bom_revision", "BOM revision"),
        ("route_operation", "Route operation"),
        ("production_order", "Production order"),
        ("material_lot", "Material lot"),
        ("finished_lot", "Finished lot"),
        # 15-Dec
        ("serial", "Serial number"),
        ("supplier", "Supplier"),
        ("supplier_part", "Supplier part"),
        ("purchase_order", "Purchase order"),
        ("outside_process_order", "Outside-processing order"),
        ("goods_receipt", "Goods receipt"),
        ("nonconformance", "Non-conformance"),
        ("inspection_plan", "Inspection plan"),
        ("instrument", "Instrument"),
    ]

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="links")
    version = models.ForeignKey(DocumentVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    target_kind = models.CharField(max_length=30, choices=KINDS)
    target_key = models.CharField(max_length=60)
    op_no = models.PositiveIntegerField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["target_kind", "target_key", "op_no", "pk"]
        indexes = [models.Index(fields=["target_kind", "target_key"], name="registry_link_target")]

    def __str__(self):
        op = f" op {self.op_no}" if self.op_no is not None else ""
        return f"{self.document.doc_no} -> {self.target_kind} {self.target_key}{op}"


class MachineAlarmReview(models.Model):
    """15-Dec: a technician's review of one alarm of the Machine Health page (3+ unusual readings in a row the
    Isolation Forest flagged, ss_gold ml_maintenance_alarms - SIMULATED machine data). Kept here in the app database
    because the site's ss_gold login is read-only. 'confirmed' names the cause; 'false_alarm' says the readings were
    normal. One review per alarm (a new review replaces the old). The next `manage.py run_ml` passes the reviews to
    the ML: a confirmed cause with enough readings becomes a class the 'Random Forest + reviews' model learns, a false
    alarm's readings are added to the Isolation Forest's normal readings. demo = made by seed_maintenance_reviews."""
    CONFIRMED, FALSE_ALARM = "confirmed", "false_alarm"
    VERDICTS = [(CONFIRMED, "Confirmed fault"), (FALSE_ALARM, "False alarm")]

    run_id = models.CharField(max_length=12)
    first_reading_id = models.IntegerField()
    last_reading_id = models.IntegerField()
    alarm_id = models.CharField(max_length=40, unique=True)
    verdict = models.CharField(max_length=12, choices=VERDICTS)
    cause = models.CharField(max_length=80, blank=True)
    note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    reviewed_at = models.DateTimeField(auto_now=True)
    demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-reviewed_at", "-pk"]

    def __str__(self):
        return f"{self.alarm_id}: {self.verdict}" + (f" ({self.cause})" if self.cause else "")


class CatalogConnection(models.Model):
    """21-Dec: the Data Catalog page's OpenMetadata address and read-only bot token, saved by an admin on the page
    (portal/catalog_connection.py). One row (pk 1). token = the token ENCRYPTED with a key made from SECRET_KEY (never
    the plain token); token_hint = its last 4 characters for the page. No row = the page uses OM_URL / OM_API_TOKEN
    of .env."""
    url = models.CharField(max_length=500)
    token = models.TextField()
    token_hint = models.CharField(max_length=8, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Data catalog at {self.url}"


class CatalogChat(models.Model):
    """21-Dec: one saved chat of the Data Catalog's Chat tab (catalog_api.py /api/catalog/chats...) - the person's own,
    listed under "Chats" there (New chat / open / delete). Kept apart from the Assistant's chats (Conversation), so the
    Assistant and History lists are unchanged. messages = [{role, kind, text}] (greeting / question / answer, at most
    MOST_MESSAGES), suggestions = the AI's last chips (restored with the chat)."""
    MOST_MESSAGES = 60

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    title = models.CharField(max_length=200)
    messages = models.JSONField(default=list, blank=True)
    suggestions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return f"{self.user_id}: {self.title}"


class PageChat(models.Model):
    """23-Dec: one saved chat of the page assistant (the robot panel's History, page_chats_api.py) - the person's own.
    key = the panel's own name for it (one row per user and key). page = page_help.PAGES; page_title = the page's name
    for "other" pages. messages = [{role, kind, text, mode?, link?, trace_link?, lineage?}] - only what the panel shows,
    never a data answer's rows. assistant_chat = the Assistant chat its data questions went to (Conversation id)."""
    KEPT = 100          # chats per user, the newest
    MOST_MESSAGES = 60

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=40)
    page = models.CharField(max_length=20)
    page_title = models.CharField(max_length=120, blank=True)
    title = models.CharField(max_length=200)                    # the first question
    messages = models.JSONField(default=list, blank=True)
    suggestions = models.JSONField(default=list, blank=True)
    assistant_chat = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="page_chat_user_key")]

    def __str__(self):
        return f"{self.user_id}: {self.title}"


class TableNote(models.Model):
    """24-Dec: the note of one ss_gold table the Assistant had no note for (Administration > Documents > New tables,
    new_tables.py). One row per table. The AI (or the admin) writes a draft; ONLY an approved note counts: it is
    loaded into the Assistant's notes (Qdrant, kind 'table'), read as a part of the data dictionary and added again
    by `manage.py ingest_docs`. A draft, a rejected or a removed note counts nowhere. Never written into docs/*.md.
    in_notes = its piece is in the Assistant's notes now (False after an approval Qdrant could not take - "Load now"
    tries again; True on a removed note = it still has to be taken out).
    hidden = the admin took the table out of the "no note" list (Hide). Only that list reads it: the status, the note
    and what the Assistant knows stay as they are. A table nobody looked at is hidden as a row with status NONE."""
    DRAFT, APPROVED, REJECTED, REMOVED = "draft", "approved", "rejected", "removed"
    NONE = ""   # no draft, no decision: the row only remembers that the table is (or was) hidden
    STATUSES = [(DRAFT, "Draft"), (APPROVED, "Approved"), (REJECTED, "Rejected"), (REMOVED, "Removed"),
                (NONE, "Not looked at")]
    MAX_NOTE_CHARS = 8000

    table_name = models.CharField(max_length=64, unique=True)     # exactly as in ss_gold's information_schema
    note = models.TextField(blank=True)                           # "## table - what one row is" + the column lines
    status = models.CharField(max_length=10, choices=STATUSES, default=DRAFT, blank=True)
    in_notes = models.BooleanField(default=False)
    hidden = models.BooleanField(default=False)                   # not shown in the admin's "no note" list
    hidden_by_name = models.CharField(max_length=150, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)
    written_by_ai = models.BooleanField(default=False)            # the draft came from the AI (else typed / the blank form)
    drafted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    drafted_by_name = models.CharField(max_length=150, blank=True)   # a copy, so the row stays readable
    drafted_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")              # who approved / rejected / removed it
    decided_by_name = models.CharField(max_length=150, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["table_name"]

    def __str__(self):
        return f"{self.table_name} ({self.status})"
