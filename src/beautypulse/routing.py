"""Rule-based routing. Deterministic and table-driven so it is auditable and unit-testable."""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from . import config


@dataclass(frozen=True)
class Decision:
    team: str
    rule_id: str
    priority: str
    cc: tuple[str, ...] = field(default_factory=tuple)


@lru_cache(maxsize=4)
def load_rules(path: str | None = None) -> dict:
    p = Path(path) if path else config.CONFIG_DIR / "routing_rules.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def _matches(when: dict, issue_type: str, severity: int, safety_flag: bool) -> bool:
    if "safety_flag" in when and when["safety_flag"] != safety_flag:
        return False
    if "issue_type" in when and issue_type not in when["issue_type"]:
        return False
    return not ("severity_min" in when and severity < when["severity_min"])


def route(issue_type: str, severity: int, safety_flag: bool, rules: dict | None = None) -> Decision:
    cfg = rules or load_rules()
    for r in cfg["rules"]:
        if _matches(r["when"], issue_type, severity, safety_flag):
            return Decision(r["team"], r["id"], r["priority"], tuple(r.get("cc", [])))
    d = cfg["default"]
    return Decision(d["team"], d["id"], d["priority"], tuple(d.get("cc", [])))
