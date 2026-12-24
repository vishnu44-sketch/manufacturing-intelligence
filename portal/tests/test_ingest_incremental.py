"""ingest_docs does only what changed (24-Dec): every point keeps a fingerprint of its chunk; a run embeds and
writes only the new and the changed chunks, deletes the ones that are gone and leaves the rest alone.
`--full` is the old rebuild. No real model is loaded: fake embeddings and an in-memory Qdrant (like
test_ingest_light.py).
Run with:  python -m pytest -q portal/tests/test_ingest_incremental.py"""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from langchain_core.embeddings import Embeddings

from portal.lc import embeddings, pdfs, vectorstore
from portal.management.commands import ingest_docs
from portal.rag import store


def chunk(n, text=None):
    return {"id": f"business_rules-00{n}", "source": "business_rules.md", "kind": "rule",
            "heading": f"Rule {n}", "text": text or f"Rule {n} text", "embed_text": text or f"rule {n}"}


CHUNKS = [chunk(n) for n in range(1, 6)]


class CountingEmbeddings(Embeddings):
    """Fake model: records every embedded text; fail_on = the call number that raises MemoryError;
    size = the length of its vectors."""

    def __init__(self, fail_on=None, size=4):
        self.calls, self.fail_on, self.size = [], fail_on, size

    @property
    def texts(self):
        return [text for call in self.calls for text in call]

    def embed_documents(self, texts):
        self.calls.append(list(texts))
        if self.fail_on is not None and len(self.calls) == self.fail_on:
            raise MemoryError()
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        return ([1.0, float(sum(map(ord, text)) % 97), 0.5, 0.0] + [0.25] * self.size)[:self.size]


def use_model(monkeypatch, model=None):
    model = model or CountingEmbeddings()
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: model)
    return model


def no_model(monkeypatch):
    monkeypatch.setattr(vectorstore, "get_embeddings", lambda: pytest.fail("the model may not be loaded"))


def points(path):
    """{chunk id: point} of the test collection, with vectors."""
    found, _ = store._client(path).scroll(store.COLLECTION, limit=100, with_vectors=True)
    return {p.payload["id"]: p for p in found}


@pytest.fixture
def qdrant_dir(tmp_path):
    vectorstore.clear()
    pdfs.clear()
    yield tmp_path / "qdrant"
    vectorstore.clear()
    pdfs.clear()
    store.close_clients()


@pytest.fixture
def command(monkeypatch, qdrant_dir):
    """The command on the in-memory store, with CHUNKS as docs/ and no approved table notes (no database)."""
    wanted = list(CHUNKS)
    sync, rebuild = vectorstore.sync, vectorstore.rebuild
    monkeypatch.setattr(ingest_docs, "sync", lambda chunks, **kwargs: sync(chunks, path=qdrant_dir, **kwargs))
    monkeypatch.setattr(ingest_docs, "rebuild", lambda chunks, **kwargs: rebuild(chunks, path=qdrant_dir, **kwargs))
    monkeypatch.setattr(ingest_docs, "load_docs", lambda folder: list(wanted))
    monkeypatch.setattr(ingest_docs, "approved_table_chunks", lambda: [])
    monkeypatch.setattr(ingest_docs, "mark_table_notes_loaded", lambda stderr: None)
    return wanted


# ---------- the fingerprint ----------

def test_the_fingerprint_follows_everything_that_is_stored_and_the_model(monkeypatch):
    first = vectorstore.fingerprint(CHUNKS[0])
    assert first == vectorstore.fingerprint(dict(CHUNKS[0])) and len(first) == 64
    for key in ("id", "text", "embed_text", "source", "heading", "kind"):
        assert vectorstore.fingerprint(dict(CHUNKS[0], **{key: "other"})) != first, key
    monkeypatch.setenv("EMBED_MODEL", "another/model")
    assert vectorstore.fingerprint(CHUNKS[0]) != first


