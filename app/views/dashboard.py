"""Screen 1: Intelligence Dashboard. Every number comes from the database."""
import json
from collections import defaultdict

import common
import plotly.graph_objects as go
import streamlit as st
from common import chip, esc, kpi, pretty

from beautypulse import analytics, ingest, report
from beautypulse.llm import OllamaClient
from beautypulse.routing import route

conn = common.get_conn()
st.markdown("## Intelligence Dashboard")

try:
    ov = analytics.overview(conn)
except Exception as e:  # noqa: BLE001
    st.error(f"Could not read the database ({e}). Check BP_DB_PATH and that the API is not mid-migration.")
    st.stop()

if ov["reviews"] == 0 or ov["analysed_ok"] == 0:
    common.empty_state("No analysed reviews yet",
                       "Load the synthetic demo corpus, then process it in the Automation Centre (about 7 s per review "
                       "on a laptop) or run the n8n workflow.")
    if ov["reviews"] == 0 and st.button("Load synthetic demo reviews", type="primary"):
        with st.spinner("Loading 50 synthetic reviews..."):
            s = ingest.ingest_file(conn, common.ROOT / "data/synthetic/synthetic_reviews.csv",
                                   common.ROOT / "config/ingest_mapping.yaml")
        st.success(f"Loaded {s.inserted} reviews. Open the Automation Centre to analyse them.")
        st.rerun()
