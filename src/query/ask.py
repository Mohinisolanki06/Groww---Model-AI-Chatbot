"""Orchestration for the online query path: guard, policy, retrieve, generate."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.config import Config, load_config, project_root
from src.corpus import citation_url
from src.ingest.load import read_sources
from src.prompts.refusal import refusal_text
from src.query import generate, retrieve
from src.query.guard import contains_pii
from src.query.policy import classify


@dataclass(frozen=True)
class Answer:
    """One of the three answer shapes from architecture §4.2."""

    text: str
    link: str | None
    freshness: str | None
    kind: str  # FACT | REFUSAL | EMPTY


def _source_url(root: Path, publishers: tuple[str, ...], scheme: str | None = None) -> str | None:
    """Copy an exact URL from sources.csv, never synthesize one."""
    rows = read_sources(root / "sources.csv")
    for publisher in publishers:
        for row in rows:
            if row["publisher"].strip().upper() != publisher:
                continue
            if scheme and scheme not in row["scheme"]:
                continue
            return citation_url(row)
    return None


def _refusal(reason: str, root: Path) -> Answer:
    """Build a refusal; no question text is echoed or persisted."""
    link = _source_url(root, ("AMFI", "SEBI", "AMC"))
    text = refusal_text(reason)
    if link:
        text = f"{text} {link}"
    return Answer(text=text, link=link, freshness=None, kind="REFUSAL")


def _empty(retrieval: retrieve.RetrievalResult, root: Path, scheme: str | None) -> Answer:
    """Report that the fact is absent without falling back to model memory."""
    link = retrieval.chosen_citation or _source_url(root, ("AMC",), scheme)
    text = "That fact is not in the loaded sources."
    if link:
        text = f"{text} {link}"
    return Answer(text=text, link=link, freshness=None, kind="EMPTY")


def handle(question: str, config: Config | None = None) -> Answer:
    """Turn a question into a FACT, REFUSAL, or EMPTY answer, in that order."""
    cfg = config or load_config()
    root = cfg.root or project_root()
    question = (question or "").strip()

    # 1. PII guard runs before anything is written or sent.
    if contains_pii(question):
        return _refusal("pii", root)
    if not question:
        return _refusal("empty_question", root)

    # 2. Policy check runs before retrieval or any LLM call.
    policy = classify(question)
    if policy.kind != "fact":
        return _refusal(policy.kind, root)

    # 3. Retrieve grounded chunks (and persist the retrieval record).
    result = retrieve.retrieve(question, policy.scheme, cfg)
    if result.empty:
        return _empty(result, root, policy.scheme)

    # 4-5. Generate once from chunks, then enforce citation/length/freshness.
    fact = generate.answer(question, result, cfg)
    return Answer(
        text=fact.text, link=fact.link, freshness=fact.freshness, kind="FACT"
    )
