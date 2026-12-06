# Architecture — Groww Review-to-Action AI Workflow

| Field | Value |
|---|---|
| Derived from | PRD.md v1.1 (Milestone 5, builds on Milestone 4) |
| Date | 2026-12-06 |
| Status | Draft |

---

## 1. Purpose & Scope

This document describes how the system in PRD.md is built: the components, how data moves between them, the data each stage reads and writes, the MCP tools and approval step, configuration, guardrails, and how it is deployed.

The system has three subsystems that share one setup:

| Subsystem | Milestone | Role |
|---|---|---|
| **A. RAG Knowledge Base** | M4 (reused) | Stores and retrieves facts from official Groww HDFC MF pages + SEBI/AMFI |
| **B. Review Intelligence & Generation** | M5 | Turns reviews into themes, quotes and a fee issue, then writes the Pulse and Fee Explainer |
| **C. Approval & MCP Actions** | M5 | Holds every external write until a human approves, then appends to the doc and creates an email draft |

---

## 2. Design Principles

1. **Each stage saves its output.** Every stage reads a file and writes a file. Stages can be re-run, inspected and demoed on their own.
2. **One embedding space.** The same `all-MiniLM-L6-v2` model is used for M4 ingestion, M4 retrieval and M5 review clustering.
3. **Settings in config, secrets in `.env`.** Models, paths and limits live in `config.yaml`. Keys and the LLM model ID live in `.env`.
4. **Rules are checked in code.** Word and bullet limits, quote checks and number grounding are validated after generation, not only asked for in prompts.
5. **Human approval before any side effect.** No external write happens without an approval token, and there is no send capability at all.
6. **Facts only, official sources only.** The explainer can only cite URLs that came out of ChromaDB retrieval.

---

## 3. System Context

```mermaid
flowchart LR
    Operator([Operator / PM / Support Lead])
    PlayStore[(Google Play / App Store<br/>public Groww reviews)]
    Official[(Official pages<br/>groww.in HDFC MF pages · SEBI · AMFI)]
    LLM[[LLM Provider<br/>Groq default · Gemini · OpenAI · Anthropic · Mistral]]
    HF[[HuggingFace<br/>all-MiniLM-L6-v2]]
    GDocs[(Google Docs / Notion)]
    Gmail[(Gmail Drafts)]

    subgraph System[Groww Review-to-Action Workflow]
        UI[Streamlit UI / CLI]
    end

    Operator <--> UI
    PlayStore -- one-time fetch --> System
    Official -- M4 ingestion --> System
    System <--> LLM
    HF -- model weights --> System
    System -- MCP append_to_doc<br/>after approval --> GDocs
    System -- MCP create_email_draft<br/>after approval --> Gmail
```

---

## 4. Container / Component View

```mermaid
flowchart TB
    subgraph UI[Presentation]
        ST[ui/streamlit_app.py<br/>Tabs: FAQ · Pipeline Stages · Pulse & Explainer · Approval · Run Log]
        CLI[m5_pulse/run_pipeline.py<br/>CLI orchestrator]
    end

    subgraph Common[common/]
        CFG[config.py<br/>loads config.yaml + .env]
        LLMC[llm_client.py<br/>provider adapter]
        EMB[embedder.py<br/>MiniLM singleton]
        PII[pii.py<br/>mask / detect]
        VAL[validators.py<br/>word count · bullets · quote · number grounding]
        STORE[artifacts.py<br/>read/write stage files + run log]
    end

    subgraph A[Subsystem A — M4 RAG]
        L1[01_load.py] --> L2[02_chunk.py] --> L3[03_embed.py] --> L4[04_index.py]
        RET[retrieve.py]
        FAQ[app_faq.py]
        CH[(ChromaDB<br/>data/rag/04_chroma)]
        L4 --> CH
        RET --> CH
        FAQ --> RET
    end

    subgraph B[Subsystem B — M5 Review Intelligence]
        R1[r1_clean.py] --> R2[r2_embed.py] --> R3[r3_cluster.py] --> R4[r4_insights.py]
        R4 --> G1[g1_pulse.py]
        R4 --> G2[g2_explainer.py]
        G2 --> RET
    end

    subgraph C[Subsystem C — Approval & MCP]
        AP[approval.py<br/>gate + token]
        MT[mcp_tools.py<br/>MCP client]
        MS[mcp_server/<br/>append_to_doc · create_email_draft]
        AP --> MT --> MS
    end

    ST --> CLI
    CLI --> R1
    G1 --> AP
    G2 --> AP
    MS --> GD[(Google Docs / Notion / local)]
    MS --> GM[(Gmail draft / local)]

    B -.uses.-> Common
    A -.uses.-> Common
    C -.uses.-> Common
```

