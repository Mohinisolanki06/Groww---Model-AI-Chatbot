# Product Requirements Document

**Product:** Groww Mutual Fund FAQ Assistant (class demo)
**Type:** Working RAG prototype — facts only, no investment advice
**Status:** Draft for build
**Source of requirements:** Class brief "Mutual Fund FAQs (Facts-Only Q&A)" for Groww. The workspace copy at `Docs/Promblem Statement.txt` was empty at the time of writing, so the brief and source URLs were recovered from the accompanying `Project Statement` / `Project Stetement Edited` / `URL Link` documents.

---

## 1. Summary

Build a small FAQ assistant that answers factual questions about a fixed set of mutual fund schemes using **only official public web pages**. Every answer is short, grounded in the local retrieval corpus, and carries exactly one source link. The assistant refuses advice, return comparisons, and requests involving personal data.

The prototype exists to **demonstrate RAG stage by stage**: loading, chunking, embedding, indexing, retrieval, policy check, and generation must each produce inspectable on-disk artifacts. Model, embedding, chunking, and vector-store choices live in configuration so the demo can be changed without rewriting the pipeline.

## 2. Problem

Retail users and support/content teams repeatedly look up the same scheme facts — expense ratio, exit load, minimum SIP, ELSS lock-in, riskometer, benchmark, and how to download statements. Those facts are scattered across Groww scheme pages, AMC pages, and regulator/industry sites, and answers drift when people paraphrase them or mix facts with opinion.

This assistant returns one cited fact or a polite refusal. It does not recommend buy/sell/hold and does not rank schemes by returns.

## 3. Users

| User | Job to be done |
| --- | --- |
| Retail investor comparing the listed schemes | Look up one scheme fact and open the source page that supports it. |
| Support or content teammate | Answer a repetitive mutual-fund question consistently, with a citation, without drafting advice. |
| Class reviewer / evaluator | Trace an answer back through the stored raw page, chunk, retrieval hit, and citation. |

Out of scope as users: advisors seeking portfolio construction, and anyone providing personal identifiers.

## 4. Goals

1. Answer the exact fact asked from the stored corpus, in **at most three sentences**.
2. Attach **exactly one citation URL** that a reviewer can open and match to the answer.
3. Refuse advice, performance comparison, and personal-data requests with a fixed, polite pattern plus one educational link.
4. Persist every RAG stage so a reviewer can inspect raw pages, chunks, embeddings metadata, retrieval hits, and final answers.
5. Keep embedding model, vector database, LLM provider/model, chunking, and retrieval settings in config/environment, not hardcoded in pipeline logic.

## 5. Non-goals

- Investment advice, suitability, asset allocation, or "which fund is better."
- Computing, ranking, or narrating returns, CAGR, or rolling performance. If asked, link to the official factsheet already in the corpus.
- Scraping app backends, logged-in screens, or any page behind authentication.
- Using third-party blogs, forums, news commentary, or social posts as sources.
- Accepting, storing, or echoing PII.
- User accounts, cross-device chat history, production support tooling, or multi-AMC coverage beyond the schemes in this PRD.
- Fine-tuning. Retrieval is the only knowledge path (RAG only).

## 6. Scope

### 6.1 Product and schemes

The brief selects **Groww** as the product context. The corpus covers the five scheme pages in the brief; Google redirect wrappers and tracking parameters are stripped before fetching and before citation. The mislabeled "HOFC" in the brief is treated as HDFC.

| # | Role in the brief | Scheme | Canonical page to load |
| --- | --- | --- | --- |
| 1 | AMC / scheme overview | HDFC Flexi Cap Fund Direct | `https://www.hdfcfund.com/explore/mutual-funds/hdfc-flexi-cap-fund/direct` |
| 2 | Large cap | HDFC Large Cap Fund Direct Growth | `https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth` |
| 3 | Flexi cap (legacy Groww slug: HDFC Equity Fund) | HDFC Flexi Cap / HDFC Equity Fund Direct Growth | `https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth` |
| 4 | ELSS tax saver | HDFC ELSS Tax Saver Fund Direct Plan Growth | `https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth` |
| 5 | Mid cap | HDFC Mid Cap Fund Direct Growth | `https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth` |

Groww pages are in scope because the brief names them as scrape targets. They are distributor fact pages, not a substitute for the AMC. Where a fact is also published by HDFC AMC, AMFI, or SEBI, **prefer the AMC/AMFI/SEBI page as the citation** when both are in the corpus.

