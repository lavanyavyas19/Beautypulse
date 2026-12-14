"""Thin HTTP layer for n8n and the UI. All logic lives in the modules above."""
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from . import analytics, config, db, ingest, maintenance, pipeline, report
from .llm import OllamaClient


@asynccontextmanager
async def lifespan(_app):
    c = db.connect(config.DB_PATH)
    try:
        maintenance.housekeeping(c)
    finally:
        c.close()
    yield


app = FastAPI(title="BeautyPulse API", version="0.1", lifespan=lifespan)


def get_conn():
    conn = db.connect(config.DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def get_llm():
    return OllamaClient()


class IngestReq(BaseModel):
    path: str = "data/synthetic/synthetic_reviews.csv"
    mapping: str = "config/ingest_mapping.yaml"


class ProcessReq(BaseModel):
    limit: int | None = None
    id_prefix: str = ""  # process only reviews whose id starts with this (used by n8n test scenarios)
    trigger: str = "api"


class ResolveReq(BaseModel):
    decision: str  # approved | overridden
    overrides: dict = {}


def _inside_repo(rel: str) -> Path:
    p = (config.ROOT / rel).resolve()
    if config.ROOT.resolve() not in p.parents and p != config.ROOT.resolve():
        raise HTTPException(400, "path must be inside the project folder")
    if not p.exists():
        raise HTTPException(404, f"not found: {rel}")
    return p


@app.get("/integrity")
def integrity(conn=Depends(get_conn)):
    return maintenance.integrity_report(conn)


@app.get("/health")
def health():
    try:
        ok = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2).status_code == 200
    except httpx.HTTPError:
        ok = False
    return {"api": "ok", "ollama": ok, "model": config.MODEL}


@app.post("/ingest")
def do_ingest(req: IngestReq, conn=Depends(get_conn)):
    s = ingest.ingest_file(conn, _inside_repo(req.path), _inside_repo(req.mapping))
    return s.__dict__


@app.post("/process")
def do_process(req: ProcessReq, conn=Depends(get_conn), llm=Depends(get_llm)):
    s = pipeline.process_pending(conn, llm, trigger=req.trigger, limit=req.limit,
                                  id_prefix=req.id_prefix)
    if s["rows_in"] and s["ok"] == 0 and s["failed"] == s["rows_in"]:
        # Whole batch failed (e.g. Ollama down): rows are kept with the lexicon backstop and retried next run,
        # but signal failure so the n8n error branch fires.
        db.log_event(conn, s["run_id"], "llm_unavailable", "every row in the batch failed; will retry", level="error")
        conn.commit()
        raise HTTPException(503, detail=s)
    return {**s, "has_alerts": s["alerts"] > 0, "has_queue": s["queued"] > 0}


@app.get("/queue")
def queue(conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT q.review_id, q.reason, r.text, r.product_ref, f.issue_type, f.severity, f.safety_flag, "
        "f.confidence, e.team FROM review_queue q JOIN reviews r ON r.id=q.review_id "
        "LEFT JOIN findings f ON f.review_id=q.review_id "
        "LEFT JOIN routing_events e ON e.review_id=q.review_id WHERE q.status='open' ORDER BY q.created_at").fetchall()
    return [dict(r) for r in rows]


@app.post("/queue/{review_id}/resolve")
def resolve(review_id: str, req: ResolveReq, conn=Depends(get_conn)):
    pipeline.resolve_review(conn, review_id, req.decision, req.overrides)
    return {"ok": True}


class EventReq(BaseModel):
    run_id: int | None = None
    step: str = "n8n"
    level: str = "info"
    message: str = ""


@app.post("/workflow/event")
def workflow_event(req: EventReq, conn=Depends(get_conn)):
    """n8n writes its own steps and failures into the same run log the UI shows."""
    run_id = req.run_id
    if run_id is None:
        t = db.now()  # a standalone event gets its own, already-finished run (no orphan with finished_at NULL)
        run_id = conn.execute("INSERT INTO runs(trigger, started_at, finished_at) VALUES ('n8n_event', ?, ?)",
                              (t, t)).lastrowid
    db.log_event(conn, run_id, req.step, req.message[:2000], level=req.level)
    conn.commit()
    return {"run_id": run_id}


@app.get("/stats")
def stats(conn=Depends(get_conn)):
    return {"overview": analytics.overview(conn), "issues": analytics.issue_counts(conn),
            "emerging": analytics.emerging_issues(conn), "recurring": analytics.recurring_dissatisfaction(conn)}


@app.post("/report")
def make_report(use_llm: bool = True, conn=Depends(get_conn), llm=Depends(get_llm)):
    return report.build_brief(conn, llm if use_llm else None)


@app.get("/alerts")
def alerts(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM alerts_outbox ORDER BY id DESC LIMIT 50")]


@app.get("/runs")
def runs(conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 20")]


@app.get("/runs/{run_id}/events")
def run_events(run_id: int, conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM run_events WHERE run_id=? ORDER BY id", (run_id,))]
