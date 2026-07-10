# Milestone 1 — Ingestion + Classification MVP

**Status:** complete. 18 tests passing; live server verified end-to-end.

## Scope delivered

| Capability | Where |
|---|---|
| Single-channel intake (API upload) | `app/main.py` `POST /documents` |
| Input validation (empty / oversized / unsupported type) | `app/services/ingestion.py` |
| Content-hash dedup (per tenant) | `app/services/ingestion.py`, unique constraint in `app/models.py` |
| Immutable raw storage | `app/storage/blob.py` (`LocalBlobStore`) |
| Metadata record | `app/models.py` (`Document`) + `app/storage/repository.py` |
| Classify 3 doc types | `app/classifiers/`, `app/doctypes.py` |
| Low-confidence → unclassified | `app/services/ingestion.py` (threshold from settings) |

Three document types are supported: `invoice`, `purchase_order`, `shipping_manifest`.

## How it maps to the architecture

Milestone 1 is a **modular monolith**: each module maps to a service in
[high-level-architecture.md](../architecture/high-level-architecture.md) and can be
extracted later without changing its interface.

- **Ingestion Service** → `app/services/ingestion.py`
- **Classification Service** → `app/classifiers/` behind the `DocumentClassifier`
  interface ([ADR-0002](../adr/0002-extraction-engine.md)). `stub` backend (deterministic,
  used by tests) and `claude` backend (production-intent) are interchangeable via config.
- **Storage** → `LocalBlobStore` (S3/MinIO swap per [ADR-0006](../adr/0006-storage-layer.md))
  and Postgres/SQLite via SQLAlchemy.

## Deliberately deferred (named, not silently skipped)

- Virus scan, format normalization, document splitting — extension points marked in
  `ingestion.py`.
- Temporal orchestration — classification runs inline in the monolith for now; it
  becomes a workflow activity in a later milestone ([ADR-0005](../adr/0005-workflow-orchestration.md)).
- Per-document encryption / crypto-shredding, RLS tenancy — later security milestone
  (columns/threading in place; enforcement not yet).
- Real OCR — the stub reads text bytes; the Claude backend handles real PDFs/images.

## Running it

```bash
# install (Python 3.11+)
python -m venv .venv && ./.venv/Scripts/pip install -e ".[dev]"

# tests (no services or API key needed — uses the stub classifier + SQLite)
./.venv/Scripts/python -m pytest

# run the API (defaults: SQLite + local blob dir + stub classifier)
./.venv/Scripts/python -m uvicorn app.main:app --reload
# -> http://127.0.0.1:8000/docs

# with Postgres + MinIO
docker compose up
```

To classify with Claude instead of the stub:
`DOCFLOW_CLASSIFIER_BACKEND=claude DOCFLOW_ANTHROPIC_API_KEY=sk-ant-...`

## Verified behavior (live server)

| Input | Result |
|---|---|
| Invoice text | `201`, `doc_type=invoice`, `status=classified` |
| Same bytes again | `201`, same `document_id`, `duplicate=true`, no new row |
| Unrecognized text | `201`, `doc_type=null`, `status=unclassified` |
| `text/html` upload | `422`, `code=unsupported_content_type` |

## Testing (Phase 3 pairing for this milestone)

`tests/` covers: stub classifier per type + unknown + filename signal
(`test_classification_stub.py`); ingestion hashing/dedup/validation/storage
(`test_ingestion.py`); and end-to-end upload/dedup/unclassified/reject/404 through the
API (`test_api_upload.py`). Each test runs on an isolated SQLite DB + temp blob dir.
