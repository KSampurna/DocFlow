# ADR-0006: Postgres + pgvector + MinIO over separate specialized services

## Status
Accepted

## Context
The spec calls for Postgres (structured data), S3/blob storage (documents), and a
vector DB (pgvector or Weaviate) for template similarity search. Running three separate
stateful services for an MVP with no measured load yet is disproportionate.

## Decision
- **Structured data**: Postgres. One schema, versioned migrations, holds document
  metadata, extraction records, validation results, HITL tasks, feedback records, model
  registry, and the audit log table.
- **Vector search**: pgvector extension on the same Postgres instance, not a separate
  Weaviate deployment. Doc-template similarity search volume is expected to be low
  relative to transactional load at MVP scale.
- **Blob storage**: MinIO, S3-API-compatible, running as a Compose container. Client
  code uses the S3 API (`boto3`) throughout, so pointing at real AWS S3 later is an
  endpoint/credential change, not a code change.

## Consequences
- One fewer stateful service to run/back up locally (no separate vector DB).
- pgvector's ANN performance is adequate at MVP data volumes; revisit if
  template-similarity query load or corpus size grows enough to need a dedicated
  vector store (Weaviate remains the documented upgrade path, not a rewrite — the
  interface is a `TemplateSimilaritySearch` abstraction, not raw SQL scattered through
  callers).
- MinIO→S3 is a config change specifically because the client only ever speaks the S3
  API — never the MinIO-specific admin API — from application code.

## Alternatives considered
- **Weaviate from the start** — rejected; adds a service to operate before there's
  data/query volume that needs it.
- **Local filesystem for blobs instead of MinIO** — rejected; using the S3 API from day
  one (even against MinIO) removes an entire migration step later. The cost is one
  extra container, not extra code.
