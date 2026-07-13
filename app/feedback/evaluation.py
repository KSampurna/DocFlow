"""Extraction evaluation harness — per-field precision / recall / F1.

Given an extractor and a set of labeled examples (raw content + verified ground-truth
fields), run the extractor and score it field by field. This is the harness the
retraining flow uses for shadow evaluation, and the same one the Phase 3 model-eval
report will use.

Field-level scoring per (example, ground-truth field):
    predicted == ground truth        -> true positive
    predicted present but different  -> false positive + false negative
    predicted absent                 -> false negative
Metrics are reported per field name and micro-averaged overall.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.extraction.base import Extractor
from app.extraction.schemas import get_schema


@dataclass
class LabeledExample:
    doc_type: str
    content: bytes
    ground_truth: dict[str, object]  # field_name -> verified value
    filename: str | None = None
    content_type: str | None = "text/plain"


@dataclass
class _Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def prf(self) -> dict[str, float]:
        precision = self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0
        recall = self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


@dataclass
class EvaluationReport:
    n_examples: int
    per_field: dict[str, dict[str, float]] = field(default_factory=dict)
    overall: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"n_examples": self.n_examples, "per_field": self.per_field, "overall": self.overall}


def _norm(value: object) -> str:
    # Compare by normalized string so 4521.0 == "4521.00" doesn't spuriously differ.
    # Numeric strings are coerced to a number first so "110.00" == 110.0.
    if isinstance(value, (int, float)):
        return f"{float(value):.4f}".rstrip("0").rstrip(".")
    text = str(value).strip()
    try:
        return f"{float(text):.4f}".rstrip("0").rstrip(".")
    except ValueError:
        return text.lower()


class EvaluationHarness:
    def evaluate(self, extractor: Extractor, examples: list[LabeledExample]) -> EvaluationReport:
        per_field: dict[str, _Counts] = {}
        overall = _Counts()

        for ex in examples:
            result = extractor.extract(
                content=ex.content,
                filename=ex.filename,
                content_type=ex.content_type,
                schema=get_schema(ex.doc_type),
            )
            predicted = {name: f.value for name, f in result.fields.items()}

            for field_name, gt_value in ex.ground_truth.items():
                counts = per_field.setdefault(field_name, _Counts())
                pred = predicted.get(field_name)
                if pred is None:
                    counts.fn += 1
                    overall.fn += 1
                elif _norm(pred) == _norm(gt_value):
                    counts.tp += 1
                    overall.tp += 1
                else:
                    counts.fp += 1
                    counts.fn += 1
                    overall.fp += 1
                    overall.fn += 1

        return EvaluationReport(
            n_examples=len(examples),
            per_field={name: c.prf() for name, c in per_field.items()},
            overall=overall.prf(),
        )
