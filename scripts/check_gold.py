"""Validates eval/test_set.csv labels and counts. Does not run the model."""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from beautypulse.taxonomy import ASPECTS, ISSUE_TYPES, SENTIMENTS

rows = list(csv.DictReader((ROOT / "eval/test_set.csv").open(encoding="utf-8")))
errs = []
for r in rows:
    if r["issue_type"] not in ISSUE_TYPES: errs.append(f"{r['id']}: issue_type {r['issue_type']}")
    if r["language"] not in ("hinglish", "en"): errs.append(f"{r['id']}: language")
    if r["safety_flag"] not in ("0", "1"): errs.append(f"{r['id']}: safety_flag")
    if r["severity"] not in ("0", "1", "2", "3"): errs.append(f"{r['id']}: severity")
    for part in filter(None, r["aspects"].split(";")):
        a, _, s = part.partition(":")
        if a.strip() not in ASPECTS or s.strip() not in SENTIMENTS: errs.append(f"{r['id']}: aspect {part}")
n_h = sum(r["language"] == "hinglish" for r in rows)
pos = sum(r["safety_flag"] == "1" for r in rows)
print(f"rows={len(rows)} hinglish={n_h} en={len(rows)-n_h} safety_positives={pos} negatives={len(rows)-pos}")
print("OK" if not errs else "\n".join(errs))
