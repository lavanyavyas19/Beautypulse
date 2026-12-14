# BeautyPulse AI: Revised MVP Implementation Plan (v2)

Status: **awaiting approval. No implementation has started.**
Date: 13 Dec 2026. Interview: Sat 19 Dec 2026. Supersedes the 42-hour plan in the discovery report.

BeautyPulse is an AI intelligence layer. It reads free-text reviews and emits structured insight, alerts and routing recommendations. It stores no orders, stock, customers or tickets, and it is not an ERP, CRM or ticketing tool. It is an unaffiliated portfolio project and does not imply any relationship with Pilgrim.

## 1. Final MVP scope

| Area | In the MVP |
| --- | --- |
| AI | Hinglish and English reviews → one LLM call returning validated JSON: aspect-level sentiment, issue type, severity (1 to 3), safety flag with reason, language, evidence spans, confidence |
| Safety | Deterministic lexicon (English and Hinglish terms such as rash, burning, allergy, swelling, jalan, khujli, daane) unioned with the LLM flag, so a model miss cannot silently drop a reaction |
| Routing | YAML rules map issue type, severity and safety to a recommended team (Quality and Safety, Product, Packaging and Supply, Marketing and Claims, Customer Experience). Output is a recommendation record, never a ticket |
| Human review | Safety cases and low-confidence or invalid outputs go to a review queue inside the Analyser screen; approve or override; overrides are stored |
| Automation | n8n workflow calling the Python API (section 2) |
| Reporting | Weekly intelligence brief written from SQL aggregates; every cited review ID is machine-checked |
| Screens (exactly 3) | Intelligence Dashboard, AI Review Analyser, Automation Centre |
| Evaluation | Script producing real metrics on a frozen test set, shown in the Automation Centre |

Retained from your list: Hinglish analysis, aspect-based sentiment, complaint classification, safety detection, structured outputs, evidence extraction, conditional routing, human review, automated reporting.

## 2. Exact AI and automation components

**AI (one primary LLM, local via Ollama):**

1. `extract`: prompt plus Pydantic schema; one repair retry on invalid JSON; then the row goes to the review queue with the error.
2. `safety_rules`: lexicon check, always run, independent of the LLM.
3. `weekly_brief`: same LLM, input is aggregates and quoted review IDs only; `citation_check` rejects any ID not in the database.

Model choice depends on your Mac's RAM: 16 GB or more, Qwen3 8b (5.2 GB download); 8 GB, Qwen3 4b (2.5 GB). Sizes are from the [Ollama library page](https://ollama.com/library/qwen3). The licence is not shown there, so I will check the model card before you rely on it. A 10-row Hinglish smoke test decides whether the model is usable. If it is clearly unusable, I stop and ask you before changing backend (the only alternative, Gemini's free tier, takes public or synthetic text only because of Google's data terms).

**Automation (n8n, built immediately after the core pipeline passes its tests):**

| Trigger | Flow |
| --- | --- |
| Manual or Schedule (weekly) | HTTP Request → `POST /process-batch` → IF safety cases > 0 → write to Alerts outbox → IF low confidence → review queue → `POST /weekly-report` |
| Error branch | Any failed node writes to the run log and Automation Centre; rows are never dropped |

No email, Slack or other external account is used. Notifications go to a local "Alerts outbox" table, clearly labelled as simulated. n8n's Sustainable Use License permits self-hosted internal or personal non-commercial use ([licence](https://github.com/n8n-io/n8n/blob/master/LICENSE.md)). It runs on your Mac in Docker or via `npx`; creating its owner account is local only.

## 3. Approved data acquisition strategy

**Rule:** a dataset is used only if its permission is verified. Unverified means excluded.

| Data | Source | Use |
| --- | --- | --- |
| Dev set, about 40 rows | Claude-generated synthetic, spec and prompt committed; you spot-check 20 | Prompt tuning only. Labelled `is_synthetic=1` |
| Test set, 30 rows | **Written and labelled by you**: 20 Hinglish, 10 English; at least 8 safety positives and 6 hard negatives (for example "no jalan, bahut gentle hai") | Frozen. Run once per prompt version. Never used for tuning |
| Dashboard demo corpus, about 300 rows | Synthetic, generated from a fictional catalogue (for example "Demo Serum A"); injected weekly trend for the dashboard | Labelled synthetic everywhere |
| Real Pilgrim references | 10 products (below) in a separate `product_reference` table | Context only. **Never joined to any review, real or synthetic** |

