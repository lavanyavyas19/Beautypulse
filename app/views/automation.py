"""Screen 3: Automation Centre. Pipeline control, n8n status, run logs, simulated alerts, evaluation, integrity."""
import json
import re

import common
import streamlit as st
from common import chip, esc, pretty

from beautypulse import config, ingest, maintenance, pipeline
from beautypulse.llm import OllamaClient

conn = common.get_conn()
st.markdown("## Automation Centre")
st.markdown('<div class="card good"><b>Safe by design.</b> <span class="muted">Alerts and departmental routing are '
            'simulated and written to a local outbox. Nothing is emailed, posted to Slack or sent to any business system. '
            'A person approves or overrides every uncertain case.</span></div>', unsafe_allow_html=True)

# ---------- status ----------
if st.button("Refresh status"):
    common.service_status.clear()
svc = common.service_status()
st.markdown('<div class="bp-chips">' + common.status_chip("Ollama", svc["ollama"]) +
            common.status_chip(f"Model {config.MODEL}", svc["model_ready"]) +
            common.status_chip(f"API :{config.API_PORT}", svc["api"]) + common.status_chip("n8n :5678", svc["n8n"]) +
            chip(f"DB {config.DB_PATH.name}", "grey") + '</div>', unsafe_allow_html=True)
if not svc["ollama"]:
    st.warning("Ollama is not running. Analysis will fail; the safety lexicon still works. Start it with `brew services start ollama`.")
elif not svc["model_ready"]:
    st.warning(f"Model {config.MODEL} is not pulled. Run `ollama pull {config.MODEL}`.")

# ---------- workflow diagram ----------
st.markdown("### Workflow")
last = conn.execute("SELECT * FROM runs WHERE trigger='n8n' AND rows_in>0 ORDER BY id DESC LIMIT 1").fetchone()
stat = (lambda k: str(last[k]) if last else "-")
steps = [("Trigger", "Manual or daily schedule"), ("1 Ingest", "Config-driven import"),
         ("2 AI extraction", f"Last run: {stat('rows_ok')} of {stat('rows_in')} ok"),
         ("Safety alert?", f"Last run: {stat('alerts')} simulated"), ("Needs review?", f"Last run: {stat('rows_queued')} queued"),
         ("3 Weekly brief", "Citation-checked")]
st.markdown('<div class="flow">' + '<span class="arrow">→</span>'.join(
    f'<div class="step"><div class="t">{esc(t)}</div><div class="d">{esc(d)}</div></div>' for t, d in steps) +
    '</div><div class="flow" style="margin-top:.4rem"><div class="step err"><div class="t">Error branch</div>'
    '<div class="d">Any failure is written to the run log and the run stops visibly in n8n</div></div></div>',
    unsafe_allow_html=True)
st.link_button("Open n8n canvas (localhost:5678)", common.N8N_URL, disabled=not svc["n8n"])

# ---------- ingestion ----------
st.markdown("### Data ingestion")
i1, i2 = st.columns(2)
with i1:
    up = st.file_uploader("Upload a CSV or JSONL review export", type=["csv", "jsonl"])
    if up is not None:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", up.name)
        dest = common.ROOT / "data" / "uploads" / safe
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(up.getvalue())
        st.success(f"Saved to data/uploads/{safe}")
    files = sorted(p for pat in ("*.csv", "*.jsonl") for p in (common.ROOT / "data").rglob(pat) if "reference" not in p.parts)
    rel = [str(p.relative_to(common.ROOT)) for p in files]
    src = st.selectbox("Source file", rel) if rel else None
with i2:
    maps = sorted((common.ROOT / "config").glob("ingest_mapping*.yaml"))
    mp = st.selectbox("Column mapping", [m.name for m in maps]) if maps else None
    if mp:
        st.code((common.ROOT / "config" / mp).read_text(encoding="utf-8"), language="yaml")
st.caption("To load an authorised real export, copy the mapping file, set the column names, `is_synthetic: false` and "
           "`authorised_export: true`. No code changes. Personal data (emails, phone numbers) is redacted on import.")
if st.button("Ingest selected file", disabled=not (src and mp)):
    try:
        with st.spinner("Importing..."):
            s = ingest.ingest_file(conn, common.ROOT / src, common.ROOT / "config" / mp)
        a, b, c = st.columns(3)
        a.metric("New reviews", s.inserted)
        b.metric("Duplicates skipped", s.duplicates)
        c.metric("Empty rows skipped", s.skipped_empty)
    except ingest.IngestError as e:
        st.error(f"Import refused: {e}")
    except Exception as e:  # noqa: BLE001
        st.error(f"Import failed: {e}. Check the file format and the column mapping.")

# ---------- processing ----------
st.markdown("### Process pending reviews")
pending = conn.execute("SELECT COUNT(*) FROM reviews WHERE id NOT IN (SELECT review_id FROM extractions "
                       "WHERE NOT (status='failed' AND COALESCE(error,'') NOT LIKE 'pipeline_error%'))").fetchone()[0]
