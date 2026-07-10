"""The extractor interface and its result types (data-model.md §2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from app.extraction.schemas import DocSchema


@dataclass(frozen=True)
class Provenance:
    """Where an extracted value came from. ``bbox`` is null for text-only extraction;
    real layout-model provenance (page region) arrives with a fine-tuned model."""

    page: int = 1
    bbox: tuple[float, float, float, float] | None = None
    source: str = "model"  # "model" | "reviewer" (set to reviewer on HITL correction)

    def to_dict(self) -> dict[str, Any]:
        return {"page": self.page, "bbox": list(self.bbox) if self.bbox else None, "source": self.source}


@dataclass(frozen=True)
class ExtractedField:
    value: Any
    confidence: float
    provenance: Provenance = field(default_factory=Provenance)

    def to_dict(self) -> dict[str, Any]:
        return {"value": self.value, "confidence": self.confidence, "provenance": self.provenance.to_dict()}


@dataclass(frozen=True)
class ExtractionResult:
    """Fields extracted from one document. ``model_id`` and ``prompt_version`` identify
    the extractor for provenance and idempotency (ADR-0009)."""

    fields: dict[str, ExtractedField]
    model_id: str
    prompt_version: str

    def fields_to_dict(self) -> dict[str, dict]:
        return {name: f.to_dict() for name, f in self.fields.items()}


@runtime_checkable
class Extractor(Protocol):
    #: Stable identifier of the backing model/ruleset — part of the idempotency key.
    model_id: str
    prompt_version: str

    def extract(
        self, *, content: bytes, filename: str | None, content_type: str | None, schema: DocSchema
    ) -> ExtractionResult:
        """Extract the schema's fields from a document, each with confidence + provenance."""
        ...
