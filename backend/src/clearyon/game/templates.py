"""Question templates: each is a parameterised SQL query for "who are the valid answers?".

Add a new question type by writing a class with `key`, `sample_params`, `prompt`,
`valid_player_ids` and `relevant_games`, then adding it to `TEMPLATES`.

`sample_params` raises `NoQuestionError` when the data can't support that template (e.g. no
match data loaded), and the generator moves on to other templates.
"""

import random
import string
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol

from sqlalchemy import ColumnElement, Select, and_, distinct, func, or_, select
from sqlalchemy.orm import Session, aliased

from clearyon.models import Appearance, Club, Match, Player, PlayerAlias, PlayerSeason
from clearyon.pipeline.ingest import BENCH_ROLES

Params = dict[str, Any]

GRAND_FINAL = "grand-final"
REGULAR = "regular"

# Questions about a specific season lean recent: each of the latest RECENT_SEASONS is
# THROWBACK_WEIGHT^-1 times as likely as an older one (with 2010-2026, ~85% are recent).
RECENT_SEASONS = 10
THROWBACK_WEIGHT = 0.25
# And the more specific the question, the less far back it may go: nobody remembers who
# scored against the Titans in 2010. Seasons back from the latest, counting it as 1.
TRY_AGAINST_SEASONS_BACK = 2
TRY_FOR_CLUB_SEASONS_BACK = 3
CLUB_IN_SEASON_SEASONS_BACK = 5
# Grand finals and teammates: keep to what people remember, i.e. the last few seasons.
GRAND_FINAL_SEASONS_BACK = 5  # a grand final, or a club's grand final win or loss
TEAMMATE_SEASONS_BACK = 5  # the named player must have played this recently


def _latest_season(session: Session) -> int:
    latest = session.scalar(select(func.max(Match.season)))
    if latest is None:
        raise NoQuestionError
    return latest


def _recent_grand_finals(session: Session) -> list[tuple[int, int, int | None]]:
    """(home, away, winner) club ids of the grand finals in the last few seasons."""
    since = _latest_season(session) - GRAND_FINAL_SEASONS_BACK + 1
    return [
        (home, away, winner)
        for home, away, winner in session.execute(
            select(Match.home_club_id, Match.away_club_id, Match.winner_club_id).where(
                Match.stage == GRAND_FINAL, Match.season >= since
            )
        )
    ]


# Question families: a daily set takes at most one question from each, so a day never
# has, say, three different "scored a try..." questions. Keys are shown in the admin page.
CLUB_CAREERS = "Club careers"  # which clubs, how many clubs
CLUB_GAMES = "Club games"  # games for a club (N+ games, one-club players), or in one season
SCORING = "Scoring"  # tries and field goals
FINALS = "Finals"
POSITIONS = "Positions"
TEAMMATES = "Teammates"
SKILLS = "Skills"  # goals, sin bins, intercepts...: a season, any club
NAMES = "Names"
FAMILIES = (CLUB_CAREERS, CLUB_GAMES, SCORING, FINALS, POSITIONS, TEAMMATES, SKILLS, NAMES)


class NoQuestionError(Exception):
    """The data has nothing this template could ask about."""


class QuestionTemplate(Protocol):
    key: ClassVar[str]
    family: ClassVar[str]  # one of FAMILIES
    # Fewest valid answers for a question to be fair. None = the generator's default.
    min_answers: ClassVar[int | None]
    # How much more the busiest answer must have played than the quietest (see
    # generator.has_good_spread). "100+ games" questions start high, so they need less.
    spread_ratio: ClassVar[float]
    # What `relevant_games` counts: "games" for most questions, "tries" for try questions.
    context_unit: ClassVar[str]

    def sample_params(self, rng: random.Random, session: Session) -> Params: ...
    def prompt(self, params: Params) -> str: ...
    def valid_player_ids(self, session: Session, params: Params) -> set[int]: ...

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        """What each player did in the question's context: games for that club, or tries
        for a try question (see `context_unit`).

        Feeds rarity: a small count in context = a cleverer answer. None = no useful
        context (every answer played the same one game), so career games decide.
        """
        ...


def _games(stmt: Select[int, int], session: Session) -> dict[int, int]:
    return {pid: games for pid, games in session.execute(stmt)}


