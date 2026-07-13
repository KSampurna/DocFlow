"""Unit tests for the model registry and its no-regression promotion gate."""

from __future__ import annotations

import pytest

from app.feedback.registry import ModelRegistry, RegistryError
from app.models import ModelRole, ModelStatus


def _metrics(f1: float) -> dict:
    return {"overall": {"precision": f1, "recall": f1, "f1": f1}}


def _register(reg, f1, doc_type="invoice"):
    return reg.register(role=ModelRole.EXTRACTOR, doc_type=doc_type, backing="stub", eval_metrics=_metrics(f1))


def test_first_version_promotes_as_bootstrap(db_session):
    reg = ModelRegistry(db_session)
    v = _register(reg, 0.80)
    promoted = reg.promote(v.model_version_id, promoted_by="admin")
    assert promoted.status == ModelStatus.ACTIVE
    assert reg.get_active(ModelRole.EXTRACTOR, "invoice").model_version_id == v.model_version_id


def test_improving_candidate_promotes_and_retires_previous(db_session):
    reg = ModelRegistry(db_session)
    v1 = _register(reg, 0.80)
    reg.promote(v1.model_version_id, promoted_by="admin")

    v2 = _register(reg, 0.90)
    reg.promote(v2.model_version_id, promoted_by="admin")

    assert reg.get(v1.model_version_id).status == ModelStatus.RETIRED
    assert reg.get_active(ModelRole.EXTRACTOR, "invoice").model_version_id == v2.model_version_id


def test_regressing_candidate_is_blocked(db_session):
    reg = ModelRegistry(db_session)
    v1 = _register(reg, 0.90)
    reg.promote(v1.model_version_id, promoted_by="admin")

    v2 = _register(reg, 0.70)  # worse
    with pytest.raises(RegistryError):
        reg.promote(v2.model_version_id, promoted_by="admin")

    # Active is unchanged; the regressing candidate stays shadow.
    assert reg.get_active(ModelRole.EXTRACTOR, "invoice").model_version_id == v1.model_version_id
    assert reg.get(v2.model_version_id).status == ModelStatus.SHADOW


def test_equal_f1_is_allowed_with_zero_delta(db_session):
    reg = ModelRegistry(db_session, promotion_min_f1_delta=0.0)
    v1 = _register(reg, 0.85)
    reg.promote(v1.model_version_id, promoted_by="admin")
    v2 = _register(reg, 0.85)
    assert reg.promote(v2.model_version_id, promoted_by="admin").status == ModelStatus.ACTIVE


def test_positive_delta_requires_improvement(db_session):
    reg = ModelRegistry(db_session, promotion_min_f1_delta=0.05)
    v1 = _register(reg, 0.85)
    reg.promote(v1.model_version_id, promoted_by="admin")
    v2 = _register(reg, 0.87)  # +0.02, below required +0.05
    with pytest.raises(RegistryError):
        reg.promote(v2.model_version_id, promoted_by="admin")
