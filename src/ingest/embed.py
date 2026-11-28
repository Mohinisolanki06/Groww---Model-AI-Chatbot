"""Phase 3: embed chunks and write an inspectable embedding store.

The embedding model name comes only from config.yaml. Vectors are produced once
per chunk and stored with an explicit model name, dimension, and text checksum
so later phases can detect a model mismatch instead of silently mixing indexes.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from src.config import Config, load_config, project_root


@dataclass
class EmbedSummary:
    """Result of one embedding run."""

    records: int
    model: str
    dimension: int


def _read_chunks(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Chunk file not found: {path}. Run `python -m src.cli chunk` first."
        )
    with path.open("r", encoding="utf-8") as handle:
        chunks = [json.loads(line) for line in handle if line.strip()]
    if not chunks:
        raise ValueError(
            f"No chunks found in {path}. Run `python -m src.cli chunk` first."
        )
    return chunks


def _checksum(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _write_embeddings(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_embed(config: Config | None = None) -> EmbedSummary:
    """Embed every stored chunk and overwrite data/embeddings/embeddings.jsonl."""
    cfg = config or load_config()
    root = cfg.root or project_root()
    chunks_path = root / "data" / "chunks" / "chunks.jsonl"
    output_path = root / "data" / "embeddings" / "embeddings.jsonl"
    model_name = cfg.embedding.model

    chunks = _read_chunks(chunks_path)
    chunk_ids = [str(chunk.get("chunk_id", "")).strip() for chunk in chunks]
    if any(not chunk_id for chunk_id in chunk_ids):
        raise ValueError("A chunk is missing chunk_id; re-run the chunk phase.")
    if len(set(chunk_ids)) != len(chunk_ids):
        raise ValueError("Duplicate chunk_id values found; re-run the chunk phase.")

    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "sentence-transformers is required for Phase 3. "
            "Install it with `py -m pip install sentence-transformers`."
        ) from exc

    model = SentenceTransformer(model_name)
    vectors = model.encode(
        [str(chunk.get("text", "")) for chunk in chunks],
        batch_size=32,
        show_progress_bar=False,
        convert_to_numpy=True,
    )

    first_dimension = len(vectors[0])
    records: list[dict[str, Any]] = []
    for chunk, vector in zip(chunks, vectors):
        values = [float(value) for value in vector]
        if len(values) != first_dimension:
            raise ValueError(
                f"Inconsistent embedding dimensions for chunk {chunk['chunk_id']}: "
                f"expected {first_dimension}, got {len(values)}"
            )
        records.append(
            {
                "chunk_id": chunk["chunk_id"],
                "model": model_name,
                "dimension": first_dimension,
                "vector": values,
                "checksum": _checksum(str(chunk.get("text", ""))),
            }
        )

    _write_embeddings(output_path, records)
    return EmbedSummary(
        records=len(records), model=model_name, dimension=first_dimension
    )
