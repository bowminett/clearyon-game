"""Build the daily puzzle.

Seeded by the date, so generating the same day twice gives the same questions. Each
candidate question is checked before it is accepted: enough valid answers, a real spread
from obvious to obscure, and not used recently.
"""

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import (
    FAMILIES,
    FEATURED,
    RETIRED,
    TEMPLATES,
    Answers,
    NoQuestionError,
    Params,
    answer_games,
)
from clearyon.models import DailyPuzzle, Player, PuzzleQuestion

# Variety: each family (try scoring, finals, ...) at most once a day, each question type at
# most once, and each club in at most one question. Only if the data can't fill the set that
# way are the limits relaxed: LIMITS are tried in order, and the later ones are fallbacks.


@dataclass(frozen=True)
class Limits:
    """The most a day may have of each."""

    family: int
    template: int
    club: int
    featured: int = 6  # newer kinds of question (templates.FEATURED)...
    classic: int = 6  # ...and everything else
    well_known: int = 0  # each question needs at least this many well-known answers


LIMITS = (
    Limits(family=1, template=1, club=1, featured=2, classic=4, well_known=2),
    Limits(family=1, template=1, club=1, well_known=2),
    Limits(family=2, template=1, club=1),
    Limits(family=6, template=2, club=1),
    Limits(family=6, template=6, club=6),
)
CLUB_PARAMS = ("club_id", "club_a_id", "club_b_id")
RECENT_DAYS = 60
FEATURED_RECENT_DAYS = 30  # there are fewer of these to go round
WELL_KNOWN_PLAYERS = 200  # how many of the most famous players count as well known


class PuzzleGenerationError(RuntimeError):
    pass


def _fingerprint(template_key: str, params: Params) -> str:
    return template_key + json.dumps(params, sort_keys=True)


def _recent_fingerprints(session: Session, puzzle_date: date) -> set[str]:
    # Later days count too: remaking one day mustn't repeat a question already lined up.
    window = timedelta(days=RECENT_DAYS)
    stmt = (
        select(PuzzleQuestion, DailyPuzzle.puzzle_date)
        .join(DailyPuzzle)
        .where(DailyPuzzle.puzzle_date.between(puzzle_date - window, puzzle_date + window))
    )
    return {
        _fingerprint(q.template_key, q.params)
        for q, day in session.execute(stmt)
        if q.template_key not in FEATURED or abs((day - puzzle_date).days) <= FEATURED_RECENT_DAYS
    }


def _well_known_fame(session: Session) -> float:
    """The fame it takes to be one of the WELL_KNOWN_PLAYERS."""
    top = session.scalars(
        select(Player.fame).order_by(Player.fame.desc()).limit(WELL_KNOWN_PLAYERS)
    ).all()
    return top[-1] if top else 0.0


def easiness(answers: Answers, well_known: float) -> int:
    """How many well-known players fit: more of them = easier to think of one in time."""
    return sum(fame >= well_known for fame in answers.fame.values())


def clubs_in(params: Params) -> set[int]:
    """The clubs a question is about, e.g. both clubs of "played for both X and Y"."""
    return {params[k] for k in CLUB_PARAMS if k in params}


def has_good_spread(games: list[int], ratio: float = 3.0) -> bool:
    """Reject questions where every answer is equally (un)known: nothing to be clever about."""
    return len(set(games)) >= 3 and max(games) >= ratio * max(1, min(games))


def generate_puzzle(
    session: Session,
    puzzle_date: date,
    *,
    n_questions: int = 6,
    min_answers: int = 6,
    max_attempts: int = 500,
) -> DailyPuzzle:
    existing = session.scalar(select(DailyPuzzle).where(DailyPuzzle.puzzle_date == puzzle_date))
    if existing is not None:
        return existing

    rng = random.Random(puzzle_date.toordinal())
    seen = _recent_fingerprints(session, puzzle_date)
    per_template: dict[str, int] = dict.fromkeys(TEMPLATES, 0)
    per_family: dict[str, int] = dict.fromkeys(FAMILIES, 0)
    per_club: dict[int, int] = {}
    no_data: set[str] = set()  # question types the data has nothing for
    per_kind = {True: 0, False: 0}  # featured or not
    well_known = _well_known_fame(session)
    chosen: list[tuple[int, PuzzleQuestion]] = []  # with how easy each one is

    for limits in LIMITS:
        max_kind = {True: limits.featured, False: limits.classic}
        for _ in range(max_attempts):
            if len(chosen) == n_questions:
                break
            open_keys = [
                k
                for k, t in TEMPLATES.items()
                if k not in no_data
                and k not in RETIRED
                and per_template[k] < limits.template
                and per_family[t.family] < limits.family
                and per_kind[k in FEATURED] < max_kind[k in FEATURED]
            ]
            if not open_keys:
                break
            # Pick a family first, then a type in it, so big families don't crowd out small.
            family = rng.choice(sorted({TEMPLATES[k].family for k in open_keys}))
            key = rng.choice([k for k in open_keys if TEMPLATES[k].family == family])
            template = TEMPLATES[key]
            try:
                params = template.sample_params(rng, session)
            except NoQuestionError:
                no_data.add(key)
                continue
            clubs = clubs_in(params)
            if any(per_club.get(c, 0) >= limits.club for c in clubs):
                continue  # already asked about this club today: try something else
            fp = _fingerprint(key, params)
            if fp in seen:
                continue
            seen.add(fp)

            answers = answer_games(session, key, params)
            if len(answers.career) < (template.min_answers or min_answers):
                continue
            # Need a real contrast in what the answers did: in the question's context if any.
            basis = answers.relevant or answers.career
            if not has_good_spread(list(basis.values()), template.spread_ratio):
                continue

            ease = easiness(answers, well_known)
            if ease < limits.well_known:
                continue  # only die-hards could answer it before the clock runs out

            per_template[key] += 1
            per_family[family] += 1
            per_kind[key in FEATURED] += 1
            for c in clubs:
                per_club[c] = per_club.get(c, 0) + 1
            question = PuzzleQuestion(
                template_key=key, params=params, prompt=template.prompt(params)
            )
            chosen.append((ease, question))
    if len(chosen) < n_questions:
        raise PuzzleGenerationError(f"Couldn't find {n_questions} good questions for {puzzle_date}")

    # Easiest first, so people get an early win and the set builds up.
    chosen.sort(key=lambda pair: -pair[0])
    puzzle = DailyPuzzle(puzzle_date=puzzle_date)
    for position, (_, question) in enumerate(chosen, start=1):
        question.position = position
        puzzle.questions.append(question)
    session.add(puzzle)
    session.commit()
    return puzzle
