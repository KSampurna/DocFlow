"""Loaders for versioned rulesets and threshold sets (ADR-0011).

Rulesets are per-doc-type YAML files under ``app/rules/definitions/<doc_type>/``. The
threshold set is a single YAML under ``app/rules/thresholds/``. Both carry a version
string that is stamped onto every validation result, so a past routing decision is
reconstructable even after the rules or thresholds change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

_RULES_ROOT = Path(__file__).resolve().parent / "definitions"
_THRESHOLDS_ROOT = Path(__file__).resolve().parent / "thresholds"
_VERSION_RE = re.compile(r"^v(\d+)\.rules\.yaml$")


@dataclass(frozen=True)
class Ruleset:
    doc_type: str
    version: str
    rules: list[dict]


@dataclass(frozen=True)
class ThresholdSet:
    version: str
    default_min_field_confidence: float
    per_doc_type: dict[str, dict]

    def min_field_confidence(self, doc_type: str, field: str | None = None) -> float:
        cfg = self.per_doc_type.get(doc_type, {})
        if field is not None:
            overrides = cfg.get("fields", {})
            if field in overrides:
                return float(overrides[field])
        return float(cfg.get("min_field_confidence", self.default_min_field_confidence))


class RulesetNotFoundError(Exception):
    pass


def _latest_ruleset_file(doc_type: str) -> Path:
    type_dir = _RULES_ROOT / doc_type
    if not type_dir.is_dir():
        raise RulesetNotFoundError(f"no ruleset directory for doc type {doc_type!r}")
    best: tuple[int, Path] | None = None
    for path in type_dir.iterdir():
        m = _VERSION_RE.match(path.name)
        if m:
            n = int(m.group(1))
            if best is None or n > best[0]:
                best = (n, path)
    if best is None:
        raise RulesetNotFoundError(f"no ruleset versions for doc type {doc_type!r}")
    return best[1]


@lru_cache(maxsize=None)
def get_ruleset(doc_type: str) -> Ruleset:
    path = _latest_ruleset_file(doc_type)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Ruleset(
        doc_type=doc_type,
        version=data.get("version", f"{doc_type}.rules.v1"),
        rules=list(data.get("rules", [])),
    )


@lru_cache(maxsize=None)
def get_threshold_set() -> ThresholdSet:
    # Latest v<N>.thresholds.yaml.
    best: tuple[int, Path] | None = None
    for path in _THRESHOLDS_ROOT.iterdir():
        m = re.match(r"^v(\d+)\.thresholds\.yaml$", path.name)
        if m:
            n = int(m.group(1))
            if best is None or n > best[0]:
                best = (n, path)
    if best is None:
        raise RulesetNotFoundError("no threshold set found")
    data = yaml.safe_load(best[1].read_text(encoding="utf-8"))
    return ThresholdSet(
        version=data.get("version", "thresholds.v1"),
        default_min_field_confidence=float(data.get("default_min_field_confidence", 0.75)),
        per_doc_type=dict(data.get("doc_types", {})),
    )
