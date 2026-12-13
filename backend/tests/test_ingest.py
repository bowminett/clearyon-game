import sqlite3
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.models import Appearance, Club, Match, Player, PlayerSeason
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


def _raw_db(tmp_path: Path) -> Path:
    """A tiny nrl.db with the scraper's columns, to catch schema drift."""
    raw = tmp_path / "nrl.db"
    with sqlite3.connect(raw) as conn:
        conn.execute(
            'CREATE TABLE player_stats ("Year" INT, "Round" INT, "Stage" TEXT, "Team" TEXT, '
            '"Player" TEXT, "Player ID" INT, "Match ID" INT, "Position" TEXT, '
            '"Mins Played" REAL, "Tries" INT)'
        )
        conn.executemany(
            "INSERT INTO player_stats VALUES (?,?,?,?,?,?,?,?,?,?)",
            [
                (2025, 1, "regular", "Storm", "Jo Bloggs", 7, 101, "Centre", 80, 1),
                (2025, 2, "regular", "Storm", "Joe Bloggs", 7, 102, "Centre", 80, 0),  # respelt
                (2025, 3, "regular", "Storm", "Joe Bloggs", 7, 103, "Reserve", 0, 0),  # no game
                (2025, 1, "regular", "Eels", "Al Other", 8, 101, "Prop", 80, 0),
            ],
        )
        conn.execute(
            'CREATE TABLE team_stats ("Year" INT, "Round" INT, "Stage" TEXT, "Team" TEXT, '
            '"Opponent" TEXT, "Is_Home" INT, "SCORE" INT)'
        )
        conn.executemany(
            "INSERT INTO team_stats VALUES (?,?,?,?,?,?,?)",
            [
                (2025, 1, "regular", "Storm", "Eels", 1, 20),
                (2025, 1, "regular", "Eels", "Storm", 0, 12),
            ],
        )
    return raw


def test_reads_scraper_schema(session: Session, tmp_path: Path):
    result = ingest(session, _raw_db(tmp_path))
    p = session.scalars(select(Player).where(Player.external_id == "7")).one()
    # One player despite two spellings; the latest spelling is shown.
    assert (p.name, p.career_games, p.position) == ("Joe Bloggs", 2, "Centre")
    assert {a.name for a in p.aliases} == {"Jo Bloggs", "Joe Bloggs"}
    assert (result.matches, result.appearances) == (1, 2)


def test_match_winner_and_appearances(session: Session, tmp_path: Path):
    ingest(session, _raw_db(tmp_path))
    match = session.scalars(select(Match)).one()
    storm = session.scalars(select(Club).where(Club.name == "Storm")).one()
    assert (match.home_score, match.away_score, match.winner_club_id) == (20, 12, storm.id)
    tries = {a.player.name: a.tries for a in session.scalars(select(Appearance))}
    assert tries == {"Joe Bloggs": 1, "Al Other": 0}


def test_reingest_rebuilds_matches(session: Session, tmp_path: Path):
    raw = _raw_db(tmp_path)
    ingest(session, raw)
    ingest(session, raw)
    assert len(session.scalars(select(Appearance)).all()) == 2


def test_season_window_keeps_most_recent_years():
    rows = [row("P", "Storm", y) for y in range(2010, 2027)]
    kept = latest_seasons(rows, window=10)
    assert {r.season for r in kept} == set(range(2017, 2027))
    assert latest_seasons(rows, window=None) == rows
