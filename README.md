# DocFlow
DocFlow is a production-inspired AI-powered Intelligent Document Processing (IDP) platform that automates document ingestion, OCR, classification, information extraction, business-rule validation, human-in-the-loop review, and enterprise system integration using Python, LLMs, AWS, and modern MLOps practices.

## Status

- **Phase 1 — Architecture & design:** complete ([docs/architecture](docs/architecture/README.md), [ADRs](docs/adr/README.md))
- **Phase 2 — Milestone 1 (Ingestion + Classification):** complete ([details](docs/milestones/M1-ingestion-classification.md))
- **Phase 2 — Milestone 2 (Extraction pipeline):** complete ([details](docs/milestones/M2-extraction.md))
- **Phase 2 — Milestone 3 (Validation engine):** complete ([details](docs/milestones/M3-validation.md))
- **Phase 2 — Milestone 4 (Exception / HITL workflow):** complete ([details](docs/milestones/M4-hitl.md))
- **Phase 2 — Milestone 5 (Feedback / active-learning loop):** complete ([details](docs/milestones/M5-feedback-loop.md))
- **Phase 2 — Milestone 6 (Integration layer):** complete ([details](docs/milestones/M6-integration.md))
- **Phase 2 — Milestone 7 (Observability & admin dashboard):** complete ([details](docs/milestones/M7-observability.md))
- **Phase 3 — Testing strategy:** complete ([test plan](docs/testing/test-plan.md) · [eval report](docs/testing/evaluation-report.md) · [performance](docs/testing/performance-report.md))

**Phase 2 complete** — the full document lifecycle runs end to end: ingest → classify →
extract → validate → route/review → learn → write-back, with metrics and a hash-chained
audit log over all of it.

## Quickstart

```bash
python -m venv .venv && ./.venv/Scripts/pip install -e ".[dev]"
./.venv/Scripts/python -m pytest                       # 127 tests, no services needed
./.venv/Scripts/python -m uvicorn app.main:app --reload  # http://127.0.0.1:8000/docs

python -m tools.generate_eval_report                   # model-evaluation report
python -m tools.loadtest --n 500                       # throughput + latency
```

The app runs out of the box with SQLite, a local blob directory, and a deterministic
stub classifier — no database, cloud, or API key required. `docker compose up` brings up
Postgres + MinIO; set `DOCFLOW_CLASSIFIER_BACKEND=claude` with an API key to classify
with Claude.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | Upload → ingest, dedup, classify, extract, validate, route (all in response) |
| `GET` | `/documents/{id}` | Fetch document metadata |
| `GET` | `/documents/{id}/extraction` | Fetch the structured extraction (fields + confidence + provenance) |
| `GET` | `/documents/{id}/validation` | Fetch the validation result (rules + cross-reference + verdict) |
| `GET` | `/tasks` · `/tasks/{id}` | HITL review queue and task detail |
| `POST` | `/tasks/{id}/claim` · `/resolve` | Claim (lease + optimistic lock) and correct/approve/reject |
| `GET` | `/review` | Minimal reviewer UI |
| `GET` | `/feedback/corrections` | Captured reviewer corrections (attributable) |
| `POST` | `/feedback/retrain` | Build dataset → shadow-evaluate a candidate model |
| `GET` · `POST` | `/models` · `/models/{id}/promote` | Model registry; promote (gated on no F1 regression) |
| `GET` | `/documents/{id}/integration` | Downstream write outcome |
| `GET` · `POST` | `/integration/dead-letters` · `/documents/{id}/integrate-retry` | DLQ + retry after recovery |
| `GET` | `/metrics/*` | STP/exception rate, throughput, accuracy, reviewer productivity |
| `GET` | `/audit` · `/audit/verify` | Hash-chained audit log + tamper-evidence check |
| `GET` | `/dashboard` · `/review` | Admin dashboard + reviewer UI |
| `GET` | `/doc-types` | List supported document types |
| `GET` | `/health` | Liveness |

## Documentation

- [Architecture overview](docs/architecture/overview.md) — narrative walkthrough
- [Architecture reference](docs/architecture/README.md) — system context, service breakdown, data model, sequence diagrams, tech stack, NFRs
- [Architecture Decision Records](docs/adr/README.md)
- Milestones: [M1](docs/milestones/M1-ingestion-classification.md) · [M2](docs/milestones/M2-extraction.md) · [M3](docs/milestones/M3-validation.md) · [M4](docs/milestones/M4-hitl.md) · [M5](docs/milestones/M5-feedback-loop.md) · [M6](docs/milestones/M6-integration.md) · [M7](docs/milestones/M7-observability.md)
- Testing (Phase 3): [test plan](docs/testing/test-plan.md) · [evaluation report](docs/testing/evaluation-report.md) · [performance report](docs/testing/performance-report.md)
