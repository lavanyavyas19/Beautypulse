"""Evaluation metrics. Pure functions plus a runner; nothing here is tuned on the test split."""
import json
import math
import statistics
from collections import Counter

from . import safety
from .extract import extract_one
from .taxonomy import ISSUE_TYPES


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def macro_f1(y_true: list[str], y_pred: list[str], labels=ISSUE_TYPES) -> float:
    f1s = []
    for lab in labels:
        tp = sum(t == lab and p == lab for t, p in zip(y_true, y_pred, strict=True))
        fp = sum(t != lab and p == lab for t, p in zip(y_true, y_pred, strict=True))
        fn = sum(t == lab and p != lab for t, p in zip(y_true, y_pred, strict=True))
        if tp + fp + fn == 0:
            continue  # label absent from both truth and predictions
        f1s.append(2 * tp / (2 * tp + fp + fn))
    return sum(f1s) / len(f1s) if f1s else 0.0


def pct(v, q):
    s = sorted(v)
    return s[min(len(s) - 1, round(q * (len(s) - 1)))] if s else 0


def parse_aspects(cell: str) -> set[tuple[str, str]]:
    out = set()
    for part in (cell or "").split(";"):
        if ":" in part:
            a, s = part.split(":", 1)
            out.add((a.strip(), s.strip()))
    return out


def run(llm, gold: list[dict]) -> dict:
    preds = []
    for g in gold:
        res = extract_one(llm, g["text"])
        ex = res.extraction
        hits = safety.scan(g["text"])
        sd = safety.merge(ex.safety_flag if ex else False, hits)
        lex_only = safety.merge(False, hits)
        preds.append({"id": g["id"], "status": res.status, "first_pass": res.status == "ok" and res.attempts == 1,
                      "latency": res.latency_ms, "issue": ex.issue_type if ex else "other",
                      "safe": sd.flag, "safe_lex": lex_only.flag, "safe_llm": bool(ex and ex.safety_flag),
                      "aspects": {(a.aspect, a.sentiment) for a in ex.aspects} if ex else set()})
    return report(gold, preds)


def _safety_block(gold, preds, key):
    tp = sum(g["safety_flag"] == "1" and p[key] for g, p in zip(gold, preds, strict=True))
    fn = sum(g["safety_flag"] == "1" and not p[key] for g, p in zip(gold, preds, strict=True))
    fp = sum(g["safety_flag"] != "1" and p[key] for g, p in zip(gold, preds, strict=True))
    pos = tp + fn
    return {"positives": pos, "tp": tp, "fn": fn, "fp": fp,
            "recall": tp / pos if pos else None, "recall_ci95": wilson(tp, pos),
            "precision": tp / (tp + fp) if tp + fp else None,
            "misses": [g["id"] for g, p in zip(gold, preds, strict=True) if g["safety_flag"] == "1" and not p[key]]}


def _block(gold, preds) -> dict:
    n = len(gold)
    yt = [g["issue_type"] for g in gold]
    yp = [p["issue"] for p in preds]
    majority = Counter(yt).most_common(1)[0][0] if yt else ""
    acc_k = sum(a == b for a, b in zip(yt, yp, strict=True))
    tp = fp = fn = 0
    n_gold_asp = sum(bool(parse_aspects(g.get("aspects", ""))) for g in gold)
    for g, p in zip(gold, preds, strict=True):
        ga = parse_aspects(g.get("aspects", ""))
        tp += len(ga & p["aspects"])
        fp += len(p["aspects"] - ga)
        fn += len(ga - p["aspects"])
    pr = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    lat = [p["latency"] for p in preds]
    return {
        "n": n,
        "issue_macro_f1": macro_f1(yt, yp), "issue_accuracy": acc_k / n if n else 0,
        "issue_accuracy_ci95": wilson(acc_k, n),
        "baseline_majority_macro_f1": macro_f1(yt, [majority] * n),
        "aspect_sentiment": (
            {"precision": pr, "recall": rc, "f1": 2 * pr * rc / (pr + rc) if pr + rc else 0.0,
             "rows_with_gold": n_gold_asp}
            if n_gold_asp else {"precision": None, "recall": None, "f1": None, "rows_with_gold": 0}),
        "safety_combined": _safety_block(gold, preds, "safe"),
        "safety_lexicon_only": _safety_block(gold, preds, "safe_lex"),
        "safety_llm_only": _safety_block(gold, preds, "safe_llm"),
        "valid_first_pass": sum(p["first_pass"] for p in preds) / n if n else 0,
        "valid_after_retry": sum(p["status"] == "ok" for p in preds) / n if n else 0,
        "latency_ms_p50": statistics.median(lat) if lat else 0, "latency_ms_p95": pct(lat, 0.95),
    }


def report(gold: list[dict], preds: list[dict]) -> dict:
    out = {"overall": _block(gold, preds), "by_language": {},
           "rows": [{"id": g["id"], "issue_expected": g["issue_type"], "issue_pred": p["issue"],
                     "aspects_expected": sorted(parse_aspects(g.get("aspects", ""))),
                     "aspects_pred": sorted(p["aspects"])} for g, p in zip(gold, preds, strict=True)]}
    for lang in sorted({g["language"] for g in gold}):
        idx = [i for i, g in enumerate(gold) if g["language"] == lang]
        out["by_language"][lang] = _block([gold[i] for i in idx], [preds[i] for i in idx])
    return out


def save_results(results_dir, split: str, meta: dict, res: dict):
    """Write the result JSON (and a test-run log line). Creates the directory if missing."""
    from pathlib import Path

    d = Path(results_dir)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{split}_{meta['ran_at'].replace(':', '')}.json"
    out.write_text(json.dumps({"meta": meta, **res}, indent=2, default=list), encoding="utf-8")
    if split == "test":
        with (d / "test_runs.log").open("a", encoding="utf-8") as f:
            f.write(json.dumps(meta) + "\n")
    return out
