import csv
import json

import pytest
from fastapi.testclient import TestClient

from beautypulse import analytics, api, config, db, evaluation, ingest, report
from beautypulse.llm import FakeLLM
from beautypulse.pipeline import process_pending
from beautypulse.report import Brief, Bullet
from tests.conftest import good

CSV = config.ROOT / "data/synthetic/synthetic_reviews.csv"
ROWS = list(csv.DictReader(CSV.open(encoding="utf-8")))


def oracle(user):
    """Fake LLM that answers from the synthetic file's expected labels."""
    for r in ROWS:
        if r["review_text"] in user:
            issue = r["exp_issue"]
            return good(issue_type=issue, severity=0 if issue == "none" else 2,
                        safety_flag=r["exp_safety"] == "1")
    return good()


@pytest.fixture
def loaded(conn):
    s = ingest.ingest_file(conn, CSV, config.ROOT / "config/ingest_mapping.yaml")
    assert s.inserted == 50
    process_pending(conn, FakeLLM(oracle))
    return conn


def test_synthetic_csv_shape():
    assert len(ROWS) == 50 and len({r["review_id"] for r in ROWS}) == 50
    assert {r["split"] for r in ROWS} == {"dev", "demo"}
    assert all(r["product_code"].startswith("DEMO-") for r in ROWS)


def test_all_rows_terminal_and_synthetic(loaded):
    assert loaded.execute("SELECT COUNT(*) FROM reviews WHERE is_synthetic=0").fetchone()[0] == 0
    ov = analytics.overview(loaded)
    assert ov["reviews"] == 50


def test_story_is_detected(loaded):
    em = {e["issue_type"] for e in analytics.emerging_issues(loaded)}
    assert "packaging_damage" in em
    rec = {e["issue_type"] for e in analytics.recurring_dissatisfaction(loaded)}
    assert "ineffective" in rec
    assert analytics.safety_cases(loaded)


def test_ingest_idempotent(loaded):
    s = ingest.ingest_file(loaded, CSV, config.ROOT / "config/ingest_mapping.yaml")
    assert s.inserted == 0


def test_brief_template_and_citations(loaded):
    b = report.build_brief(loaded, None)
    assert b["source"] == "template" and b["citations_ok"] and b["bullets"]


def test_brief_llm_ok_and_hallucinated_id_falls_back(loaded):
    rid = loaded.execute("SELECT id FROM reviews LIMIT 1").fetchone()[0]
    ok = Brief(headline="h", bullets=[Bullet(text="x", review_ids=[rid])]).model_dump_json()
    assert report.build_brief(loaded, FakeLLM([ok]))["source"] == "llm"
    bad = Brief(headline="h", bullets=[Bullet(text="x", review_ids=["NOPE-1"])]).model_dump_json()
    assert report.build_brief(loaded, FakeLLM([bad]))["source"] == "template"
    assert report.build_brief(loaded, FakeLLM(["not json"]))["source"] == "template"


def test_citation_check_requires_citation(loaded):
    ok, probs = report.citation_check(loaded, Brief(headline="h", bullets=[Bullet(text="x", review_ids=[])]))
    assert not ok and probs


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "api.db"

    def _conn():
        c = db.connect(path)
        try:
            yield c
        finally:
            c.close()

    api.app.dependency_overrides[api.get_conn] = _conn
    api.app.dependency_overrides[api.get_llm] = lambda: FakeLLM(oracle)
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def test_api_flow(client):
    assert client.post("/ingest", json={}).json()["inserted"] == 50
    p = client.post("/process", json={"limit": 50}).json()
    assert p["has_alerts"] and p["has_queue"]
    assert client.get("/queue").json()
    assert client.get("/alerts").json()[0]["message"].startswith("[SIMULATED]")
    assert client.post("/report?use_llm=false").json()["citations_ok"]
    runs = client.get("/runs").json()
    assert client.get(f"/runs/{runs[0]['id']}/events").status_code == 200
    assert client.get("/stats").json()["overview"]["reviews"] == 50


def test_api_rejects_path_escape(client):
    assert client.post("/ingest", json={"path": "../../etc/passwd"}).status_code in (400, 404)


