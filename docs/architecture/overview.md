# DocFlow — Architecture Overview

A plain-language walkthrough of how DocFlow is put together and *why* it's shaped the
way it is. This is the narrative companion to the reference docs — if you want the
field-by-field schema or the formal decision records, follow the links; if you want to
understand the system, read this top to bottom.

- Reference: [system-context.md](system-context.md) · [high-level-architecture.md](high-level-architecture.md) · [data-model.md](data-model.md) · [sequence-diagrams.md](sequence-diagrams.md) · [nfr.md](nfr.md)
- Decisions: [ADRs](../adr/README.md)

---

## 1. What the system is for

Enterprises receive thousands of documents a day — invoices, purchase orders, shipping
manifests — and someone has to read each one, type its contents into an ERP, check it
against existing records, and catch the duplicates and errors. DocFlow automates that
pipeline end to end, and routes only the genuinely uncertain cases to a human.

The whole design serves four goals, and almost every decision traces back to one of them:

1. **Don't trust the input.** Documents arrive from outside; they may be malformed,
   malicious, or duplicated.
2. **Know your confidence in every field.** The system must be able to say "I'm 97% sure
   of this invoice number but only 62% sure of the vendor name" — because that's what
   decides whether a human needs to look.
3. **Never lose or double-post data.** A retried write must not post the same invoice to
   the ERP twice.
4. **Prove what happened.** Every decision — human or automated — must be reconstructable
   afterwards for compliance.

---

## 2. The one idea that shapes everything: who decides what runs next

The most important architectural decision isn't which database or queue to use — it's
**how the steps are sequenced**.

A tempting approach is *choreography*: each service listens for events and reacts
("Classification finished, so Extraction wakes up and does its thing"). This looks
elegant on day one and becomes impossible to reason about by day ninety, because the
answer to "what happens after extraction?" is smeared across ten services' event
handlers — and so are retries, timeouts, and error recovery.

DocFlow uses *orchestration* instead. **A workflow engine (Temporal) owns each
document's lifecycle and calls every service as a step ("activity").** The message bus
is deliberately *not* used to drive the pipeline — it does only two narrow jobs: kicking
off a workflow when a document arrives, and broadcasting events to logging/audit.

```mermaid
flowchart TB
    Ingestion["Ingestion Service\n(scan, dedup, split)"]
    Bus[["Message Bus\n(intake + observability only)"]]
    Orchestration["Orchestration — Temporal\n(owns sequence, retries, SLA, compensation)"]
    Classification["Classification"]
    Extraction["Extraction"]
    Validation["Validation"]
    HITL["HITL review"]
    Integration["Integration"]
    Feedback["Feedback loop"]

    Ingestion -->|document.received| Bus --> Orchestration
    Orchestration -->|activity| Classification
    Orchestration -->|activity| Extraction
    Orchestration -->|activity| Validation
    Validation -->|pass| Integration
    Validation -->|low confidence / fail| HITL
    HITL -->|resolved| Integration
    HITL -->|corrections| Feedback
    Feedback -.->|retrain, shadow-test, promote| Extraction
    Integration --> ERP["ERP / CRM (mocked)"]
```

Why this matters concretely: retries per step, the 4-hour human-review SLA, and saga
compensation ("if the ERP write succeeds but the CRM write fails, undo the first one")
are all *sequencing* concerns. Putting them in one Temporal workflow definition means a
document's entire life is readable in one place. See
[ADR-0005](../adr/0005-workflow-orchestration.md) and
[ADR-0004](../adr/0004-message-backbone.md).

---

## 3. The services, in the order a document meets them

