"""Load the scraper's nrl.db into the game's tables.

The scraper already cleans its data. This step only reshapes it:
- one row per player per match becomes one row per player per club per season
  (`player_seasons`), plus per-player totals and every spelling of their name;
- matches and who played in them (`matches`, `appearances`), for finals questions.

The ONLY scraper-specific parts are the SQL queries below. If the scraper's schema
changes, update those; everything after them is shared with the seed data and tested.
"""

import csv
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from clearyon.game.rarity import fame_score
from clearyon.models import Appearance, Club, Match, Player, PlayerAlias, PlayerSeason

# nrl.com's numeric ids, as text ("Player ID" can come back as REAL from pandas).
PLAYER_KEY = 'CAST(CAST("Player ID" AS INTEGER) AS TEXT)'
MATCH_KEY = 'CAST(CAST("Match ID" AS INTEGER) AS TEXT)'

# Rows with 0 minutes are players named in the squad who never took the field.
# Ordered by date, so the last name seen for a player is their most recent spelling.
RAW_SEASONS_SQL = f"""
SELECT
    {PLAYER_KEY}    AS external_id,
    Player          AS name,
    Position        AS position,
    Team            AS club,
    Year            AS season,
    COUNT(*)        AS games,
    SUM(Tries)      AS tries,
    SUM(COALESCE(Conversions, 0) + COALESCE("Penalty Goals", 0)) AS goals,
    SUM(COALESCE("1 Point Field Goals", 0) + COALESCE("2 Point Field Goals", 0)) AS field_goals,
    SUM(COALESCE("Sin Bins", 0))   AS sin_bins,
    SUM(COALESCE(Intercepts, 0))   AS intercepts,
    SUM(COALESCE("40/20", 0))      AS forty_twenties
FROM player_stats
WHERE "Mins Played" > 0 AND "Player ID" IS NOT NULL
GROUP BY external_id, Player, Team, Year, Position
ORDER BY Year, MAX(Round)
"""

# One row per team per match: the match's id and stage come from player_stats,
# the score from team_stats (a team plays once per round, so Year+Round+Team joins them).
RAW_MATCHES_SQL = f"""
SELECT
    p.match_id      AS external_id,
    p.Year          AS season,
    p.Round         AS round,
    p.Stage         AS stage,
    t.Team          AS club,
    t.Is_Home       AS is_home,
    t.SCORE         AS score
FROM (
    SELECT DISTINCT {MATCH_KEY} AS match_id, Year, Round, Stage, Team
    FROM player_stats WHERE "Match ID" IS NOT NULL
) p
JOIN team_stats t ON t.Year = p.Year AND t.Round = p.Round AND t.Team = p.Team
"""

RAW_APPEARANCES_SQL = f"""
SELECT
    {MATCH_KEY}     AS match_external_id,
    {PLAYER_KEY}    AS player_external_id,
    Team            AS club,
    MAX(Position)   AS position,
    SUM(Tries)      AS tries,
    SUM(COALESCE("1 Point Field Goals", 0) + COALESCE("2 Point Field Goals", 0)) AS field_goals
FROM player_stats
WHERE "Mins Played" > 0 AND "Player ID" IS NOT NULL AND "Match ID" IS NOT NULL
GROUP BY match_external_id, player_external_id, Team
"""

# nrl.com sometimes gives one player two ids. Each line maps the extra id to the kept one.
PLAYER_MERGES_CSV = Path(__file__).with_name("player_merges.csv")

# Hand-picked household names: always as famous as the most famous player in the data.
HOUSEHOLD_NAMES_CSV = Path(__file__).with_name("household_names.csv")

# Veterans: someone already playing in the first scraped season gets PRIOR_GAMES_PER_GAME
# estimated earlier games per game that season, capped. A full-time first-grader then
# (an obvious star) stops looking rare; a fringe player from back then stays a bit rare.
PRIOR_GAMES_PER_GAME = 4
PRIOR_GAMES_CAP = 100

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
    goals: int = 0
    field_goals: int = 0
    sin_bins: int = 0
    intercepts: int = 0
    forty_twenties: int = 0


# Counts that add up across a player's rows for one season.
SEASON_COUNTS = (
    "games",
    "tries",
    "goals",
    "field_goals",
    "sin_bins",
    "intercepts",
    "forty_twenties",
)


@dataclass(frozen=True)
class MatchRow:
    """One side of a match (each match has a home row and an away row)."""

    external_id: str
    season: int
    round: int
    stage: str
    club: str
    is_home: bool
    score: int


@dataclass(frozen=True)
class AppearanceRow:
    match_external_id: str
    player_external_id: str
    club: str
    tries: int = 0
    field_goals: int = 0
    position: str | None = None


