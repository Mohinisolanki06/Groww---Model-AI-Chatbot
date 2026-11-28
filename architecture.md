# Architecture

**Product:** Groww Mutual Fund FAQ Assistant (class demo)
**Companion document:** `PRD.md`
**Purpose:** Describe how the facts-only RAG prototype is structured, how data moves through each stage, and where the safety, configuration, and demo-observability boundaries live.

---

## 1. Architectural principles

1. **RAG only.** The LLM never supplies scheme facts from memory. Every factual answer must come from a retrieved chunk in the local corpus.
2. **Stages are visible.** Each pipeline stage writes an inspectable artifact under `data/`, so the class demo can open the raw page, chunk, retrieval hit, and final answer and see the same URL.
3. **Safety before generation.** PII and policy checks run *before* retrieval/generation; citation and length checks run *after* generation.
4. **Config is the control plane.** Model, vector store, collection, chunking, top-k, and LLM provider are read from `config.yaml`; secrets come only from environment variables.
5. **Facts-only contract at the boundary.** The UI only renders one of three shapes: a cited fact, a cited refusal, or an empty-retrieval message. It never renders advice or computed returns.
6. **Idempotent rebuilds.** Re-running a stage overwrites its own artifacts for the same source id; deleting `data/chroma/` and rebuilding from stored chunks must not require re-fetching the web.

## 2. High-level components

```mermaid
flowchart TD
    subgraph Sources["Public source set (15-25 URLs)"]
        S1["Groww scheme pages"]
        S2["HDFC AMC / factsheet / SID / KIM"]
        S3["AMFI / SEBI education & disclosure"]
    end

    subgraph Offline["Offline ingestion (repeatable CLI phases)"]
        L["1. Load<br/>fetch + clean + manifest"]
        C["2. Chunk<br/>structure-first"]
        E["3. Embed<br/>MiniLM"]
        I["4. Index<br/>Chroma"]
        L --> C --> E --> I
    end

    subgraph Stores["Local on-disk stores (demo artifacts)"]
        R["data/raw/*.json<br/>data/manifest.json"]
        K["data/chunks/chunks.jsonl"]
        V["data/embeddings/embeddings.jsonl"]
        DB[("data/chroma/<br/>collection: groww_mf_facts")]
    end

    subgraph Online["Online query path (UI / CLI)"]
        G["PII guard"]
        P["Policy check<br/>answer vs refuse"]
        Q["Query embed<br/>(same model)"]
        RET["Retrieve top-k<br/>(scheme filter)"]
        LLM["LLM draft<br/>(Groq default)"]
        VAL["Post-check<br/>citation + length + grounding"]
        G --> P
        P -- "fact question" --> Q --> RET --> LLM --> VAL
        P -- "advice / returns / PII" --> RF["Cited refusal template"]
    end

    UI["Single-screen UI<br/>welcome + 3 examples + disclaimer"]
    OUT["Answer region<br/><=3 sentences | 1 link | freshness line"]
    SAMPLE["samples/qa.md<br/>5-10 recorded queries"]

    Sources --> L
    L --> R
    C --> K
    E --> V
    I --> DB
    DB --> RET
    VAL --> OUT
    RF --> OUT
    OUT --> UI
    OUT --> SAMPLE
```

**Key boundary:** the offline path is the only place that touches the public web. The online path reads only `data/chroma/` and the stored chunk metadata, which keeps the demo deterministic and prevents live-page drift from changing answers mid-demo.

## 3. Offline ingestion architecture

Run as four explicit CLI phases (per PRD §13). Each phase has a single input artifact and a single output artifact.

```mermaid
sequenceDiagram
    participant CLI as cli.py
    participant SRC as sources.csv / sources.md
    participant LOAD as ingest/load.py
    participant CHUNK as ingest/chunk.py
    participant EMBED as ingest/embed.py
    participant INDEX as ingest/index.py
    participant CFG as config.yaml

    CLI->>CFG: read embedding, chunking, vector_store settings
    CLI->>SRC: read 15-25 URLs
    CLI->>LOAD: phase 1 load
    LOAD->>LOAD: strip tracking/redirect wrappers
    LOAD->>LOAD: fetch, extract main text, record status + fetched_at
    LOAD-->>CLI: data/raw/<source_id>.json + data/manifest.json

    CLI->>CHUNK: phase 2 chunk
    CHUNK->>LOAD: read successful raw files
    CHUNK->>CHUNK: split on headings / labeled fact rows
    CHUNK-->>CLI: data/chunks/chunks.jsonl

    CLI->>EMBED: phase 3 embed
    EMBED->>CFG: embedding.model
    EMBED->>CHUNK: read chunks
    EMBED-->>CLI: data/embeddings/embeddings.jsonl (id, model, dim, vector/checksum)

    CLI->>INDEX: phase 4 index
    INDEX->>CFG: provider, persist_directory, collection, distance
    INDEX->>EMBED: read vectors
    INDEX-->>CLI: data/chroma/ collection ready
```

