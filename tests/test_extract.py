import json

from beautypulse.extract import build_prompt, evidence_verified, extract_one
from beautypulse.llm import FakeLLM, LLMError
from beautypulse.models import Extraction
from tests.conftest import good


def test_prompt_examples_are_valid_and_evidence_is_exact():
    from beautypulse import config
    ex = json.loads((config.PROMPT_DIR / "extract_v1_examples.json").read_text(encoding="utf-8"))
    for e in ex:
        out = Extraction.model_validate(e["output"])
        for a in out.aspects:
            assert evidence_verified(a.evidence, e["review"]), a.evidence
    system, version = build_prompt()
    assert "{{" not in system and len(version) == 8


def test_valid_first_pass():
    r = extract_one(FakeLLM([good()]), "nice")
    assert r.status == "ok" and r.attempts == 1


def test_repair_retry_succeeds():
    llm = FakeLLM(["not json", good()])
    r = extract_one(llm, "nice")
    assert r.status == "ok" and r.attempts == 2 and llm.calls == 2


def test_always_invalid_ends_invalid():
    r = extract_one(FakeLLM(["{bad"]), "x")
    assert r.status == "invalid" and r.extraction is None


def test_schema_violation_is_invalid():
    r = extract_one(FakeLLM([good(severity=9)]), "x")
    assert r.status == "invalid"


def test_backend_down_is_failed():
    r = extract_one(FakeLLM([LLMError("down")]), "x")
    assert r.status == "failed" and r.attempts == 2


def test_evidence_check():
    out = good(aspects=[{"aspect": "texture", "sentiment": "positive", "evidence": "Very  Smooth."},
                        {"aspect": "fragrance", "sentiment": "negative", "evidence": "made up"}])
    r = extract_one(FakeLLM([out]), "very smooth cream")
    assert [a[3] for a in r.aspects] == [True, False]