def test_api_resolve(client):
    client.post("/ingest", json={})
    client.post("/process", json={})
    rid = client.get("/queue").json()[0]["review_id"]
    assert client.post(f"/queue/{rid}/resolve", json={"decision": "approved"}).json()["ok"]
    assert rid not in [q["review_id"] for q in client.get("/queue").json()]


def test_eval_metrics():
    lo, hi = evaluation.wilson(8, 8)
    assert lo > 0.6 and hi == pytest.approx(1.0)
    assert evaluation.wilson(0, 0) == (0.0, 1.0)
    assert evaluation.macro_f1(["a", "b"], ["a", "b"], labels=["a", "b"]) == 1.0
    assert evaluation.macro_f1(["a", "a"], ["b", "b"], labels=["a", "b"]) == 0.0
    assert evaluation.parse_aspects("efficacy:positive; texture:negative") == {
        ("efficacy", "positive"), ("texture", "negative")}


def test_eval_run_with_oracle():
    gold = [{"id": r["review_id"], "text": r["review_text"], "language": r["language"],
             "issue_type": r["exp_issue"], "safety_flag": r["exp_safety"], "aspects": ""}
            for r in ROWS if r["split"] == "dev"]
    res = evaluation.run(FakeLLM(oracle), gold)["overall"]
    assert res["n"] == 30 and res["issue_accuracy"] == 1.0
    assert res["safety_combined"]["fn"] == 0 and json.dumps(res, default=list)


def test_save_results_creates_missing_dir(tmp_path):
    d = tmp_path / "does" / "not" / "exist"
    meta = {"split": "test", "ran_at": "2026-12-13T19:00:00"}
    out = evaluation.save_results(d, "test", meta, {"overall": {"n": 1}})
    assert out.exists() and json.loads(out.read_text())["meta"]["split"] == "test"
    assert (d / "test_runs.log").exists()
    evaluation.save_results(d, "dev", {"ran_at": "2026-12-13T19:01:00"}, {"overall": {}})  # dir exists: no error


def test_aspect_metric_is_none_without_gold_and_scored_with_gold():
    row = {"id": "a", "text": "x", "language": "en", "issue_type": "none", "safety_flag": "0", "aspects": ""}
    pred = {"id": "a", "status": "ok", "first_pass": True, "latency": 1, "issue": "none", "safe": False,
            "safe_lex": False, "safe_llm": False, "aspects": {("efficacy", "positive")}}
    assert evaluation.report([row], [pred])["overall"]["aspect_sentiment"]["f1"] is None
    row["aspects"] = "efficacy:positive;texture:negative"
    a = evaluation.report([row], [pred])["overall"]["aspect_sentiment"]
    assert a["precision"] == 1.0 and a["recall"] == 0.5
    pred["aspects"] = {("efficacy", "negative")}  # sentiment mismatch must not count
    assert evaluation.report([row], [pred])["overall"]["aspect_sentiment"]["f1"] == 0.0


def test_workflow_event_logged_with_and_without_run(client):
    r = client.post("/workflow/event", json={"step": "ingest", "level": "error", "message": "boom"}).json()
    ev = client.get(f"/runs/{r['run_id']}/events").json()
    assert ev[0]["level"] == "error" and ev[0]["message"] == "boom"
    r2 = client.post("/workflow/event", json={"run_id": r["run_id"], "message": "again"}).json()
    assert r2["run_id"] == r["run_id"] and len(client.get(f"/runs/{r['run_id']}/events").json()) == 2


def test_log_event_field_mapping_and_order(conn):
    run = conn.execute("INSERT INTO runs(trigger, started_at) VALUES ('t', 'now')").lastrowid
    db.log_event(conn, run, "s1", "first", level="warn")
    db.log_event(conn, run, "s2", "second")
    rows = conn.execute("SELECT step, level, message FROM run_events WHERE run_id=? ORDER BY id", (run,)).fetchall()
    assert [tuple(r) for r in rows] == [("s1", "warn", "first"), ("s2", "info", "second")]
    with pytest.raises(TypeError):  # level must be passed by keyword
        db.log_event(conn, run, "s3", "third", "error")


# ---- n8n scenario fixtures: safety branch, review branch, outage, recovery, duplicates ----
FIX = config.ROOT / "data/fixtures"
MAP = config.ROOT / "config/ingest_mapping.yaml"


