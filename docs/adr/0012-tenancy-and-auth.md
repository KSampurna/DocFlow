# ADR-0012: Postgres row-level security for tenant isolation; OIDC/JWT + service tokens for auth

## Status
Accepted

## Context
The architecture asserted tenant isolation "at the data layer" and "least-privilege
service auth" without a concrete mechanism. App-side `WHERE tenant_id = ?` filtering is
the weakest form — a single forgotten clause in one query is a cross-tenant data leak,
exactly the failure the Phase 3 security tests are meant to catch. Auth for both human
users and service-to-service calls was undefined.

## Decision

**Tenant isolation — defense in depth, enforced by the database:**
- Every tenant-scoped table carries `tenant_id` (already in the schema per
  system-context.md).
- **Postgres Row-Level Security (RLS)** policies filter every query by a session
  `tenant_id` GUC set from the authenticated request context. The database enforces
  isolation even if an application query forgets the filter — the guarantee doesn't
  depend on every developer remembering.
- Blob storage keys are tenant-prefixed (`<tenant_id>/<document_id>/...`) with per-tenant
  access scoping.

**User auth:**
- OIDC / JWT. Reviewers and admins authenticate via an identity provider; the JWT
  carries `tenant_id` and role claims. RBAC (submitter/reviewer/admin) is enforced at
  the API gateway and re-checked in-service (never trust the gateway alone).

**Service-to-service auth:**
- Short-lived service tokens (mTLS in the production/K8s path; signed service tokens in
  the Compose MVP). Each service has a least-privilege identity — e.g. the Classification
  service has no credential that can write to the ERP connector.

## Consequences
- Cross-tenant isolation survives an application-layer bug, because RLS is the backstop —
  this is what makes the Phase 3 "reviewer can't see other tenants' docs" test pass by
  construction rather than by careful coding.
- RLS adds a small per-query overhead and requires every DB session to set the tenant
  GUC — a connection-pool discipline captured as a cross-cutting concern, not left to
  individual queries.
- Single-tenant MVP still runs all of this (one tenant), so multi-tenant go-live is a
  data/config event, not a re-architecture.

## Alternatives considered
- **App-side `tenant_id` filtering only** — rejected; one missed `WHERE` clause is a
  breach, and it's unenforceable to guarantee across a growing codebase.
- **Schema-per-tenant or database-per-tenant** — stronger isolation but heavier
  operationally; deferred as an option for tenants with hard data-isolation contractual
  requirements, not the default. RLS chosen as the default balance.
- **Session-cookie auth instead of JWT/OIDC** — rejected; JWT/OIDC carries tenant/role
  claims cleanly across the microservice boundary and integrates with enterprise IdPs
  DocFlow's buyers already run.