p1, p2, p3 = st.columns([2, 2, 1])
batch = p1.slider("Batch size", 1, 50, min(5, max(1, pending)) if pending else 1)
prefix = p2.text_input("Only IDs starting with (optional)", "")
p3.markdown(common.kpi("Pending", pending, f"≈ {pending * 7 // 60 + 1} min total"), unsafe_allow_html=True)
if st.button("Run pipeline now (without n8n)", type="primary", disabled=pending == 0):
    with st.spinner(f"Analysing up to {batch} reviews with the local model (about 7 s each)..."):
        s = pipeline.process_pending(conn, OllamaClient(), trigger="ui", limit=batch, id_prefix=prefix)
    if s["rows_in"] and s["ok"] == 0:
        st.error("Every review failed, so the AI model is probably not reachable. Records were kept with the safety "
                 "lexicon applied and will be retried automatically on the next run.")
    else:
        st.success(f"{s['ok']} analysed, {s['failed']} failed, {s['queued']} queued for review, {s['alerts']} simulated alert(s).")
if pending == 0:
    st.caption("Nothing waiting. Ingest new reviews first.")

# ---------- run log ----------
st.markdown("### Run log")
runs = [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 25")]
if not runs:
    common.empty_state("No runs yet", "Run the pipeline above or execute the n8n workflow.")
else:
    st.dataframe([{"Run": r["id"], "Trigger": r["trigger"], "Started": r["started_at"], "Finished": r["finished_at"] or "-",
                   "Rows": r["rows_in"], "OK": r["rows_ok"], "Failed": r["rows_failed"], "Queued": r["rows_queued"],
                   "Alerts": r["alerts"], "Model": r["model"]} for r in runs], hide_index=True, width="stretch")
    pick = st.selectbox("Execution log for run", [r["id"] for r in runs])
    ev = [dict(r) for r in conn.execute("SELECT ts, step, level, message FROM run_events WHERE run_id=? ORDER BY id", (pick,))]
    if ev:
        st.dataframe([{"Time": e["ts"], "Level": e["level"].upper(), "Step": e["step"], "Message": e["message"]} for e in ev],
                     hide_index=True, width="stretch")
    else:
        st.caption("This run has no logged events.")

# ---------- alerts + routing ----------
st.markdown("### Simulated alerts and routing")
a1, a2 = st.columns([3, 2])
alerts = [dict(r) for r in conn.execute("SELECT review_id, message, created_at FROM alerts_outbox ORDER BY id DESC LIMIT 30")]
with a1:
    if alerts:
        st.dataframe([{"Review": a["review_id"], "Alert (simulated)": a["message"], "Created": a["created_at"]} for a in alerts],
                     hide_index=True, width="stretch")
    else:
        st.info("No safety alerts raised.")
with a2:
    team = [dict(r) for r in conn.execute("SELECT team, status, COUNT(*) n FROM routing_events GROUP BY 1, 2 ORDER BY n DESC")]
    if team:
        st.dataframe([{"Team": pretty(t["team"]), "Status": t["status"], "Reviews": t["n"]} for t in team],
                     hide_index=True, width="stretch")
    else:
        st.caption("No routing recommendations yet.")

# ---------- evaluation ----------
st.markdown("### Evaluation")
res_dir = common.ROOT / "eval" / "results"
latest = {}
for split in ("dev", "test"):
    fs = sorted(res_dir.glob(f"{split}_*.json")) if res_dir.exists() else []
    if fs:
        latest[split] = json.loads(fs[-1].read_text(encoding="utf-8"))
if not latest:
    st.info("No evaluation results yet. Run `python scripts/run_eval.py dev` in a terminal.")
for split, r in latest.items():
    o, m = r["overall"], r["meta"]
    sc = o["safety_combined"]
    lo, hi = sc["recall_ci95"]
    kind = "Development set (synthetic, written by the project author, used for tuning)" if split == "dev" else \
        "Frozen test set (written and labelled by the project owner)"
    st.markdown(f'<div class="card {"watch" if split == "dev" else "good"}"><h4>{esc(kind)}</h4>'
                f'<div class="muted">n = {o["n"]} · model {esc(m["model"])} · prompt {esc(m["prompt_version"])} · {esc(m["ran_at"])}</div></div>',
                unsafe_allow_html=True)
    k = st.columns(5)
    k[0].metric("Issue macro-F1", f"{o['issue_macro_f1']:.2f}", f"majority baseline {o['baseline_majority_macro_f1']:.2f}", delta_color="off")
    af = o["aspect_sentiment"]["f1"]
    k[1].metric("Aspect F1", "n/a" if af is None else f"{af:.2f}")
    k[2].metric("Safety recall", f"{sc['tp']}/{sc['positives']}", f"95% CI {lo:.2f} to {hi:.2f}", delta_color="off")
    k[3].metric("Valid JSON (1st pass)", f"{o['valid_first_pass']:.0%}")
    k[4].metric("Latency p50 / p95", f"{o['latency_ms_p50'] / 1000:.1f} / {o['latency_ms_p95'] / 1000:.1f} s")
    if split == "dev":
        st.caption(f"Treat these as preliminary. With only {sc['positives']} safety positives and an easy synthetic set, a perfect "
                   "score says little about real-world performance. Only the frozen test set supports a performance claim.")

# ---------- integrity ----------
st.markdown("### Data integrity")
issues = maintenance.integrity_report(conn)
if issues:
    for i in issues:
        st.warning(f"{i['check']}: {i['count']} (e.g. {', '.join(map(str, i['ids']))})")
else:
    st.success("All integrity checks pass: no duplicate alerts, no orphan runs, no stale queue entries.")