### 4.1 Component Responsibilities

| Component | Responsibility | Inputs | Outputs |
|---|---|---|---|
| `common/config.py` | Merge `config.yaml` + `.env`; validate with pydantic; reject `require_approval: false` | files | `Settings` object |
| `common/llm_client.py` | One `generate(messages, json_schema=None)` call across 5 providers; retries; JSON mode | prompt | text / JSON |
| `common/embedder.py` | Load MiniLM once; `encode(texts, normalize=True)` | texts | `np.ndarray (n, 384)` |
| `common/pii.py` | Regex masking for PAN, Aadhaar, phone, email, account numbers, OTP, names | text | masked text, flags |
| `common/validators.py` | Rule checks after generation | outputs + evidence | pass/fail + reasons |
| `common/artifacts.py` | Stage file I/O, run IDs, run log | dicts / frames | files |
| `m4_rag/*` | Load → chunk → embed → index; retrieve top-k with metadata | URLs | ChromaDB collection |
| `m5_pulse/r1..r4` | Review analysis stages | CSV | `04_insights.json` |
| `m5_pulse/g1_pulse.py` | Weekly Pulse generation + limit enforcement | insights | `weekly_pulse_<date>.md` |
| `m5_pulse/g2_explainer.py` | Fee query building → retrieval → grounded bullets | fee_issue + Chroma | `fee_explainer_<date>.md` |
| `m5_pulse/approval.py` | Build action plan, show preview, record decision, issue token | outputs | `ApprovalDecision` |
| `m5_pulse/mcp_tools.py` | MCP client; refuses calls without a valid token | plan + token | tool results |
| `mcp_server/` | MCP server exposing 2 tools over stdio; Google/Notion/Gmail/local backends | tool calls | doc entry, draft |

---

## 5. Subsystem A — RAG Knowledge Base (M4, reused)

### 5.1 Pipeline

```mermaid
flowchart LR
    U[5 Groww URLs<br/>+ gap pages from SEBI/AMFI/HDFC MF] --> L[01_load<br/>fetch, no link following]
    L -->|01_raw/*.html<br/>01_text/*.json| C[02_chunk]
    C -->|02_chunks.jsonl| E[03_embed<br/>MiniLM]
    E -->|03_embeddings.npy<br/>+ ids| I[04_index<br/>ChromaDB upsert]
    I --> DB[(04_chroma/<br/>collection: groww_mf_faq)]
```

### 5.2 Chunking strategy
Groww scheme pages are semi-structured: label–value fact blocks (expense ratio, exit load, min SIP, lock-in, riskometer, benchmark) plus some prose sections.

| Content type | Strategy | Size |
|---|---|---|
| Fact fields (label: value) | **One chunk per fact field**, prefixed with scheme name, e.g. `HDFC Mid Cap Fund Direct Growth — Exit load: …` | 1 field |
| Prose sections (about, FAQs, tax notes) | Split by heading, then recursive split | ~300 tokens, 50 overlap |
| Regulator/AMC pages (SEBI/AMFI) | Split by heading/section | ~400 tokens, 60 overlap |

### 5.3 Chunk metadata (stored in Chroma)
```json
{
  "chunk_id": "hdfc-mid-cap#exit_load",
  "url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
  "source_type": "groww_scheme | groww_amc | sebi | amfi | amc",
  "scheme": "HDFC Mid Cap Fund Direct Growth",
  "field": "exit_load | expense_ratio | min_sip | lock_in | riskometer | benchmark | prose",
  "section": "Exit load",
  "fetched_at": "YYYY-MM-DD"
}
```
`fetched_at` provides the explainer's **"Last checked"** date and the FAQ's **"Last updated from sources"** line.