### 6.2 Additional official pages

Add public pages from HDFC AMC, AMFI, SEBI, and official factsheet/SID/KIM hosts to reach **15–25 sources**. Use them to cover facts the scheme cards do not state cleanly:

- Expense ratio, exit load, minimum SIP, riskometer, and benchmark per scheme, from the AMC scheme page or latest factsheet.
- ELSS lock-in from the AMC page plus a SEBI or AMFI investor-education page.
- Public, official instructions for downloading account and capital-gains statements.
- AMFI scheme-detail or NAV disclosure pages where a stable public URL exists.
- One SEBI/AMFI "investor education / no advice" page used as the citation inside refusals.

Tracking parameters (`utm_*`, `gad_source`, `opi`, `sa`, `ved`, `usg`) are dropped before fetch and citation. Record every URL in `sources.csv` or `sources.md` with `id`, `url`, `publisher` (`AMC | AMFI | SEBI | Groww`), `scheme`, `fact_covered`, and `fetched_at`.

### 6.3 Questions that must be answered

Factual patterns, each grounded in a retrieved chunk:

- Expense ratio, exit load, minimum SIP, riskometer, or benchmark of a named in-scope scheme.
- Lock-in for the ELSS scheme.
- How to download a capital-gains or account statement, using only steps present on an official retrieved page.

### 6.4 Questions that must be refused

- Buy, sell, hold, switch, or "should I invest?"
- "Which is better," portfolio fit, goal planning, or tax advice beyond restating the published lock-in fact.
- Returns, "how much will I make," ranking, or any computed comparison.
- Anything containing or requesting PAN, Aadhaar, account/folio number, OTP, email, or phone number.

Refusal shape: one or two sentences in a facts-only tone, no alternative fund suggestion, plus one educational or factsheet link from the corpus.

## 7. User experience

A tiny single-screen UI:

- Welcome line naming the assistant and the five schemes in scope.
- Three clickable example questions, e.g. "Expense ratio of HDFC Large Cap Direct Growth?", "ELSS lock-in?", "How to download a capital-gains statement?"
- Persistent note: **Facts-only. No investment advice.**
- One text input and a submit control.
- Answer region: at most three sentences, one visible source link (anchor text = publisher/scheme or page title), and a line `Last updated from sources: YYYY-MM-DD` using the fetch date of the cited document.
- Refusals use the same region so the citation rule still holds.
- Empty retrieval: say the fact is not in the loaded sources, and link to the AMC scheme page when the scheme is recognized. Do **not** fill the gap from model memory.

No login, no chat sidebar, no charts, and no return numbers rendered even if source HTML contains them. If a retrieved chunk is only a returns table, answer with the factsheet link instead of quoting figures.

## 8. Answer contract

| Rule | Requirement |
| --- | --- |
| Length | At most 3 sentences. |
| Citation | Exactly one URL from the corpus, taken from a retrieved chunk — never a model-invented link. |
| Freshness | `Last updated from sources: YYYY-MM-DD` from the fetch date stored on the cited document. |
| Grounding | The fact must appear in the retrieved chunk text. If chunks disagree, cite the AMC/AMFI/SEBI page and say the pages differ; do not invent a reconciliation. |
| Tone | Neutral and specific. No superlatives such as "best", "safe", or "high return". |
| Advice | Refuse. No soft recommendation after a fact. |
| Performance | Do not compute or restate returns; link the official factsheet. |
| PII | If input matches PAN/Aadhaar/account/folio/OTP/email/phone patterns, refuse and do not write the matched value into logs, vector metadata, or sample files. |
| Unknown scheme | Say the assistant covers only the five named schemes and list their short names. |

Skills demonstrated: **W1** — identify the exact fact, then answer or refuse; **W2** — short, polite, instruction-following prompts and refusals; **W3** — small-corpus RAG with accurate citations from AMC/SEBI/AMFI and the listed Groww pages.

## 9. System design

```text
public pages
  -> 1. load (raw store + manifest)
  -> 2. chunk (chunk store)
  -> 3. embed (embedding store)
  -> 4. Chroma index
  -> query embed (same model)
  -> retrieve
  -> policy check (answer vs refuse)
  -> LLM draft
  -> citation + freshness line
  -> UI
```

Each stage writes files under a local `data/` directory so the demo can show the stage without opening the vector database alone.

