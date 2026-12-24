"""ingest_docs / ingest_pdfs light on memory and CPU (21-Dec: the office run was killed while embedding):
small batches (EMBED_BATCH), few model threads (EMBED_THREADS), no extra worker processes, a progress line
per batch, the peak memory at the end, and the old collection kept when embedding fails part way.
No real model is loaded: fake embeddings and an in-memory Qdrant (like test_store_qdrant.py).
Run with:  python -m pytest -q portal/tests/test_ingest_light.py"""
import types

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from langchain_core.embeddings import Embeddings

from portal.lc import embeddings, pdfs, vectorstore
from portal.management.commands import ingest_docs, ingest_pdfs
from portal.rag import store

CHUNKS = [  # five notes, so batches of 2 give 2 + 2 + 1
    {"id": f"business_rules-00{n}", "source": "business_rules.md", "kind": "rule",
     "heading": f"Rule {n}", "text": f"Rule {n} text", "embed_text": f"rule {n}"} for n in range(1, 6)]


def vector_of(text):
    """A small, different vector per text (the last digit of the text decides it)."""
    n = int(text[-1]) if text[-1].isdigit() else 0
    return [1.0, float(n), 0.5, 0.0]


class CountingEmbeddings(Embeddings):
    """Fake model: records every embed_documents call; fail_on = the call number that raises MemoryError."""

    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def embed_documents(self, texts):
        self.calls.append(list(texts))
        if self.fail_on is not None and len(self.calls) == self.fail_on:
            raise MemoryError()
        return [vector_of(text) for text in texts]

    def embed_query(self, text):
        return vector_of(text)


@pytest.fixture
def qdrant_dir(tmp_path):
    vectorstore.clear()
    pdfs.clear()
    yield tmp_path / "qdrant"
    vectorstore.clear()
    pdfs.clear()
    store.close_clients()


@pytest.fixture(autouse=True)
def no_approved_table_notes(monkeypatch):
    """24-Dec: ingest_docs also adds the approved table notes of the app's database (new_tables.py) - none in these
    tests, which use no database (test_new_tables.py tests that part)."""
    monkeypatch.setattr(ingest_docs, "approved_table_chunks", lambda: [])
    monkeypatch.setattr(ingest_docs, "mark_table_notes_loaded", lambda stderr: None)


@pytest.fixture
def no_embed_env(monkeypatch):
    monkeypatch.delenv("EMBED_BATCH", raising=False)
    monkeypatch.delenv("EMBED_THREADS", raising=False)


# ---------- settings ----------

def test_batch_and_threads_have_small_defaults(no_embed_env):
    assert embeddings.embed_batch() == 8
    assert embeddings.embed_threads() == 2
    assert embeddings.describe_settings() == f"{embeddings.model_name()}, 8 texts per batch, 2 threads"


def test_batch_and_threads_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("EMBED_BATCH", "8")
    monkeypatch.setenv("EMBED_THREADS", "4")
    assert (embeddings.embed_batch(), embeddings.embed_threads()) == (8, 4)


@pytest.mark.parametrize("value", ["", "abc", "0", "-3", "2.5"])
def test_a_wrong_setting_falls_back_to_the_default(monkeypatch, value):
    monkeypatch.setenv("EMBED_BATCH", value)
    monkeypatch.setenv("EMBED_THREADS", value)
    assert (embeddings.embed_batch(), embeddings.embed_threads()) == (8, 2)


def test_the_model_gets_the_light_settings_and_no_worker_processes(monkeypatch):
    """FastEmbedEmbeddings is made with batch_size, threads and parallel=None (this process only)."""
    import langchain_community.embeddings as lc_embeddings

    made = {}

    class FakeFastEmbed:
        def __init__(self, **kwargs):
            made.update(kwargs)

    monkeypatch.setattr(lc_embeddings, "FastEmbedEmbeddings", FakeFastEmbed)
    monkeypatch.setenv("EMBED_BATCH", "12")
    monkeypatch.setenv("EMBED_THREADS", "3")
    embeddings.get_embeddings.cache_clear()
    try:
        embeddings.get_embeddings()
    finally:
        embeddings.get_embeddings.cache_clear()  # the next caller makes the real one again
    assert made["batch_size"] == 12 and made["threads"] == 3 and made["parallel"] is None
    assert made["doc_embed_type"] == "passage" and made["model_name"] == embeddings.model_name()


