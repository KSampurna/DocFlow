"""Application configuration.

Values come from environment variables (or a local ``.env``). Everything has a
development-friendly default so the app runs with zero configuration; production
deployments override via the environment.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DOCFLOW_", extra="ignore")

    # --- Storage -----------------------------------------------------------------
    # SQLAlchemy URL. Default is a local SQLite file so the app runs with no Postgres.
    # docker-compose overrides this to point at Postgres.
    database_url: str = "sqlite:///./docflow.db"

    # Local blob store root (the S3/MinIO-backed store is a later swap; see
    # app/storage/blob.py). Raw uploaded bytes are written here.
    blob_root: str = "./_blobstore"

    # --- Classification ----------------------------------------------------------
    # "stub"   -> deterministic keyword classifier (no API calls; used in tests/dev)
    # "claude" -> Claude vision/text classifier (requires DOCFLOW_ANTHROPIC_API_KEY)
    classifier_backend: str = "stub"
    anthropic_api_key: str = ""
    classifier_model: str = "claude-sonnet-5"

    # --- Extraction --------------------------------------------------------------
    # "stub"   -> deterministic rule-based extractor (no API calls; used in tests/dev)
    # "claude" -> Claude extractor (requires DOCFLOW_ANTHROPIC_API_KEY)
    extractor_backend: str = "stub"
    extractor_model: str = "claude-sonnet-5"

    # Below this confidence, classification is treated as "unclassified" and the
    # document is flagged for review rather than assigned a type (see ADR — unknown
    # / low-confidence handling in high-level-architecture.md).
    classification_min_confidence: float = 0.60

    # --- Ingestion limits --------------------------------------------------------
    max_upload_bytes: int = 25 * 1024 * 1024  # 25 MiB
    # Single-tenant MVP: every document is attributed to this tenant. The column
    # exists from day one so multi-tenancy is a data change, not a migration.
    default_tenant_id: str = "00000000-0000-0000-0000-000000000000"

    # --- HITL review -------------------------------------------------------------
    # Standard SLA for a review task, and how long a reviewer's claim lease holds
    # before it's released for reassignment.
    hitl_sla_hours: float = 4.0
    hitl_lease_minutes: float = 15.0

    # --- Feedback / active learning ----------------------------------------------
    # Retraining is suggested once this many corrections accumulate for a doc type.
    feedback_retrain_threshold: int = 5
    # A candidate must not regress the active model's F1 by more than this (0 = strict
    # no-regression gate; positive requires an improvement to promote).
    promotion_min_f1_delta: float = 0.0

    # --- Integration -------------------------------------------------------------
    # Write retries on transient downstream failure, then dead-letter.
    integration_max_attempts: int = 3
    # Exponential backoff base (seconds). 0 = no sleep (default; keeps the sync path
    # non-blocking). Production sets a real value.
    integration_backoff_seconds: float = 0.0
    # Chaos knob: make the mock ERP fail this many writes before succeeding.
    integration_fail_times: int = 0


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