### Ingestion — the front door and the trust boundary
Everything dangerous is handled here, before anything downstream touches the file:
- **Dedup** by content hash (same bytes seen before → don't reprocess).
- **Virus/malware scan** — rejects zip bombs and polyglot files (a file that is
  simultaneously a valid PDF *and* a valid executable).
- **Normalize** any input format into one canonical PDF.
- **Split** — one uploaded PDF might be a batch scan of five invoices or one 80-page
  contract. Splitting happens here so everything downstream deals with exactly one
  logical document.

Then it publishes `document.received`, which starts one Temporal workflow per logical
document. This is the *only* moment the bus drives the pipeline.

### Classification — "what kind of document is this?"
Returns a type (`invoice`) and a confidence. The important design detail: if confidence
is too low, or it's a type we have no schema for, it goes to a dedicated **"unclassified"
review queue** rather than guessing. Guessing a schema means extracting garbage, so
"I don't know" is a designed outcome, not an error.

### Extraction — read the fields off the page
OCR + data extraction, sitting behind an `Extractor` **interface**. Today that's a Claude
vision call; tomorrow it could be a fine-tuned LayoutLMv3 model or AWS Textract — and
callers never change ([ADR-0002](../adr/0002-extraction-engine.md)). Every field it
returns is a `{ value, confidence, provenance }` triple. *Provenance* means where on the
page the value came from (page number, bounding box) — that's what lets a reviewer see
the exact field highlighted on the source image.

### Validation — two gates, both must pass to skip the human
1. **Business rules** — a versioned rule DSL: required fields present, dates sane, line
   items sum to the total.
2. **Cross-reference** — call the ERP/CRM to confirm the PO exists, the vendor is known,
   and this isn't a duplicate invoice.

If either gate fails, *or* any field's confidence is below threshold, the document goes
to a human instead of straight through. Crucially, the thresholds and rules that make
this decision are themselves **versioned, shadow-tested config** — changing a threshold
moves your automation rate as much as swapping a model does, so it gets the same
governance ([ADR-0011](../adr/0011-thresholds-rules-governance.md)).

### HITL (Human-in-the-Loop) — the review queue
Reviewers correct or approve. Two mechanics matter:
- **SLA timers** — a task must be handled within (say) 4 hours or it escalates.
- **Claim/lease + optimistic lock** — so two reviewers can't grab and resolve the same
  task at once (the "two reviewers" race is handled at the data layer, not by hoping it
  doesn't happen).

Every reviewer action becomes a labeled example for the learning loop.

### Integration — write into the systems of record
One adapter per system (mock ERP/CRM for now, real SAP/Salesforce later, same
interface). Two properties are load-bearing: **idempotent writes** (a retried write
can't double-post an invoice) and an explicit, testable **canonical → vendor field
mapping** that lives here rather than being buried in adapter code
([ADR-0003](../adr/0003-erp-crm-mocking.md)).

### Feedback loop — how the system gets better
Corrections become training data; periodically the system retrains (or, in the MVP,
rebuilds its few-shot example bank), registers the new model, and **shadow-tests it
against held-out data before it's ever allowed to touch live decisions**. A model that
regresses is rejected automatically. See §5 for the subtlety that makes this honest.

---

## 4. The two flows every document takes

Read these as the same pipeline told two ways: the structure above, and the *timeline*
here.

### 4a. Straight-through processing (the machine handles it alone)

```mermaid
sequenceDiagram
    participant S as Submitter
    participant I as Ingestion
    participant O as Temporal
    participant E as Stages
    participant V as Validation
    participant ERP as ERP

    S->>I: upload
    I->>I: scan · dedup · split
    I->>O: start workflow (via bus)
    O->>E: classify + extract
    E-->>O: fields + confidence
    O->>V: validate
    V->>ERP: xref (PO / vendor)
    ERP-->>V: match found
    V-->>O: verdict = pass
    O->>ERP: write invoice (idempotent)
    ERP-->>O: 201 created
```

The top of this flow is uneventful, and that's the goal. Note that Validation calls
*out* to the ERP mid-flow — cross-referencing against the system of record is part of
validating, not a separate stage. The final write carries an idempotency key so a retry
can't post twice.

### 4b. Exception routing (a human is needed)

```mermaid
sequenceDiagram
    participant O as Temporal
    participant V as Validation
    participant H as HITL
    participant F as Feedback
    participant ERP as ERP

    O->>V: validate
    V-->>O: verdict = needs_review (vendor_name 0.62 < 0.85)
    O->>H: enqueue task (SLA 4h)
    H->>H: reviewer corrects / approves
    H->>F: correction (labeled example)
    H-->>O: resolved
    O->>ERP: write corrected (idempotent)
```

The thing to internalize: the review branch is **not a dead end or an error path — it's
a detour that rejoins the same write step** the happy path uses. Temporal simply waits
(holding the SLA timer) for the human. That waiting is exactly why a workflow engine
earns its keep here — you can't cleanly hold a multi-hour timer in a request/response
service.

Every document goes through exactly one of these two flows.

---

## 5. The subtle part: measuring accuracy honestly

Here's a trap that sinks naïve versions of this system. The only ground truth you ever
get is **reviewer corrections** — but reviewers only ever see *low-confidence*
documents. So:

- You have **no idea** how accurate your straight-through documents actually are —
  nobody ever checks them.
- Your training data is **biased toward hard cases**, because that's all corrections
  come from.

DocFlow fixes both with **blind-audit sampling**: a small random slice (say 2%) of
*high-confidence, straight-through* documents is sent to a reviewer purely to measure —
even though it already shipped to the ERP. That review yields two independent things:
(1) the reviewer *agreement* rate on that sample is your true straight-through accuracy —
the number you otherwise couldn't measure; and (2) if the reviewer catches an error in a
document that already shipped, it triggers the same correction path as any
post-integration error — the ERP record gets fixed, not just logged.

This is what lets the accuracy dashboard report a real number instead of a comforting
fiction. See [sequence-diagrams.md §4](sequence-diagrams.md).

---

## 6. The cross-cutting layers (true of every arrow above)

These don't appear as steps because they wrap *all* the steps.

### Idempotency — safe to retry, everywhere
Because the bus delivers at-least-once and Temporal retries activities, **every stage is
idempotent** on a deterministic key, not just the final ERP write. A retried extraction
returns its cached result instead of re-calling (and re-billing) the model. Validation is
the one exception that proves the rule: it depends on *external mutable* ERP state, so
its result is only cached within a single workflow run — a deliberate re-validation
after the ERP changes is correctly treated as new work
([ADR-0009](../adr/0009-pipeline-idempotency.md)).

### Audit — provable after the fact
Every state transition emits an append-only, **hash-chained** audit event: each event's
hash includes the previous event's hash, so altering any past record breaks the chain
and is detectable. The hash covers *all* immutable fields (including who did it and what
it was), not just the payload — otherwise the fields most worth tampering with would be
unprotected ([ADR-0008](../adr/0008-audit-log-tamper-evidence.md)).

### Security & tenancy — enforced by the database, not by discipline
Users authenticate with OIDC/JWT; services talk to each other with short-lived tokens.
Tenant isolation is enforced by **Postgres Row-Level Security**, so a single forgotten
`WHERE tenant_id` clause in application code can't leak one tenant's documents to another
— the database refuses ([ADR-0012](../adr/0012-tenancy-and-auth.md)).

### Erasure without breaking the audit chain
GDPR "delete my data" conflicts with an immutable audit log. DocFlow resolves this with
**crypto-shredding**: personal data is stored encrypted with a per-document key, and
erasure destroys the key. The ciphertext and its audit hashes remain (chain intact) but
the plaintext is gone forever ([ADR-0010](../adr/0010-erasure-crypto-shredding.md)).

### An honest note on the LLM boundary
Sending a document image to a third-party model is a real trust extension. You *cannot*
redact PII from the image before extraction — the model has to read the fields. So the
honest controls are the provider's zero-retention terms, regional endpoints, and
redacting PII from *logs and derivatives*; if a tenant genuinely can't send raw content
out, the answer is a self-hosted model, not a redaction claim that doesn't hold
([ADR-0002](../adr/0002-extraction-engine.md)).

---

## 7. One-sentence summary

**Temporal sequences everything; every extracted field carries a confidence; low
confidence and rule failures detour to humans; human corrections feed a shadow-tested
retraining loop; blind-audit sampling keeps the accuracy numbers honest; and
pipeline-wide idempotency plus a hash-chained audit log mean nothing double-posts and
everything is provable afterwards.**

---

## 8. What this is not (scope honesty)

- The ERP/CRM systems are **mocked**, behind the real adapter interface — DocFlow
  integrates with systems of record, it doesn't replace them.
- The OCR/extraction model is **used, not built** — Claude vision for the MVP, swappable
  for a fine-tuned model.
- The MVP runs on **one host via Docker Compose**. Kubernetes/Kafka/multi-region are the
  documented production path, deliberately deferred behind interfaces so none of the MVP
  work is wasted ([ADR-0001](../adr/0001-deployment-target.md)).
- Enterprise NFR targets (10k docs/hour, 99.9% availability, SOC2) are stated as *design
  targets*, distinct from what the local MVP will actually be measured against in
  Phase 3 ([nfr.md](nfr.md)).
