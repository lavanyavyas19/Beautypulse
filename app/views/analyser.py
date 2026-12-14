"""Screen 2: AI Review Analyser and human review queue."""
import json
import re

import common
import streamlit as st
from common import chip, esc, pretty

from beautypulse import pipeline, safety
from beautypulse.extract import build_prompt, extract_one
from beautypulse.llm import OllamaClient
from beautypulse.pipeline import resolve_review
from beautypulse.routing import route
from beautypulse.taxonomy import ISSUE_TYPES, TEAMS

conn = common.get_conn()
st.markdown("## AI Review Analyser")

SAMPLES = {
    "Hinglish · burning and redness": "Serum lagate hi chehre pe bahut jalan hui aur laal ho gaya, turant dhoya.",
    "Hinglish · negated reaction": "Bilkul jalan nahi hui, sensitive skin pe bhi mast suit kiya. Texture light hai.",
    "Hinglish · broken pump": "Bottle ka pump kaam nahi kar raha aur serum leak hokar box mein gir gaya.",
    "English · positive with unmet need": "Absorbs quickly and my skin feels hydrated all day. Wish it came in a 100 ml pack and a fragrance-free version.",
    "Hinglish · uncertain cause": "Lagane ke baad kuch dane nikle, pata nahi cream se ya garmi se.",
    "Mixed · late delivery": "Delivery 6 din late hui, product theek tha but packing weak thi.",
}
CLS = {"positive": "pos", "negative": "neg", "neutral": "neu", "mixed": "mix"}


def highlight(text: str, spans: list[tuple[int, int, str, str]]) -> str:
    """spans: (start, end, kind, tooltip). Non-overlapping, earlier span wins."""
    out, pos = [], 0
    for s, e, kind, tip in sorted(spans):
        if s < pos:
            continue
        out.append(esc(text[pos:s]))
        seg = esc(text[s:e])
        out.append(f'<span class="lex" title="{esc(tip)}">{seg}</span>' if kind == "lex"
                   else f'<mark class="{kind}" title="{esc(tip)}">{seg}</mark>')
        pos = e
    out.append(esc(text[pos:]))
    return "".join(out)


def analyse(text: str) -> dict:
    hits = safety.scan(text)
    res, err = None, None
    try:
        res = extract_one(OllamaClient(), text)
        if res.status != "ok":
            err = f"The model returned {res.status}: {res.error}"
    except Exception as e:  # noqa: BLE001
        err = str(e)
    ex = res.extraction if res and res.status == "ok" else None
    dec = safety.merge(bool(ex and ex.safety_flag), hits)
    issue, sev = (ex.issue_type, ex.severity) if ex else ("other", 3 if dec.flag else 0)
    return {"text": text, "res": res, "ex": ex, "hits": hits, "dec": dec, "err": err, "route": route(issue, sev, dec.flag),
            "issue": issue, "sev": sev}


n_open = conn.execute("SELECT COUNT(*) FROM review_queue WHERE status='open'").fetchone()[0]
tab1, tab2 = st.tabs(["Analyse a review", f"Human review queue ({n_open})"])

