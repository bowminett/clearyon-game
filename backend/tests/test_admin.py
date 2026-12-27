"""Tier review: the admin API, moving players between bands and swapping questions."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from clearyon.api.main import create_app
from clearyon.config import Settings, get_settings
from clearyon.db import get_session
from clearyon.game import service
from clearyon.game.generator import generate_puzzle
from clearyon.models import DailyPuzzle, Guess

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


# --- Week board: swapping questions between days ------------------------------------


def _days_ahead(seeded: Session, *offsets: int) -> list[DailyPuzzle]:
    today = service.today()
    return [generate_puzzle(seeded, today + timedelta(days=n)) for n in offsets]


def _prompts(admin: TestClient, day: DailyPuzzle) -> list[str]:
    body = admin.get(f"/api/admin/puzzles/{day.puzzle_date}").json()
    return [q["prompt"] for q in body["questions"]]


def test_board_lists_days_and_what_is_locked(admin: TestClient, seeded: Session):
    today, tomorrow = _days_ahead(seeded, 0, 1)
    body = admin.get("/api/admin/board", params={"start": str(today.puzzle_date)}).json()
    assert [d["date"] for d in body] == [str(today.puzzle_date), str(tomorrow.puzzle_date)]
    assert (body[0]["locked"], body[1]["locked"]) == ("already live", None)
    assert len(body[1]["questions"]) == 6
    assert all(q["family"] for q in body[1]["questions"])


def test_swap_moves_questions_between_days(admin: TestClient, seeded: Session):
    one, two = _days_ahead(seeded, 1, 2)
    before_one, before_two = _prompts(admin, one), _prompts(admin, two)
    a, b = one.questions[1], two.questions[4]
    res = admin.post("/api/admin/questions/swap", json={"question_a": a.id, "question_b": b.id})
    assert res.status_code == 200
    assert [d["date"] for d in res.json()] == [str(one.puzzle_date), str(two.puzzle_date)]
    after_one, after_two = _prompts(admin, one), _prompts(admin, two)
    assert after_one[1] == before_two[4] and after_two[4] == before_one[1]
    assert after_one[:1] + after_one[2:] == before_one[:1] + before_one[2:]  # the rest stay


def test_swap_within_a_day_reorders_it(admin: TestClient, seeded: Session):
    (day,) = _days_ahead(seeded, 1)
    before = _prompts(admin, day)
    a, b = day.questions[0], day.questions[5]
    admin.post("/api/admin/questions/swap", json={"question_a": a.id, "question_b": b.id})
    after = _prompts(admin, day)
    assert after == [before[5], *before[1:5], before[0]]


def test_live_and_played_days_are_locked(admin: TestClient, seeded: Session):
    today, tomorrow, later = _days_ahead(seeded, 0, 1, 2)
    swap = {"question_a": today.questions[0].id, "question_b": tomorrow.questions[0].id}
    assert admin.post("/api/admin/questions/swap", json=swap).status_code == 409

    seeded.add(
        Guess(
            question_id=later.questions[0].id,
            player_id=None,
            session_id="early-bird",
            is_correct=False,
            score=0,
            band="time_up",
            points=0,
        )
    )
    seeded.commit()
    swap = {"question_a": tomorrow.questions[0].id, "question_b": later.questions[3].id}
    res = admin.post("/api/admin/questions/swap", json=swap)
    assert res.status_code == 409 and "already played" in res.json()["detail"]
