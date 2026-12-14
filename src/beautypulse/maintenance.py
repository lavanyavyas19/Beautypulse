"""Housekeeping that never deletes history: close stale runs, retire stale queue entries, report integrity."""
import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import db

_FAIL_REASONS = ("llm_failed", "invalid_output", "pipeline_error")


def close_stale_runs(conn, minutes: int = 30) -> int:
    """Runs with no finish time older than `minutes` are closed (finished_at = started_at) with a log line."""
    cutoff = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM runs WHERE finished_at IS NULL AND started_at < ?", (cutoff,))]
    for rid in ids:
        conn.execute("UPDATE runs SET finished_at=started_at WHERE id=?", (rid,))
        db.log_event(conn, rid, "housekeeping", "auto-closed: no finish time was recorded", level="warn")
    conn.commit()
    return len(ids)


def retire_stale_queue(conn) -> int:
    """Open queue entries that exist only because of an LLM failure, for reviews that were later analysed OK.
    They are marked resolved/auto_recovered (kept for audit), not deleted."""
    rows = conn.execute(
        "SELECT q.review_id, q.reason FROM review_queue q JOIN extractions e ON e.review_id=q.review_id "
        "WHERE q.status='open' AND e.status='ok'").fetchall()
    n = 0
    for r in rows:
        reasons = set(r["reason"].split(","))
        if reasons and reasons <= set(_FAIL_REASONS):
            conn.execute("UPDATE review_queue SET status='resolved', decision='auto_recovered', resolved_at=? "
                         "WHERE review_id=?", (db.now(), r["review_id"]))
            n += 1
    conn.commit()
    return n


def housekeeping(conn) -> dict:
    return {"runs_closed": close_stale_runs(conn), "queue_retired": retire_stale_queue(conn)}


def integrity_report(conn) -> list[dict]:
    """Each item: {check, count, ids}. Empty list means everything is consistent."""
    checks = {
        "analysed OK but no findings row": "SELECT e.review_id FROM extractions e LEFT JOIN findings f "
            "ON f.review_id=e.review_id WHERE e.status='ok' AND f.review_id IS NULL",
        "findings without an extraction": "SELECT f.review_id FROM findings f LEFT JOIN extractions e "
            "ON e.review_id=f.review_id WHERE e.review_id IS NULL",
        "duplicate safety alerts for one review": "SELECT review_id FROM alerts_outbox GROUP BY review_id, kind "
            "HAVING COUNT(*) > 1",
        "open queue entry for an LLM failure on an OK review": "SELECT q.review_id FROM review_queue q JOIN "
            "extractions e ON e.review_id=q.review_id WHERE q.status='open' AND e.status='ok' "
            "AND q.reason IN ('llm_failed','invalid_output')",
        "unfinished runs older than 30 min": "SELECT CAST(id AS TEXT) FROM runs WHERE finished_at IS NULL "
            f"AND started_at < '{(datetime.now(UTC) - timedelta(minutes=30)).isoformat(timespec='seconds')}'",
        "real-data flag set on a DEMO product review": "SELECT id FROM reviews WHERE is_synthetic=0 "
            "AND product_ref LIKE 'DEMO-%'",
    }
    out = []
    for name, sql in checks.items():
        ids = [r[0] for r in conn.execute(sql)]
        if ids:
            out.append({"check": name, "count": len(ids), "ids": ids[:5]})
    return out


def load_product_reference(conn, csv_path: str | Path) -> int:
    """Real Pilgrim product references: context only, stored in their own table, never joined to reviews."""
    n = 0
    with Path(csv_path).open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            conn.execute(
                "INSERT OR REPLACE INTO product_reference(id, name, category, official_url, size, "
                "observed_price, observed_rating, observed_on) VALUES (?,?,?,?,?,?,?,?)",
                (r["id"], r["name"], r["category"], r["official_url"], r["size"], r["observed_price"],
                 r["observed_rating"], r["observed_on"]))
            n += 1
    conn.commit()
    return n
