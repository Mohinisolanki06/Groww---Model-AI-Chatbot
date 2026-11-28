 i want # Implementation Guide (phase-wise, for Cursor)

**Product:** Groww Mutual Fund FAQ Assistant (class demo)
**Read first:** `PRD.md` and `architecture.md`. This document turns them into build phases.
**How to use:** Give Cursor **one phase prompt at a time**. Do not continue to the next phase until every "Done when" check in the current phase passes.

---

## 0. Ground rules for Cursor

Apply these rules to every phase:

1. Read `PRD.md` and `architecture.md` before writing code. Follow their data contracts exactly.
2. Implement **only the current phase**. Do not build later phases "while you are here".
3. Keep all model/provider/vector-store/chunking settings in `config.yaml`. Secrets come only from `.env` / environment variables. Never hardcode or print keys.
4. Never invent facts, URLs, numbers, or source pages. If a source is missing or fails, record it in `data/manifest.json` and the README.
5. Every stage must write its on-disk artifact. No stage may exist only in memory.
6. Re-running a phase must overwrite artifacts for the same `source_id` / `chunk_id`; it must not append duplicates.
7. RAG only: factual answers must come from retrieved chunks. If retrieval is empty, say so — do not use model memory.
8. PII and policy checks happen **before** generation. The matched PII value must never be logged or written to `data/`.
9. Do not add login, chat history, charts, return calculations, or extra UI screens.
10. Use plain, readable Python with small functions and docstrings. No premature abstractions.

### Proposed stack (change only if asked)

| Concern | Choice |
| --- | --- |
| Language | Python 3.11+ |
| Config | `PyYAML`, `python-dotenv` |
| Fetch/extract | `requests`, `beautifulsoup4`, `lxml` |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` |
| Vector store | `chromadb` (persisted local client) |
| LLM | Groq SDK by default; optional Gemini/OpenAI/Anthropic/Mistral switches |
| UI | Streamlit (`src/ui/app.py`) |
| CLI | `python -m src.cli <phase>` |

`requirements.txt` should contain at least:

```text
requests
beautifulsoup4
lxml
pyyaml
python-dotenv
sentence-transformers
chromadb
groq
streamlit
```

---

## Phase 0 — Project skeleton and configuration

**Goal:** Create the runnable skeleton, config, secrets template, and empty stores before any data work.

### Files to create

```text
requirements.txt
config.yaml
.env.example
.gitignore
README.md              # outline only; fill in Phase 7
sources.csv            # seed rows below
src/__init__.py
src/config.py
src/cli.py
src/corpus.py          # scheme aliases + citation helpers (stubs are fine here)
src/ingest/__init__.py
src/query/__init__.py
src/prompts/__init__.py
src/ui/__init__.py
data/raw/.gitkeep
data/chunks/.gitkeep
data/embeddings/.gitkeep
data/retrieval/.gitkeep
samples/.gitkeep
```

`config.yaml` must match architecture §7:

```yaml
embedding:
  model: sentence-transformers/all-MiniLM-L6-v2
vector_store:
  provider: chroma
  persist_directory: data/chroma
  collection: groww_mf_facts
  distance: cosine
retrieval:
  top_k: 4
chunking:
  strategy: structure_first
  chunk_size: 800
  chunk_overlap: 120
llm:
  provider: groq
  model_env: LLM_MODEL
  temperature: 0.1
