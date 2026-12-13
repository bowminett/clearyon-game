import pytest

from clearyon.game.rarity import blend, crowd_weight, static_scores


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
