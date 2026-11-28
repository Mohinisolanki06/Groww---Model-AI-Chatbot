"""Audit chunk coverage, store consistency, and retrieval correctness.

Writes data/audit.txt and refreshes data/retrieval/retrieval.txt.

Usage:
    py audit.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import src.query.retrieve as retrieve
from src.config import load_config, project_root

SEPARATOR = "=" * 80
LABELS = (
    "Expense ratio",
    "Exit load",
    "Minimum SIP",
    "Min. for SIP",
    "Lock-in",
    "Riskometer",
    "Benchmark",
    "Statement",
)
CHECKS: tuple[tuple[str, str | None, str, bool], ...] = (
    ("What is the expense ratio of HDFC Large Cap Direct Growth?", "HDFC Large Cap", "Expense ratio", False),
    ("What is the exit load of HDFC Large Cap?", "HDFC Large Cap", "Exit load of 1%", False),
    ("What is the minimum SIP for HDFC Mid Cap?", "HDFC Mid Cap", "Min. for SIP", False),
    ("What is the riskometer of HDFC Mid Cap?", "HDFC Mid Cap", "Very High risk", False),
    ("What is the benchmark of HDFC Flexi Cap?", "HDFC Flexi Cap", "Fund benchmark", False),
    ("What is the ELSS lock-in period?", None, "lock-in period of 3 years", False),
    ("How to download a capital-gains statement?", None, "", True),
)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _coverage(text: str, chunks: list[dict[str, Any]]) -> tuple[int, float]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted((c["char_start"], c["char_end"]) for c in chunks):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    covered = sum(end - start for start, end in merged)
    return covered, covered / len(text) if text else 0.0


def build_report(root: Path) -> str:
    data = root / "data"
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    chunks = _jsonl(data / "chunks" / "chunks.jsonl")
    embeddings = _jsonl(data / "embeddings" / "embeddings.jsonl")
    ok_ids = [entry["source_id"] for entry in manifest if entry.get("ok")]

    lines = [
        "CHUNK + RETRIEVAL AUDIT",
        f"Manifest sources: {len(manifest)} ({len(ok_ids)} ok)",
        f"Chunks: {len(chunks)}  Embeddings: {len(embeddings)}",
        f"Unique chunk ids: {len({c['chunk_id'] for c in chunks})}",
        "Chunk/embedding ids align: "
        f"{[c['chunk_id'] for c in chunks] == [e['chunk_id'] for e in embeddings]}",
        "",
        SEPARATOR,
        "SOURCE COVERAGE",
    ]
    by_source: dict[str, list[dict[str, Any]]] = {}
    for chunk in chunks:
        by_source.setdefault(chunk["source_id"], []).append(chunk)

    for source_id in ok_ids:
        raw_path = data / "raw" / f"{source_id}.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        text = str(raw.get("text", ""))
        source_chunks = by_source.get(source_id, [])
        covered, ratio = _coverage(text, source_chunks)
        lines.append(
            f"  {source_id:22} raw={len(text):5} chars  chunks={len(source_chunks):3}  "
            f"covered={covered:5} ({ratio:.0%})"
        )
        if not source_chunks:
            lines.append("    !! NO CHUNKS FOR SUCCESSFUL SOURCE")

    for entry in manifest:
        if not entry.get("ok"):
            lines.append(f"  {entry['source_id']:22} FETCH FAILED: {entry.get('error')}")

    all_text = "\n".join(str(chunk.get("text", "")) for chunk in chunks)
    lines.extend(["", SEPARATOR, "FACT LABELS PRESENT IN CHUNKS"])
    for label in LABELS:
        count = len(re.findall(re.escape(label), all_text, re.IGNORECASE))
        lines.append(f"  {label:16} {count:3}")
    lines.append("  Very High risk    " + str(len(re.findall("Very High risk", all_text, re.IGNORECASE))))

    lines.extend(
        [
            "",
            "Note: dropped raw text is limited to return-percentile headers, return",
            "calculators, returns/rankings tables, compare-similar-funds carousels,",
            "fund management/education sections, and 'Exit load, stamp duty and tax'",
            "section headers. The labelled fact rows under those headers are retained.",
            "'Riskometer' appears in the source text as",
            "'rated Very High risk'; no statement-download instructions exist in the corpus.",
            "",
            SEPARATOR,
            "RETRIEVAL CHECKS",
        ]
    )
    for question, scheme, expected, expect_empty in CHECKS:
        result = retrieve.retrieve(question, scheme)
        top = result.hits[0] if result.hits else None
        if expect_empty:
            passed = result.empty
            detail = f"empty={result.empty}, reason={result.refusal_reason}"
        else:
            passed = bool(top and expected.lower() in top.text.lower())
            detail = (
                f"top={top.chunk_id} section={top.section} text={top.text[:70]!r}"
                if top
                else f"empty={result.empty}, reason={result.refusal_reason}"
            )
        lines.append(f"  [{'PASS' if passed else 'FAIL'}] {question}")
        lines.append(f"         {detail}")

    from retrieval_check import write_text_view

    write_text_view(root)
    return "\n".join(lines) + "\n"


def main() -> int:
    cfg = load_config()
    root = cfg.root or project_root()
    report = build_report(root)
    path = root / "data" / "audit.txt"
    path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
