"""PII guard for Phase 5.

Only identifier *kinds* are returned. The matched value is never returned,
logged, persisted, or passed to a later stage.
"""

from __future__ import annotations

import re

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pan", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("aadhaar", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("phone", re.compile(r"(?:\+?91[\s-]?)?\b[6-9]\d{9}\b")),
    ("otp", re.compile(r"\botp\b|\bone[- ]time\s+password\b", re.IGNORECASE)),
    (
        "account",
        re.compile(
            r"\b(?:account|acct|a/c|folio)\s*(?:no\.?|number|#|:)?\s*\d[\d/-]{3,}\b",
            re.IGNORECASE,
        ),
    ),
)


def pii_kinds(question: str) -> tuple[str, ...]:
    """Return the kinds of identifiers found, without the matched text."""
    return tuple(kind for kind, pattern in PATTERNS if pattern.search(question))


def contains_pii(question: str) -> bool:
    """Return True when the question contains any personal identifier."""
    return bool(pii_kinds(question))
