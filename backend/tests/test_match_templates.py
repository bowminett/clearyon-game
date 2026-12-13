"""Questions built on match data: grand finals, premierships, finals tries."""

import random

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.generator import generate_puzzle
from clearyon.game.templates import (
    FinalsTryForClub,
    NoQuestionError,
    PlayedInGrandFinal,
    PremiershipWithClub,
    TryAgainstClubInSeason,
)
from clearyon.models import Club, Player
from clearyon.pipeline.ingest import AppearanceRow, MatchRow, load_matches, load_rows
from tests.conftest import row

ROWS = [
    row("Storm Winner", "Storm", 2024, tries=3),
    row("Storm Bench", "Storm", 2024),
    row("Eels Loser", "Eels", 2024, tries=1),
    row("Eels Regular", "Eels", 2024, tries=4),
]


def _sides(mid, season, rnd, stage, home, away, hs, as_):
    return [
        MatchRow(mid, season, rnd, stage, home, True, hs),
        MatchRow(mid, season, rnd, stage, away, False, as_),
    ]


@pytest.fixture
def finals(session: Session) -> Session:
    load_rows(session, ROWS)
    matches = _sides("gf", 2024, 30, "grand-final", "Storm", "Eels", 24, 10) + _sides(
        "r1", 2024, 1, "regular", "Eels", "Storm", 30, 0
    )
    appearances = [
        AppearanceRow("gf", "Storm Winner", "Storm", 2),
        AppearanceRow("gf", "Storm Bench", "Storm", 0),
        AppearanceRow("gf", "Eels Loser", "Eels", 1),
        AppearanceRow("r1", "Eels Regular", "Eels", 4),
        AppearanceRow("r1", "Storm Winner", "Storm", 0),
    ]
    load_matches(session, matches, appearances)
    return session


def _names(session: Session, ids: set[int]) -> set[str]:
    return {p.name for p in session.scalars(select(Player).where(Player.id.in_(ids)))}


def _club(session: Session, name: str) -> int:
    return session.scalars(select(Club.id).where(Club.name == name)).one()


def test_played_in_grand_final_counts_both_teams(finals: Session):
    ids = PlayedInGrandFinal().valid_player_ids(finals, {"season": 2024})
    assert _names(finals, ids) == {"Storm Winner", "Storm Bench", "Eels Loser"}


def test_premiership_only_counts_the_winning_side(finals: Session):
    t = PremiershipWithClub()
    params = t.sample_params(random.Random(0), finals)
    assert params["club"] == "Storm"  # the only grand final winner in the data
    assert _names(finals, t.valid_player_ids(finals, params)) == {"Storm Winner", "Storm Bench"}


def test_finals_try_ignores_regular_season(finals: Session):
    eels = {"club_id": _club(finals, "Eels")}
    assert _names(finals, FinalsTryForClub().valid_player_ids(finals, eels)) == {"Eels Loser"}


def test_try_against_club(finals: Session):
    params = {"club_id": _club(finals, "Storm"), "season": 2024}
    ids = TryAgainstClubInSeason().valid_player_ids(finals, params)
    assert _names(finals, ids) == {"Eels Loser", "Eels Regular"}


def test_no_match_data_means_no_question(seeded: Session):
    with pytest.raises(NoQuestionError):
        PlayedInGrandFinal().sample_params(random.Random(0), seeded)


def test_generator_skips_templates_without_data(seeded: Session):
    from datetime import date

    puzzle = generate_puzzle(seeded, date(2026, 1, 1))
    assert len(puzzle.questions) == 5
