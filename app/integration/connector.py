"""Write-side connector interface for downstream systems (architecture: Integration Layer).

The Integration Layer depends on this interface, never on a concrete connector, so a real
SAP/Salesforce adapter swaps in without touching the service. Writes are idempotent on
``idempotency_key``; a repeat write returns the existing reference (``idempotent_replay``)
rather than posting twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class TransientConnectorError(Exception):
    """A retryable failure (timeout, 5xx, rate-limit). Non-transient errors should raise
    a different exception so they aren't retried."""


@dataclass(frozen=True)
class WriteResult:
    reference_id: str
    target: str
    idempotent_replay: bool = False


class IntegrationConnector(Protocol):
    def post(
        self, *, target: str, idempotency_key: str, key_fields: dict, payload: dict
    ) -> WriteResult:
        """Write a record to the downstream system. ``key_fields`` carries the identity
        fields the system needs (e.g. vendor + invoice number); ``payload`` is the
        already-mapped, target-shaped record."""
        ...