### 3.1 Phase responsibilities

| Phase | Responsibility | Rejects / records |
| --- | --- | --- |
| Load | Normalize URL, fetch with browser-like User-Agent, extract main content, save fetch metadata. | Failed fetches → `manifest.json` with status; excluded from chunking; noted in README. |
| Chunk | Structure-first split on headings and labeled fact rows (`Expense ratio`, `Exit load`, `Minimum SIP`, `Lock-in`, `Riskometer`, `Benchmark`, `Statement`); recursive ~800/120 fallback. | Chunks mixing two schemes; chunks splitting one fact row. |
| Embed | Encode chunk text with `sentence-transformers/all-MiniLM-L6-v2`; record model name and dimension. | Model mismatch with index config → explicit failure, never a silent mixed index. |
| Index | Upsert chunk id, vector, and metadata into a persisted Chroma collection. | Config changed without re-index → rebuild required. |

### 3.2 Source precedence during ingestion

Every chunk carries `publisher`. At retrieval/citation time, order by:

1. HDFC AMC / official factsheet / SID / KIM
2. SEBI or AMFI
3. Groww scheme page

When two retrieved chunks state the same fact differently, the answer cites the higher-precedence page and says the pages differ rather than inventing a reconciliation (PRD §8).

## 4. Online query architecture

```mermaid
sequenceDiagram
    participant U as User (UI)
    participant APP as ui/app.py
    participant ASK as query/ask.py
    participant GUARD as query/guard.py (PII)
    participant POL as query/policy.py
    participant RET as query/retrieve.py
    participant GEN as query/generate.py
    participant PROMPT as prompts/answer.py & refusal.py
    participant LLM as Configured LLM provider
    participant VAL as Post-check
    participant UI as Answer region

    U->>APP: question
    APP->>ASK: handle(question)
    ASK->>GUARD: match PAN / Aadhaar / account / OTP / email / phone
    alt PII detected
        GUARD-->>ASK: refuse (value not persisted or logged)
    else safe text
        ASK->>POL: classify: fact | advice | returns | unknown scheme
        alt advice / returns / unknown scheme
            POL->>PROMPT: refusal prompt + education/factsheet link from corpus
            PROMPT-->>UI: 1-2 sentence refusal + 1 link
        else fact question
            POL->>RET: embed(question, config.embedding.model), filter by scheme if named, top_k
            RET->>RET: write data/retrieval/<query_id>.json (top-k ids, scores, chosen URL)
            alt no relevant chunk
                RET-->>UI: "not in loaded sources" + AMC link if scheme recognized
            else chunks found
                RET->>GEN: chunks + grounded answer prompt
                GEN->>PROMPT: instruction contract (<=3 sentences, 1 link, no advice/returns)
                PROMPT->>LLM: single provider call (Groq default, model from LLM_MODEL)
                LLM-->>GEN: draft
                GEN->>VAL: enforce link identity, max 1 URL, <=3 sentences, freshness date
                VAL-->>UI: final answer
            end
        end
    end
    UI-->>APP: render text + one anchor + "Last updated from sources: YYYY-MM-DD"
```

### 4.1 Decision gates

| Gate | Runs where | Effect on failure |
| --- | --- | --- |
| PII guard | `query/guard.py`, before anything is written | Refuse; raw matched value is never written to `data/`, logs, or `samples/qa.md`. |
| Policy check | `query/policy.py`, before retrieval/generation | Advice, returns, and unknown-scheme questions use the refusal template; they never reach the LLM as "answer this helpfully." |
| Scheme resolution | `corpus.py` alias map | Known short names map to the five in-scope schemes; unknown scheme produces the scope-listing refusal. |
| Retrieval threshold | `query/retrieve.py` | Below-threshold/no chunks → explicit "not in loaded sources" message; no model-memory fallback. |
| Citation post-check | `query/generate.py` | Draft URL must be in the retrieved set; otherwise replace with top chunk URL and drop extra links. |
| Length post-check | `query/generate.py` | Truncate to three sentences only if the third still holds the fact; otherwise regenerate once with a stricter prompt. |
| Freshness line | `query/generate.py` | Uses `fetched_at` of the cited document, formatted `YYYY-MM-DD`. |

