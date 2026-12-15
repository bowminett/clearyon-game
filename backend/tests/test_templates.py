import random

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import (
    NoQuestionError,
    PlayedForBoth,
    PlayedForClubInSeason,
    PremiershipWithClub,
    ScoredTryForClubInSeason,
    answer_games,
    pick_season,
)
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


def test_relevant_games_count_only_the_question_context(session: Session):
    load_rows(
        session,
        [
            row("Star", "Storm", 2024, games=25),
            row("Star", "Eels", 2025, games=3),
            row("Eels lifer", "Eels", 2024, games=24),
            row("Eels lifer", "Eels", 2025, games=22),
        ],
    )
    ids = _ids(session)
    eels = _club(session, "Eels")
    assert PremiershipWithClub().relevant_games(session, {"club_id": eels}) == {
        ids["Star"]: 3,
        ids["Eels lifer"]: 46,
    }
    in_season = PlayedForClubInSeason().relevant_games(session, {"club_id": eels, "season": 2025})
    assert in_season == {ids["Star"]: 3, ids["Eels lifer"]: 22}


def test_answer_games_pairs_career_and_context(session: Session):
    load_rows(
        session,
        [row("Star", "Storm", 2024, games=25), row("Star", "Eels", 2025, games=3)],
    )
    eels = _club(session, "Eels")
    answers = answer_games(session, "club_in_season", {"club_id": eels, "season": 2025})
    star = _ids(session)["Star"]
    assert answers.career == {star: 28 + 100}  # 2024 is this data's first season: veteran bump
    assert answers.relevant == {star: 3}
    assert answers.fame[star] > 0


def test_season_picks_lean_recent():
    seasons = list(range(2010, 2027))  # 17 seasons: the latest 10 are "recent"
    rng = random.Random(1)
    picks = [pick_season(rng, seasons) for _ in range(5000)]
    recent_share = sum(p >= 2017 for p in picks) / len(picks)
    assert 0.80 < recent_share < 0.90  # 10 / (10 + 7 * 0.25) = 0.85
    assert min(picks) == 2010  # throwbacks still happen


def test_no_seasons_means_no_question():
    with pytest.raises(NoQuestionError):
        pick_season(random.Random(0), [])


def test_rarity_counts_veterans_estimated_games(session: Session):
    load_rows(
        session,
        [
            row("Veteran", "Eels", 2010, games=20),
            row("Veteran", "Storm", 2011, games=10),
            row("Newcomer", "Eels", 2011, games=20),
            row("Newcomer", "Storm", 2012, games=10),
        ],
    )
    params = {"club_a_id": _club(session, "Eels"), "club_b_id": _club(session, "Storm")}
    career = answer_games(session, "played_for_both", params).career
    ids = _ids(session)
    assert career == {ids["Veteran"]: 30 + 80, ids["Newcomer"]: 30}


def test_specific_season_questions_stay_recent():
    seasons = list(range(2010, 2027))
    rng = random.Random(3)
    picks = {pick_season(rng, seasons, max_back=2) for _ in range(500)}
    assert picks == {2025, 2026}
