# System Context

DocFlow sits between document sources (people and systems that produce paperwork) and
the enterprise systems of record that need clean, validated data. It does not own
those systems of record — it reads from and writes to them through adapters.

## Actors

| Actor | Role | Trust level |
|---|---|---|
| **Submitter** | External or internal party dropping documents in (AP clerk emailing an invoice, supplier uploading a PO ack, warehouse scanning a manifest) | Untrusted input source — content is never assumed safe |
| **Reviewer** | Internal staff resolving exceptions in the HITL queue | Authenticated, tenant-scoped, RBAC: read/write own queue only |
| **Admin** | Configures rules, thresholds, connectors; watches dashboards; approves model promotions | Authenticated, elevated RBAC, all actions audited |
| **Downstream system owner** | Owns the ERP/CRM/master-data system DocFlow writes into | Not a DocFlow user — DocFlow is a client of their API |

## External systems

| System | Direction | Notes |
|---|---|---|
| Email (IMAP/Graph API) | Inbound channel | Attachments + body treated as untrusted; scanned before parsing |
| SFTP | Inbound channel | Polled drop folder, moved to `processed/` or `quarantine/` after pickup |
| Scanner / MFP | Inbound channel | Delivers via SFTP or watched folder in practice; no direct device protocol in scope |
| Cloud storage (S3 / GDrive) | Inbound channel | Event-notified (S3 EventBridge) or polled |
| API upload | Inbound channel | Direct authenticated REST upload; the only channel built in Milestone 1 |
| ERP (SAP/Oracle — **mocked**) | Outbound + lookup | Cross-validation (PO match, vendor master) and final write-back |
| CRM (Salesforce/Dynamics — **mocked**) | Outbound + lookup | Account/contact validation, case creation |
| Model provider (Claude API) | Outbound | Extraction/classification calls; PII exposure boundary — see ADR-0002 |

**Explicit non-goal:** DocFlow does not implement SAP/Oracle/Salesforce/Dynamics. It
integrates via their APIs (or a realistic mock of one) through the Integration Layer's
adapter interface. See [ADR-0003](../adr/0003-erp-crm-mocking.md) for what a real
connector would additionally require.

## Trust boundaries

```mermaid
flowchart TB
    subgraph Untrusted["Untrusted zone (internet / external parties)"]
        Submitter["Submitter\n(email / SFTP / scan / upload)"]
        CloudStore["Cloud storage\n(S3 / GDrive)"]
    end

    subgraph DMZ["Ingress boundary"]
        Gateway["API Gateway / Ingestion edge\n(auth, virus scan, format sniff)"]
    end

    subgraph Internal["DocFlow trusted zone (internal network)"]
        Core["Classification -> Extraction -> Validation\n-> HITL -> Feedback -> Orchestration"]
        Dash["Admin / Reviewer Dashboard"]
        Reviewer["Reviewer"]
        Admin["Admin"]
    end

    subgraph ThirdParty["Third-party trust boundary (outbound)"]
        LLM["Claude API\n(extraction/classification)"]
    end

    subgraph EnterpriseNet["Enterprise systems boundary"]
        ERP["ERP (mocked)"]
        CRM["CRM (mocked)"]
    end

    Submitter -->|untrusted bytes| Gateway
    CloudStore -->|untrusted bytes| Gateway
    Gateway -->|quarantined until scanned| Core
    Core <-->|document content leaves trust boundary| LLM
    Core <-->|API calls, idempotent writes| ERP
    Core <-->|API calls, idempotent writes| CRM
    Reviewer --> Dash --> Core
    Admin --> Dash
```

Key boundary decisions:

- **Ingress boundary**: nothing crosses from `Untrusted` into `Internal` without virus
  scanning, format normalization, and content-hash dedup happening first (Ingestion
  Service). Malformed/oversized/archive-bomb files are quarantined, not parsed.
- **Third-party boundary**: sending document content/images to the Claude API is a
  deliberate trust extension outside the internal network. Field-level PII redaction
  policy and data-processing terms are handled at this boundary (see ADR-0002,
  Security/Identity section of [high-level-architecture.md](high-level-architecture.md)).
- **Enterprise systems boundary**: DocFlow never writes directly to ERP/CRM tables. All
  writes go through the vendor's API with idempotency keys, so a retried write can't
  double-post a transaction.
- **Multi-tenant note**: if DocFlow ever serves more than one enterprise, tenant_id is
  enforced at every boundary crossing (gateway, queue message, DB row, reviewer queue) —
  not just at the UI layer. Single-tenant for the MVP; the schema carries `tenant_id`
  from day one so this isn't a later migration.
