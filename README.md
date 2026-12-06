# Groww MF FAQ Assistant (RAG demo)

A facts-only FAQ assistant for HDFC Mutual Fund schemes listed on Groww. It answers questions like expense ratio, exit load, minimum SIP, ELSS lock-in, riskometer, benchmark and tax, using **only official public pages**, with **one source link** in every answer. It gives no advice and makes no performance claims.

Each RAG stage saves its output to disk, so the whole pipeline can be shown step by step.

![Web UI](docs/web_ui_screenshot.png)

## Scope
- **AMC:** HDFC Mutual Fund (Groww AMC page)
- **Schemes:** HDFC Large Cap, HDFC Flexi Cap, HDFC ELSS Tax Saver, HDFC Mid Cap (all Direct Growth)
- Only these 5 URLs are scraped. Links inside them are not followed. See `docs/sources.md`.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python scripts/download_model.py  # ONNX all-MiniLM-L6-v2 (pinned + checksum)
python -m src.phase1_setup        # creates folders and copies .env.example -> .env
# edit .env: set GROQ_API_KEY (and LLM_MODEL if different)
```

## Run the pipeline (phases 2–6)
```bash
python run_pipeline.py                  # live scrape → load → chunk → embed → store → verify
python run_pipeline.py --from chunk     # resume from a phase: scrape|load|chunk|embed|store
```
Or phase by phase:
| Phase | Command | Output |
|---|---|---|
| 1 Directory | `python -m src.phase1_setup` | folders, `.env` |
| 2 Scrape | `python -m src.phase2_scrape` | `data/01_raw/*.html`, `manifest.json` |
| 3 Load | `python -m src.phase3_load` | `data/02_loaded/*.json`, `load_report.json` |
| 4 Chunk | `python -m src.phase4_chunk` | `data/03_chunks/chunks.jsonl`, `chunk_stats.json` |
| 5 Embed | `python -m src.phase5_embed` | `data/04_embeddings/embeddings.npy`, `ids.json`, `embedding_meta.json` |
| 6 Store | `python -m src.phase6_store` | `data/05_vectordb/` (ChromaDB) |
| Verify | `python -m src.verify_vectordb` | `data/05_vectordb/verify_report.json` |

## Ask questions
```bash
uvicorn api.server:app --port 8000                           # web UI + API → http://localhost:8000
streamlit run streamlit_app.py                               # Streamlit UI (local demo)
python -m src.retriever "What is the exit load of HDFC Mid Cap?"   # CLI
python -m src.make_sample_qa                                 # regenerates docs/sample_qa.md
pytest -q                                                    # guardrail + retrieval tests
```

## Configuration
- `config.yaml`: sources, scraping, chunking, embedding model/backend, ChromaDB collection, retrieval (`top_k`, `min_similarity`), guardrail links, UI text.
- `.env`: `LLM_PROVIDER` (groq | gemini | openai | anthropic | mistral), `LLM_MODEL`, API keys.
- Embedding model: `sentence-transformers/all-MiniLM-L6-v2`, run as ONNX by default (`embedding.backend: onnx`; `sentence_transformers` is also supported). The same model is used for ingestion and retrieval, and the collection records it and refuses a mismatch.
- If no API key is set, or the LLM fails, answers fall back to **extractive** text from the best-matching fact chunk. Everything still works offline.

## Chunking strategy
Groww scheme pages are mostly label → value facts. The pipeline uses a **hybrid** strategy:
- **Fact chunks:** one per field, self-contained with the scheme name, e.g. `HDFC Mid Cap Fund Direct Growth — Exit load: Exit load of 1% if redeemed within 1 year.`
- **Section chunks:** one per heading, split recursively above 900 characters with a 120-character overlap.
- Performance sections (returns, rankings, calculator, compare, holdings) are excluded. Section chunks that only repeat a fact are dropped.

## Guardrails
| Case | Behaviour |
|---|---|
| PAN / Aadhaar / phone / email / OTP / account number | Blocked; message hidden in the UI; not logged |
| "Should I buy…", "which is best", prompt injection | Polite refusal + AMFI investor-education link |
| Returns / CAGR / performance | No numbers; link to the HDFC MF factsheet |
| Other AMCs | Out of scope + AMC page link |
| Fact asked without a scheme | Asks which scheme (ELSS lock-in is resolved automatically) |
| LLM output | ≤3 sentences, URLs stripped, blocklist check → extractive fallback; citation always comes from a retrieved chunk |

## Known limits
- **Statement downloads aren't in the 5 pages.** These questions get a "not in sources" reply with HDFC MF's official statement page link.
- Fact extraction uses regexes over page text (plus `__NEXT_DATA__` if present). If Groww changes its page layout, check `data/02_loaded/load_report.json` for missing fields.
- Facts change over time. Re-run the pipeline before a demo; every answer shows the date it was last fetched.
- Only 5 pages are indexed (Milestone 4 asks for 15–25 URLs). Add more official pages in `config.yaml → sources`.

## Deploy (Vercel, auto-deploy from GitHub)
Static UI in `public/` plus FastAPI in `api/server.py`, in one Vercel project. Full steps are in `implementation.md` §12.
Environment variables to add in Vercel: `GROQ_API_KEY`, `LLM_PROVIDER=groq`, `LLM_MODEL=<model id>`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`.
Refresh the data locally (`python run_pipeline.py`), then commit and push to redeploy.

## Offline snapshots (for testing only)
`tests/fixtures/html/` holds reconstructed snapshots of the 5 pages, so the pipeline runs where groww.in can't be reached:
`python run_pipeline.py --offline tests/fixtures/html`. Use the live scrape for the real corpus.

## Milestone 5 — Weekly Pulse + Fee Explainer (approval-gated MCP)
```bash
python scripts/fetch_reviews.py           # real Play Store reviews, last 10 weeks → data/reviews/00_raw.csv
python -m m5_pulse.run_pipeline           # themes → pulse → fee explainer → asks for approval → MCP actions
streamlit run streamlit_app.py            # Weekly Pulse opens by default; FAQ Assistant is in the top menu
```
- **Where MCP approval happens:**
  - UI: the *Approval & MCP actions* tab (Approve both / doc only / draft only / Reject)
  - CLI: the prompt at the end of `m5_pulse/run_pipeline.py`
  - Enforced inside the MCP tools by `m5_pulse/approval.verify_token()`. Each token is signed, expires, and is bound to the exact payload.
- **MCP tools** (`mcp_server/server.py`, stdio): `append_to_doc` → `outputs/notes_log.md`; `create_email_draft` → `outputs/email_draft_*.md` + `.eml` (draft, never sent). There is no send tool.
- **Fee issue identified from reviews:** filled in by the run. See `data/reviews/04_insights.json → fee_issue` (on the synthetic test data it's *Exit load*).
- **Outputs:** `outputs/weekly_pulse_<date>.md`, `outputs/fee_explainer_<date>.md`, `outputs/notes_log.md`, `outputs/email_draft_*`, `runs/<run_id>.json`.
- Format examples from synthetic data are in `docs/m5_example_synthetic/` (not deliverables).

## Docs
`PRD.md` · `architecture.md` (§17 hosting) · `implementation.md` · `docs/sources.md` · `docs/sample_qa.md` · `docs/disclaimer.md` · `docs/stitch_prompt.md`