# ---------- batches and progress ----------

def test_embed_in_batches_calls_the_model_per_batch_in_order(monkeypatch):
    monkeypatch.setenv("EMBED_BATCH", "2")
    model, seen = CountingEmbeddings(), []
    texts = [c["embed_text"] for c in CHUNKS]
    vectors = embeddings.embed_in_batches(model, texts, lambda done, total: seen.append((done, total)))
    assert [len(call) for call in model.calls] == [2, 2, 1]
    assert [text for call in model.calls for text in call] == texts
    assert vectors == [vector_of(text) for text in texts]
    assert seen == [(2, 5), (4, 5), (5, 5)]


def test_embed_in_batches_of_nothing_calls_nothing():
    model = CountingEmbeddings()
    assert embeddings.embed_in_batches(model, []) == [] and model.calls == []


def test_rebuild_embeds_per_batch_and_keeps_ids_and_vectors(monkeypatch, qdrant_dir):
    import numpy

    monkeypatch.setenv("EMBED_BATCH", "2")
    model = CountingEmbeddings()
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: model)
    seen = []
    assert vectorstore.rebuild(CHUNKS, path=qdrant_dir, progress=lambda d, t: seen.append(d)) == 5
    assert [len(call) for call in model.calls] == [2, 2, 1] and seen == [2, 4, 5]
    points, _ = store._client(qdrant_dir).scroll(store.COLLECTION, limit=10, with_vectors=True)
    by_id = {p.payload["id"]: p for p in points}
    for chunk in CHUNKS:  # each chunk keeps its own point id and its own vector
        point = by_id[chunk["id"]]
        expected = numpy.array(vector_of(chunk["embed_text"]))
        assert str(point.id) == store.point_id(chunk["id"])
        assert point.vector == pytest.approx(list(expected / numpy.linalg.norm(expected)))


def test_a_failure_while_embedding_keeps_the_old_collection(monkeypatch, qdrant_dir):
    monkeypatch.setenv("EMBED_BATCH", "2")
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: CountingEmbeddings())
    vectorstore.rebuild(CHUNKS[:3], path=qdrant_dir)                       # the old collection: 3 notes
    failing = CountingEmbeddings(fail_on=2)                                # the 2nd batch runs out of memory
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: failing)
    with pytest.raises(MemoryError):
        vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    assert [p["id"] for p in store.all_pieces(path=qdrant_dir)] == [c["id"] for c in CHUNKS[:3]]


def test_the_pdf_rebuild_embeds_per_batch_and_keeps_the_old_collection_on_failure(monkeypatch, qdrant_dir):
    monkeypatch.setenv("EMBED_BATCH", "4")
    model = CountingEmbeddings()
    monkeypatch.setattr(pdfs, "get_embeddings", lambda: model)
    counts = pdfs.rebuild(path=qdrant_dir)
    assert counts["chunks"] > 4 and all(len(call) <= 4 for call in model.calls)
    assert sum(len(call) for call in model.calls) == counts["chunks"]       # every chunk embedded once
    failing = CountingEmbeddings(fail_on=2)
    monkeypatch.setattr(pdfs, "get_embeddings", lambda: failing)
    with pytest.raises(MemoryError):
        pdfs.rebuild(path=qdrant_dir)
    assert store._client(qdrant_dir).count(pdfs.COLLECTION, exact=True).count == counts["chunks"]


# ---------- the commands (--full = the rebuild; the default, only what changed: test_ingest_incremental.py) ----------

def fake_rebuild(fail=None, stored=33):
    """A rebuild that reports two batches (16, then all 33) and then returns or raises `fail`."""
    def rebuild(*args, progress=None, **kwargs):
        progress(16, 33)
        if isinstance(fail, MemoryError):
            raise fail
        progress(33, 33)
        if fail:
            raise fail
        return stored
    return rebuild


