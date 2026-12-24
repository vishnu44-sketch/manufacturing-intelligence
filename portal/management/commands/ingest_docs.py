"""python manage.py ingest_docs

Reads docs/*.md, cuts them into chunks (one per '## ' heading, LangChain's MarkdownHeaderTextSplitter) and
brings the vector store in line with them: the Qdrant server at QDRANT_URL (collection store.COLLECTION).
Run it again after every docs change.

Only what changed is done (lc.vectorstore.sync): every stored chunk keeps a fingerprint of its text, details
and embedding model; a run embeds and writes only the new and the changed chunks, deletes the ones that are
gone and leaves the rest alone. Nothing changed = nothing embedded (the model is not even loaded). No
collection yet, or another embedding model = everything is built. The first run after this was added does
every chunk once (the older points have no fingerprint).

    python manage.py ingest_docs --full     embed everything, drop the collection and write it again

Light on memory and CPU: EMBED_BATCH chunks per model run (default 8) on EMBED_THREADS threads (default 2),
with a progress line per batch and the peak memory at the end (Linux / Docker). Every needed vector is made
before anything is written, deleted or dropped, so a run that fails while embedding keeps the old collection.
"""
import time
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from portal.lc import embeddings
from portal.lc.docs import load_docs
from portal.lc.vectorstore import WrongCollection, rebuild, sync
from portal.rag import store
from portal.rag.store import VectorStoreUnavailable, describe


def failure_text(exc, done, total):
    """A clear message for a run that broke: what broke, and whether the old collection is still there."""
    what = ("out of memory" if isinstance(exc, MemoryError) else f"{type(exc).__name__}: {exc}").strip()
    if total is None:  # it broke before the work was known: nothing was embedded or written yet
        return f"Reading the collection from the vector DB failed ({what}). Nothing was changed."
    if done < total:
        return (f"Embedding failed after {done} / {total} chunks ({what}). The old collection was kept. "
                "Try a smaller EMBED_BATCH or run it at a quiet time.")
    return f"Writing the collection to the vector DB failed ({what}). Run ingest_docs again."


def changes_text(counts):
    """sync()'s counts in plain words: '2 new, 1 changed, 0 removed, 198 unchanged' (+ why all was rebuilt)."""
    text = (f"{counts['new']} new, {counts['changed']} changed, {counts['removed']} removed, "
            f"{counts['unchanged']} unchanged")
    return f"{text} (everything is built: {counts['full']})" if counts["full"] else text


def approved_table_chunks():
    """The chunks of the approved table notes (new_tables.py), [] when there are none. The app's database cannot be
    read: CommandError - a rebuild without them would silently take approved tables away from the Assistant."""
    from portal import new_tables  # imported here: it needs the app's database

    try:
        return new_tables.approved_chunks()
    except Exception as exc:
        raise CommandError("The approved table notes could not be read from the app's database "
                           f"({type(exc).__name__}: {exc}). Nothing was changed - run `python manage.py migrate` "
                           "if the app was just updated, then ingest_docs again.") from exc


def mark_table_notes_loaded(stderr):
    """After the rebuild: every approved table note is in the collection now, and no removed one."""
    from portal import new_tables

    try:
        new_tables.after_rebuild()
        new_tables.clear_cache()
    except Exception as exc:  # the collection is built; only the "loaded" marks could not be saved
        stderr.write(f"The approved table notes could not be marked as loaded: {exc}")


class Command(BaseCommand):
    help = ("Update the vector store (Qdrant server, QDRANT_URL in .env) from docs/*.md: only the new and the "
            "changed chunks are embedded")

    def add_arguments(self, parser):
        parser.add_argument("--full", action="store_true",
                            help="embed every chunk, drop the collection and write it again")

    def handle(self, *args, **options):
        started = time.perf_counter()
        docs_dir = settings.BASE_DIR / "docs"

        chunks = load_docs(docs_dir)
        if not chunks:
            raise CommandError(f"No '## ' sections found in {docs_dir}\\*.md")
        # 24-Dec: plus the table notes an admin approved (Administration > Documents > New tables) - they live in
        # the app's database, not in docs/, and must survive this rebuild. Drafts / rejected / removed: never.
        chunks += approved_table_chunks()

        self.stdout.write(f"Chunks per file (from {docs_dir}):")
        for source, count in sorted(Counter(c["source"] for c in chunks).items()):
            self.stdout.write(f"  {source}: {count}")

        self.stdout.write(f"Vector DB: {describe()}")
        self.stdout.write(f"Embedding: {embeddings.describe_settings()}")
        self.stdout.flush()
        done = [0]
        to_embed = [len(chunks) if options["full"] else None]  # None until sync() knows what changed

        def progress(count, total):
            done[0] = count
            self.stdout.write(f"  embedded {count} / {total}")
            self.stdout.flush()  # seen at once in `docker compose exec` / logs

        def plan(counts):
            to_embed[0] = counts  # sync() may still raise its 'embed' (a collection of another vector size)
            self.stdout.write(f"To do: {changes_text(counts)}")
            self.stdout.flush()

        try:
            if options["full"]:
                counts = {"total": rebuild(chunks, progress=progress)}  # first run downloads the model once
            else:
                counts = sync(chunks, progress=progress, plan=plan)
        except (VectorStoreUnavailable, WrongCollection) as exc:  # e.g. the Qdrant server is not running
            raise CommandError(str(exc)) from None
        except Exception as exc:  # e.g. MemoryError while embedding: a clear message, never a silent stop
            total = to_embed[0]["embed"] if isinstance(to_embed[0], dict) else to_embed[0]
            raise CommandError(failure_text(exc, done[0], total)) from exc
        seconds = time.perf_counter() - started
        mark_table_notes_loaded(self.stderr)
        where = f"{describe()} (collection {store.COLLECTION}) in {seconds:.1f} s"
        if options["full"]:
            self.stdout.write(self.style.SUCCESS(f"Stored {counts['total']} chunks in {where}"))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Done: {changes_text(counts)} - {counts['total']} chunks in {where}"))
        peak = embeddings.peak_memory_mb()
        if peak is not None:
            self.stdout.write(f"Peak memory: {peak} MB")