### 5.4 Retrieval interface (shared by M4 FAQ and M5 explainer)
```python
retrieve(query: str, k: int = cfg.vector_db.top_k,
         where: dict | None = None) -> list[RetrievedChunk]
# RetrievedChunk = {chunk_id, text, url, score, metadata}
```

---

## 6. Subsystem B — Review Intelligence & Generation (M5)

### 6.1 Stage pipeline

```mermaid
flowchart TB
    RAW[data/reviews/00_raw.csv<br/>scripts/fetch_reviews.py] --> R1
    R1[R1 Clean<br/>dedupe · window · min words · PII mask] -->|01_clean.csv| R2
    R2[R2 Embed<br/>MiniLM] -->|02_embeddings.npy| R3
    R3[R3 Cluster + Label<br/>KMeans k∈3..5 by silhouette<br/>LLM names clusters] -->|03_themes.json| R4
    R4[R4 Insights<br/>rank · verified quotes · fee detection] -->|04_insights.json| G1 & G2
    G1[G1 Weekly Pulse<br/>LLM + ≤250 words check] -->|weekly_pulse_date.md| GATE
    G2[G2 Fee Explainer<br/>queries → Chroma → LLM → grounding check] -->|05_fee_retrieval.json<br/>fee_explainer_date.md| GATE
    GATE{{Approval Gate}}
```

### 6.2 Stage contracts

| Stage | Reads | Writes | Key logic | Validation |
|---|---|---|---|---|
| **R1** | `00_raw.csv` | `01_clean.csv`, `01_clean_stats.json` | Date window (`window_weeks`), dedupe on normalised text, drop <`min_words`, PII mask | Required columns present; ≥1 row |
| **R2** | `01_clean.csv` | `02_embeddings.npy`, `02_ids.json` | `embedder.encode(review_text)` | Row count = embedding count; dim = 384 |
| **R3** | R1 + R2 | `03_themes.json`, `03_assignments.csv` | KMeans (seed fixed) for k=3..5 → best silhouette; sample ~15 reviews per cluster nearest the centroid → LLM `{name, description}` | k ≤ `max_themes`; names ≤4 words |
| **R4** | R1 + R3 | `04_insights.json` | Score = `count × (1 + neg_share)`; top 3; quotes; fee detection | Quote substring check; fee threshold → `low_confidence` |
| **G1** | R4 | `outputs/weekly_pulse_<date>.md` | Fixed 4-section template prompt | ≤250 words; exactly 3 quotes (unchanged) and 3 actions; regenerate ×1 then trim |
| **G2** | R4 + Chroma | `05_fee_retrieval.json`, `outputs/fee_explainer_<date>.md` | 2–3 queries from `fee_name` (+ scheme names); top-k union; LLM writes ≤6 bullets citing chunk IDs | Topic = `fee_name`; ≤6 bullets; numbers ∈ chunks; 2 links ∈ retrieved URLs; official domain allow-list |

### 6.3 Fee detection (R4 detail)

```mermaid
flowchart LR
    A[Clean reviews] --> B{Keyword filter<br/>config.fee_keywords}
    B -- matches --> C[LLM classify → JSON list<br/>fee_name · confusion_summary · review_ids]
    C --> D[Normalise fee names<br/>synonym map: 'exit charge' → 'Exit load']
    D --> E[Count unique review_ids per fee]
    E --> F{max count ≥ fee_min_mentions?}
    F -- yes --> G[fee_issue, low_confidence=false]
    F -- no --> H[fee_issue = top candidate, low_confidence=true]
```

### 6.4 Grounding check for the explainer (G2)
1. The LLM returns JSON: `[{bullet, chunk_ids[]}]`, plus `sources[]`.
2. For each bullet: pull out numbers (`%`, days, years, ₹ amounts) → each must appear in the text of a cited chunk. Otherwise drop the bullet.
3. `sources` must be a subset of the retrieved chunk URLs and on the domain allow-list (`groww.in`, `sebi.gov.in`, `amfiindia.com`, `hdfcfund.com`). Exactly 2 are kept, preferring one scheme/AMC page and one regulator page.
4. `Last checked` = max `fetched_at` of the cited chunks.
5. If fewer than 3 bullets survive → mark `explainer_status: needs_review` and show it at the approval step.

---

