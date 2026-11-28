"""Grounded answer prompt contract for the configured LLM provider."""

from __future__ import annotations

from typing import Sequence

from src.query.retrieve import Hit

SYSTEM_PROMPT = (
    "You are a facts-only mutual fund FAQ assistant. Answer only from the "
    "supplied retrieved chunks. Never use model memory. Give at most three "
    "short sentences. Include exactly one URL copied verbatim from the chunks. "
    "Give no advice, no recommendation, no return figures or calculations, and "
    "no numbers that are absent from the chunks. If the chunks disagree, say the "
    "pages differ instead of reconciling them."
)


def _chunk_block(hits: Sequence[Hit]) -> str:
    parts: list[str] = []
    for index, hit in enumerate(hits, start=1):
        parts.append(
            f"[{index}] chunk_id: {hit.chunk_id}\n"
            f"publisher: {hit.publisher}\n"
            f"scheme: {hit.scheme}\n"
            f"section: {hit.section}\n"
            f"url: {hit.url}\n"
            f"text:\n{hit.text}"
        )
    return "\n\n".join(parts)


def build_messages(
    question: str, hits: Sequence[Hit], strict: bool = False
) -> list[dict[str, str]]:
    """Build the single provider request from the question and retrieved chunks."""
    instruction = (
        "Return only the answer text: at most two sentences, one URL copied "
        "from the chunks, one published fact, no advice."
        if strict
        else "Return only the answer text: at most three sentences, exactly one "
        "URL copied from the chunks, one published fact, no advice."
    )
    user = (
        f"Question: {question}\n\n"
        f"Retrieved chunks:\n{_chunk_block(hits)}\n\n"
        f"{instruction}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