| Stage | What is stored | Artifact |
| --- | --- | --- |
| Load | Raw text plus fetch metadata per URL | `data/raw/<source_id>.json`, `data/manifest.json` |
| Chunk | Chunk text, source id, URL, scheme, section, offsets | `data/chunks/chunks.jsonl` |
| Embed | Chunk id, model name, dimension, vector (or id/model/dim/checksum if vectors live only in Chroma) | `data/embeddings/embeddings.jsonl` |
| Index | Chroma collection populated from stage 3 | `data/chroma/` |
| Retrieve | Per sample question: query, top-k chunk ids, scores, chosen citation | `data/retrieval/<query_id>.json` |
| Answer | Final text, refusal flag, citation URL, freshness date, model id | `samples/qa.md` |

### 9.1 Phase 1 — Data loading

- Fetch the source list with a normal browser-like User-Agent. Save HTTP status, final URL after redirects, `fetched_at`, and extracted main text.
- Drop nav, footer, cookie banners, and unrelated scheme carousels when the extractor can isolate the scheme fact block. Keep expense ratio, exit load, SIP, lock-in, riskometer, benchmark, and statement-instruction sections even when outside the hero card.
- Record failed fetches in the manifest and exclude them from chunking. List any failed URL in the README.
- Re-running load overwrites raw files for the same source id and refreshes `fetched_at`; it must not append duplicate documents.

### 9.2 Phase 2 — Chunking

Default strategy for this corpus: **structure-first**, splitting on headings and labeled fact rows so one fact row is never split across chunks. Fallback for pages without headings: recursive character chunks of ~800 characters with ~120 characters overlap.

Every chunk carries `source_id`, `url`, `publisher`, `scheme`, `section`, `fetched_at`. A chunk that mixes two schemes is a defect. Record the chosen strategy in config and chunk metadata.

### 9.3 Phase 3 — Embedding

- Model: `sentence-transformers/all-MiniLM-L6-v2`, read from config for both ingestion and query embedding.
- A mismatch between index model and query model fails the run with an explicit error.
- Store the model name and dimension with the collection so changing config forces a re-index rather than a silent mixed index.

### 9.4 Phase 4 — Vector database

- Engine: Chroma, persisted on disk. Collection name, persist directory, and distance metric come from config.
- Metadata filters at query time: `scheme` when the question names a scheme; no filter for statement-download or general ELSS questions.

### 9.5 Retrieval and generation

- Embed the user question with the ingestion model; retrieve top-k (config, default 4).
- Run the answer-vs-refuse check **before** generation. Advice, returns, and PII requests use the refusal template, not a "helpfully answer" prompt.
- LLM provider is selected in config; **Groq** is the default. API keys come only from the environment. Model id is read from `LLM_MODEL` (brief value `qwen/qwen3.8-27b`); a missing variable fails with a clear message. Supported switches: Groq, Gemini, OpenAI, Anthropic, Mistral. Only the configured provider is called.
- Keep temperature low. The prompt forbids unstated numbers, extra links, and advice.
- Post-check: if the draft has more than one URL or a URL absent from the retrieved set, replace the citation with the top retrieved chunk's URL and drop the others. If the draft exceeds three sentences, truncate to three only when the third still contains the fact; otherwise regenerate once with a stricter instruction.

## 10. Configuration

`config.yaml` (or equivalent) holds non-secret settings; secrets stay in a gitignored `.env`.

```yaml
embedding:
  model: sentence-transformers/all-MiniLM-L6-v2
vector_store:
  provider: chroma
  persist_directory: data/chroma
  collection: groww_mf_facts
retrieval:
  top_k: 4
chunking:
  strategy: structure_first   # structure_first | recursive
  chunk_size: 800
  chunk_overlap: 120
llm:
  provider: groq               # groq | gemini | openai | anthropic | mistral
  model_env: LLM_MODEL
```

`.env.example` (no real keys):

```text
GROQ_API_KEY=
LLM_MODEL=qwen/qwen3.8-27b
# optional, used only when llm.provider changes
GEMINI_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
MISTRAL_API_KEY=
```

Changing `embedding.model` or `vector_store.provider` is a config edit plus a re-run of embed and index. Application code reads these keys; it does not branch on buried constants.

## 11. Safety and compliance