## 7. Subsystem C — Approval Gate & MCP Actions

### 7.1 Approval sequence

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operator
    participant UI as Streamlit / CLI
    participant AP as approval.py
    participant MC as mcp_tools.py (client)
    participant MS as mcp_server
    participant GD as Google Docs / Notion
    participant GM as Gmail

    UI->>AP: build_action_plan(pulse, explainer, insights)
    AP-->>UI: ActionPlan {doc_entry JSON, email subject/body, evidence, flags}
    UI->>Op: Preview outputs + exact payloads
    alt Reject
        Op->>UI: Reject
        UI->>AP: record(decision=rejected)
        AP-->>UI: no token → 0 tool calls (logged)
    else Regenerate
        Op->>UI: Regenerate G1/G2
        UI->>AP: discard plan, rerun generators
    else Approve (both / doc only / draft only)
        Op->>UI: Approve
        UI->>AP: record(decision, actions[])
        AP-->>MC: ApprovalToken {run_id, plan_hash, actions, expires}
        opt doc approved
            MC->>MS: append_to_doc(doc_id, entry, token)
            MS->>MS: verify token + plan_hash + idempotency key
            MS->>GD: append dated entry
            GD-->>MS: ok / entry ref
        end
        opt draft approved
            MC->>MS: create_email_draft(subject, body, token)
            MS->>GM: users.drafts.create (gmail.compose scope)
            GM-->>MS: draft_id
        end
        MS-->>MC: results
        MC-->>UI: show links/ids
        UI->>AP: append results to runs/<run_id>.json
    end
```

### 7.2 Approval token
```json
{
  "run_id": "2026-12-06T18-40-00Z_ab12",
  "plan_hash": "sha256(doc_entry || email_subject || email_body)",
  "actions": ["append_to_doc", "create_email_draft"],
  "approved_by": "operator",
  "approved_at": "ISO-8601",
  "expires_at": "approved_at + 15 min"
}
```
- The client and server both check that the payload hash equals `plan_hash`. **Any edit after approval makes the token invalid**, so the operator must approve again.
- `require_approval` is enforced in `config.py`. Setting it to `false` fails at startup.

### 7.3 MCP server tools

| Tool | Input schema | Behaviour | Backends |
|---|---|---|---|
| `append_to_doc` | `{doc_id: str, entry: DocEntry, token: ApprovalToken}` | Append only, under `## <date> — run <run_id>`; skip if the idempotency key `date+run_id` already exists | `google_docs` (Docs API `batchUpdate` insert at end) · `notion` (append block children) · `local` (`outputs/notes_log.md` + `notes_log.jsonl`) |
| `create_email_draft` | `{to?: str, subject: str, body: str, token: ApprovalToken}` | Creates a draft only; returns `draft_id` | `gmail` (`users.drafts.create`) · `local` (`outputs/email_draft_<date>.md`) |

**DocEntry schema** (PRD §7.5):
```json
{ "date": "YYYY-MM-DD", "top_themes": ["..."], "weekly_pulse": "md",
  "identified_fee_issue": "str", "explanation_bullets": ["..."], "source_links": ["url","url"] }
```

**Email template**
```
Subject: Weekly Product Pulse + Customer Clarification — {date}

1) Weekly Product Pulse
{weekly_pulse}

2) Fee Explanation — Reusable support snippet
{explainer_title}
{bullets}
Sources: {link1} · {link2}
Last checked: {date}
Facts-only. No investment advice.
```

The server **does not register a send tool**, and Gmail OAuth asks only for `gmail.compose`.

---

## 8. Data & Storage Layout

```
data/
├─ rag/                         # Subsystem A (M4)
│  ├─ 01_raw/<slug>.html        # raw fetched page (audit)
│  ├─ 01_text/<slug>.json       # extracted text + fields + fetched_at
│  ├─ 02_chunks.jsonl           # {chunk_id, text, metadata}
│  ├─ 03_embeddings.npy         # float32 (n, 384), row order = chunks
│  └─ 04_chroma/                # ChromaDB persistent store
└─ reviews/                     # Subsystem B (M5)
   ├─ 00_raw.csv
   ├─ 01_clean.csv · 01_clean_stats.json
   ├─ 02_embeddings.npy · 02_ids.json
   ├─ 03_themes.json · 03_assignments.csv
   ├─ 04_insights.json
   └─ 05_fee_retrieval.json
outputs/
├─ weekly_pulse_<date>.md
├─ fee_explainer_<date>.md
├─ notes_log.md · notes_log.jsonl      # local doc backend
└─ email_draft_<date>.md               # local email backend
runs/
└─ <run_id>.json                        # full trace
```

