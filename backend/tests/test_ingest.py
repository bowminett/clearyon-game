import sqlite3
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clearyon.models import Appearance, Club, Match, Player, PlayerSeason
from clearyon.pipeline.ingest import ingest, latest_seasons, load_rows, read_merges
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
            '"Mins Played" REAL, "Tries" INT, '
            '"1 Point Field Goals" INT DEFAULT 0, "2 Point Field Goals" INT DEFAULT 0, '
            '"Conversions" INT DEFAULT 0, "Penalty Goals" INT DEFAULT 0, '
            '"Sin Bins" INT DEFAULT 0, "Intercepts" INT DEFAULT 0, "40/20" INT DEFAULT 0)'
        )
        conn.executemany(
            'INSERT INTO player_stats (Year, Round, Stage, Team, Player, "Player ID", '
            '"Match ID", Position, "Mins Played", Tries) VALUES (?,?,?,?,?,?,?,?,?,?)',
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


def test_merged_ids_load_as_one_player(session: Session, tmp_path: Path):
    """Pretend nrl.com also listed Jo Bloggs (id 7) as id 70 in the same match."""
    raw = _raw_db(tmp_path)
    with sqlite3.connect(raw) as conn:
        conn.execute(
            'INSERT INTO player_stats (Year, Round, Stage, Team, Player, "Player ID", '
            '"Match ID", Position, "Mins Played", Tries, "1 Point Field Goals", '
            '"2 Point Field Goals") VALUES '
            "(2025, 1, 'regular', 'Storm', 'Jo Bloggs', 70, 101, 'Centre', 80, 2, 1, 0)"
        )
    ingest(session, raw, merges={"70": "7"})
    assert session.scalars(select(Player).where(Player.external_id == "70")).first() is None
    p = session.scalars(select(Player).where(Player.external_id == "7")).one()
    assert p.career_games == 3
    # One appearance in match 101, with both rows' tries.
    mine = [a for a in session.scalars(select(Appearance)) if a.player_id == p.id]
    assert [(a.match.external_id, a.tries) for a in mine] == [("101", 3)]


def test_merges_file_parses():
    merges = read_merges()
    assert merges["100007912"] == "503511"  # Ben Nakubuwai
    assert not set(merges) & set(merges.values())  # never merge onto an id that is merged away


def test_field_goals_are_loaded(session: Session, tmp_path: Path):
    raw = _raw_db(tmp_path)
    with sqlite3.connect(raw) as conn:
        conn.execute(
            'UPDATE player_stats SET "1 Point Field Goals" = 1, "2 Point Field Goals" = 1 '
            "WHERE Player = 'Al Other'"
        )
    ingest(session, raw)
    goals = {a.player.name: a.field_goals for a in session.scalars(select(Appearance))}
    assert goals == {"Joe Bloggs": 0, "Al Other": 2}


def test_first_season_veterans_get_estimated_earlier_games(session: Session):
    load_rows(
        session,
        [
            row("Star", "Storm", 2010, games=25),
            row("Star", "Storm", 2011, games=20),
            row("Fringe", "Eels", 2010, games=3),
            row("Rookie", "Eels", 2011, games=25),
        ],
    )
    estimates = {p.name: p.prior_games_estimate for p in session.scalars(select(Player))}
    assert estimates == {"Star": 100, "Fringe": 12, "Rookie": 0}  # 4 per game, capped at 100
    star = session.scalars(select(Player).where(Player.name == "Star")).one()
    assert star.career_games == 45  # the real count is untouched


def test_names_get_plain_apostrophes():
    from clearyon.pipeline.ingest import clean_name

    assert clean_name("Izaac Tu\u2019itupou Thompson") == "Izaac Tu'itupou Thompson"
    assert clean_name("Izaac Tu\ufffditupou Thompson") == "Izaac Tu'itupou Thompson"
    assert clean_name("  Joe   Bloggs ") == "Joe Bloggs"


def test_fame_and_household_names(session: Session):
    from clearyon.pipeline.ingest import recompute_player_totals

    load_rows(
        session,
        [
            row("Current Star", "Storm", 2026, games=25, tries=15, position="Fullback"),
            row("Old Forward", "Storm", 2016, games=25, position="Prop"),
            row("Legend", "Storm", 2016, games=5, position="Five-Eighth"),
        ],
    )
    recompute_player_totals(session, household={"Legend"})  # row() uses the name as the id
    fame = {p.name: p.fame for p in session.scalars(select(Player))}
    assert fame["Current Star"] > fame["Old Forward"]
    assert fame["Legend"] == fame["Current Star"]  # as famous as the most famous


def test_skill_counts_are_loaded_without_touching_matches(session: Session, tmp_path: Path):
    raw = _raw_db(tmp_path)
    ingest(session, raw)
    before = session.scalar(select(func.count()).select_from(Match))
    with sqlite3.connect(raw) as conn:
        conn.execute(
            'UPDATE player_stats SET Conversions = 2, "Penalty Goals" = 1, "Sin Bins" = 1, '
            "Intercepts = 3, \"40/20\" = 1 WHERE Player = 'Al Other'"
        )
    result = ingest(session, raw, seasons_only=True)
    assert result.matches == 0
    assert session.scalar(select(func.count()).select_from(Match)) == before
    season = session.scalars(
        select(PlayerSeason).join(Player).where(Player.name == "Al Other")
    ).first()
    assert season is not None
    assert (season.goals, season.sin_bins) == (3 * season.games, season.games)
    assert (season.intercepts, season.forty_twenties) == (3 * season.games, season.games)
