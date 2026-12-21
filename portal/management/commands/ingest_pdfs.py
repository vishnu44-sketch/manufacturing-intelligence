"""python manage.py ingest_pdfs

Reads pdfs/*.pdf page by page, cuts the pages into chunks, turns every chunk into a vector and
rebuilds the PDFs' own Qdrant collection (QDRANT_PDF_COLLECTION, default mi_pdfs). The SQL notes'
collection (mi_docs) is not touched. Run it again after adding or changing a PDF.

Light on memory and CPU, like ingest_docs: EMBED_BATCH chunks per model run on EMBED_THREADS threads,
a progress line per batch and the peak memory at the end (Linux / Docker). A run that fails while
embedding keeps the old collection.
"""
import time

from django.core.management.base import BaseCommand, CommandError

from portal.lc import embeddings, pdfs
from portal.lc.vectorstore import WrongCollection
from portal.rag.store import VectorStoreUnavailable, describe


def failure_text(exc, done, total):
    """A clear message for a run that broke: what broke, and whether the old collection is still there."""
    what = ("out of memory" if isinstance(exc, MemoryError) else f"{type(exc).__name__}: {exc}").strip()
    if total is None or done < total:
        return (f"Stopped after {done} embedded chunks ({what}). The old collection was kept. "
                "Try a smaller EMBED_BATCH or run it at a quiet time.")
    return f"Writing the collection to the vector DB failed ({what}). Run ingest_pdfs again."


class Command(BaseCommand):
    help = "Rebuild the PDF store (Qdrant collection mi_pdfs) from pdfs/*.pdf"

    def handle(self, *args, **options):
        started = time.perf_counter()
        self.stdout.write(f"PDFs from {pdfs.PDF_DIR}, vector DB: {describe()}")
        self.stdout.write(f"Embedding: {embeddings.describe_settings()}")
        self.stdout.flush()
        state = {"done": 0, "total": None}

        def progress(count, total):
            state.update(done=count, total=total)
            self.stdout.write(f"  embedded {count} / {total}")
            self.stdout.flush()  # seen at once in `docker compose exec` / logs

        try:
            counts = pdfs.rebuild(progress=progress)  # first run downloads the model once
        except (pdfs.NoPdfs, WrongCollection, VectorStoreUnavailable) as exc:
            raise CommandError(str(exc)) from None
        except Exception as exc:  # e.g. MemoryError while embedding: a clear message, never a silent stop
            raise CommandError(failure_text(exc, state["done"], state["total"])) from exc
        seconds = time.perf_counter() - started
        self.stdout.write(self.style.SUCCESS(
            f"Stored {counts['chunks']} chunks from {counts['pdfs']} PDFs ({counts['pages']} pages) in "
            f"{describe()} (collection {pdfs.COLLECTION}) in {seconds:.1f} s"))
        peak = embeddings.peak_memory_mb()
        if peak is not None:
            self.stdout.write(f"Peak memory: {peak} MB")
