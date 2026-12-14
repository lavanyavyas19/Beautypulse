import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews(
  id TEXT PRIMARY KEY, source TEXT NOT NULL, source_licence TEXT NOT NULL,
  is_synthetic INTEGER NOT NULL, text TEXT NOT NULL, product_ref TEXT, category TEXT,
  rating INTEGER, created_at TEXT, content_hash TEXT UNIQUE NOT NULL, ingested_at TEXT NOT NULL);
-- Real Pilgrim references live apart and are never joined to reviews.
CREATE TABLE IF NOT EXISTS product_reference(
  id TEXT PRIMARY KEY, name TEXT, category TEXT, official_url TEXT, size TEXT,
  observed_price TEXT, observed_rating TEXT, observed_on TEXT);
CREATE TABLE IF NOT EXISTS extractions(
  review_id TEXT PRIMARY KEY REFERENCES reviews(id), status TEXT NOT NULL, backend TEXT,
  model TEXT, prompt_version TEXT, raw TEXT, attempts INTEGER, latency_ms INTEGER, error TEXT,
  evidence_total INTEGER, evidence_verified INTEGER, run_id INTEGER);
CREATE TABLE IF NOT EXISTS aspects(
  review_id TEXT REFERENCES reviews(id), aspect TEXT, sentiment TEXT, evidence TEXT,
  evidence_verified INTEGER);
CREATE TABLE IF NOT EXISTS findings(
  review_id TEXT PRIMARY KEY REFERENCES reviews(id), language TEXT, issue_type TEXT,
  severity INTEGER, safety_flag INTEGER, safety_source TEXT, safety_reason TEXT,
  positive_attributes TEXT, unmet_needs TEXT, confidence REAL);
CREATE TABLE IF NOT EXISTS routing_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, review_id TEXT, team TEXT, rule_id TEXT,
  priority TEXT, cc TEXT, status TEXT NOT NULL DEFAULT 'recommended', created_at TEXT);
CREATE TABLE IF NOT EXISTS review_queue(
  review_id TEXT PRIMARY KEY, reason TEXT, status TEXT NOT NULL DEFAULT 'open',
  decision TEXT, overrides TEXT, created_at TEXT, resolved_at TEXT);
CREATE TABLE IF NOT EXISTS alerts_outbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT, review_id TEXT, kind TEXT, message TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, trigger TEXT, started_at TEXT, finished_at TEXT,
  rows_in INTEGER DEFAULT 0, rows_ok INTEGER DEFAULT 0, rows_queued INTEGER DEFAULT 0,
  rows_failed INTEGER DEFAULT 0, alerts INTEGER DEFAULT 0, model TEXT, prompt_version TEXT);
CREATE TABLE IF NOT EXISTS briefs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, source TEXT, citations_ok INTEGER, body TEXT);
CREATE TABLE IF NOT EXISTS run_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, ts TEXT, step TEXT, level TEXT, message TEXT);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: str | Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


def log_event(conn, run_id: int | None, step: str, message: str, *, level: str = "info") -> None:
    conn.execute(
        "INSERT INTO run_events(run_id, ts, step, level, message) VALUES (?,?,?,?,?)",
        (run_id, now(), step, level, message),
    )


def enqueue(conn, review_id: str, reason: str) -> None:
    conn.execute(
        "INSERT INTO review_queue(review_id, reason, created_at) VALUES (?,?,?) "
        "ON CONFLICT(review_id) DO UPDATE SET reason = reason || ',' || excluded.reason "
        "WHERE status='open' AND instr(reason, excluded.reason) = 0",
        (review_id, reason, now()),
    )


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
