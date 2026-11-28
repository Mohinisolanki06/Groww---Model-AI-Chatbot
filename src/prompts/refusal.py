"""Facts-only refusal templates. No question text is echoed into a refusal."""

from __future__ import annotations

from src.corpus import scheme_summary

REASONS = {"pii", "advice", "returns", "unknown_scheme", "empty_question"}

TEMPLATES = {
    "pii": (
        "I cannot process questions containing personal identifiers such as PAN, "
        "Aadhaar, account or folio numbers, OTP, email, or phone numbers. "
        "I only answer facts from public sources."
    ),
    "advice": (
        "I can only share published facts and cannot recommend buying, selling, "
        "holding, or switching a fund. Check the cited page before acting."
    ),
    "returns": (
        "I do not compare, rank, or calculate returns, and I cannot say which "
        "scheme will perform better. Please consult the official factsheet."
    ),
    "unknown_scheme": (
        f"This assistant covers only {scheme_summary()}. "
        "Please ask a fact about one of those schemes."
    ),
    "empty_question": "Please ask a factual question about one of the covered schemes.",
}


def refusal_text(reason: str) -> str:
    """Return the refusal sentence(s) for a policy reason."""
    if reason not in REASONS:
        raise ValueError(f"Unknown refusal reason: {reason}")
    return TEMPLATES[reason]
