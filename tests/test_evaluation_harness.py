"""Unit tests for the extraction evaluation harness (precision / recall / F1)."""

from __future__ import annotations

from app.extraction.base import ExtractedField, ExtractionResult
from app.extraction.stub import StubExtractor
from app.feedback.evaluation import EvaluationHarness, LabeledExample


INVOICE = (
    b"INVOICE\nVendor: Acme Supply Co\nInvoice Number: INV-1\nInvoice Date: 2026-01-01\n"
    b"Subtotal: 100.00\nTax: 10.00\nTotal Due: 110.00\nCurrency: USD\n"
)


class _PerfectExtractor:
    """Returns exactly the ground truth (for a known example)."""

    model_id = "perfect"
    prompt_version = "v1"

    def __init__(self, truth: dict) -> None:
        self._truth = truth

    def extract(self, *, content, filename, content_type, schema):
        fields = {k: ExtractedField(value=v, confidence=1.0) for k, v in self._truth.items()}
        return ExtractionResult(fields=fields, model_id=self.model_id, prompt_version=self.prompt_version)


class _EmptyExtractor:
    model_id = "empty"
    prompt_version = "v1"

    def extract(self, *, content, filename, content_type, schema):
        return ExtractionResult(fields={}, model_id=self.model_id, prompt_version=self.prompt_version)


def test_perfect_extractor_scores_1():
    truth = {"invoice_number": "INV-1", "total_amount": 110.0}
    ex = LabeledExample(doc_type="invoice", content=b"x", ground_truth=truth)
    report = EvaluationHarness().evaluate(_PerfectExtractor(truth), [ex])
    assert report.overall["f1"] == 1.0
    assert report.per_field["invoice_number"]["precision"] == 1.0


def test_empty_extractor_scores_0_recall():
    ex = LabeledExample(doc_type="invoice", content=b"x", ground_truth={"invoice_number": "INV-1"})
    report = EvaluationHarness().evaluate(_EmptyExtractor(), [ex])
    assert report.overall["recall"] == 0.0
    assert report.overall["f1"] == 0.0


def test_wrong_value_counts_fp_and_fn():
    truth = {"total_amount": 110.0}
    ex = LabeledExample(doc_type="invoice", content=b"x", ground_truth=truth)
    report = EvaluationHarness().evaluate(_PerfectExtractor({"total_amount": 999.0}), [ex])
    assert report.overall["precision"] == 0.0
    assert report.overall["recall"] == 0.0


def test_numeric_string_normalization():
    # ground truth float vs extractor "110.00" string should match after normalization.
    truth = {"total_amount": 110.0}
    ex = LabeledExample(doc_type="invoice", content=b"x", ground_truth=truth)
    report = EvaluationHarness().evaluate(_PerfectExtractor({"total_amount": "110.00"}), [ex])
    assert report.overall["f1"] == 1.0


def test_stub_extractor_on_real_content_scores_high():
    truth = {
        "invoice_number": "INV-1",
        "vendor_name": "Acme Supply Co",
        "total_amount": 110.0,
        "currency": "USD",
    }
    ex = LabeledExample(doc_type="invoice", content=INVOICE, ground_truth=truth, content_type="text/plain")
    report = EvaluationHarness().evaluate(StubExtractor(), [ex])
    # The stub extracts these fields correctly from the text fixture.
    assert report.overall["f1"] == 1.0