def _club_games(
    session: Session, club_ids: list[int], season: int | None = None, *, tries: bool = False
) -> dict[int, int]:
    """Games (or with tries=True, tries) per player for these clubs, optionally one season."""
    column = PlayerSeason.tries if tries else PlayerSeason.games
    stmt = (
        select(PlayerSeason.player_id, func.sum(column))
        .where(PlayerSeason.club_id.in_(club_ids))
        .group_by(PlayerSeason.player_id)
    )
    if season is not None:
        stmt = stmt.where(PlayerSeason.season == season)
    return _games(stmt, session)


def pick_season(
    rng: random.Random,
    seasons: list[int],
    recent: int = RECENT_SEASONS,
    throwback_weight: float = THROWBACK_WEIGHT,
    max_back: int | None = None,
) -> int:
    """A season to ask about, favouring the latest `recent` seasons.

    max_back: only the latest N seasons are allowed at all (None = any season).
    """
    if not seasons:
        raise NoQuestionError
    newest = max(seasons)
    ordered = sorted({s for s in seasons if max_back is None or s > newest - max_back})
    weights = [1.0 if s > newest - recent else throwback_weight for s in ordered]
    return rng.choices(ordered, weights)[0]


def _random_club(rng: random.Random, session: Session, exclude: int | None = None) -> Club:
    clubs = [c for c in session.scalars(select(Club).order_by(Club.id)) if c.id != exclude]
    return rng.choice(clubs)


class PlayedForBoth:
    key: ClassVar[str] = "played_for_both"
    family: ClassVar[str] = CLUB_CAREERS
    min_answers: ClassVar[int | None] = 6
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        a = _random_club(rng, session)
        b = _random_club(rng, session, exclude=a.id)
        return {"club_a_id": a.id, "club_a": a.name, "club_b_id": b.id, "club_b": b.name}

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who played for both the {params['club_a']} and the {params['club_b']}"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .where(PlayerSeason.club_id.in_([params["club_a_id"], params["club_b_id"]]))
            .group_by(PlayerSeason.player_id)
            .having(func.count(distinct(PlayerSeason.club_id)) == 2)
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_a_id"], params["club_b_id"]])


class PositionAtClub:
    """Started at least one game in that position for that club (from each game's lineup,
    so utility players count wherever they lined up, not just their usual position)."""

    key: ClassVar[str] = "position_at_club"
    family: ClassVar[str] = POSITIONS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        positions = sorted(
            p
            for p in session.scalars(select(Appearance.position).distinct())
            if p and p not in BENCH_ROLES
        )
        return {"club_id": club.id, "club": club.name, "position": _choice(rng, positions)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who started at {params['position']} for the {params['club']}"

    def _starts(self, params: Params) -> Select[int, int]:
        return (
            select(Appearance.player_id, func.count())
            .where(Appearance.club_id == params["club_id"])
            .where(Appearance.position == params["position"])
            .group_by(Appearance.player_id)
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return set(_games(self._starts(params), session))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _games(self._starts(params), session)  # a one-off start there is the clever pick


class PlayedForClubInSeason:
    key: ClassVar[str] = "club_in_season"
    family: ClassVar[str] = CLUB_GAMES
    max_back: ClassVar[int] = CLUB_IN_SEASON_SEASONS_BACK
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        seasons = list(session.scalars(select(PlayerSeason.season).distinct()))
        season = pick_season(rng, seasons, max_back=self.max_back)
        return {"club_id": club.id, "club": club.name, "season": season}

    def prompt(self, params: Params) -> str:
        return f"Name a player who played for the {params['club']} in {params['season']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .distinct()
            .where(PlayerSeason.club_id == params["club_id"])
            .where(PlayerSeason.season == params["season"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]], params["season"])


class ScoredTryForClubInSeason:
    key: ClassVar[str] = "try_for_club_in_season"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "tries"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        seasons = list(session.scalars(select(PlayerSeason.season).distinct()))
        season = pick_season(rng, seasons, max_back=TRY_FOR_CLUB_SEASONS_BACK)
        return {"club_id": club.id, "club": club.name, "season": season}

    def prompt(self, params: Params) -> str:
        return f"Name a player who scored a try for the {params['club']} in {params['season']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .distinct()
            .where(PlayerSeason.club_id == params["club_id"])
            .where(PlayerSeason.season == params["season"])
            .where(PlayerSeason.tries > 0)
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]], params["season"], tries=True)


