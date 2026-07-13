"""Append-only, hash-chained audit logger (ADR-0008).

Every state transition worth recording goes through ``AuditLogger.log``, which chains the
new event to the previous one by hash. ``verify_chain`` recomputes the whole chain and
reports the first event where the stored hash no longer matches — which is how tampering
(a changed actor, payload, or timestamp) or a broken link is detected.

The hash covers *all* immutable fields, not just the payload, so the fields most worth
forging (who did it, what it was) are protected. This is the single write path for audit
rows, so the chaining invariant can't be bypassed by some other service inserting
directly.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent

_GENESIS = "GENESIS"


def _iso_utc(dt: datetime) -> str:
    # Normalize to UTC before formatting so the hash is stable across a DB round-trip
    # (SQLite returns naive datetimes; we treat stored times as UTC).
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _canonical(event_id: str, document_id: str | None, event_type: str, actor: str, payload: dict, occurred_at: datetime) -> str:
    return json.dumps(
        {
            "event_id": event_id,
            "document_id": document_id,
            "event_type": event_type,
            "actor": actor,
            "payload": payload,
            "occurred_at": _iso_utc(occurred_at),
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _hash(prev_hash: str, canonical: str) -> str:
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ChainStatus:
    ok: bool
    length: int
    broken_at_seq: int | None = None
    reason: str | None = None


class AuditLogger:
    def __init__(self, session: Session) -> None:
        self._session = session

    def log(
        self, *, event_type: str, actor: str = "system", payload: dict | None = None, document_id: str | None = None
    ) -> AuditEvent:
        payload = payload or {}
        occurred_at = datetime.now(timezone.utc)
        event_id = uuid.uuid4().hex

        last = self._session.scalars(select(AuditEvent).order_by(AuditEvent.seq.desc())).first()
        prev_hash = last.event_hash if last is not None else _GENESIS

        canonical = _canonical(event_id, document_id, event_type, actor, payload, occurred_at)
        event = AuditEvent(
            event_id=event_id,
            document_id=document_id,
            event_type=event_type,
            actor=actor,
            payload=payload,
            occurred_at=occurred_at,
            prev_event_hash=prev_hash,
            event_hash=_hash(prev_hash, canonical),
        )
        self._session.add(event)
        self._session.flush()
        return event

    def verify_chain(self) -> ChainStatus:
        events = list(self._session.scalars(select(AuditEvent).order_by(AuditEvent.seq.asc())))
        prev_hash = _GENESIS
        for event in events:
            canonical = _canonical(
                event.event_id, event.document_id, event.event_type, event.actor, event.payload, event.occurred_at
            )
            # Linkage: this event must point at the actual previous event's hash.
            if event.prev_event_hash != prev_hash:
                return ChainStatus(False, len(events), event.seq, "broken linkage (deleted/reordered event)")
            # Integrity: recomputing must reproduce the stored hash.
            if _hash(event.prev_event_hash, canonical) != event.event_hash:
                return ChainStatus(False, len(events), event.seq, "tampered event (field changed)")
            prev_hash = event.event_hash
        return ChainStatus(True, len(events), None, None)