else:
    pending = ov["reviews"] - ov["processed"]
    cols = st.columns(5)
    cols[0].markdown(kpi("Reviews", ov["reviews"], f"{pending} waiting for analysis" if pending else "all analysed"),
                     unsafe_allow_html=True)
    cols[1].markdown(kpi("Analysed by AI", ov["analysed_ok"], f"{ov['processed'] - ov['analysed_ok']} failed or invalid"),
                     unsafe_allow_html=True)
    cols[2].markdown(kpi("Safety signals", ov["safety_alerts"], "simulated alerts only"), unsafe_allow_html=True)
    cols[3].markdown(kpi("Human review queue", ov["queue_open"], "open items"), unsafe_allow_html=True)
    cols[4].markdown(kpi("Synthetic share", f"{(ov['synthetic_share'] or 0) * 100:.0f}%", "of reviews in this database"),
                     unsafe_allow_html=True)

    # ---------- actionable intelligence ----------
    st.markdown("### What needs action")
    safety = analytics.safety_cases(conn)
    emerging = analytics.emerging_issues(conn)
    recurring = analytics.recurring_dissatisfaction(conn)
    cards = []
    by_prod: dict[str, list[dict]] = defaultdict(list)
    for s in safety:
        by_prod[s["product_ref"] or "unknown product"].append(s)
    safety_route = route("skin_reaction", 3, True)
    for prod, items in by_prod.items():
        cards.append(("alert", f"{len(items)} safety signal{'s' if len(items) > 1 else ''} · {prod}",
                      f"Possible adverse reactions. Recommended: Quality and Safety review ({safety_route.priority} priority, "
                      "simulated alert only).", [i["id"] for i in items][:5], "Safety"))
    for e in emerging:
        d = route(e["issue_type"], 2, False)
        cards.append(("watch", f"{pretty(e['issue_type'])} rising · {e['product']}",
                      f"{e['latest']} reviews in {e['week']} vs {e['prior']} the week before. Recommended owner: "
                      f"{pretty(d.team)}.", e["review_ids"], "Emerging"))
    for r in recurring:
        d = route(r["issue_type"], 2, False)
        cards.append(("watch", f"Recurring: {pretty(r['issue_type'])} · {r['product']}",
                      f"{r['n']} complaints across {r['weeks']} weeks. Recommended owner: {pretty(d.team)}.",
                      r["review_ids"], "Recurring"))
    if not cards:
        st.markdown('<div class="card good"><h4>Nothing urgent</h4><div class="muted">No safety signals, rising '
                    'or recurring issues in the analysed reviews.</div></div>', unsafe_allow_html=True)
    kinds = sorted({c[4] for c in cards})
    pick = st.pills("Filter", kinds, selection_mode="multi", default=kinds) if len(kinds) > 1 else kinds
    shown = [c for c in cards if c[4] in (pick or kinds)]
    more = len(shown) > 6 and not st.toggle(f"Show all {len(shown)} items", value=False)
    for tone, title, body, ids, kind in shown[:6] if more else shown:
        st.markdown(f'<div class="card compact {tone}"><div class="row">{chip(kind, "danger" if tone == "alert" else "amber")}'
                    f'<b class="bp-serif">{esc(title)}</b></div><div class="muted">{esc(body)}</div></div>',
                    unsafe_allow_html=True)
        with st.expander("Evidence (review text)"):
            common.evidence_block(conn, ids)

    # ---------- charts ----------
    st.markdown("### Voice of the customer")
    c1, c2 = st.columns(2)
    issues = analytics.issue_counts(conn)
    if issues:
        fig = go.Figure(go.Bar(y=[pretty(i["issue_type"]) for i in issues][::-1], x=[i["n"] for i in issues][::-1],
                               orientation="h", marker_color=common.ROSE,
                               hovertemplate="%{y}: %{x} reviews<extra></extra>"))
        c1.plotly_chart(common.style_fig(fig.update_layout(title="Complaint types"), 340), key="issues")
    else:
        c1.info("No complaints in the analysed reviews.")
    trend = analytics.weekly_issue_trend(conn)
    if trend:
        weeks = sorted({t["week"] for t in trend})
        names = sorted({t["issue_type"] for t in trend})
        chosen = c2.multiselect("Show issue types", names, default=names, format_func=pretty, key="trend_pick")
        fig = go.Figure()
        for k, name in enumerate(n for n in names if n in chosen):
            m = {t["week"]: t["n"] for t in trend if t["issue_type"] == name}
            fig.add_bar(x=weeks, y=[m.get(w, 0) for w in weeks], name=pretty(name),
                        marker_color=common.ISSUE_COLOURS[k % len(common.ISSUE_COLOURS)])
        fig.update_layout(barmode="stack", title="Complaints per week")
        c2.plotly_chart(common.style_fig(fig, 300), key="trend")
    else:
        c2.info("Weekly trend needs review dates.")

    c3, c4 = st.columns([3, 2])
    prods = [r[0] for r in conn.execute("SELECT DISTINCT product_ref FROM reviews WHERE product_ref IS NOT NULL ORDER BY 1")]
    prod = c3.selectbox("Product", ["All products", *prods], key="asp_prod")
    asp = analytics.aspect_sentiment(conn, None if prod == "All products" else prod)
    if asp:
        aspects = sorted({a["aspect"] for a in asp})
        fig = go.Figure()
        for sent in ("positive", "neutral", "mixed", "negative"):
            m = {a["aspect"]: a["n"] for a in asp if a["sentiment"] == sent}
            fig.add_bar(y=[pretty(a) for a in aspects], x=[m.get(a, 0) for a in aspects], name=sent, orientation="h",
                        marker_color=common.SENT_COLOURS[sent])
        fig.update_layout(barmode="stack", title="Sentiment by product aspect")
        c3.plotly_chart(common.style_fig(fig, 340), key="aspects")
    else:
        c3.info("No aspect sentiment for this selection.")
    with c4:
        for title, rows, colour in (("What customers like", analytics.positive_attributes(conn, 6), common.SAGE),
                                    ("Unmet needs", analytics.unmet_needs(conn, 6), common.AMBER)):
            if rows:
                fig = go.Figure(go.Bar(y=[r["phrase"] for r in rows][::-1], x=[r["n"] for r in rows][::-1],
                                       orientation="h", marker_color=colour))
                st.plotly_chart(common.style_fig(fig.update_layout(title=title), 170), key=title)
            else:
                st.markdown(f'<div class="muted"><b>{title}</b>: none found yet.</div>', unsafe_allow_html=True)

    # ---------- weekly brief ----------
    st.markdown("### Weekly brief")
    b1, b2, _ = st.columns([1, 1, 4])
    gen = None
    if b1.button("Generate (template)", help="Deterministic, instant"):
        gen = None
        with st.spinner("Building brief..."):
            gen = report.build_brief(conn, None)
    if b2.button("Generate with local AI", help="Local LLM phrasing; every cited review ID is checked"):
        with st.spinner("Writing brief with the local model..."):
            gen = report.build_brief(conn, OllamaClient())
    latest = conn.execute("SELECT created_at, source, citations_ok, body FROM briefs ORDER BY id DESC LIMIT 1").fetchone()
    if gen:
        st.toast(f"Brief created ({gen['source']})")
        latest = conn.execute("SELECT created_at, source, citations_ok, body FROM briefs ORDER BY id DESC LIMIT 1").fetchone()
    if latest:
        body = json.loads(latest["body"])
        st.markdown(f'<div class="card"><h4>{esc(body["headline"])}</h4><div class="muted">'
                    f'{chip("written by " + latest["source"], "grey")} '
                    f'{chip("all citations verified" if latest["citations_ok"] else "citation problem", "sage" if latest["citations_ok"] else "danger")} '
                    f'{esc(latest["created_at"])}</div></div>', unsafe_allow_html=True)
        for bl in body["bullets"]:
            with st.expander(bl["text"]):
                st.caption("Cited reviews: " + ", ".join(bl["review_ids"]))
                common.evidence_block(conn, bl["review_ids"])
    else:
        st.caption("No brief yet. Generate one above.")

# ---------- real product references (always shown, visibly separate) ----------
st.markdown("### Real Pilgrim product references")
st.markdown(f'<div class="muted">{chip("Public product pages", "grey")} {chip("Context only", "grey")} '
            f'{chip("Never linked to any review", "rose")} The demo reviews above are about fictional DEMO products. '
            'No Pilgrim images, review text or ratings data are used. Prices and ratings are as seen on the cached public '
            'page and may be out of date.</div>', unsafe_allow_html=True)
refs = [dict(r) for r in conn.execute("SELECT * FROM product_reference ORDER BY id")]
if refs:
    cols = st.columns(5)
    for i, r in enumerate(refs):
        with cols[i % 5]:
            st.markdown(f'<div class="card" style="min-height:150px"><div class="muted">{esc(r["category"])}</div>'
                        f'<b>{esc(r["name"])}</b><div class="muted">{esc(r["observed_price"])} · ★ {esc(r["observed_rating"])}</div></div>',
                        unsafe_allow_html=True)
            st.link_button("Official page", r["official_url"], width="stretch")
else:
    st.info("Product references not loaded yet. They load automatically from data/reference/pilgrim_products.csv.")
