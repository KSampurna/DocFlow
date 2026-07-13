# Performance Report

Reproduce with `python -m tools.loadtest --n 500`. Numbers below are one measured run.

## Measured (stub backends, single host)

| Metric | Value |
|---|---|
| Documents | 500 |
| Wall time | 62.1 s |
| Throughput | 8.1 docs/s ≈ **~29,000 docs/hour** |
| Latency p50 | 98.7 ms |
| Latency p95 | 266.7 ms |
| Latency p99 | 295.1 ms |
| Latency max | 496.4 ms |

Measured in-process via the TestClient (full pipeline: ingest → classify → extract →
validate → route/integrate → audit), SQLite + local blob store, stub classifier/extractor.

## What this does and doesn't tell us

- **It measures pipeline overhead**, not model latency. With the stub backends there's no
  LLM call or network, so ~29k docs/hour is an *upper bound* on what the orchestration,
  DB writes, hashing, and validation cost — comfortably above both the MVP NFR target
  (300–500 docs/hour) and the enterprise design target (10k docs/hour).
- **The real bottleneck is the extractor.** With the Claude backend, throughput is bound
  by API latency and rate limits, and per-doc latency is dominated by the model call —
  which is exactly why the NFR table separates the MVP-measured column from the design
  target, and why extraction sits behind a swappable interface (ADR-0002).
- **Single-process, synchronous.** Documents are processed inline in the request. The
  path to the 10k docs/hour design target is horizontal scaling of the stateless
  services + async extraction, not a faster single process.

## Interpretation vs. NFR targets

| NFR (design) | This run (stub) | Verdict |
|---|---|---|
| Throughput 10k docs/hour | ~29k docs/hour | Pipeline overhead is not the constraint |
| Latency p95 < 30s (ingest→classified) | p95 267 ms end-to-end | Well within, stub-bound |

The honest headline: **the framework is fast; the model will be the cost.** These numbers
validate that DocFlow's own machinery isn't the bottleneck, and give a clean baseline to
compare the LLM backend against.
