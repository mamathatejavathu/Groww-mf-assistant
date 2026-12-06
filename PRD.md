# PRD — Groww Review-to-Action AI Workflow (Weekly Pulse + Fee Explainer)

| Field | Value |
|---|---|
| Milestone | 5 (builds on Milestone 4) |
| Version | 1.1 (Draft) |
| Date | 2026-12-06 |
| Product | **Groww app, mutual funds** (same as Milestone 4) |
| Milestone 4 recap | Facts-only Groww MF FAQ assistant (RAG) over 5 HDFC Mutual Fund pages on Groww + official AMC/SEBI/AMFI pages. Uses MiniLM embeddings, ChromaDB, and a Groq LLM. |
| Owner | `<Your name>` |

---

## 1. Overview

Groww users leave thousands of public reviews. Many complain about money being "deducted" or "cut" when they redeem mutual funds, and these complaints usually come down to a misunderstood fee (exit load, stamp duty, expense ratio, etc.).

This milestone builds an AI workflow that:

1. **Analyses** a CSV of Groww's public reviews from the last 8–12 weeks and groups them into themes.
2. **Finds** the fee/charge users misunderstand most often.
3. **Generates**
   - a **Weekly Product Pulse** for the internal product team (≤250 words), and
   - a **Fee Explainer** for Support (≤6 bullets, facts only, 2 official links, "Last checked" date). It is **grounded through the Milestone 4 RAG pipeline**.
4. **Logs and shares** both outputs through **MCP tools behind an approval step**: append to a Notes/Doc and create an email draft (never sent).

**Expected example:** reviews say "money deducted when I redeemed my SIP" → Theme: *Charges & deductions confusion* → Fee issue: *Exit load on early redemption* → Pulse + exit-load explainer (cites the HDFC scheme page on Groww + SEBI/AMFI) → doc entry + Gmail draft.

> The fee issue is **not hard-coded**. Exit load is the expected hypothesis, but the pipeline must pick whichever fee the review data supports.

---

## 2. Problem

- The Groww product team has no regular, low-effort view of review sentiment.
- Support answers the same fee questions repeatedly with inconsistent wording.
- Going from insight to customer communication is manual, and writes to internal tools have no review step.

## 3. Goals & Non-Goals

### Goals
| # | Goal | Measure |
|---|---|---|
| G1 | Pull reliable themes from unstructured reviews | ≤5 themes; top 3 ranked |
| G2 | Find a real fee confusion grounded in reviews | ≥3 supporting reviews (target ≥5) |
| G3 | Controlled outputs | Pulse ≤250 words; explainer ≤6 bullets (checked in code) |
| G4 | Factual fee explanation | Built only from retrieved official chunks; 2 official links; "Last checked" |
| G5 | Human control over side effects | 0 MCP writes without explicit approval |
| G6 | Demo-friendly transparency | Every pipeline stage saves its output to disk |

### Non-Goals
- Investment advice, buy/sell opinions, or computing or comparing returns.
- Live app-store scraping inside the main pipeline (review collection is a separate, one-time step).
- Auto-sending email.
- Using third-party blogs as fee sources.

---

## 4. Users

| Persona | Need | Output used |
|---|---|---|
| Product Manager (Groww MF) | What's breaking or trending this week | Weekly Pulse + 3 action ideas |
| Support / Content Lead | A ready, accurate fee snippet | Fee Explainer |
| Operator (you) | Run, review, approve | Streamlit UI / CLI approval |

---

## 5. End-to-End Flow

```
reviews.csv (Groww, last 8–12 wks)
   │
   ▼  STAGE R1  Load & clean ─────────────► data/reviews/01_clean.csv
   ▼  STAGE R2  Embed reviews (MiniLM) ───► data/reviews/02_embeddings.npy
   ▼  STAGE R3  Cluster (k ≤ 5) + label ──► data/reviews/03_themes.json
   ▼  STAGE R4  Rank, quotes, fee detect ─► data/reviews/04_insights.json
   │
   ├─► STAGE G1 Weekly Pulse (LLM) ──────────────► outputs/weekly_pulse_<date>.md
   └─► STAGE G2 Fee Explainer
          ├─ query Milestone 4 ChromaDB (same embedder) ─► data/reviews/05_fee_retrieval.json
          └─ LLM writes grounded bullets ─────────────────► outputs/fee_explainer_<date>.md
   │
   ▼  APPROVAL GATE (Streamlit button / CLI y/n), shows outputs + exact MCP payloads
   │      ├─ Reject/Edit → regenerate or stop (0 tool calls)
   │      └─ Approve ↓
   ▼  MCP 1  append_to_doc(entry)        → Google Doc / Notion (fallback: outputs/notes_log.md)
   ▼  MCP 2  create_email_draft(...)     → Gmail draft (fallback: outputs/email_draft_<date>.md)
   ▼  runs/<run_id>.json  (inputs, outputs, approval decision, tool results)
```

