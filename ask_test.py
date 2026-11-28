"""Interactive Phase 5 tester: type questions before the UI exists.

Usage:
    py ask_test.py

Type 'quit' or 'exit' to stop. This uses the real Groq-backed pipeline.
"""

from __future__ import annotations

import os

from src.config import load_config
from src.query.ask import handle


def main() -> int:
    cfg = load_config()
    if not os.environ.get("GROQ_API_KEY", "").strip():
        print("GROQ_API_KEY is empty. Add your key to .env first, then rerun.")
        return 1

    print("Facts-only. No investment advice. Type 'quit' to stop.\n")
    while True:
        try:
            question = input("Question: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            return 0
        if question.lower() in {"quit", "exit"}:
            print("Bye.")
            return 0
        if not question:
            continue

        try:
            answer = handle(question, cfg)
        except Exception as exc:  # keep the tester usable after a bad question
            print(f"\n[ERROR] {type(exc).__name__}: {exc}\n")
            continue
        print(f"\n[{answer.kind}] {answer.text}")
        if answer.link:
            print(f"link: {answer.link}")
        if answer.freshness:
            print(f"freshness: {answer.freshness}")
        print()


if __name__ == "__main__":
    raise SystemExit(main())
