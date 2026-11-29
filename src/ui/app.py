"""Tiny single-screen Streamlit UI for the Phase 5 query pipeline."""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Streamlit runs this file as a standalone script, so the project root is not
# necessarily on sys.path. Add it before importing the shared query pipeline.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from src.config import project_root
from src.corpus import citation_url
from src.ingest.load import read_sources
from src.query.ask import Answer, handle

ASSISTANT_NAME = "Groww Mutual Fund FAQ Assistant"
SCOPE_PAGES: tuple[str, ...] = (
    "HDFC Flexi Cap Fund Direct",
    "HDFC Large Cap Fund Direct Growth",
    "HDFC Flexi Cap / HDFC Equity Fund Direct Growth",
    "HDFC ELSS Tax Saver Fund Direct Plan Growth",
    "HDFC Mid Cap Fund Direct Growth",
)
EXAMPLES: tuple[str, ...] = (
    "Expense ratio of HDFC Large Cap Direct Growth?",
    "ELSS lock-in?",
    "How to download a capital-gains statement?",
)
NOTE = "Facts-only. No investment advice."
DISCLAIMER = (
    "Facts-only. No investment advice. Answers are short extracts from public "
    "AMC, AMFI, SEBI, and listed scheme pages, with one source link. They are "
    "not a recommendation to buy, sell, or hold any scheme. Check the cited "
    "page before acting. Mutual fund investments are subject to market risks."
)
WELCOME = (
    f"Welcome to the {ASSISTANT_NAME}. In scope are five scheme pages from the "
    f"brief: {', '.join(SCOPE_PAGES)}."
)

URL_RE = re.compile(r"https?://\S+")
FRESHNESS_RE = re.compile(
    r"Last updated from sources:\s*\d{4}-\d{2}-\d{2}\.?", re.IGNORECASE
)


def _mark_submitted() -> None:
    """Treat Enter in the question box the same as clicking Submit."""
    st.session_state["submitted"] = True


def _source_label(url: str, root: Path) -> str:
    """Use publisher/scheme from sources.csv for the one visible anchor."""
    for row in read_sources(root / "sources.csv"):
        if citation_url(row).strip() != url.strip():
            continue
        publisher = row["publisher"].strip()
        scheme = row["scheme"].strip()
        return f"{publisher} — {scheme}" if scheme else publisher
    return "Source"


def _render_answer(answer: Answer, root: Path) -> None:
    """Render the three answer shapes without restating raw URLs."""
    body = FRESHNESS_RE.sub("", answer.text)
    body = URL_RE.sub("", body)
    body = re.sub(r"\s+", " ", body).strip()

    # The pipeline owns the single vetted citation; never discover links in text.
    link = answer.link

    st.subheader("Answer")
    if body:
        st.write(body)
    if link:
        st.markdown(f"[{_source_label(link, root)}]({link})")

    freshness = answer.freshness
    if not freshness:
        match = FRESHNESS_RE.search(answer.text)
        freshness = match.group(0).split(":", 1)[1].strip().rstrip(".") if match else None
    if freshness:
        st.caption(f"Last updated from sources: {freshness}")


def main() -> int:
    """Render one screen and call the shared query pipeline on submit."""
    st.set_page_config(page_title=ASSISTANT_NAME, page_icon=None, layout="centered")
    st.title(ASSISTANT_NAME)
    st.write(WELCOME)
    st.markdown(f"**{NOTE}**")

    st.write("Try an example:")
    for index, example in enumerate(EXAMPLES):
        if st.button(example, key=f"example_{index}"):
            st.session_state["question"] = example
            st.session_state["submitted"] = True

    st.text_input(
        "Ask a factual question", key="question", on_change=_mark_submitted
    )
    example_submitted = st.session_state.pop("submitted", False)
    submitted = st.button("Submit", key="submit")
    if submitted or example_submitted:
        question = st.session_state.get("question", "").strip()
        if question:
            try:
                answer = handle(question)
            except Exception as exc:  # do not echo the question in an error
                st.error(str(exc))
            else:
                _render_answer(answer, project_root())

    with st.expander("Disclaimer"):
        st.write(DISCLAIMER)
    return 0


if __name__ == "__main__":
    main()
