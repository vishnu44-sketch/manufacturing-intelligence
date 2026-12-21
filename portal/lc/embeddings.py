"""LangChain step B: the embedding model as a LangChain object (FastEmbedEmbeddings) - runs on this computer, no key needed.

The model name comes from .env (EMBED_MODEL, default BAAI/bge-base-en-v1.5).
Its files (about 210 MB) are downloaded once into <repo>/.fastembed_cache.
Two kinds of vectors: 'passage' vectors for the notes (embed_documents, manage.py ingest_docs) and
'query' vectors for a question (embed_query, every search).

Light on memory and CPU (21-Dec: ingest_docs was killed for memory on the shared office Docker host):
- EMBED_BATCH (default 8): texts per model run. FastEmbed's own default (256) ran all the notes at once,
  every one padded to 512 tokens - over 6 GB of memory for ~200 notes (8 per run: under 1 GB).
- EMBED_THREADS (default 2): CPU threads of the model (onnxruntime), not every core of the computer.
- never extra worker processes (FastEmbed parallel=None).
The vectors are the same as before: the same model and normalisation; only the work is cut in smaller pieces.

embed_in_batches(model, texts, progress)   the passage vectors of many texts, EMBED_BATCH texts per call
peak_memory_mb()                           the process's peak memory so far (Linux / Docker), else None
"""
import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

REPO_DIR = Path(__file__).resolve().parents[2]  # the folder that holds manage.py
CACHE_DIR = REPO_DIR / ".fastembed_cache"
DEFAULT_MODEL = "BAAI/bge-base-en-v1.5"
DEFAULT_BATCH = 8     # texts per model run (EMBED_BATCH)
DEFAULT_THREADS = 2   # model CPU threads (EMBED_THREADS)

load_dotenv(REPO_DIR / ".env")  # does nothing if Django already read .env
# Windows cannot make the shortcuts (symlinks) the model download prefers - hide that warning
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def model_name():
    """The embedding model to use (from .env, else the default)."""
    return os.getenv("EMBED_MODEL", "").strip() or DEFAULT_MODEL


def _positive_int(name, default):
    """A whole number >= 1 from the environment; the default when it is missing or not such a number."""
    try:
        value = int(os.getenv(name, "").strip())
    except ValueError:
        return default
    return value if value >= 1 else default


def embed_batch():
    """Texts per model run (EMBED_BATCH, default 8). Smaller = less memory, a little slower."""
    return _positive_int("EMBED_BATCH", DEFAULT_BATCH)


def embed_threads():
    """CPU threads of the model (EMBED_THREADS, default 2), so one run never takes every core of the host."""
    return _positive_int("EMBED_THREADS", DEFAULT_THREADS)


def describe_settings():
    """The embedding settings in plain words, for the ingest commands' output."""
    return f"{model_name()}, {embed_batch()} texts per batch, {embed_threads()} threads"


@lru_cache(maxsize=1)
def get_embeddings():
    """FastEmbedEmbeddings, made once (loading the model takes a few seconds) and reused afterwards.
    Small batches, few threads, no extra worker processes (see the module notes)."""
    from langchain_community.embeddings import FastEmbedEmbeddings  # imported here: the import itself is slow

    return FastEmbedEmbeddings(model_name=model_name(), cache_dir=str(CACHE_DIR),
                               doc_embed_type="passage",  # notes: FastEmbed's passage_embed
                               batch_size=embed_batch(), threads=embed_threads(),
                               parallel=None)  # None = this process only (0 would start one per core)


def embed_in_batches(model, texts, progress=None):
    """The passage vectors of texts (in their order), embed_documents on EMBED_BATCH texts at a time.
    progress(done, total) is called after every batch (the ingest commands print it)."""
    texts = list(texts)
    size, vectors = embed_batch(), []
    for start in range(0, len(texts), size):
        vectors += model.embed_documents(texts[start:start + size])
        if progress:
            progress(len(vectors), len(texts))
    return vectors


def peak_memory_mb():
    """The most memory (MB) this process has used so far: Linux / Docker only (ru_maxrss in KB), else None."""
    try:
        import resource
    except ImportError:  # Windows
        return None
    import sys
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (2**20 if sys.platform == "darwin" else 2**10))  # macOS counts bytes, Linux KB
