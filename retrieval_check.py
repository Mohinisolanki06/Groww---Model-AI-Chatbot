"""Print retrieval hits for a question without calling the LLM.

Every run also rewrites data/retrieval/retrieval.txt, a readable view of all
stored retrieval records.

Usage:
    py retrieval_check.py "What is the ELSS lock-in period?"
    py retrieval_check.py "expense ratio" --scheme "HDFC Large Cap"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

import src.query.retrieve as retrieve
from src.config import load_config, project_root

SEPARATOR = "=" * 80


def _chunk_texts(root: Path) -> dict[str, str]:
    path = root / "data" / "chunks" / "chunks.jsonl"
    if not path.is_file():
        return {}
    texts: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                chunk = json.loads(line)
                texts[str(chunk.get("chunk_id"))] = str(chunk.get("text", ""))
    return texts


def write_text_view(root: Path) -> Path:
    """Render all retrieval JSON records into one human-readable text file."""
    directory = root / "data" / "retrieval"
    output = directory / "retrieval.txt"
    texts = _chunk_texts(root)
    records = []
    for path in sorted(directory.glob("q*.json")):
        with path.open("r", encoding="utf-8") as handle:
            records.append(json.load(handle))

    lines = [
        "RETRIEVAL RECORDS (human-readable view)",
        "Source of truth: data/retrieval/q*.json",
        f"Total records: {len(records)}",
        "",
    ]
    for record in records:
        lines.extend(
            [
                SEPARATOR,
                f"query_id: {record.get('query_id')}",
                f"query: {record.get('query')}",
                f"filter_scheme: {record.get('filter_scheme')}",
                f"model: {record.get('model')}",
                f"refusal_reason: {record.get('refusal_reason')}",
                f"chosen_citation: {record.get('chosen_citation')}",
                f"hits: {len(record.get('hits', []))}",
            ]
        )
        for index, hit in enumerate(record.get("hits", []), start=1):
            chunk_id = hit.get("chunk_id", "")
            lines.extend(
                [
                    f"  [{index}] chunk_id: {chunk_id}",
                    f"       score: {hit.get('score')}",
                    f"       url: {hit.get('url')}",
                    f"       text: {texts.get(chunk_id, '')[:200]!r}",
                ]
            )
        lines.append("")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Test Phase 5 retrieval only.")
    parser.add_argument("question", nargs="+", help="Question to retrieve for")
    parser.add_argument("--scheme", default=None, help="Optional scheme filter")
    args = parser.parse_args(argv)

    cfg = load_config()
    root = cfg.root or project_root()
    question = " ".join(args.question)
    result = retrieve.retrieve(question, args.scheme, cfg)

    print(f"Question: {question}")
    print(f"Filter: {args.scheme}")
    print(f"Empty: {result.empty}  Reason: {result.refusal_reason}")
    print(f"Record: {result.record_path}")
    for index, hit in enumerate(result.hits, start=1):
        print(f"{index}. {hit.chunk_id}  score={hit.score:.4f}  "
              f"scheme={hit.scheme}  section={hit.section}")
        print(f"   url: {hit.url}")
        print(f"   text: {hit.text[:160]!r}")
    print(f"Chosen citation: {result.chosen_citation}")
    print(f"Text view: {write_text_view(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
