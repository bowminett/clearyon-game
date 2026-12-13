"""Rarity scoring. Pure functions with no database access, so they are trivial to test.

Scores are 0-100 and relative to a question's own valid answers: 100 = the most obscure
valid answer, 0 = the most obvious. That keeps every question on the same scale whether
it has 10 valid answers or 400.
"""

from bisect import bisect_right
from collections.abc import Mapping


def static_scores(career_games: Mapping[int, int]) -> dict[int, int]:
    """Score each valid player by how many valid players have MORE career games.

    First pass at "obscurity": fewer games = rarer. Tied players get the same score.
    Ideas for later: weight by era (pre-2000 players are rarer in memory), rep honours,
    or games at the specific club in the question.
    """
    n = len(career_games)
    if n == 0:
        return {}
    if n == 1:
        return dict.fromkeys(career_games, 100)
    ordered = sorted(career_games.values())
    return {
        pid: round(100 * (n - bisect_right(ordered, games)) / (n - 1))
        for pid, games in career_games.items()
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
