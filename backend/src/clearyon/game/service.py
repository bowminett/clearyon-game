"""Game actions shared by the API and the terminal CLI."""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from clearyon.config import get_settings
from clearyon.game.rarity import static_scores
from clearyon.game.templates import TEMPLATES
from clearyon.models import DailyPuzzle, Guess, Player, PuzzleQuestion


def today() -> date:
    return datetime.now(get_settings().tz).date()


def get_puzzle(session: Session, puzzle_date: date) -> DailyPuzzle | None:
    return session.scalar(select(DailyPuzzle).where(DailyPuzzle.puzzle_date == puzzle_date))


def search_players(session: Session, query: str, limit: int = 10) -> list[Player]:
    query = query.strip().lower()
    if len(query) < 2:
        return []
    stmt = (
        select(Player)
        .where(func.lower(Player.name).contains(query, autoescape=True))
        .order_by(Player.career_games.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))


@dataclass(frozen=True)
class GuessResult:
    correct: bool
    score: int
    player: Player
    valid_answer_count: int


class AlreadyGuessedError(Exception):
    pass


def score_guess(session: Session, question: PuzzleQuestion, player: Player) -> GuessResult:
    """Validate a guess and score it. Pure read: nothing is saved."""
    valid = TEMPLATES[question.template_key].valid_player_ids(session, question.params)
    if player.id not in valid:
        return GuessResult(False, 0, player, len(valid))
    rows = session.execute(select(Player.id, Player.career_games).where(Player.id.in_(valid)))
    games = {pid: n for pid, n in rows}
    return GuessResult(True, static_scores(games)[player.id], player, len(valid))


def submit_guess(
    session: Session, question: PuzzleQuestion, player: Player, session_id: str
) -> GuessResult:
    already = session.scalar(
        select(Guess.id).where(Guess.question_id == question.id, Guess.session_id == session_id)
    )
    if already is not None:
        raise AlreadyGuessedError
    result = score_guess(session, question, player)
    session.add(
        Guess(
            question_id=question.id,
            player_id=player.id,
            session_id=session_id,
            is_correct=result.correct,
            score=result.score,
        )
    )
    session.commit()
    return result