with tab1:
    left, right = st.columns([5, 4])
    with left:
        sample = st.selectbox("Start from an example, or write your own", ["Write my own", *SAMPLES], key="sample")
        default = SAMPLES.get(sample, "")
        text = st.text_area("Review text (English, Hinglish or mixed)", value=default, height=130, key=f"txt_{sample}",
                            placeholder="Paste a customer review here...")
        go_btn = st.button("Analyse review", type="primary", disabled=not text.strip())
        st.caption("Runs on your laptop with the local model. Nothing leaves this machine. Takes about 5 to 10 seconds.")
    if go_btn:
        with st.spinner("Reading the review with the local model..."):
            st.session_state["analysis"] = analyse(text.strip())
    a = st.session_state.get("analysis")
    if a:
        ex, dec, rt = a["ex"], a["dec"], a["route"]
        if a["err"]:
            st.warning(f"AI analysis unavailable ({a['err']}). Showing the deterministic safety scan and routing only. "
                       "Start Ollama or check the model in the Automation Centre.")
        spans = []
        low = a["text"].lower()
        if ex:
            for asp in ex.aspects:
                q = asp.evidence.strip().lower()
                i = low.find(q) if q else -1
                if i >= 0:
                    spans.append((i, i + len(q), CLS[asp.sentiment], f"{asp.aspect}: {asp.sentiment}"))
        for h in a["hits"]:
            for m in re.finditer(rf"\b{re.escape(h.term)}\b", low):
                tip = f"safety term '{h.term}' ({h.strength}{', negated' if h.negated else ''}{', escalated' if h.escalated else ''})"
                spans.append((m.start(), m.end(), "lex", tip))
        st.markdown(f'<div class="card"><div class="rev">{highlight(a["text"], spans)}</div>'
                    f'<div class="muted" style="margin-top:.4rem">Green: positive evidence · Rose: negative evidence · '
                    f'Red underline: safety lexicon term</div></div>', unsafe_allow_html=True)

        if dec.flag:
            verdict = ("danger", "Safety alert", f"source: {dec.source}")
        elif dec.needs_review:
            verdict = ("amber", "Human check", "weak or negated safety term")
        else:
            verdict = ("sage", "No safety signal", "")
        c = st.columns(4)
        c[0].markdown(common.kpi("Safety", verdict[1], verdict[2]), unsafe_allow_html=True)
        c[1].markdown(common.kpi("Complaint type", pretty(a["issue"]), f"severity {a['sev']} of 3"), unsafe_allow_html=True)
        c[2].markdown(common.kpi("Recommended team", pretty(rt.team), f"{rt.priority} · rule {rt.rule_id}"), unsafe_allow_html=True)
        c[3].markdown(common.kpi("Confidence", f"{ex.confidence:.0%}" if ex else "n/a",
                                 f"{a['res'].latency_ms} ms" if a["res"] and a["res"].latency_ms else ""), unsafe_allow_html=True)
        st.markdown(f'<div class="muted">Routing is a recommendation only. No email, Slack message or business action is '
                    f'sent. CC: {esc(", ".join(rt.cc) or "none")}.</div>', unsafe_allow_html=True)

        if ex:
            d1, d2 = st.columns([3, 2])
            with d1:
                st.markdown("#### Aspects and evidence")
                if ex.aspects:
                    rows = [{"Aspect": pretty(x.aspect), "Sentiment": x.sentiment, "Evidence quote": x.evidence,
                             "Quote verified": "yes" if v else "NO"} for x, (_, _, _, v) in zip(ex.aspects, a["res"].aspects, strict=True)]
                    st.dataframe(rows, hide_index=True, width="stretch")
                else:
                    st.caption("No specific aspects found.")
            with d2:
                st.markdown("#### What the customer said they like / need")
                st.markdown("".join(chip(p, "sage") for p in ex.positive_attributes) or '<span class="muted">No positives noted.</span>',
                            unsafe_allow_html=True)
                st.markdown("".join(chip(p, "amber") for p in ex.unmet_needs) or '<span class="muted">No unmet needs noted.</span>',
                            unsafe_allow_html=True)
                if ex.safety_reason:
                    st.markdown(f'<div class="muted">Safety reason: {esc(ex.safety_reason)}</div>', unsafe_allow_html=True)
            with st.expander("Structured JSON output"):
                st.json(json.loads(ex.model_dump_json()))
            st.caption(f"Model {a['res'].model} · prompt version {build_prompt()[1]} · "
                       f"{a['res'].attempts} attempt(s) · evidence verified {a['res'].evidence_verified_count}/{a['res'].evidence_total}")
        st.divider()
        prods = [r[0] for r in conn.execute("SELECT DISTINCT product_ref FROM reviews WHERE product_ref LIKE 'DEMO-%' ORDER BY 1")]
        p1, p2 = st.columns([2, 3])
        prod = p1.selectbox("Attach to a demo product (optional)", ["None", *prods])
        if p2.button("Add to demo database and route"):
            rid = common.add_manual_review(conn, a["text"], None if prod == "None" else prod)
            if rid is None:
                st.info("This exact review is already in the database.")
            else:
                with st.spinner("Processing through the pipeline..."):
                    s = pipeline.process_pending(conn, OllamaClient(), trigger="ui", id_prefix=rid)
                st.success(f"Saved as {rid}: {s['ok']} analysed, {s['queued']} queued for review, {s['alerts']} simulated alert(s).")

