"""Phase 4: build a persisted Chroma collection from stored chunks and vectors.

This phase is offline only. It never fetches the web and never calls an LLM.
The stored embedding model must match config.yaml; a mismatch is a hard error.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config import Config, ConfigError, load_config, project_root

MODEL_METADATA_KEY = "embedding_model"


@dataclass
class IndexSummary:
    """Result of one indexing run."""

    records: int
    collection: str
    persist_directory: str
    distance: str
    model: str


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Required file not found: {path}. Run the earlier phases first."
        )
    with path.open("r", encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]
    if not records:
        raise ValueError(f"No records found in {path}. Re-run the earlier phases.")
    return records


def _checksum(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _space_for_distance(distance: str) -> str:
    supported = {"cosine": "cosine", "l2": "l2", "ip": "ip"}
    try:
        return supported[distance.strip().lower()]
    except KeyError as exc:
        raise ConfigError(
            f"Unsupported vector_store.distance: {distance}. "
            f"Expected one of: {', '.join(sorted(supported))}."
        ) from exc


def _metadata_value(value: Any) -> Any:
    """Chroma metadata accepts primitives only; normalise empty values."""
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _record_metadata(chunk: dict[str, Any], model: str) -> dict[str, Any]:
    """Build exactly the metadata fields required by architecture §5.5."""
    return {
        "source_id": _metadata_value(chunk.get("source_id")),
        "url": _metadata_value(chunk.get("url")),
        "publisher": _metadata_value(chunk.get("publisher")),
        "scheme": _metadata_value(chunk.get("scheme")),
        "section": _metadata_value(chunk.get("section")),
        "fetched_at": _metadata_value(chunk.get("fetched_at")),
        "model": model,
        "chunking_strategy": _metadata_value(chunk.get("chunking_strategy")),
    }


def _load_records(
    chunks_path: Path,
    embeddings_path: Path,
    expected_model: str,
) -> tuple[list[tuple[str, list[float], dict[str, Any]]], int]:
    """Validate stored chunks/embeddings and pair them by chunk_id."""
    chunks = _read_jsonl(chunks_path)
    embeddings = _read_jsonl(embeddings_path)

    chunk_map: dict[str, dict[str, Any]] = {}
    for chunk in chunks:
        chunk_id = str(chunk.get("chunk_id", "")).strip()
        if not chunk_id:
            raise ValueError("A chunk is missing chunk_id; re-run the chunk phase.")
        if chunk_id in chunk_map:
            raise ValueError(f"Duplicate chunk_id in chunks file: {chunk_id}")
        chunk_map[chunk_id] = chunk

    embedding_map: dict[str, dict[str, Any]] = {}
    models: set[str] = set()
    dimensions: set[int] = set()
    for record in embeddings:
        chunk_id = str(record.get("chunk_id", "")).strip()
        if not chunk_id:
            raise ValueError("An embedding record is missing chunk_id; re-run embed.")
        if chunk_id in embedding_map:
            raise ValueError(f"Duplicate chunk_id in embeddings file: {chunk_id}")
        models.add(str(record.get("model", "")))
        try:
            dimensions.add(int(record["dimension"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid dimension for embedding {chunk_id}") from exc
        embedding_map[chunk_id] = record

    if models != {expected_model}:
        raise RuntimeError(
            f"Embedding model mismatch: stored={sorted(models)}, "
            f"configured={expected_model}. Re-run `embed` then `index`."
        )
    if len(dimensions) != 1:
        raise RuntimeError(
            f"Inconsistent embedding dimensions found: {sorted(dimensions)}. "
            "Re-run `embed` then `index`."
        )
    dimension = dimensions.pop()

    chunk_ids = set(chunk_map)
    embedding_ids = set(embedding_map)
    if chunk_ids != embedding_ids:
        missing = sorted(embedding_ids - chunk_ids)[:3]
        extra = sorted(chunk_ids - embedding_ids)[:3]
        raise RuntimeError(
            "Chunks and embeddings do not contain the same chunk_ids. "
            f"Missing in chunks: {missing}; missing in embeddings: {extra}. "
            "Re-run `chunk`, `embed`, then `index`."
        )

    paired: list[tuple[str, list[float], dict[str, Any]]] = []
    for chunk_id, record in embedding_map.items():
        vector = [float(value) for value in record.get("vector", [])]
        if len(vector) != dimension:
            raise RuntimeError(
                f"Embedding {chunk_id} declares dimension {dimension} but has "
                f"{len(vector)} values. Re-run `embed` then `index`."
            )
        chunk = chunk_map[chunk_id]
        expected_checksum = _checksum(str(chunk.get("text", "")))
        if record.get("checksum") != expected_checksum:
            raise RuntimeError(
                f"Embedding checksum mismatch for {chunk_id}; the chunk text changed. "
                "Re-run `embed` then `index`."
            )
        paired.append((chunk_id, vector, chunk))

    return paired, dimension


def run_index(config: Config | None = None) -> IndexSummary:
    """Upsert every stored embedding into a persistent Chroma collection."""
    cfg = config or load_config()
    provider = cfg.vector_store.provider.strip().lower()
    if provider != "chroma":
        raise ConfigError(
            f"Unsupported vector_store.provider: {cfg.vector_store.provider}. "
            "Only 'chroma' is implemented."
        )

    root = cfg.root or project_root()
    persist_path = Path(cfg.vector_store.persist_directory)
    if not persist_path.is_absolute():
        persist_path = root / persist_path

    space = _space_for_distance(cfg.vector_store.distance)
    chunks_path = root / "data" / "chunks" / "chunks.jsonl"
    embeddings_path = root / "data" / "embeddings" / "embeddings.jsonl"
    records, dimension = _load_records(
        chunks_path, embeddings_path, cfg.embedding.model
    )

    try:
        import chromadb
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "chromadb is required for Phase 4. Install it with "
            "`py -m pip install chromadb`."
        ) from exc

    persist_path.parent.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(persist_path))
    collection_name = cfg.vector_store.collection

    if collection_name in {item.name for item in client.list_collections()}:
        existing = client.get_collection(
            name=collection_name, embedding_function=None
        )
        existing_metadata = existing.metadata or {}
        existing_model = existing_metadata.get(MODEL_METADATA_KEY)
        if existing_model != cfg.embedding.model:
            raise RuntimeError(
                f"Chroma collection '{collection_name}' was built with model "
                f"{existing_model!r}, but config.yaml specifies "
                f"{cfg.embedding.model!r}. Delete data/chroma/ and re-run "
                "`embed` + `index`."
            )
        existing_space = existing_metadata.get("hnsw:space")
        if existing_space and existing_space != space:
            raise RuntimeError(
                f"Chroma collection '{collection_name}' uses distance "
                f"{existing_space!r}, but config.yaml specifies {space!r}. "
                "Delete data/chroma/ and re-run `index`."
            )
        client.delete_collection(collection_name)

    collection = client.create_collection(
        name=collection_name,
        metadata={
            "hnsw:space": space,
            MODEL_METADATA_KEY: cfg.embedding.model,
            "embedding_dimension": dimension,
        },
        embedding_function=None,
    )
    collection.upsert(
        ids=[chunk_id for chunk_id, _, _ in records],
        documents=[str(chunk.get("text", "")) for _, _, chunk in records],
        embeddings=[vector for _, vector, _ in records],
        metadatas=[_record_metadata(chunk, cfg.embedding.model) for _, _, chunk in records],
    )

    return IndexSummary(
        records=len(records),
        collection=collection_name,
        persist_directory=str(persist_path),
        distance=space,
        model=cfg.embedding.model,
    )