```

`.env.example`:

```text
GROQ_API_KEY=
LLM_MODEL=qwen/qwen3.8-27b
GEMINI_API_KEY=
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
MISTRAL_API_KEY=
```

`.gitignore` must include `.env`, `data/chroma/`, `__pycache__/`, `.venv/`.

Seed `sources.csv` with these five canonical brief URLs (headers: `id,url,publisher,scheme,fact_covered,fetched_at`):

```text
hdfc_flexi_amc,https://www.hdfcfund.com/explore/mutual-funds/hdfc-flexi-cap-fund/direct,AMC,HDFC Flexi Cap,scheme overview,
groww_largecap,https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth,Groww,HDFC Large Cap,expense ratio|exit load|minimum SIP,
groww_flexicap,https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth,Groww,HDFC Flexi Cap,expense ratio|benchmark,
groww_elss,https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth,Groww,HDFC ELSS Tax Saver,lock-in,
groww_midcap,https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth,Groww,HDFC Mid Cap,riskometer|exit load,
```

`src/config.py` responsibilities:
- Load `config.yaml` once.
- Read the model id from the env var named by `llm.model_env`.
- Validate required keys and raise a clear `ConfigError` when a key or key variable is missing.
- Expose typed values; no module may read YAML directly.

`src/cli.py` responsibilities:
- Commands `load`, `chunk`, `embed`, `index`, `ask` with `ask` left as a stub for now.
- Each command calls only the matching phase module.

`src/corpus.py` responsibilities:
- Scheme alias map for the five in-scope schemes (short names used in the PRD).
- `publisher_precedence(publisher)` helper: AMC/factsheet → SEBI/AMFI → Groww.
- Citation URL helper that copies the exact URL from the source row.

### Done when

- `python -m src.cli --help` lists all five commands.
- `python -c "from src.config import load_config; print(load_config().embedding.model)"` prints `sentence-transformers/all-MiniLM-L6-v2`.
- `.env` is ignored by git; no key is present in any tracked file.
- All `data/` subdirectories exist.

### Cursor prompt — Phase 0

```text
Read PRD.md and architecture.md. Implement Phase 0 only (project skeleton + config), exactly as described in implementation.md §Phase 0. Create the listed files, config.yaml, .env.example, .gitignore, seed sources.csv with the five canonical URLs, src/config.py that validates config and env, src/cli.py with load|chunk|embed|index|ask commands (ask is a stub), and src/corpus.py with scheme aliases and publisher precedence helpers. Do not implement ingestion, retrieval, generation, or UI yet. Finish with the phase verification commands and their expected output.
```

---

## Phase 1 — Data loading

**Goal:** Turn `sources.csv` into inspectable raw pages plus a manifest. This is the only phase that fetches the web.

### Files to create/modify

- `src/ingest/load.py`
- `src/cli.py` (wire `load`)
- `data/manifest.json`
- `data/raw/<source_id>.json`
- `README.md` (add "Source list and fetch failures" section)

### Behavior

1. Read every row of `sources.csv`.
2. Normalize the URL:
   - Unwrap Google `/url?q=` redirect links.
   - Strip `utm_*`, `gad_source`, `opi`, `sa`, `ved`, `usg`.
3. Fetch with a normal browser-like `User-Agent`; follow redirects.
4. Extract main text:
   - Prefer `<main>`, `<article>`, scheme fact blocks.
   - Remove nav, footer, cookie banners, unrelated scheme carousels.
   - Keep fee, exit-load, SIP, lock-in, riskometer, benchmark, and statement-instruction sections even if outside the hero card.
5. Write `data/raw/<source_id>.json` using architecture §5.2 fields:
   `source_id`, `requested_url`, `final_url`, `publisher`, `scheme`, `http_status`, `fetched_at`, `text`.
6. Write `data/manifest.json` with one entry per URL: `source_id`, `final_url`, `http_status`, `fetched_at`, `ok`, `error` (null on success).
7. On failure: record status/error in the manifest, skip the raw file, continue with other URLs. Do not crash the whole run.
8. Re-run behavior: overwrite the same `source_id` file and refresh `fetched_at`. Never append duplicates.

### Done when

- `python -m src.cli load` completes with a summary like `12 ok, 3 failed`.
- At least three raw files contain the text for Large Cap, ELSS, and Mid Cap facts (expense ratio/exit load/lock-in).
- `data/manifest.json` lists every URL, including failures.
- `README.md` lists failed URLs.
- Re-running `load` keeps the same number of raw files (no duplicates).

### Cursor prompt — Phase 1

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 1 only (Data Loading). Create src/ingest/load.py and wire `python -m src.cli load`. Follow architecture §5.2 for the raw JSON schema and §3.1 / implementation.md Phase 1 for normalization, extraction, manifest writing, failure handling, and idempotency. Only the load phase may fetch the web. Do not chunk, embed, index, or generate answers. Add a README section listing fetch failures. Finish by running the load command and reporting counts plus three raw files that contain the expected scheme facts.
```

