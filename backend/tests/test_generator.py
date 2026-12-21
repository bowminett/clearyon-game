from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy.orm import Session

from clearyon.game import generator
from clearyon.game.generator import generate_puzzle, has_good_spread
from clearyon.game.templates import FAMILIES, TEMPLATES, Answers

DAY = date(2026, 3, 1)


def test_builds_a_six_tackle_set(seeded: Session):
    puzzle = generate_puzzle(seeded, DAY)
    assert [q.position for q in puzzle.questions] == [1, 2, 3, 4, 5, 6]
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


def test_every_question_type_has_a_family():
    assert {t.family for t in TEMPLATES.values()} == set(FAMILIES)


@dataclass
class _Fake:
    key: str
    family: str
    min_answers: int = 0
    spread_ratio: float = 3.0

    def sample_params(self, rng, session):
        return {"n": rng.random()}

    def prompt(self, params):
        return f"{self.key} {params['n']}"


def test_one_question_per_family(seeded: Session, monkeypatch: pytest.MonkeyPatch):
    # Plenty of types in two families, one type in each of the others.
    big, small = FAMILIES[:2], FAMILIES[2:]
    fakes = [_Fake(f"{family}{i}", family) for family in big for i in range(5)]
    fakes += [_Fake(family, family) for family in small]
    monkeypatch.setattr(generator, "TEMPLATES", {f.key: f for f in fakes})
    answers = Answers(career={1: 1, 2: 10, 3: 100}, relevant=None, fame={})
    monkeypatch.setattr(generator, "answer_games", lambda *_: answers)
    for day in range(1, 15):
        puzzle = generator.generate_puzzle(seeded, date(2026, 3, day), min_answers=3)
        families = [generator.TEMPLATES[q.template_key].family for q in puzzle.questions]
        assert sorted(families) == sorted(FAMILIES)
