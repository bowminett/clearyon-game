"""Rarity scoring. Pure functions with no database access, so they are trivial to test.

Scores are 0-100 and relative to a question's own valid answers: 100 = the most obscure
valid answer, 0 = the most obvious. That keeps every question on the same scale whether
it has 10 valid answers or 400.
"""

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass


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


def rarest_players(career_games: Mapping[int, int]) -> set[int]:
    """Every valid answer tied for the fewest games."""
    if not career_games:
        return set()
    fewest = min(career_games.values())
    return {pid for pid, games in career_games.items() if games == fewest}


def match_winner(career_games: Mapping[int, int], chosen: int | None = None) -> int | None:
    """The one answer worth 100.

    A manually chosen winner always wins. Otherwise only a UNIQUE rarest answer does;
    a tie with nobody chosen means no match winner for that question.
    """
    if chosen is not None and chosen in career_games:
        return chosen
    rarest = rarest_players(career_games)
    return next(iter(rarest)) if len(rarest) == 1 else None


def award(player_id: int, career_games: Mapping[int, int], chosen: int | None = None) -> Band:
    """Band for a CORRECT answer."""
    if player_id == match_winner(career_games, chosen):
        return MATCH_WINNER
    if player_id in rarest_players(career_games):
        return TRY_TIME  # tied for rarest but not the chosen winner
    return band_for_score(static_scores(career_games)[player_id])
