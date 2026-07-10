"""Classification backends behind a single interface (ADR-0002).

``get_classifier`` returns the backend selected by settings so the rest of the app
never imports a concrete classifier directly.
"""

from __future__ import annotations

from app.classifiers.base import ClassificationResult, DocumentClassifier
from app.config import Settings, get_settings

__all__ = ["ClassificationResult", "DocumentClassifier", "get_classifier"]


def get_classifier(settings: Settings | None = None) -> DocumentClassifier:
    settings = settings or get_settings()
    backend = settings.classifier_backend.lower()
    if backend == "stub":
        from app.classifiers.stub import StubClassifier

        return StubClassifier()
    if backend == "claude":
        from app.classifiers.claude import ClaudeClassifier

        return ClaudeClassifier(
            api_key=settings.anthropic_api_key,
            model=settings.classifier_model,
        )
    raise ValueError(f"unknown classifier backend: {settings.classifier_backend!r}")
