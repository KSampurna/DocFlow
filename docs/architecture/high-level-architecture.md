# High-Level Architecture

Event-driven microservices with a **single source of truth for sequencing**: Temporal
owns each document's lifecycle and invokes services as activities. The message bus is
**not** used to drive the core pipeline — it carries (a) ingestion intake events and
(b) fan-out to observability/audit. This split is deliberate; see "Control flow: who
decides what runs next" below and [ADR-0005](../adr/0005-workflow-orchestration.md) /
[ADR-0004](../adr/0004-message-backbone.md).

```mermaid
flowchart TB
    subgraph Channels["Ingestion channels"]
        API["API upload"]
        Email["Email"]
        SFTP["SFTP"]
        Cloud["Cloud storage"]
    end

    Ingestion["Ingestion Service\n(dedup, virus scan, normalize, split, enqueue)"]
    Bus[["Message Bus\n(intake events + observability fan-out only)"]]
    Orchestration["Orchestration (Temporal)\nowns the document lifecycle; calls each service as an activity"]

    Classification["Classification Service\n(doc-type model)"]
    Extraction["Extraction Service\n(OCR -> layout -> NER/LLM -> schema map)"]
    Validation["Validation Engine\n(rules DSL + ERP/CRM cross-ref + confidence scoring)"]
    HITL["Exception & HITL Workflow Service\n(task queue, reviewer UI, SLA)"]
    Feedback["Feedback / Active Learning Loop\n(corrections, blind-audit, retrain trigger, model registry)"]
    Integration["Integration Layer\n(canonical->ERP mapping, adapters, retry/idempotency)"]
    Obs["Observability & Audit\n(structured logs, tracing, immutable audit log)"]
    Sec["Security / Identity\n(RBAC, tenant RLS, encryption, key mgmt)"]

    Channels --> Ingestion
    Ingestion -->|document.received| Bus
    Bus -->|starts workflow| Orchestration

    Orchestration -->|activity| Classification
    Orchestration -->|activity| Extraction
    Orchestration -->|activity| Validation
    Orchestration -->|activity: enqueue task| HITL
    Orchestration -->|activity: write| Integration

    Validation -->|verdict| Orchestration
    HITL -->|resolution signal| Orchestration
    HITL -->|correction event| Feedback
    Integration --> ERP["ERP (mocked)"]
    Integration --> CRM["CRM (mocked)"]

    Orchestration -->|blind-audit sample| HITL
    Feedback -.->|retrain trigger, new model version| Extraction
    Feedback -.->|retrain trigger, new model version| Classification

    Classification -.emits events.-> Obs
    Extraction -.emits events.-> Obs
    Validation -.emits events.-> Obs
    HITL -.emits events.-> Obs
    Integration -.emits events.-> Obs
    Orchestration -.state transitions.-> Obs

    Sec -.cross-cutting.-> Ingestion
    Sec -.cross-cutting.-> HITL
    Sec -.cross-cutting.-> Integration
```

## Control flow: who decides what runs next

**Temporal decides. Not the bus.** A common failure mode in event-driven designs is
having *both* a workflow engine and event-choreography drive the same sequence, giving
two competing sources of truth for "what happens after extraction." DocFlow avoids that:

- **The bus** carries `document.received` (ingestion → start-workflow trigger) and
  observability/audit fan-out. That's it. It is not how Classification learns to run.
- **Temporal** owns the lifecycle. It calls Classification, Extraction, Validation,
  HITL-enqueue, and Integration as **activities**, applies per-activity retry policy,
  holds the HITL SLA timers, and runs saga/compensation if a downstream write partially
  fails. Every "what runs next" decision lives in one workflow definition.

Because activities run on an at-least-once substrate and Temporal retries them, **every
activity is idempotent** on a deterministic stage key — see
[ADR-0009](../adr/0009-pipeline-idempotency.md). A retried extraction returns the cached
result instead of re-billing the LLM.

## Service responsibilities

### Ingestion Service
Multi-channel intake (Milestone 1: API upload only; email/SFTP/cloud-storage added
later behind the same internal event shape). Responsibilities: content-hash dedup,
virus/malware scan (ClamAV or equivalent), format normalization (image/PDF/office →
canonical PDF+metadata), and **document splitting** — a single uploaded PDF may contain
multiple logical documents (batch scan) or a very long multi-page document. Splitting
happens here, before classification, so each downstream unit is one logical document.
Rejects zip bombs and polyglot files at this stage. Then publishes `document.received`,
which starts one Temporal workflow per logical document.

