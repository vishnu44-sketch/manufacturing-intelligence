"""python manage.py ingest_docs

Reads docs/*.md, cuts them into chunks (one per '## ' heading, LangChain's MarkdownHeaderTextSplitter),
turns every chunk into a vector (LangChain's FastEmbedEmbeddings) and rebuilds the vector store: the
Qdrant server at QDRANT_URL (collection store.COLLECTION). Run it again after every docs change.

Light on memory and CPU: EMBED_BATCH chunks per model run (default 8) on EMBED_THREADS threads (default 2),
with a progress line per batch and the peak memory at the end (Linux / Docker). Every vector is made
before the old collection is dropped, so a run that fails while embedding keeps the old collection.
"""
import time
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from portal.lc import embeddings
from portal.lc.docs import load_docs
from portal.lc.vectorstore import WrongCollection, rebuild
from portal.rag import store
from portal.rag.store import VectorStoreUnavailable, describe


def failure_text(exc, done, total):
    """A clear message for a run that broke: what broke, and whether the old collection is still there."""
    what = ("out of memory" if isinstance(exc, MemoryError) else f"{type(exc).__name__}: {exc}").strip()
    if done < total:
        return (f"Embedding failed after {done} / {total} chunks ({what}). The old collection was kept. "
                "Try a smaller EMBED_BATCH or run it at a quiet time.")
    return f"Writing the collection to the vector DB failed ({what}). Run ingest_docs again."


class Command(BaseCommand):
    help = "Rebuild the vector store (Qdrant server, QDRANT_URL in .env) from docs/*.md"

    def handle(self, *args, **options):
        started = time.perf_counter()
        docs_dir = settings.BASE_DIR / "docs"

        chunks = load_docs(docs_dir)
        if not chunks:
            raise CommandError(f"No '## ' sections found in {docs_dir}\\*.md")

        self.stdout.write(f"Chunks per file (from {docs_dir}):")
        for source, count in sorted(Counter(c["source"] for c in chunks).items()):
            self.stdout.write(f"  {source}: {count}")

        self.stdout.write(f"Vector DB: {describe()}")
        self.stdout.write(f"Embedding: {embeddings.describe_settings()}")
        self.stdout.flush()
        done = [0]

        def progress(count, total):
            done[0] = count
            self.stdout.write(f"  embedded {count} / {total}")
            self.stdout.flush()  # seen at once in `docker compose exec` / logs

        try:
            stored = rebuild(chunks, progress=progress)  # first run downloads the model once
        except (VectorStoreUnavailable, WrongCollection) as exc:  # e.g. the Qdrant server is not running
            raise CommandError(str(exc)) from None
        except Exception as exc:  # e.g. MemoryError while embedding: a clear message, never a silent stop
            raise CommandError(failure_text(exc, done[0], len(chunks))) from exc
        seconds = time.perf_counter() - started
        self.stdout.write(self.style.SUCCESS(
            f"Stored {stored} chunks in {describe()} (collection {store.COLLECTION}) in {seconds:.1f} s"))
        peak = embeddings.peak_memory_mb()
        if peak is not None:
            self.stdout.write(f"Peak memory: {peak} MB")
