"""Scheme aliases, citation helpers, and publisher precedence.

These helpers are shared by ingestion and query phases. They contain no
network or LLM logic.
"""

from __future__ import annotations

from typing import Any, Mapping

CANONICAL_SCHEMES: tuple[str, ...] = (
    "HDFC Flexi Cap",
    "HDFC Large Cap",
    "HDFC ELSS Tax Saver",
    "HDFC Mid Cap",
)

# Short names and legacy labels from the brief, mapped to canonical values.
SCHEME_ALIASES: dict[str, str] = {
    "hdfc flexi cap": "HDFC Flexi Cap",
    "hdfc flexicap": "HDFC Flexi Cap",
    "hdfc equity fund": "HDFC Flexi Cap",
    "hdfc equity": "HDFC Flexi Cap",
    "hdfc large cap": "HDFC Large Cap",
    "hdfc largecap": "HDFC Large Cap",
    "hdfc elss": "HDFC ELSS Tax Saver",
    "hdfc elss tax saver": "HDFC ELSS Tax Saver",
    "elss": "HDFC ELSS Tax Saver",
    "tax saver": "HDFC ELSS Tax Saver",
    "hdfc mid cap": "HDFC Mid Cap",
    "hdfc midcap": "HDFC Mid Cap",
}

_PRECEDENCE: dict[str, int] = {
    "hdfc amc": 0,
    "hdfcfund": 0,
    "amc": 0,
    "factsheet": 0,
    "sid": 0,
    "kim": 0,
    "sebi": 1,
    "amfi": 1,
    "groww": 2,
}


def resolve_scheme(text: str) -> str | None:
    """Return a canonical scheme name if the text names an in-scope scheme."""
    lowered = text.lower()
    for alias, canonical in SCHEME_ALIASES.items():
        if alias in lowered:
            return canonical
    return None


def publisher_precedence(publisher: str | None) -> int:
    """Lower numbers are preferred citations (AMC/factsheet > SEBI/AMFI > Groww)."""
    if not publisher:
        return 99
    return _PRECEDENCE.get(publisher.strip().lower(), 99)


def citation_url(source: Mapping[str, Any]) -> str:
    """Copy the exact URL from a source row; never synthesize a link."""
    return str(source["url"]).strip()


def scheme_summary() -> str:
    """Return the short scheme list used in refusals and the UI welcome line."""
    return ", ".join(CANONICAL_SCHEMES)
