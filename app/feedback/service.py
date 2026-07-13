"""Feedback / active-learning orchestration.

Ties the pieces together: decide when to retrain (enough corrections accumulated), build
the dataset, evaluate a candidate in shadow mode, and register it for promotion. The
actual "training" step is where the MVP is honest about its limits — see ``run_retraining``.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction import get_extractor
from app.extraction.base import Extractor
from app.feedback.dataset import DatasetBuilder
from app.feedback.evaluation import EvaluationHarness
from app.feedback.registry import ModelRegistry
from app.models import ModelRole, ModelVersion
from app.storage.blob import BlobStore


class FeedbackError(Exception):
    pass


@dataclass
class RetrainOutcome:
    version: ModelVersion
    metrics: dict
    n_examples: int


class FeedbackService:
    def __init__(
        self,
        *,
        settings: Settings,
        session: Session,
        blob_store: BlobStore,
        registry: ModelRegistry | None = None,
    ) -> None:
        self._settings = settings
        self._session = session
        self._dataset = DatasetBuilder(session, blob_store)
        self._registry = registry or ModelRegistry(session)
        self._harness = EvaluationHarness()

    def should_retrain(self, doc_type: str) -> bool:
        return self._dataset.correction_count(doc_type) >= self._settings.feedback_retrain_threshold

    def run_retraining(self, doc_type: str, *, candidate_extractor: Extractor | None = None) -> RetrainOutcome:
        """Build the dataset, evaluate a candidate in shadow mode, register it.

        In the MVP the "candidate" is the current extractor configuration — a real
        retraining step would fold the accumulated corrections into a new few-shot bank
        (Claude backend) or a fine-tuning set (LayoutLMv3), producing a genuinely
        different model behind the same Extractor interface (ADR-0002). The registry,
        dataset pipeline, evaluation, and promotion gate around it are fully real.
        """
        examples = self._dataset.build(doc_type)
        if not examples:
            raise FeedbackError(f"no labeled examples available for doc type {doc_type!r}")

        extractor = candidate_extractor or get_extractor(self._settings)
        report = self._harness.evaluate(extractor, examples)

        version = self._registry.register(
            role=ModelRole.EXTRACTOR,
            doc_type=doc_type,
            backing=self._settings.extractor_backend,
            eval_metrics=report.to_dict(),
            trained_on_examples=len(examples),
        )
        return RetrainOutcome(version=version, metrics=report.to_dict(), n_examples=len(examples))

    def promote(self, version_id: str, *, promoted_by: str) -> ModelVersion:
        return self._registry.promote(version_id, promoted_by=promoted_by)
