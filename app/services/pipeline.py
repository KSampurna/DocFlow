"""Processing pipeline — the orchestration seam.

Composes ingestion (validate → dedup → store → classify), extraction, validation, and
HITL task creation into one document-processing flow. In the target architecture this
sequence is a Temporal workflow (ADR-0005); in the monolith it runs inline here, which
keeps the ordering in one readable place rather than scattered across services.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.audit import AuditLogger
from app.hitl.service import HitlService
from app.integration.service import IntegrationService
from app.models import (
    Document,
    DocumentStatus,
    ExtractionRecord,
    HitlTask,
    IntegrationRecord,
    ValidationResult,
    Verdict,
)
from app.services.extraction_service import ExtractionService
from app.services.ingestion import IngestionService
from app.services.validation_service import ValidationService
from app.storage.repository import (
    ExtractionRepository,
    HitlRepository,
    IntegrationRepository,
    ValidationRepository,
)


@dataclass
class PipelineResult:
    document: Document
    duplicate: bool
    extraction: ExtractionRecord | None
    validation: ValidationResult | None
    task: HitlTask | None
    integration: IntegrationRecord | None = None


class ProcessingPipeline:
    def __init__(
        self,
        *,
        ingestion: IngestionService,
        extraction: ExtractionService,
        validation: ValidationService,
        hitl: HitlService,
        integration: IntegrationService,
        audit: AuditLogger,
        extraction_repo: ExtractionRepository,
        validation_repo: ValidationRepository,
        hitl_repo: HitlRepository,
        integration_repo: IntegrationRepository,
    ) -> None:
        self._ingestion = ingestion
        self._extraction = extraction
        self._validation = validation
        self._hitl = hitl
        self._integration = integration
        self._audit = audit
        self._extraction_repo = extraction_repo
        self._validation_repo = validation_repo
        self._hitl_repo = hitl_repo
        self._integration_repo = integration_repo

    def process_upload(
        self,
        *,
        content: bytes,
        filename: str | None,
        content_type: str | None,
        tenant_id: str | None = None,
    ) -> PipelineResult:
        ingest = self._ingestion.ingest_upload(
            content=content, filename=filename, content_type=content_type, tenant_id=tenant_id
        )
        document = ingest.document

        if ingest.duplicate:
            # Already processed — return the existing artifacts unchanged.
            return PipelineResult(
                document=document,
                duplicate=True,
                extraction=self._extraction_repo.get_latest_for_document(document.document_id),
                validation=self._validation_repo.get_latest_for_document(document.document_id),
                task=self._hitl_repo.get_open_for_document(document.document_id),
                integration=self._integration_repo.get_for_document(document.document_id),
            )

        self._audit.log(
            event_type="document.received",
            document_id=document.document_id,
            payload={"channel": document.channel.value, "content_hash": document.content_hash},
        )

        # Unclassified documents skip extraction/validation and go straight to review.
        if document.status == DocumentStatus.UNCLASSIFIED:
            task = self._hitl.create_unclassified(document)
            self._audit.log(event_type="document.unclassified", document_id=document.document_id)
            return PipelineResult(document=document, duplicate=False, extraction=None, validation=None, task=task)

        extraction = self._extraction.extract_and_store(document, content)
        self._audit.log(
            event_type="document.classified",
            document_id=document.document_id,
            payload={"doc_type": document.doc_type, "confidence": document.doc_type_confidence},
        )
        validation = None
        task = None
        integration = None
        if extraction is not None:
            validation = self._validation.validate_and_store(document, extraction)
            self._audit.log(
                event_type="document.validated",
                document_id=document.document_id,
                payload={"verdict": validation.overall_verdict.value, "routing_reason": validation.routing_reason},
            )
            if validation.overall_verdict == Verdict.NEEDS_REVIEW:
                task = self._hitl.create_from_validation(document, extraction, validation)
                self._audit.log(
                    event_type="document.routed_to_review",
                    document_id=document.document_id,
                    payload={"queue_reason": task.queue_reason.value},
                )
            else:
                # Straight-through: write to the system of record now.
                integration = self._integration.integrate(document).record
                self._audit.log(
                    event_type="document.integrated",
                    document_id=document.document_id,
                    payload={"status": integration.status.value, "reference_id": integration.reference_id},
                )

        return PipelineResult(
            document=document,
            duplicate=False,
            extraction=extraction,
            validation=validation,
            task=task,
            integration=integration,
        )
