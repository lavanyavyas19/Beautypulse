"""Shared UI helpers: theme, database access, status checks, small HTML components."""
import hashlib
import html
import sys
from datetime import date, datetime
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from beautypulse import config, db, maintenance

PLUM, ROSE, IVORY, BLUSH = "#3B1F3A", "#B76E79", "#FBF7F2", "#F3E7E4"
SAGE, AMBER, DANGER, MUTED = "#7A9E8E", "#C98B2B", "#A63D40", "#8A7A86"
SENT_COLOURS = {"positive": SAGE, "neutral": "#CFC6BD", "mixed": AMBER, "negative": ROSE}
ISSUE_COLOURS = ["#A63D40", "#B76E79", "#C98B2B", "#8E6C8A", "#7A9E8E", "#6F8FAF", "#5B3A57", "#C9A27E",
                 "#9C8F99", "#D9A5A0", "#CFC6BD"]
N8N_URL, OLLAMA_URL = "http://localhost:5678", config.OLLAMA_URL

CSS = f"""
<style>
:root {{ --plum:{PLUM}; --rose:{ROSE}; --ivory:{IVORY}; --blush:{BLUSH}; --sage:{SAGE}; --amber:{AMBER}; --danger:{DANGER}; }}
.stApp {{ background: radial-gradient(1200px 500px at 85% -10%, #F6E4E1 0%, {IVORY} 55%); }}
.block-container {{ padding-top: 3.6rem; max-width: 1280px; }}
h1,h2,h3,.bp-serif {{ font-family: Georgia, 'Times New Roman', serif !important; color: var(--plum); letter-spacing:.2px; }}
h2 {{ font-weight: 600 !important; }}
.bp-brand {{ display:flex; align-items:baseline; gap:.7rem; }}
.bp-brand .name {{ font-family: Georgia, serif; font-size:2rem; color:var(--plum); }}
.bp-brand .name b {{ color:var(--rose); font-weight:600; }}
.bp-brand .tag {{ color:{MUTED}; font-size:.9rem; letter-spacing:.14em; text-transform:uppercase; }}
.bp-chips {{ display:flex; gap:.5rem; flex-wrap:wrap; margin:.45rem 0 .2rem; }}
.chip {{ display:inline-block; padding:.18rem .65rem; border-radius:999px; font-size:.76rem; border:1px solid #E2CFCB;
  background:#fff; color:var(--plum); white-space:nowrap; }}
.chip.rose {{ background:#FBEDEC; border-color:#E8BEC1; color:#8C3F4B; }}
.chip.sage {{ background:#EAF2EE; border-color:#BFD6CB; color:#3F6B58; }}
.chip.amber {{ background:#FBF1DD; border-color:#EBCF98; color:#80570F; }}
.chip.danger {{ background:#F9E3E3; border-color:#E4A8A9; color:{DANGER}; }}
.chip.grey {{ background:#F1EEEC; border-color:#DDD6D2; color:{MUTED}; }}
.kpi {{ background:#fff; border:1px solid #EFDFDC; border-radius:16px; padding:.9rem 1.05rem;
  box-shadow:0 6px 18px rgba(59,31,58,.06); }}
.kpi .v {{ font-family:Georgia,serif; font-size:2rem; color:var(--plum); line-height:1.1; }}
.kpi .l {{ color:{MUTED}; font-size:.78rem; letter-spacing:.09em; text-transform:uppercase; }}
.kpi .s {{ color:{MUTED}; font-size:.78rem; margin-top:.15rem; }}
.card {{ background:#fff; border:1px solid #EFDFDC; border-radius:16px; padding:1rem 1.1rem;
  box-shadow:0 6px 18px rgba(59,31,58,.05); margin-bottom:.35rem; }}
.card.alert {{ border-left:5px solid var(--danger); }}
.card.watch {{ border-left:5px solid var(--amber); }}
.card.good {{ border-left:5px solid var(--sage); }}
.card.compact {{ padding:.6rem .9rem; margin-bottom:.2rem; }}
.card .row {{ display:flex; gap:.6rem; align-items:center; margin-bottom:.15rem; font-size:1.05rem; }}
.card h4 {{ margin:.1rem 0 .3rem; font-family:Georgia,serif; color:var(--plum); }}
.muted {{ color:{MUTED}; font-size:.85rem; }}
.rev {{ line-height:1.9; font-size:1.02rem; }}
mark.pos {{ background:#DCEBE3; color:inherit; padding:.05rem .2rem; border-radius:4px; }}
mark.neg {{ background:#F5D6D8; color:inherit; padding:.05rem .2rem; border-radius:4px; }}
mark.neu {{ background:#ECE6E1; color:inherit; padding:.05rem .2rem; border-radius:4px; }}
mark.mix {{ background:#F6E7C5; color:inherit; padding:.05rem .2rem; border-radius:4px; }}
span.lex {{ border-bottom:2px solid var(--danger); }}
.flow {{ display:flex; gap:.4rem; align-items:stretch; flex-wrap:wrap; }}
.step {{ flex:1; min-width:120px; background:#fff; border:1px solid #EFDFDC; border-radius:14px; padding:.6rem .7rem; }}
.step .t {{ font-weight:600; color:var(--plum); font-size:.88rem; }}
.step .d {{ color:{MUTED}; font-size:.76rem; }}
.step.err {{ background:#FBEDEC; border-color:#E8BEC1; }}
.arrow {{ align-self:center; color:var(--rose); }}
.stTabs [data-baseweb="tab"] {{ font-family:Georgia,serif; }}
div[data-testid="stMetricValue"] {{ font-family:Georgia,serif; }}
footer {{ visibility:hidden; }}
</style>
"""

