import sqlite3
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.models import Player, PlayerSeason
from clearyon.pipeline.ingest import ingest, latest_seasons, load_rows
from tests.conftest import row


def test_totals_and_main_position(session: Session):
    load_rows(
        session,
        [
            row("A Player", "Storm", 2025, games=10, position="Interchange"),
            row("A Player", "Storm", 2025, games=4, position="Hooker"),
            row("A Player", "Eels", 2026, games=6, position="Hooker"),
        ],
    )
    p = session.scalars(select(Player)).one()
    assert (p.debut_year, p.final_year, p.career_games) == (2025, 2026, 20)
    # Bench roles never win over a real position, even with more games.
    assert p.position == "Hooker"


def test_split_position_rows_are_merged(session: Session):
    load_rows(
        session,
        [
            row("A Player", "Storm", 2025, games=10, tries=2, position="Centre"),
            row("A Player", "Storm", 2025, games=3, tries=1, position="Winger"),
        ],
    )
    s = session.scalars(select(PlayerSeason)).one()
    assert (s.games, s.tries, s.position) == (13, 3, "Centre")


def test_reingest_replaces_rather_than_doubles(session: Session):
    rows = [row("A Player", "Storm", 2025, games=10)]
    load_rows(session, rows)
    load_rows(session, rows)
    assert session.scalars(select(PlayerSeason)).one().games == 10


def test_reads_scraper_schema(session: Session, tmp_path: Path):
    """A tiny nrl.db with the scraper's columns, to catch schema drift."""
    raw = tmp_path / "nrl.db"
    with sqlite3.connect(raw) as conn:
        conn.execute(
            'CREATE TABLE player_stats ("Year" INT, "Round" INT, "Team" TEXT, '
            '"Player" TEXT, "Position" TEXT, "Mins Played" REAL, "Tries" INT)'
        )
        conn.executemany(
            "INSERT INTO player_stats VALUES (?,?,?,?,?,?,?)",
            [
                (2025, 1, "Storm", "Jo Bloggs", "Centre", 80, 1),
                (2025, 2, "Storm", "Jo Bloggs", "Centre", 80, 0),
                (2025, 3, "Storm", "Jo Bloggs", "Reserve", 0, 0),  # didn't play
            ],
        )
    ingest(session, raw)
    p = session.scalars(select(Player)).one()
    assert (p.name, p.career_games, p.position) == ("Jo Bloggs", 2, "Centre")


def test_season_window_keeps_most_recent_years():
    rows = [row("P", "Storm", y) for y in range(2010, 2027)]
    kept = latest_seasons(rows, window=10)
    assert {r.season for r in kept} == set(range(2017, 2027))
    assert latest_seasons(rows, window=None) == rows
