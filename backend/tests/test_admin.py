"""Tier review: the admin API and moving players between bands."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from clearyon.api.main import create_app
from clearyon.config import Settings, get_settings
from clearyon.db import get_session
from clearyon.game import service
from clearyon.game.generator import generate_puzzle
from clearyon.models import DailyPuzzle

TOKEN = "test-admin-token"


@pytest.fixture
def puzzle(seeded: Session) -> DailyPuzzle:
    return generate_puzzle(seeded, service.today())


def _client(seeded: Session, admin_token: str | None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: seeded
    app.dependency_overrides[get_settings] = lambda: Settings(admin_token=admin_token)
    return TestClient(app)


@pytest.fixture
def admin(seeded: Session) -> TestClient:
    client = _client(seeded, TOKEN)
    client.headers["X-Admin-Token"] = TOKEN
    return client


def test_admin_is_off_without_a_token_setting(seeded: Session, puzzle: DailyPuzzle):
    client = _client(seeded, None)
    res = client.get(f"/api/admin/puzzles/{puzzle.puzzle_date}", headers={"X-Admin-Token": "x"})
    assert res.status_code == 404


def test_wrong_password_is_refused(seeded: Session, puzzle: DailyPuzzle):
    client = _client(seeded, TOKEN)
    url = f"/api/admin/puzzles/{puzzle.puzzle_date}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"X-Admin-Token": "nope"}).status_code == 401


def test_lists_every_answer_rarest_first(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    body = admin.get(f"/api/admin/puzzles/{puzzle.puzzle_date}").json()
    assert len(body["questions"]) == 6  # a six-tackle set
    q = body["questions"][0]
    assert len(q["answers"]) == len(service.answer_scores(seeded, puzzle.questions[0]))
    points = [a["band"]["points"] for a in q["answers"]]
    assert points == sorted(points, reverse=True)
    assert not any(a["set_by_hand"] for a in q["answers"])


def _answer(question: dict, player_id: int) -> dict:
    return next(a for a in question["answers"] if a["player"]["id"] == player_id)


def test_moving_a_player_changes_scoring(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    scores = service.answer_scores(seeded, question)
    obvious = min(scores, key=lambda p: scores[p])
    url = f"/api/admin/questions/{question.id}/tiers"
    auto = service.question_tiers(seeded, question).band(obvious).key

    moved = admin.post(url, json={"player_id": obvious, "band": "line_break"}).json()
    answer = _answer(moved, obvious)
    assert (answer["band"]["key"], answer["auto_band"]["key"], answer["set_by_hand"]) == (
        "line_break",
        auto,
        True,
    )
    player = seeded.get_one(service.Player, obvious)
    assert service.score_guess(seeded, question, player).band.key == "line_break"

    reset = admin.post(url, json={"player_id": obvious, "band": None}).json()
    assert _answer(reset, obvious)["band"]["key"] == auto


def test_one_match_winner_at_a_time(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    a, b = list(service.answer_scores(seeded, question))[:2]
    url = f"/api/admin/questions/{question.id}/tiers"
    admin.post(url, json={"player_id": a, "band": "match_winner"})
    body = admin.post(url, json={"player_id": b, "band": "match_winner"}).json()
    winners = [x["player"]["id"] for x in body["answers"] if x["band"]["key"] == "match_winner"]
    assert winners == [b]


def test_rejects_bad_moves(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    url = f"/api/admin/questions/{question.id}/tiers"
    valid = next(iter(service.answer_scores(seeded, question)))
    assert admin.post(url, json={"player_id": valid, "band": "time_up"}).status_code == 422
    assert admin.post(url, json={"player_id": -1, "band": "hit_up"}).status_code == 422
