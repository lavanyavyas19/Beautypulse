# n8n scenario tests (fresh IDs, no effect on earlier records)

Fixtures live in `data/fixtures/` (16 rows, IDs `N8N-S*`, `N8N-R*`, `N8N-V*`, `N8N-O*`; `N8N-R*` was run once and is kept as is). The frozen test set is not involved.
For each scenario open the **Settings** node in n8n and set the three values, then click *Execute workflow*.
`id_prefix` makes the run touch only that fixture, so the remaining demo rows and earlier results stay as they are.

| # | ingest_path | id_prefix | batch_size | Expected |
|---|---|---|---|---|
| 1 Safety alert branch | data/fixtures/n8n_safety.csv | N8N-S | 10 | `has_alerts` true: "Log simulated alert" node runs; 3 simulated alerts (S01-S03), S04 clean |
| 2 Human review branch (v2, fresh IDs) | data/fixtures/n8n_review_v2.csv | N8N-V | 10 | All 4 queued. V01, V02 negated: no alert. V04 (new bumps after use, uncertain cause): lexicon alert. V03 (redness, no use cue): alert only if the LLM flags it. So 1 or 2 alerts. "Log review queue" runs |
| 3 Ollama down | data/fixtures/n8n_outage.csv | N8N-O | 10 | Stop Ollama first. `/process` returns 503, red error branch runs, "Log failure" writes an error to the run log. O01 still gets a lexicon alert |
| 4 Recovery | (same) | N8N-O | 10 | Start Ollama, run again: the 4 failed rows are retried, all succeed, no duplicate alerts or extractions |
| 5 Duplicates | (same) | N8N-O | 10 | Run again: ingest adds 0, process finds 0 rows |

Stop / start Ollama: `brew services stop ollama` / `brew services start ollama` (wait ~5 s).
Check state: `curl -s localhost:8010/runs`, `curl -s localhost:8010/alerts`, `curl -s localhost:8010/queue`.
