"""Grounded generation with citation, length, and freshness post-checks."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from src.config import Config
from src.prompts.answer import build_messages
from src.query.retrieve import Hit, RetrievalResult

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
FRESHNESS_RE = re.compile(
    r"Last updated from sources:\s*\d{4}-\d{2}-\d{2}\.?", re.IGNORECASE
)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
STOP_WORDS = {
    "what", "is", "are", "the", "of", "a", "for", "how", "much", "and", "to",
    "in", "on", "please", "tell", "me", "about", "does", "do", "with", "my",
}


@dataclass(frozen=True)
class GeneratedFact:
    """Final fact answer plus the fields the UI needs."""

    text: str
    link: str
    freshness: str


def _call_provider(messages: list[dict[str, str]], cfg: Config) -> str:
    """Make one call to the configured provider only."""
    provider = cfg.llm.provider.strip().lower()
    if provider != "groq":
        raise RuntimeError(
            f"Unsupported llm.provider: {cfg.llm.provider}. Only 'groq' is implemented."
        )
    try:
        from groq import Groq
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "groq is required for generation. Install it with `py -m pip install groq`."
        ) from exc

    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Set it in .env (see .env.example) to answer facts."
        )
    client = Groq(api_key=api_key)
    response = client.chat.completions.create(
        model=cfg.llm.model,
        messages=messages,
        temperature=cfg.llm.temperature,
        max_tokens=300,
    )
    return (response.choices[0].message.content or "").strip()


def _body(draft: str) -> str:
    """Remove model-supplied URLs and freshness lines from the draft body."""
    clean = FRESHNESS_RE.sub("", draft)
    clean = URL_RE.sub("", clean)
    return re.sub(r"\s+", " ", clean).strip()


def _sentences(text: str) -> list[str]:
    return [sentence for sentence in SENTENCE_RE.split(text) if sentence.strip()]


def _has_fact(sentence: str, question: str) -> bool:
    """Check that a kept sentence still carries a published fact."""
    if re.search(r"\d|₹|%", sentence):
        return True
    terms = [
        word.lower()
        for word in re.findall(r"[A-Za-z]+", question)
        if word.lower() not in STOP_WORDS
    ]
    lowered = sentence.lower()
    return any(term in lowered for term in terms)


def _chosen_for_draft(draft: str, hits: tuple[Hit, ...], fallback: Hit) -> Hit:
    """Keep a single valid draft URL; otherwise use the precedence winner."""
    urls = [url.rstrip(".,;:") for url in URL_RE.findall(draft)]
    if len(urls) == 1:
        for hit in hits:
            if hit.url == urls[0]:
                return hit
    return fallback


def _freshness(hit: Hit) -> str:
    match = re.search(r"\d{4}-\d{2}-\d{2}", hit.fetched_at)
    return match.group(0) if match else "unknown"


def answer(
    question: str, retrieval: RetrievalResult, config: Config
) -> GeneratedFact:
    """Generate and validate one fact answer from retrieved chunks."""
    if retrieval.empty or retrieval.chosen_hit is None:
        raise ValueError("Cannot generate an answer from an empty retrieval.")

    messages = build_messages(question, retrieval.hits)
    draft = _call_provider(messages, config)
    chosen = _chosen_for_draft(draft, retrieval.hits, retrieval.chosen_hit)

    body = _body(draft)
    sentences = _sentences(body)
    if len(sentences) > 3:
        if _has_fact(sentences[2], question):
            body = " ".join(sentences[:3])
        else:
            strict_draft = _call_provider(
                build_messages(question, retrieval.hits, strict=True), config
            )
            chosen = _chosen_for_draft(strict_draft, retrieval.hits, chosen)
            body = _body(strict_draft)
            strict_sentences = _sentences(body)
            if len(strict_sentences) > 3:
                body = " ".join(strict_sentences[:3])

    if not body:
        raise RuntimeError("The provider returned an empty answer.")

    freshness = _freshness(chosen)
    text = f"{body} {chosen.url} Last updated from sources: {freshness}"
    return GeneratedFact(text=text, link=chosen.url, freshness=freshness)
