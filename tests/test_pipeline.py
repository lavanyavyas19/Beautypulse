import json

from beautypulse.llm import FakeLLM, LLMError
from beautypulse.pipeline import process_pending, resolve_review
from tests.conftest import add_review, good


def q(conn, rid):
    r = conn.execute("SELECT reason FROM review_queue WHERE review_id=?", (rid,)).fetchone()
    return r["reason"] if r else None


def test_clean_review_not_queued_and_routed(conn):
    add_review(conn, "r1", "Nice cream")
    s = process_pending(conn, FakeLLM([good()]))
    assert s["ok"] == 1 and q(conn, "r1") is None
    assert conn.execute("SELECT team FROM routing_events").fetchone()["team"] == "no_action"


def test_safety_alert_queue_and_outbox(conn):
    add_review(conn, "r1", "bahut jalan hui")
    out = good(issue_type="skin_reaction", severity=3, safety_flag=True, safety_reason="jalan")
    s = process_pending(conn, FakeLLM([out]))
    assert s["alerts"] == 1 and "safety_flag" in q(conn, "r1")
    assert conn.execute("SELECT message FROM alerts_outbox").fetchone()["message"].startswith("[SIMULATED]")
    assert conn.execute("SELECT team FROM routing_events").fetchone()["team"] == "quality_safety"


def test_lexicon_catches_llm_miss(conn):
    add_review(conn, "r1", "Severe itching and rash after use")
    process_pending(conn, FakeLLM([good()]))  # LLM says no safety
    f = conn.execute("SELECT safety_flag, safety_source FROM findings").fetchone()
    assert (f["safety_flag"], f["safety_source"]) == (1, "lexicon")


def test_backend_down_still_alerts_via_lexicon_and_loses_nothing(conn):
    add_review(conn, "r1", "bad rash on face")
    add_review(conn, "r2", "ok product")
    s = process_pending(conn, FakeLLM([LLMError("down")]))
    assert s["rows_in"] == 2 and s["failed"] == 2 and s["alerts"] == 1
    assert "llm_failed" in q(conn, "r2") and "safety_flag" in q(conn, "r1")
    assert conn.execute("SELECT COUNT(*) c FROM extractions").fetchone()["c"] == 2


def test_low_confidence_and_unverified_evidence_queued(conn):
    add_review(conn, "r1", "smooth cream")
    out = good(confidence=0.3, aspects=[{"aspect": "texture", "sentiment": "positive", "evidence": "zzz"}])
    process_pending(conn, FakeLLM([out]))
    assert {"low_confidence", "unverified_evidence"} <= set(q(conn, "r1").split(","))


def test_idempotent_rerun(conn):
    add_review(conn, "r1", "ok")
    process_pending(conn, FakeLLM([good()]))
    s = process_pending(conn, FakeLLM([good()]))
    assert s["rows_in"] == 0


def test_unexpected_exception_is_contained(conn):
    add_review(conn, "r1", "ok")
    add_review(conn, "r2", "ok two")

    def boom(user):
        if "ok two" in user:
            raise RuntimeError("kaboom")
        return good()
    s = process_pending(conn, FakeLLM(boom))
    assert s["rows_in"] == 2 and "pipeline_error" in q(conn, "r2")


def test_human_override_updates_routing(conn):
    add_review(conn, "r1", "bad packaging")
    process_pending(conn, FakeLLM([good(confidence=0.2)]))
    resolve_review(conn, "r1", "overridden", {"team": "packaging_supply"})
    r = conn.execute("SELECT team, status FROM routing_events").fetchone()
    assert (r["team"], r["status"]) == ("packaging_supply", "overridden")
    assert conn.execute("SELECT status FROM review_queue").fetchone()["status"] == "resolved"
    assert json.loads(conn.execute("SELECT overrides FROM review_queue").fetchone()["overrides"])["team"]