**Excluded for now:** Amazon Reviews 2023 (its pages state no licence; ask the maintainers later), Kaggle and Hugging Face Sephora sets (licence or provenance unverified), the Mendeley synthetic set (adds nothing), SemEval Hinglish (CC BY 4.0, verified, but not needed for the MVP), and every scraped Pilgrim, Nykaa or marketplace review.

**Pilgrim product references (public facts only):** these come from Pilgrim's own product and collection pages, which its `robots.txt` leaves open to named AI crawlers. I could not read its terms of service (blocked by `robots.txt`). Pages were served from cache dated 17 Nov to 9 Dec, so prices and ratings may be stale. Check each in your browser and record the observation date.

| # | Product | Category | Official page | Observed |
| --- | --- | --- | --- | --- |
| 1 | 2% Hyaluronic Acid Hydration Super Serum | Skincare, serum | [link](https://discoverpilgrim.com/products/2-hyaluronic-acid-hydration-super-serum) | ₹545, 30 ml, 4.9 (268) |
| 2 | 10% Vitamin C Face Serum | Skincare, serum | [link](https://discoverpilgrim.com/products/10-vitamin-c-face-serum-for-daily-brightness) | from ₹493, 4.6 (5.4k) |
| 3 | 10% Niacinamide Face Serum | Skincare, serum | [link](https://discoverpilgrim.com/products/10-niacinamide-face-serum-for-acne-marks) | ₹439 to ₹465, 4.6 (5k) |
| 4 | Korean Hydra Glow Moisturizer | Skincare, moisturiser | [link](https://discoverpilgrim.com/products/korean-rice-water-hydra-glow-moisturizer) | from ₹356, 4.7 (447) |
| 5 | Korean White Lotus Tinted Day Cream SPF 50 | Skincare, sun | [link](https://discoverpilgrim.com/products/white-lotus-day-cream-spf-50-pa-with-camellia-yugdugu) | ₹408, 4.6 (405), was out of stock |
| 6 | Redensyl & Anagain Hair Growth Serum | Haircare | [link](https://discoverpilgrim.com/products/3-redensyl-4-anagain-hair-growth-serum) | from ₹619, 4.7 (7.6k) |
| 7 | Non-Drying Anti-Dandruff Shampoo | Haircare | [link](https://discoverpilgrim.com/products/australian-tea-tree-non-drying-anti-dandruff-shampoo) | from ₹323, 4.7 (781) |
| 8 | Dream Matte Tinted Serum Foundation | Makeup | [link](https://discoverpilgrim.com/products/dream-matte-serum-foundation) | from ₹348, 4.9 (250) |
| 9 | Matte Me Up! Serum Bullet Lipstick | Makeup | [link](https://discoverpilgrim.com/products/matte-me-up-bullet-lipstick) | from ₹298, 4.6 (566) |
| 10 | 25% AHA 2% BHA 5% PHA Peeling Solution | Skincare, exfoliant | [link](https://discoverpilgrim.com/products/25-aha-2-bha-5-pha-peeling-solution) | ₹430, 4.6 (7.7k) |

Store only short factual fields: name, category, URL, size, observed price and date, observed rating and count. Do not copy marketing copy, consumer-study claims or review text. I left out the Salicylic Acid serum because its page contradicts itself on acid strength (2% vs 1%).

**Images:** I could not verify any permission to reuse Pilgrim images. Default: no Pilgrim images in the repo or UI; category icons and plain text cards instead, with a "View on official site" hyperlink. No hotlinking to Pilgrim's image CDN. Optional after the interview: ask Pilgrim in writing for permission. Footer: "Independent portfolio project, not affiliated with or endorsed by Pilgrim. Trademarks belong to their owners."

## 4. Minimal technology stack

Python 3.11+, Pydantic, SQLite, FastAPI (API only, used by n8n and the UI), Streamlit with Plotly, Ollama (one model), n8n (self-hosted), pytest, ruff. No embeddings, clustering, RAG, agents or second LLM backend. Nothing requires an account, key or payment.

## 5. Development sequence and effort

About **15.5 hours** in total, of which about 2.5 are your own writing and labelling. Estimates assume Claude Code writes most code and you review.

| Block | When | Hours | Work | Gate |
| --- | --- | --- | --- | --- |
| 0 | Mon 14 | 1.5 | Separate repo, schema, taxonomy, Ollama install, model smoke test | Model chosen on evidence |
| 1 | Mon 14 | 3.0 | `product_reference` table, dev set, your 30-row test set, labelling | Test set frozen |
| 2 | Tue 15 | 3.0 | Extraction, validation, safety lexicon, routing, SQLite, CLI | Pipeline runs on all rows |
| 3 | Tue 15 | 1.0 | Eval script, baselines (majority class, lexicon-only), first real metrics | `EVAL.md` generated |
| 4 | Wed 16 | 2.0 | FastAPI endpoints, n8n workflow with branches and error path | n8n run completes end to end |
| 5 | Wed 16 and Thu 17 | 2.5 | Three Streamlit screens | Demo works offline |
| 6 | Thu 17 | 1.0 | Weekly brief and citation check | 100% cited IDs valid |
| 7 | Thu 17 | 1.5 | pytest, README, `DATA_PROVENANCE.md`, demo script | Tests green |

Fri 18 and Sat 19: interview preparation only (about 2 hours of buffer, no new features). **Cut line:** if more than 16 hours are used by Thursday noon, replace the LLM-written brief with a template filled from the aggregates.

## 6. Acceptance criteria

| # | Criterion (pass or fail) |
| --- | --- |
| 1 | Every input row ends in a terminal state (done or queued). Injected bad JSON, timeout and Ollama-down cases are tested and lose no rows |
| 2 | Every row has `source` and `is_synthetic`. No synthetic row is linked to a real product. No Pilgrim review text or image is in the repo |
| 3 | n8n workflow JSON is committed. Manual and schedule triggers run end to end, the safety branch and error branch each fire in a test, and the run appears in the Automation Centre |
| 4 | Three screens work with the network off. A permanent "synthetic and public data" badge is visible. Evidence spans are highlighted in the Analyser |
| 5 | Review queue override is saved and shown in the next evaluation run |
| 6 | Every review ID cited in the weekly brief exists in the database (automated check) |
| 7 | `EVAL.md` reports, from the script, on the frozen test set: issue-type macro-F1, aspect-sentiment accuracy, safety recall and precision, valid-JSON rate before and after retry, p50 and p95 latency. Each has its sample size and a 95% interval; Hinglish and English are separate; every safety miss is listed |
| 8 | pytest passes (routing table, lexicon, schema, mocked-LLM integration, failure injection, idempotent re-run) and ruff is clean |
| 9 | `make demo` works with no API key, account or paid service |
| 10 | The demo runs in 7 minutes or less in two rehearsals |

Metric targets (aims, not promised results): safety recall at least 0.90, valid JSON after retry at least 95%. With 30 test rows the intervals will be wide; the README says so. No number is quoted anywhere that the script did not produce.

## 7. Deferred until after the interview

Gemini or Groq backends; embeddings and emerging-issue clustering; RAG; tool-calling agent; product-level unmet-needs analysis; SemEval Hinglish benchmark; Amazon Reviews 2023 (needs a confirmed licence); real email or Slack notifications; Pilgrim image use (needs written permission); Shopify, helpdesk or ERPNext integrations; fine-tuning; hosting.

## 8. Items I need from you before starting

1. Your Mac's chip and RAM.
2. Permission to install Ollama, the Python dependencies and n8n on your Mac (Docker, or `npx` if you prefer to avoid Docker).
3. Confirmation that the repo is the BeautyPulse folder with its own `git init`, with LEVIATHAN and GDELT untouched.
4. Confirmation that notifications stay simulated (a local Alerts outbox, no external accounts).
5. Your OK for the 10 product references, after you check them in your browser.