def test_every_written_point_keeps_its_fingerprint_outside_the_metadata(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    for item in CHUNKS:
        payload = points(qdrant_dir)[item["id"]].payload
        assert payload["fingerprint"] == vectorstore.fingerprint(item)
        assert "fingerprint" not in payload["metadata"]
    found = vectorstore.search("rule 1", top_k=5, path=qdrant_dir)   # a search gives what it gave before
    assert len(found) == 5 and set(found[0]) == {"text", "source", "heading", "kind", "score"}
    assert set(store.all_pieces(path=qdrant_dir)[0]) == {"id", "text", "source", "heading", "kind"}


def test_add_chunks_writes_the_fingerprint_so_the_next_run_leaves_the_note_alone(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS[:2], path=qdrant_dir)
    note = dict(chunk(9), id="approved_table-fact_x", source="approved tables")
    vectorstore.add_chunks([note], path=qdrant_dir)
    assert points(qdrant_dir)[note["id"]].payload["fingerprint"] == vectorstore.fingerprint(note)
    no_model(monkeypatch)
    counts = vectorstore.sync(CHUNKS[:2] + [note], path=qdrant_dir)
    assert (counts["new"], counts["changed"], counts["removed"], counts["unchanged"]) == (0, 0, 0, 3)


# ---------- sync ----------

def test_no_collection_yet_is_a_full_build(monkeypatch, qdrant_dir):
    model, seen, plans = use_model(monkeypatch), [], []
    counts = vectorstore.sync(CHUNKS, path=qdrant_dir, progress=lambda d, t: seen.append((d, t)),
                              plan=lambda c: plans.append(dict(c)))
    assert counts == {"new": 5, "changed": 0, "removed": 0, "unchanged": 0, "embed": 5,
                      "full": "there was no collection yet", "total": 5}
    assert len(model.texts) == 5 and seen[-1] == (5, 5) and plans[0]["embed"] == 5
    assert sorted(points(qdrant_dir)) == [c["id"] for c in CHUNKS]


def test_a_run_with_nothing_changed_embeds_and_writes_nothing(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    before = points(qdrant_dir)
    no_model(monkeypatch)
    client = store._client(qdrant_dir)
    monkeypatch.setattr(client, "upsert", lambda *a, **k: pytest.fail("nothing may be written"))
    monkeypatch.setattr(client, "delete", lambda *a, **k: pytest.fail("nothing may be deleted"))
    monkeypatch.setattr(client, "delete_collection", lambda *a, **k: pytest.fail("the collection stays"))
    counts = vectorstore.sync(CHUNKS, path=qdrant_dir)
    assert counts == {"new": 0, "changed": 0, "removed": 0, "unchanged": 5, "embed": 0, "full": "", "total": 5}
    assert points(qdrant_dir) == before


def test_a_changed_text_embeds_only_that_chunk(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    before = points(qdrant_dir)
    model, seen = use_model(monkeypatch), []
    changed = chunk(3, "Rule 3 has another text now")
    counts = vectorstore.sync(CHUNKS[:2] + [changed] + CHUNKS[3:], path=qdrant_dir,
                              progress=lambda d, t: seen.append((d, t)))
    assert counts == {"new": 0, "changed": 1, "removed": 0, "unchanged": 4, "embed": 1, "full": "", "total": 5}
    assert model.texts == ["Rule 3 has another text now"] and seen == [(1, 1)]
    after = points(qdrant_dir)
    assert after[changed["id"]].payload["text"] == "Rule 3 has another text now"
    assert after[changed["id"]].payload["fingerprint"] == vectorstore.fingerprint(changed)
    assert after[changed["id"]].vector != before[changed["id"]].vector
    assert all(after[c["id"]] == before[c["id"]] for c in CHUNKS if c["id"] != changed["id"])


def test_a_changed_heading_alone_is_a_change_too(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    counts = vectorstore.sync([dict(CHUNKS[0], heading="Rule one")] + CHUNKS[1:], path=qdrant_dir)
    assert (counts["changed"], counts["unchanged"]) == (1, 4)
    assert points(qdrant_dir)[CHUNKS[0]["id"]].payload["metadata"]["heading"] == "Rule one"


def test_new_chunks_are_added_and_removed_ones_deleted(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS[:4], path=qdrant_dir)                      # rules 1-4
    model = use_model(monkeypatch)
    counts = vectorstore.sync(CHUNKS[1:], path=qdrant_dir)                # rules 2-5: 1 is gone, 5 is new
    assert counts == {"new": 1, "changed": 0, "removed": 1, "unchanged": 3, "embed": 1, "full": "", "total": 4}
    assert model.texts == ["rule 5"]
    assert sorted(points(qdrant_dir)) == [c["id"] for c in CHUNKS[1:]]


def test_a_removed_chunk_alone_needs_no_model(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    no_model(monkeypatch)
    counts = vectorstore.sync(CHUNKS[:4], path=qdrant_dir)
    assert (counts["removed"], counts["unchanged"], counts["total"]) == (1, 4, 4)
    assert sorted(points(qdrant_dir)) == [c["id"] for c in CHUNKS[:4]]


def test_points_of_before_without_a_fingerprint_are_done_again_once(monkeypatch, qdrant_dir):
    from qdrant_client import models

    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    store._client(qdrant_dir).delete_payload(                              # as the code before 24-Dec wrote them
        store.COLLECTION, keys=["fingerprint"],
        points=models.PointIdsList(points=[store.point_id(c["id"]) for c in CHUNKS]))
    assert "fingerprint" not in points(qdrant_dir)[CHUNKS[0]["id"]].payload
    model = use_model(monkeypatch)
    counts = vectorstore.sync(CHUNKS, path=qdrant_dir)
    assert (counts["new"], counts["changed"], counts["unchanged"], counts["full"]) == (0, 5, 0, "")
    assert len(model.texts) == 5
    assert all(p.payload["fingerprint"] for p in points(qdrant_dir).values())
    no_model(monkeypatch)                                                  # the run after that: nothing to do
    assert vectorstore.sync(CHUNKS, path=qdrant_dir)["unchanged"] == 5


def test_another_embedding_model_does_every_chunk_again(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)
    monkeypatch.setenv("EMBED_MODEL", "another/model")
    model = use_model(monkeypatch)
    counts = vectorstore.sync(CHUNKS, path=qdrant_dir)
    assert (counts["changed"], counts["unchanged"]) == (5, 0) and len(model.texts) == 5


def test_a_collection_of_another_vector_size_is_built_again(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS, path=qdrant_dir)                           # vectors of 4 numbers
    model, seen = use_model(monkeypatch, CountingEmbeddings(size=6)), []   # the model now gives 6
    changed = chunk(1, "Rule 1 has another text now")
    counts = vectorstore.sync([changed] + CHUNKS[1:], path=qdrant_dir, progress=lambda d, t: seen.append((d, t)))
    assert counts["full"] == "the collection was made for another vector size"
    assert (counts["embed"], counts["total"]) == (5, 5) and seen[-1] == (5, 5)
    assert sorted(model.texts) == sorted(c["embed_text"] for c in [changed] + CHUNKS[1:])
    after = points(qdrant_dir)
    assert all(len(p.vector) == 6 for p in after.values())
    assert after[changed["id"]].payload["text"] == "Rule 1 has another text now"


def test_a_failure_while_embedding_leaves_the_collection_as_it_was(monkeypatch, qdrant_dir):
    monkeypatch.setenv("EMBED_BATCH", "2")
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS[:3], path=qdrant_dir)                       # rules 1-3
    before = points(qdrant_dir)
    use_model(monkeypatch, CountingEmbeddings(fail_on=2))                  # the 2nd batch runs out of memory
    wanted = [chunk(n, f"Rule {n} has another text now") for n in (2, 3, 4, 5)]   # 1 gone, 2-3 changed, 4-5 new
    with pytest.raises(MemoryError):
        vectorstore.sync(wanted, path=qdrant_dir)
    assert points(qdrant_dir) == before


def test_sync_refuses_the_main_projects_collection(monkeypatch, qdrant_dir):
    monkeypatch.setattr(store, "COLLECTION", "nop_docs")
    no_model(monkeypatch)
    with pytest.raises(vectorstore.WrongCollection):
        vectorstore.sync(CHUNKS, path=qdrant_dir)


def test_many_changes_are_written_in_batches(monkeypatch, qdrant_dir):
    use_model(monkeypatch)
    vectorstore.rebuild(CHUNKS[:1], path=qdrant_dir)
    monkeypatch.setattr(store, "QDRANT_BATCH", 2)
    client, sizes = store._client(qdrant_dir), []
    upsert = client.upsert
    monkeypatch.setattr(client, "upsert", lambda name, points, **k: sizes.append(len(points)) or upsert(name, points=points, **k))
    assert vectorstore.sync(CHUNKS, path=qdrant_dir)["total"] == 5
    assert sizes == [2, 2]


# ---------- the command ----------

def test_the_command_builds_first_then_only_does_what_changed(monkeypatch, capsys, command):
    model = use_model(monkeypatch)
    call_command("ingest_docs")                                            # no collection yet: everything
    out = capsys.readouterr().out
    assert "  business_rules.md: 5\n" in out and "  embedded 5 / 5\n" in out
    assert "To do: 5 new, 0 changed, 0 removed, 0 unchanged (everything is built: there was no collection yet)" in out
    assert f"- 5 chunks in {store.describe()} (collection {store.COLLECTION}) in " in out
    assert len(model.texts) == 5

    no_model(monkeypatch)                                                  # again, nothing changed: a fast exit
    call_command("ingest_docs")
    out = capsys.readouterr().out
    assert "Done: 0 new, 0 changed, 0 removed, 5 unchanged - 5 chunks in " in out and "embedded" not in out

    model = use_model(monkeypatch)
    command[:] = [chunk(1, "Rule 1 has another text now")] + CHUNKS[1:4] + [chunk(6)]   # 1 changed, 5 gone, 6 new
    call_command("ingest_docs")
    out = capsys.readouterr().out
    assert "  embedded 2 / 2\n" in out
    assert "Done: 1 new, 1 changed, 1 removed, 3 unchanged - 5 chunks in " in out
    assert sorted(model.texts) == ["Rule 1 has another text now", "rule 6"]


def test_the_command_with_full_embeds_everything_and_writes_the_collection_again(monkeypatch, capsys, command, qdrant_dir):
    use_model(monkeypatch)
    call_command("ingest_docs")
    capsys.readouterr()
    model = use_model(monkeypatch)
    client, dropped = store._client(qdrant_dir), []
    drop = client.delete_collection
    monkeypatch.setattr(client, "delete_collection", lambda name, **k: dropped.append(name) or drop(name, **k))
    call_command("ingest_docs", "--full")
    out = capsys.readouterr().out
    assert len(model.texts) == 5 and dropped == [store.COLLECTION]
    assert "  embedded 5 / 5\n" in out and "Stored 5 chunks in " in out and "unchanged" not in out
    no_model(monkeypatch)                                                  # --full wrote the fingerprints too
    call_command("ingest_docs")
    assert "0 new, 0 changed, 0 removed, 5 unchanged" in capsys.readouterr().out


def test_the_command_says_embedding_failed_and_keeps_the_collection(monkeypatch, command, qdrant_dir):
    monkeypatch.setenv("EMBED_BATCH", "2")
    use_model(monkeypatch)
    call_command("ingest_docs")
    before = points(qdrant_dir)
    use_model(monkeypatch, CountingEmbeddings(fail_on=2))
    command[:] = [chunk(n, f"Rule {n} has another text now") for n in (1, 2, 3)] + CHUNKS[3:4]   # 3 changed, 5 gone
    with pytest.raises(CommandError) as raised:
        call_command("ingest_docs")
    text = str(raised.value)
    assert text.startswith("Embedding failed after 2 / 3 chunks (out of memory).")
    assert "The old collection was kept" in text and "EMBED_BATCH" in text
    assert points(qdrant_dir) == before


def test_the_command_says_writing_failed_when_all_was_embedded(monkeypatch, command, qdrant_dir):
    use_model(monkeypatch)
    call_command("ingest_docs")
    command[:] = CHUNKS[:4]                                                # only a delete is left to do
    monkeypatch.setattr(store._client(qdrant_dir), "delete", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    with pytest.raises(CommandError, match=r"Writing the collection to the vector DB failed \(RuntimeError: disk full\)"):
        call_command("ingest_docs")


def test_the_command_says_reading_failed_when_the_collection_cannot_be_read(monkeypatch, command, qdrant_dir):
    use_model(monkeypatch)
    call_command("ingest_docs")
    no_model(monkeypatch)
    monkeypatch.setattr(store._client(qdrant_dir), "scroll", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bad reply")))
    with pytest.raises(CommandError, match=r"Reading the collection from the vector DB failed \(RuntimeError: bad reply\)\. "
                                           "Nothing was changed"):
        call_command("ingest_docs")


def test_the_command_marks_the_table_notes_only_after_a_good_run(monkeypatch, command):
    marked = []
    monkeypatch.setattr(ingest_docs, "mark_table_notes_loaded", lambda stderr: marked.append(True))
    use_model(monkeypatch, CountingEmbeddings(fail_on=1))
    with pytest.raises(CommandError):
        call_command("ingest_docs")
    assert marked == []
    use_model(monkeypatch)
    call_command("ingest_docs")
    assert marked == [True]


def test_the_command_does_not_load_the_model_for_its_settings_line(monkeypatch, capsys, command):
    use_model(monkeypatch)
    call_command("ingest_docs")
    monkeypatch.setattr(embeddings, "get_embeddings", lambda: pytest.fail("the model may not be loaded"))
    no_model(monkeypatch)
    call_command("ingest_docs")
    assert f"Embedding: {embeddings.describe_settings()}" in capsys.readouterr().out
