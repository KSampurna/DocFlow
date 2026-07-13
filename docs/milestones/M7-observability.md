# Milestone 7 — Observability & Admin Dashboard

**Status:** complete. 107 tests passing (100 prior + 7 M7); metrics + dashboard verified live.

## Scope delivered

A read-only metrics layer over everything M1–M6 produce, plus the admin dashboard. This
milestone adds *visibility*, not new pipeline behavior.

| Metric (spec) | Where |
|---|---|
| STP rate | `MetricsService.overview` — validation passes / routed |
| Exception rate | `overview` — documents with a review task / routed |
| Throughput | `MetricsService.throughput` — documents per day + total |
| Accuracy | `MetricsService.accuracy` — per doc type: latest model F1 + correction counts |
| Reviewer productivity | `MetricsService.reviewer_productivity` — resolved/corrected/approved/rejected, corrections, avg resolution time |

Plus operational counts: status distribution, doc-type distribution, open queue depth,
SLA escalations, integrated count, dead letters.

## How each metric is derived

- **STP rate** = `count(validation verdict = pass)` / `(passes + documents with a review task)`.
  Every routed document is either straight-through (validation passed, no human touch) or
  an exception (has a HITL task — including unclassified documents).
- **Exception rate** = the complement — `distinct documents with a task` / routed.
- **Throughput** = documents bucketed by `received_at` date, plus the total.
- **Accuracy** = per doc type, the latest registered model's overall F1 (from M5's
  registry) plus the correction count and number of reviewed documents. It's a current
  snapshot; a true time-series "trend" needs periodic metric snapshots (noted below).
- **Reviewer productivity** = per `resolved_by`: counts by resolution, corrections made,
  and average `resolved_at − created_at`.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/metrics/overview` | Totals, STP/exception rate, distributions, queue depth, DLQ |
| `GET` | `/metrics/throughput` | Documents per day + total |
| `GET` | `/metrics/accuracy` | Per-doc-type model F1 + correction counts |
| `GET` | `/metrics/reviewers` | Reviewer productivity |
| `GET` | `/dashboard` | Admin analytics UI |

## Deliberately deferred (named, not skipped)

- **Accuracy *trend* over time** — the endpoint returns a current snapshot; a real trend
  needs periodic metric snapshots (a scheduled job writing time-series rows), which pairs
  with the deferred retrain scheduler (M5).
- **Distributed tracing / structured-log aggregation** — the architecture calls for
  OpenTelemetry → Grafana/Loki (tech-stack.md); this milestone delivers the *business*
  metrics dashboard, not the infra-telemetry stack (deferred with the K8s move, ADR-0001).
- **Polished React dashboard + auth** — `GET /dashboard` is a vanilla-JS page; a real
  deployment gates the admin metrics behind admin RBAC (ADR-0012).

## Verified behavior (live server)

Drove a known mix — 2 straight-through invoices, 1 unknown-vendor invoice (reviewed →
corrected → approved), 1 unclassified document:

| Metric | Value |
|---|---|
| total_documents | 4 |
| stp_rate / exception_rate | 0.5 / 0.5 |
| straight_through / exceptions | 2 / 2 |
| integrated | 3 (2 STP + 1 approved) |
| open_tasks | 1 (the unclassified task) |
| reviewer rev-A | resolved 1, corrected 1, corrections 1, avg ~0.7s |
| accuracy invoice | corrections 1, documents_reviewed 1 |
| `GET /dashboard` | 200 |

## Testing (Phase 3 pairing)

`test_metrics.py` — empty-state edge cases (no divide-by-zero; rates are `None` when no
documents are routed). `test_api_metrics.py` — overview reflects a driven mix (STP rate,
exception rate, integrated, open tasks, status distribution), reviewer productivity after
a resolution, accuracy correction counts, throughput totals, dead-letter surfaced in the
overview, dashboard served.
