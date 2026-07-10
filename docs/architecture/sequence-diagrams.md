# Sequence Diagrams

## 1. Happy-path straight-through processing (STP)

Document passes classification, extraction, and validation with no human touch.

> Diagrams are drawn at the logical level: `I->>O: start workflow` is mediated by the
> bus (`document.received` → workflow start), and `->>Aud` writes go through the
> observability/audit fan-out described in
> [high-level-architecture.md](high-level-architecture.md). The bus and audit hops are
> elided here to keep the pipeline legible, not because services call each other
> directly.

```mermaid
sequenceDiagram
    participant S as Submitter
    participant I as Ingestion Service
    participant O as Orchestration (Temporal)
    participant C as Classification Service
    participant E as Extraction Service
    participant V as Validation Engine
    participant Int as Integration Layer
    participant ERP as ERP (mocked)
    participant Aud as Audit Log

    S->>I: Upload document
    I->>I: dedup check, virus scan, normalize
    I->>Aud: document.received
    I->>O: start workflow(document_id)
    O->>C: classify(document_id)
    C-->>O: doc_type=invoice, confidence=0.96
    Note over O: if confidence < threshold or no known schema,\nroute to "unclassified" review queue instead (see diagram 2 variant)
    O->>Aud: document.classified
    O->>E: extract(document_id, doc_type)
    E-->>O: extraction record (all fields, confidences)
    O->>Aud: document.extracted
    O->>V: validate(document_id, extraction)
    V->>Int: xref check (PO match, vendor master, dup check)
    Int->>ERP: lookup PO / vendor
    ERP-->>Int: match found
    Int-->>V: xref pass
    V-->>O: verdict=pass (rules pass, confidence above threshold)
    O->>Aud: document.validated
    O->>Int: write(document_id, extraction) [idempotency_key=document_id]
    Int->>ERP: post invoice
    ERP-->>Int: 201 created
    Int-->>O: integration complete
    O->>Aud: document.integrated
    O-->>I: workflow complete
```

## 2. Exception routing (validation failure / low confidence → HITL)

```mermaid
sequenceDiagram
    participant O as Orchestration (Temporal)
    participant V as Validation Engine
    participant H as HITL Service
    participant R as Reviewer
    participant F as Feedback Loop
    participant Int as Integration Layer
    participant Aud as Audit Log

    O->>V: validate(document_id, extraction)
    V-->>O: verdict=needs_review (vendor_name confidence 0.62 < threshold 0.85)
    O->>Aud: document.validation_failed(reason=low_confidence)
    O->>H: enqueue task(document_id, reason, sla_due_at=+4h)
    H-->>R: task appears in reviewer queue
    R->>H: open task, view side-by-side (source doc + extracted fields)
    alt reviewer corrects a field
        R->>H: submit correction(vendor_name = "Acme Supply Co.")
        H->>F: emit correction record
        F->>F: persist as labeled example
        H->>O: resume workflow(resolution=corrected)
    else reviewer approves as-is
        R->>H: approve(document_id)
        H->>O: resume workflow(resolution=approved_as_is)
    else SLA breached before any reviewer acts
        H->>H: sla_due_at passed, no assignment
        H->>H: escalate(reassign to senior queue, notify admin)
        H->>Aud: hitl.sla_breached
    end
    O->>Aud: document.review_resolved
    O->>Int: write(document_id, corrected_extraction)
    Int-->>O: integration complete
    O->>Aud: document.integrated
```

### 2a. Reviewer task claim (concurrency safety)

Two reviewers must never resolve the same task. Claiming uses a lease + optimistic lock
([data-model.md](data-model.md)):

```mermaid
sequenceDiagram
    participant R1 as Reviewer A
    participant R2 as Reviewer B
    participant H as HITL Service

    R1->>H: claim(task_id, row_version=5)
    H->>H: CAS: set lease_holder=A, lease_expires=+15m, row_version=6 WHERE row_version=5
    H-->>R1: claim granted
    R2->>H: claim(task_id, row_version=5)
    H->>H: CAS fails (row_version now 6)
    H-->>R2: already claimed by another reviewer
    Note over H: if A's lease_expires passes with no resolution,\nlease is released and task returns to the queue
```

## 3. Model retraining trigger

```mermaid
sequenceDiagram
    participant F as Feedback Loop
    participant DS as Dataset Builder
    participant Train as Retrain/Reindex Job
    participant Reg as Model Registry
    participant Shadow as Shadow Evaluator
    participant Admin as Admin
    participant Live as Live Extraction Service

    Note over F: corrections accumulate over time (per doc_type)
    F->>F: threshold crossed (e.g. 200 new corrections OR weekly cadence)
    F->>DS: build retrain dataset(doc_type)
    DS-->>F: golden + corrected examples, held-out eval split
    F->>Train: trigger retrain/re-tune(doc_type, dataset)
    Note over Train: MVP: rebuild few-shot example bank + prompt update.\nLater: fine-tune LayoutLMv3/Donut on accumulated corrections.
    Train-->>Reg: register model_version(status=shadow)
    Reg->>Shadow: run shadow eval (held-out set + live traffic mirror, no write-back)
    Shadow-->>Reg: metrics (F1 per field, calibration check)
    alt metrics meet promotion gate (no regression vs active version)
        Admin->>Reg: approve promotion
        Reg->>Live: swap active model_version (canary % or full cutover)
        Reg->>Reg: mark previous version status=retired
    else metrics regress
        Reg->>Reg: mark shadow version status=retired (rejected)
        Reg-->>Admin: notify rejection + metrics diff
    end
```

## 4. Blind-audit sampling (unbiased STP accuracy)

STP documents are never reviewed, so their accuracy is otherwise invisible, and training
only on corrections biases toward hard cases. Temporal samples a small % of
high-confidence STP docs to review purely for measurement.

```mermaid
sequenceDiagram
    participant O as Orchestration (Temporal)
    participant V as Validation Engine
    participant H as HITL Service
    participant R as Reviewer
    participant F as Feedback Loop
    participant Int as Integration Layer
    participant Aud as Audit Log

    O->>V: validate(document_id, extraction)
    V-->>O: verdict=pass (would go straight through)
    alt sampled for blind audit (e.g. 2% of STP docs)
        O->>Int: write(document_id, extraction)  %% still integrates normally
        O->>H: enqueue task(reason=blind_audit)   %% in parallel, for measurement
        R->>H: review; record whether any field was wrong
        H->>F: emit measurement (agreement / correction)
        Note over F: agreement rate on this sample = unbiased true STP accuracy;\nsample also feeds a representative slice into the retrain set
        opt reviewer found an error in an already-integrated doc
            H->>O: signal correction on integrated document
            O->>Int: compensating update / correction write (same path as post-integration error)
            O->>Aud: document.corrected_post_integration
        end
    else not sampled
        O->>Int: write(document_id, extraction)
    end
```

Blind audit is not purely passive: because the document was already written downstream,
a discovered error triggers the **same compensation/correction path as any other
post-integration error** — the ERP record is fixed, not just logged. The measurement
signal and the correction are independent outcomes of the same review.
