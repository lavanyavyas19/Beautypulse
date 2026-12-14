"""Weekly intelligence brief. Facts come from SQL; the LLM only phrases them. Every cited review ID is checked."""
import json

from pydantic import BaseModel, ValidationError

from . import analytics, db
from .llm import LLMError


class Bullet(BaseModel):
    text: str
    review_ids: list[str]


class Brief(BaseModel):
    headline: str
    bullets: list[Bullet]


def facts(conn) -> dict:
    return {
        "overview": analytics.overview(conn),
        "top_issues": analytics.issue_counts(conn)[:5],
        "emerging": analytics.emerging_issues(conn),
        "recurring": analytics.recurring_dissatisfaction(conn),
        "positives": analytics.positive_attributes(conn, 5),
        "unmet_needs": analytics.unmet_needs(conn, 5),
        "safety_cases": [{"id": s["id"], "product": s["product_ref"]} for s in analytics.safety_cases(conn)[:5]],
    }


def template_brief(f: dict) -> Brief:
    b: list[Bullet] = []
    for s in f["safety_cases"][:3]:
        b.append(Bullet(text=f"Safety signal on {s['product']}: review needs human check.", review_ids=[s["id"]]))
    for e in f["emerging"][:3]:
        b.append(Bullet(text=f"{e['product']}: {e['issue_type']} rising ({e['latest']} this week vs {e['prior']} before).",
                        review_ids=e["review_ids"]))
    for r in f["recurring"][:3]:
        b.append(Bullet(text=f"{r['product']}: {r['issue_type']} repeated across {r['weeks']} weeks ({r['n']} reviews).",
                        review_ids=r["review_ids"]))
    for p in f["positives"][:2]:
        b.append(Bullet(text=f"Customers like: {p['phrase']} ({p['n']} mentions).", review_ids=p["review_ids"]))
    for u in f["unmet_needs"][:2]:
        b.append(Bullet(text=f"Unmet need: {u['phrase']} ({u['n']} mentions).", review_ids=u["review_ids"]))
    return Brief(headline=f"{f['overview']['analysed_ok']} reviews analysed; {len(f['safety_cases'])} safety signals.",
                 bullets=b)


def citation_check(conn, brief: Brief) -> tuple[bool, list[str]]:
    cited = {i for b in brief.bullets for i in b.review_ids}
    known = {r[0] for r in conn.execute("SELECT id FROM reviews")}
    missing = sorted(cited - known)
    uncited = [b.text for b in brief.bullets if not b.review_ids]
    return (not missing and not uncited), missing + uncited


_SYS = ("You write a short weekly customer-intelligence brief for a beauty brand. Use ONLY the facts in the JSON. "
        "Return JSON {headline, bullets:[{text, review_ids}]}. Every bullet must cite review_ids copied from the "
        "facts. Do not add numbers, products or causes that are not in the facts.")


def build_brief(conn, llm=None) -> dict:
    f = facts(conn)
    brief, source = None, "template"
    if llm is not None:
        try:
            res = llm.complete(_SYS, json.dumps(f, ensure_ascii=False), Brief.model_json_schema())
            cand = Brief.model_validate_json(res.text)
            ok, _ = citation_check(conn, cand)
            if ok:
                brief, source = cand, "llm"
        except (LLMError, ValidationError, ValueError):
            pass
    if brief is None:
        brief = template_brief(f)
    ok, problems = citation_check(conn, brief)
    conn.execute("INSERT INTO briefs(created_at, source, citations_ok, body) VALUES (?,?,?,?)",
                 (db.now(), source, int(ok), brief.model_dump_json()))
    conn.commit()
    return {"source": source, "citations_ok": ok, "problems": problems, **brief.model_dump()}