**Run log (`runs/<run_id>.json`)**
```json
{
  "run_id": "...", "started_at": "...", "config_hash": "...",
  "llm": {"provider": "groq", "model": "<from .env>"},
  "stages": {"R1": {"in": 0, "out": 0, "ms": 0}, "...": {}},
  "validations": {"pulse_words": 0, "quotes_verified": true, "explainer_bullets": 0, "dropped_bullets": []},
  "approval": {"decision": "approved|rejected", "actions": [], "plan_hash": "...", "at": "..."},
  "tool_results": [{"tool": "append_to_doc", "status": "ok", "ref": "..."}]
}
```

---

## 9. Configuration & Provider Abstraction

```mermaid
flowchart LR
    YAML[config.yaml] --> CFG[config.py<br/>pydantic Settings]
    ENV[.env] --> CFG
    CFG --> EMB[embedder: embedding.model]
    CFG --> VDB[chroma: vector_db.*]
    CFG --> LLMC[llm_client: LLM_PROVIDER + LLM_MODEL]
    CFG --> MCP[mcp: doc_backend · email_backend · doc_id]
    LLMC --> G[Groq SDK]
    LLMC --> GE[google-genai]
    LLMC --> O[openai]
    LLMC --> AN[anthropic]
    LLMC --> MI[mistralai]
```

- **Provider adapter:** every provider implements `generate(messages, temperature, max_tokens, json_schema)`. JSON output uses native JSON mode where available, otherwise schema-in-prompt + `json.loads` + one repair retry.
- **Startup check:** validate that the API key for the selected provider exists, and optionally check `LLM_MODEL` against the provider's model list.
- **Embedding model lock:** the Chroma collection metadata stores `embedding_model`. Retrieval refuses to run if it doesn't match `config.embedding.model`.

See PRD §8 for the full `config.yaml` / `.env`.

---

## 10. Prompt Architecture

| Prompt | Used by | System rules | Output |
|---|---|---|---|
| `theme_label` | R3 | Name ≤4 words; describe the shared complaint; no speculation | `{name, description}` |
| `fee_classify` | R4 | Only fee/charge confusions; quote nothing; group by fee | `[{fee_name, confusion_summary, review_ids}]` |
| `weekly_pulse` | G1 | Use only the given insights; 4 fixed headings; copy quotes exactly; 3 actions; ≤250 words; no returns | Markdown |
| `fee_explainer` | G2 | Facts only, neutral, no advice; ≤6 bullets; every bullet cites chunk IDs; use only the given context; if it isn't in the context, omit it | `{title, bullets:[{text, chunk_ids}], sources}` |
| `faq_answer` (M4) | FAQ tab | ≤3 sentences; 1 citation; refuse advice with an educational link; "Last updated from sources" | Text |

Prompts are stored as files under `prompts/*.md`, with versions recorded in the run log.

---

## 11. Guardrails Summary

| Risk | Control | Where |
|---|---|---|
| PII in reviews or user input | Regex mask before LLM/storage; UI input rejection | `pii.py`, R1, FAQ tab |
| Made-up quotes | Exact-substring check against `01_clean.csv` | `validators.verify_quote` |
| Made-up fee numbers | Number-in-cited-chunk check | `validators.ground_numbers` |
| Non-official sources | Domain allow-list + "only retrieved URLs" | G2 |
| Output too long | Word and bullet counters; regenerate ×1 → trim | G1, G2 |
| Advice / performance claims | System prompts + regex blocklist (`should buy`, `returns of`, `outperform`) | validators |
| Writes without approval | Token + plan hash checked on client and server | approval, MCP server |
| Accidental send | No send tool; `gmail.compose` scope | MCP server |
| Duplicate entries | Idempotency key `date+run_id` | MCP server |

---

## 12. Error Handling

