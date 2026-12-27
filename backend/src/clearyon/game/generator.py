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

from clearyon.game.templates import FAMILIES, TEMPLATES, NoQuestionError, Params, answer_games
from clearyon.models import DailyPuzzle, PuzzleQuestion

# Variety: each family (try scoring, finals, ...) at most once a day, each question type at
# most once, and each club in at most one question. Only if the data can't fill the set that
# way are the limits relaxed. (per family, per question type, per club), tried in order; the
# later ones are thin-data fallbacks.
FAMILY_LIMITS = ((1, 1, 1), (2, 1, 1), (6, 2, 1), (6, 6, 6))
CLUB_PARAMS = ("club_id", "club_a_id", "club_b_id")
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
    puzzle = DailyPuzzle(puzzle_date=puzzle_date)

    for family_limit, template_limit, club_limit in FAMILY_LIMITS:
        for _ in range(max_attempts):
            if len(puzzle.questions) == n_questions:
                break
            open_keys = [
                k
                for k, t in TEMPLATES.items()
                if k not in no_data
                and per_template[k] < template_limit
                and per_family[t.family] < family_limit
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
            if any(per_club.get(c, 0) >= club_limit for c in clubs):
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

            per_template[key] += 1
            per_family[family] += 1
            for c in clubs:
                per_club[c] = per_club.get(c, 0) + 1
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
