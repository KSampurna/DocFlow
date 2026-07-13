# Test Plan (Phase 3)

How DocFlow is tested, mapped to the spec's nine test categories and the Phase 1 NFR
targets. Most of this was built incrementally with each milestone; Phase 3 adds the
consolidated deliverables (golden-dataset evaluation, regression gate, load numbers,
security suite, audit tamper-evidence).

Run everything: `python -m pytest` (**127 tests**, no external services required).

## Coverage by category

| # | Category (spec) | Where | Status |
|---|---|---|---|
| 1 | Unit tests | `test_ingestion`, `test_classification_stub`, `test_extraction_stub`, `test_rule_engine`, `test_erp_mock`, `test_validation_engine`, `test_hitl_service`, `test_model_registry`, `test_evaluation_harness`, `test_integration_service`, `test_metrics`, `test_audit` | ✅ |
| 2 | Integration tests (e2e flow) | `test_api_*` — upload→classify→extract→validate→route/review→integrate through the TestClient | ✅ |
| 3 | Model evaluation harness | `tests/golden/` + `tools/generate_eval_report.py` → [evaluation-report.md](evaluation-report.md): classification confusion matrix, per-field/type P/R/F1, calibration | ✅ |
| 4 | Regression testing | `test_regression_golden.py` — golden set re-run, blocks a drop below the F1/accuracy gate | ✅ |
| 5 | HITL workflow tests | `test_hitl_service`, `test_api_hitl` — SLA escalation, concurrent-claim conflict, corrections persisted + attributable | ✅ |
| 6 | Load / performance | `tools/loadtest.py` + `test_load_smoke.py` → [performance-report.md](performance-report.md): throughput + p50/p95/p99 | ✅ (stub-bound) |
| 7 | Chaos / resilience | `test_integration_service` — ERP outage → retry → dead-letter → recover; DLQ | ✅ |
| 8 | Security testing | `test_security.py` — malicious/oversized/empty uploads, blob path-traversal, per-tenant isolation, audit tamper-evidence | ✅ (partial — see gaps) |
| 9 | UAT scenario scripts | Golden dataset edge cases (missing fields, alt currencies, out-of-scope doc); live-server runs recorded in each milestone doc | ◑ partial |

## Results vs. Phase 1 NFR targets

| NFR (design target) | Measured (MVP / stub) | Notes |
|---|---|---|
| Extraction field-level F1 ≥ 0.90 | 1.0 on the golden set (stub baseline) | Regression gate enforces ≥ 0.90; real numbers need the Claude backend |
| Classification accuracy | 1.0 on the golden set (stub baseline) | Confusion matrix in the eval report |
| Throughput 10k docs/hour | ~29k docs/hour (stub, single host) | Pipeline overhead only; LLM is the real bound |
| Latency p95 < 30s (ingest→classified) | p95 267 ms end-to-end (stub) | Well within; stub-bound |
| Confidence calibration | Degenerate (stub fixed 0.9) | Check implemented; meaningful only for the LLM backend |
| STP rate ≥ 80% | Reported by `/metrics/overview` (workload-dependent) | Measured live per run, not a fixed number |

## Honest gaps (deferred, not silently skipped)

- **Real-model accuracy** — all evaluation numbers are the deterministic **stub baseline**.
  The harness, golden dataset, and gate are real; swapping in the Claude backend against
  the same ground truth produces true model metrics. This is the single biggest caveat.
- **API-level access control** — RBAC/OIDC and Postgres RLS are designed (ADR-0012) but
  not implemented; the security suite tests **data-layer** tenant isolation and upload
  validation, not authenticated multi-tenant API access. Endpoints are currently
  unauthenticated (MVP).
- **PII-in-logs check** — no automated assertion yet; the app doesn't log document
  content at default level, but this isn't enforced by a test.
- **Load at true scale / concurrency** — the load harness is single-process synchronous;
  it measures pipeline overhead, not concurrent throughput under a real queue.
- **UAT with real scanned documents** — the golden set is synthetic text; skewed scans,
  handwriting, and non-English docs (spec UAT cases) need the vision backend + real
  samples.

## Producing real model numbers (Claude backend)

The evaluation numbers above are the stub baseline. The Claude classifier/extractor are
verified end-to-end with a mocked client (`tests/test_claude_backends.py` — prompt
building, call wiring, response parsing, number coercion), so the only unknown is the
live model's accuracy. To generate real numbers against the same golden ground truth:

```bash
export DOCFLOW_ANTHROPIC_API_KEY=sk-ant-...
export DOCFLOW_CLASSIFIER_BACKEND=claude
export DOCFLOW_EXTRACTOR_BACKEND=claude
python -m tools.generate_eval_report        # regenerates evaluation-report.md with real F1
```

The report auto-detects the backend and drops the stub-baseline caveat. The regression
gate thresholds would then be re-tuned to the NFR target (F1 ≥ 0.90) with headroom.

## Artifacts

- [evaluation-report.md](evaluation-report.md) — generated model-evaluation metrics
- [performance-report.md](performance-report.md) — measured throughput + latency
- `tests/golden/` — golden dataset + evaluation runner
- `tools/generate_eval_report.py`, `tools/loadtest.py` — reproducible generators
- `tests/test_claude_backends.py` — Claude backends verified via a mocked client
