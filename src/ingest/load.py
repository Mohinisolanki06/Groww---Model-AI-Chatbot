"""Phase 1: load public source pages into inspectable raw files.

This is the only phase that fetches the web. Every row in sources.csv produces
one manifest entry. Successful fetches also produce data/raw/<source_id>.json.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from src.config import Config, project_root

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
TRACKING_KEYS = {"gad_source", "opi", "sa", "ved", "usg", "sqi"}
TRACKING_PREFIXES = ("utm_",)
NOISE_TAGS = ("script", "style", "noscript", "iframe", "svg", "form")
NOISE_CONTAINERS = ("nav", "footer", "aside", "header")
NOISE_PATTERN = re.compile(
    r"cookie|consent|banner|carousel|related|navigation|footer|header|"
    r"sidebar|advert|popup|modal|overlay",
    re.IGNORECASE,
)
MIN_TEXT_LENGTH = 100
START_MARKER = "<!-- LOAD_STATUS_START -->"
END_MARKER = "<!-- LOAD_STATUS_END -->"


@dataclass
class LoadSummary:
    """Result of one load run."""

    ok: int
    failed: int
    entries: list[dict[str, Any]]


def utc_now() -> str:
    """Return the current UTC time as an ISO-8601 string ending in Z."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_url(raw_url: str) -> str:
    """Unwrap Google redirects and drop tracking parameters."""
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("empty URL")

    parsed = urlparse(url)
    if parsed.netloc.lower() in {"google.com", "www.google.com"} and parsed.path.rstrip(
        "/"
    ) == "/url":
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        target = query.get("q") or query.get("url")
        if target:
            return normalize_url(target)

    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith(TRACKING_PREFIXES)
        and key.lower() not in TRACKING_KEYS
    ]
    return urlunparse(
        (parsed.scheme, parsed.netloc, parsed.path, "", urlencode(kept), "")
    )


def fetch_page(url: str, timeout: int = 25) -> tuple[int, str, str]:
    """Fetch a URL and return (http_status, final_url, html)."""
    response = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
        timeout=timeout,
        allow_redirects=True,
    )
    status = int(response.status_code)
    if status >= 400:
        return status, response.url, ""
    if not response.encoding:
        response.encoding = response.apparent_encoding
    return status, response.url, response.text