def _count(conn, table, rid=None):
    q = f"SELECT COUNT(*) FROM {table}" + (" WHERE review_id=?" if rid else "")
    return conn.execute(q, (rid,) if rid else ()).fetchone()[0]


def test_fixture_ids_are_fresh():
    ids = [r["review_id"] for f in FIX.glob("n8n_*.csv") for r in csv.DictReader(f.open(encoding="utf-8"))]
    assert len(ids) == len(set(ids)) == 16 and not set(ids) & {r["review_id"] for r in ROWS}


def test_fixture_safety_branch_even_if_llm_misses(conn):
    ingest.ingest_file(conn, FIX / "n8n_safety.csv", MAP)
    s = process_pending(conn, FakeLLM([good()]))  # LLM wrongly says "no safety issue"
    assert s["alerts"] == 3 and _count(conn, "alerts_outbox") == 3  # lexicon backstop
    assert conn.execute("SELECT COUNT(*) FROM alerts_outbox WHERE review_id='N8N-S04'").fetchone()[0] == 0


def test_fixture_review_branch_lexicon_escalation_and_negation(conn):
    ingest.ingest_file(conn, FIX / "n8n_review.csv", MAP)
    s = process_pending(conn, FakeLLM([good()]))
    # R04 (new bumps after application, uncertain cause) is escalated by the lexicon; R03 (redness, no cue) is
    # review-only unless the LLM flags it, so with a silent LLM exactly one alert is expected.
    assert s["alerts"] == 1 and s["queued"] == 4
    assert conn.execute("SELECT review_id FROM alerts_outbox").fetchone()[0] == "N8N-R04"
    assert {r[0] for r in conn.execute("SELECT review_id FROM review_queue")} == {
        "N8N-R01", "N8N-R02", "N8N-R03", "N8N-R04"}


def test_outage_recovery_and_no_duplicates(conn, client):
    from beautypulse.llm import LLMError

    ingest.ingest_file(conn, CSV, MAP)
    process_pending(conn, FakeLLM(oracle), limit=10)  # earlier records
    before = [tuple(r) for r in conn.execute("SELECT review_id, status, run_id FROM extractions ORDER BY 1")]
    ingest.ingest_file(conn, FIX / "n8n_outage.csv", MAP)

    # Ollama down: processing still ends in terminal states, lexicon alert fires, earlier rows untouched
    down = FakeLLM([LLMError("connection refused")])
    s = process_pending(conn, down, limit=4)
    assert s["failed"] == 4 and s["ok"] == 0 and s["alerts"] == 1
    assert conn.execute("SELECT reason FROM review_queue WHERE review_id='N8N-O02'").fetchone()[0] == "llm_failed"
    assert [tuple(r) for r in conn.execute(
        "SELECT review_id, status, run_id FROM extractions WHERE review_id NOT LIKE 'N8N-%' ORDER BY 1")] == before

    # Recovery: failed rows are retried once, nothing duplicated
    s2 = process_pending(conn, FakeLLM([good()]))
    assert s2["rows_in"] == 44 and s2["failed"] == 0  # 40 never-processed synthetic rows + 4 retries
    for rid in ("N8N-O01", "N8N-O02", "N8N-O03", "N8N-O04"):
        assert _count(conn, "extractions", rid) == 1 and _count(conn, "findings", rid) == 1
    assert _count(conn, "alerts_outbox", "N8N-O01") == 1
    assert conn.execute("SELECT COUNT(*) FROM review_queue WHERE review_id='N8N-O02'").fetchone()[0] == 0
    assert process_pending(conn, FakeLLM([good()]))["rows_in"] == 0  # nothing pending now
    again = ingest.ingest_file(conn, FIX / "n8n_outage.csv", MAP)
    assert again.inserted == 0


def test_api_503_when_llm_down_so_n8n_error_branch_fires(client):
    from beautypulse.llm import LLMError

    api.app.dependency_overrides[api.get_llm] = lambda: FakeLLM([LLMError("down")])
    client.post("/ingest", json={"path": "data/fixtures/n8n_outage.csv"})
    r = client.post("/process", json={"limit": 4})
    assert r.status_code == 503 and r.json()["detail"]["failed"] == 4
    api.app.dependency_overrides[api.get_llm] = lambda: FakeLLM([good()])
    assert client.post("/process", json={}).json()["ok"] == 4


