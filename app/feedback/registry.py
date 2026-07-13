"""Versioned model registry with a no-regression promotion gate (data-model.md §6).

A candidate is registered as ``shadow``. Promotion to ``active`` is gated: the candidate
must not regress the current active version's F1 beyond a small epsilon. If there is no
active version yet (bootstrap), promotion is allowed. Promoting retires the previous
active version. This is the safety property the retraining flow depends on — a worse
model can never silently take over live traffic (ADR-0005).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ModelRole, ModelStatus, ModelVersion


class RegistryError(Exception):
    pass


def _overall_f1(metrics: dict) -> float:
    return float((metrics or {}).get("overall", {}).get("f1", 0.0))


class ModelRegistry:
    def __init__(self, session: Session, *, promotion_min_f1_delta: float = 0.0) -> None:
        self._session = session
        # Candidate F1 must be >= active F1 + delta. delta=0 means "no regression".
        self._min_delta = promotion_min_f1_delta

    def register(
        self,
        *,
        role: ModelRole,
        doc_type: str | None,
        backing: str,
        eval_metrics: dict | None = None,
        trained_on_examples: int = 0,
        version_id: str | None = None,
    ) -> ModelVersion:
        version = ModelVersion(
            model_version_id=version_id or f"{role.value}.{doc_type or 'all'}.{uuid.uuid4().hex[:8]}",
            role=role,
            doc_type=doc_type,
            backing=backing,
            status=ModelStatus.SHADOW,
            eval_metrics=eval_metrics or {},
            trained_on_examples=trained_on_examples,
        )
        self._session.add(version)
        self._session.flush()
        return version

    def get(self, version_id: str) -> ModelVersion | None:
        return self._session.get(ModelVersion, version_id)

    def get_active(self, role: ModelRole, doc_type: str | None) -> ModelVersion | None:
        stmt = select(ModelVersion).where(
            ModelVersion.role == role,
            ModelVersion.doc_type == doc_type,
            ModelVersion.status == ModelStatus.ACTIVE,
        )
        return self._session.scalars(stmt).first()

    def list(self, *, role: ModelRole | None = None, doc_type: str | None = None) -> list[ModelVersion]:
        stmt = select(ModelVersion).order_by(ModelVersion.created_at.desc())
        if role is not None:
            stmt = stmt.where(ModelVersion.role == role)
        if doc_type is not None:
            stmt = stmt.where(ModelVersion.doc_type == doc_type)
        return list(self._session.scalars(stmt))

    def promote(self, version_id: str, *, promoted_by: str) -> ModelVersion:
        candidate = self.get(version_id)
        if candidate is None:
            raise KeyError(version_id)
        if candidate.status == ModelStatus.ACTIVE:
            return candidate  # already active, no-op
        if candidate.status == ModelStatus.RETIRED:
            raise RegistryError("cannot promote a retired version")

        active = self.get_active(candidate.role, candidate.doc_type)
        if active is not None:
            gate = _overall_f1(active.eval_metrics) + self._min_delta
            if _overall_f1(candidate.eval_metrics) < gate:
                raise RegistryError(
                    f"promotion blocked: candidate F1 {_overall_f1(candidate.eval_metrics):.4f} "
                    f"< required {gate:.4f} (no-regression gate vs active {active.model_version_id})"
                )
            active.status = ModelStatus.RETIRED

        candidate.status = ModelStatus.ACTIVE
        candidate.promoted_by = promoted_by
        candidate.promoted_at = datetime.now(timezone.utc)
        self._session.flush()
        return candidate
