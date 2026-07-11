"""Validation service: runs the engine, persists the result, sets document status."""

from __future__ import annotations

import uuid

from app.models import Document, DocumentStatus, ExtractionRecord, ValidationResult, Verdict
from app.storage.repository import ValidationRepository
from app.validation.engine import ValidationEngine

_VERDICT_STATUS = {
    Verdict.PASS: DocumentStatus.VALIDATED,
    Verdict.NEEDS_REVIEW: DocumentStatus.PENDING_REVIEW,
    Verdict.FAIL: DocumentStatus.FAILED,
}


class ValidationService:
    def __init__(self, *, repository: ValidationRepository, engine: ValidationEngine) -> None:
        self._repo = repository
        self._engine = engine

    def validate_and_store(
        self, document: Document, extraction: ExtractionRecord
    ) -> ValidationResult:
        outcome = self._engine.validate(doc_type=extraction.doc_type, fields=extraction.fields or {})

        result = ValidationResult(
            id=str(uuid.uuid4()),
            document_id=document.document_id,
            extraction_id=extraction.id,
            ruleset_version=outcome.ruleset_version,
            threshold_set_version=outcome.threshold_set_version,
            overall_verdict=outcome.verdict,
            routing_reason=outcome.routing_reason,
            rule_results=[r.to_dict() for r in outcome.rule_results],
            xref_results=[x.to_dict() for x in outcome.xref_results],
            field_confidences=outcome.field_confidences,
        )
        self._repo.add(result)
        document.status = _VERDICT_STATUS[outcome.verdict]
        return result
