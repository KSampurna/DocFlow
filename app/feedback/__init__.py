"""Feedback / active-learning loop (Milestone 5).

Consumes the reviewer corrections captured in M4, assembles a labeled dataset, evaluates
candidate models in shadow mode, and gates promotion on no regression.
"""

from __future__ import annotations

from app.feedback.dataset import DatasetBuilder
from app.feedback.evaluation import EvaluationHarness, EvaluationReport, LabeledExample
from app.feedback.registry import ModelRegistry, RegistryError
from app.feedback.service import FeedbackError, FeedbackService, RetrainOutcome

__all__ = [
    "DatasetBuilder",
    "EvaluationHarness",
    "EvaluationReport",
    "FeedbackError",
    "FeedbackService",
    "LabeledExample",
    "ModelRegistry",
    "RegistryError",
    "RetrainOutcome",
]
