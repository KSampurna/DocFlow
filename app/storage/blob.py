"""Blob storage abstraction.

Raw uploaded bytes are immutable once stored. The ``BlobStore`` interface is what
ingestion depends on; ``LocalBlobStore`` is the Milestone 1 implementation writing to
the local filesystem. An S3/MinIO-backed store is a drop-in replacement (ADR-0006):
because callers only ever use this interface, swapping it is a config change, not a
code change.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol


class BlobStore(Protocol):
    def put(self, key: str, data: bytes) -> str:
        """Store ``data`` under ``key`` and return a URI locating it. Overwrites are
        not expected — keys are content-addressed by the caller."""
        ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...


class LocalBlobStore:
    """Filesystem-backed blob store rooted at a directory."""

    def __init__(self, root: str) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        # Keys may contain '/' to namespace by tenant/document; keep them inside root.
        safe = key.lstrip("/")
        path = (self._root / safe).resolve()
        root = self._root.resolve()
        if os.path.commonpath([str(path), str(root)]) != str(root):
            raise ValueError(f"blob key escapes store root: {key!r}")
        return path

    def put(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path.as_uri()

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()
