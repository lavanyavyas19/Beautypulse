"""Smoke test of the local model on 10 Claude-written rows. NOT an evaluation: it only shows
whether the model returns valid JSON, how fast, and gives a first look at Hinglish quality."""
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from beautypulse import safety
from beautypulse.extract import build_prompt, extract_one
from beautypulse.llm import OllamaClient

rows = [json.loads(line) for line in
        Path(__file__).resolve().parents[1].joinpath("data/smoke/smoke_10.jsonl").read_text().splitlines()]
llm = OllamaClient()
print(f"model={llm.model} prompt_version={build_prompt()[1]}")
print(f"{'id':4} {'status':8} {'ms':>6} {'issue':20} {'exp_issue':20} {'safe':5} {'exp':5} ev")
valid, lat, issue_ok, safe_ok = 0, [], 0, 0
for r in rows:
    res = extract_one(llm, r["text"])
    ex = res.extraction
    flag = safety.merge(ex.safety_flag if ex else False, safety.scan(r["text"])).flag
    issue = ex.issue_type if ex else "-"
    valid += res.status == "ok"
    lat.append(res.latency_ms)
    issue_ok += issue == r["expect_issue"]
    safe_ok += flag == r["expect_safety"]
    print(f"{r['id']:4} {res.status:8} {res.latency_ms:6} {issue:20} {r['expect_issue']:20} "
          f"{flag!s:5} {r['expect_safety']!s:5} {res.evidence_verified_count}/{res.evidence_total}")
    if res.error:
        print("   error:", res.error[:120])
print(f"valid {valid}/10 | issue match {issue_ok}/10 | safety match {safe_ok}/10 | "
      f"latency median {statistics.median(lat)} ms, max {max(lat)} ms")
