# ADR-0005: Temporal for workflow orchestration, from the MVP

## Status
Accepted

## Context
A document's lifecycle (ingest → classify → extract → validate → [HITL] → integrate)
needs explicit sequencing, per-step retry policy, and saga/compensation logic (e.g. if
a CRM write succeeds but the paired ERP write fails, the system needs to compensate
rather than leave the two systems inconsistent). This logic either lives in a workflow
engine or gets scattered across services reacting to each other's events — the latter
gets unmanageable once compensation and SLA timers enter the picture.

## Decision
Use Temporal, run via its local dev server in Docker Compose for the MVP. Unlike the
message-bus and storage choices, this is **not** swapped for a lighter placeholder —
Temporal's local dev server and its production (self-hosted cluster or Temporal Cloud)
deployment run identical workflow code, so there's no MVP/production divergence to
manage here, and no reason to defer it.

## Consequences
- Workflow definitions (Python SDK) directly encode the sequence diagrams in
  [sequence-diagrams.md](../architecture/sequence-diagrams.md) — retry policy, timers
  (HITL SLA), and compensation are first-class Temporal concepts, not hand-rolled.
- Adds one more moving part to local dev (Temporal server + Postgres-backed
  persistence) versus a simpler in-process state machine — accepted because the
  alternative is re-implementing retry/timer/compensation semantics Temporal already
  solves, badly, later.
- Ties orchestration to Temporal's programming model; migrating off it (to Camunda or
  Step Functions) would mean rewriting workflow definitions, not just swapping a
  config value. Considered acceptable since none of the other ADRs in this set share
  that lock-in profile — worth flagging as the one genuinely hard-to-reverse choice
  here.

## Alternatives considered
- **Hand-rolled state machine + message bus choreography** — rejected; retry policy,
  SLA timers, and saga compensation would all need to be built and tested from
  scratch, which is exactly what a workflow engine exists to avoid.
- **AWS Step Functions** — rejected for MVP; couples orchestration to AWS before
  there's a reason to (conflicts with the local-host-first deployment decision in
  ADR-0001).
- **Camunda** — comparable fit; Temporal chosen for stronger Python SDK ergonomics and
  simpler local dev-server story.
