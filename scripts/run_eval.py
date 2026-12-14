"""Run the evaluation. Usage: run_eval.py dev   |   run_eval.py test --confirm-test
The test split is frozen: every run is appended to eval/results/test_runs.log for transparency."""
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from beautypulse import evaluation
from beautypulse.extract import build_prompt
from beautypulse.llm import OllamaClient

split = sys.argv[1] if len(sys.argv) > 1 else "dev"
if split == "test" and "--confirm-test" not in sys.argv:
    sys.exit("Test split is frozen. Re-run with --confirm-test only for a final measurement.")
src = ROOT / ("data/synthetic/synthetic_reviews.csv" if split == "dev" else "eval/test_set.csv")
if not src.exists():
    sys.exit(f"missing {src}")
rows = [r for r in csv.DictReader(src.open(encoding="utf-8")) if split == "test" or r["split"] == "dev"]
asp = {}
if split == "dev":
    ap = ROOT / "eval/dev_aspects.csv"
    asp = {r["id"]: r["aspects"] for r in csv.DictReader(ap.open(encoding="utf-8"))} if ap.exists() else {}
if split == "dev":  # map the synthetic file's expected labels onto the gold schema
    rows = [{"id": r["review_id"], "text": r["review_text"], "language": r["language"],
             "issue_type": r["exp_issue"], "safety_flag": r["exp_safety"], "aspects": asp.get(r["review_id"], "")}
            for r in rows]
llm = OllamaClient()
res = evaluation.run(llm, rows)
meta = {"split": split, "model": llm.model, "prompt_version": build_prompt()[1],
        "ran_at": datetime.now().isoformat(timespec="seconds"), "n": len(rows)}
out = evaluation.save_results(ROOT / "eval" / "results", split, meta, res)
o = res["overall"]
sc = o["safety_combined"]
print(json.dumps(meta))
print(f"n={o['n']} macroF1={o['issue_macro_f1']:.2f} (majority baseline {o['baseline_majority_macro_f1']:.2f}) "
      f"aspectF1={'n/a (no gold aspects)' if o['aspect_sentiment']['f1'] is None else format(o['aspect_sentiment']['f1'], '.2f')}")
print(f"safety recall {sc['tp']}/{sc['positives']} CI95={tuple(round(x, 2) for x in sc['recall_ci95'])} "
      f"precision={sc['precision']} misses={sc['misses']}")
print(f"valid first-pass {o['valid_first_pass']:.0%} after-retry {o['valid_after_retry']:.0%} "
      f"p50={o['latency_ms_p50']}ms p95={o['latency_ms_p95']}ms")
bad = [r for r in res["rows"] if r["aspects_expected"] != r["aspects_pred"]]
print(f"aspect mismatches: {len(bad)}/{len(res['rows'])} (showing up to 10)")
for r in bad[:10]:
    print(" ", r["id"], "exp", [":".join(x) for x in r["aspects_expected"]], "pred", [":".join(x) for x in r["aspects_pred"]])
print("saved", out)
