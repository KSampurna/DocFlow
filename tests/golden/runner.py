"""Evaluation runner over the golden dataset.

Produces the model-evaluation metrics the Phase 3 report needs:
  - classification: confusion matrix + accuracy
  - extraction: per-doc-type and overall precision/recall/F1 (via the M5 harness)
  - calibration: is "high confidence" actually more accurate? (accuracy per confidence bucket)

Backend-agnostic: runs whatever classifier/extractor is configured (stub by default).
The same runner against the Claude backend produces real model numbers.
"""

from __future__ import annotations

from collections import defaultdict

from app.classifiers import get_classifier
from app.config import get_settings
from app.extraction import get_extractor
from app.extraction.schemas import get_schema
from app.feedback.evaluation import EvaluationHarness, LabeledExample
from app.feedback.evaluation import _norm as norm_value
from tests.golden.dataset import GOLDEN_DOCS


def _classify_label(classifier, doc, min_conf: float) -> str:
    result = classifier.classify(content=doc.content, filename=None, content_type="text/plain")
    if result.doc_type is None or result.confidence < min_conf:
        return "unclassified"
    return result.doc_type


def run_golden_eval() -> dict:
    settings = get_settings()
    classifier = get_classifier(settings)
    extractor = get_extractor(settings)
    harness = EvaluationHarness()
    min_conf = settings.classification_min_confidence

    # -- classification: confusion matrix + accuracy --------------------------------
    labels = ["invoice", "purchase_order", "shipping_manifest", "unclassified"]
    confusion: dict[str, dict[str, int]] = {a: {p: 0 for p in labels} for a in labels}
    correct = 0
    for doc in GOLDEN_DOCS:
        actual = doc.expected_type or "unclassified"
        predicted = _classify_label(classifier, doc, min_conf)
        confusion[actual][predicted] += 1
        if actual == predicted:
            correct += 1
    classification = {
        "accuracy": round(correct / len(GOLDEN_DOCS), 4),
        "n": len(GOLDEN_DOCS),
        "confusion_matrix": confusion,
    }

    # -- extraction: per-doc-type + overall F1 --------------------------------------
    by_type: dict[str, list[LabeledExample]] = defaultdict(list)
    for doc in GOLDEN_DOCS:
        if doc.expected_type is not None:
            by_type[doc.expected_type].append(
                LabeledExample(doc_type=doc.expected_type, content=doc.content, ground_truth=doc.fields, content_type="text/plain")
            )

    extraction_by_type: dict[str, dict] = {}
    all_examples: list[LabeledExample] = []
    for doc_type, examples in by_type.items():
        extraction_by_type[doc_type] = harness.evaluate(extractor, examples).to_dict()
        all_examples.extend(examples)
    extraction_overall = harness.evaluate(extractor, all_examples).to_dict()["overall"]

    # -- calibration: accuracy per confidence bucket --------------------------------
    buckets = [(0.0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01)]
    bucket_stats = {f"{lo:.2f}-{hi:.2f}": {"n": 0, "correct": 0} for lo, hi in buckets}
    for doc in GOLDEN_DOCS:
        if doc.expected_type is None:
            continue
        result = extractor.extract(
            content=doc.content, filename=None, content_type="text/plain", schema=get_schema(doc.expected_type)
        )
        for field_name, gt in doc.fields.items():
            predicted = result.fields.get(field_name)
            if predicted is None:
                continue
            conf = predicted.confidence
            for lo, hi in buckets:
                if lo <= conf < hi:
                    key = f"{lo:.2f}-{hi:.2f}"
                    bucket_stats[key]["n"] += 1
                    if norm_value(predicted.value) == norm_value(gt):
                        bucket_stats[key]["correct"] += 1
                    break
    calibration = {
        key: {
            "n": v["n"],
            "accuracy": round(v["correct"] / v["n"], 4) if v["n"] else None,
        }
        for key, v in bucket_stats.items()
    }

    return {
        "backend": {"classifier": settings.classifier_backend, "extractor": settings.extractor_backend},
        "classification": classification,
        "extraction": {"by_doc_type": extraction_by_type, "overall": extraction_overall},
        "calibration": calibration,
    }