def _choice[T](rng: random.Random, options: list[T]) -> T:
    if not options:
        raise NoQuestionError
    return rng.choice(options)


def _club_name(session: Session, club_id: int) -> str:
    return session.get_one(Club, club_id).name


# --- Match-level questions (need the matches/appearances tables) ---------------------


class PlayedInGrandFinal:
    key: ClassVar[str] = "grand_final_in_season"
    family: ClassVar[str] = FINALS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = list(session.scalars(select(Match.season).where(Match.stage == GRAND_FINAL)))
        return {"season": pick_season(rng, seasons, max_back=GRAND_FINAL_SEASONS_BACK)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who played in the {params['season']} grand final"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage == GRAND_FINAL, Match.season == params["season"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None  # everyone played exactly one grand final that year


class PremiershipWithClub:
    key: ClassVar[str] = "premiership_with_club"
    family: ClassVar[str] = FINALS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        # Clubs that won one recently (a drawn grand final has no winner).
        winners = sorted({w for _, _, w in _recent_grand_finals(session) if w is not None})
        club_id = _choice(rng, winners)
        return {"club_id": club_id, "club": _club_name(session, club_id)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who won a premiership with the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage == GRAND_FINAL)
            .where(Match.winner_club_id == params["club_id"])
            .where(Appearance.club_id == params["club_id"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]])  # a one-club legend is obvious


class FinalsTryForClub:
    key: ClassVar[str] = "finals_try_for_club"
    family: ClassVar[str] = FINALS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "tries"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        clubs = sorted(
            set(
                session.scalars(
                    select(Appearance.club_id)
                    .join(Match)
                    .where(Match.stage != REGULAR, Appearance.tries > 0)
                )
            )
        )
        club_id = _choice(rng, clubs)
        return {"club_id": club_id, "club": _club_name(session, club_id)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who scored a try in a finals match for the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage != REGULAR)
            .where(Appearance.club_id == params["club_id"], Appearance.tries > 0)
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        stmt = (
            select(Appearance.player_id, func.sum(Appearance.tries))
            .join(Match)
            .where(Match.stage != REGULAR, Appearance.club_id == params["club_id"])
            .group_by(Appearance.player_id)
        )
        return _games(stmt, session)  # finals tries for the club


class TryAgainstClubInSeason:
    key: ClassVar[str] = "try_against_club_in_season"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "tries"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = list(session.scalars(select(Match.season).distinct()))
        season = pick_season(rng, seasons, max_back=TRY_AGAINST_SEASONS_BACK)
        club = _random_club(rng, session)
        return {"club_id": club.id, "club": club.name, "season": season}

    def prompt(self, params: Params) -> str:
        return f"Name a player who scored a try against the {params['club']} in {params['season']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        club_id = params["club_id"]
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.season == params["season"])
            .where(or_(Match.home_club_id == club_id, Match.away_club_id == club_id))
            .where(Appearance.club_id != club_id, Appearance.tries > 0)
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        club_id = params["club_id"]
        stmt = (
            select(Appearance.player_id, func.sum(Appearance.tries))
            .join(Match)
            .where(Match.season == params["season"])
            .where(or_(Match.home_club_id == club_id, Match.away_club_id == club_id))
            .where(Appearance.club_id != club_id)
            .group_by(Appearance.player_id)
        )
        return _games(stmt, session)  # tries against them that season


# --- Counting questions ("N or more ...") -------------------------------------------
# Careers before the first scraped season aren't in the data, so totals say "since <year>".


def _first_season(session: Session) -> int:
    first = session.scalar(select(func.min(PlayerSeason.season)))
    if first is None:
        raise NoQuestionError
    return first


