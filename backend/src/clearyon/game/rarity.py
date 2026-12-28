"""Rarity scoring. Pure functions with no database access, so they are trivial to test.

Scores are 0-100 and relative to a question's own valid answers: 100 = the most obscure
valid answer, 0 = the most obvious. That keeps every question on the same scale whether
it has 10 valid answers or 400.

Obscurity blends two things (see `obscurity_scores`):
- what a player did in the question's context: games for THAT club, or tries for a try
  question. Little in context = a cleverer answer;
- how well known they are (`fame_score`): recent games count more than old ones, tries
  add to it, and fullbacks and halves are better known than props. Hand-picked
  household names always count as famous.
"""

from bisect import bisect_right
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

# --- Fame: how well known a player is, whatever the question --------------------------

FAME_DECAY = 0.8  # each season back counts 20% less...
FAME_FLOOR = 0.15  # ...but never below 15%: a long career long ago still counts a bit
FAME_TRY_WEIGHT = 2  # a try adds as much fame as 2 games
POSITION_FAME = {
    "Fullback": 1.3,
    "Halfback": 1.25,
    "Five-Eighth": 1.25,
    "Hooker": 1.1,
    "Winger": 1.1,
    "Centre": 1.1,
    "Lock": 1.0,
    "2nd Row": 1.0,
    "Prop": 0.9,
}


def season_weight(season: int, latest: int) -> float:
    return max(FAME_FLOOR, FAME_DECAY ** (latest - season))


def fame_score(
    seasons: Iterable[tuple[int, int, int]],
    latest: int,
    prior_games: int = 0,
    position: str | None = None,
) -> float:
    """seasons: (season, games, tries). prior_games: estimated games before the data,
    counted at the floor weight (they're the oldest of all)."""
    total = sum((g + FAME_TRY_WEIGHT * t) * season_weight(s, latest) for s, g, t in seasons)
    total += prior_games * FAME_FLOOR
    return total * POSITION_FAME.get(position or "", 1.0)


# --- Obscurity of each answer to one question -----------------------------------------


def _rank_scores(games: Mapping[int, float]) -> dict[int, float]:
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


CONTEXT_WEIGHT = 0.5  # share of the score from the question's context; the rest is fame


def _spread(raw: Mapping[int, float]) -> dict[int, float]:
    """Stretch to 0-100 so the bands mean the same on every question."""
    if not raw:
        return {}
    lo, hi = min(raw.values()), max(raw.values())
    if hi == lo:
        return dict.fromkeys(raw, 100.0)
    return {pid: 100 * (v - lo) / (hi - lo) for pid, v in raw.items()}


def obscurity_scores(
    context: Mapping[int, int] | None,
    fame: Mapping[int, float],
    context_weight: float = CONTEXT_WEIGHT,
) -> dict[int, float]:
    """Obscurity of each valid answer (0-100, higher = rarer).

    context: what each player did in the question's context (games for that club, tries
    for a try question), or None when there's nothing useful (everyone played one grand
    final), so fame decides alone. Both maps must have the same keys.
    """
    fame_scores = _rank_scores(fame)
    if context is None:
        return _spread(fame_scores)
    context_scores = _rank_scores(context)
    return _spread(
        {
            pid: context_weight * context_scores[pid] + (1 - context_weight) * fame_scores[pid]
            for pid in fame
        }
    )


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
# An answer's RANK among the question's answers decides its band (see `rank_band`); the
# band decides the points (and, later, how many metres the player runs on the pitch).


@dataclass(frozen=True)
class Band:
    key: str
    label: str
    points: int


MATCH_WINNER = Band("match_winner", "Match winner", 100)
TRY_TIME = Band("try_time", "Try time", 85)
LINE_BREAK = Band("line_break", "Line break", 60)
TACKLE_BREAK = Band("tackle_break", "Tackle break", 30)
HIT_UP = Band("hit_up", "Hit-up", 10)
# A name that doesn't fit the question. Never recorded: the player just tries again.
INVALID = Band("invalid", "Invalid", 0)
TIME_UP = Band("time_up", "Time up", 0)  # ran out of time

SCORING_BANDS = (TRY_TIME, LINE_BREAK, TACKLE_BREAK, HIT_UP)  # highest first
BANDS = {b.key: b for b in (MATCH_WINNER, *SCORING_BANDS, TIME_UP)}  # recordable bands


# How answers are shared between bands, by rank (most obvious first):
MAX_HIT_UPS = 5  # only the handful of most obvious answers are hit-ups...
HIT_UP_SHARE = 0.15  # ...about 15% of a smaller pool
SMALL_POOL = 10  # this many answers or fewer: any answer is hard to find, so no hit-ups
# Of the rest (fraction of the way from least to most obscure), the middle bands get most:
TACKLE_BREAK_UNTIL = 0.5  # lower half: tackle break
LINE_BREAK_UNTIL = 0.85  # next 35%: line break; top 15%: try time
# In a small pool, everything moves up: the lower third tackle break, then line break,
# top 25% try time. In a tiny pool (TINY_POOL or fewer) nothing is below a line break.
SMALL_TACKLE_BREAK_UNTIL = 0.35
SMALL_LINE_BREAK_UNTIL = 0.75
TINY_POOL = 5


def hit_up_count(pool: int) -> int:
    if pool <= SMALL_POOL:
        return 0
    return min(MAX_HIT_UPS, max(1, round(HIT_UP_SHARE * pool)))


def rank_band(score: float, scores: Collection[float]) -> Band:
    """Band for an answer with this obscurity among all the question's `scores`.

    Ties share a band: an answer's rank is how many answers are strictly more obvious.
    """
    pool = len(scores)
    more_obvious = sum(1 for s in scores if s < score)
    hit_ups = hit_up_count(pool)
    if more_obvious < hit_ups:
        return HIT_UP
    rest = pool - hit_ups
    position = (more_obvious - hit_ups) / (rest - 1) if rest > 1 else 1.0  # 0 → 1 rarer
    if pool <= SMALL_POOL:
        if position < SMALL_TACKLE_BREAK_UNTIL and pool > TINY_POOL:
            return TACKLE_BREAK
        return LINE_BREAK if position < SMALL_LINE_BREAK_UNTIL else TRY_TIME
    if position < TACKLE_BREAK_UNTIL:
        return TACKLE_BREAK
    return LINE_BREAK if position < LINE_BREAK_UNTIL else TRY_TIME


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
    return rank_band(scores[player_id], list(scores.values()))
