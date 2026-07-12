"""Loader for versioned per-doc-type extraction schemas (data-model.md §2, ADR-0007).

Schemas live as JSON Schema files under ``app/doc_schemas/<doc_type>/v<N>.schema.json``.
A document is always extracted against a specific schema *version*, which is recorded on
the extraction record and never rewritten — old records keep parsing under their
original version.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_SCHEMA_ROOT = Path(__file__).resolve().parent.parent / "doc_schemas"
_VERSION_RE = re.compile(r"^v(\d+)\.schema\.json$")


@dataclass(frozen=True)
class DocSchema:
    doc_type: str
    version: str  # e.g. "invoice.v1"
    properties: dict[str, dict]
    required: tuple[str, ...]

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(self.properties.keys())

    def field_type(self, name: str) -> str:
        return self.properties.get(name, {}).get("type", "string")


class SchemaNotFoundError(Exception):
    pass


def _latest_version_file(doc_type: str) -> Path:
    type_dir = _SCHEMA_ROOT / doc_type
    if not type_dir.is_dir():
        raise SchemaNotFoundError(f"no schema directory for doc type {doc_type!r}")
    best: tuple[int, Path] | None = None
    for path in type_dir.iterdir():
        m = _VERSION_RE.match(path.name)
        if m:
            n = int(m.group(1))
            if best is None or n > best[0]:
                best = (n, path)
    if best is None:
        raise SchemaNotFoundError(f"no schema versions found for doc type {doc_type!r}")
    return best[1]


@lru_cache(maxsize=None)
def get_schema(doc_type: str) -> DocSchema:
    """Return the latest schema version for a doc type (cached)."""
    path = _latest_version_file(doc_type)
    data = json.loads(path.read_text(encoding="utf-8"))
    version = data.get("$id") or f"{doc_type}.{path.stem.split('.')[0]}"
    return DocSchema(
        doc_type=doc_type,
        version=version,
        properties=data.get("properties", {}),
        required=tuple(data.get("required", [])),
    )
