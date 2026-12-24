"""LangChain step B: the SQL notes in Qdrant as LangChain objects - QdrantVectorStore and its retriever.

It uses our own collection (QDRANT_COLLECTION in .env, mi_docs) and never the main project's nop_docs.
The notes' details (heading, kind, source) are read from the 'metadata' field that rebuild() writes for
LangChain; the note text from 'text'. The Qdrant connection itself is rag/store.py.

sync(chunks)      bring the collection in line with docs.load_docs() (manage.py ingest_docs): only the new and
                  the changed chunks are embedded and written, the ones that are gone are deleted, the rest is
                  left alone (each point keeps a 'fingerprint' of its chunk to tell)
rebuild(chunks)   drop the collection and fill it again (manage.py ingest_docs --full, and the first build);
                  every vector is made first (in small batches), so a failed run keeps the old collection
search(question)  the notes closest to the question - list of {text, source, heading, kind, score} -
                  used by the agent, the Documents page and the MCP server
"""
import hashlib
import json
import time

from ..rag import store
from .embeddings import embed_in_batches, get_embeddings, model_name

MAIN_PROJECT_COLLECTION = "nop_docs"  # the company project's index on the same Qdrant: never used here
WRONG_COLLECTION = ("QDRANT_COLLECTION is nop_docs - the main project's index. This copy must use its own "
                    "collection (mi_docs).")

_stores = {}  # (collection, test path) -> QdrantVectorStore, made once


class WrongCollection(RuntimeError):
    """The collection in .env is the main project's one."""


def collection_name():
    """The collection to use: store.COLLECTION; WrongCollection for the main project's nop_docs."""
    if store.COLLECTION == MAIN_PROJECT_COLLECTION:
        raise WrongCollection(WRONG_COLLECTION)
    return store.COLLECTION


def rebuild(chunks, path=None, progress=None):
    """Drop the collection, create it again (cosine) and add every chunk with its vector.
    chunks = list of dicts from docs.load_docs(). The vector is made from embed_text (the text without its
    SQL); the point keeps the full text, the details for the Documents page and the same details under
    'metadata' (where QdrantVectorStore reads them). The same chunk id always gets the same point id.
    Every vector is made BEFORE the old collection is dropped (EMBED_BATCH chunks per model run), so a run
    that fails while embedding leaves the old collection as it was. progress(done, total) after every batch.
    path = a test store (in memory). Returns the number of chunks stored."""
    from qdrant_client import models

    name = collection_name()
    vectors = embed_in_batches(get_embeddings(), [c.get("embed_text", c["text"]) for c in chunks], progress)
    return _replace(store._client(path), name, path, chunks, vectors)


def _replace(client, name, path, chunks, vectors):
    """Drop the collection, create it again (cosine) and write every chunk with its ready vector."""
    from qdrant_client import models

    points = _points(chunks, vectors)
    with store._qdrant_errors():
        if client.collection_exists(name):
            client.delete_collection(name)
        client.create_collection(name, vectors_config=models.VectorParams(
            size=len(vectors[0]) if vectors else store.VECTOR_SIZE,
            distance=models.Distance.COSINE))  # compare vectors by cosine similarity
        _stores.pop((name, store._local_key(path) if path else None), None)
        for start in range(0, len(points), store.QDRANT_BATCH):
            client.upsert(name, points=points[start:start + store.QDRANT_BATCH], wait=True)
        return client.count(name, exact=True).count


def fingerprint(chunk):
    """A chunk's fingerprint (sha256): everything its point is made from - the embedding model's name, the text
    that is embedded, and the stored id, text, source, heading and kind. A different fingerprint = the point
    must be made again (sync); it is kept in the point's payload."""
    parts = [model_name(), chunk.get("embed_text", chunk["text"]), chunk["id"], chunk["text"], chunk["source"],
             chunk["heading"], chunk["kind"]]
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8")).hexdigest()


def _stored_fingerprints(client, name):
    """{point id: fingerprint or None} of every point in the collection (no vectors, no texts are read);
    None when the collection does not exist."""
    if not client.collection_exists(name):
        return None
    stored, offset = {}, None
    while True:
        points, offset = client.scroll(name, limit=256, offset=offset, with_payload=["fingerprint"],
                                       with_vectors=False)
        stored.update((str(p.id), (p.payload or {}).get("fingerprint")) for p in points)
        if offset is None:
            return stored


def _vector_size(client, name):
    """The vector size the collection was created with (None when it cannot be told)."""
    return getattr(client.get_collection(name).config.params.vectors, "size", None)


