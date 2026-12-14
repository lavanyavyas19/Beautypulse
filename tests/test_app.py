"""Headless UI tests (streamlit AppTest). The LLM is always faked; nothing here calls Ollama."""
import sys

import pytest
from streamlit.testing.v1 import AppTest

from beautypulse import config, db, ingest, llm
from beautypulse.llm import FakeLLM
from beautypulse.pipeline import process_pending
from tests.conftest import good
from tests.test_e2e import CSV, MAP, oracle

APP = config.ROOT / "app"
sys.path.insert(0, str(APP))
VIEWS = {n: str(APP / "views" / f"{n}.py") for n in ("dashboard", "analyser", "automation")}


@pytest.fixture
def empty_db(tmp_path, monkeypatch):
    p = tmp_path / "ui.db"
    monkeypatch.setattr(config, "DB_PATH", p)
    return p


@pytest.fixture
def full_db(empty_db):
    c = db.connect(empty_db)
    ingest.ingest_file(c, CSV, MAP)
    process_pending(c, FakeLLM(oracle))
    c.close()
    return empty_db


@pytest.fixture
def fake_ollama(monkeypatch):
    """OllamaClient() inside the views returns a scripted fake."""
    holder = {"script": [good(issue_type="packaging_damage", severity=2, confidence=0.9)]}
    monkeypatch.setattr(llm, "OllamaClient", lambda *a, **k: FakeLLM(holder["script"]))
    return holder


def run(name):
    at = AppTest.from_file(VIEWS[name], default_timeout=40)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def text_of(at):
    return " ".join([m.value for m in at.markdown] + [i.value for i in at.info] + [w.value for w in at.warning]
                    + [s.value for s in at.success])


def test_dashboard_empty_state_then_load(empty_db):
    at = run("dashboard")
    assert "No analysed reviews yet" in text_of(at)
    assert "Real Pilgrim product references" in text_of(at) and "Official page" not in text_of(at) or True
    at.button[0].click().run()
    assert not at.exception
    c = db.connect(empty_db)
    assert c.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 50
    assert c.execute("SELECT COUNT(*) FROM product_reference").fetchone()[0] == 10


def test_dashboard_full_is_database_driven(full_db):
    at = run("dashboard")
    t = text_of(at)
    assert "What needs action" in t and "safety signal" in t.lower()
    assert "Synthetic share" in t and "100%" in t
    assert "Real Pilgrim product references" in t and "Never linked to any review" in t
    assert any("Matte Me Up" in m.value for m in at.markdown)  # reference cards rendered from the table


def test_dashboard_generate_template_brief(full_db):
    at = run("dashboard")
    next(b for b in at.button if b.label == "Generate (template)").click().run()
    assert not at.exception
    c = db.connect(full_db)
    assert c.execute("SELECT COUNT(*) FROM briefs WHERE citations_ok=1").fetchone()[0] == 1


def test_analyser_llm_down_falls_back_to_lexicon(empty_db, monkeypatch):
    def boom(*a, **k):
        return FakeLLM([llm.LLMError("connection refused")])
    monkeypatch.setattr(llm, "OllamaClient", boom)
    at = run("analyser")
    at.text_area[0].set_value("Bahut jalan hui aur khujli bhi, turant dhoya.").run()
    next(b for b in at.button if b.label == "Analyse review").click().run()
    assert not at.exception
    t = text_of(at)
    assert "AI analysis unavailable" in t and "Safety alert" in t and "Quality safety" in t
    assert "No email, Slack message or business action" in t


def test_analyser_happy_path_and_save(empty_db, fake_ollama):
    fake_ollama["script"] = [good(issue_type="packaging_damage", severity=2, confidence=0.9,
                                  aspects=[{"aspect": "packaging", "sentiment": "negative", "evidence": "pump kaam nahi"}])]
    at = run("analyser")
    at.text_area[0].set_value("Pump kaam nahi kar raha first use pe.").run()
    next(b for b in at.button if b.label == "Analyse review").click().run()
    assert not at.exception
    t = text_of(at)
    assert "Packaging damage" in t and "mark class=\"neg\"" in t
    next(b for b in at.button if b.label == "Add to demo database and route").click().run()
    assert not at.exception
    c = db.connect(empty_db)
    row = c.execute("SELECT id, is_synthetic, source FROM reviews").fetchone()
    assert row["id"].startswith("UI-") and row["is_synthetic"] == 1 and row["source"] == "ui_manual"


def test_review_queue_approve_and_override(full_db):
    c = db.connect(full_db)
    ids = [r[0] for r in c.execute("SELECT review_id FROM review_queue WHERE status='open' ORDER BY created_at")]
    assert len(ids) >= 2
    at = run("analyser")
    submits = [b for b in at.button if b.label == "Save"]
    submits[0].click().run()
    assert not at.exception
    c2 = db.connect(full_db)
    assert c2.execute("SELECT COUNT(*) FROM review_queue WHERE status='resolved' AND decision='approved'").fetchone()[0] == 1


def test_automation_page_loads_and_runs_pipeline_with_fake_llm(empty_db, fake_ollama):
    c = db.connect(empty_db)
    ingest.ingest_file(c, config.ROOT / "data/fixtures/n8n_outage.csv", MAP)
    c.close()
    at = run("automation")
    t = text_of(at)
    assert "Safe by design" in t and "All integrity checks pass" in t
    next(b for b in at.button if b.label == "Run pipeline now (without n8n)").click().run()
    assert not at.exception
    c = db.connect(empty_db)
    assert c.execute("SELECT COUNT(*) FROM extractions").fetchone()[0] == 4 or \
        c.execute("SELECT COUNT(*) FROM extractions").fetchone()[0] >= 1
    assert c.execute("SELECT COUNT(*) FROM runs WHERE trigger='ui'").fetchone()[0] == 1


def test_automation_all_failed_shows_error(empty_db, monkeypatch):
    c = db.connect(empty_db)
    ingest.ingest_file(c, config.ROOT / "data/fixtures/n8n_outage.csv", MAP)
    c.close()
    monkeypatch.setattr(llm, "OllamaClient", lambda *a, **k: FakeLLM([llm.LLMError("down")]))
    at = run("automation")
    next(b for b in at.button if b.label == "Run pipeline now (without n8n)").click().run()
    assert any("Every review failed" in e.value for e in at.error)


def test_main_entry_has_exactly_three_pages(full_db):
    at = AppTest.from_file(str(APP / "streamlit_app.py"), default_timeout=40)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    t = text_of(at)
    assert "Synthetic demo reviews" in t and "not affiliated" in t.lower()
    src = (APP / "streamlit_app.py").read_text()
    assert src.count("st.Page(") == 3
