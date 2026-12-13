from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from clearyon.api.schemas import GuessIn, GuessOut, PlayerOut, PuzzleOut, QuestionOut
from clearyon.db import get_session
from clearyon.game import service
from clearyon.models import DailyPuzzle, Player, PuzzleQuestion

router = APIRouter(prefix="/api")
DbSession = Annotated[Session, Depends(get_session)]


def _player_out(p: Player) -> PlayerOut:
    years = f"{p.debut_year}–{p.final_year}" if p.debut_year != p.final_year else f"{p.debut_year}"
    return PlayerOut(id=p.id, name=p.name, position=p.position, years=years)


def _puzzle_out(puzzle: DailyPuzzle) -> PuzzleOut:
    return PuzzleOut(
        date=puzzle.puzzle_date,
        questions=[
            QuestionOut(id=q.id, position=q.position, prompt=q.prompt) for q in puzzle.questions
        ],
    )


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/puzzles/today")
def todays_puzzle(session: DbSession) -> PuzzleOut:
    return puzzle_for_date(service.today(), session)


@router.get("/puzzles/{puzzle_date}")
def puzzle_for_date(puzzle_date: date, session: DbSession) -> PuzzleOut:
    # Don't let people peek at future puzzles.
    if puzzle_date > service.today():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No puzzle for that date")
    puzzle = service.get_puzzle(session, puzzle_date)
    if puzzle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No puzzle for that date")
    return _puzzle_out(puzzle)


@router.get("/players/search")
def search_players(
    session: DbSession,
    q: Annotated[str, Query(min_length=2, max_length=50)],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> list[PlayerOut]:
    return [_player_out(p) for p in service.search_players(session, q, limit)]


@router.post("/questions/{question_id}/guesses")
def submit_guess(question_id: int, body: GuessIn, session: DbSession) -> GuessOut:
    question = session.get(PuzzleQuestion, question_id)
    if question is None or question.puzzle.puzzle_date > service.today():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    player = session.get(Player, body.player_id)
    if player is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown player")
    try:
        result = service.submit_guess(session, question, player, body.session_id)
    except service.AlreadyGuessedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered this question") from None
    return GuessOut(
        correct=result.correct,
        score=result.score,
        player=_player_out(player),
        valid_answer_count=result.valid_answer_count,
    )
