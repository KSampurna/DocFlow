"""The classifier interface every backend implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ClassificationResult:
    """Outcome of classifying one document.

    ``doc_type`` is ``None`` when the document could not be confidently matched to a
    supported type; callers treat that as "route to the unclassified queue" rather
    than guessing (see high-level-architecture.md, unknown/low-confidence handling).
    ``scores`` carries the per-type confidences for observability and calibration.
    """

    doc_type: str | None
    confidence: float
    scores: dict[str, float] = field(default_factory=dict)


@runtime_checkable
class DocumentClassifier(Protocol):
    def classify(self, *, content: bytes, filename: str | None, content_type: str | None) -> ClassificationResult:
        """Classify a document from its raw bytes (and optional filename/content type)."""
        ...