### Classification Service
Determines document type from layout + text signal. MVP: LLM-based zero-shot
classification behind a `DocumentClassifier` interface (swappable for a fine-tuned
layout classifier later). Returns type + confidence. **Unknown / low-confidence
handling is explicit:** if the top type is below the classification threshold, or the
document matches no known doc-type schema, the workflow routes it to a dedicated
"unclassified" review queue rather than guessing an extraction schema. This branch is a
first-class path, not an error.

### Extraction Service
Per-doc-type pipeline: OCR → layout model → NER/LLM extraction → schema mapping,
model-agnostic behind an `Extractor` interface ([ADR-0002](../adr/0002-extraction-engine.md)).
Every field carries value/confidence/provenance ([data-model.md](data-model.md)).
**Large / multi-page documents** exceeding the vision model's practical page limit are
processed in chunks and stitched, with provenance recording the source page per field.

### Validation Engine
Two layers, both must pass for straight-through processing:
1. **Business rules** — a versioned YAML/JSON rule DSL (required fields, date ranges,
   arithmetic like line-items summing to total). Ruleset is versioned and
   shadow-tested before activation ([ADR-0011](../adr/0011-thresholds-rules-governance.md)).
2. **Cross-reference validation** — via the Integration Layer against ERP/CRM master
   data (PO match, vendor master match, duplicate invoice detection).

Confidence thresholds that gate STP are themselves versioned config, not free-form
edits (ADR-0011). The validation record stamps the `ruleset_version` and
`threshold_set_version` it was decided under, so any routing decision is reconstructable.

### Exception & HITL Workflow Service
Task queue keyed by confidence/failure reason, reviewer UI, SLA timers with escalation.
**Task assignment uses a claim/lease with expiry** (plus an optimistic-lock version on
the task row) so two reviewers can't resolve the same task — the lease is released on
timeout for reassignment ([data-model.md](data-model.md)). Reviewer actions emit
`hitl.corrected` / `hitl.approved` for the Feedback Loop and signal the waiting Temporal
workflow to resume.

### Feedback / Active Learning Loop
Persists corrections as labeled examples, assembles retraining datasets, triggers
retraining/few-shot-bank updates, version-registers new models, and requires shadow-mode
evaluation before promotion.

**Blind-audit sampling (accuracy measurement):** corrections only exist for
low-confidence/failed documents, so training on them alone biases toward hard cases, and
STP accuracy would otherwise be unmeasurable (STP docs are never reviewed). To fix both,
Temporal routes a small random sample of *high-confidence STP documents* to review
purely for measurement. This gives an unbiased true-STP-accuracy signal for the
dashboards and a representative slice for the retraining set.

### Integration Layer
One adapter interface per system (mock ERP/CRM for MVP). Owns the **canonical → target
field mapping** as an explicit, per-connector, testable transformation — DocFlow's
canonical schema is mapped to the vendor's object model here, not buried in ad hoc
adapter code. All writes idempotent (key = document id + target transaction type) with
retry/backoff and DLQ on exhaustion.

### Orchestration (Temporal)
Owns the workflow definition for a document's lifecycle: step sequence, per-step retry
policy, HITL SLA timers, and saga compensation if a downstream write partially fails
(e.g. CRM write succeeds, ERP write fails → compensate rather than leave systems
inconsistent). This is the *only* place the sequence is defined
([ADR-0005](../adr/0005-workflow-orchestration.md)).

### Observability & Audit
Structured logging + distributed tracing across every service, model performance
dashboards (accuracy trend from blind-audit + corrections, confidence calibration), and
an append-only hash-chained audit log of every state transition
([ADR-0008](../adr/0008-audit-log-tamper-evidence.md)). The audit log stores hashes and
non-personal metadata only — never raw PII — which is what lets crypto-shredding erasure
(ADR-0010) coexist with an immutable chain.

### Security / Identity
- **AuthN/Z:** OIDC/JWT for users (tenant + role claims), short-lived service tokens/mTLS
  for service-to-service, RBAC enforced at gateway *and* in-service
  ([ADR-0012](../adr/0012-tenancy-and-auth.md)).
- **Tenant isolation:** Postgres Row-Level Security as the database-enforced backstop,
  not app-side `WHERE tenant_id` alone (ADR-0012).
- **Encryption / key management:** TLS in transit; envelope encryption at rest with a
  per-document data key, enabling crypto-shredding erasure (ADR-0010).
- **Third-party (LLM) data boundary — stated honestly:** vision extraction sends the
  whole document image to the model provider, so *redacting PII out of the image before
  extraction is not feasible* (you can't OCR a field you've blacked out). The real
  controls at this boundary are: the provider's zero-retention / no-train data-processing
  terms, regional endpoints for data-residency, and redaction of PII from **logs and
  stored derivatives** — not from what the model sees. If a tenant genuinely cannot send
  raw content to a third party, the answer is a self-hosted model (ADR-0002), not a
  redaction claim that doesn't hold.