with tab2:
    st.caption("Low-confidence, high-severity, unverified-evidence and safety items wait here for a person. "
               "Decisions are stored and change the recommended routing.")
    reasons = [r[0] for r in conn.execute("SELECT DISTINCT reason FROM review_queue WHERE status='open'")]
    flat = sorted({x for r in reasons for x in r.split(",")})
    flt = st.multiselect("Filter by reason", flat, format_func=pretty) if flat else []
    items = [dict(r) for r in conn.execute(
        "SELECT q.review_id, q.reason, q.created_at, r.text, r.product_ref, f.issue_type, f.severity, f.safety_flag, "
        "f.confidence, e.team, e.priority FROM review_queue q JOIN reviews r ON r.id=q.review_id "
        "LEFT JOIN findings f ON f.review_id=q.review_id LEFT JOIN routing_events e ON e.review_id=q.review_id "
        "WHERE q.status='open' ORDER BY f.safety_flag DESC, f.severity DESC, q.created_at")]
    if flt:
        items = [i for i in items if set(i["reason"].split(",")) & set(flt)]
    if not items:
        common.empty_state("The queue is clear", "Nothing is waiting for a human decision.")
    for it in items[:15]:
        tone = "alert" if it["safety_flag"] else "watch"
        st.markdown(f'<div class="card {tone}"><div>{"".join(chip(pretty(x), "danger" if x == "safety_flag" else "amber") for x in it["reason"].split(","))}'
                    f' {chip(it["product_ref"] or "no product", "grey")}</div><div class="rev" style="margin:.4rem 0">{esc(it["text"])}</div>'
                    f'<div class="muted">AI: {pretty(it["issue_type"]) if it["issue_type"] else "not analysed"}'
                    f'{" · severity " + str(it["severity"]) if it["severity"] is not None else ""}'
                    f'{" · confidence " + format(it["confidence"], ".0%") if it["confidence"] is not None else ""}'
                    f' · suggested team: {pretty(it["team"]) if it["team"] else "none"}</div></div>', unsafe_allow_html=True)
        with st.form(f"f_{it['review_id']}"):
            f1, f2, f3, f4 = st.columns([2, 2, 2, 1])
            choice = f1.radio("Decision", ["Approve AI result", "Override"], key=f"d_{it['review_id']}", horizontal=True)
            team = f2.selectbox("Team (if override)", TEAMS, index=list(TEAMS).index(it["team"]) if it["team"] in TEAMS else 0,
                                format_func=pretty, key=f"t_{it['review_id']}")
            issue = f3.selectbox("Complaint type (if override)", ISSUE_TYPES,
                                 index=list(ISSUE_TYPES).index(it["issue_type"]) if it["issue_type"] in ISSUE_TYPES else 0,
                                 format_func=pretty, key=f"i_{it['review_id']}")
            f4.write("")
            if f4.form_submit_button("Save", type="primary"):
                try:
                    if choice == "Override":
                        resolve_review(conn, it["review_id"], "overridden", {"team": team, "issue_type": issue})
                    else:
                        resolve_review(conn, it["review_id"], "approved")
                    st.toast(f"Saved decision for {it['review_id']}")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(f"Could not save the decision: {e}")
    if len(items) > 15:
        st.caption(f"Showing 15 of {len(items)} open items. Use the filter to narrow the list.")
    done = [dict(r) for r in conn.execute(
        "SELECT review_id, decision, overrides, resolved_at FROM review_queue WHERE status='resolved' ORDER BY resolved_at DESC LIMIT 10")]
    if done:
        with st.expander(f"Recent decisions ({len(done)})"):
            st.dataframe(done, hide_index=True, width="stretch")