DISCLAIMER = ("Independent portfolio project. Not affiliated with or endorsed by Pilgrim. Trademarks belong to their "
              "owners. All customer reviews shown are synthetic and written for this demo.")


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{esc(text)}</span>'


def kpi(label: str, value, sub: str = "") -> str:
    return (f'<div class="kpi"><div class="l">{esc(label)}</div><div class="v">{esc(value)}</div>'
            f'<div class="s">{esc(sub)}</div></div>')


def pretty(s: str | None) -> str:
    return (s or "").replace("_", " ").capitalize()


def get_conn():
    """Open the project database. First open per session: load product references and run housekeeping."""
    conn = db.connect(config.DB_PATH)
    if not st.session_state.get("_bp_ready"):
        try:
            if not conn.execute("SELECT 1 FROM product_reference LIMIT 1").fetchone():
                maintenance.load_product_reference(conn, ROOT / "data" / "reference" / "pilgrim_products.csv")
            maintenance.housekeeping(conn)
        except Exception as e:  # noqa: BLE001  UI must still open
            st.session_state["_bp_warn"] = f"Start-up housekeeping skipped: {e}"
        st.session_state["_bp_ready"] = True
    return conn


def review_texts(conn, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    return [dict(r) for r in conn.execute(
        f"SELECT id, product_ref, created_at, text FROM reviews WHERE id IN ({q})", ids)]


def evidence_block(conn, ids: list[str]) -> None:
    for r in review_texts(conn, ids):
        st.markdown(f'<div class="muted"><b>{esc(r["id"])}</b> · {esc(r["product_ref"])} · {esc(r["created_at"])}'
                    f'</div><div class="rev">{esc(r["text"])}</div>', unsafe_allow_html=True)


def style_fig(fig, height: int = 320):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=36, b=8), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(family="-apple-system, Segoe UI, sans-serif", color=PLUM),
                      title=dict(font=dict(family="Georgia, serif", size=16), x=0), legend=dict(orientation="h", y=-0.2))
    fig.update_xaxes(gridcolor="#EFE4E1", zeroline=False)
    fig.update_yaxes(gridcolor="#EFE4E1", zeroline=False)
    return fig


def _get(url: str, timeout: float = 1.5):
    try:
        return httpx.get(url, timeout=timeout)
    except httpx.HTTPError:
        return None


@st.cache_data(ttl=8, show_spinner=False)
def service_status() -> dict:
    o = _get(f"{OLLAMA_URL}/api/tags")
    models = [m.get("name", "") for m in o.json().get("models", [])] if o is not None and o.status_code == 200 else []
    a = _get(f"http://localhost:{config.API_PORT}/health")
    n = _get(f"{N8N_URL}/healthz")
    return {"ollama": o is not None and o.status_code == 200, "model_ready": config.MODEL in models,
            "api": a is not None and a.status_code == 200, "n8n": n is not None and n.status_code == 200}


def status_chip(label: str, ok: bool, detail: str = "") -> str:
    return chip(f"{'●' if ok else '○'} {label}{(' · ' + detail) if detail else ''}", "sage" if ok else "grey")


def add_manual_review(conn, text: str, product: str | None) -> str | None:
    """Insert a typed review as a synthetic, clearly labelled row. Returns its id, or None if already present."""
    rid = "UI-" + datetime.now().strftime("%Y%m%d%H%M%S")
    cur = conn.execute(
        "INSERT OR IGNORE INTO reviews(id, source, source_licence, is_synthetic, text, product_ref, category, "
        "rating, created_at, content_hash, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (rid, "ui_manual", "typed into the demo UI", 1, text.strip(), product, None, None,
         date.today().isoformat(), hashlib.sha256(text.strip().lower().encode()).hexdigest(), db.now()))
    conn.commit()
    return rid if cur.rowcount else None


def empty_state(title: str, body: str) -> None:
    st.markdown(f'<div class="card" style="text-align:center;padding:2rem"><h4>{esc(title)}</h4>'
                f'<div class="muted">{esc(body)}</div></div>', unsafe_allow_html=True)
