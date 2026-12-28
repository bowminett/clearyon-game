from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy.orm import Session

from clearyon.game import generator
from clearyon.game.generator import generate_puzzle, has_good_spread
from clearyon.game.templates import FAMILIES, TEMPLATES, Answers

DAY = date(2026, 3, 1)
FAMOUS = {1: 1e9, 2: 1e9, 3: 1e9}  # everyone's heard of them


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
    answers = Answers(career={1: 1, 2: 10, 3: 100}, relevant=None, fame=FAMOUS)
    monkeypatch.setattr(generator, "answer_games", lambda *_: answers)
    for day in range(1, 15):
        puzzle = generator.generate_puzzle(seeded, date(2026, 3, day), min_answers=3)
        families = [generator.TEMPLATES[q.template_key].family for q in puzzle.questions]
        assert len(families) == len(set(families)) == 6


@dataclass
class _FakeClub(_Fake):
    """A question about one of a handful of clubs."""

    def sample_params(self, rng, session):
        return {"club_id": rng.randrange(8), "n": rng.random()}


def test_one_question_per_club(seeded: Session, monkeypatch: pytest.MonkeyPatch):
    fakes = [_FakeClub(f"{family}{i}", family) for family in FAMILIES for i in range(3)]
    monkeypatch.setattr(generator, "TEMPLATES", {f.key: f for f in fakes})
    answers = Answers(career={1: 1, 2: 10, 3: 100}, relevant=None, fame=FAMOUS)
    monkeypatch.setattr(generator, "answer_games", lambda *_: answers)
    for day in range(1, 15):
        puzzle = generator.generate_puzzle(seeded, date(2026, 3, day), min_answers=3)
        clubs = [q.params["club_id"] for q in puzzle.questions]
        assert len(clubs) == len(set(clubs)) == 6


def test_clubs_in_a_question():
    assert generator.clubs_in({"club_a_id": 1, "club_b_id": 2, "club_a": "A"}) == {1, 2}
    assert generator.clubs_in({"club_id": 3, "season": 2020}) == {3}
    assert generator.clubs_in({"tries": 20}) == set()


def test_two_new_kinds_a_day_easiest_first(seeded: Session, monkeypatch: pytest.MonkeyPatch):
    fakes = [_Fake(f"{family}{i}", family) for family in FAMILIES for i in range(3)]
    monkeypatch.setattr(generator, "TEMPLATES", {f.key: f for f in fakes})
    monkeypatch.setattr(generator, "FEATURED", {f.key for f in fakes if f.key.endswith("0")})

    def answers(session, key, params):
        famous = 2 + int(params["n"] * 50)  # how many well-known players fit
        career = {pid: 1 + pid for pid in range(60)}
        return Answers(career, None, {pid: 1e9 if pid < famous else 0 for pid in career})

    monkeypatch.setattr(generator, "answer_games", answers)
    for day in range(1, 15):
        puzzle = generator.generate_puzzle(seeded, date(2026, 3, day))
        assert sum(q.template_key in generator.FEATURED for q in puzzle.questions) == 2
        famous = [int(q.params["n"] * 50) for q in puzzle.questions]
        assert famous == sorted(famous, reverse=True)
        assert [q.position for q in puzzle.questions] == [1, 2, 3, 4, 5, 6]


def test_retired_kinds_are_never_asked(seeded: Session):
    for day in range(1, 8):
        puzzle = generate_puzzle(seeded, date(2026, 3, day))
        assert not {q.template_key for q in puzzle.questions} & generator.RETIRED
