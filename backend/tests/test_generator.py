from datetime import date

from sqlalchemy.orm import Session

from clearyon.game.generator import generate_puzzle, has_good_spread
from clearyon.game.templates import TEMPLATES

DAY = date(2026, 3, 1)


def test_builds_five_valid_questions(seeded: Session):
    puzzle = generate_puzzle(seeded, DAY)
    assert [q.position for q in puzzle.questions] == [1, 2, 3, 4, 5]
    for q in puzzle.questions:
        assert len(TEMPLATES[q.template_key].valid_player_ids(seeded, q.params)) >= 3


def test_same_day_returns_existing_puzzle(seeded: Session):
    assert generate_puzzle(seeded, DAY).id == generate_puzzle(seeded, DAY).id


def test_consecutive_days_dont_repeat_questions(seeded: Session):
    a = generate_puzzle(seeded, DAY)
    b = generate_puzzle(seeded, date(2026, 3, 2))
    assert not {q.prompt for q in a.questions} & {q.prompt for q in b.questions}


def test_spread_check():
    assert has_good_spread([1, 5, 30])
    assert not has_good_spread([10, 11, 12])
