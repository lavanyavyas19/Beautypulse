"""SQL aggregations behind the dashboard and the weekly brief. Read-only."""
import json
from collections import Counter

_NEG = "f.issue_type NOT IN ('none') AND f.severity >= 1"
_BASE = "FROM findings f JOIN reviews r ON r.id = f.review_id"


def _rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def overview(conn) -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "reviews": one("SELECT COUNT(*) FROM reviews"),
        "processed": one("SELECT COUNT(*) FROM extractions"),
        "analysed_ok": one("SELECT COUNT(*) FROM extractions WHERE status='ok'"),
        "queue_open": one("SELECT COUNT(*) FROM review_queue WHERE status='open'"),
        "safety_alerts": one("SELECT COUNT(*) FROM findings WHERE safety_flag=1"),
        "synthetic_share": conn.execute("SELECT AVG(is_synthetic) FROM reviews").fetchone()[0],
    }


def issue_counts(conn) -> list[dict]:
    return _rows(conn, f"SELECT f.issue_type, COUNT(*) n {_BASE} WHERE {_NEG} "
                       "GROUP BY f.issue_type ORDER BY n DESC")


def weekly_issue_trend(conn) -> list[dict]:
    return _rows(conn, "SELECT strftime('%Y-W%W', r.created_at) week, f.issue_type, COUNT(*) n "
                       f"{_BASE} WHERE {_NEG} AND r.created_at IS NOT NULL GROUP BY 1, 2 ORDER BY 1")


def aspect_sentiment(conn, product: str | None = None) -> list[dict]:
    where, args = ("WHERE r.product_ref=?", (product,)) if product else ("", ())
    return _rows(conn, "SELECT a.aspect, a.sentiment, COUNT(*) n FROM aspects a "
                       f"JOIN reviews r ON r.id=a.review_id {where} GROUP BY 1, 2", args)


def _phrases(conn, col: str, top: int) -> list[dict]:
    c: Counter = Counter()
    ex: dict[str, list[str]] = {}
    for r in conn.execute(f"SELECT review_id, {col} FROM findings"):
        for p in json.loads(r[1] or "[]"):
            k = p.strip().lower()
            if k:
                c[k] += 1
                ex.setdefault(k, []).append(r[0])
    return [{"phrase": k, "n": n, "review_ids": ex[k][:3]} for k, n in c.most_common(top)]


def positive_attributes(conn, top: int = 10) -> list[dict]:
    return _phrases(conn, "positive_attributes", top)


def unmet_needs(conn, top: int = 10) -> list[dict]:
    return _phrases(conn, "unmet_needs", top)


def recurring_dissatisfaction(conn, min_count: int = 3, min_weeks: int = 2) -> list[dict]:
    """Same product + same issue repeating across at least `min_weeks` distinct weeks."""
    rows = _rows(conn, "SELECT r.product_ref product, f.issue_type, COUNT(*) n, "
                       "COUNT(DISTINCT strftime('%Y-W%W', r.created_at)) weeks, "
                       f"GROUP_CONCAT(r.id) ids {_BASE} WHERE {_NEG} AND r.product_ref IS NOT NULL "
                       "GROUP BY 1, 2 HAVING n >= ? AND weeks >= ? ORDER BY n DESC", (min_count, min_weeks))
    for r in rows:
        r["review_ids"] = r.pop("ids").split(",")[:3]
    return rows


def emerging_issues(conn, min_latest: int = 3) -> list[dict]:
    """Latest week vs the week before, per product and issue; flags counts that are at least min_latest and higher than the prior week."""
    weeks = [r[0] for r in conn.execute(
        "SELECT DISTINCT strftime('%Y-W%W', created_at) w FROM reviews WHERE created_at IS NOT NULL ORDER BY w")]
    if len(weeks) < 2:
        return []
    last, prev = weeks[-1], weeks[-2]
    rows = _rows(conn, "SELECT r.product_ref product, f.issue_type, "
                       "SUM(strftime('%Y-W%W', r.created_at)=?) latest, "
                       "SUM(strftime('%Y-W%W', r.created_at)=?) prior, "
                       "GROUP_CONCAT(CASE WHEN strftime('%Y-W%W', r.created_at)=? THEN r.id END) ids "
                       f"{_BASE} WHERE {_NEG} AND r.product_ref IS NOT NULL GROUP BY 1, 2", (last, prev, last))
    out = []
    for r in rows:
        if r["latest"] >= min_latest and r["latest"] > r["prior"]:
            out.append({**r, "week": last, "review_ids": (r["ids"] or "").split(",")[:3]})
    return sorted(out, key=lambda x: -x["latest"])


def safety_cases(conn) -> list[dict]:
    return _rows(conn, f"SELECT r.id, r.product_ref, r.created_at, f.safety_source, f.safety_reason {_BASE} "
                       "WHERE f.safety_flag=1 ORDER BY r.created_at DESC")