---

## 6. Reuse from Milestone 4 (RAG stack)

Milestone 5 **reuses** the Milestone 4 pipeline. It does not rebuild it.

| M4 phase | Stored artifact | Used in M5 for |
|---|---|---|
| 1. Data loading (5 Groww pages + official pages) | `data/rag/01_raw/*.html`, `01_text/*.json` | Fee facts source |
| 2. Chunking | `data/rag/02_chunks.jsonl` | Retrieval units |
| 3. Embedding (`sentence-transformers/all-MiniLM-L6-v2`) | `data/rag/03_embeddings.npy` | Same model also embeds reviews |
| 4. Vector DB (ChromaDB) | `data/rag/04_chroma/` | Fee Explainer retrieval |
| Retrieval + Groq LLM | — | Explainer generation, theme labelling, Pulse writing |

**M4 corpus (5 required Groww pages; do not follow links inside them):**
1. AMC overview, HDFC Mutual Fund: https://groww.in/mutual-funds/amc/hdfc-mutual-funds
2. HDFC Large Cap Fund Direct Growth: https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth
3. HDFC Flexi Cap Direct Plan Growth: https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth
4. HDFC ELSS Tax Saver Fund Direct Plan Growth: https://groww.in/mutual-funds/hdfc-elss-tax-saver-fund-direct-plan-growth
5. HDFC Mid Cap Fund Direct Growth: https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth

**Corpus gap rule:** if the fee found in reviews isn't covered by the M4 corpus (e.g., stamp duty or a Groww platform charge), add **1–3 official pages** (SEBI / AMFI / HDFC MF / Groww's own pricing or help page) to the ingestion list and re-run M4 phases 1–4. Third-party blogs are not allowed.

---

## 7. Functional Requirements

### 7.1 Input: Reviews CSV
**FR-1.1** One CSV of public Groww reviews (Play Store and/or App Store) from the last 8–12 weeks. Target ≥200 rows, with MF-related reviews included.

| Column | Type | Req. | Notes |
|---|---|---|---|
| `review_id` | string | ✓ | unique |
| `date` | ISO date | ✓ | window filter |
| `rating` | 1–5 | ✓ | |
| `review_text` | string | ✓ | |
| `source` | string | | `play_store` / `app_store` |
| `app_version` | string | | |

**FR-1.2** Collection helper (separate script, run once): `scripts/fetch_reviews.py` using `google-play-scraper` for app id `com.nextbillion.groww`. Saves `data/reviews/00_raw.csv`.
**FR-1.3** Cleaning: dedupe, drop empty or very short (<4 words) reviews, filter to the date window, normalise whitespace and emoji. Log counts kept and dropped.
**FR-1.4** **PII scrub** (same rule as M4): mask PAN, Aadhaar, phone, email, account numbers, OTPs and reviewer names with regex before any LLM call or quote.

### 7.2 Step 1: Review Intelligence Layer
**FR-2.1 Clustering (max 5 themes).** Embed cleaned reviews with the **same MiniLM model**, then run KMeans with k chosen from 3–5 by silhouette score (k ≤ 5 is a hard cap). The LLM labels each cluster from ~15 sample reviews → `{name (≤4 words), description}`.
Expected themes (a hypothesis only; the data decides): *Charges & deductions*, *App bugs / login*, *SIP & order execution*, *Withdrawal / redemption delays*, *Customer support*.

**FR-2.2 Top 3 themes.** Score = `review_count × (1 + share of ratings ≤2)`. Keep the top 3.

**FR-2.3 Three real quotes.** One per top theme where possible: verbatim, PII-masked, 10–40 words. Each must be an exact substring of a `review_text` (checked in code) and carries its `review_id`.

