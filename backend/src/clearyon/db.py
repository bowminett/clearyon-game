"""Database engine and session factory."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, make_url
from sqlalchemy.orm import Session, sessionmaker

from clearyon.config import get_settings


def sqlite_path(url: str) -> Path | None:
    """The file behind a sqlite:/// URL, or None for in-memory or non-SQLite databases."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite" or parsed.database in (None, "", ":memory:"):
        return None
    return Path(parsed.database)


def make_engine(url: str | None = None) -> Engine:
    url = url or get_settings().database_url
    if url.startswith("sqlite"):
        if path := sqlite_path(url):
            path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _record):  # pyright: ignore[reportUnusedFunction]
            # SQLite ignores foreign keys unless you ask it not to.
            dbapi_conn.execute("PRAGMA foreign_keys = ON")
            # WAL: readers don't wait for a writer, so the nightly `generate` job can run
            # while people play. busy_timeout: a writer waits up to 5 s for another writer
            # instead of failing straight away with "database is locked".
            dbapi_conn.execute("PRAGMA journal_mode = WAL")
            dbapi_conn.execute("PRAGMA busy_timeout = 5000")

        return engine
    return create_engine(url, pool_pre_ping=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed."""
    with SessionLocal() as session:
        yield session


def backup_sqlite(database_url: str, folder: Path, keep: int) -> Path:
    """Copy a live SQLite database into `folder` and keep only the newest `keep` copies.

    Uses SQLite's own backup API, which takes a consistent snapshot even while the game is
    writing guesses (copying the file directly could catch it half-written).
    """
    source = sqlite_path(database_url)
    if source is None:
        raise ValueError("backup only handles SQLite databases stored in a file")
    if not source.is_file():
        raise FileNotFoundError(source)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = folder / f"clearyon-{stamp}.db"
    src, dst = sqlite3.connect(source), sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    # Timestamped names sort oldest-first, so everything before the last `keep` goes.
    for old in sorted(folder.glob("clearyon-*.db"))[:-keep]:
        old.unlink()
    return dest


def restore_sqlite(backup_file: Path, database_url: str) -> None:
    """Replace the live database's contents with a backup's, in place.

    The backup API copies page by page under SQLite's own locks, so this is safe while the
    API is running: requests in flight finish on the old data, later ones see the restored.
    """
    target = sqlite_path(database_url)
    if target is None:
        raise ValueError("restore only handles SQLite databases stored in a file")
    if not backup_file.is_file():
        raise FileNotFoundError(backup_file)
    src, dst = sqlite3.connect(backup_file), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
