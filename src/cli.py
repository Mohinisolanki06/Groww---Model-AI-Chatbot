"""CLI entry point: python -m src.cli <phase>."""

from __future__ import annotations

import argparse
from typing import Sequence

from src.config import load_config

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="src.cli",
        description="Groww Mutual Fund FAQ Assistant phase runner.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("load", help="Phase 1: fetch public sources into data/raw")
    subparsers.add_parser("chunk", help="Phase 2: write data/chunks/chunks.jsonl")
    subparsers.add_parser("embed", help="Phase 3: write data/embeddings/embeddings.jsonl")
    subparsers.add_parser("index", help="Phase 4: write data/chroma")
    subparsers.add_parser(
        "inspect", help="Write data/chunks_embeddings.txt (chunks + vectors)"
    )

    ask_parser = subparsers.add_parser("ask", help="Phase 5: answer one question")
    ask_parser.add_argument("question", nargs="+", help="Question to ask the assistant")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "load":
        from src.ingest.load import run_load

        summary = run_load(load_config())
        print(f"Load complete: {summary.ok} ok, {summary.failed} failed")
        for entry in summary.entries:
            status = "OK" if entry["ok"] else "FAIL"
            detail = entry.get("error") or entry.get("final_url", "")
            print(f"  [{status}] {entry['source_id']}: {detail}")
        return 0

    if args.command == "chunk":
        from src.ingest.chunk import run_chunk

        summary = run_chunk(load_config())
        print(
            f"Chunk complete: {summary.chunks} chunks from "
            f"{summary.sources} raw files; {summary.skipped} sources skipped"
        )
        return 0

    if args.command == "embed":
        from src.ingest.embed import run_embed

        summary = run_embed(load_config())
        print(
            f"Embed complete: {summary.records} records, "
            f"model={summary.model}, dimension={summary.dimension}"
        )
        return 0

    if args.command == "index":
        from src.ingest.index import run_index

        summary = run_index(load_config())
        print(
            f"Index complete: {summary.records} records in "
            f"'{summary.collection}' at {summary.persist_directory} "
            f"(distance={summary.distance}, model={summary.model})"
        )
        return 0

    if args.command == "inspect":
        from src.inspect import run_inspect

        summary = run_inspect(load_config())
        print(
            f"Inspect complete: {summary.records} records written to "
            f"{summary.path}"
        )
        return 0

    if args.command == "ask":
        from src.query.ask import handle

        answer = handle(" ".join(args.question))
        print(answer.text)
        return 0

    raise AssertionError(f"Unhandled command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
