"""Question templates: each is a parameterised SQL query for "who are the valid answers?".

Add a new question type by writing a class with `key`, `sample_params`, `prompt` and
`valid_player_ids`, then adding it to `TEMPLATES`.
"""

import random
from typing import Any, ClassVar, Protocol

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from clearyon.models import Club, Player, PlayerSeason
from clearyon.pipeline.ingest import BENCH_ROLES

Params = dict[str, Any]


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


TEMPLATES: dict[str, QuestionTemplate] = {
    t.key: t
    for t in (
        PlayedForBoth(),
        PositionAtClub(),
        PlayedForClubInSeason(),
        ScoredTryForClubInSeason(),
    )
}
