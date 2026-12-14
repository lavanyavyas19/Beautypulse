"""LLM extraction with schema validation, evidence verification and one repair retry."""
import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from pydantic import ValidationError

from . import config
from .llm import LLMError
from .models import Extraction
from .taxonomy import ASPECT_HELP, ISSUE_TYPES


@lru_cache(maxsize=1)
def build_prompt() -> tuple[str, str]:
    """Returns (system_prompt, prompt_version). Version = hash of template + examples."""
    tpl = (config.PROMPT_DIR / "extract_v1.md").read_text(encoding="utf-8")
    ex_raw = (config.PROMPT_DIR / "extract_v1_examples.json").read_text(encoding="utf-8")
    examples = "\n\n".join(
        f"Review: {e['review']}\nOutput: {json.dumps(e['output'], ensure_ascii=False)}"
        for e in json.loads(ex_raw)
    )
    aspects = "\n".join(f"- {k}: {v}" for k, v in ASPECT_HELP.items())
    system = (tpl.replace("{{ASPECTS}}", aspects).replace("{{ISSUES}}", ", ".join(ISSUE_TYPES))
              .replace("{{EXAMPLES}}", examples))
    return system, hashlib.sha1((tpl + ex_raw).encode()).hexdigest()[:8]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip(" .,!?\"'")


def evidence_verified(quote: str, text: str) -> bool:
    return bool(quote) and _norm(quote) in _norm(text)


@dataclass
class ExtractResult:
    status: str  # ok | invalid | failed
    extraction: Extraction | None = None
    attempts: int = 0
    latency_ms: int = 0
    error: str | None = None
    raw: str | None = None
    backend: str = ""
    model: str = ""
    aspects: list[tuple[str, str, str, bool]] = field(default_factory=list)

    @property
    def evidence_total(self) -> int:
        return len(self.aspects)

    @property
    def evidence_verified_count(self) -> int:
        return sum(1 for a in self.aspects if a[3])


def extract_one(llm, text: str, max_retries: int = 1) -> ExtractResult:
    system, _ = build_prompt()
    schema = Extraction.model_json_schema()
    user = f"Review: {text}\nOutput:"
    res = ExtractResult(status="failed")
    for attempt in range(max_retries + 1):
        res.attempts = attempt + 1
        try:
            out = llm.complete(system, user, schema)
        except LLMError as e:
            res.status, res.error = "failed", str(e)
            continue
        res.latency_ms += out.latency_ms
        res.backend, res.model, res.raw = out.backend, out.model, out.text
        try:
            ex = Extraction.model_validate_json(out.text)
        except (ValidationError, ValueError) as e:
            res.status, res.error = "invalid", str(e)[:300]
            user = (f"Review: {text}\nYour previous output was invalid ({res.error}). "
                    "Return only valid JSON matching the schema.\nOutput:")
            continue
        res.status, res.error, res.extraction = "ok", None, ex
        res.aspects = [(a.aspect, a.sentiment, a.evidence, evidence_verified(a.evidence, text))
                       for a in ex.aspects]
        return res
    return res
