# Local n8n integration test results (13 Dec 2026)

Environment: M4 MacBook Air, Ollama + `qwen3:8b`, n8n 2.45.4 in Docker, API on port 8010. Data: synthetic only.
Observed by the project owner on her machine; runs are in the `runs` table of `data/beautypulse.db`.

| Run | Scenario | Fixture | Result |
|---|---|---|---|
| 1 | Main path | synthetic corpus, first 10 rows | 10/10 processed in 64 s; every node green |
| 2 | Safety branch | `n8n_safety.csv` | 4/4 processed, 3 queued, 3 simulated alerts |
| 3 | Review branch (v1) | `n8n_review.csv` | 4 queued, 1 alert (R03, LLM flagged). Exposed two safety-logic gaps (below) |
| 4 | Review branch (v2) | `n8n_review_v2.csv` | 4/4 processed, 4 queued, 2 alerts |
| 5 | Ollama down | `n8n_outage.csv` | 4 failed, 4 queued, 1 lexicon alert (O01); `/process` returned 503; n8n error branch ran |
| 6 | (orphan) | n/a | Empty run row created by the failure-logging endpoint; fixed, see below |
| 7 | Recovery | same | 4/4 recovered, 0 failures, no duplicate extractions or alerts |
| 8 | Duplicates | same | 0 rows ingested, 0 processed, 0 new alerts |

## Defects found by these tests and fixed
1. **Weak safety terms never alerted** ("chhote daane aaye" after use). A weak term in the same sentence as a use or time cue
   ("ke baad", "after", "lagate hi") now escalates to an alert. Uncertain causation does not suppress it.
2. **Negation leaked across clauses** ("red patches, not sure ..."), and "pata nahi" counted as a negator. Negation is now clause-local
   and uncertainty phrases are ignored.
3. **Whole-batch LLM failure returned 200**, so the n8n error branch could not fire. `/process` now returns 503 in that case.
4. **Failed rows were never retried.** Rows that failed only because the LLM was unreachable are retried on the next run,
   after their derived rows are cleared, so nothing is duplicated.
5. **Orphan run (run 6).** `/workflow/event` without a run id now creates a run that is already finished
   (`trigger = n8n_event`). Existing unfinished runs older than 30 min are auto-closed at API start-up (record kept, one log line added).
6. **Stale queue entries.** Open entries caused only by an LLM failure on a review that was later analysed OK are marked
   `resolved / auto_recovered` (kept for audit). `GET /integrity` and the Automation Centre list any remaining inconsistency.

## Known limitation
If a human resolves a queue entry for a row that failed during an outage, a later automatic retry clears and recreates its queue
entry. Resolve outage items after recovery.

These are integration tests on synthetic fixtures written by the project author. They show the plumbing works; they are not
measurements of model accuracy.
