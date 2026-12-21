"""The counting and extra match questions, on a tiny made-up league."""

import random

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import (
    ClubCount,
    FieldGoalForClub,
    GamesForClub,
    GrandFinalTry,
    HatTrickForClub,
    LostGrandFinal,
    OneClubPlayer,
    PlayedAlongside,
    PositionAtClub,
    PremiershipWithClub,
    TriesForClub,
    TriesInASeason,
)
from clearyon.models import Club, Player
from clearyon.pipeline.ingest import AppearanceRow, load_matches, load_rows
from tests.conftest import row
from tests.test_match_templates import _sides

ROWS = [
    row("Winger", "Storm", 2024, games=20, tries=20),
    row("Winger", "Storm", 2025, games=20, tries=10),
    *[
        row("Journeyman", c, y, games=5)
        for c, y in [("Storm", 2021), ("Eels", 2022), ("Titans", 2023), ("Knights", 2024)]
    ],
    *[row("Lifer", "Eels", y, games=20, tries=2) for y in range(2020, 2026)],
    row("Two Club", "Eels", 2024, games=10),
    row("Two Club", "Storm", 2025, games=10),
]


@pytest.fixture
def league(session: Session) -> Session:
    load_rows(session, ROWS)
    matches = _sides("gf", 2024, 30, "grand-final", "Storm", "Eels", 30, 13) + _sides(
        "r1", 2024, 1, "regular", "Eels", "Storm", 20, 10
    )
    appearances = [
        AppearanceRow("gf", "Winger", "Storm", tries=3, position="Winger"),
        AppearanceRow("gf", "Lifer", "Eels", tries=1, field_goals=1, position="Lock"),
        AppearanceRow("gf", "Two Club", "Eels", position="Interchange"),
        AppearanceRow("r1", "Lifer", "Eels", position="Hooker"),
        AppearanceRow("r1", "Two Club", "Eels", position="Lock"),
        AppearanceRow("r1", "Winger", "Storm"),
    ]
    load_matches(session, matches, appearances)
    return session


def _ids(session: Session, *names: str) -> set[int]:
    return set(session.scalars(select(Player.id).where(Player.name.in_(names))))


def _club(session: Session, name: str) -> int:
    return session.scalars(select(Club.id).where(Club.name == name)).one()


def test_tries_in_a_season_counts_one_season(league: Session):
    assert TriesInASeason().valid_player_ids(league, {"tries": 15}) == _ids(league, "Winger")
    assert TriesInASeason().valid_player_ids(league, {"tries": 25}) == set()


def test_tries_and_games_for_club_add_up_seasons(league: Session):
    storm, eels = _club(league, "Storm"), _club(league, "Eels")
    tries = TriesForClub().valid_player_ids(league, {"club_id": storm, "tries": 30})
    assert tries == _ids(league, "Winger")
    games = GamesForClub().valid_player_ids(league, {"club_id": eels, "games": 100})
    assert games == _ids(league, "Lifer")


def test_count_prompts_say_where_the_data_starts(league: Session):
    params = TriesForClub().sample_params(random.Random(0), league)
    assert params["since"] == 2020
    assert "(since 2020)" in TriesForClub().prompt(params)


def test_club_count_and_one_club_players(league: Session):
    assert ClubCount().valid_player_ids(league, {"clubs": 4}) == _ids(league, "Journeyman")
    eels, storm = _club(league, "Eels"), _club(league, "Storm")
    assert OneClubPlayer().valid_player_ids(league, {"club_id": eels}) == _ids(league, "Lifer")
    assert OneClubPlayer().valid_player_ids(league, {"club_id": storm}) == set()  # 40 games


def test_lost_grand_final(league: Session):
    params = LostGrandFinal().sample_params(random.Random(0), league)
    assert params["club"] == "Eels"  # the only grand final loser
    assert LostGrandFinal().valid_player_ids(league, params) == _ids(league, "Lifer", "Two Club")


@pytest.mark.parametrize(
    ("result", "names"),
    [("any", {"Winger", "Lifer"}), ("won", {"Winger"}), ("lost", {"Lifer"})],
)
def test_grand_final_tries(league: Session, result: str, names: set[str]):
    valid = GrandFinalTry().valid_player_ids(league, {"result": result})
    assert valid == _ids(league, *names)


def test_hat_trick_and_field_goal(league: Session):
    storm, eels = _club(league, "Storm"), _club(league, "Eels")
    assert HatTrickForClub().valid_player_ids(league, {"club_id": storm}) == _ids(league, "Winger")
    assert HatTrickForClub().valid_player_ids(league, {"club_id": eels}) == set()
    assert FieldGoalForClub().valid_player_ids(league, {"club_id": eels}) == _ids(league, "Lifer")


def test_played_alongside_counts_games_together(league: Session):
    lifer = next(iter(_ids(league, "Lifer")))
    params = {"player_id": lifer, "player": "Lifer"}
    two_club = next(iter(_ids(league, "Two Club")))
    assert PlayedAlongside().valid_player_ids(league, params) == {two_club}  # not himself
    assert PlayedAlongside().relevant_games(league, params) == {two_club: 2}


def test_position_counts_every_start_not_just_the_usual_spot(league: Session):
    eels = _club(league, "Eels")
    lock = PositionAtClub().valid_player_ids(league, {"club_id": eels, "position": "Lock"})
    assert lock == _ids(league, "Lifer", "Two Club")
    hooker = PositionAtClub().valid_player_ids(league, {"club_id": eels, "position": "Hooker"})
    assert hooker == _ids(league, "Lifer")  # one start there is enough
    bench = PositionAtClub().valid_player_ids(league, {"club_id": eels, "position": "Interchange"})
    assert bench == _ids(league, "Two Club")  # (bench roles are never asked about)


def test_grand_final_and_teammate_questions_stay_recent(session: Session):
    # An old grand final (2015) and a star who retired long ago: neither may be asked about.
    stars = [row("Old Star", "Knights", 2015, games=200), row("New Star", "Storm", 2024, games=200)]
    load_rows(session, [*ROWS, *stars])
    matches = _sides("gf", 2024, 30, "grand-final", "Storm", "Eels", 30, 13) + _sides(
        "old-gf", 2015, 30, "grand-final", "Titans", "Knights", 20, 10
    )
    load_matches(session, matches, [])
    picks = [random.Random(seed) for seed in range(30)]
    assert {LostGrandFinal().sample_params(r, session)["club"] for r in picks} == {"Eels"}
    winners = {PremiershipWithClub().sample_params(r, session)["club"] for r in picks}
    assert winners == {"Storm"}
    named = {PlayedAlongside().sample_params(r, session)["player"] for r in picks}
    assert named == {"New Star"}