**FR-2.4 Fee confusion detection.**
1. Keyword pre-filter (in config): `exit load, expense ratio, stamp duty, charge, charges, fee, deducted, deduction, cut, less amount, commission, brokerage, DP charge, hidden, extra`.
2. The LLM classifies matching reviews into specific fee issues → `{fee_name, confusion_summary (user belief vs. actual), review_ids}`.
3. Pick the issue with the most mentions. Threshold: ≥3 reviews. Otherwise set `low_confidence: true` and show it at approval.

**Output: `data/reviews/04_insights.json`**
```json
{
  "product": "Groww – Mutual Funds",
  "window": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
  "total_reviews": 0,
  "themes": [{"name": "", "description": "", "review_count": 0, "avg_rating": 0.0, "neg_share": 0.0}],
  "top_themes": ["", "", ""],
  "quotes": [{"review_id": "", "text": "", "theme": ""}],
  "fee_issue": {
    "fee_name": "Exit load",
    "confusion_summary": "",
    "mention_count": 0,
    "supporting_review_ids": [],
    "low_confidence": false
  }
}
```

### 7.3 Step 2: Weekly Product Pulse (internal)
**FR-3.1** ≤250 words (counted in code; regenerate once, then trim).
**FR-3.2** Fixed sections:
1. **Top Themes**: 3 themes, one line each, with volume and % negative
2. **What Users Say**: the 3 verified quotes, unchanged
3. **Key Observation**: what's going wrong or trending (includes the fee confusion signal)
4. **Action Ideas**: exactly 3 (e.g., show the exit-load amount on the redeem screen before confirming; add a fee tooltip on the scheme page; add an in-app FAQ entry from the M4 assistant)

**FR-3.3** Uses only `04_insights.json`. No outside facts, no return or performance figures.

### 7.4 Step 3: Fee Explainer (customer-facing, RAG-grounded)
**FR-4.1** Topic = `fee_issue.fee_name` from Step 1 (checked in code).
**FR-4.2** Retrieval: build 2–3 queries from the fee issue (e.g., "exit load HDFC Mid Cap", "exit load definition SEBI") → top-k chunks from the **M4 ChromaDB** using the same embedder. Save to `05_fee_retrieval.json` (query, chunk_id, score, url).
**FR-4.3** Format:
- Title: **Understanding `<fee_name>` on Groww mutual funds**
- **≤6 bullets**: what it is, when it applies, how it's calculated, example values from the HDFC scheme pages as stated there, where to check it in the app or on the scheme page, and what it is not (e.g., not a Groww platform fee, if the sources say so)
- **2 official source links**, taken only from retrieved chunk URLs (Groww scheme/AMC page, HDFC MF, SEBI or AMFI)
- `Last checked: <ingestion date from M4 metadata>`

**FR-4.4** Tone: neutral, facts only, no advice, no performance claims. Same system-prompt rules as the M4 assistant.
**FR-4.5** Every number in the bullets must appear in a retrieved chunk. Otherwise remove the bullet (post-generation check).

### 7.5 MCP Actions (approval-gated)
**FR-5.1 Approval gate (mandatory).** The Streamlit UI (or CLI) shows:
- the Weekly Pulse and Fee Explainer
- the fee-issue evidence (count + supporting quotes)
- the exact JSON for the doc entry and the exact email subject and body
- buttons: **Approve both · Approve doc only · Approve draft only · Reject · Regenerate**

No MCP tool runs before approval. The decision is logged with a timestamp in `runs/<run_id>.json`.

**FR-5.2 Action 1: `append_to_doc`**
```json
{
  "date": "YYYY-MM-DD",
  "top_themes": ["", "", ""],
  "weekly_pulse": "<markdown>",
  "identified_fee_issue": "Exit load — <confusion_summary>",
  "explanation_bullets": ["", "..."],
  "source_links": ["https://groww.in/mutual-funds/...", "https://www.sebi.gov.in/..."]
}
```
Append only, under a dated heading. Idempotency key = `date + run_id`.

**FR-5.3 Action 2: `create_email_draft`**
- Subject: `Weekly Product Pulse + Customer Clarification — <YYYY-MM-DD>`
- Body: (1) Weekly Product Pulse, (2) Fee Explanation labelled **"Reusable support snippet"**, followed by the M4 disclaimer: *"Facts-only. No investment advice."*
- **Draft only.** OAuth scope `gmail.compose`. No send tool is exposed.

