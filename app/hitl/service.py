"""HITL service — task lifecycle: create → claim → resolve, plus SLA escalation.

The claim is the interesting part: it uses an optimistic-lock compare-and-swap on
``row_version`` so two reviewers racing for the same task can't both win — exactly one
UPDATE matches the expected version, the other affects zero rows and is rejected
(sequence-diagrams.md §2a). A claim is a time-boxed lease; an expired lease is
reclaimable by anyone.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    Correction,
    Document,
    DocumentStatus,
    ExtractionRecord,
    HitlTask,
    QueueReason,
    Resolution,
    TaskStatus,
    ValidationResult,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    # SQLite may return naive datetimes; treat stored times as UTC for comparison.
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


class HitlConflictError(Exception):
    """Raised when a claim/resolve loses a race or violates the lease."""


@dataclass
class ResolveInput:
    reviewer_id: str
    resolution: Resolution
    # field_name -> corrected value (only for resolution=corrected)
    corrections: dict[str, Any] = field(default_factory=dict)


_ROUTING_TO_REASON = {
    "rule_failed": QueueReason.RULE_FAILURE,
    "xref_mismatch": QueueReason.XREF_MISMATCH,
    "duplicate_suspected": QueueReason.DUPLICATE_SUSPECTED,
    "low_confidence": QueueReason.LOW_CONFIDENCE,
}


def derive_queue_reason(routing_reason: str | None) -> QueueReason:
    if not routing_reason:
        return QueueReason.RULE_FAILURE
    prefix = routing_reason.split(":", 1)[0]
    return _ROUTING_TO_REASON.get(prefix, QueueReason.RULE_FAILURE)


class HitlService:
    def __init__(self, *, settings: Settings, session: Session) -> None:
        self._settings = settings
        self._session = session

    # -- creation ---------------------------------------------------------------

    def create_from_validation(
        self, document: Document, extraction: ExtractionRecord, validation: ValidationResult
    ) -> HitlTask:
        return self._create(
            document,
            queue_reason=derive_queue_reason(validation.routing_reason),
            routing_detail=validation.routing_reason,
            extraction_id=extraction.id,
            validation_id=validation.id,
        )

    def create_unclassified(self, document: Document) -> HitlTask:
        return self._create(
            document, queue_reason=QueueReason.UNCLASSIFIED, routing_detail="unclassified"
        )

    def _create(
        self,
        document: Document,
        *,
        queue_reason: QueueReason,
        routing_detail: str | None,
        extraction_id: str | None = None,
        validation_id: str | None = None,
    ) -> HitlTask:
        now = _utcnow()
        task = HitlTask(
            task_id=str(uuid.uuid4()),
            document_id=document.document_id,
            tenant_id=document.tenant_id,
            queue_reason=queue_reason,
            routing_detail=routing_detail,
            status=TaskStatus.OPEN,
            extraction_id=extraction_id,
            validation_id=validation_id,
            sla_due_at=now + timedelta(hours=self._settings.hitl_sla_hours),
            created_at=now,
        )
        self._session.add(task)
        self._session.flush()
        return task

    # -- queries ----------------------------------------------------------------

    def get(self, task_id: str) -> HitlTask | None:
        return self._session.get(HitlTask, task_id)

    def list_open(self, *, limit: int = 100) -> list[HitlTask]:
        stmt = (
            select(HitlTask)
            .where(HitlTask.status != TaskStatus.RESOLVED)
            .order_by(HitlTask.sla_due_at.asc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt))

    # -- claim ------------------------------------------------------------------

    def claim(self, task_id: str, reviewer_id: str) -> HitlTask:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.status == TaskStatus.RESOLVED:
            raise HitlConflictError("task already resolved")

        now = _utcnow()
        lease_active = (
            task.lease_holder is not None
            and _aware(task.lease_expires_at) is not None
            and _aware(task.lease_expires_at) > now
        )
        if lease_active and task.lease_holder != reviewer_id:
            raise HitlConflictError(f"task is leased by {task.lease_holder}")

        expected_version = task.row_version
        new_expiry = now + timedelta(minutes=self._settings.hitl_lease_minutes)
        # Atomic compare-and-swap: only the row still at expected_version is updated.
        result = self._session.execute(
            update(HitlTask)
            .where(HitlTask.task_id == task_id, HitlTask.row_version == expected_version)
            .values(
                status=TaskStatus.CLAIMED,
                assigned_to=reviewer_id,
                lease_holder=reviewer_id,
                lease_expires_at=new_expiry,
                row_version=expected_version + 1,
            )
        )
        if result.rowcount != 1:
            raise HitlConflictError("task was claimed concurrently")
        self._session.flush()
        self._session.refresh(task)
        return task

    # -- resolve ----------------------------------------------------------------

    def resolve(self, task_id: str, data: ResolveInput) -> HitlTask:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.status == TaskStatus.RESOLVED:
            raise HitlConflictError("task already resolved")

        now = _utcnow()
        lease_valid = (
            task.lease_holder == data.reviewer_id
            and _aware(task.lease_expires_at) is not None
            and _aware(task.lease_expires_at) > now
        )
        if not lease_valid:
            raise HitlConflictError("resolver does not hold a valid lease on this task")

        document = self._session.get(Document, task.document_id)

        if data.resolution == Resolution.CORRECTED:
            self._apply_corrections(task, data)
            document.status = DocumentStatus.APPROVED
        elif data.resolution == Resolution.APPROVED_AS_IS:
            document.status = DocumentStatus.APPROVED
        elif data.resolution == Resolution.REJECTED:
            document.status = DocumentStatus.REJECTED

        task.resolution = data.resolution
        task.resolved_by = data.reviewer_id
        task.resolved_at = now
        task.status = TaskStatus.RESOLVED
        self._session.flush()
        return task

    def _apply_corrections(self, task: HitlTask, data: ResolveInput) -> None:
        if not task.extraction_id:
            raise HitlConflictError("cannot correct fields: task has no extraction record")
        extraction = self._session.get(ExtractionRecord, task.extraction_id)
        fields = dict(extraction.fields or {})

        for field_name, new_value in data.corrections.items():
            current = fields.get(field_name) if isinstance(fields.get(field_name), dict) else {}
            original_value = current.get("value")
            original_conf = current.get("confidence")

            self._session.add(
                Correction(
                    correction_id=str(uuid.uuid4()),
                    task_id=task.task_id,
                    document_id=task.document_id,
                    field_name=field_name,
                    original_value={"value": original_value},
                    corrected_value={"value": new_value},
                    original_confidence=original_conf,
                    reviewer_id=data.reviewer_id,
                )
            )
            # Overwrite the current field value; provenance now attributes it to a human,
            # confidence 1.0 (reviewer-verified). The original is preserved in Correction.
            fields[field_name] = {
                "value": new_value,
                "confidence": 1.0,
                "provenance": {"page": None, "bbox": None, "source": "reviewer"},
            }

        extraction.fields = fields
        # Reassign so the JSON column is marked dirty for the flush.
        self._session.add(extraction)

    # -- SLA --------------------------------------------------------------------

    def escalate_overdue(self) -> int:
        """Mark unresolved, past-due, not-yet-escalated tasks as escalated.

        Stands in for the Temporal SLA timer of the target architecture; here it's an
        explicit sweep the caller (or a scheduled job) invokes. Returns the count.
        """
        now = _utcnow()
        stmt = select(HitlTask).where(
            HitlTask.status != TaskStatus.RESOLVED,
            HitlTask.escalated == False,  # noqa: E712
            HitlTask.sla_due_at < now,
        )
        overdue = list(self._session.scalars(stmt))
        for task in overdue:
            task.escalated = True
        self._session.flush()
        return len(overdue)
