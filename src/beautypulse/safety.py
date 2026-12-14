"""Deterministic safety backstop: a lexicon scan that runs on every review, independent of the LLM."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import config


@dataclass(frozen=True)
class Hit:
    term: str
    lang: str
    strength: str  # strong | weak
    negated: bool
    escalated: bool = False  # weak term + use/time cue in the same sentence


@lru_cache(maxsize=4)
def load_lexicon(path: str | None = None) -> dict:
    p = Path(path) if path else config.CONFIG_DIR / "safety_lexicon.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


_CLAUSE = re.compile(r"[,.;!?\n]")
_UNCERTAIN = re.compile(r"\b(not sure|not certain|don'?t know|do not know|pata nahi|pata nhi|nahi pata|"
                        r"maloom nahi|no idea)\b")


def _near_words(low: str, start: int, end: int) -> list[str]:
    """Words that can negate a term: 3 before / 2 after, inside the same clause, uncertainty phrases ignored."""
    before = _CLAUSE.split(low[:start])[-1]
    after = _CLAUSE.split(low[end:])[0]
    before, after = _UNCERTAIN.sub(" ", before), _UNCERTAIN.sub(" ", after)
    return re.findall(r"\w+", before)[-3:] + re.findall(r"\w+", after)[:2]


def scan(text: str, lexicon: dict | None = None) -> list[Hit]:
    lex = lexicon or load_lexicon()
    negators = set(lex["negators"])
    low = text.lower()
    cues = [c.lower() for c in lex.get("temporal_cues", [])]
    hits: list[Hit] = []
    for t in lex["terms"]:
        for m in re.finditer(rf"\b{re.escape(t['term'])}\b", low):
            near = _near_words(low, m.start(), m.end())
            negated = any(w in negators for w in near)
            strength, escalated = t["strength"], False
            if strength == "weak" and not negated:
                start = max(low.rfind(c, 0, m.start()) for c in ".!?;\n") + 1
                ends = [i for i in (low.find(c, m.end()) for c in ".!?;\n") if i != -1]
                sentence = low[start: min(ends) if ends else len(low)]
                if any(re.search(rf"\b{re.escape(c)}\b", sentence) for c in cues):
                    strength, escalated = "strong", True
            hits.append(Hit(t["term"], t["lang"], strength, negated, escalated))
    return hits


@dataclass(frozen=True)
class SafetyDecision:
    flag: bool
    source: str  # none | llm | lexicon | both
    needs_review: bool  # weak or negated lexicon hit without an alert
    terms: tuple[str, ...]


def merge(llm_flag: bool, hits: list[Hit]) -> SafetyDecision:
    strong = [h for h in hits if h.strength == "strong" and not h.negated]
    other = [h for h in hits if h not in strong]
    flag = llm_flag or bool(strong)
    source = "both" if (llm_flag and strong) else "llm" if llm_flag else "lexicon" if strong else "none"
    return SafetyDecision(flag, source, bool(other) and not flag, tuple(sorted({h.term for h in hits})))
