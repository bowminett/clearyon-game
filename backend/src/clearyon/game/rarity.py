"""Rarity scoring. Pure functions with no database access, so they are trivial to test.

Scores are 0-100 and relative to a question's own valid answers: 100 = the most obscure
valid answer, 0 = the most obvious. That keeps every question on the same scale whether
it has 10 valid answers or 400.

Obscurity blends two things (see `blended_scores`): how little a player played in the
context of the question (games for THAT club, in THAT season...) and how short their
whole career was. A superstar's brief stint at a club is a clever answer, but not as
clever as someone nobody has heard of.
"""

from bisect import bisect_right
from collections.abc import Collection, Mapping
from dataclasses import dataclass


def _rank_scores(games: Mapping[int, int]) -> dict[int, float]:
    """0-100 by how many of the other answers have MORE games. Ties share a score."""
    n = len(games)
    if n == 0:
        return {}
    if n == 1:
        return dict.fromkeys(games, 100.0)
    ordered = sorted(games.values())
    return {pid: 100 * (n - bisect_right(ordered, g)) / (n - 1) for pid, g in games.items()}


def static_scores(games: Mapping[int, int]) -> dict[int, int]:
    """Score each answer by games played alone: fewer games = rarer."""
    return {pid: round(score) for pid, score in _rank_scores(games).items()}


CONTEXT_WEIGHT = 0.7  # share of the score from games in the question's context


def blended_scores(
    relevant: Mapping[int, int] | None,
    career: Mapping[int, int],
    context_weight: float = CONTEXT_WEIGHT,
) -> dict[int, float]:
    """Obscurity of each valid answer, mixing context games with career games.

    relevant: games that fit the question (e.g. games for that club), or None when the
    question has no useful context (everyone played exactly one grand final), in which
    case career games decide alone. Both maps must have the same keys.
    """
    career_scores = _rank_scores(career)
    if relevant is None:
        return career_scores
    context_scores = _rank_scores(relevant)
    return {
        pid: context_weight * context_scores[pid] + (1 - context_weight) * career_scores[pid]
        for pid in career
    }


def crowd_weight(total_guesses: int, full_trust_at: int = 500, max_weight: float = 0.7) -> float:
    """How much to trust what other players picked, rising as guesses come in."""
    return max_weight * min(1.0, total_guesses / full_trust_at)


def blend(static: int, pick_share: float, weight: float) -> int:
    """Mix the stats-based score with how rarely the crowd picked this answer.

    pick_share: fraction of correct guesses for the question that chose this player (0-1).
    """
    crowd = 100 * (1 - pick_share)
    return round((1 - weight) * static + weight * crowd)


# --- Scoring bands ----------------------------------------------------------------------
# The rarity score (0-100) decides the band; the band decides the points (and, later,
# how many metres the player runs on the pitch).


@dataclass(frozen=True)
class Band:
    key: str
    label: str
    points: int
    min_score: int = 0  # lowest rarity score that earns this band


MATCH_WINNER = Band("match_winner", "Match winner", 100)
TRY_TIME = Band("try_time", "Try time", 85, min_score=90)
LINE_BREAK = Band("line_break", "Line break", 60, min_score=70)
TACKLE_BREAK = Band("tackle_break", "Tackle break", 30, min_score=40)
HIT_UP = Band("hit_up", "Hit-up", 10, min_score=0)
# A name that doesn't fit the question. Never recorded: the player just tries again.
INVALID = Band("invalid", "Invalid", 0)
TIME_UP = Band("time_up", "Time up", 0)  # ran out of time

SCORING_BANDS = (TRY_TIME, LINE_BREAK, TACKLE_BREAK, HIT_UP)  # highest first
BANDS = {b.key: b for b in (MATCH_WINNER, *SCORING_BANDS, TIME_UP)}  # recordable bands


def band_for_score(score: int) -> Band:
    return next(b for b in SCORING_BANDS if score >= b.min_score)


# Below, `scores` maps each valid answer to its obscurity (0-100, higher = rarer).


def rarest_players(scores: Mapping[int, float]) -> set[int]:
    """Every valid answer tied for the highest obscurity."""
    if not scores:
        return set()
    top = max(scores.values())
    return {pid for pid, score in scores.items() if score == top}


def _unset(scores: Mapping[int, float], overridden: Collection[int]) -> dict[int, float]:
    return {pid: s for pid, s in scores.items() if pid not in overridden}


def match_winner(
    scores: Mapping[int, float], chosen: int | None = None, overridden: Collection[int] = ()
) -> int | None:
    """The one answer worth 100.

    A manually chosen winner always wins. Otherwise only a UNIQUE rarest answer does
    (among answers you haven't placed by hand); a tie with nobody chosen means no match
    winner for that question.
    """
    if chosen is not None and chosen in scores:
        return chosen
    rarest = rarest_players(_unset(scores, overridden))
    return next(iter(rarest)) if len(rarest) == 1 else None


def award(
    player_id: int,
    scores: Mapping[int, float],
    chosen: int | None = None,
    overrides: Mapping[int, Band] | None = None,
) -> Band:
    """Band for a CORRECT answer. `overrides`: bands you set by hand, which always win."""
    overrides = overrides or {}
    if player_id == match_winner(scores, chosen, overrides):
        return MATCH_WINNER
    if player_id in overrides:
        return overrides[player_id]
    if player_id in rarest_players(_unset(scores, overrides)):
        return TRY_TIME  # tied for rarest but not the chosen winner
    return band_for_score(round(scores[player_id]))
