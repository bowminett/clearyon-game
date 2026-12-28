import pytest

from clearyon.game.rarity import (
    HIT_UP,
    LINE_BREAK,
    MATCH_WINNER,
    TRY_TIME,
    award,
    blend,
    crowd_weight,
    fame_score,
    hit_up_count,
    match_winner,
    obscurity_scores,
    rank_band,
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
    ("pool", "hit_ups"), [(5, 0), (10, 0), (11, 2), (20, 3), (37, 5), (200, 5)]
)
def test_only_a_handful_of_hit_ups(pool: int, hit_ups: int):
    assert hit_up_count(pool) == hit_ups


def _bands(pool: int) -> list[str]:
    scores = list(range(pool))  # distinct obscurities, most obvious first
    return [rank_band(s, scores).key for s in scores]


def test_big_pool_skews_to_the_middle():
    bands = _bands(40)
    counts = {b: bands.count(b) for b in set(bands)}
    assert counts["hit_up"] == 5
    assert counts["tackle_break"] + counts["line_break"] >= 0.7 * 40
    assert bands == sorted(bands, key=["hit_up", "tackle_break", "line_break", "try_time"].index)


def test_small_pool_is_rare_and_tiny_pool_rarer():
    assert "hit_up" not in _bands(8)
    assert set(_bands(4)) <= {"line_break", "try_time"}


def test_tied_answers_share_a_band():
    scores = [0, 0, 0, 0, 0, 0, 0, 50, 60, 70, 80, 90]
    assert {rank_band(0, scores)} == {HIT_UP}


# Scores below are obscurity (higher = rarer), as `award` and friends take them.


def test_unique_rarest_is_match_winner():
    scores = {1: 0, 2: 40, 3: 75, 4: 100}
    assert award(4, scores) == MATCH_WINNER
    assert award(1, scores) == LINE_BREAK  # only 4 answers: none is easy to find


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


# --- Fame and obscurity ---------------------------------------------------------------


def test_recent_games_count_more_than_old_ones():
    recent = fame_score([(2026, 20, 0)], latest=2026)
    old = fame_score([(2016, 20, 0)], latest=2026)
    assert recent == 20
    assert old == pytest.approx(20 * 0.15)  # faded down to the floor, not to nothing


def test_a_retired_regular_is_rarer_than_a_shorter_current_career():
    retired = fame_score([(s, 24, 2) for s in range(2010, 2017)], latest=2026)
    current = fame_score([(2025, 20, 2), (2026, 20, 2)], latest=2026)
    assert retired < current


def test_tries_and_position_add_fame():
    prop = fame_score([(2026, 20, 0)], latest=2026, position="Prop")
    fullback = fame_score([(2026, 20, 10)], latest=2026, position="Fullback")
    assert prop == pytest.approx(18)
    assert fullback == pytest.approx((20 + 2 * 10) * 1.3)


def test_estimated_earlier_games_count_at_the_floor():
    assert fame_score([], latest=2026, prior_games=100) == pytest.approx(15)


ACTIVE_STAR, OLD_FORWARD, UNKNOWN = 1, 2, 3


def test_famous_scorer_is_obvious_even_with_little_context():
    # Finals tries for a club: the active star has scored fewer there than the old forward,
    # but everyone knows him.
    tries_here = {ACTIVE_STAR: 3, OLD_FORWARD: 1, UNKNOWN: 1}
    fame = {ACTIVE_STAR: 150.0, OLD_FORWARD: 40.0, UNKNOWN: 5.0}
    scores = obscurity_scores(tries_here, fame)
    assert scores[ACTIVE_STAR] < scores[OLD_FORWARD] < scores[UNKNOWN]
    assert award(UNKNOWN, scores) == MATCH_WINNER


def test_no_context_means_fame_decides():
    scores = obscurity_scores(None, {1: 100.0, 2: 50.0, 3: 1.0})
    assert scores == {1: 0, 2: 50, 3: 100}


def test_scores_always_span_zero_to_a_hundred():
    scores = obscurity_scores({1: 5, 2: 4, 3: 3}, {1: 30.0, 2: 20.0, 3: 10.0})
    assert (min(scores.values()), max(scores.values())) == (0, 100)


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
