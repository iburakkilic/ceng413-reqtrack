"""Database connection, session per request and table creation."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session

# Any fixed number works; every replica uses the same one so only one creates tables at a time.
SCHEMA_LOCK_KEY = 413_2026


class Base(DeclarativeBase):
    """Parent class of every table in app/models.py."""


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        # FastAPI may use the connection from another thread; SQLite must allow that.
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping tests a pooled connection before using it. If the Postgres pod restarted
    # (new IP behind the same DATABASE_URL host name), the broken connection is replaced.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def init_db(engine: Engine) -> None:
    """Create missing tables. Existing tables and data are left untouched."""
    from app import models  # noqa: F401  (importing registers the tables on Base.metadata)

    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            # With more than one replica, all pods start together. This lock makes them
            # create the tables one after another instead of at the same time.
            conn.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": SCHEMA_LOCK_KEY}
            )
        Base.metadata.create_all(conn)


def check_db(engine: Engine) -> bool:
    """True when the database answers a trivial query (used by /readyz)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one database session per request, always closed afterwards.

    Usage in a router:  def handler(db: Session = Depends(get_db)): ...
    """
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()
