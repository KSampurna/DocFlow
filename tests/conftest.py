"""Shared pytest fixtures.

Each test gets an isolated SQLite database and a temp blob directory, so tests never
touch each other's state and no external services are required.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy.orm import Session

from app import db as db_module
from app.config import Settings
from app.storage.blob import LocalBlobStore


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        blob_root=str(tmp_path / "blobs"),
        classifier_backend="stub",
    )


@pytest.fixture
def db_session(settings: Settings) -> Iterator[Session]:
    from app.erp import seed_erp

    db_module.init_engine(settings.database_url)
    db_module.create_all()
    session = db_module._SessionLocal()  # type: ignore[misc]
    seed_erp(session)  # mock ERP has seeded vendors/POs/invoices for cross-reference
    session.commit()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture
def blob_store(settings: Settings) -> LocalBlobStore:
    return LocalBlobStore(settings.blob_root)


@pytest.fixture
def client(settings: Settings, monkeypatch) -> Iterator["object"]:
    """A FastAPI TestClient wired to the isolated settings + database."""
    from fastapi.testclient import TestClient

    from app.config import get_settings

    # Point the app's settings + engine at the test's isolated resources.
    monkeypatch.setattr("app.config._settings", settings, raising=False)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    db_module.init_engine(settings.database_url)
    db_module.create_all()

    from app.main import app

    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ---- sample documents -------------------------------------------------------------

INVOICE_TEXT = (
    b"INVOICE\n"
    b"Vendor: Acme Supply Co\n"
    b"Invoice Number: INV-20458\n"
    b"Invoice Date: 2026-06-15\n"
    b"Bill To: Globex Corp\n"
    b"Subtotal: 4000.00\n"
    b"Tax: 521.00\n"
    b"Total Due: 4521.00\n"
    b"Currency: USD\n"
    b"Remit payment within 30 days.\n"
)
PURCHASE_ORDER_TEXT = (
    b"PURCHASE ORDER\n"
    b"PO Number: PO-99812\n"
    b"Buyer: Globex\n"
    b"Supplier: Acme Supply Co\n"
    b"Order Date: 2026-07-01\n"
    b"Ship To: 42 Industrial Way\n"
    b"Total: 12500.00\n"
    b"Requisition approved.\n"
)
MANIFEST_TEXT = (
    b"SHIPPING MANIFEST\n"
    b"Bill of Lading: BOL-55231\n"
    b"Carrier: FastFreight\n"
    b"Tracking: 1Z999AA10123456784\n"
    b"Container: MSKU7654321\n"
    b"Gross Weight: 1200 kg\n"
    b"Ship Date: 2026-07-05\n"
    b"Packing list attached.\n"
)
UNKNOWN_TEXT = b"Dear team, please find attached the quarterly newsletter and holiday schedule.\n"


@pytest.fixture
def sample_docs() -> dict[str, bytes]:
    return {
        "invoice": INVOICE_TEXT,
        "purchase_order": PURCHASE_ORDER_TEXT,
        "shipping_manifest": MANIFEST_TEXT,
        "unknown": UNKNOWN_TEXT,
    }
