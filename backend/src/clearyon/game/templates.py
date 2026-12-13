"""Question templates: each is a parameterised SQL query for "who are the valid answers?".

Add a new question type by writing a class with `key`, `sample_params`, `prompt` and
`valid_player_ids`, then adding it to `TEMPLATES`.

`sample_params` raises `NoQuestionError` when the data can't support that template (e.g. no
match data loaded), and the generator moves on to other templates.
"""

import random
from typing import Any, ClassVar, Protocol

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.orm import Session

from clearyon.models import Appearance, Club, Match, Player, PlayerSeason
from clearyon.pipeline.ingest import BENCH_ROLES

Params = dict[str, Any]

GRAND_FINAL = "grand-final"
REGULAR = "regular"


class NoQuestionError(Exception):
    """The data has nothing this template could ask about."""


class QuestionTemplate(Protocol):
    key: ClassVar[str]
    # Fewest valid answers for a question to be fair. None = the generator's default.
    min_answers: ClassVar[int | None]

    def sample_params(self, rng: random.Random, session: Session) -> Params: ...
    def prompt(self, params: Params) -> str: ...
    def valid_player_ids(self, session: Session, params: Params) -> set[int]: ...


def _random_club(rng: random.Random, session: Session, exclude: int | None = None) -> Club:
    clubs = [c for c in session.scalars(select(Club).order_by(Club.id)) if c.id != exclude]
    return rng.choice(clubs)


class PlayedForBoth:
    key: ClassVar[str] = "played_for_both"
    min_answers: ClassVar[int | None] = 3  # club switchers are scarce, so allow smaller answer sets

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


class PositionAtClub:
    key: ClassVar[str] = "position_at_club"
    min_answers: ClassVar[int | None] = None

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        positions = sorted(
            p
            for p in session.scalars(select(Player.position).distinct())
            if p and p not in BENCH_ROLES
        )
        return {"club_id": club.id, "club": club.name, "position": rng.choice(positions)}

    def prompt(self, params: Params) -> str:
        return f"Name a {params['position']} who played for the {params['club']}"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(PlayerSeason.player_id)
            .distinct()
            .join(Player)
            .where(PlayerSeason.club_id == params["club_id"])
            .where(Player.position == params["position"])
        )
        return set(session.scalars(stmt))


class PlayedForClubInSeason:
    key: ClassVar[str] = "club_in_season"
    min_answers: ClassVar[int | None] = None

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        club = _random_club(rng, session)
        seasons = sorted(session.scalars(select(PlayerSeason.season).distinct()))
        return {"club_id": club.id, "club": club.name, "season": rng.choice(seasons)}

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


class ScoredTryForClubInSeason:
    key: ClassVar[str] = "try_for_club_in_season"
    min_answers: ClassVar[int | None] = None

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        return PlayedForClubInSeason().sample_params(rng, session)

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

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = sorted(session.scalars(select(Match.season).where(Match.stage == GRAND_FINAL)))
        return {"season": _choice(rng, seasons)}

    def prompt(self, params: Params) -> str:
        return f"Name a player who played in the {params['season']} grand final"

    def valid_player_ids(self, session: Session, params: Params) -> set[int]:
        stmt = (
            select(Appearance.player_id)
            .join(Match)
            .where(Match.stage == GRAND_FINAL, Match.season == params["season"])
        )
        return set(session.scalars(stmt))


class PremiershipWithClub:
    key: ClassVar[str] = "premiership_with_club"
    min_answers: ClassVar[int | None] = None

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


class FinalsTryForClub:
    key: ClassVar[str] = "finals_try_for_club"
    min_answers: ClassVar[int | None] = None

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


class TryAgainstClubInSeason:
    key: ClassVar[str] = "try_against_club_in_season"
    min_answers: ClassVar[int | None] = None

    def sample_params(self, rng: random.Random, session: Session) -> Params:
        seasons = sorted(set(session.scalars(select(Match.season))))
        season = _choice(rng, seasons)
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
    )
}
