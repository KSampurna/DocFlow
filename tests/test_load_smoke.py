"""Load smoke test — a small run in CI to keep the load harness honest.

The full measured numbers (500 docs) live in docs/testing/performance-report.md; this
just verifies the harness works and the pipeline sustains a modest batch.
"""

from __future__ import annotations

from tools.loadtest import run_load


def test_load_harness_processes_a_batch():
    stats = run_load(30)
    assert stats["n"] == 30
    assert stats["throughput_docs_per_hour"] and stats["throughput_docs_per_hour"] > 0
    assert stats["latency_ms"]["p50"] > 0
