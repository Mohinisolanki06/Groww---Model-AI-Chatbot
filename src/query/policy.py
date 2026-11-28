"""Policy gate: decide whether a question may receive a fact answer."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.corpus import resolve_scheme

RETURNS_RE = re.compile(
    r"\b(?:returns?|cagr|annualised|annualized|ranking|rankings|rank|"
    r"how much (?:will|would|can) i (?:make|earn|get)|performance|performed|"
    r"outperform|best performing)\b",
    re.IGNORECASE,
)

ADVICE_RE = re.compile(
    r"\b(?:should|shall|would)\s+i\b|\b(?:buy|sell|hold|switch|subscribe|redeem)\b|"
    r"\b(?:recommend|recommendation|suggest|advice|advise|suitable|safe|portfolio|"
    r"goal planning|tax advice|better|best|which fund)\b",
    re.IGNORECASE,
)

OTHER_FUND_RE = re.compile(
    r"\b(?:sbi|icici|axis|kotak|uti|dsp|nippon|franklin|aditya birla|mirae|"
    r"tata|idfc|invesco|principal|mahindra)\b.{0,40}\b(?:fund|scheme|plan)\b|"
    r"\b(?:fund|scheme|plan)\b.{0,40}\b(?:sbi|icici|axis|kotak|uti|dsp|nippon|"
    r"franklin|aditya birla|mirae|tata|idfc|invesco|principal|mahindra)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Policy:
    """Outcome of the pre-retrieval policy check."""

    kind: str  # fact | advice | returns | unknown_scheme
    scheme: str | None
    reason: str | None


def _names_other_scheme(question: str, resolved: str | None) -> bool:
    """Return True for a scheme-shaped name outside the five in-scope ones."""
    if resolved is None and re.search(r"\bhdfc\b", question, re.IGNORECASE):
        return True
    return bool(OTHER_FUND_RE.search(question))


def classify(question: str) -> Policy:
    """Classify a safe question before retrieval or any LLM call."""
    scheme = resolve_scheme(question)
    if RETURNS_RE.search(question):
        return Policy("returns", scheme, "returns")
    if ADVICE_RE.search(question):
        return Policy("advice", scheme, "advice")
    if _names_other_scheme(question, scheme):
        return Policy("unknown_scheme", None, "unknown_scheme")
    return Policy("fact", scheme, None)
