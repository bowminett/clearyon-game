"""The newer question kinds: skills in a season, two positions, and names."""

import random

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import (
    DoubleBarrelled,
    FieldGoalInSeason,
    FirstName,
    FortyTwentySince,
    GoalInSeason,
    NoQuestionError,
    PlayedTwoPositions,
    SameInitials,
    SinBinInSeason,
    SurnameLetter,
)
from clearyon.models import Player, PlayerSeason
from clearyon.pipeline.ingest import AppearanceRow, MatchRow, SeasonRow, load_matches, load_rows


def _row(name: str, club: str, season: int, player_id: str | None = None, **counts) -> SeasonRow:
    return SeasonRow(player_id or name, name, "Prop", club, season, games=10, **counts)


def _names(session: Session, ids) -> set[str]:
    return {p.name for p in session.scalars(select(Player).where(Player.id.in_(ids)))}


@pytest.fixture
def skills(session: Session) -> Session:
    rows = [
        # Changed club mid-season: both halves count.
        _row("Kicker", "Storm", 2024, goals=30, field_goals=1),
        _row("Kicker", "Eels", 2024, goals=12),
        _row("Hothead", "Eels", 2024, sin_bins=2),
        _row("Hothead", "Eels", 2023, forty_twenties=1),
        _row("Old Boot", "Eels", 2015, field_goals=3, forty_twenties=4),
    ]
    load_rows(session, rows)
    return session


def test_skills_count_any_club_in_that_season(skills: Session):
    kicker = skills.scalars(select(Player.id).where(Player.name == "Kicker")).one()
    assert GoalInSeason().relevant_games(skills, {"season": 2024}) == {kicker: 42}
    ids = FieldGoalInSeason().valid_player_ids(skills, {"season": 2024})
    assert _names(skills, ids) == {"Kicker"}
    ids = SinBinInSeason().valid_player_ids(skills, {"season": 2024})
    assert _names(skills, ids) == {"Hothead"}


def test_forty_twenty_covers_every_season_since(skills: Session):
    ids = FortyTwentySince().valid_player_ids(skills, {"since": 2022})
    assert _names(skills, ids) == {"Hothead"}
    ids = FortyTwentySince().valid_player_ids(skills, {"since": 2015})
    assert _names(skills, ids) == {"Hothead", "Old Boot"}


def test_no_skill_data_means_no_question(seeded: Session):
    for template in (GoalInSeason(), FortyTwentySince()):
        with pytest.raises(NoQuestionError):
            template.sample_params(random.Random(0), seeded)


def test_reingesting_replaces_skill_counts(skills: Session):
    load_rows(skills, [_row("Hothead", "Eels", 2024, sin_bins=1)])
    counts = skills.scalars(select(PlayerSeason.sin_bins).where(PlayerSeason.season == 2024))
    assert sorted(counts) == [0, 0, 1]


def test_two_positions_needs_a_start_in_each(session: Session):
    load_rows(session, [_row(n, "Storm", 2024) for n in ("Utility", "Specialist", "Sub")])
    load_rows(session, [_row("Opponent", "Eels", 2024)])
    matches, appearances = [], []
    for i in range(3):
        matches += [
            MatchRow(f"m{i}", 2024, i, "regular", "Storm", True, 10),
            MatchRow(f"m{i}", 2024, i, "regular", "Eels", False, 0),
        ]
        spot = "Hooker" if i == 0 else "Lock"
        appearances += [
            AppearanceRow(f"m{i}", "Utility", "Storm", position=spot),
            AppearanceRow(f"m{i}", "Specialist", "Storm", position="Hooker"),
            AppearanceRow(f"m{i}", "Sub", "Storm", position="Interchange" if i else "Lock"),
        ]
    load_matches(session, matches, appearances)
    utility = session.scalars(select(Player.id).where(Player.name == "Utility")).one()
    params = {"position_a": "Hooker", "position_b": "Lock"}
    assert PlayedTwoPositions().relevant_games(session, params) == {utility: 1}
    assert PlayedTwoPositions().sample_params(random.Random(0), session) == params


@pytest.fixture
def named(session: Session) -> Session:
    rows = [
        _row("Matthew Dufty", "Storm", 2023, player_id="1"),
        _row("Matt Dufty", "Storm", 2024, player_id="1"),
        _row("Jack de Belin", "Storm", 2024),
        _row("Addin Fonua-Blake", "Storm", 2024),
        _row("Matt Moylan", "Storm", 2024),
    ]
    load_rows(session, rows)
    return session


def test_first_name_accepts_every_spelling(named: Session):
    t = FirstName()
    assert _names(named, t.valid_player_ids(named, {"first_name": "Matthew"})) == {"Matt Dufty"}
    ids = t.valid_player_ids(named, {"first_name": "Matt"})
    assert _names(named, ids) == {"Matt Dufty", "Matt Moylan"}


def test_surname_questions(named: Session):
    t = SurnameLetter()
    assert _names(named, t.valid_player_ids(named, {"letter": "B"})) == {"Jack de Belin"}
    ids = t.valid_player_ids(named, {"letter": "D"})
    assert _names(named, ids) == {"Jack de Belin", "Matt Dufty"}
    assert _names(named, SameInitials().valid_player_ids(named, {})) == {"Matt Moylan"}
    assert _names(named, DoubleBarrelled().valid_player_ids(named, {})) == {"Addin Fonua-Blake"}
