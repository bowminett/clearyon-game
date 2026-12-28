"""The #admin page: sort answers into tiers, move questions between days, see player stats.

Off unless CLEARYON_ADMIN_TOKEN is set. Every request must send it in X-Admin-Token.
"""

from datetime import date, timedelta
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from clearyon.api.routes import DbSession, _band_out, _player_out
from clearyon.api.schemas import (
    AdminAnswerOut,
    AdminPuzzleOut,
    AdminQuestionOut,
    BoardDayOut,
    BoardQuestionOut,
    DayStatsOut,
    PickOut,
    QuestionStatsOut,
    StatsOut,
    SwapIn,
    TiersIn,
)
from clearyon.config import Settings, get_settings
from clearyon.game import schedule, service, stats
from clearyon.game.templates import TEMPLATES
from clearyon.models import Player, PuzzleQuestion


def require_admin(
    settings: Annotated[Settings, Depends(get_settings)],
    x_admin_token: Annotated[str | None, Header()] = None,
) -> None:
    if not settings.admin_token:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin is off: set CLEARYON_ADMIN_TOKEN")
    # Compared as bytes: compare_digest crashes on text with accents or symbols in it.
    if x_admin_token is None or not compare_digest(
        x_admin_token.encode(), settings.admin_token.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong admin password")


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


@router.get("/check")
def check_password() -> dict[str, str]:
    """The login form asks this before opening the page. require_admin does the checking."""
    return {"status": "ok"}


def _question_out(session: DbSession, question: PuzzleQuestion) -> AdminQuestionOut:
    tiers = service.question_tiers(session, question)
    answers = []
    for pid in sorted(tiers.scores, key=lambda p: (-tiers.band(p).points, -tiers.scores[p])):
        player = session.get_one(Player, pid)
        answers.append(
            AdminAnswerOut(
                player=_player_out(player),
                career_games=player.career_games,
                prior_games_estimate=player.prior_games_estimate,
                context_games=tiers.relevant[pid] if tiers.relevant is not None else None,
                fame=round(tiers.fame[pid]),
                score=round(tiers.scores[pid]),
                band=_band_out(tiers.band(pid)),
                auto_band=_band_out(tiers.auto_band(pid)),
                set_by_hand=tiers.is_set_by_hand(pid),
            )
        )
    return AdminQuestionOut(
        id=question.id,
        position=question.position,
        prompt=question.prompt,
        context_unit=TEMPLATES[question.template_key].context_unit,
        answers=answers,
    )


@router.get("/puzzles/{puzzle_date}")
def puzzle_tiers(puzzle_date: date, session: DbSession) -> AdminPuzzleOut:
    # Any date, including future ones: the point is to review puzzles before they go out.
    puzzle = service.get_puzzle(session, puzzle_date)
    if puzzle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No puzzle generated for that date")
    return AdminPuzzleOut(
        date=puzzle.puzzle_date, questions=[_question_out(session, q) for q in puzzle.questions]
    )


@router.post("/questions/{question_id}/tiers")
def set_tiers(question_id: int, body: TiersIn, session: DbSession) -> AdminQuestionOut:
    question = session.get(PuzzleQuestion, question_id)
    if question is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    try:
        service.set_tiers(session, question, {m.player_id: m.band for m in body.moves})
    except ValueError as err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(err)) from None
    return _question_out(session, question)


# --- Week board: move questions between upcoming days -------------------------------


def _board(session: DbSession, start: date, count: int) -> list[BoardDayOut]:
    return [
        BoardDayOut(
            date=day.puzzle.puzzle_date,
            locked=day.locked,
            warnings=day.warnings,
            questions=[
                BoardQuestionOut(
                    id=q.id,
                    position=q.position,
                    prompt=q.prompt,
                    family=TEMPLATES[q.template_key].family,
                )
                for q in day.puzzle.questions
            ],
        )
        for day in schedule.days(session, start, count, service.today())
    ]


@router.get("/board")
def board(
    session: DbSession, start: date, days: Annotated[int, Query(ge=1, le=31)] = 7
) -> list[BoardDayOut]:
    return _board(session, start, days)


@router.post("/questions/swap")
def swap(body: SwapIn, session: DbSession) -> list[BoardDayOut]:
    """Swap two questions between days (or within a day). Returns both days as they are now."""
    a = session.get(PuzzleQuestion, body.question_a)
    b = session.get(PuzzleQuestion, body.question_b)
    if a is None or b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    try:
        schedule.swap_questions(session, a, b, service.today())
    except schedule.LockedDayError as err:
        raise HTTPException(status.HTTP_409_CONFLICT, str(err)) from None
    dates = sorted({a.puzzle.puzzle_date, b.puzzle.puzzle_date})
    return [
        d for d in _board(session, dates[0], (dates[-1] - dates[0]).days + 1) if d.date in dates
    ]


# --- Stats: who's playing, and how the questions went ------------------------------


@router.get("/stats")
def player_stats(session: DbSession, days: Annotated[int, Query(ge=1, le=366)] = 30) -> StatsOut:
    """The last `days` days, today included."""
    last = service.today()
    found = stats.overview(session, last - timedelta(days=days - 1), last)
    return StatsOut(
        days=[
            DayStatsOut(
                date=d.day,
                players=d.players,
                new=d.new,
                finished=d.finished,
                avg_points=None if d.avg_points is None else round(d.avg_points),
            )
            for d in found.days
        ],
        players=found.players,
        could_return=found.could_return,
        came_back=found.came_back,
    )


@router.get("/stats/{puzzle_date}")
def day_question_stats(puzzle_date: date, session: DbSession) -> list[QuestionStatsOut]:
    puzzle = service.get_puzzle(session, puzzle_date)
    if puzzle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No puzzle generated for that date")
    found = stats.question_stats(session, puzzle)
    return [
        QuestionStatsOut(
            id=q.id,
            position=q.position,
            prompt=q.prompt,
            answered=(s := found[q.id]).answered,
            timed_out=s.timed_out,
            avg_points=None if s.avg_points is None else round(s.avg_points),
            most_picked=[
                PickOut(player=_player_out(p), percent=pct)
                for p, pct in service.most_picked(session, q)
            ],
        )
        for q in puzzle.questions
    ]
