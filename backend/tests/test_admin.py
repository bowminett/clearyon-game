"""Tier review: the admin API, moving players between bands and swapping questions."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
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

    moved = admin.post(url, json={"moves": [{"player_id": obvious, "band": "line_break"}]}).json()
    answer = _answer(moved, obvious)
    assert (answer["band"]["key"], answer["auto_band"]["key"], answer["set_by_hand"]) == (
        "line_break",
        auto,
        True,
    )
    player = seeded.get_one(service.Player, obvious)
    assert service.score_guess(seeded, question, player).band.key == "line_break"

    reset = admin.post(url, json={"moves": [{"player_id": obvious, "band": None}]}).json()
    assert _answer(reset, obvious)["band"]["key"] == auto


def test_one_match_winner_at_a_time(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    a, b = list(service.answer_scores(seeded, question))[:2]
    url = f"/api/admin/questions/{question.id}/tiers"
    admin.post(url, json={"moves": [{"player_id": a, "band": "match_winner"}]})
    body = admin.post(url, json={"moves": [{"player_id": b, "band": "match_winner"}]}).json()
    winners = [x["player"]["id"] for x in body["answers"] if x["band"]["key"] == "match_winner"]
    assert winners == [b]


def test_rejects_bad_moves(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    url = f"/api/admin/questions/{question.id}/tiers"
    valid = next(iter(service.answer_scores(seeded, question)))
    assert (
        admin.post(url, json={"moves": [{"player_id": valid, "band": "time_up"}]}).status_code
        == 422
    )
    assert admin.post(url, json={"moves": [{"player_id": -1, "band": "hit_up"}]}).status_code == 422


def test_moves_several_players_at_once(admin: TestClient, puzzle: DailyPuzzle, seeded: Session):
    question = puzzle.questions[0]
    group = list(service.answer_scores(seeded, question))[:3]
    url = f"/api/admin/questions/{question.id}/tiers"

    def send(band: str | None, ids: list[int]):
        return admin.post(url, json={"moves": [{"player_id": p, "band": band} for p in ids]})

    moved = send("line_break", group).json()
    assert {_answer(moved, p)["band"]["key"] for p in group} == {"line_break"}

    # One bad player, or two match winners: nothing in the group moves.
    assert send("hit_up", [*group, -1]).status_code == 422
    assert send("match_winner", group).status_code == 422
    tiers = service.question_tiers(seeded, question)
    assert {tiers.band(p).key for p in group} == {"line_break"}

    reset = send(None, group).json()
    assert not any(_answer(reset, p)["set_by_hand"] for p in group)


def test_reviewed_days_keep_their_bands_when_fame_changes(seeded: Session):
    today = service.today()
    live, sorted_day, untouched = (
        generate_puzzle(seeded, today + timedelta(days=n)) for n in range(3)
    )
    q = sorted_day.questions[0]
    service.set_tiers(seeded, q, {next(iter(service.answer_scores(seeded, q))): "line_break"})

    def bands(day: DailyPuzzle):
        found = [service.question_tiers(seeded, q) for q in day.questions]
        return [{p: t.band(p).key for p in t.scores} for t in found]

    before = {d.id: bands(d) for d in (live, sorted_day, untouched)}
    assert service.pin_reviewed_tiers(seeded, today) == [live.puzzle_date, sorted_day.puzzle_date]
    for player in seeded.scalars(select(service.Player)):
        player.fame = 1000 - player.fame
    seeded.commit()
    assert bands(live) == before[live.id]
    assert bands(sorted_day) == before[sorted_day.id]
    assert bands(untouched) != before[untouched.id]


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


# --- Stats ---------------------------------------------------------------------------


def _play(seeded: Session, day: DailyPuzzle, who: str, answers: int, points: int = 10) -> None:
    """Answer the first `answers` questions; points 0 = ran out of time."""
    for q in day.questions[:answers]:
        player_id = next(iter(service.answer_scores(seeded, q))) if points else None
        seeded.add(Guess(question_id=q.id, session_id=who, player_id=player_id, score=0,
                         is_correct=bool(points), band="hit_up", points=points))  # fmt: skip
    seeded.commit()


def test_stats_need_the_password(seeded: Session, puzzle: DailyPuzzle):
    client = _client(seeded, TOKEN)
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get(f"/api/admin/stats/{puzzle.puzzle_date}").status_code == 401


def test_stats_with_no_games_yet(admin: TestClient, puzzle: DailyPuzzle):
    body = admin.get("/api/admin/stats").json()
    assert body == {"days": [], "players": 0, "could_return": 0, "came_back": 0}
    questions = admin.get(f"/api/admin/stats/{puzzle.puzzle_date}").json()
    assert [(q["answered"], q["avg_points"], q["most_picked"]) for q in questions] == [
        (0, None, [])
    ] * 6


def test_stats_count_new_returning_and_finished(admin: TestClient, seeded: Session):
    three_ago, _, yesterday, today = _days_ahead(seeded, -3, -2, -1, 0)
    _play(seeded, three_ago, "regular", 6, points=30)
    _play(seeded, three_ago, "one-off", 2)
    _play(seeded, yesterday, "regular", 6, points=10)
    _play(seeded, today, "regular", 3)
    _play(seeded, today, "brand-new", 6, points=60)

    body = admin.get("/api/admin/stats").json()
    rows = [(d["players"], d["new"], d["finished"], d["avg_points"]) for d in body["days"]]
    # Starts at the first game ever, keeps the quiet day, averages finishers only.
    assert rows == [(2, 2, 1, 180), (0, 0, 0, None), (1, 0, 1, 60), (2, 1, 1, 360)]
    assert body["days"][-1]["date"] == str(service.today())
    # "brand-new" only started today, so can't have come back yet.
    assert (body["players"], body["could_return"], body["came_back"]) == (3, 2, 1)

    # A shorter range still knows "regular" isn't new.
    week = admin.get("/api/admin/stats", params={"days": 2}).json()
    assert [(d["players"], d["new"]) for d in week["days"]] == [(1, 0), (2, 1)]
    assert (week["players"], week["could_return"], week["came_back"]) == (2, 0, 0)


def test_question_stats_show_drop_off_and_popular_answers(
    admin: TestClient, seeded: Session, puzzle: DailyPuzzle
):
    _play(seeded, puzzle, "a", 6, points=30)
    _play(seeded, puzzle, "b", 1, points=0)
    body = admin.get(f"/api/admin/stats/{puzzle.puzzle_date}").json()
    assert [q["position"] for q in body] == [1, 2, 3, 4, 5, 6]
    assert [(q["answered"], q["timed_out"], q["avg_points"]) for q in body[:2]] == [
        (2, 1, 15),
        (1, 0, 30),
    ]
    assert [p["percent"] for p in body[0]["most_picked"]] == [100]
    far_off = service.today() + timedelta(days=300)
    assert admin.get(f"/api/admin/stats/{far_off}").status_code == 404


def test_password_check(seeded: Session):
    client = _client(seeded, TOKEN)
    url = "/api/admin/check"
    assert client.get(url, headers={"X-Admin-Token": TOKEN}).status_code == 200
    assert client.get(url).status_code == 401
    # A pasted accent or symbol is a wrong password like any other, not a crash.
    for wrong in (b"", b"nope", b"caf\xe9", TOKEN.encode() + b"\xa3"):
        assert client.get(url, headers={b"X-Admin-Token": wrong}).status_code == 401


def test_every_admin_route_needs_the_password(seeded: Session):
    client = _client(seeded, TOKEN)
    paths = client.get("/openapi.json").json()["paths"]
    admin = {path: ops for path, ops in paths.items() if path.startswith("/api/admin")}
    assert len(admin) >= 6
    for path, ops in admin.items():
        url = path.replace("{puzzle_date}", "2026-01-01").replace("{question_id}", "1")
        for method in ops:
            assert client.request(method, url).status_code == 401, (method, path)
