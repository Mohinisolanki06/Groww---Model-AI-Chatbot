"""Query embedding, Chroma retrieval, and retrieval-record persistence."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from src.config import Config, load_config, project_root
from src.corpus import citation_url, publisher_precedence
from src.ingest.load import read_sources

MODEL_METADATA_KEY = "embedding_model"
_model: Any = None
_model_name: str | None = None
_MODEL_LOCK = threading.Lock()

# Chroma's embedded client shares a process-wide system. Creating two
# PersistentClients at once can expose a half-initialised RustBindingsAPI
# (``'RustBindingsAPI' object has no attribute 'bindings'``). Cache one client
# per configuration and serialise its first creation.
_COLLECTION_LOCK = threading.Lock()
_collection_cache: dict[tuple[str, ...], tuple[Any, Any]] = {}


@dataclass(frozen=True)
class Hit:
    """One retrieved chunk with the fields needed by generation."""

    chunk_id: str
    score: float
    url: str
    publisher: str
    scheme: str
    section: str
    fetched_at: str
    text: str


@dataclass(frozen=True)
class RetrievalResult:
    """Retrieval outcome for one safe question."""

    hits: tuple[Hit, ...]
    query_id: str
    chosen_citation: str | None
    chosen_hit: Hit | None
    refusal_reason: str | None
    empty: bool
    record_path: Path


def _embed(text: str, model_name: str) -> list[float]:
    """Load the configured embedding model once per process."""
    global _model, _model_name
    with _MODEL_LOCK:
        if _model is None or _model_name != model_name:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - environment dependent
                raise RuntimeError(
                    "sentence-transformers is required for retrieval. "
                    "Install it with `py -m pip install sentence-transformers`."
                ) from exc
            _model = SentenceTransformer(model_name)
            _model_name = model_name
    return [float(value) for value in _model.encode([text])[0]]


def _get_collection(cfg: Config) -> Any:
    """Open the persisted collection and reject a model mismatch."""
    try:
        import chromadb
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "chromadb is required for retrieval. "
            "Install it with `py -m pip install chromadb`."
        ) from exc

    provider = cfg.vector_store.provider.strip().lower()
    if provider != "chroma":
        raise RuntimeError(f"Unsupported vector_store.provider for retrieval: {provider}")
    persist_path = Path(cfg.vector_store.persist_directory)
    if not persist_path.is_absolute():
        persist_path = (cfg.root or project_root()) / persist_path
    if not persist_path.is_dir():
        raise FileNotFoundError(
            f"Chroma directory not found: {persist_path}. Run `py -m src.cli index`."
        )

    cache_key = (
        provider,
        str(persist_path),
        cfg.vector_store.collection,
        cfg.embedding.model,
    )
    cached = _collection_cache.get(cache_key)
    if cached is not None:
        return cached[1]

    with _COLLECTION_LOCK:
        cached = _collection_cache.get(cache_key)
        if cached is not None:
            return cached[1]

        client = chromadb.PersistentClient(path=str(persist_path))
        collection = client.get_collection(
            name=cfg.vector_store.collection, embedding_function=None
        )
        stored_model = (collection.metadata or {}).get(MODEL_METADATA_KEY)
        if stored_model != cfg.embedding.model:
            raise RuntimeError(
                f"Embedding model mismatch: index={stored_model!r}, "
                f"config={cfg.embedding.model!r}. Re-run `embed` then `index`."
            )
        # Keep the client alive for as long as the cached collection is used.
        _collection_cache[cache_key] = (client, collection)
        return collection


def _query_id(question: str) -> str:
    """Stable id so re-asking the same question overwrites its record."""
    normalised = re.sub(r"\s+", " ", question).strip().lower()
    digest = hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:8]
    return f"q{digest}"


def _hit_from_row(row: Mapping[str, Any], score: float) -> Hit:
    return Hit(
        chunk_id=str(row.get("chunk_id", "")),
        score=score,
        url=str(row.get("url", "")),
        publisher=str(row.get("publisher", "")),
        scheme=str(row.get("scheme", "")),
        section=str(row.get("section", "")),
        fetched_at=str(row.get("fetched_at", "")),
        text=str(row.get("document", "")),
    )


FACT_TERMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("expense ratio",), ("expense ratio",)),
    (("exit load",), ("exit load",)),
    (("minimum sip", "minimum investment"), ("minimum sip", "min. for sip")),
    (("lock-in", "lock in"), ("lock-in", "lock in")),
    (
        ("riskometer",),
        ("riskometer", "very high risk", "high risk", "moderate risk", "low risk"),
    ),
    (("benchmark",), ("benchmark",)),
    (("statement", "capital gains"), ("statement", "capital gains")),
)
LEXICAL_BOOST = 0.30
SECTION_BOOST = 0.35


def _requested_labels(question: str) -> tuple[tuple[str, ...], ...]:
    """Return the fact labels explicitly asked about in the question."""
    lowered = question.lower()
    return tuple(
        chunk_terms
        for question_terms, chunk_terms in FACT_TERMS
        if any(term in lowered for term in question_terms)
    )


def _label_present(hit: Hit, chunk_terms: tuple[str, ...]) -> bool:
    haystack = f"{hit.section}\n{hit.text}".lower()
    return any(term in haystack for term in chunk_terms)


def _lexical_boost(question: str, section: str, text: str) -> float:
    """Boost chunks that carry the exact fact label asked about."""
    lowered_question = question.lower()
    haystack = f"{section}\n{text}".lower()
    boost = 0.0
    for question_terms, chunk_terms in FACT_TERMS:
        if any(term in lowered_question for term in question_terms) and any(
            term in haystack for term in chunk_terms
        ):
            boost += LEXICAL_BOOST
    return boost


def _section_boost(question: str, section: str) -> float:
    """Prefer a chunk whose section is the exact fact row asked about."""
    lowered_question = question.lower()
    lowered_section = section.lower()
    if any(
        any(term in lowered_question for term in question_terms)
        and any(term in lowered_section for term in chunk_terms)
        for question_terms, chunk_terms in FACT_TERMS
    ):
        return SECTION_BOOST
    return 0.0


def _preferred(hits: tuple[Hit, ...]) -> Hit:
    """Prefer AMC/AMFI/SEBI sources, then the highest similarity score."""
    return sorted(hits, key=lambda hit: (publisher_precedence(hit.publisher), -hit.score))[0]


def _amc_url(scheme: str | None, root: Path) -> str | None:
    """Return an exact AMC URL from sources.csv for an empty retrieval."""
    for row in read_sources(root / "sources.csv"):
        if row["publisher"].strip().upper() != "AMC":
            continue
        if scheme and scheme not in row["scheme"]:
            continue
        return citation_url(row)
    return None


def retrieve(
    question: str, scheme: str | None = None, config: Config | None = None
) -> RetrievalResult:
    """Retrieve top-k chunks and persist the retrieval record."""
    cfg = config or load_config()
    root = cfg.root or project_root()
    collection = _get_collection(cfg)
    query_embedding = _embed(question, cfg.embedding.model)

    kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": cfg.retrieval.top_k,
        "include": ["documents", "metadatas", "distances"],
    }
    if scheme:
        kwargs["where"] = {"scheme": scheme}
    raw = collection.query(**kwargs)

    ids = raw.get("ids", [[]])[0]
    documents = raw.get("documents", [[]])[0]
    metadatas = raw.get("metadatas", [[]])[0]
    distances = raw.get("distances", [[]])[0]
    scored: list[tuple[float, Hit]] = []
    for chunk_id, document, metadata, distance in zip(ids, documents, metadatas, distances):
        score = 1.0 - float(distance)
        row = dict(metadata or {})
        row["chunk_id"] = chunk_id
        row["document"] = document
        hit = _hit_from_row(row, score)
        rank = (
            score
            + _lexical_boost(question, hit.section, hit.text)
            + _section_boost(question, hit.section)
        )
        if rank >= cfg.retrieval.min_score:
            scored.append((rank, hit))

    scored.sort(key=lambda pair: -pair[0])
    reason: str | None = None
    requested = _requested_labels(question)
    if requested:
        matched = {
            labels
            for _, hit in scored
            for labels in requested
            if _label_present(hit, labels)
        }
        if any(labels not in matched for labels in requested):
            scored = []
            reason = "fact_not_in_chunks"

    ordered = tuple(hit for _, hit in scored)
    if not ordered and reason is None:
        reason = "below_threshold"
    chosen = _preferred(ordered) if ordered else None
    query_id = _query_id(question)
    record_path = root / "data" / "retrieval" / f"{query_id}.json"
    record = {
        "query_id": query_id,
        "query": question,
        "filter_scheme": scheme,
        "model": cfg.embedding.model,
        "hits": [
            {"chunk_id": hit.chunk_id, "score": round(hit.score, 4), "url": hit.url}
            for hit in ordered
        ],
        "chosen_citation": chosen.url if chosen else _amc_url(scheme, root),
        "refusal_reason": reason,
    }
    record_path.parent.mkdir(parents=True, exist_ok=True)
    with record_path.open("w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    return RetrievalResult(
        hits=ordered,
        query_id=query_id,
        chosen_citation=record["chosen_citation"],
        chosen_hit=chosen,
        refusal_reason=record["refusal_reason"],
        empty=not ordered,
        record_path=record_path,
    )
