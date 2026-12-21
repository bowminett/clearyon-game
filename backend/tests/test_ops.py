"""Production plumbing: serving the built web game, backups, player counts."""

import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from clearyon.api.main import create_app
from clearyon.config import get_settings
from clearyon.db import backup_sqlite, restore_sqlite, sqlite_path
from clearyon.game import stats
from clearyon.models import DailyPuzzle, Guess, PuzzleQuestion


@pytest.fixture
def web_dist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<h1>Clearyon</h1>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    monkeypatch.setenv("CLEARYON_WEB_DIST_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_serves_built_web_game_with_cache_rules(web_dist: Path):
    client = TestClient(create_app())
    page = client.get("/")
    assert page.status_code == 200
    assert "Clearyon" in page.text
    assert page.headers["cache-control"] == "no-cache"
    asset = client.get("/assets/index-abc123.js")
    assert "immutable" in asset.headers["cache-control"]
    # The API still wins over the static files.
    assert client.get("/api/health").json() == {"status": "ok"}


def test_no_web_build_means_api_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLEARYON_WEB_DIST_DIR", str(tmp_path / "missing"))
    get_settings.cache_clear()
    try:
        assert TestClient(create_app()).get("/").status_code == 404
    finally:
        get_settings.cache_clear()


def test_sqlite_path():
    assert sqlite_path("sqlite:////data/clearyon.db") == Path("/data/clearyon.db")
    assert sqlite_path("sqlite://") is None
    assert sqlite_path("postgresql+psycopg://u:p@host/db") is None


def test_backup_copies_and_keeps_newest(tmp_path: Path):
    db = tmp_path / "game.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE guesses (id INTEGER)")
        conn.execute("INSERT INTO guesses VALUES (42)")
    conn.close()
    folder = tmp_path / "backups"
    folder.mkdir()
    for old in ("clearyon-20200101T000000Z.db", "clearyon-20200102T000000Z.db"):
        (folder / old).write_bytes(b"")

    dest = backup_sqlite(f"sqlite:///{db.as_posix()}", folder, keep=2)

    copy = sqlite3.connect(dest)
    assert copy.execute("SELECT id FROM guesses").fetchall() == [(42,)]
    copy.close()
    assert sorted(p.name for p in folder.iterdir()) == ["clearyon-20200102T000000Z.db", dest.name]


def test_restore_replaces_live_contents(tmp_path: Path):
    live, saved = tmp_path / "live.db", tmp_path / "saved.db"
    for path, value in ((live, 2), (saved, 1)):
        conn = sqlite3.connect(path)
        with conn:
            conn.execute("CREATE TABLE guesses (id INTEGER)")
            conn.execute("INSERT INTO guesses VALUES (?)", (value,))
        conn.close()

    restore_sqlite(saved, f"sqlite:///{live.as_posix()}")

    conn = sqlite3.connect(live)
    assert conn.execute("SELECT id FROM guesses").fetchall() == [(1,)]
    conn.close()


def test_backup_refuses_postgres(tmp_path: Path):
    with pytest.raises(ValueError):
        backup_sqlite("postgresql+psycopg://u:p@host/db", tmp_path, keep=1)


def test_daily_players_counts_distinct_sessions(seeded: Session):
    puzzle = DailyPuzzle(puzzle_date=date(2027, 1, 1))
    seeded.add(puzzle)
    seeded.flush()
    questions = [
        PuzzleQuestion(puzzle_id=puzzle.id, position=i, template_key="t", params={}, prompt="?")
        for i in (1, 2)
    ]
    seeded.add_all(questions)
    seeded.flush()
    for q in questions:  # "a" answers both questions, "b" only one: two players
        seeded.add(Guess(question_id=q.id, session_id="a", is_correct=False, score=0,
                         band="time_up", points=0))  # fmt: skip
    seeded.add(Guess(question_id=questions[0].id, session_id="b", is_correct=False, score=0,
                     band="time_up", points=0))  # fmt: skip
    seeded.commit()

    assert stats.daily_players(seeded, date(2026, 12, 1), date(2027, 1, 31)) == {
        date(2027, 1, 1): 2
    }
    assert stats.last_puzzle_date(seeded) == date(2027, 1, 1)