### 4.2 Answer shapes

```text
FACT    -> "<fact in <=3 sentences> <one source link> Last updated from sources: YYYY-MM-DD"
REFUSE  -> "<polite facts-only refusal> <one education/factsheet link>"
EMPTY   -> "That fact is not in the loaded sources. <AMC scheme link if recognized>"
```

The UI renders these shapes only. It does not add return figures, charts, chat history, or extra links.

## 5. Data contracts

### 5.1 Source registry — `sources.csv` / `sources.md`

```text
id,url,publisher,scheme,fact_covered,fetched_at
hdfc_flexi_amc,https://www.hdfcfund.com/...,AMC,HDFC Flexi Cap,expense ratio|benchmark,2026-11-27
groww_largecap,https://groww.in/mutual-funds/...,Groww,HDFC Large Cap,exit load|minimum SIP,2026-11-27
```

- `publisher` ∈ `AMC | AMFI | SEBI | Groww`
- 15–25 rows; no blogs, no tracking parameters, no logged-in pages.

### 5.2 Raw page — `data/raw/<source_id>.json`

```json
{
  "source_id": "groww_largecap",
  "requested_url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth?utm_source=...",
  "final_url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
  "publisher": "Groww",
  "scheme": "HDFC Large Cap",
  "http_status": 200,
  "fetched_at": "2026-11-27T10:14:00Z",
  "text": " expenses ratio ... exit load ... minimum SIP ... "
}
```

Failed fetches appear in `data/manifest.json` and are absent from chunking.

### 5.3 Chunk — `data/chunks/chunks.jsonl` (one JSON object per line)

```json
{
  "chunk_id": "groww_largecap_003",
  "source_id": "groww_largecap",
  "text": "Minimum SIP: ₹500 ... Exit load: 1% ...",
  "url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
  "publisher": "Groww",
  "scheme": "HDFC Large Cap",
  "section": "Fees & charges",
  "char_start": 1820,
  "char_end": 2260,
  "fetched_at": "2026-11-27T10:14:00Z",
  "chunking_strategy": "structure_first"
}
```

### 5.4 Embedding record — `data/embeddings/embeddings.jsonl`

```json
{
  "chunk_id": "groww_largecap_003",
  "model": "sentence-transformers/all-MiniLM-L6-v2",
  "dimension": 384,
  "vector": [0.013, -0.042, "..."],
  "checksum": "sha256:..."
}
```

Vectors may live only in Chroma if this record stores `chunk_id`, `model`, `dimension`, and `checksum`; the demo must still show that embeddings exist.

### 5.5 Chroma metadata

`id` = `chunk_id`; `document` = chunk text; `metadatas` = `source_id`, `url`, `publisher`, `scheme`, `section`, `fetched_at`, `model`, `chunking_strategy`.

### 5.6 Retrieval record — `data/retrieval/<query_id>.json`

```json
{
  "query_id": "q003",
  "query": "What is the ELSS lock-in period?",
  "filter_scheme": null,
  "model": "sentence-transformers/all-MiniLM-L6-v2",
  "hits": [
    {"chunk_id": "hdfc_elss_amc_004", "score": 0.81, "url": "https://www.hdfcfund.com/..."}
  ],
  "chosen_citation": "https://www.hdfcfund.com/...",
  "refusal_reason": null
}
```

PII-containing queries are never written here.

### 5.7 Answer log — `samples/qa.md`

Per query: question, answer text, single link, freshness date, `FACT | REFUSAL | EMPTY` flag. Include at least two refusals (advice and returns).

## 6. Proposed module layout

```text
PRD.md
architecture.md
config.yaml
.env.example
.gitignore
sources.csv / sources.md
README.md
samples/qa.md
data/
  manifest.json
  raw/<source_id>.json
  chunks/chunks.jsonl
  embeddings/embeddings.jsonl
  retrieval/<query_id>.json
  chroma/
src/
  cli.py                 # phase commands: load | chunk | embed | index | ask
  config.py              # reads config.yaml + env; validates model/provider
  corpus.py              # scheme aliases, source precedence, citation helpers
  ingest/
    load.py              # URL normalization, fetch, extraction, manifest
    chunk.py             # structure-first + recursive fallback
    embed.py             # MiniLM encoding, model/dim checks
    index.py             # Chroma upsert and rebuild
  query/
    ask.py               # orchestrates guard -> policy -> retrieve -> generate
    guard.py             # PII detection and no-persist rule
    policy.py            # classify fact / advice / returns / unknown scheme
    retrieve.py          # query embedding, filter, top-k, retrieval JSON
    generate.py          # prompt call, post-check, freshness line
  prompts/
    answer.py            # grounded answer instruction contract
    refusal.py           # facts-only refusal template
  ui/
    app.py               # tiny single-screen UI
```