**FR-5.4 Tool registry**
| Tool | Inputs | Backend (config) | Fallback |
|---|---|---|---|
| `append_to_doc` | `doc_id`, `entry` | Google Docs API / Notion API (via MCP server) | `outputs/notes_log.md` |
| `create_email_draft` | `to?`, `subject`, `body` | Gmail API drafts (via MCP server) | `outputs/email_draft_<date>.md` |

**FR-5.5** On tool failure: show the error, keep the outputs, allow a retry. Retries must not duplicate the doc entry.

---

## 8. Configuration

All models, paths and parameters live in `config.yaml`. Secrets and the model ID live in `.env`.

**`config.yaml`**
```yaml
product: "Groww – Mutual Funds"

embedding:
  model: sentence-transformers/all-MiniLM-L6-v2   # same for M4 ingestion, M4 retrieval, M5 reviews
  batch_size: 64
  normalize: true

vector_db:
  provider: chromadb
  persist_dir: data/rag/04_chroma
  collection: groww_mf_faq
  top_k: 5

llm:
  provider: groq            # groq | gemini | openai | anthropic | mistral
  temperature: 0.2
  max_tokens: 800
  # model ID is read from .env (LLM_MODEL)

reviews:
  input_csv: data/reviews/00_raw.csv
  window_weeks: 10          # 8–12
  min_words: 4
  max_themes: 5
  top_themes: 3
  quotes: 3
  fee_keywords: [exit load, expense ratio, stamp duty, charge, fee, deducted, cut, commission, brokerage, hidden]
  fee_min_mentions: 3

outputs:
  pulse_max_words: 250
  explainer_max_bullets: 6
  explainer_sources: 2

mcp:
  doc_backend: google_docs  # google_docs | notion | local
  doc_id: "<DOC_ID>"
  email_backend: gmail      # gmail | local
  email_to: ""              # optional, draft only
  require_approval: true    # cannot be disabled in v1
```

**`.env`**
```
LLM_PROVIDER=groq
LLM_MODEL=qwen/qwen3.8-27b        # as specified; confirm exact ID in Groq console
GROQ_API_KEY=...
GEMINI_API_KEY=...
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
MISTRAL_API_KEY=...
GOOGLE_OAUTH_CLIENT_SECRET_FILE=credentials.json
NOTION_API_KEY=...
```
A thin `llm_client.py` adapter exposes one `generate(messages, json_schema=None)` call for all five providers. Switching provider only changes `.env`/config.

---

## 9. Repository Structure

```
groww-mf-assistant/
├─ config.yaml · .env.example · requirements.txt · README.md · PRD.md
├─ m4_rag/                     # Milestone 4 (reused)
│   ├─ 01_load.py  02_chunk.py  03_embed.py  04_index.py  retrieve.py  app_faq.py
├─ m5_pulse/
│   ├─ r1_clean.py             # load, filter, PII scrub
│   ├─ r2_embed.py             # MiniLM embeddings of reviews
│   ├─ r3_cluster.py           # KMeans k≤5 + LLM labels
│   ├─ r4_insights.py          # ranking, quotes (verified), fee detection
│   ├─ g1_pulse.py             # Weekly Pulse + word limit
│   ├─ g2_explainer.py         # ChromaDB retrieval + grounded bullets
│   ├─ approval.py             # approval gate (Streamlit/CLI)
│   ├─ mcp_tools.py            # append_to_doc, create_email_draft (client)
│   └─ run_pipeline.py         # orchestrator
├─ mcp_server/                 # small MCP server wrapping Docs/Notion + Gmail drafts
├─ common/  llm_client.py · pii.py · config.py
├─ scripts/fetch_reviews.py
├─ data/
│   ├─ rag/  01_raw/ 01_text/ 02_chunks.jsonl 03_embeddings.npy 04_chroma/
│   └─ reviews/ 00_raw.csv 01_clean.csv 02_embeddings.npy 03_themes.json 04_insights.json 05_fee_retrieval.json
├─ outputs/  weekly_pulse_*.md · fee_explainer_*.md · notes_log.md · email_draft_*.md
├─ runs/     <run_id>.json
└─ ui/streamlit_app.py         # tabs: FAQ assistant (M4) · Weekly Pulse (M5) · Approval
```

---

