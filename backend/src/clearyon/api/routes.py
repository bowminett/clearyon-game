from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from clearyon.api.schemas import (
    AnswerOut,
    BandOut,
    GuessIn,
    GuessOut,
    GuessResponse,
    PickOut,
    PlayerOut,
    PuzzleOut,
    QuestionOut,
    ReviewOut,
    ReviewQuestionOut,
)
from clearyon.db import get_session
from clearyon.game import service
from clearyon.game.names import MatchKind
from clearyon.game.rarity import MATCH_WINNER, Band
from clearyon.models import DailyPuzzle, Player, PuzzleQuestion

router = APIRouter(prefix="/api")
DbSession = Annotated[Session, Depends(get_session)]


def _player_out(p: Player) -> PlayerOut:
    return PlayerOut(id=p.id, name=p.name)


def _band_out(b: Band) -> BandOut:
    return BandOut(key=b.key, label=b.label, points=b.points)


def _puzzle_out(puzzle: DailyPuzzle) -> PuzzleOut:
    return PuzzleOut(
        date=puzzle.puzzle_date,
        questions=[
            QuestionOut(id=q.id, position=q.position, prompt=q.prompt) for q in puzzle.questions
        ],
    )


def _released_puzzle(session: Session, puzzle_date: date) -> DailyPuzzle:
    # Don't let people peek at future puzzles.
    puzzle = service.get_puzzle(session, puzzle_date)
    if puzzle is None or puzzle_date > service.today():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No puzzle for that date")
    return puzzle


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/puzzles/today")
def todays_puzzle(session: DbSession) -> PuzzleOut:
    return _puzzle_out(_released_puzzle(session, service.today()))


@router.get("/puzzles/{puzzle_date}")
def puzzle_for_date(puzzle_date: date, session: DbSession) -> PuzzleOut:
    return _puzzle_out(_released_puzzle(session, puzzle_date))


@router.get("/puzzles/{puzzle_date}/review")
def puzzle_review(
    puzzle_date: date,
    session: DbSession,
    session_id: Annotated[str, Query(min_length=8, max_length=64)],
) -> ReviewOut:
    puzzle = _released_puzzle(session, puzzle_date)
    try:
        reviews = service.review(session, puzzle, session_id)
    except service.NotFinishedError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Finish the puzzle first") from None
    rank = service.standing(session, puzzle, session_id)
    return ReviewOut(
        date=puzzle.puzzle_date,
        total_points=sum(r.band.points for r in reviews),
        max_points=MATCH_WINNER.points * len(reviews),
        players=rank.players,
        rank=rank.rank,
        next_puzzle_at=service.next_puzzle_at(),
        questions=[
            ReviewQuestionOut(
                id=r.question.id,
                position=r.question.position,
                prompt=r.question.prompt,
                your_answer=_player_out(r.your_answer) if r.your_answer else None,
                band=_band_out(r.band),
                valid_answer_count=r.valid_answer_count,
                rarest=[AnswerOut(player=_player_out(p), band=_band_out(b)) for p, b in r.rarest],
                most_picked=[
                    PickOut(player=_player_out(p), percent=pct) for p, pct in r.most_picked
                ],
            )
            for r in reviews
        ],
    )


@router.post("/questions/{question_id}/guesses")
def submit_guess(question_id: int, body: GuessIn, session: DbSession) -> GuessResponse:
    question = session.get(PuzzleQuestion, question_id)
    if question is None or question.puzzle.puzzle_date > service.today():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")

    candidates: list[Player] | None = None  # None = timed out
    if body.name is not None:
        match = service.match_answer(session, question, body.name)
        if match.kind is MatchKind.SUGGESTION:
            return GuessResponse(status="suggestion", suggestion=match.suggestion)
        if match.kind is MatchKind.SEVERAL:
            return GuessResponse(status="several")
        if match.kind is MatchKind.NONE:
            return GuessResponse(status="not_found")
        candidates = [p for pid in match.player_ids if (p := session.get(Player, pid))]

    try:
        result = service.submit_guess(session, question, candidates, body.session_id)
    except service.AlreadyGuessedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already answered this question") from None
    except service.InvalidAnswerError as err:
        player = err.result.player
        return GuessResponse(status="invalid", invalid_name=player.name if player else None)
    return GuessResponse(
        status="scored",
        result=GuessOut(
            correct=result.correct,
            timed_out=result.timed_out,
            rarity=result.score,
            band=_band_out(result.band),
            player=_player_out(result.player) if result.player else None,
            valid_answer_count=result.valid_answer_count,
        ),
    )
