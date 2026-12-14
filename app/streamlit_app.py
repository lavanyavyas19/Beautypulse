"""BeautyPulse AI. Entry point: global header, data-provenance badges, three screens."""
import common
import streamlit as st
from common import chip, esc, status_chip

st.set_page_config(page_title="BeautyPulse AI", page_icon="🌸", layout="wide")
st.markdown(common.CSS, unsafe_allow_html=True)

conn = common.get_conn()
tot, real = conn.execute("SELECT COUNT(*), COALESCE(SUM(1-is_synthetic),0) FROM reviews").fetchone()
if real:
    data_chip = chip(f"● {real} of {tot} reviews are authorised real exports", "amber")
else:
    data_chip = chip("● Synthetic demo reviews · fictional DEMO products", "rose")
svc = common.service_status()
st.markdown(
    f'<div class="bp-brand"><span class="name">Beauty<b>Pulse</b> AI</span>'
    f'<span class="tag">Review intelligence for beauty teams</span></div>'
    f'<div class="bp-chips">{data_chip}{chip("Real Pilgrim product references: context only, never linked to reviews", "grey")}'
    f'{status_chip("Local LLM " + esc(common.config.MODEL), svc["ollama"] and svc["model_ready"])}'
    f'{chip("₹0 · runs locally", "sage")}</div>', unsafe_allow_html=True)
if "_bp_warn" in st.session_state:
    st.warning(st.session_state["_bp_warn"])

pg = st.navigation([
    st.Page("views/dashboard.py", title="Intelligence Dashboard", icon="📊", default=True),
    st.Page("views/analyser.py", title="AI Review Analyser", icon="🔬"),
    st.Page("views/automation.py", title="Automation Centre", icon="⚙️"),
], position="top")
pg.run()
st.markdown(f'<div class="muted" style="margin-top:2rem;text-align:center">{esc(common.DISCLAIMER)}</div>',
            unsafe_allow_html=True)
