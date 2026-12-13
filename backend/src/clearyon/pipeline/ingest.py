"""Load the scraper's nrl.db into the game's tables.

The scraper already cleans its data. This step only reshapes it: one row per player per
match becomes one row per player per club per season, plus per-player totals.

The ONLY scraper-specific part is `RAW_SEASONS_SQL`. If the scraper's schema changes,
update that query; everything after it is shared with the seed data and covered by tests.
"""

import sqlite3
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.models import Club, Player, PlayerSeason

# Rows with 0 minutes are players named in the squad who never took the field.
RAW_SEASONS_SQL = """
SELECT
    Player          AS external_id,
    Player          AS name,
    Position        AS position,
    Team            AS club,
    Year            AS season,
    COUNT(*)        AS games,
    SUM(Tries)      AS tries
FROM player_stats
WHERE "Mins Played" > 0
GROUP BY Player, Team, Year, Position
"""

# Squad roles rather than positions on the field: ignored when picking a player's position.
BENCH_ROLES = frozenset({"Interchange", "Reserve", "Replacement"})


@dataclass(frozen=True)
class SeasonRow:
    external_id: str
    name: str
    position: str | None
    club: str
    season: int
    games: int
    tries: int = 0


def read_raw(raw_db: Path) -> list[SeasonRow]:
    if not raw_db.exists():
        raise FileNotFoundError(f"Scraper database not found: {raw_db}")
    # Open read-only: the game must never modify the scraper's database.
    with sqlite3.connect(f"file:{raw_db.as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [SeasonRow(**dict(r)) for r in conn.execute(RAW_SEASONS_SQL)]


def load_rows(session: Session, rows: Iterable[SeasonRow]) -> int:
    """Upsert season rows, then recompute per-player totals. Returns rows loaded."""
    clubs = {c.name: c for c in session.scalars(select(Club))}
    players = {p.external_id: p for p in session.scalars(select(Player))}
    seasons = {(s.player_id, s.club_id, s.season): s for s in session.scalars(select(PlayerSeason))}
    # Positions seen per season row in THIS load, weighted by games.
    positions: dict[tuple[int, int, int], Counter[str]] = {}
    touched: set[tuple[int, int, int]] = set()

    count = 0
    for row in rows:
        club = clubs.get(row.club)
        if club is None:
            club = clubs[row.club] = Club(name=row.club)
            session.add(club)

        player = players.get(row.external_id)
        if player is None:
            player = players[row.external_id] = Player(external_id=row.external_id, name=row.name)
            session.add(player)
        else:
            player.name = row.name
        session.flush()  # assigns ids to new clubs/players

        key = (player.id, club.id, row.season)
        season = seasons.get(key)
        if season is None:
            season = seasons[key] = PlayerSeason(
                player=player, club=club, season=row.season, games=0, tries=0
            )
            session.add(season)
        if key not in touched:
            # Row from a previous load (or brand new): the fresh data replaces it.
            season.games, season.tries = 0, 0
            touched.add(key)
        # The raw data splits a season across positions: add the pieces together.
        season.games += row.games
        season.tries += row.tries
        if row.position:
            positions.setdefault(key, Counter())[row.position] += row.games
        count += 1

    for key, counter in positions.items():
        seasons[key].position = _main_position(counter)

    session.flush()
    recompute_player_totals(session)
    session.commit()
    return count


def _main_position(games_by_position: Counter[str]) -> str | None:
    """The on-field position played most, falling back to a bench role if that's all."""
    on_field = Counter({p: g for p, g in games_by_position.items() if p not in BENCH_ROLES})
    best = (on_field or games_by_position).most_common(1)
    return best[0][0] if best else None


def recompute_player_totals(session: Session) -> None:
    for player in session.scalars(select(Player)):
        seasons = player.seasons
        if not seasons:
            continue
        player.debut_year = min(s.season for s in seasons)
        player.final_year = max(s.season for s in seasons)
        player.career_games = sum(s.games for s in seasons)
        by_position: Counter[str] = Counter()
        for s in seasons:
            if s.position:
                by_position[s.position] += s.games
        player.position = _main_position(by_position)


def latest_seasons(rows: list[SeasonRow], window: int | None) -> list[SeasonRow]:
    """Keep only the most recent `window` seasons present in the data."""
    if window is None or not rows:
        return rows
    newest = max(r.season for r in rows)
    return [r for r in rows if r.season > newest - window]


def ingest(session: Session, raw_db: Path, season_window: int | None = None) -> int:
    return load_rows(session, latest_seasons(read_raw(raw_db), season_window))
