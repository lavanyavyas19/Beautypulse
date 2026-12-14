import pytest
import yaml

from beautypulse.ingest import IngestError, ingest_file, redact_pii


def mapping(tmp_path, **over):
    m = {"format": "csv",
         "columns": {"id": "rid", "text": "body", "rating": "stars"},
         "defaults": {"source": "t", "source_licence": "t", "is_synthetic": True},
         "authorised_export": False, "redact_pii": True}
    m.update(over)
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(m))
    return p


def test_ingest_dedupe_and_empty(conn, tmp_path):
    f = tmp_path / "r.csv"
    f.write_text("rid,body,stars\n1,Good cream,5\n2,good cream,4\n3,,3\n4,Other,2\n")
    s = ingest_file(conn, f, mapping(tmp_path))
    assert (s.inserted, s.duplicates, s.skipped_empty) == (2, 1, 1)
    assert ingest_file(conn, f, mapping(tmp_path)).inserted == 0


def test_different_column_names_need_no_code_change(conn, tmp_path):
    f = tmp_path / "r.jsonl"
    f.write_text('{"id": "a", "review": "Nice serum"}\n')
    m = mapping(tmp_path, format="jsonl", columns={"id": "id", "text": "review"})
    assert ingest_file(conn, f, m).inserted == 1


def test_real_data_requires_authorisation(tmp_path):
    f = tmp_path / "r.csv"
    f.write_text("rid,body\n1,hi\n")
    m = mapping(tmp_path, defaults={"source": "x", "source_licence": "x", "is_synthetic": False})
    with pytest.raises(IngestError):
        ingest_file(None, f, m)


def test_pii_redaction():
    t = redact_pii("mail me a@b.com or call 9876543210")
    assert "a@b.com" not in t and "9876543210" not in t
