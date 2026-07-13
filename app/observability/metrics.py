"""Metrics service — read-only aggregation over the pipeline's data.

Computes the operational metrics the spec calls for: STP rate, exception rate, accuracy
(per doc type), throughput, and reviewer productivity. Everything is derived from the
records M1–M6 already produce; this milestone adds visibility, not new behavior.
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Correction,
    Document,
    HitlTask,
    IntegrationRecord,
    IntegrationStatus,
    ModelVersion,
    Resolution,
    TaskStatus,
    ValidationResult,
    Verdict,
)


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


class MetricsService:
    def __init__(self, session: Session) -> None:
        self._session = session

    # -- overview ---------------------------------------------------------------

    def overview(self) -> dict:
        s = self._session

        total_documents = s.scalar(select(func.count()).select_from(Document)) or 0

        by_status: dict[str, int] = {}
        for status, count in s.execute(
            select(Document.status, func.count()).group_by(Document.status)
        ):
            by_status[status.value] = count

        by_doc_type: dict[str, int] = {}
        for doc_type, count in s.execute(
            select(Document.doc_type, func.count()).group_by(Document.doc_type)
        ):
            by_doc_type[doc_type or "unclassified"] = count

        # Straight-through = validation passed (no human touch); exceptions = anything
        # that created a review task (including unclassified documents).
        stp = s.scalar(
            select(func.count()).select_from(ValidationResult).where(ValidationResult.overall_verdict == Verdict.PASS)
        ) or 0
        exceptions = s.scalar(select(func.count(func.distinct(HitlTask.document_id)))) or 0
        routed = stp + exceptions

        open_tasks = s.scalar(
            select(func.count()).select_from(HitlTask).where(HitlTask.status != TaskStatus.RESOLVED)
        ) or 0
        escalated = s.scalar(
            select(func.count()).select_from(HitlTask).where(HitlTask.escalated == True)  # noqa: E712
        ) or 0
        integrated = s.scalar(
            select(func.count()).select_from(IntegrationRecord).where(
                IntegrationRecord.status == IntegrationStatus.INTEGRATED
            )
        ) or 0
        dead_letters = s.scalar(
            select(func.count()).select_from(IntegrationRecord).where(
                IntegrationRecord.dead_lettered == True  # noqa: E712
            )
        ) or 0

        return {
            "total_documents": total_documents,
            "by_status": by_status,
            "by_doc_type": by_doc_type,
            "stp_rate": _rate(stp, routed),
            "exception_rate": _rate(exceptions, routed),
            "counts": {
                "straight_through": stp,
                "exceptions": exceptions,
                "open_tasks": open_tasks,
                "escalated": escalated,
                "integrated": integrated,
                "dead_letters": dead_letters,
            },
        }

    # -- throughput -------------------------------------------------------------

    def throughput(self) -> dict:
        s = self._session
        total = s.scalar(select(func.count()).select_from(Document)) or 0

        by_day: dict[str, int] = defaultdict(int)
        for (received_at,) in s.execute(select(Document.received_at)):
            if received_at is not None:
                by_day[received_at.date().isoformat()] += 1

        return {
            "total_processed": total,
            "by_day": [{"date": d, "count": c} for d, c in sorted(by_day.items())],
        }

    # -- accuracy ---------------------------------------------------------------

    def accuracy(self) -> dict:
        s = self._session
        by_doc_type: dict[str, dict] = {}

        doc_types = [dt for (dt,) in s.execute(select(Document.doc_type).distinct()) if dt]
        for doc_type in doc_types:
            latest_model = s.scalars(
                select(ModelVersion)
                .where(ModelVersion.doc_type == doc_type)
                .order_by(ModelVersion.created_at.desc())
            ).first()
            f1 = None
            version_id = None
            if latest_model is not None:
                f1 = (latest_model.eval_metrics or {}).get("overall", {}).get("f1")
                version_id = latest_model.model_version_id

            corrections = s.scalar(
                select(func.count())
                .select_from(Correction)
                .join(Document, Document.document_id == Correction.document_id)
                .where(Document.doc_type == doc_type)
            ) or 0
            reviewed = s.scalar(
                select(func.count(func.distinct(HitlTask.document_id)))
                .select_from(HitlTask)
                .join(Document, Document.document_id == HitlTask.document_id)
                .where(Document.doc_type == doc_type)
            ) or 0

            by_doc_type[doc_type] = {
                "latest_model_f1": f1,
                "model_version": version_id,
                "corrections": corrections,
                "documents_reviewed": reviewed,
            }

        return {"by_doc_type": by_doc_type}

    # -- reviewer productivity --------------------------------------------------

    def reviewer_productivity(self) -> dict:
        s = self._session
        stats: dict[str, dict] = {}

        resolved_tasks = s.scalars(
            select(HitlTask).where(HitlTask.status == TaskStatus.RESOLVED, HitlTask.resolved_by.is_not(None))
        ).all()

        durations: dict[str, list[float]] = defaultdict(list)
        for task in resolved_tasks:
            reviewer = task.resolved_by
            entry = stats.setdefault(
                reviewer,
                {"resolved": 0, "corrected": 0, "approved_as_is": 0, "rejected": 0, "corrections_made": 0, "avg_resolution_seconds": None},
            )
            entry["resolved"] += 1
            if task.resolution == Resolution.CORRECTED:
                entry["corrected"] += 1
            elif task.resolution == Resolution.APPROVED_AS_IS:
                entry["approved_as_is"] += 1
            elif task.resolution == Resolution.REJECTED:
                entry["rejected"] += 1
            if task.resolved_at is not None and task.created_at is not None:
                durations[reviewer].append((task.resolved_at - task.created_at).total_seconds())

        for reviewer, count in s.execute(
            select(Correction.reviewer_id, func.count()).group_by(Correction.reviewer_id)
        ):
            entry = stats.setdefault(
                reviewer,
                {"resolved": 0, "corrected": 0, "approved_as_is": 0, "rejected": 0, "corrections_made": 0, "avg_resolution_seconds": None},
            )
            entry["corrections_made"] = count

        for reviewer, secs in durations.items():
            if secs:
                stats[reviewer]["avg_resolution_seconds"] = round(sum(secs) / len(secs), 2)

        return {"by_reviewer": stats}