class TriesInASeason:
    key: ClassVar[str] = "tries_in_a_season"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"
    THRESHOLDS: ClassVar[list[int]] = [12, 15, 18, 20]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return {"tries": rng.choice(self.THRESHOLDS)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who scored {params['tries']}+ tries in a single season"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .group_by(PlayerSeason.player_id, PlayerSeason.season)
            .having(func.sum(PlayerSeason.tries) >= params["tries"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None  # a big season is a big season: career length tells them apart


class TriesForClub:
    key: ClassVar[str] = "tries_for_club"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
    context_unit: ClassVar[str] = "tries"
    THRESHOLDS: ClassVar[list[int]] = [25, 30, 40, 50]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        return {
            "club_id": club.id,
            "club": club.name,
            "tries": rng.choice(self.THRESHOLDS),
            "since": _first_season(session),
        }

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who scored {params['tries']}+ tries for the {params['club']} "
            f"(since {params['since']})"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .where(PlayerSeason.club_id == params["club_id"])
            .group_by(PlayerSeason.player_id)
            .having(func.sum(PlayerSeason.tries) >= params["tries"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]], tries=True)  # fewer tries = rarer


class GamesForClub:
    key: ClassVar[str] = "games_for_club"
    family: ClassVar[str] = CLUB_GAMES
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
    context_unit: ClassVar[str] = "games"
    THRESHOLDS: ClassVar[list[int]] = [100, 125, 150]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        return {
            "club_id": club.id,
            "club": club.name,
            "games": rng.choice(self.THRESHOLDS),
            "since": _first_season(session),
        }

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who played {params['games']}+ games for the {params['club']} "
            f"(since {params['since']})"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return {
            pid
            for pid, games in _club_games(session, [params["club_id"]]).items()
            if games >= params["games"]
        }

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]])  # only just over the line = rarer


class ClubCount:
    key: ClassVar[str] = "club_count"
    family: ClassVar[str] = CLUB_CAREERS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"
    THRESHOLDS: ClassVar[list[int]] = [4, 5]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return {"clubs": rng.choice(self.THRESHOLDS), "since": _first_season(session)}

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who played for {params['clubs']}+ different clubs "
            f"(since {params['since']})"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .group_by(PlayerSeason.player_id)
            .having(func.count(distinct(PlayerSeason.club_id)) >= params["clubs"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None  # career games: a short career across many clubs is the clever pick


class OneClubPlayer:
    key: ClassVar[str] = "one_club_player"
    family: ClassVar[str] = CLUB_GAMES
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
    context_unit: ClassVar[str] = "games"
    MIN_GAMES: ClassVar[int] = 100

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        return {"club_id": club.id, "club": club.name, "since": _first_season(session)}

    def prompt(self, params: Params) -> str:
        return (
            f"Name a one-club player: {self.MIN_GAMES}+ games, all for the {params['club']} "
            f"(since {params['since']})"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .group_by(PlayerSeason.player_id)
            .having(func.count(distinct(PlayerSeason.club_id)) == 1)
            .having(func.max(PlayerSeason.club_id) == params["club_id"])
            .having(func.sum(PlayerSeason.games) >= self.MIN_GAMES)
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None  # club games == career games here


# --- More match-level questions -------------------------------------------------------


class LostGrandFinal:
    key: ClassVar[str] = "lost_grand_final"
    family: ClassVar[str] = FINALS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        # Clubs that lost one recently.
        losers = sorted(
            {
                loser
                for home, away, winner in _recent_grand_finals(session)
                if winner is not None
                for loser in (home, away)
                if loser != winner
            }
        )
        club_id = _choice(rng, losers)
        return {"club_id": club_id, "club": _club_name(session, club_id)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who lost a grand final with the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage == GRAND_FINAL, Match.winner_club_id.is_not(None))
            .where(Match.winner_club_id != params["club_id"])
            .where(Appearance.club_id == params["club_id"])
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]])


class GrandFinalTry:
    key: ClassVar[str] = "grand_final_try"
    family: ClassVar[str] = FINALS
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"
    RESULTS: ClassVar[list[str]] = ["any", "won", "lost"]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        if session.scalar(select(func.count()).where(Match.stage == GRAND_FINAL)) == 0:
            raise NoQuestionError
        return {"result": rng.choice(self.RESULTS)}

    def prompt(self, params: Params) -> str:
        which = {"any": "a", "won": "a winning", "lost": "a losing"}[params["result"]]
        return f"Name a player who scored a try in {which} grand final"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage == GRAND_FINAL, Appearance.tries > 0)
        )
        if params["result"] == "won":
            stmt = stmt.where(Match.winner_club_id == Appearance.club_id)
        elif params["result"] == "lost":
            stmt = stmt.where(Match.winner_club_id.is_not(None))
            stmt = stmt.where(Match.winner_club_id != Appearance.club_id)
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None  # one try in one game each: career decides


