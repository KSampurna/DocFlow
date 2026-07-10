"""Extraction backends behind one interface (ADR-0002), mirroring app/classifiers.

``get_extractor`` returns the backend selected by settings so callers never import a
concrete extractor.
"""

from __future__ import annotations

from app.config import Settings, get_settings
from app.extraction.base import ExtractedField, ExtractionResult, Extractor

__all__ = ["ExtractedField", "ExtractionResult", "Extractor", "get_extractor"]


def get_extractor(settings: Settings | None = None) -> Extractor:
    settings = settings or get_settings()
    backend = settings.extractor_backend.lower()
    if backend == "stub":
        from app.extraction.stub import StubExtractor

        return StubExtractor()
    if backend == "claude":
        from app.extraction.claude import ClaudeExtractor

        return ClaudeExtractor(api_key=settings.anthropic_api_key, model=settings.extractor_model)
    raise ValueError(f"unknown extractor backend: {settings.extractor_backend!r}")
