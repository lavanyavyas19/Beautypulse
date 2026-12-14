"""Configurable ingestion: a YAML mapping adapts any CSV/JSONL export; no code change needed."""
import csv
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .db import now
from .models import ReviewIn

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")


class IngestError(Exception):
    pass


@dataclass
class IngestSummary:
    inserted: int = 0
    duplicates: int = 0
    skipped_empty: int = 0


def redact_pii(text: str) -> str:
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))


def load_mapping(path: str | Path) -> dict:
    m = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    d = m.get("defaults", {})
    if not d.get("is_synthetic", True) and not m.get("authorised_export", False):
        raise IngestError("Real data requires authorised_export: true in the mapping file.")
    return m


def _read(path: Path, fmt: str):
    if fmt == "csv":
        with path.open(newline="", encoding="utf-8-sig") as f:
            yield from csv.DictReader(f)
    elif fmt == "jsonl":
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    yield json.loads(line)
    else:
        raise IngestError(f"Unsupported format: {fmt}")


def _get(row: dict, mapping: dict, field: str):
    col = mapping["columns"].get(field)
    val = row.get(col) if col else None
    return None if val in (None, "") else val


def ingest_file(conn, path: str | Path, mapping_path: str | Path) -> IngestSummary:
    m = load_mapping(mapping_path)
    d = m["defaults"]
    s = IngestSummary()
    for row in _read(Path(path), m["format"]):
        text = (_get(row, m, "text") or "").strip()
        if not text:
            s.skipped_empty += 1
            continue
        if m.get("redact_pii", True):
            text = redact_pii(text)
        h = hashlib.sha256(text.lower().encode()).hexdigest()
        rating = _get(row, m, "rating")
        rev = ReviewIn(
            id=str(_get(row, m, "id") or h[:12]), text=text, source=d["source"],
            source_licence=d["source_licence"], is_synthetic=bool(d["is_synthetic"]),
            product_ref=_get(row, m, "product_ref"), category=_get(row, m, "category"),
            rating=int(float(rating)) if rating else None, created_at=_get(row, m, "created_at"),
        )
        cur = conn.execute(
            "INSERT OR IGNORE INTO reviews(id, source, source_licence, is_synthetic, text, "
            "product_ref, category, rating, created_at, content_hash, ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (rev.id, rev.source, rev.source_licence, int(rev.is_synthetic), rev.text,
             rev.product_ref, rev.category, rev.rating, rev.created_at, h, now()),
        )
        if cur.rowcount:
            s.inserted += 1
        else:
            s.duplicates += 1
    conn.commit()
    return s