class HatTrickForClub:
    key: ClassVar[str] = "hat_trick_for_club"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "tries"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        clubs = sorted(
            set(session.scalars(select(Appearance.club_id).where(Appearance.tries >= 3)))
        )
        club_id = _choice(rng, clubs)
        return {"club_id": club_id, "club": _club_name(session, club_id)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who scored a hat-trick (3+ tries in a game) for the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = select(Appearance.player_id).where(
            Appearance.club_id == params["club_id"], Appearance.tries >= 3
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _club_games(session, [params["club_id"]], tries=True)  # fewer tries = rarer


class PlayedAlongside:
    key: ClassVar[str] = "played_alongside"
    family: ClassVar[str] = TEAMMATES
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"
    # Who to ask about: long careers, so most players have heard of them.
    MIN_STAR_GAMES: ClassVar[int] = 150

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        stars = list(
            session.execute(
                select(Player.id, Player.name)
                .where(Player.career_games + Player.prior_games_estimate >= self.MIN_STAR_GAMES)
                .where(Player.final_year > _latest_season(session) - TEAMMATE_SEASONS_BACK)
                .order_by(Player.id)
            )
        )
        pid, name = _choice(rng, stars)
        return {"player_id": pid, "player": name}

    def prompt(self, params: Params) -> str:
        return f"Name a player who played in the same team as {params['player']}"

    def _together(self, params: Params) -> Select[int, int]:
        mine, theirs = aliased(Appearance), aliased(Appearance)
        return (
            select(theirs.player_id, func.count())
            .join(
                mine,
                and_(mine.match_id == theirs.match_id, mine.club_id == theirs.club_id),
            )
            .where(mine.player_id == params["player_id"], theirs.player_id != params["player_id"])
            .group_by(theirs.player_id)
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return set(_games(self._together(params), session))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return _games(self._together(params), session)  # games together: one-off teammates


class FieldGoalForClub:
    key: ClassVar[str] = "field_goal_for_club"
    family: ClassVar[str] = SCORING
    min_answers: ClassVar[int | None] = 4  # field goals are rare: smaller answer sets are fine
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "field goals"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        clubs = sorted(
            set(session.scalars(select(Appearance.club_id).where(Appearance.field_goals > 0)))
        )
        club_id = _choice(rng, clubs)
        return {"club_id": club_id, "club": _club_name(session, club_id)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who kicked a field goal for the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = select(Appearance.player_id).where(
            Appearance.club_id == params["club_id"], Appearance.field_goals > 0
        )
        return set(session.scalars(stmt))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        stmt = (
            select(Appearance.player_id, func.sum(Appearance.field_goals))
            .where(Appearance.club_id == params["club_id"])
            .group_by(Appearance.player_id)
        )
        return _games(stmt, session)  # field goals for the club


# --- Skills: league-wide in one season, so they stay broad enough to have a go at ------


class SeasonSkill:
    """Did something at least once in a season, for any club. Subclasses say what."""

    key: ClassVar[str]
    family: ClassVar[str] = SKILLS
    min_answers: ClassVar[int | None] = 12
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str]
    SEASONS_BACK: ClassVar[int] = 5
    column: ClassVar[str]  # a count on PlayerSeason
    did: ClassVar[str]

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = session.scalars(select(PlayerSeason.season).distinct().where(self._count() > 0))
        return {"season": pick_season(rng, list(seasons), max_back=self.SEASONS_BACK)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who {self.did} in {params['season']}"

    def _count(self) -> ColumnElement[int]:
        return getattr(PlayerSeason, self.column)

    def _in_range(self, params: Params) -> ColumnElement[bool]:
        return PlayerSeason.season == params["season"]

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return set(self.relevant_games(session, params))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int]:
        return _games(
            select(PlayerSeason.player_id, func.sum(self._count()))
            .where(self._count() > 0, self._in_range(params))
            .group_by(PlayerSeason.player_id),
            session,
        )


class GoalInSeason(SeasonSkill):
    key: ClassVar[str] = "goal_in_season"
    context_unit: ClassVar[str] = "goals"
    column: ClassVar[str] = "goals"
    did: ClassVar[str] = "kicked a goal (conversion or penalty)"


class FieldGoalInSeason(SeasonSkill):
    key: ClassVar[str] = "field_goal_in_season"
    context_unit: ClassVar[str] = "field goals"
    column: ClassVar[str] = "field_goals"
    did: ClassVar[str] = "kicked a field goal"


class SinBinInSeason(SeasonSkill):
    key: ClassVar[str] = "sin_bin_in_season"
    context_unit: ClassVar[str] = "sin bins"
    column: ClassVar[str] = "sin_bins"
    did: ClassVar[str] = "was sin-binned"


class InterceptInSeason(SeasonSkill):
    key: ClassVar[str] = "intercept_in_season"
    context_unit: ClassVar[str] = "intercepts"
    column: ClassVar[str] = "intercepts"
    did: ClassVar[str] = "took an intercept"


class FortyTwentySince(SeasonSkill):
    """Too few in one season to be fair, so this one covers the last few."""

    key: ClassVar[str] = "forty_twenty_since"
    context_unit: ClassVar[str] = "40/20s"
    column: ClassVar[str] = "forty_twenties"
    did: ClassVar[str] = "kicked a 40/20"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        latest = session.scalar(select(func.max(PlayerSeason.season)).where(self._count() > 0))
        if latest is None:
            raise NoQuestionError
        return {"since": latest - rng.choice([2, 3, 4])}

    def prompt(self, params: Params) -> str:
        return f"Name a player who has {self.did} since the start of {params['since']}"

    def _in_range(self, params: Params) -> ColumnElement[bool]:
        return PlayerSeason.season >= params["since"]


class PlayedTwoPositions:
    """Started at least one game in each. Playing one of them only once = the clever pick."""

    key: ClassVar[str] = "two_positions"
    family: ClassVar[str] = POSITIONS
    min_answers: ClassVar[int | None] = 12
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "starts"  # in whichever of the two they played less

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        found = set(session.scalars(select(Appearance.position).distinct()))
        positions = sorted(p for p in found if p and p not in BENCH_ROLES)
        if len(positions) < 2:
            raise NoQuestionError
        a, b = sorted(rng.sample(positions, 2))
        return {"position_a": a, "position_b": b}

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who has started games at both {params['position_a']} "
            f"and {params['position_b']}"
        )

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return set(self.relevant_games(session, params))

    def relevant_games(self, session: Session, params: Params) -> dict[int, int]:
        clubs = session.scalars(select(Club.id)).all()
        a, b = (
            _games(
                select(Appearance.player_id, func.count())
                # Every club, spelled out so SQLite can use the (club, position) index.
                .where(Appearance.club_id.in_(clubs), Appearance.position == params[k])
                .group_by(Appearance.player_id),
                session,
            )
            for k in ("position_a", "position_b")
        )
        return {pid: min(a[pid], b[pid]) for pid in a.keys() & b.keys()}


# --- Names: no stats needed, so anyone can have a go ------------------------------------


def _spellings(session: Session) -> list[tuple[int, list[str]]]:
    """(player id, words of the name) for every spelling a player has appeared under."""
    rows = {(pid, name) for pid, name in session.execute(select(Player.id, Player.name))}
    aliases = select(PlayerAlias.player_id, PlayerAlias.name)
    rows |= {(pid, name) for pid, name in session.execute(aliases)}
    return [(pid, name.split()) for pid, name in sorted(rows) if len(name.split()) > 1]


def _surname_letters(words: list[str]) -> set[str]:
    """Both D and B for "Jack de Belin": either is a fair reading."""
    return {words[1][0].upper(), words[-1][0].upper()}


class NameQuestion:
    """Subclasses decide whether a name fits. Every spelling counts, so Matt and Matthew
    Dufty are both right. Nothing to count in context: fame alone decides rarity."""

    family: ClassVar[str] = NAMES
    min_answers: ClassVar[int | None] = 10
    spread_ratio: ClassVar[float] = 3.0
    context_unit: ClassVar[str] = "games"

    def fits(self, words: list[str], params: Params) -> bool:
        raise NotImplementedError

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        return {pid for pid, words in _spellings(session) if self.fits(words, params)}

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        return None


class FirstName(NameQuestion):
    key: ClassVar[str] = "first_name"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        shared: dict[str, set[int]] = {}
        for pid, words in _spellings(session):
            shared.setdefault(words[0], set()).add(pid)
        common = sorted(n for n, ids in shared.items() if len(ids) >= (self.min_answers or 0))
        if not common:
            raise NoQuestionError
        return {"first_name": rng.choice(common)}

    def prompt(self, params: Params) -> str:
        return f"Name a player whose first name is {params['first_name']}"

    def fits(self, words: list[str], params: Params) -> bool:
        return words[0] == params["first_name"]


class SurnameLetter(NameQuestion):
    key: ClassVar[str] = "surname_letter"
    min_answers: ClassVar[int | None] = 20

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return {"letter": rng.choice(string.ascii_uppercase)}

    def prompt(self, params: Params) -> str:
        return f"Name a player whose surname starts with {params['letter']}"

    def fits(self, words: list[str], params: Params) -> bool:
        return params["letter"] in _surname_letters(words)


class SameInitials(NameQuestion):
    key: ClassVar[str] = "same_initials"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return {}

    def prompt(self, params: Params) -> str:
        return "Name a player whose first name and surname start with the same letter"

    def fits(self, words: list[str], params: Params) -> bool:
        return words[0][0].upper() in _surname_letters(words)


class DoubleBarrelled(NameQuestion):
    key: ClassVar[str] = "double_barrelled"

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return {}

    def prompt(self, params: Params) -> str:
        return "Name a player with a double-barrelled surname (one with a hyphen)"

    def fits(self, words: list[str], params: Params) -> bool:
        return any("-" in w for w in words[1:])


# The newer kinds: the generator puts a couple in each day's set (see generator.LIMITS).
FEATURED = frozenset(
    {
        "goal_in_season",
        "field_goal_in_season",
        "sin_bin_in_season",
        "intercept_in_season",
        "forty_twenty_since",
        "two_positions",
        "first_name",
        "surname_letter",
        "same_initials",
        "double_barrelled",
    }
)
# No longer asked, but still here so days that used them keep working.
RETIRED = frozenset({"field_goal_for_club"})  # now league-wide: field_goal_in_season

TEMPLATES: dict[str, QuestionTemplate] = {
    t.key: t
    for t in (
        PlayedForBoth(),
        PositionAtClub(),
        PlayedForClubInSeason(),
        ScoredTryForClubInSeason(),
        PlayedInGrandFinal(),
        PremiershipWithClub(),
        FinalsTryForClub(),
        TryAgainstClubInSeason(),
        TriesInASeason(),
        TriesForClub(),
        GamesForClub(),
        ClubCount(),
        OneClubPlayer(),
        LostGrandFinal(),
        GrandFinalTry(),
        HatTrickForClub(),
        PlayedAlongside(),
        FieldGoalForClub(),
        GoalInSeason(),
        FieldGoalInSeason(),
        SinBinInSeason(),
        InterceptInSeason(),
        FortyTwentySince(),
        PlayedTwoPositions(),
        FirstName(),
        SurnameLetter(),
        SameInitials(),
        DoubleBarrelled(),
    )
}


@dataclass(frozen=True)
class Answers:
    """Every valid answer to one question, with what rarity needs to know about them."""

    career: dict[int, int]  # games, incl. veterans' estimated games before the data
    relevant: dict[int, int] | None  # count in the question's context (see context_unit)
    fame: dict[int, float]  # Player.fame


def answer_games(session: Session, template_key: str, params: Params) -> Answers:
    template = TEMPLATES[template_key]
    valid = template.valid_player_ids(session, params)
    rows = session.execute(
        select(Player.id, Player.career_games + Player.prior_games_estimate, Player.fame).where(
            Player.id.in_(valid)
        )
    ).all()
    career = {pid: games for pid, games, _ in rows}
    fame = {pid: f for pid, _, f in rows}
    relevant = template.relevant_games(session, params)
    if relevant is not None:
        relevant = {pid: relevant.get(pid, 0) for pid in career}
    return Answers(career, relevant, fame)