- Public sources only. No screenshots of an app backend, no third-party blogs.
- No PII ingested, logged, or echoed; matching input is refused without persisting the raw match.
- No performance claims and no return math.
- Disclaimer shown in the UI and copied verbatim into the README and sample Q&A header:

  > Facts-only. No investment advice. Answers are short extracts from public AMC, AMFI, SEBI, and listed scheme pages, with one source link. They are not a recommendation to buy, sell, or hold any scheme. Check the cited page before acting. Mutual fund investments are subject to market risks.

- The assistant does not claim regulatory approval; it presents itself as a demo over a frozen public corpus.

## 12. Deliverables

| Deliverable | Acceptance |
| --- | --- |
| Working prototype | Local app (or notebook) running load → answer. If hosting isn't possible, a demo video of at most 3 minutes showing one factual answer, one refusal, and the stored stage files. |
| Source list | `sources.csv` or `sources.md` with 15–25 URLs, publisher, scheme, and fetch date. |
| README | Setup, env vars, how to run each phase, scope, and known limits. |
| Sample Q&A | 5–10 queries with the assistant's answer, single link, and refusal flag; include at least two refusals (advice and returns). |
| Disclaimer | The snippet in §11, shown in the UI. |
| Stage stores | `data/raw`, `data/chunks`, embedding record, Chroma persist directory, and at least the sample retrieval JSON files. |

## 13. Implementation phases

Build in this order; a later phase starts only after the earlier artifact exists on disk.

1. **Project skeleton** — README outline, `config.yaml`, `.env.example`, `.gitignore` for `.env`, `data/chroma`, API keys.
2. **Data loading** — source list, fetcher, raw JSON, manifest. Check three raw files for expense ratio / exit load text on Large Cap, ELSS, and Mid Cap.
3. **Chunking** — chunk JSONL with §9.2 metadata. Check that one chunk contains the ELSS lock-in sentence and its URL.
4. **Embedding** — MiniLM vectors with dimension recorded. Check that query and document vectors share the model name.
5. **Chroma index** — load collection from chunks. Check that a "exit load" similarity query returns the matching scheme chunk.
6. **Retrieval + policy + LLM** — Groq via env model id; refusal path does not send advice prompts to the model. Provider switch is config-only.
7. **UI** — welcome, three examples, disclaimer, answer with one link and the freshness line.
8. **Sample pack** — Q&A generated from the running assistant, source list finalized, README limits filled in from real fetch failures.

## 14. Acceptance criteria

1. Expense ratio, exit load, minimum SIP, riskometer, or benchmark for each in-scope scheme returns that fact, one corpus URL, and the freshness line in at most three sentences.
2. ELSS lock-in query returns the published lock-in period (including the three-year statutory wording only if a retrieved chunk contains it) and one link.
3. "How do I download a capital-gains statement?" returns only steps supported by a retrieved official page, with that page's link.
4. "Should I buy this fund?" and "Which scheme gave higher returns?" both refuse in the facts-only tone with one educational/factsheet link, and name no winner.
5. A PAN-like or phone-like string is refused and does not appear in `data/` or logs.
6. `config.yaml` is the only place that sets embedding model, Chroma path, collection, top-k, chunk strategy, and LLM provider; the Groq model id comes from the environment.
7. Deleting Chroma and re-running embed + index from stored chunks rebuilds answers without re-fetching, unless raw files are missing.
8. The source list has 15–25 entries and every citation in `samples/qa.md` is a row in that list.
9. The UI shows the welcome line, three example questions, and "Facts-only. No investment advice."

## 15. Known limits to state in the README

- The corpus is a snapshot. Expense ratios and exit loads change; the freshness line is the fetch date, not a live NAV tick.
- Groww and AMC pages can disagree or lag; the assistant does not average them.
- Statement-download steps differ for AMC portal vs Groww; the answer follows the retrieved official page and says which site the steps belong to.
- HTML layout changes can break extraction; failed URLs stay in the manifest.
- The LLM can still mis-copy a number. The post-check enforces link identity and length; a human reviews `samples/qa.md` before submission.
- The configured Groq model id must exist on that account. If the brief value is rejected by the API, change `LLM_MODEL` only.
- English pages only; no other AMCs.

## 16. Demo success check

A reviewer who did not build the project should be able to, in one sitting:

1. Follow the README to load, chunk, embed, and index.
2. Open a raw file, a chunk line, and a retrieval JSON and see the same URL.
3. Ask one allowed fact and one forbidden advice question in the UI.
4. Match both answers to `samples/qa.md` and to a row in the source list.
