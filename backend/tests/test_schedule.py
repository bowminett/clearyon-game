"""Remaking upcoming days: only ones nobody has played or edited by hand."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from clearyon.game import schedule
from clearyon.game.generator import PuzzleGenerationError, generate_puzzle
from clearyon.models import DailyPuzzle, Guess, TierOverride

TODAY = date(2026, 3, 1)
TOMORROW = date(2026, 3, 2)


def _remake(session: Session, puzzle: DailyPuzzle) -> DailyPuzzle:
    return schedule.remake(session, puzzle, TODAY, n_questions=6, min_answers=6)


def test_remake_replaces_an_untouched_day(seeded: Session):
    old = generate_puzzle(seeded, TOMORROW)
    old.questions[0].prompt = "old question"
    seeded.commit()
    new = _remake(seeded, old)
    assert new.puzzle_date == TOMORROW
    assert len(new.questions) == 6
    assert "old question" not in {q.prompt for q in new.questions}


def test_remake_refuses_live_played_and_hand_edited_days(seeded: Session):
    with pytest.raises(schedule.LockedDayError, match="live"):
        _remake(seeded, generate_puzzle(seeded, TODAY))

    played = generate_puzzle(seeded, TOMORROW)
    guess = Guess(
        question_id=played.questions[0].id,
        session_id="someone-1",
        is_correct=False,
        score=0,
        band="time_up",
        points=0,
    )
    seeded.add(guess)
    seeded.commit()
    with pytest.raises(schedule.LockedDayError, match="played"):
        _remake(seeded, played)

    edited = generate_puzzle(seeded, date(2026, 3, 3))
    seeded.add(TierOverride(question_id=edited.questions[0].id, player_id=1, band="hit_up"))
    seeded.commit()
    with pytest.raises(schedule.LockedDayError, match="by hand"):
        _remake(seeded, edited)

    picked = generate_puzzle(seeded, date(2026, 3, 4))
    picked.questions[0].match_winner_player_id = 1
    seeded.commit()
    with pytest.raises(schedule.LockedDayError, match="by hand"):
        _remake(seeded, picked)


def test_a_failed_remake_keeps_the_old_day(seeded: Session, monkeypatch: pytest.MonkeyPatch):
    old_id = generate_puzzle(seeded, TOMORROW).id

    def fail(*_args, **_kwargs):
        raise PuzzleGenerationError

    monkeypatch.setattr(schedule, "generate_puzzle", fail)
    puzzle = seeded.get_one(DailyPuzzle, old_id)
    with pytest.raises(PuzzleGenerationError):
        _remake(seeded, puzzle)
    assert len(seeded.get_one(DailyPuzzle, old_id).questions) == 6
