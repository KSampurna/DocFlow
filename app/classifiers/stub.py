"""Deterministic keyword classifier.

No external calls — used in tests and for local development without an API key. It
scores a document against each supported type's keyword signals and normalizes the
result into a pseudo-confidence. It is intentionally simple; the Claude backend
(ADR-0002) replaces it for real accuracy, behind the same interface.
"""

from __future__ import annotations

from app.classifiers.base import ClassificationResult
from app.doctypes import SUPPORTED_DOC_TYPES


def _extract_text(content: bytes) -> str:
    # Best-effort text view of the bytes. For genuine PDFs/images this yields little;
    # the stub is meant for text-ish fixtures and dev use, not production accuracy.
    return content.decode("utf-8", errors="ignore").lower()


class StubClassifier:
    def classify(
        self, *, content: bytes, filename: str | None, content_type: str | None
    ) -> ClassificationResult:
        text = _extract_text(content)
        if filename:
            text = f"{filename.lower()}\n{text}"

        raw_scores: dict[str, int] = {}
        for name, spec in SUPPORTED_DOC_TYPES.items():
            raw_scores[name] = sum(1 for kw in spec.keywords if kw in text)

        total = sum(raw_scores.values())
        if total == 0:
            # No signal at all — everything zero, unclassified.
            return ClassificationResult(doc_type=None, confidence=0.0, scores={k: 0.0 for k in raw_scores})

        scores = {name: hits / total for name, hits in raw_scores.items()}
        best_type = max(scores, key=scores.__getitem__)
        best_conf = scores[best_type]

        return ClassificationResult(doc_type=best_type, confidence=best_conf, scores=scores)
