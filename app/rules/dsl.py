"""Business-rule DSL and evaluation engine.

Rules are declarative (authored in YAML, see app/rules/definitions/) so business logic
lives in config, not code — a new rule is a YAML entry, and rulesets are versioned and
would be shadow-tested before activation (ADR-0011). The engine here evaluates one
ruleset against a document's extracted fields and returns a per-rule pass/fail.

Supported rule types:
    required        field must be present (extracted)
    regex           field value matches a pattern
    sum_check       sum(fields) == target within tolerance
    date_not_future field parses as a date and is not after today
    non_negative    numeric field is >= 0
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    passed: bool
    severity: str  # "error" | "warning"
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {"rule_id": self.rule_id, "passed": self.passed, "severity": self.severity, "message": self.message}


def _value(fields: dict[str, dict], name: str) -> Any:
    item = fields.get(name)
    if not isinstance(item, dict):
        return None
    return item.get("value")


def _as_number(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _eval_required(rule: dict, fields: dict) -> bool:
    return _value(fields, rule["field"]) not in (None, "")


def _eval_regex(rule: dict, fields: dict) -> bool:
    v = _value(fields, rule["field"])
    if v in (None, ""):
        return False
    return re.search(rule["pattern"], str(v)) is not None


def _eval_sum_check(rule: dict, fields: dict) -> bool:
    parts = [_as_number(_value(fields, f)) for f in rule["fields"]]
    target = _as_number(_value(fields, rule["equals"]))
    if target is None or any(p is None for p in parts):
        return False
    tolerance = float(rule.get("tolerance", 0.0))
    return abs(sum(parts) - target) <= tolerance


def _eval_date_not_future(rule: dict, fields: dict) -> bool:
    v = _value(fields, rule["field"])
    if v in (None, ""):
        return False
    try:
        d = date.fromisoformat(str(v)[:10])
    except ValueError:
        return False
    return d <= date.today()


def _eval_non_negative(rule: dict, fields: dict) -> bool:
    n = _as_number(_value(fields, rule["field"]))
    return n is not None and n >= 0


_EVALUATORS = {
    "required": _eval_required,
    "regex": _eval_regex,
    "sum_check": _eval_sum_check,
    "date_not_future": _eval_date_not_future,
    "non_negative": _eval_non_negative,
}


class RuleEngine:
    def evaluate(self, ruleset: "Ruleset", fields: dict[str, dict]) -> list[RuleResult]:
        results: list[RuleResult] = []
        for rule in ruleset.rules:
            evaluator = _EVALUATORS.get(rule["type"])
            if evaluator is None:
                raise ValueError(f"unknown rule type: {rule['type']!r}")
            passed = evaluator(rule, fields)
            results.append(
                RuleResult(
                    rule_id=rule["id"],
                    passed=passed,
                    severity=rule.get("severity", "error"),
                    message=rule.get("message", rule["id"]),
                )
            )
        return results


# Imported here to avoid a circular import at module import time.
from app.rules.loader import Ruleset  # noqa: E402