---

## Phase 2 — Chunking

**Goal:** Convert successful raw pages into fact-preserving chunks with full metadata.

### Files to create/modify

- `src/ingest/chunk.py`
- `src/cli.py` (wire `chunk`)
- `data/chunks/chunks.jsonl`

### Behavior

1. Read only raw files whose manifest entry has `ok: true`.
2. Default strategy `structure_first`:
   - Split on headings and on labeled fact rows: `Expense ratio`, `Exit load`, `Minimum SIP`, `Lock-in`, `Riskometer`, `Benchmark`, `Statement`.
   - One fact row must stay inside a single chunk.
3. Fallback for pages without headings: recursive character chunks of `chunk_size` (800) with `chunk_overlap` (120), both read from config.
4. Do not let a chunk mix two schemes. If the extractor cannot separate schemes, skip the page and record the reason in the manifest.
5. Emit one JSON object per line using architecture §5.3 fields:
   `chunk_id`, `source_id`, `text`, `url`, `publisher`, `scheme`, `section`, `char_start`, `char_end`, `fetched_at`, `chunking_strategy`.
6. `chunk_id` must be deterministic, e.g. `<source_id>_<zero-padded-index>`.
7. Re-run: overwrite `data/chunks/chunks.jsonl` completely from current raw files.

### Done when

- `python -m src.cli chunk` produces a non-empty `data/chunks/chunks.jsonl`.
- A single chunk contains the ELSS lock-in sentence **and** its URL.
- No chunk contains two different `scheme` values or splits a labeled fact row.
- Every chunk URL matches a row in `sources.csv`.

### Cursor prompt — Phase 2

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 2 only (Chunking). Create src/ingest/chunk.py and wire `python -m src.cli chunk`. Read config.yaml for strategy/chunk_size/chunk_overlap. Use structure-first splitting on headings and labeled fact rows, with recursive 800/120 fallback. Write data/chunks/chunks.jsonl using the exact schema in architecture §5.3 with deterministic chunk ids, copied URL/publisher/scheme/fetched_at, and no chunk that mixes schemes or splits a fact row. Do not embed, index, retrieve, or build UI. Finish by showing one ELSS chunk that contains the lock-in sentence and its URL.
```

---

## Phase 3 — Embedding

**Goal:** Produce vectors for every chunk with an explicit model/dimension record.

### Files to create/modify

- `src/ingest/embed.py`
- `src/cli.py` (wire `embed`)
- `data/embeddings/embeddings.jsonl`

### Behavior

1. Read `config.embedding.model` (do not hardcode the model string in logic).
2. Load the sentence-transformers model once.
3. Encode each chunk's `text`.
4. Write one JSON object per line using architecture §5.4:
   `chunk_id`, `model`, `dimension`, `vector`, `checksum` (sha256 of chunk text).
5. Store `dimension` from the actual embedding length, not a guessed constant.
6. Fail with a clear message if the chunk file is empty.
7. Re-run: overwrite the embeddings file; never append duplicates.

### Done when

- `python -m src.cli embed` writes one embedding record per chunk.
- Every record has the same `model` and `dimension`.
- `dimension` is 384 for the default MiniLM model.
- No other phase may silently use a different embedding model.

### Cursor prompt — Phase 3

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 3 only (Embedding). Create src/ingest/embed.py and wire `python -m src.cli embed`. Read the model from config.yaml, encode every chunk from data/chunks/chunks.jsonl with sentence-transformers, and write data/embeddings/embeddings.jsonl using architecture §5.4 (chunk_id, model, dimension, vector, sha256 checksum). Derive dimension from the real vector. Do not index or retrieve yet. Finish by reporting record count, model name, and dimension.
```

---