| Failure | Behaviour |
|---|---|
| LLM error or timeout | Exponential backoff ×3; then stop the stage and keep earlier stage files |
| Invalid LLM JSON | One repair retry, then fail the stage with the raw response saved |
| Chroma collection missing / model mismatch | Clear error: "Run M4 phases 1–4" |
| Fee not covered by corpus (low retrieval scores) | `explainer_status: needs_review` + hint to add official gap pages |
| MCP backend auth failure | Show error at approval; offer the `local` fallback; outputs kept |
| Token expired / hash mismatch | Ask for approval again |

Each stage can be resumed: `run_pipeline --from R3` reuses the files saved by earlier stages.

---

## 13. Deployment & Runtime

| Item | Choice |
|---|---|
| Runtime | Python 3.11 |
| UI | Streamlit (local, or Streamlit Community Cloud / HF Spaces for the prototype link) |
| MCP transport | stdio. `mcp_tools.py` starts `mcp_server` as a subprocess using the official `mcp` Python SDK |
| Vector DB | ChromaDB persistent client (embedded, on local disk) |
| Embeddings | `sentence-transformers`, CPU |
| Secrets | `.env` locally; host secrets manager when deployed; `credentials.json`/`token.json` git-ignored |
| Hosted demo note | Google OAuth may not work on a public host → use `local` backends there and record the Docs/Gmail flow locally for the video |

**Key dependencies:** `sentence-transformers`, `chromadb`, `scikit-learn`, `pandas`, `pydantic`, `python-dotenv`, `pyyaml`, `streamlit`, `mcp`, `groq`, `google-genai`, `openai`, `anthropic`, `mistralai`, `google-api-python-client`, `google-auth-oauthlib`, `notion-client`, `google-play-scraper`, `beautifulsoup4`, `requests`.

---

## 14. UI Layout (Streamlit)

| Tab | Content |
|---|---|
| **FAQ Assistant (M4)** | Welcome line, 3 example questions, "Facts-only. No investment advice." note, chat with citation + last-updated line |
| **Pipeline Stages** | One expander per stage (M4 01–04, M5 R1–R4, G2 retrieval) showing a file preview and counts |
| **Pulse & Explainer** | Rendered Weekly Pulse + Fee Explainer + validation badges (words, bullets, grounding) |
| **Approval** | Fee-issue evidence, exact doc JSON, exact email text, buttons: Approve both / doc only / draft only / Reject / Regenerate |
| **Run Log** | Latest `runs/<run_id>.json`, links to doc entry and draft ID |

---

## 15. Testing Strategy

| Level | Tests |
|---|---|
| Unit | PII masks; quote verifier; number grounding; word/bullet counters; token hash check; idempotency |
| Stage | Each R/G stage on a fixed 50-row fixture CSV with expected file schemas |
| Contract | MCP tools reject a missing, expired or mismatched token; no `send` tool listed |
| Integration | Full run with `local` backends; Reject path → 0 tool calls in run log |
| Golden outputs | Sample Q&A (M4) + one saved Pulse/Explainer reviewed by hand for tone and facts |

---

## 16. Traceability to PRD

| PRD requirement | Architecture element |
|---|---|
| FR-1.x Reviews input & PII | R1, `pii.py`, `scripts/fetch_reviews.py` |
| FR-2.1–2.4 Themes, top 3, quotes, fee | R2–R4, §6.3 |
| FR-3.x Weekly Pulse | G1, `weekly_pulse` prompt, validators |
| FR-4.x Fee Explainer (RAG) | G2, §5.4 retrieval, §6.4 grounding |
| FR-5.1 Approval gate | §7.1–7.2 approval.py + token |
| FR-5.2–5.3 Doc append, email draft | §7.3 MCP server tools |
| FR-5.5 Idempotency / retry | §7.3, §12 |
| §8 Config | §9 |
| G6 Saved stage outputs | §8 storage layout, §14 Pipeline Stages tab |

---

## 17. Web UI & Deployment (Vercel) — source of truth for hosting

Streamlit needs a long-running server, so it isn't hosted on Vercel. The hosted app is a **static web UI + FastAPI function** in **one Vercel project** that auto-deploys from GitHub. `streamlit_app.py` stays for local demos.