def sync(chunks, path=None, progress=None, plan=None):
    """Bring the collection in line with chunks, changing as little as possible. By point id + fingerprint:
    the same -> left alone; a new id -> embedded and added; another fingerprint (or none: a point written
    before fingerprints were kept) -> embedded and replaced; a point no chunk wants any more -> deleted.
    No collection yet, or one made for another vector size (another model) -> the full rebuild().
    Every needed vector is made BEFORE anything is written or deleted, so a run that fails while embedding
    leaves the collection as it was; when nothing is new or changed the model is not even loaded.
    plan(counts) is called once the work is known (before embedding), progress(done, total) after every batch.
    Returns counts: {new, changed, removed, unchanged, embed (vectors to make), full ('' or why everything
    was rebuilt), total (chunks in the collection afterwards)}."""
    from qdrant_client import models

    name = collection_name()
    client = store._client(path)
    with store._qdrant_errors():
        stored = _stored_fingerprints(client, name)
    counts = {"new": len(chunks), "changed": 0, "removed": 0, "unchanged": 0, "embed": len(chunks), "full": ""}
    if stored is None:
        counts["full"] = "there was no collection yet"
        if plan:
            plan(counts)
        return dict(counts, total=rebuild(chunks, path=path, progress=progress))

    wanted = {store.point_id(c["id"]): c for c in chunks}
    new = [c for pid, c in wanted.items() if pid not in stored]
    changed = [c for pid, c in wanted.items() if pid in stored and stored[pid] != fingerprint(c)]
    rest = [c for pid, c in wanted.items() if pid in stored and stored[pid] == fingerprint(c)]
    removed = [pid for pid in stored if pid not in wanted]
    todo = new + changed
    counts.update(new=len(new), changed=len(changed), removed=len(removed), unchanged=len(rest), embed=len(todo))
    if plan:
        plan(counts)
    vectors = []
    if todo:
        vectors = embed_in_batches(get_embeddings(), [c.get("embed_text", c["text"]) for c in todo], progress)
        with store._qdrant_errors():
            size = _vector_size(client, name)
        if size is not None and size != len(vectors[0]):  # the collection was made for another model
            counts.update(embed=len(wanted), full="the collection was made for another vector size")
            vectors += embed_in_batches(
                get_embeddings(), [c.get("embed_text", c["text"]) for c in rest],
                progress and (lambda done, total: progress(len(todo) + done, len(wanted))))
            return dict(counts, total=_replace(client, name, path, todo + rest, vectors))
    points = _points(todo, vectors)
    with store._qdrant_errors():
        for start in range(0, len(points), store.QDRANT_BATCH):
            client.upsert(name, points=points[start:start + store.QDRANT_BATCH], wait=True)
        for start in range(0, len(removed), store.QDRANT_BATCH):
            client.delete(name, points_selector=models.PointIdsList(
                points=removed[start:start + store.QDRANT_BATCH]), wait=True)
        return dict(counts, total=client.count(name, exact=True).count)


def _points(chunks, vectors):
    """The Qdrant points of chunks with their vectors (the payload rebuild(), sync() and add_chunks() store).
    'fingerprint' is only for sync(); it is not under 'metadata', so a search never returns it."""
    from qdrant_client import models

    return [models.PointStruct(id=store.point_id(c["id"]), vector=vector,
                               payload={"id": c["id"], "text": c["text"], "source": c["source"],
                                        "heading": c["heading"], "kind": c["kind"],
                                        "fingerprint": fingerprint(c),
                                        "metadata": {"id": c["id"], "source": c["source"],
                                                     "heading": c["heading"], "kind": c["kind"]}})
            for c, vector in zip(chunks, vectors)]


def add_chunks(chunks, path=None):
    """24-Dec: add (or replace, by chunk id) only these chunks in the collection as it is - an approved table note
    (new_tables.py). Nothing else in the collection changes. RuntimeError(STORE_EMPTY) when the collection was never
    built (ingest_docs makes it); VectorStoreUnavailable when Qdrant is down. Returns the number added."""
    name = collection_name()
    client = store._client(path)
    with store._qdrant_errors():
        if not client.collection_exists(name):
            raise RuntimeError(store.STORE_EMPTY)
    vectors = embed_in_batches(get_embeddings(), [c.get("embed_text", c["text"]) for c in chunks])
    with store._qdrant_errors():
        client.upsert(name, points=_points(chunks, vectors), wait=True)
    return len(chunks)


def remove_chunks(chunk_ids, path=None):
    """24-Dec: take only the chunks with these ids out of the collection (a removed table note). A collection that
    was never built has nothing to take out. VectorStoreUnavailable when Qdrant is down."""
    from qdrant_client import models

    name = collection_name()
    client = store._client(path)
    with store._qdrant_errors():
        if client.collection_exists(name):
            client.delete(name, points_selector=models.PointIdsList(
                points=[store.point_id(chunk_id) for chunk_id in chunk_ids]), wait=True)


def get_vectorstore(path=None):
    """QdrantVectorStore on our collection (made once). path = a test store (in memory).
    RuntimeError(STORE_EMPTY) when the collection was never built; VectorStoreUnavailable when Qdrant is down."""
    from langchain_qdrant import QdrantVectorStore  # imported here: the import itself is slow

    name = collection_name()
    key = (name, store._local_key(path) if path else None)
    if key not in _stores:
        client = store._client(path)
        with store._qdrant_errors():
            if not client.collection_exists(name):
                raise RuntimeError(store.STORE_EMPTY)
            _stores[key] = QdrantVectorStore(client=client, collection_name=name, embedding=get_embeddings(),
                                             content_payload_key="text", metadata_payload_key="metadata")
    return _stores[key]


def search(question, top_k=5, path=None):
    """The top_k notes closest to the question, best first: list of {text, source (file name), heading,
    kind ('table' | 'rule' | 'example'), score (cosine similarity, 1.0 = same meaning)}. The embedding
    time is kept in store.last_search.embed_secs, so the time box can show it."""
    vectorstore = get_vectorstore(path)
    started = time.perf_counter()
    vector = get_embeddings().embed_query(question)
    store.last_search.embed_secs = time.perf_counter() - started
    with store._qdrant_errors():
        found = vectorstore.similarity_search_with_score_by_vector(vector, k=top_k)
    return [{"text": doc.page_content, "source": doc.metadata.get("source", ""),
             "heading": doc.metadata.get("heading", ""), "kind": doc.metadata.get("kind", ""),
             "score": round(score, 4)}
            for doc, score in found]


def clear():
    """Forget the made stores (tests: a test store is built again)."""
    _stores.clear()
