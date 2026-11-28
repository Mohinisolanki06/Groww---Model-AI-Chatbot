"""Write a combined human-readable view of chunks and their embeddings.

The .jsonl stores remain the source of truth. This module only renders them as
one text file so a reviewer can see a chunk next to the vector that represents
it, without opening the Chroma database.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from src.config import Config, load_config, project_root

CHUNK_FIELD_ORDER = (
    "chunk_id",
    "source_id",
    "url",
    "publisher",
    "scheme",
    "section",
    "char_start",
    "char_end",
    "fetched_at",
    "chunking_strategy",
)
EMBEDDING_FIELD_ORDER = ("chunk_id", "model", "dimension", "checksum")
VALUES_PER_LINE = 12
SEPARATOR = "=" * 80


@dataclass
class InspectSummary:
    """Result of one combined-view run."""

    records: int
    path: Path


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(
            f"File not found: {path}. Run the chunk and embed phases first."
        )
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _metadata_lines(
    record: dict[str, Any], preferred: tuple[str, ...], skip: str
) -> list[str]:
    """Render fields in a stable order, then any extra fields alphabetically."""
    keys = [key for key in preferred if key in record and key != skip]
    keys.extend(
        sorted(key for key in record if key not in preferred and key != skip)
    )
    return [f"{key}: {record[key]}" for key in keys]


def _vector_lines(values: Iterable[float]) -> list[str]:
    values = list(values)
    lines: list[str] = []
    for start in range(0, len(values), VALUES_PER_LINE):
        chunk = values[start : start + VALUES_PER_LINE]
        formatted = " ".join(f"{float(value):.6f}" for value in chunk)
        lines.append(f"  [{start}-{start + len(chunk) - 1}] {formatted}")
    return lines


def _format_record(
    index: int, chunk: dict[str, Any], embedding: dict[str, Any]
) -> str:
    vector = embedding.get("vector") or []
    lines = [
        SEPARATOR,
        "[{}] {}".format(
            index, "\n".join(_metadata_lines(chunk, CHUNK_FIELD_ORDER, "text"))
        ),
    ]
    lines.extend(
        [
            "",
            "CHUNK TEXT",
            "-----",
            str(chunk.get("text", "")),
            "-----",
            "",
            "EMBEDDING",
            "\n".join(_metadata_lines(embedding, EMBEDDING_FIELD_ORDER, "vector")),
            f"vector ({len(vector)} values, {VALUES_PER_LINE} per line):",
            *_vector_lines(vector),
            "",
        ]
    )
    return "\n".join(lines)


def run_inspect(config: Config | None = None) -> InspectSummary:
    """Join chunks with embeddings and write data/chunks_embeddings.txt."""
    cfg = config or load_config()
    root = cfg.root or project_root()
    data_dir = root / "data"
    chunks_path = data_dir / "chunks" / "chunks.jsonl"
    embeddings_path = data_dir / "embeddings" / "embeddings.jsonl"
    output_path = data_dir / "chunks_embeddings.txt"

    chunks = _read_jsonl(chunks_path)
    embeddings = _read_jsonl(embeddings_path)
    if not chunks:
        raise ValueError(f"No chunks found in {chunks_path}. Run the chunk phase first.")
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"Chunk/embedding count mismatch: {len(chunks)} chunks, "
            f"{len(embeddings)} embeddings. Re-run chunk and embed together."
        )

    chunk_ids = [str(chunk.get("chunk_id", "")) for chunk in chunks]
    embedding_ids = [str(record.get("chunk_id", "")) for record in embeddings]
    if chunk_ids != embedding_ids:
        raise ValueError(
            "Chunk and embedding IDs do not match in order. "
            "Re-run chunk and embed together."
        )

    dimensions = {int(record["dimension"]) for record in embeddings}
    if len(dimensions) != 1:
        raise ValueError(f"Inconsistent embedding dimensions: {sorted(dimensions)}")
    models = {str(record.get("model", "")) for record in embeddings}
    if len(models) != 1:
        raise ValueError(f"Inconsistent embedding models: {sorted(models)}")

    header = "\n".join(
        [
            "COMBINED CHUNKS + EMBEDDINGS (human-readable view)",
            f"Generated from: {chunks_path.relative_to(root).as_posix()} + "
            f"{embeddings_path.relative_to(root).as_posix()}",
            "Source of truth: the .jsonl files",
            f"Total records: {len(chunks)}",
            f"Embedding model: {models.pop()}",
            f"Dimension: {dimensions.pop()}",
            "Note: vectors are rounded to 6 decimals here; full precision is in "
            "embeddings.jsonl.",
            "",
        ]
    )
    body = "\n".join(
        _format_record(index, chunk, record)
        for index, (chunk, record) in enumerate(zip(chunks, embeddings), start=1)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        handle.write(header + body)

    return InspectSummary(records=len(chunks), path=output_path)
