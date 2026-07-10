# Tech Stack

MVP-first, real-swappable: every external-system choice sits behind an interface so the
MVP implementation (cheap, runs on one laptop) can be replaced by the production-scale
implementation (Kafka, Kubernetes, real ERP) without touching caller code. Rationale for
each swap point is in the linked ADR.

| Layer | MVP choice | Production path | ADR |
|---|---|---|---|
| Backend services | Python 3.12 + FastAPI, one process per service | Same code, containerized per service | — |
| Extraction/classification | Claude API (vision + text), few-shot prompts, behind `Extractor`/`DocumentClassifier` interfaces | Fine-tuned LayoutLMv3/Donut, or AWS Textract, swapped in behind the same interface | [0002](../adr/0002-extraction-engine.md) |
| Message bus | Redis Streams (single container, consumer groups) | Kafka or SQS+SNS | [0004](../adr/0004-message-backbone.md) |
| Workflow orchestration | Temporal (local dev server via Docker Compose) | Temporal Cloud / self-hosted cluster — same workflow code | [0005](../adr/0005-workflow-orchestration.md) |
| Structured storage | Postgres | Postgres (managed — RDS/Cloud SQL), unchanged | [0006](../adr/0006-storage-layer.md) |
| Vector search (template/doc similarity) | pgvector extension on the same Postgres | pgvector at scale, or split to Weaviate if query load demands it | [0006](../adr/0006-storage-layer.md) |
| Blob storage | MinIO (S3 API-compatible, Docker container) | AWS S3 — same client code, different endpoint | [0006](../adr/0006-storage-layer.md) |
| ERP/CRM | Mock services implementing the real vendor API shape | Real SAP/Salesforce/Dynamics connector via the same adapter interface | [0003](../adr/0003-erp-crm-mocking.md) |
| Frontend (reviewer/admin dashboard) | React + Vite, built starting Milestone 4 | Same, deployed behind auth gateway | — |
| Deployment | Docker Compose, single host | Kubernetes + Terraform | [0001](../adr/0001-deployment-target.md) |
| CI/CD | GitHub Actions (lint, test, golden-dataset regression gate) | Same, adds deploy stage | — |
| Observability | OpenTelemetry (traces/logs) → local Grafana/Loki stack in Compose | Same OTel instrumentation → managed backend (Grafana Cloud/Datadog) | — |

## Why not start with the "enterprise" version of each choice

The spec's target stack (Kubernetes, Kafka, Terraform, multi-region) is the right
architecture for enterprise scale, not the right *starting point* for building and
proving out the pipeline. Standing up Kafka + K8s before Milestone 1 produces any
working extraction would mean weeks of infra work before the first invoice is ever
correctly parsed — and the swap points above mean none of it is wasted: the interfaces
are the same either way, only what's behind them changes.

## Notable rejections

- **Kafka for MVP** — rejected for now; operationally heavy for one-host development
  (ZooKeeper/KRaft, multi-broker mental model) versus Redis Streams giving equivalent
  consumer-group semantics in one container. Revisit when throughput or multi-consumer
  fan-out actually demands log compaction/replay guarantees Redis Streams lacks.
- **A dedicated vector DB (Weaviate) for MVP** — rejected; pgvector avoids running a
  second stateful service before there's enough template/similarity data to need
  it.
- **Building/fine-tuning an OCR model from scratch** — out of scope per the original
  problem statement; Claude vision handles OCR+layout+extraction as one call for the
  MVP doc types.
