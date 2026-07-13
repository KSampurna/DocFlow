"""Load / performance harness.

Processes N synthetic documents through the full pipeline (in-process, via the
TestClient) and reports throughput and latency percentiles. Run:

    python -m tools.loadtest --n 500

The numbers reflect the stub backends (no LLM/network) on one host — an upper bound on
pipeline overhead. The Claude backend would be bound by API latency/rate-limits (see the
NFR table's MVP-vs-design columns).
"""

from __future__ import annotations

import argparse
import tempfile
import time
import uuid
from pathlib import Path


def _invoice(i: int) -> bytes:
    return (
        f"INVOICE\nVendor: Acme Supply Co\nInvoice Number: INV-LOAD-{i}\n"
        f"Invoice Date: 2026-01-05\nSubtotal: 100.00\nTax: 9.00\nTotal Due: 109.00\nCurrency: USD\n"
    ).encode()


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round(p / 100 * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def run_load(n: int) -> dict:
    # Isolated DB + blob dir so a load run doesn't touch dev state.
    from app import db as dbm
    from app.config import Settings, get_settings

    tmp = Path(tempfile.mkdtemp())
    settings = Settings(database_url=f"sqlite:///{tmp/'load.db'}", blob_root=str(tmp / "blobs"))

    import app.config as cfg
    cfg._settings = settings
    dbm.init_engine(settings.database_url)
    dbm.create_all()

    from fastapi.testclient import TestClient

    from app.main import app

    app.dependency_overrides[get_settings] = lambda: settings
    latencies: list[float] = []
    with TestClient(app) as client:
        start = time.perf_counter()
        for i in range(n):
            body = _invoice(i)
            t0 = time.perf_counter()
            resp = client.post("/documents", files={"file": (f"inv-{i}.txt", body, "text/plain")})
            latencies.append((time.perf_counter() - t0) * 1000)  # ms
            assert resp.status_code == 201, resp.text
        wall = time.perf_counter() - start
    app.dependency_overrides.clear()

    latencies.sort()
    return {
        "n": n,
        "wall_seconds": round(wall, 3),
        "throughput_docs_per_sec": round(n / wall, 1) if wall else None,
        "throughput_docs_per_hour": int(n / wall * 3600) if wall else None,
        "latency_ms": {
            "p50": round(_percentile(latencies, 50), 2),
            "p95": round(_percentile(latencies, 95), 2),
            "p99": round(_percentile(latencies, 99), 2),
            "max": round(latencies[-1], 2),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=500)
    args = parser.parse_args()
    stats = run_load(args.n)
    import json

    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