def extract_text(html: str) -> str:
    """Extract readable main text, dropping navigation and cookie noise."""
    soup = BeautifulSoup(html, "lxml")

    for tag in soup(list(NOISE_TAGS)):
        tag.decompose()
    for tag in soup.find_all(NOISE_CONTAINERS):
        tag.decompose()
    for attribute in ("class", "id"):
        for tag in soup.find_all(attrs={attribute: NOISE_PATTERN}):
            tag.decompose()

    main = soup.find("main") or soup.find("article") or soup.body or soup
    raw_text = main.get_text("\n", strip=True)

    lines: list[str] = []
    for line in raw_text.splitlines():
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def read_sources(path: Path) -> list[dict[str, str]]:
    """Read sources.csv and return its rows."""
    if not path.is_file():
        raise FileNotFoundError(f"Source list not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"id", "url", "publisher", "scheme", "fact_covered", "fetched_at"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"sources.csv is missing columns: {sorted(missing)}")
        return [dict(row) for row in reader if (row.get("url") or "").strip()]


def write_sources(path: Path, rows: Iterable[Mapping[str, str]]) -> None:
    """Rewrite sources.csv with the same headers and refreshed fetch dates."""
    rows = list(rows)
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_raw(path: Path, record: Mapping[str, Any]) -> None:
    """Write one raw-page JSON file, overwriting any previous version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def write_manifest(path: Path, entries: Iterable[Mapping[str, Any]]) -> None:
    """Write the manifest of every source attempted in this run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(list(entries), handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _markdown_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|")


def update_readme_failures(readme_path: Path, entries: Iterable[Mapping[str, Any]]) -> None:
    """Replace the marked README section with this run's fetch failures."""
    if not readme_path.is_file():
        return

    failed = [entry for entry in entries if not entry["ok"]]
    lines = [f"_Last load: {utc_now()}_", ""]
    if failed:
        lines.append("| source_id | URL | status | error |")
        lines.append("| --- | --- | --- | --- |")
        for entry in failed:
            lines.append(
                "| {source_id} | {url} | {status} | {error} |".format(
                    source_id=_markdown_cell(entry["source_id"]),
                    url=_markdown_cell(entry["final_url"]),
                    status=_markdown_cell(entry.get("http_status") or "-"),
                    error=_markdown_cell(entry.get("error") or "unknown error"),
                )
            )
    else:
        lines.append("_No fetch failures in the last run._")

    content = readme_path.read_text(encoding="utf-8")
    if START_MARKER not in content or END_MARKER not in content:
        return
    before, remainder = content.split(START_MARKER, 1)
    _, after = remainder.split(END_MARKER, 1)
    replacement = "\n".join(lines)
    readme_path.write_text(
        f"{before}{START_MARKER}\n{replacement}\n{END_MARKER}{after}",
        encoding="utf-8",
    )


def _failure_entry(
    source_id: str,
    requested_url: str,
    final_url: str,
    status: int | None,
    error: str,
    timestamp: str,
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "requested_url": requested_url,
        "final_url": final_url,
        "http_status": status,
        "fetched_at": timestamp,
        "ok": False,
        "error": error,
    }


def run_load(
    config: Config | None = None,
    sources_path: Path | None = None,
) -> LoadSummary:
    """Fetch every configured source and write raw files plus the manifest."""
    root = (config.root if config else None) or project_root()
    data_dir = root / "data"
    raw_dir = data_dir / "raw"
    manifest_path = data_dir / "manifest.json"
    sources_file = sources_path or root / "sources.csv"
    readme_path = root / "README.md"

    source_rows = read_sources(sources_file)
    entries: list[dict[str, Any]] = []
    fetched_dates: dict[str, str] = {}

    for row in source_rows:
        source_id = (row.get("id") or "").strip()
        requested_url = (row.get("url") or "").strip()
        timestamp = utc_now()
        raw_path = raw_dir / f"{source_id}.json"

        if not source_id:
            entries.append(
                _failure_entry(
                    source_id or "<missing-id>",
                    requested_url,
                    requested_url,
                    None,
                    "missing source id",
                    timestamp,
                )
            )
            continue

        try:
            url = normalize_url(requested_url)
        except ValueError as exc:
            entries.append(
                _failure_entry(
                    source_id, requested_url, requested_url, None, str(exc), timestamp
                )
            )
            raw_path.unlink(missing_ok=True)
            continue

        try:
            status, final_url, html = fetch_page(url)
        except requests.RequestException as exc:
            entries.append(
                _failure_entry(
                    source_id,
                    requested_url,
                    url,
                    None,
                    f"{type(exc).__name__}: {exc}",
                    timestamp,
                )
            )
            raw_path.unlink(missing_ok=True)
            continue

        if status >= 400:
            entries.append(
                _failure_entry(
                    source_id,
                    requested_url,
                    final_url,
                    status,
                    f"HTTP {status}",
                    timestamp,
                )
            )
            raw_path.unlink(missing_ok=True)
            continue

        text = extract_text(html)
        if len(text) < MIN_TEXT_LENGTH:
            entries.append(
                _failure_entry(
                    source_id,
                    requested_url,
                    final_url,
                    status,
                    f"extracted text too short ({len(text)} chars); "
                    "page may be JS-rendered or blocked",
                    timestamp,
                )
            )
            raw_path.unlink(missing_ok=True)
            continue

        record = {
            "source_id": source_id,
            "requested_url": requested_url,
            "final_url": final_url,
            "publisher": (row.get("publisher") or "").strip(),
            "scheme": (row.get("scheme") or "").strip(),
            "http_status": status,
            "fetched_at": timestamp,
            "text": text,
        }
        write_raw(raw_path, record)
        fetched_dates[source_id] = timestamp
        entries.append(
            {
                "source_id": source_id,
                "requested_url": requested_url,
                "final_url": final_url,
                "http_status": status,
                "fetched_at": timestamp,
                "ok": True,
                "error": None,
            }
        )

    write_manifest(manifest_path, entries)
    update_readme_failures(readme_path, entries)

    updated_rows = []
    for row in source_rows:
        row = dict(row)
        source_id = (row.get("id") or "").strip()
        if source_id in fetched_dates:
            row["fetched_at"] = fetched_dates[source_id]
        updated_rows.append(row)
    write_sources(sources_file, updated_rows)

    ok = sum(1 for entry in entries if entry["ok"])
    return LoadSummary(ok=ok, failed=len(entries) - ok, entries=entries)
