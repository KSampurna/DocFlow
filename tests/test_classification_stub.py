"""Unit tests for the deterministic stub classifier."""

from __future__ import annotations

import pytest

from app.classifiers.stub import StubClassifier
from app.doctypes import doc_type_names


@pytest.mark.parametrize("doc_type", doc_type_names())
def test_classifies_each_supported_type(sample_docs, doc_type):
    result = StubClassifier().classify(
        content=sample_docs[doc_type], filename=None, content_type="text/plain"
    )
    assert result.doc_type == doc_type
    assert 0.0 < result.confidence <= 1.0
    assert set(result.scores) == set(doc_type_names())


def test_unknown_document_has_no_signal(sample_docs):
    result = StubClassifier().classify(
        content=sample_docs["unknown"], filename=None, content_type="text/plain"
    )
    assert result.doc_type is None
    assert result.confidence == 0.0


def test_filename_contributes_signal():
    # Empty body, but the filename carries the type signal.
    result = StubClassifier().classify(
        content=b"", filename="acme-invoice-2026.pdf", content_type="application/pdf"
    )
    assert result.doc_type == "invoice"
