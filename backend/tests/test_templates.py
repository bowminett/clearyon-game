from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import PlayedForBoth, ScoredTryForClubInSeason
from clearyon.models import Club, Player
from clearyon.pipeline.ingest import load_rows
from tests.conftest import row


def _ids(session: Session) -> dict[str, int]:
    return {p.name: p.id for p in session.scalars(select(Player))}


def _club(session: Session, name: str) -> int:
    return session.scalars(select(Club.id).where(Club.name == name)).one()


def test_played_for_both(session: Session):
    load_rows(
        session,
        [
            row("Both", "Storm", 2025),
            row("Both", "Eels", 2026),
            row("Storm only", "Storm", 2025),
        ],
    )
    params = {"club_a_id": _club(session, "Storm"), "club_b_id": _club(session, "Eels")}
    assert PlayedForBoth().valid_player_ids(session, params) == {_ids(session)["Both"]}


def test_scored_try_only_counts_that_club_and_season(session: Session):
    load_rows(
        session,
        [
            row("Scorer", "Storm", 2025, tries=2),
            row("No tries", "Storm", 2025, tries=0),
            row("Wrong year", "Storm", 2026, tries=5),
        ],
    )
    params = {"club_id": _club(session, "Storm"), "season": 2025}
    assert ScoredTryForClubInSeason().valid_player_ids(session, params) == {_ids(session)["Scorer"]}
