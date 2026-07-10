"""Processing pipeline — the orchestration seam.

Composes ingestion (validate → dedup → store → classify) and extraction into one
document-processing flow. In the target architecture this sequence is a Temporal
workflow (ADR-0005); in the Milestone 2 monolith it runs inline here, which keeps the
ordering in one readable place rather than scattered across services.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models import Document, ExtractionRecord
from app.services.extraction_service import ExtractionService
from app.services.ingestion import IngestionService
from app.storage.repository import ExtractionRepository


@dataclass
class PipelineResult:
    document: Document
    duplicate: bool
    extraction: ExtractionRecord | None


class ProcessingPipeline:
    def __init__(
        self,
        *,
        ingestion: IngestionService,
        extraction: ExtractionService,
        extraction_repo: ExtractionRepository,
    ) -> None:
        self._ingestion = ingestion
        self._extraction = extraction
        self._extraction_repo = extraction_repo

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
            # Already processed — return its existing extraction, if any, unchanged.
            extraction = self._extraction_repo.get_latest_for_document(document.document_id)
            return PipelineResult(document=document, duplicate=True, extraction=extraction)

        extraction = self._extraction.extract_and_store(document, content)
        return PipelineResult(document=document, duplicate=False, extraction=extraction)
