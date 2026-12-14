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
    blended_scores,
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


# Scores below are obscurity (higher = rarer), as `award` and friends take them.


def test_unique_rarest_is_match_winner():
    scores = {1: 0, 2: 40, 3: 75, 4: 100}
    assert award(4, scores) == MATCH_WINNER
    assert award(1, scores) == HIT_UP


def test_tie_without_a_choice_has_no_match_winner():
    scores = {1: 0, 2: 100, 3: 100}
    assert match_winner(scores) is None
    assert award(2, scores) == award(3, scores) == TRY_TIME


def test_manual_choice_breaks_a_tie():
    scores = {1: 0, 2: 100, 3: 100}
    assert award(3, scores, chosen=3) == MATCH_WINNER
    assert award(2, scores, chosen=3) == TRY_TIME


def test_choice_that_is_not_a_valid_answer_is_ignored():
    assert match_winner({1: 100, 2: 0}, chosen=99) == 1


# --- Blending context games with career games --------------------------------------

STAR, STALWART, JOURNEYMAN, NOBODY = 1, 2, 3, 4
CAREER = {STAR: 300, STALWART: 200, JOURNEYMAN: 120, NOBODY: 3}
AT_CLUB = {STAR: 5, STALWART: 200, JOURNEYMAN: 60, NOBODY: 3}


def test_star_with_a_short_stint_beats_the_club_stalwart():
    scores = blended_scores(AT_CLUB, CAREER)
    assert scores[STAR] > scores[STALWART]


def test_a_true_unknown_still_beats_a_famous_short_stint():
    scores = blended_scores(AT_CLUB, CAREER)
    assert scores[NOBODY] > scores[STAR]
    assert award(NOBODY, scores) == MATCH_WINNER


def test_no_context_falls_back_to_career_games():
    scores = blended_scores(None, CAREER)
    assert scores[STAR] == 0
    assert scores[NOBODY] == 100


def test_blending_breaks_career_ties():
    career = {1: 50, 2: 50, 3: 300}
    at_club = {1: 2, 2: 40, 3: 300}
    assert match_winner(blended_scores(at_club, career)) == 1


# --- Hand-set tiers ------------------------------------------------------------------


def test_override_beats_the_algorithm():
    scores = {1: 0, 2: 40, 3: 100}
    assert award(1, scores, overrides={1: LINE_BREAK}) == LINE_BREAK


def test_demoting_the_rarest_hands_match_winner_to_the_next():
    scores = {1: 0, 2: 80, 3: 100}
    overrides = {3: HIT_UP}
    assert award(3, scores, overrides=overrides) == HIT_UP
    assert award(2, scores, overrides=overrides) == MATCH_WINNER


def test_chosen_winner_beats_an_override():
    scores = {1: 0, 2: 100}
    assert award(1, scores, chosen=1, overrides={1: HIT_UP}) == MATCH_WINNER