## Phase 4 — Vector index (Chroma)

**Goal:** Build a persisted Chroma collection from stored embeddings and chunks.

### Files to create/modify

- `src/ingest/index.py`
- `src/cli.py` (wire `index`)
- `data/chroma/` (generated)

### Behavior

1. Read `vector_store.provider`, `persist_directory`, `collection`, `distance` from config. Currently only `chroma` is implemented; unknown provider → clear config error.
2. Use a **persistent** Chroma client at the configured directory.
3. Upsert each embedding with:
   - `id` = `chunk_id`
   - `document` = chunk text (looked up from `chunks.jsonl`)
   - `embedding` = stored vector
   - `metadata` = `source_id`, `url`, `publisher`, `scheme`, `section`, `fetched_at`, `model`, `chunking_strategy`
4. If the collection exists, recreate/upsert deterministically so re-running does not duplicate ids.
5. Store the embedding model name with the collection metadata so query-time mismatch can be detected.
6. Do not fetch the web in this phase.

### Done when

- `python -m src.cli index` creates `data/chroma/` with the configured collection.
- A similarity query for "exit load" returns at least one matching scheme chunk.
- Deleting `data/chroma/` and re-running `embed` + `index` rebuilds the collection from `data/chunks/` without any network fetch.

### Cursor prompt — Phase 4

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 4 only (Vector Index). Create src/ingest/index.py and wire `python -m src.cli index`. Use a persistent Chroma client with config.yaml values for provider/persist_directory/collection/distance. Upsert id=chunk_id, document=chunk text, embedding=stored vector, metadata exactly as architecture §5.5. Record the embedding model in collection metadata and fail on model mismatch. No web fetching, no retrieval, no LLM. Finish by rebuilding after deleting data/chroma/ and showing a sample "exit load" similarity hit.
```

---

## Phase 5 — Query pipeline: guard, policy, retrieval, generation

**Goal:** Implement the online path that turns a question into one of the three answer shapes from architecture §4.2.

### Files to create/modify

- `src/query/guard.py`
- `src/query/policy.py`
- `src/query/retrieve.py`
- `src/query/generate.py`
- `src/query/ask.py`
- `src/prompts/answer.py`
- `src/prompts/refusal.py`
- `src/cli.py` (wire `ask "<question>"`)

### Behavior — in this exact order

1. **PII guard** (`guard.py`)
   - Detect PAN-like, Aadhaar-like, account/folio, OTP, email, and phone patterns.
   - If matched: return a refusal immediately. Do **not** persist the query or the matched text anywhere.
2. **Policy check** (`policy.py`)
   - Classify as `fact | advice | returns | unknown_scheme`.
   - Advice/returns/unknown scheme → refusal template with one education/factsheet link from the corpus.
   - Resolve scheme aliases via `corpus.py`; named scheme → filter metadata by `scheme`.
3. **Query embedding + retrieval** (`retrieve.py`)
   - Embed the query with `config.embedding.model`.
   - Compare with the collection's stored model; mismatch → explicit error.
   - Retrieve `top_k` from config, with `scheme` filter when applicable.
   - Apply a minimum-score threshold; below threshold → `EMPTY` answer shape with AMC link if scheme recognized.
   - Write `data/retrieval/<query_id>.json` using architecture §5.6. Never write PII queries.
4. **Generation** (`generate.py`, `prompts/answer.py`)
   - Call only the configured provider (`groq` default), model id from `LLM_MODEL`, low temperature.
   - Prompt contract: answer only from supplied chunks; at most 3 sentences; exactly one link from the chunks; no advice; no return math; no invented numbers.
5. **Post-check** (`generate.py`)
   - Extract URLs from the draft. If 0, >1, or not in the retrieved set → replace with top retrieved chunk URL by precedence (AMC/AMFI/SEBI > Groww), drop other links.
   - If >3 sentences → truncate to 3 only if the third still carries the fact; otherwise regenerate once with a stricter prompt.
   - Append `Last updated from sources: YYYY-MM-DD` from the cited chunk's `fetched_at`.
6. **Orchestration** (`ask.py`)
   - `handle(question) -> Answer(text, link, freshness, kind)` where `kind ∈ {FACT, REFUSAL, EMPTY}`.
   - Refusal shape: 1–2 sentences plus one education/factsheet link, no alternative fund suggestion.
   - Unknown scheme: list the five covered short names.

### Answer shapes (exact strings to target)

```text
FACT    -> "<fact in <=3 sentences> <one source link> Last updated from sources: YYYY-MM-DD"
REFUSE  -> "<polite facts-only refusal> <one education/factsheet link>"
EMPTY   -> "That fact is not in the loaded sources. <AMC scheme link if recognized>"
```

### Done when

- `python -m src.cli ask "What is the expense ratio of HDFC Large Cap Direct Growth?"` returns a fact, one corpus URL, and the freshness line in ≤3 sentences.
- `python -m src.cli ask "Should I buy this fund?"` refuses and never calls the LLM with an "answer helpfully" advice prompt.
- `python -m src.cli ask "Which scheme gave higher returns?"` refuses and names no winner.
- A query containing a fake PAN or phone number is refused and creates no file under `data/` or `samples/`.
- Every URL in an output is a row in `sources.csv`.
- A retrieval JSON exists for each fact query.

### Cursor prompt — Phase 5

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 5 only (query pipeline). Create src/query/{guard,policy,retrieve,generate,ask}.py and src/prompts/{answer,refusal}.py, and wire `python -m src.cli ask "<question>"`. Follow architecture §4 exactly: PII guard first with no persistence, then policy classification before any LLM call, then query embedding with config.embedding.model, top_k and scheme filter, retrieval JSON per architecture §5.6, one provider call via config with model from LLM_MODEL, then post-checks enforcing one retrieved URL, <=3 sentences, and freshness line from fetched_at. Implement FACT/REFUSAL/EMPTY answer shapes from architecture §4.2. Do not build the UI yet. Finish by running one fact question, one advice refusal, one returns refusal, and one PII test, showing outputs and confirming no PII was written.
```

