"""Question templates: each is a parameterised SQL query for "who are the valid answers?".

Add a new question type by writing a class with `key`, `sample_params`, `prompt`,
`valid_player_ids` and `relevant_games`, then adding it to `TEMPLATES`.

`sample_params` raises `NoQuestionError` when the data can't support that template (e.g. no
match data loaded), and the generator moves on to other templates.
"""

import random
from typing import Any, ClassVar, Protocol

from sqlalchemy import Select, and_, distinct, func, or_, select
from sqlalchemy.orm import Session, aliased

from clearyon.models import Appearance, Club, Match, Player, PlayerSeason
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
# Grand finals are one famous match each, so they may go back through all the data.


class NoQuestionError(Exception):
    """The data has nothing this template could ask about."""


class QuestionTemplate(Protocol):
    key: ClassVar[str]
    # Fewest valid answers for a question to be fair. None = the generator's default.
    min_answers: ClassVar[int | None]
    # How much more the busiest answer must have played than the quietest (see
    # generator.has_good_spread). "100+ games" questions start high, so they need less.
    spread_ratio: ClassVar[float]

    def sample_params(self, rng: random.Random, session: Session) -> Params: ...
    def prompt(self, params: Params) -> str: ...
    def valid_player_ids(self, session: Session, params: Params) -> set[int]: ...

    def relevant_games(self, session: Session, params: Params) -> dict[int, int] | None:
        """Games each player played in the question's context (e.g. for that club).

        Feeds rarity: few games in context = a cleverer answer. None = no useful
        context (every answer played the same one game), so career games decide.
        """
        ...


def _games(stmt: Select[int, int], session: Session) -> dict[int, int]:
    return {pid: games for pid, games in session.execute(stmt)}


def _club_games(session: Session, club_ids: list[int], season: int | None = None) -> dict[int, int]:
    stmt = (
        select(PlayerSeason.player_id, func.sum(PlayerSeason.games))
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
    min_answers: ClassVar[int | None] = 3  # club switchers are scarce, so allow smaller answer sets
    spread_ratio: ClassVar[float] = 3.0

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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        positions = sorted(
            p
            for p in session.scalars(select(Appearance.position).distinct())
            if p and p not in BENCH_ROLES
        )
        return {"club_id": club.id, "club": club.name, "position": _choice(rng, positions)}

    def prompt(self, params: Params) -> str:
        return (
            f"Name a player who started a game at {params['position']} for the {params['club']} "
            "(starting jersey only: off the bench or moving mid-game doesn't count)"
        )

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
    max_back: ClassVar[int] = CLUB_IN_SEASON_SEASONS_BACK
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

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
        return _club_games(session, [params["club_id"]], params["season"])


def _choice[T](rng: random.Random, options: list[T]) -> T:
    if not options:
        raise NoQuestionError
    return rng.choice(options)


def _club_name(session: Session, club_id: int) -> str:
    return session.get_one(Club, club_id).name


# --- Match-level questions (need the matches/appearances tables) ---------------------


class PlayedInGrandFinal:
    key: ClassVar[str] = "grand_final_in_season"
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = list(session.scalars(select(Match.season).where(Match.stage == GRAND_FINAL)))
        return {"season": pick_season(rng, seasons)}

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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        winners = sorted(
            {
                club_id
                for club_id in session.scalars(
                    select(Match.winner_club_id).where(Match.stage == GRAND_FINAL)
                )
                if club_id is not None  # a drawn grand final has no winner
            }
        )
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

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
            select(Appearance.player_id, func.count())
            .join(Match)
            .where(Match.stage != REGULAR, Appearance.club_id == params["club_id"])
            .group_by(Appearance.player_id)
        )
        return _games(stmt, session)  # finals games for the club


class TryAgainstClubInSeason:
    key: ClassVar[str] = "try_against_club_in_season"
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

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
        return None  # a try or two each: career games tell answers apart better


# --- Counting questions ("N or more ...") -------------------------------------------
# Careers before the first scraped season aren't in the data, so totals say "since <year>".


def _first_season(session: Session) -> int:
    first = session.scalar(select(func.min(PlayerSeason.season)))
    if first is None:
        raise NoQuestionError
    return first


class TriesInASeason:
    key: ClassVar[str] = "tries_in_a_season"
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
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
        return _club_games(session, [params["club_id"]])  # got there in fewer games = rarer


class GamesForClub:
    key: ClassVar[str] = "games_for_club"
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 1.5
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        losers = sorted(
            {
                loser
                for home, away, winner in session.execute(
                    select(Match.home_club_id, Match.away_club_id, Match.winner_club_id).where(
                        Match.stage == GRAND_FINAL, Match.winner_club_id.is_not(None)
                    )
                )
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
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
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0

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
        return _club_games(session, [params["club_id"]])


class PlayedAlongside:
    key: ClassVar[str] = "played_alongside"
    min_answers: ClassVar[int | None] = None
    spread_ratio: ClassVar[float] = 3.0
    # Who to ask about: long careers, so most players have heard of them.
    MIN_STAR_GAMES: ClassVar[int] = 150

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        stars = list(
            session.execute(
                select(Player.id, Player.name)
                .where(Player.career_games + Player.prior_games_estimate >= self.MIN_STAR_GAMES)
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
    min_answers: ClassVar[int | None] = 4  # field goals are rare: smaller answer sets are fine
    spread_ratio: ClassVar[float] = 3.0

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
        return _club_games(session, [params["club_id"]])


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
    )
}


def answer_games(
    session: Session, template_key: str, params: Params
) -> tuple[dict[int, int], dict[int, int] | None]:
    """Every valid answer's (career games, games in the question's context or None).

    Career games include `Player.prior_games_estimate` for veterans of the first season.
    """
    template = TEMPLATES[template_key]
    valid = template.valid_player_ids(session, params)
    rows = session.execute(
        select(Player.id, Player.career_games + Player.prior_games_estimate).where(
            Player.id.in_(valid)
        )
    )
    career = {pid: games for pid, games in rows}  # including veterans' estimated earlier games
    relevant = template.relevant_games(session, params)
    if relevant is not None:
        relevant = {pid: relevant.get(pid, 0) for pid in career}
    return career, relevant