def test_ingest_docs_prints_settings_progress_and_peak_memory(monkeypatch, capsys, no_embed_env):
    monkeypatch.setattr(ingest_docs, "rebuild", fake_rebuild())
    monkeypatch.setattr(embeddings, "peak_memory_mb", lambda: 512)
    call_command("ingest_docs", "--full")
    out = capsys.readouterr().out
    assert f"Embedding: {embeddings.model_name()}, 8 texts per batch, 2 threads" in out
    assert "  embedded 16 / 33\n" in out and "  embedded 33 / 33\n" in out
    assert out.index("embedded 33 / 33") < out.index("Stored 33 chunks") < out.index("Peak memory: 512 MB")


def test_ingest_docs_prints_no_peak_memory_where_it_is_unknown(monkeypatch, capsys):
    monkeypatch.setattr(ingest_docs, "rebuild", fake_rebuild())
    monkeypatch.setattr(embeddings, "peak_memory_mb", lambda: None)
    call_command("ingest_docs", "--full")
    assert "Peak memory" not in capsys.readouterr().out


def test_ingest_docs_out_of_memory_while_embedding_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(ingest_docs, "rebuild", fake_rebuild(fail=MemoryError()))
    with pytest.raises(CommandError) as raised:
        call_command("ingest_docs", "--full")
    text = str(raised.value)
    assert text.startswith("Embedding failed after 16 / ") and "(out of memory)" in text
    assert "The old collection was kept" in text and "EMBED_BATCH" in text


def test_ingest_docs_failure_after_embedding_says_writing_failed(monkeypatch):
    monkeypatch.setattr(ingest_docs, "rebuild", fake_rebuild(fail=RuntimeError("disk full"), stored=None))
    monkeypatch.setattr(ingest_docs, "load_docs", lambda folder: CHUNKS * 7)  # 35 chunks, 33 reported
    with pytest.raises(CommandError, match="Embedding failed after 33 / 35"):
        call_command("ingest_docs", "--full")
    monkeypatch.setattr(ingest_docs, "load_docs", lambda folder: (CHUNKS * 7)[:33])
    with pytest.raises(CommandError, match=r"Writing the collection to the vector DB failed \(RuntimeError: disk full\)"):
        call_command("ingest_docs", "--full")


def test_ingest_pdfs_prints_progress_and_turns_memory_errors_into_a_clear_error(monkeypatch, capsys):
    def rebuild(progress=None, **kwargs):
        progress(16, 40)
        progress(40, 40)
        return {"pdfs": 4, "pages": 8, "chunks": 40}
    monkeypatch.setattr(pdfs, "rebuild", rebuild)
    monkeypatch.setattr(embeddings, "peak_memory_mb", lambda: 300)
    call_command("ingest_pdfs")
    out = capsys.readouterr().out
    assert "Embedding: " in out and "  embedded 16 / 40\n" in out and "Peak memory: 300 MB" in out

    def fail(progress=None, **kwargs):
        progress(16, 40)
        raise MemoryError()
    monkeypatch.setattr(pdfs, "rebuild", fail)
    with pytest.raises(CommandError, match=r"Stopped after 16 embedded chunks \(out of memory\)\. The old"):
        call_command("ingest_pdfs")


# ---------- peak memory ----------

def test_peak_memory_reads_ru_maxrss_on_linux(monkeypatch):
    import sys
    fake = types.SimpleNamespace(RUSAGE_SELF=0, getrusage=lambda who: types.SimpleNamespace(ru_maxrss=204800))
    monkeypatch.setitem(sys.modules, "resource", fake)
    monkeypatch.setattr(sys, "platform", "linux")
    assert embeddings.peak_memory_mb() == 200   # Linux counts KB


def test_peak_memory_is_none_without_the_resource_module(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "resource", None)  # importing it then fails, as on Windows
    assert embeddings.peak_memory_mb() is None


def test_deploy_notes_name_the_settings_and_the_one_off_container():
    from django.conf import settings
    deploy = (settings.BASE_DIR / "DEPLOY.md").read_text(encoding="utf-8")
    assert "`EMBED_BATCH` (default 8)" in deploy and "`EMBED_THREADS` (default 2)" in deploy
    assert "docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_docs" in deploy
    assert "docker compose run --rm --no-deps --entrypoint python mi-web manage.py ingest_pdfs" in deploy
