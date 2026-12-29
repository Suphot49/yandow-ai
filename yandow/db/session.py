"""
Database Engine & Session Management for YANDOW AI (ญาณดาว).

Reads `DATABASE_URL` from environment (Supabase PostgreSQL in production),
defaulting to a local SQLite database (`yandow/data/yandow_dev.sqlite`) for
zero-config local development.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from yandow.db.models import Base

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[1] / "data" / "yandow_dev.sqlite"


def get_database_url(database_url: Optional[str] = None) -> str:
    url = database_url or os.getenv("DATABASE_URL")
    if url:
        # Normalize Heroku/Supabase postgres:// scheme to postgresql+psycopg:// or postgresql://
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)
        return url
    DEFAULT_SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_SQLITE_PATH}"


def create_db_engine(database_url: Optional[str] = None) -> Engine:
    url = get_database_url(database_url)
    if url.startswith("sqlite"):
        connect_args: dict = {"check_same_thread": False}
    elif url.startswith("postgresql+psycopg://"):
        # Disable server-side prepared statements for Supabase Transaction Pooler (PgBouncer :6543)
        connect_args = {"prepare_threshold": None}
    else:
        connect_args = {}
    engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)

    # Enforce foreign key cascades on SQLite so local dev matches PostgreSQL behavior
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def init_db(engine: Engine) -> None:
    """Create all tables (useful for local SQLite dev & tests)."""
    Base.metadata.create_all(bind=engine)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
