# Architecture Decision Records

| ADR | Decision |
|---|---|
| [0001](0001-deployment-target.md) | Local Docker Compose MVP over Kubernetes/Terraform from day one |
| [0002](0002-extraction-engine.md) | Claude LLM extraction behind a model-agnostic `Extractor` interface |
| [0003](0003-erp-crm-mocking.md) | Mock ERP/CRM behind the real adapter interface |
| [0004](0004-message-backbone.md) | Redis Streams for MVP, Kafka/SQS+SNS as the production path |
| [0005](0005-workflow-orchestration.md) | Temporal for workflow orchestration, from the MVP (not deferred) |
| [0006](0006-storage-layer.md) | Postgres + pgvector + MinIO over separate specialized services |
| [0007](0007-schema-versioning-confidence-provenance.md) | Per-doc-type versioned schemas, never migrated in place |
| [0008](0008-audit-log-tamper-evidence.md) | Hash-chained append-only audit log (tamper-evident, not tamper-proof) |
| [0009](0009-pipeline-idempotency.md) | Idempotency at every pipeline stage, not just integration |
| [0010](0010-erasure-crypto-shredding.md) | Right-to-erasure via crypto-shredding, preserving the audit chain |
| [0011](0011-thresholds-rules-governance.md) | Confidence thresholds and validation rules as versioned, shadow-tested config |
| [0012](0012-tenancy-and-auth.md) | Postgres RLS tenant isolation; OIDC/JWT + service tokens for auth |
