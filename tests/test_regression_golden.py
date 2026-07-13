"""Regression gate — re-runs the golden dataset and blocks a drop below threshold.

This operationalizes the spec's regression-testing requirement: every change re-runs the
evaluation, and a classification-accuracy or extraction-F1 regression fails CI. Thresholds
are set for the deterministic stub baseline; with a real model backend they'd be tuned to
the NFR target (field-level F1 >= 0.90) with headroom.
"""

from __future__ import annotations

from tests.golden.runner import run_golden_eval

MIN_CLASSIFICATION_ACCURACY = 0.90
MIN_EXTRACTION_F1 = 0.90


def test_classification_does_not_regress():
    report = run_golden_eval()
    acc = report["classification"]["accuracy"]
    assert acc >= MIN_CLASSIFICATION_ACCURACY, f"classification accuracy {acc} below gate {MIN_CLASSIFICATION_ACCURACY}"


def test_extraction_f1_does_not_regress():
    report = run_golden_eval()
    overall_f1 = report["extraction"]["overall"]["f1"]
    assert overall_f1 >= MIN_EXTRACTION_F1, f"extraction F1 {overall_f1} below gate {MIN_EXTRACTION_F1}"


def test_per_doc_type_f1_meets_nfr_target():
    # NFR design target: field-level F1 >= 0.90 per doc type.
    report = run_golden_eval()
    for doc_type, metrics in report["extraction"]["by_doc_type"].items():
        f1 = metrics["overall"]["f1"]
        assert f1 >= MIN_EXTRACTION_F1, f"{doc_type} F1 {f1} below NFR target {MIN_EXTRACTION_F1}"