def test_id_prefix_scopes_processing_and_leaves_other_rows_pending(conn):
    ingest.ingest_file(conn, CSV, MAP)
    ingest.ingest_file(conn, FIX / "n8n_safety.csv", MAP)
    s = process_pending(conn, FakeLLM([good()]), id_prefix="N8N-S")
    assert s["rows_in"] == 4
    assert conn.execute("SELECT COUNT(*) FROM reviews WHERE id LIKE 'SYN-%' AND id NOT IN "
                        "(SELECT review_id FROM extractions)").fetchone()[0] == 50


def test_fixture_review_v2_fresh_ids_same_expectations(conn):
    ingest.ingest_file(conn, FIX / "n8n_review.csv", MAP)  # already-processed originals must not collide
    ingest.ingest_file(conn, FIX / "n8n_review_v2.csv", MAP)
    assert _count(conn, "reviews") == 8
    s = process_pending(conn, FakeLLM([good()]), id_prefix="N8N-V")
    assert s["rows_in"] == 4 and s["queued"] == 4 and s["alerts"] == 1
    assert conn.execute("SELECT review_id FROM alerts_outbox").fetchone()[0] == "N8N-V04"


# ---- housekeeping, integrity, product references ----
def test_standalone_workflow_event_creates_finished_run(client):
    rid = client.post("/workflow/event", json={"level": "error", "message": "x"}).json()["run_id"]
    run = next(r for r in client.get("/runs").json() if r["id"] == rid)
    assert run["finished_at"] is not None and run["trigger"] == "n8n_event"


def test_close_stale_runs_keeps_record_and_ignores_fresh(conn):
    old = conn.execute("INSERT INTO runs(trigger, started_at) VALUES ('n8n', '2026-12-01T10:00:00+00:00')").lastrowid
    fresh = conn.execute("INSERT INTO runs(trigger, started_at) VALUES ('x', ?)", (db.now(),)).lastrowid
    from beautypulse import maintenance
    assert maintenance.close_stale_runs(conn) == 1
    rows = {r["id"]: r["finished_at"] for r in conn.execute("SELECT id, finished_at FROM runs")}
    assert rows[old] == "2026-12-01T10:00:00+00:00" and rows[fresh] is None
    assert conn.execute("SELECT COUNT(*) FROM run_events WHERE run_id=?", (old,)).fetchone()[0] == 1


def test_retire_stale_queue_and_integrity(loaded):
    from beautypulse import maintenance
    rid = loaded.execute("SELECT review_id FROM extractions WHERE status='ok' LIMIT 1").fetchone()[0]
    loaded.execute("INSERT OR REPLACE INTO review_queue(review_id, reason, status, created_at) "
                   "VALUES (?, 'llm_failed', 'open', 'x')", (rid,))
    loaded.commit()
    assert any("open queue entry" in i["check"] for i in maintenance.integrity_report(loaded))
    assert maintenance.retire_stale_queue(loaded) == 1
    row = loaded.execute("SELECT status, decision FROM review_queue WHERE review_id=?", (rid,)).fetchone()
    assert tuple(row) == ("resolved", "auto_recovered")  # kept, not deleted
    assert maintenance.integrity_report(loaded) == []


def test_retire_keeps_queue_with_other_reasons(loaded):
    from beautypulse import maintenance
    rid = loaded.execute("SELECT review_id FROM extractions WHERE status='ok' LIMIT 1").fetchone()[0]
    loaded.execute("INSERT OR REPLACE INTO review_queue(review_id, reason, status, created_at) "
                   "VALUES (?, 'llm_failed,safety_flag', 'open', 'x')", (rid,))
    assert maintenance.retire_stale_queue(loaded) == 0


def test_product_reference_loaded_separately_from_reviews(conn):
    from beautypulse import maintenance
    assert maintenance.load_product_reference(conn, config.ROOT / "data/reference/pilgrim_products.csv") == 10
    assert conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    urls = [r[0] for r in conn.execute("SELECT official_url FROM product_reference")]
    assert all(u.startswith("https://discoverpilgrim.com/products/") for u in urls)
    assert maintenance.load_product_reference(conn, config.ROOT / "data/reference/pilgrim_products.csv") == 10
    assert conn.execute("SELECT COUNT(*) FROM product_reference").fetchone()[0] == 10  # idempotent
