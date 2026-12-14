"""Batch processing: extract -> safety backstop -> route -> queue/alert -> log. Every row ends terminal."""
from . import config, db, safety
from .extract import build_prompt, extract_one
from .routing import route


def _queue(conn, rid: str, reasons: list[str]) -> None:
    for r in reasons:
        db.enqueue(conn, rid, r)


_DERIVED = ("aspects", "findings", "routing_events", "review_queue", "alerts_outbox", "extractions")


def _reset(conn, rid: str) -> None:
    """Remove derived rows of a review whose earlier attempt failed transiently, so a retry cannot duplicate."""
    for t in _DERIVED:
        conn.execute(f"DELETE FROM {t} WHERE review_id=?", (rid,))


def _alert(conn, rid: str, team: str, reason: str) -> None:
    conn.execute(
        "INSERT INTO alerts_outbox(review_id, kind, message, created_at) VALUES (?,?,?,?)",
        (rid, "safety", f"[SIMULATED] Safety signal in review {rid} -> {team}: {reason}", db.now()),
    )


def _process_one(conn, llm, row, run_id: int, version: str, threshold: float) -> dict:
    rid, text = row["id"], row["text"]
    res = extract_one(llm, text)
    hits = safety.scan(text)
    conn.execute(
        "INSERT INTO extractions(review_id, status, backend, model, prompt_version, raw, attempts, "
        "latency_ms, error, evidence_total, evidence_verified, run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (rid, res.status, res.backend or getattr(llm, "backend", ""), res.model or getattr(llm, "model", ""),
         version, res.raw, res.attempts, res.latency_ms, res.error, res.evidence_total,
         res.evidence_verified_count, run_id),
    )
    reasons: list[str] = []
    if res.status != "ok":
        reasons.append("invalid_output" if res.status == "invalid" else "llm_failed")
        db.log_event(conn, run_id, "extract", f"{rid}: {res.status}: {res.error}", level="warn")
        sd = safety.merge(False, hits)
        issue, sev, conf, lang = "other", 3 if sd.flag else 0, 0.0, None
        ex = None
    else:
        ex = res.extraction
        sd = safety.merge(ex.safety_flag, hits)
        issue, sev, conf, lang = ex.issue_type, ex.severity, ex.confidence, ex.language
        for (asp, sent, ev, ok) in res.aspects:
            conn.execute("INSERT INTO aspects VALUES (?,?,?,?,?)", (rid, asp, sent, ev, int(ok)))
        if conf < threshold:
            reasons.append("low_confidence")
        if sev == 3:
            reasons.append("high_severity")
        if res.evidence_total and res.evidence_verified_count / res.evidence_total < 0.5:
            reasons.append("unverified_evidence")
    if sd.flag:
        reasons.append("safety_flag")
    if sd.needs_review:
        reasons.append("safety_term_needs_review")
    if res.status == "ok" or sd.flag:
        conn.execute(
            "INSERT INTO findings VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rid, lang, issue, sev, int(sd.flag), sd.source,
             (ex.safety_reason if ex and ex.safety_reason else ", ".join(sd.terms)),
             db.dumps(ex.positive_attributes if ex else []), db.dumps(ex.unmet_needs if ex else []), conf),
        )
        d = route(issue, sev, sd.flag)
        conn.execute(
            "INSERT INTO routing_events(review_id, team, rule_id, priority, cc, created_at) "
            "VALUES (?,?,?,?,?,?)", (rid, d.team, d.rule_id, d.priority, db.dumps(list(d.cc)), db.now()),
        )
        if sd.flag:
            _alert(conn, rid, d.team, ", ".join(sd.terms) or (ex.safety_reason if ex else ""))
    _queue(conn, rid, reasons)
    return {"status": res.status, "queued": bool(reasons), "alert": sd.flag}


def process_pending(conn, llm, trigger: str = "manual", limit: int | None = None,
                    id_prefix: str = "", threshold: float = config.CONFIDENCE_THRESHOLD) -> dict:
    _, version = build_prompt()
    cur = conn.execute(
        "INSERT INTO runs(trigger, started_at, model, prompt_version) VALUES (?,?,?,?)",
        (trigger, db.now(), getattr(llm, "model", ""), version),
    )
    run_id = cur.lastrowid
    rows = conn.execute(
        "SELECT * FROM reviews WHERE id NOT IN (SELECT review_id FROM extractions WHERE NOT "
        "(status='failed' AND COALESCE(error,'') NOT LIKE 'pipeline_error%')) "
        "AND id LIKE ? ORDER BY ingested_at, id" + (" LIMIT ?" if limit else ""),
        (id_prefix.replace("%", "").replace("_", "") + "%",) + ((limit,) if limit else ())
    ).fetchall()
    db.log_event(conn, run_id, "run_start", f"trigger={trigger} rows={len(rows)}")
    s = {"run_id": run_id, "rows_in": len(rows), "ok": 0, "queued": 0, "failed": 0, "alerts": 0}
    for row in rows:
        try:
            if conn.execute("SELECT 1 FROM extractions WHERE review_id=?", (row["id"],)).fetchone():
                _reset(conn, row["id"])
                db.log_event(conn, run_id, "retry", f"{row['id']}: retrying after earlier LLM failure")
            r = _process_one(conn, llm, row, run_id, version, threshold)
        except Exception as e:  # noqa: BLE001  never lose a row: record and queue
            conn.rollback()
            conn.execute(
                "INSERT OR REPLACE INTO extractions(review_id, status, error, run_id, prompt_version) "
                "VALUES (?,?,?,?,?)", (row["id"], "failed", f"pipeline_error: {e}", run_id, version))
            db.enqueue(conn, row["id"], "pipeline_error")
            db.log_event(conn, run_id, "pipeline", f"{row['id']}: {e}", level="error")
            r = {"status": "failed", "queued": True, "alert": False}
        conn.commit()
        s["ok"] += r["status"] == "ok"
        s["failed"] += r["status"] != "ok"
        s["queued"] += r["queued"]
        s["alerts"] += r["alert"]
    conn.execute(
        "UPDATE runs SET finished_at=?, rows_in=?, rows_ok=?, rows_queued=?, rows_failed=?, alerts=? "
        "WHERE id=?", (db.now(), s["rows_in"], s["ok"], s["queued"], s["failed"], s["alerts"], run_id))
    db.log_event(conn, run_id, "run_end", db.dumps(s))
    conn.commit()
    return s


def resolve_review(conn, review_id: str, decision: str, overrides: dict | None = None) -> None:
    """Human review: decision = approved | overridden. Overrides may carry team and issue_type."""
    overrides = overrides or {}
    conn.execute(
        "UPDATE review_queue SET status='resolved', decision=?, overrides=?, resolved_at=? "
        "WHERE review_id=?", (decision, db.dumps(overrides), db.now(), review_id))
    status = "overridden" if decision == "overridden" else "approved"
    if "team" in overrides:
        conn.execute("UPDATE routing_events SET team=?, status=? WHERE review_id=?",
                     (overrides["team"], status, review_id))
    else:
        conn.execute("UPDATE routing_events SET status=? WHERE review_id=?", (status, review_id))
    if "issue_type" in overrides:
        conn.execute("UPDATE findings SET issue_type=? WHERE review_id=?",
                     (overrides["issue_type"], review_id))
    conn.commit()