```mermaid
flowchart LR
    U([User browser]) -->|GET /| CDN[Vercel CDN<br/>public/index.html<br/>Stitch UI]
    U -->|POST /api/ask<br/>GET /api/meta| FN[Vercel Python Function<br/>api/server.py · FastAPI]
    FN --> RET[src/retriever.py<br/>guardrails · intent · rerank]
    RET --> EMB[ONNX all-MiniLM-L6-v2<br/>models/]
    RET --> DB[(ChromaDB<br/>data/05_vectordb → /tmp copy)]
    RET --> LLM[[Groq · LLM_MODEL]]
    GH[(GitHub repo)] -->|push = auto deploy| CDN & FN
```

| Layer | Path | Notes |
|---|---|---|
| UI | `public/index.html` (+ assets) | Served from the CDN at `/`. Interim UI now; the **Stitch** design replaces it (§17.2) |
| API | `api/server.py` | Entry point set in `pyproject.toml` (`[tool.vercel] entrypoint = "api.server:app"`) |
| Endpoints | `GET /api/health`, `GET /api/meta`, `POST /api/ask {question, debug?}` | `/api/ask` returns `{type, text, source_url, last_updated, used_llm, intent}` |
| Runtime deps | `requirements.txt` | fastapi, chromadb, onnxruntime, tokenizers, groq … (no torch, no streamlit) |
| Dev deps | `requirements-dev.txt` | scraping, Streamlit, uvicorn, pytest |
| Embeddings | `embedding.backend: onnx` | Same MiniLM model at ingestion and query time. The ONNX file is committed in `models/` (fetched with `scripts/download_model.py`) |
| Vector DB | `data/05_vectordb/` committed | Built locally by `run_pipeline.py`; copied to `/tmp` at cold start because Vercel's filesystem is read-only |
| Secrets | Vercel → Project → Settings → Environment Variables | `GROQ_API_KEY`, `LLM_PROVIDER`, `LLM_MODEL` (never in git) |
| Size | ~0.47 GB bundle | Near the 500 MB Python limit → set `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` |

**Data refresh:** corpus updates happen locally (`python run_pipeline.py`), then `git commit data/ && git push`, which redeploys. Vercel never scrapes.

### 17.1 Request flow
1. The browser loads `/` (static, from the CDN) and calls `GET /api/meta` for the welcome text, disclaimer and examples.
2. The user asks → `POST /api/ask`. The API runs the guardrails → retriever → LLM (or extractive fallback) and returns one citation plus the last-updated date.
3. The UI renders an answer card (type badge, text, source link, last updated). Personal details are masked in the user's own message bubble as well.

### 17.2 Stitch UI integration (pending the design export)
- Design is generated in Google Stitch from the prompt in `docs/stitch_prompt.md` and exported as `stitch_hdfc_fund_facts_assistant.zip`.
- The export (HTML + Tailwind/CSS + assets) is unpacked into `public/`, keeping the **API contract and element hooks** of the interim UI (`/api/meta`, `/api/ask`, answer-card fields).
- No backend change is needed. A UI change is only a commit to `public/`.

---

## 18. Milestone 5 as built (supersedes details in §6–§7 where they differ)
- **Modules:** `m5_pulse/` (r1_clean, r2_embed, r3_cluster, r4_insights, g1_pulse, g2_explainer, approval, mcp_client, run_pipeline) and `mcp_server/server.py`.
- **Clustering:** numpy k-means (k-means++ init, cosine), k ∈ 3..min(5, n/5) chosen by silhouette. No scikit-learn dependency.
- **LLM optional:** every LLM step has a validated fallback (keyword theme names, rule-based fee detection, template pulse, fact-chunk explainer bullets), so the workflow runs without an API key.
- **MCP transport:** stdio. The client starts the server as a subprocess per approval and passes a per-session `MCP_APPROVAL_SECRET`. The server verifies an HMAC-signed token with per-action payload hashes and a 15-minute expiry.
- **Backends:** `local` (notes_log.md/.jsonl and email_draft .md/.eml with `X-Unsent: 1`). Google Docs, Notion and Gmail are pluggable behind the same tool contract.
- **Hosting:** Milestone 5 runs locally or on Streamlit (`app_pages/weekly_pulse.py`). It isn't part of the Vercel function, because it starts an MCP subprocess and writes files.
