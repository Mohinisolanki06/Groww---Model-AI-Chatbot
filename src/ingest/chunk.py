"""Phase 2: chunk successful raw pages into fact-preserving chunks.

Default strategy is structure-first: labeled fact rows and sections stay in one
chunk. Pages with no recognized fact labels use recursive character chunks with
configurable size and overlap.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from src.config import Config, load_config, project_root
from src.corpus import CANONICAL_SCHEMES
from src.ingest.load import read_sources

# A labeled fact row starts with one of these phrases.
LABEL_RE = re.compile(
    r"^(Expense ratio|Exit load|Minimum SIP|Min\. for SIP|Min\. for 1st investment|"
    r"Min\. for 2nd investment|Lock[- ]?in|Riskometer|Benchmark|Fund benchmark|"
    r"Statement|Tax implication|Stamp duty on investment|Investment Objective|"
    r"About|NAV|Fund size \(AUM\)|Rating)\b",
    re.IGNORECASE,
)

# Section headers bound a block. Headers in DROP_HEADERS are discarded.
SECTION_RE = re.compile(
    r"^(Returns and rankings|Annualised returns|Absolute returns|Holdings|"
    r"Return calculator|Compare similar funds|Also manages these schemes|"
    r"Fund management|Fund house|Check past data|Exit load, stamp duty and tax|"
    r"Scheme Information Document\(SID\)|Education|Experience)\b",
    re.IGNORECASE,
)

DROP_HEADERS = {
    "returns and rankings",
    "annualised returns",
    "absolute returns",
    "holdings",
    "return calculator",
    "compare similar funds",
    "also manages these schemes",
    "fund management",
    "fund house",
    "check past data",
    "exit load, stamp duty and tax",
    "scheme information document(sid)",
    "education",
    "experience",
}

FACT_LABELS = {
    "expense ratio",
    "exit load",
    "minimum sip",
    "min. for sip",
    "min. for 1st investment",
    "min. for 2nd investment",
    "lock-in",
    "lock in",
    "riskometer",
    "benchmark",
    "fund benchmark",
    "statement",
    "tax implication",
    "stamp duty on investment",
}


@dataclass(frozen=True)
class Line:
    """One extracted line with offsets into the original raw text."""

    text: str
    start: int
    end: int


@dataclass
class ChunkSummary:
    """Result of one chunking run."""

    chunks: int
    sources: int
    skipped: int


def _lines_with_offsets(text: str) -> list[Line]:
    lines: list[Line] = []
    position = 0
    for raw_line in text.split("\n"):
        start = position
        end = start + len(raw_line)
        lines.append(Line(raw_line, start, end))
        position = end + 1
    return lines


VALUE_HINT_RE = re.compile(r"\d|₹|%")
HEADER_MAX_LENGTH = 60


def _is_header(line: str) -> bool:
    """Return True for a label/section header, not for a line carrying a value."""
    stripped = line.strip()
    if not (LABEL_RE.match(stripped) or SECTION_RE.match(stripped)):
        return False
    if stripped.lower().startswith("nav:"):
        return True
    if len(stripped) > HEADER_MAX_LENGTH:
        return False
    if VALUE_HINT_RE.search(stripped):
        return False
    return True


def _normalised_header(line: str) -> str:
    return line.strip().lower()


def _is_fact_label(header: str) -> bool:
    return _normalised_header(header) in FACT_LABELS


def _split_recursively(
    text: str,
    start: int,
    end: int,
    chunk_size: int,
    overlap: int,
) -> list[tuple[str, int, int]]:
    """Split a long block into overlapping character chunks."""
    pieces: list[tuple[str, int, int]] = []
    position = 0
    while position < len(text):
        piece = text[position : position + chunk_size]
        if position + chunk_size < len(text):
            cut = max(piece.rfind("\n"), piece.rfind(". "), piece.rfind(" "))
            if cut > chunk_size // 2:
                piece = piece[: cut + 1]
        piece_start = start + position
        piece_end = min(end, piece_start + len(piece))
        pieces.append((piece, piece_start, piece_end))
        if piece_end >= end:
            break
        advance = max(1, len(piece) - overlap)
        position += advance
    return pieces


def _scheme_names(text: str) -> set[str]:
    lowered = text.lower()
    return {scheme for scheme in CANONICAL_SCHEMES if scheme.lower() in lowered}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _read_manifest(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_manifest(path: Path, entries: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(list(entries), handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _write_chunks(path: Path, chunks: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")


def _structure_first_blocks(
    lines: list[Line],
) -> list[tuple[str, list[Line]]]:
    """Group lines into (header, lines) blocks, dropping noisy sections."""
    blocks: list[tuple[str, list[Line]]] = []
    current_header: str | None = None
    current_lines: list[Line] = []

    for line in lines:
        if _is_header(line.text):
            if current_header is not None and current_lines:
                blocks.append((current_header, current_lines))
            current_header = line.text
            current_lines = [line]
        elif current_header is not None:
            current_lines.append(line)

    if current_header is not None and current_lines:
        blocks.append((current_header, current_lines))

    return [
        (header, group)
        for header, group in blocks
        if _normalised_header(header) not in DROP_HEADERS
    ]


def chunk_source(
    raw: dict[str, Any],
    source_url: str,
    config: Config,
) -> tuple[list[dict[str, Any]], str | None]:
    """Chunk one raw record; return chunks and an optional skip reason."""
    text = raw.get("text", "")
    if not text.strip():
        return [], "raw text is empty"

    metadata = {
        "source_id": raw["source_id"],
        "url": source_url,
        "publisher": raw.get("publisher", ""),
        "scheme": raw.get("scheme", ""),
        "fetched_at": raw.get("fetched_at", ""),
        "chunking_strategy": config.chunking.strategy,
    }

    lines = _lines_with_offsets(text)
    blocks = _structure_first_blocks(lines) if config.chunking.strategy == "structure_first" else []
    labelled = any(LABEL_RE.match(line.text) for line in lines)

    candidates: list[tuple[str, int, int, str]] = []
    if blocks and labelled:
        for header, group in blocks:
            block_text = "\n".join(line.text for line in group).strip()
            if not block_text:
                continue
            start = group[0].start
            end = group[-1].end
            section = header.strip()
            if len(block_text) <= config.chunking.chunk_size or _is_fact_label(header):
                candidates.append((block_text, start, end, section))
            else:
                for piece, piece_start, piece_end in _split_recursively(
                    block_text,
                    start,
                    end,
                    config.chunking.chunk_size,
                    config.chunking.chunk_overlap,
                ):
                    if piece.strip():
                        candidates.append((piece, piece_start, piece_end, section))
    else:
        for piece, start, end in _split_recursively(
            text,
            0,
            len(text),
            config.chunking.chunk_size,
            config.chunking.chunk_overlap,
        ):
            if piece.strip():
                candidates.append((piece, start, end, "body"))

    # Deduplicate identical text within one source, preserving order.
    seen: set[str] = set()
    unique: list[tuple[str, int, int, str]] = []
    for candidate in candidates:
        key = re.sub(r"\s+", " ", candidate[0]).strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(candidate)

    mixed = [
        candidate
        for candidate in unique
        if len(_scheme_names(candidate[0])) > 1
    ]
    if mixed:
        return [], "chunk contains more than one scheme; source skipped"

    chunks: list[dict[str, Any]] = []
    for index, (chunk_text, start, end, section) in enumerate(unique, start=1):
        chunks.append(
            {
                "chunk_id": f"{raw['source_id']}_{index:04d}",
                "text": chunk_text,
                "char_start": start,
                "char_end": end,
                "section": section,
                **metadata,
            }
        )
    return chunks, None


def run_chunk(config: Config | None = None) -> ChunkSummary:
    """Chunk all successful raw pages and write data/chunks/chunks.jsonl."""
    root = (config.root if config else None) or project_root()
    data_dir = root / "data"
    raw_dir = data_dir / "raw"
    manifest_path = data_dir / "manifest.json"
    output_path = data_dir / "chunks" / "chunks.jsonl"
    sources_path = root / "sources.csv"
    cfg = config or load_config()

    source_urls = {
        row["id"].strip(): row["url"].strip() for row in read_sources(sources_path)
    }
    manifest = _read_manifest(manifest_path)
    ok_ids = {entry["source_id"] for entry in manifest if entry.get("ok")}

    all_chunks: list[dict[str, Any]] = []
    skipped = 0
    raw_files = sorted(raw_dir.glob("*.json"))

    for raw_path in raw_files:
        with raw_path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        source_id = raw.get("source_id", raw_path.stem)
        if source_id not in ok_ids:
            continue

        source_url = source_urls.get(source_id) or raw.get("final_url", "")
        chunks, reason = chunk_source(raw, source_url, cfg)
        for entry in manifest:
            if entry.get("source_id") == source_id:
                entry["chunk_ok"] = reason is None
                entry["chunk_error"] = reason
        if reason:
            skipped += 1
            continue
        all_chunks.append(chunks)

    flattened = [chunk for group in all_chunks for chunk in group]
    _write_chunks(output_path, flattened)
    _write_manifest(manifest_path, manifest)
    return ChunkSummary(chunks=len(flattened), sources=len(raw_files), skipped=skipped)
