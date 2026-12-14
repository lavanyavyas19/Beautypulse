import json

import pytest

from beautypulse import db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def add_review(conn, rid, text, synthetic=1):
    conn.execute(
        "INSERT INTO reviews(id, source, source_licence, is_synthetic, text, content_hash, ingested_at)"
        " VALUES (?,?,?,?,?,?,?)", (rid, "test", "test", synthetic, text, rid + text, db.now()))
    conn.commit()


def good(**kw):
    base = {"language": "en", "aspects": [], "issue_type": "none", "severity": 0,
            "safety_flag": False, "safety_reason": "", "positive_attributes": [],
            "unmet_needs": [], "confidence": 0.9}
    base.update(kw)
    return json.dumps(base)
