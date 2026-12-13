import pytest

from clearyon.game.rarity import (
    HIT_UP,
    LINE_BREAK,
    MATCH_WINNER,
    TACKLE_BREAK,
    TRY_TIME,
    Band,
    award,
    band_for_score,
    blend,
    crowd_weight,
    match_winner,
    static_scores,
)


def test_fewest_games_is_rarest_and_most_is_zero():
    scores = static_scores({1: 200, 2: 50, 3: 5})
    assert scores == {1: 0, 2: 50, 3: 100}


def test_ties_share_a_score():
    scores = static_scores({1: 10, 2: 10, 3: 100})
    assert scores[1] == scores[2]
    assert scores[3] == 0


def test_single_and_empty():
    assert static_scores({}) == {}
    assert static_scores({7: 3}) == {7: 100}


@pytest.mark.parametrize(
    ("guesses", "expected"), [(0, 0.0), (250, 0.35), (500, 0.7), (10_000, 0.7)]
)
def test_crowd_weight_ramps_up_then_caps(guesses: int, expected: float):
    assert crowd_weight(guesses) == pytest.approx(expected)


def test_blend_with_no_weight_is_static_score():
    assert blend(80, pick_share=0.9, weight=0.0) == 80


def test_blend_rewards_answers_nobody_picked():
    assert blend(50, pick_share=0.0, weight=0.5) == 75


# --- Bands --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "band"),
    [
        (0, HIT_UP),
        (39, HIT_UP),
        (40, TACKLE_BREAK),
        (70, LINE_BREAK),
        (90, TRY_TIME),
        (100, TRY_TIME),
    ],
)
def test_band_thresholds(score: int, band: Band):
    assert band_for_score(score) == band


def test_unique_rarest_is_match_winner():
    games = {1: 200, 2: 100, 3: 50, 4: 2}
    assert award(4, games) == MATCH_WINNER
    assert award(1, games) == HIT_UP


def test_tie_without_a_choice_has_no_match_winner():
    games = {1: 200, 2: 2, 3: 2}
    assert match_winner(games) is None
    assert award(2, games) == award(3, games) == TRY_TIME


def test_manual_choice_breaks_a_tie():
    games = {1: 200, 2: 2, 3: 2}
    assert award(3, games, chosen=3) == MATCH_WINNER
    assert award(2, games, chosen=3) == TRY_TIME


def test_choice_that_is_not_a_valid_answer_is_ignored():
    assert match_winner({1: 5, 2: 9}, chosen=99) == 1
