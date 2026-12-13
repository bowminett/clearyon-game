"""Database engine and session factory."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from clearyon.config import DATA_DIR, get_settings


def make_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if url.startswith("sqlite"):
        DATA_DIR.mkdir(exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False})

        # SQLite ignores foreign keys unless you ask it not to.
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # pyright: ignore[reportUnusedFunction]
            dbapi_conn.execute("PRAGMA foreign_keys = ON")

        return engine
    return create_engine(url, pool_pre_ping=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    with SessionLocal() as session:
        yield session
