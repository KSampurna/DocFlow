"""Integration layer — idempotent write-back to downstream systems (Milestone 6)."""

from __future__ import annotations

from app.integration.connector import (
    IntegrationConnector,
    TransientConnectorError,
    WriteResult,
)
from app.integration.service import IntegrationError, IntegrationOutcome, IntegrationService

__all__ = [
    "IntegrationConnector",
    "IntegrationError",
    "IntegrationOutcome",
    "IntegrationService",
    "TransientConnectorError",
    "WriteResult",
]