@dataclass(frozen=True)
class IngestResult:
    season_rows: int
    matches: int
    appearances: int


def _query(raw_db: Path, sql: str) -> list[dict]:
    if not raw_db.exists():
        raise FileNotFoundError(f"Scraper database not found: {raw_db}")
    # Open read-only: the game must never modify the scraper's database.
    with sqlite3.connect(f"file:{raw_db.as_posix()}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql)]


# Curly apostrophes (and the replacement character, if one ever slips through) become "'",
# so one player's spellings look the same ("Tu’itupou" vs "Tu'itupou").
_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\ufffd": "'"})


def clean_name(name: str) -> str:
    """Tidy scraped names: plain apostrophes, single spaces."""
    return " ".join(name.translate(_APOSTROPHES).split())


def read_raw(raw_db: Path) -> list[SeasonRow]:
    return [
        SeasonRow(**{**r, "name": clean_name(r["name"])}) for r in _query(raw_db, RAW_SEASONS_SQL)
    ]


def read_matches(raw_db: Path) -> list[MatchRow]:
    return [
        MatchRow(**{**r, "is_home": bool(r["is_home"]), "score": int(r["score"] or 0)})
        for r in _query(raw_db, RAW_MATCHES_SQL)
    ]


def read_appearances(raw_db: Path) -> list[AppearanceRow]:
    return [AppearanceRow(**r) for r in _query(raw_db, RAW_APPEARANCES_SQL)]


def read_merges(path: Path = PLAYER_MERGES_CSV) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as f:
        return {r["duplicate_id"]: r["keep_id"] for r in csv.DictReader(f)}


def merge_seasons(rows: Iterable[SeasonRow], merges: Mapping[str, str]) -> list[SeasonRow]:
    return [
        replace(r, external_id=merges[r.external_id]) if r.external_id in merges else r
        for r in rows
    ]


def merge_appearances(
    rows: Iterable[AppearanceRow], merges: Mapping[str, str]
) -> list[AppearanceRow]:
    return [
        replace(r, player_external_id=merges[r.player_external_id])
        if r.player_external_id in merges
        else r
        for r in rows
    ]


def load_rows(session: Session, rows: Iterable[SeasonRow]) -> int:
    """Upsert season rows, then recompute per-player totals. Returns rows loaded."""
    clubs = {c.name: c for c in session.scalars(select(Club))}
    players = {p.external_id: p for p in session.scalars(select(Player))}
    seasons = {(s.player_id, s.club_id, s.season): s for s in session.scalars(select(PlayerSeason))}
    aliases = {
        (pid, name)
        for pid, name in session.execute(select(PlayerAlias.player_id, PlayerAlias.name))
    }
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
            player.name = row.name  # rows are in date order: the last one is the latest name
        session.flush()  # assigns ids to new clubs/players

        if (player.id, row.name) not in aliases:
            aliases.add((player.id, row.name))
            session.add(PlayerAlias(player=player, name=row.name))

        key = (player.id, club.id, row.season)
        season = seasons.get(key)
        if season is None:
            season = seasons[key] = PlayerSeason(player=player, club=club, season=row.season)
            session.add(season)
        if key not in touched:
            # Row from a previous load (or brand new): the fresh data replaces it.
            for name in SEASON_COUNTS:
                setattr(season, name, 0)
            touched.add(key)
        # The raw data splits a season across positions (and name spellings): add them up.
        for name in SEASON_COUNTS:
            setattr(season, name, getattr(season, name) + int(getattr(row, name)))
        if row.position:
            positions.setdefault(key, Counter())[row.position] += row.games
        count += 1

    for key, counter in positions.items():
        seasons[key].position = _main_position(counter)

    session.flush()
    recompute_player_totals(session)
    session.commit()
    return count


def load_matches(
    session: Session, match_rows: Iterable[MatchRow], appearance_rows: Iterable[AppearanceRow]
) -> tuple[int, int]:
    """Replace all matches and appearances. Run after load_rows (needs clubs and players).

    Nothing in the game points at these tables, so rebuilding them is simpler than
    upserting. Returns (matches, appearances) loaded.
    """
    session.execute(delete(Appearance))
    session.execute(delete(Match))
    clubs = {c.name: c for c in session.scalars(select(Club))}
    players = {p.external_id: p.id for p in session.scalars(select(Player))}

    sides: dict[str, dict[bool, MatchRow]] = {}
    for r in match_rows:
        sides.setdefault(r.external_id, {})[r.is_home] = r

    matches: dict[str, Match] = {}
    for external_id, pair in sides.items():
        home, away = pair.get(True), pair.get(False)
        if home is None or away is None or home.club not in clubs or away.club not in clubs:
            continue  # incomplete data for this match: skip it rather than guess
        winner = home if home.score > away.score else away if away.score > home.score else None
        matches[external_id] = Match(
            external_id=external_id,
            season=home.season,
            round=home.round,
            stage=home.stage or "regular",
            home_club_id=clubs[home.club].id,
            away_club_id=clubs[away.club].id,
            home_score=home.score,
            away_score=away.score,
            winner_club_id=clubs[winner.club].id if winner else None,
        )
    session.add_all(matches.values())
    session.flush()

    # Keyed by (match, player): merged ids can put one player in a match twice.
    appearances: dict[tuple[int, int], Appearance] = {}
    for a in appearance_rows:
        if a.match_external_id not in matches or a.player_external_id not in players:
            continue
        if a.club not in clubs:
            continue
        key = (matches[a.match_external_id].id, players[a.player_external_id])
        if key in appearances:
            appearances[key].tries += a.tries or 0
            appearances[key].field_goals += a.field_goals or 0
            continue
        appearances[key] = Appearance(
            match_id=key[0],
            player_id=key[1],
            club_id=clubs[a.club].id,
            tries=a.tries or 0,
            field_goals=a.field_goals or 0,
            position=a.position,
        )
    session.add_all(appearances.values())
    session.commit()
    return len(matches), len(appearances)


def _main_position(games_by_position: Counter[str]) -> str | None:
    """The on-field position played most, falling back to a bench role if that's all."""
    on_field = Counter({p: g for p, g in games_by_position.items() if p not in BENCH_ROLES})
    best = (on_field or games_by_position).most_common(1)
    return best[0][0] if best else None


def estimate_prior_games(games_in_first_season: int) -> int:
    return min(PRIOR_GAMES_CAP, PRIOR_GAMES_PER_GAME * games_in_first_season)


def read_household_names(path: Path = HOUSEHOLD_NAMES_CSV) -> set[str]:
    with path.open(newline="", encoding="utf-8") as f:
        return {r["player_id"] for r in csv.DictReader(f)}


def recompute_player_totals(session: Session, household: set[str] | None = None) -> None:
    household = read_household_names() if household is None else household
    first_season = session.scalar(select(func.min(PlayerSeason.season)))
    latest_season = session.scalar(select(func.max(PlayerSeason.season)))
    for player in session.scalars(select(Player)):
        seasons = player.seasons
        if not seasons:
            continue
        player.debut_year = min(s.season for s in seasons)
        player.final_year = max(s.season for s in seasons)
        player.career_games = sum(s.games for s in seasons)
        player.prior_games_estimate = (
            estimate_prior_games(sum(s.games for s in seasons if s.season == first_season))
            if player.debut_year == first_season
            else 0
        )
        by_position: Counter[str] = Counter()
        for s in seasons:
            if s.position:
                by_position[s.position] += s.games
        player.position = _main_position(by_position)
        player.fame = fame_score(
            ((s.season, s.games, s.tries) for s in seasons),
            latest=latest_season or player.final_year or 0,
            prior_games=player.prior_games_estimate,
            position=player.position,
        )

    # Household names: as famous as anyone, whatever the data can see of their career.
    top = max((p.fame for p in session.scalars(select(Player))), default=0.0)
    for player in session.scalars(select(Player).where(Player.external_id.in_(household))):
        player.fame = top


def latest_seasons(rows: list[SeasonRow], window: int | None) -> list[SeasonRow]:
    """Keep only the most recent `window` seasons present in the data."""
    if window is None or not rows:
        return rows
    newest = max(r.season for r in rows)
    return [r for r in rows if r.season > newest - window]


def ingest(
    session: Session,
    raw_db: Path,
    season_window: int | None = None,
    merges: Mapping[str, str] | None = None,
    *,
    seasons_only: bool = False,
) -> IngestResult:
    """seasons_only: refresh players and their season totals, leave matches alone. Much
    lighter, so it fits in the live machine's memory."""
    merges = read_merges() if merges is None else merges
    rows = latest_seasons(merge_seasons(read_raw(raw_db), merges), season_window)
    n_rows = load_rows(session, rows)
    if seasons_only:
        return IngestResult(n_rows, 0, 0)
    kept = {r.season for r in rows}
    match_rows = [m for m in read_matches(raw_db) if m.season in kept]
    appearance_rows = merge_appearances(read_appearances(raw_db), merges)
    n_matches, n_appearances = load_matches(session, match_rows, appearance_rows)
    return IngestResult(n_rows, n_matches, n_appearances)
