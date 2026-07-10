"""DocFlow — Intelligent Document Processing platform.

Milestone 1 is built as a modular monolith: each module under ``app`` maps to one of
the services described in ``docs/architecture/high-level-architecture.md`` (ingestion,
classification, storage). They are split by module now and can be extracted into
independently deployed services later without changing their interfaces.
"""

__version__ = "0.1.0"