Dependency direction: `ui → query/ask → {guard, policy, retrieve, generate} → {corpus, config, prompts}` and `cli → ingest/{load,chunk,embed,index} → config`. Ingestion modules never import query modules; query modules never import fetch logic.

## 7. Configuration boundary

`config.yaml` is the single source of non-secret settings:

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
  strategy: structure_first
  chunk_size: 800
  chunk_overlap: 120
llm:
  provider: groq
  model_env: LLM_MODEL
```

- `config.py` loads config once, validates required keys, and exposes typed values to all stages.
- `.env` supplies `GROQ_API_KEY`, `LLM_MODEL`, and optional keys for Gemini/OpenAI/Anthropic/Mistral; `.gitignore` excludes it.
- Changing embedding model or vector-store provider requires re-running embed + index. The stored model name is compared at query time; a mismatch is a hard error.
- LLM providers share one prompt contract; switching providers is a config edit, not a code branch.

## 8. Failure handling and rebuild semantics

| Condition | Behavior |
| --- | --- |
| Fetch fails or blocks | Record status + URL in `manifest.json`; skip chunking; list in README. |
| HTML layout changes | Extraction may miss fact rows; human review of sample Q&A catches it before submission. |
| Model mismatch (index vs query) | Fail with explicit message; re-run embed + index from stored chunks. |
| Missing `LLM_MODEL` / provider key | Fail before any call with a clear configuration error. |
| Provider rejects brief model id (`qwen/qwen3.8-27b`) | Change `LLM_MODEL` only; no code change. |
| Chroma directory deleted | Re-run embed + index from `data/chunks/`; no re-fetch needed. |
| Draft has 0 or >1 URL / foreign URL | Post-check rewrites to exactly one retrieved URL. |
| Draft exceeds three sentences | Truncate only when the fact survives; else regenerate once with stricter instruction. |
| PII in input | Refuse; do not write the input or matched value to any artifact or log. |

## 9. Safety architecture

```text
User text
  -> [PII guard]        no persistence of matched values
  -> [policy classifier] advice/returns never enter the answer generator
  -> [retrieval]         only stored public corpus chunks
  -> [LLM]               low temperature, grounded prompt, one provider call
  -> [post-check]        citation identity, one link, <=3 sentences, freshness
  -> [UI]                disclaimer always visible
```

Sources are public pages only; no app-backend screenshots, no third-party blogs, no authenticated pages. The assistant describes itself as a demo over a frozen public corpus and makes no regulatory or suitability claims.

## 10. Traceability for the demo

This mapping satisfies PRD §16 (demo success check):

| Reviewer action | Architecture support |
| --- | --- |
| Follow README to load/chunk/embed/index | Four explicit CLI phase commands; each documented with its artifact. |
| Open raw file, chunk line, retrieval JSON and see the same URL | Every stage copies `url` forward from the source row; `chosen_citation` comes from a retrieved hit. |
| Ask one allowed fact and one forbidden question | `policy.py` routes the fact through retrieval/LLM and the advice question through the refusal template. |
| Match answers to `samples/qa.md` and source list | Online answers are generated by the same pipeline used to produce the sample pack; citations are validated against source rows. |

## 11. Architectural decisions summary

| Decision | Reason |
| --- | --- |
| Structure-first chunking with recursive fallback | Keeps a labeled fact row intact so the cited passage contains the fact. |
| MiniLM embeddings, fixed in config and recorded with the index | Small, fast model suitable for a class demo; prevents silent mixed-model indexes. |
| Persisted Chroma collection | On-disk vector store that can be deleted and rebuilt from chunks. |
| PII/policy checks before the LLM | Stops unsafe prompts from ever being sent to a provider; avoids persisting identifiers. |
| Citation post-check instead of trusting the LLM | Guarantees the PRD's "exactly one corpus link" rule. |
| Source precedence AMC/AMFI/SEBI > Groww | groww pages are distributor facts; official pages win when both state a fact. |
| Provider-agnostic LLM call with env model id | Demonstrates W2 prompting independently of vendor and satisfies config-only switching. |
