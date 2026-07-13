"""Integration service — idempotent write-back to downstream systems.

Maps a document's verified extraction to the target's shape, writes it through the
connector with an idempotency key, retries transient failures with backoff, and
dead-letters on exhaustion. Integrating the same document twice is a no-op (the record
is already ``integrated``), and a retried write returns the existing downstream
reference rather than double-posting.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.integration.connector import IntegrationConnector, TransientConnectorError
from app.integration.mapping import build_payload, key_fields
from app.models import Document, DocumentStatus, IntegrationRecord, IntegrationStatus
from app.storage.repository import ExtractionRepository, IntegrationRepository


class IntegrationError(Exception):
    pass


@dataclass
class IntegrationOutcome:
    record: IntegrationRecord
    replay: bool = False


# Documents in these states are eligible to be written downstream: straight-through
# passes and post-review approvals.
_INTEGRATABLE = {DocumentStatus.VALIDATED, DocumentStatus.APPROVED, DocumentStatus.INTEGRATION_FAILED}


class IntegrationService:
    def __init__(
        self,
        *,
        settings: Settings,
        session: Session,
        connector: IntegrationConnector,
    ) -> None:
        self._settings = settings
        self._session = session
        self._connector = connector
        self._extractions = ExtractionRepository(session)
        self._records = IntegrationRepository(session)

    def integrate(self, document: Document) -> IntegrationOutcome:
        existing = self._records.get_for_document(document.document_id)
        if existing is not None and existing.status == IntegrationStatus.INTEGRATED:
            return IntegrationOutcome(record=existing, replay=True)  # already done

        extraction = self._extractions.get_latest_for_document(document.document_id)
        if extraction is None or not extraction.fields:
            raise IntegrationError(f"no extraction to integrate for {document.document_id}")

        target = document.doc_type or "unknown"
        fields = {name: f.get("value") for name, f in extraction.fields.items() if isinstance(f, dict)}
        payload = build_payload(target, fields)
        kf = key_fields(target, fields)
        idem_key = f"{document.document_id}:{target}"

        record = existing or IntegrationRecord(
            id=str(uuid.uuid4()),
            document_id=document.document_id,
            target=target,
            idempotency_key=idem_key,
            status=IntegrationStatus.FAILED,
        )

        last_error: Exception | None = None
        for attempt in range(1, self._settings.integration_max_attempts + 1):
            try:
                result = self._connector.post(
                    target=target, idempotency_key=idem_key, key_fields=kf, payload=payload
                )
            except TransientConnectorError as exc:
                last_error = exc
                self._backoff(attempt)
                continue

            record.status = IntegrationStatus.INTEGRATED
            record.reference_id = result.reference_id
            record.attempts = attempt
            record.dead_lettered = False
            record.error = None
            self._records.upsert(record)
            document.status = DocumentStatus.INTEGRATED
            return IntegrationOutcome(record=record, replay=result.idempotent_replay)

        # Exhausted retries -> dead-letter.
        record.status = IntegrationStatus.FAILED
        record.attempts = self._settings.integration_max_attempts
        record.dead_lettered = True
        record.error = str(last_error) if last_error else "unknown error"
        self._records.upsert(record)
        document.status = DocumentStatus.INTEGRATION_FAILED
        return IntegrationOutcome(record=record, replay=False)

    def _backoff(self, attempt: int) -> None:
        base = self._settings.integration_backoff_seconds
        if base > 0:
            time.sleep(base * (2 ** (attempt - 1)))
