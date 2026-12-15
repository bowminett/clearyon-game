"""Build the daily puzzle.

Seeded by the date, so generating the same day twice gives the same questions. Each
candidate question is checked before it is accepted: enough valid answers, a real spread
from obvious to obscure, and not used recently.
"""

import json
import random
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game.templates import TEMPLATES, NoQuestionError, Params, answer_games
from clearyon.models import DailyPuzzle, PuzzleQuestion

MAX_PER_TEMPLATE = 2
RECENT_DAYS = 60


class PuzzleGenerationError(RuntimeError):
    pass


def _fingerprint(template_key: str, params: Params) -> str:
    return template_key + json.dumps(params, sort_keys=True)


def _recent_fingerprints(session: Session, puzzle_date: date) -> set[str]:
    since = puzzle_date - timedelta(days=RECENT_DAYS)
    stmt = (
        select(PuzzleQuestion)
        .join(DailyPuzzle)
        .where(DailyPuzzle.puzzle_date.between(since, puzzle_date))
    )
    return {_fingerprint(q.template_key, q.params) for q in session.scalars(stmt)}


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
    puzzle = DailyPuzzle(puzzle_date=puzzle_date)

    for _ in range(max_attempts):
        if len(puzzle.questions) == n_questions:
            break
        available = [k for k, used in per_template.items() if used < MAX_PER_TEMPLATE]
        if not available:
            break
        key = rng.choice(available)
        template = TEMPLATES[key]
        try:
            params = template.sample_params(rng, session)
        except NoQuestionError:
            per_template[key] = MAX_PER_TEMPLATE  # nothing in the data for it: stop trying
            continue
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

        per_template[key] += 1
        puzzle.questions.append(
            PuzzleQuestion(
                position=len(puzzle.questions) + 1,
                template_key=key,
                params=params,
                prompt=template.prompt(params),
            )
        )
    if len(puzzle.questions) < n_questions:
        raise PuzzleGenerationError(f"Couldn't find {n_questions} good questions for {puzzle_date}")

    session.add(puzzle)
    session.commit()
    return puzzle
