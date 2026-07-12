"""Database engine and session management."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def _make_engine(database_url: str):
    # check_same_thread=False is required only for SQLite when used across threads
    # (FastAPI's threadpool); it is ignored by other drivers.
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def init_engine(database_url: str | None = None):
    """Initialize (or reinitialize) the engine and session factory.

    Tests call this with an isolated database URL. Passing ``None`` uses settings.
    """
    global _engine, _SessionLocal
    url = database_url or get_settings().database_url
    _engine = _make_engine(url)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False, future=True)
    return _engine


def get_engine():
    if _engine is None:
        init_engine()
    return _engine


def create_all() -> None:
    """Create tables. MVP convenience in place of a migration tool (Alembic later)."""
    # Import models so they register on the metadata before create_all.
    from app import models  # noqa: F401
    from app.erp import models as erp_models  # noqa: F401

    Base.metadata.create_all(bind=get_engine())


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a scoped session with commit/rollback handling."""
    if _SessionLocal is None:
        init_engine()
    assert _SessionLocal is not None
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