## 10. Non-Functional Requirements

| Area | Requirement |
|---|---|
| Transparency | Every stage saves its output to disk and shows it in the UI (demo of each RAG/analysis stage) |
| Accuracy | Quotes substring-verified; explainer numbers present in retrieved chunks |
| Compliance | Facts only, no advice, no returns computed; official sources only; disclaimer on all customer text |
| Privacy | PII masked before LLM calls and storage; UI rejects PII input (M4 rule) |
| Control | Approval required for every external write; no send capability |
| Reproducibility | Config-driven, fixed seeds for KMeans, temperature ≤0.3 |
| Performance | < 2 min end-to-end for ≤1,000 reviews (excluding approval wait) |

---

## 11. Acceptance Criteria

| ID | Criterion |
|---|---|
| AC-1 | `python -m m5_pulse.run_pipeline` (or the Streamlit "Run" button) runs end to end on the sample CSV |
| AC-2 | Stage files R1–R4, G1, G2 exist and open in the UI |
| AC-3 | ≤5 themes; exactly 3 top themes |
| AC-4 | 3 quotes, each a verified substring with `review_id` |
| AC-5 | 1 fee issue with ≥3 supporting reviews (or a visible `low_confidence` flag) |
| AC-6 | Pulse ≤250 words, 4 sections, exactly 3 actions |
| AC-7 | Explainer ≤6 bullets, topic = detected fee, 2 official links from retrieved chunks, "Last checked: <date>" |
| AC-8 | Reject → 0 MCP calls (shown in run log) |
| AC-9 | Approve → new dated doc entry with all 6 fields |
| AC-10 | Approve → Gmail draft with correct subject and both sections; not sent |

---

## 12. Deliverables

- [ ] Working prototype link (Streamlit) **or** ≤3-min demo video showing the stages → approval → doc entry → draft
- [ ] Weekly Product Pulse (MD/PDF)
- [ ] Notes/Doc snippet showing the appended entry
- [ ] Email draft screenshot/text
- [ ] Reviews CSV sample (`data/reviews/sample_reviews.csv`)
- [ ] Source list, 4–6 URLs (Groww HDFC scheme/AMC pages + SEBI/AMFI/HDFC MF pages used by the explainer + review source)
- [ ] README: how to run · where MCP approval happens (`m5_pulse/approval.py` + UI tab) · which fee issue was found, with mention count and sample quotes

---

## 13. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Few MF-specific reviews (Groww reviews are mostly about stocks/F&O) | Filter with MF keywords; widen window to 12 weeks; note it in README |
| Detected fee not in M4 corpus | Corpus gap rule (§6): add 1–3 official pages, re-index |
| Groww pages render with JS / layout changes | M4 loader uses rendered HTML or embedded JSON; raw HTML stored for audit |
| LLM makes up quotes or fee numbers | Substring check; number-in-chunk check; drop failing items |
| Wrong Groq model ID | Model read from `.env`; startup check calls the provider's list-models endpoint |
| Accidental email send | `gmail.compose` scope only; no send tool |
| Duplicate doc entries | Idempotency key `date + run_id` |

---

## 14. Phased Plan

| Phase | Scope | Output |
|---|---|---|
| P0 | Confirm M4 index is built (phases 1–4) and the config is shared | `data/rag/*` ready |
| P1 | Collect + clean reviews (R1) | `00_raw.csv`, `01_clean.csv` |
| P2 | Embed + cluster + label (R2–R3) | `02_embeddings.npy`, `03_themes.json` |
| P3 | Insights: rank, quotes, fee detection (R4) | `04_insights.json` |
| P4 | Pulse + RAG-grounded Fee Explainer (G1–G2) | `outputs/*.md` |
| P5 | Approval gate + MCP tools (Docs/Notion, Gmail draft) | doc entry, draft |
| P6 | Streamlit tabs, README, sample outputs, demo video | deliverables |

---

## 15. Open Questions

1. Doc target: Google Docs or Notion? (Local fallback is always on.)
2. Email draft recipient: blank, or a fixed internal alias?
3. Exact Groq model ID: confirm `qwen/qwen3.8-27b` is available on your Groq account; otherwise set another ID in `.env`.
4. If reviews point to a non-MF fee (e.g., brokerage/DP charges on stocks), should the explainer still cover it, or be limited to MF fees to match the M4 scope?
