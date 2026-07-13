"""Unit tests for the metrics service edge cases."""

from __future__ import annotations

from app.observability import MetricsService


def test_empty_state_is_sensible(db_session):
    m = MetricsService(db_session)
    ov = m.overview()
    assert ov["total_documents"] == 0
    assert ov["stp_rate"] is None  # no routed documents -> undefined, not a divide-by-zero
    assert ov["exception_rate"] is None
    assert ov["counts"]["open_tasks"] == 0
    assert ov["counts"]["dead_letters"] == 0

    assert m.throughput() == {"total_processed": 0, "by_day": []}
    assert m.accuracy() == {"by_doc_type": {}}
    assert m.reviewer_productivity() == {"by_reviewer": {}}