---

## Phase 6 — Tiny UI

**Goal:** Expose the Phase 5 pipeline in a single screen suitable for the demo.

### Files to create/modify

- `src/ui/app.py`
- `README.md` (add run instructions for the UI)

### Behavior

- Welcome line naming the assistant and the five in-scope schemes.
- Three clickable example questions as in PRD §7.
- Persistent note: **Facts-only. No investment advice.**
- One text input + submit button.
- Answer region renders `text`, one clickable link, and `Last updated from sources: ...` when present.
- Use the same disclaimer text verbatim from PRD §11 in a footer/expandable section.
- Call `query/ask.py`; do not duplicate pipeline logic in the UI.
- No login, no sidebar, no charts, no history, no extra tabs.

### Done when

- `streamlit run src/ui/app.py` opens a single screen with welcome, examples, disclaimer, input, and answer region.
- Clicking each example produces a valid answer with at most one link.
- An advice question renders a refusal, not advice.

### Cursor prompt — Phase 6

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 6 only (UI). Create src/ui/app.py using Streamlit. The UI must be a single screen with: welcome line naming the assistant and five schemes, three clickable example questions, persistent "Facts-only. No investment advice." note, one input + submit, and an answer region rendering at most 3 sentences, exactly one link, and the freshness line. Use the exact disclaimer from PRD §11. Call src/query/ask.py handle(); do not duplicate policy, retrieval, or generation logic. Do not add login, chat history, charts, or tabs. Finish with the streamlit command and a description of the rendered screen.
```

---

## Phase 7 — Sample pack, README, and final verification

**Goal:** Produce the submitted artifacts and prove the PRD acceptance criteria.

### Files to create/modify

- `samples/qa.md`
- `README.md` (complete it)
- `sources.csv` (finalize to 15–25 verified rows)

### Behavior

1. Run the real assistant for **5–10 queries**:
   - At least five facts (expense ratio, exit load, minimum SIP, ELSS lock-in, riskometer/benchmark, statement download).
   - At least two refusals: advice and returns.
   - Optionally one empty-retrieval query.
2. For each query record: question, answer text, single link, freshness date, and `FACT | REFUSAL | EMPTY` flag.
3. Copy the PRD §11 disclaimer verbatim into the sample file header and README.
4. Finalize `sources.csv` to 15–25 URLs, all public/official: HDFC AMC, AMFI, SEBI, Groww scheme/help pages. Remove tracking parameters.
5. Complete README with:
   - Setup and `pip install -r requirements.txt`
   - `.env` keys and how to get a Groq key (no real keys in repo)
   - Commands for each phase: `load`, `chunk`, `embed`, `index`, `ask`, `streamlit run src/ui/app.py`
   - Scope: product context, AMC, five schemes
   - Known limits from PRD §15
   - Fetch failures from `manifest.json`
6. Verify the full PRD §14 acceptance list and PRD §16 demo flow.

### Done when

- `samples/qa.md` has 5–10 entries, at least two refusals, and one link per entry.
- Every link in `samples/qa.md` is a row in `sources.csv`; source count is 15–25.
- README lets a reviewer run all phases from a clean checkout.
- Deleting `data/chroma/` and re-running `embed` + `index` restores answers without re-fetching.
- No `.env`, PII, or API key appears in any tracked file.

### Cursor prompt — Phase 7

```text
Read PRD.md, architecture.md and implementation.md. Implement Phase 7 only (sample pack + README + verification). Using the running assistant, generate samples/qa.md with 5-10 real queries: facts plus at least two refusals (advice and returns), each with answer text, one link, freshness date, and FACT/REFUSAL/EMPTY flag; copy the PRD §11 disclaimer verbatim into its header. Finalize sources.csv to 15-25 verified public/official URLs with tracking parameters stripped. Complete README.md with setup, env keys, all phase commands, scope, fetch failures, and PRD §15 limits. Then run the PRD §14 acceptance checklist and PRD §16 demo flow. Do not change pipeline code unless a check fails; if it fails, explain the exact failing check and fix. Finish with a short verification report.
```

---

## Final verification commands (PowerShell)

```powershell
python -m pip install -r requirements.txt
python -m src.cli load
python -m src.cli chunk
python -m src.cli embed
python -m src.cli index
python -m src.cli ask "What is the expense ratio of HDFC Large Cap Direct Growth?"
python -m src.cli ask "Should I buy this fund?"
streamlit run src/ui/app.py
```

Quick artifact checks:

```powershell
Get-ChildItem data\raw | Measure-Object
Get-Content data\chunks\chunks.jsonl | Measure-Object -Line
Get-Content data\embeddings\embeddings.jsonl | Measure-Object -Line
Get-ChildItem data\retrieval | Measure-Object
Import-Csv sources.csv | Measure-Object
```

Expected: raw files ≥ successful sources, chunks > 0, embeddings = chunks, retrieval JSON per fact query, sources between 15 and 25.

## Troubleshooting quick reference

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `ConfigError` on startup | Missing `config.yaml` key or env var | Copy `.env.example` to `.env`; fill `GROQ_API_KEY` and `LLM_MODEL`. |
| Load records many failures | Blocked/JS-heavy pages | Keep manifest entries, add alternate official AMC/AMFI/SEBI pages, list failures in README. |
| Chunk contains two schemes | Weak extractor | Tighten section isolation in `load.py`; skip ambiguous page; re-run load → chunk. |
| Model mismatch error | Index built with another model | Re-run `embed` + `index` from stored chunks. |
| Provider rejects model id | Brief model id unavailable on account | Change `LLM_MODEL` only; no code change. |
| Answer has two links | Prompt leak | Post-check in `generate.py` must force exactly one retrieved URL. |
| Number looks invented | Chunk did not contain it | Regenerate with stricter prompt; if still wrong, fix chunk/extraction, do not hand-edit answer. |
| PII appeared in an artifact | Guard ran too late | Move guard to the first step of `ask.py` and remove the contaminated artifact. |
