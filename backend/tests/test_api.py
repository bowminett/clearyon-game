from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from clearyon.game import service
from clearyon.game.generator import generate_puzzle
from clearyon.game.templates import TEMPLATES
from clearyon.models import Player, PuzzleQuestion

SESSION_ID = "test-session-123"


def _todays_first_question(seeded: Session) -> PuzzleQuestion:
    return generate_puzzle(seeded, service.today()).questions[0]


def test_health(client: TestClient):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_todays_puzzle_does_not_leak_answers(client: TestClient, seeded: Session):
    _todays_first_question(seeded)
    body = client.get("/api/puzzles/today").json()
    assert len(body["questions"]) == 5
    assert set(body["questions"][0]) == {"id", "position", "prompt"}


def test_missing_puzzle_is_404(client: TestClient):
    assert client.get("/api/puzzles/2001-01-01").status_code == 404


def test_search(client: TestClient):
    results = client.get("/api/players/search", params={"q": "smith"}).json()
    assert results and all("smith" in r["name"].lower() for r in results)


def test_correct_guess_scores_and_second_guess_is_rejected(client: TestClient, seeded: Session):
    q = _todays_first_question(seeded)
    valid_id = next(iter(TEMPLATES[q.template_key].valid_player_ids(seeded, q.params)))
    url = f"/api/questions/{q.id}/guesses"

    first = client.post(url, json={"player_id": valid_id, "session_id": SESSION_ID})
    assert first.status_code == 200
    assert first.json()["correct"] is True
    assert 0 <= first.json()["score"] <= 100

    again = client.post(url, json={"player_id": valid_id, "session_id": SESSION_ID})
    assert again.status_code == 409


def test_wrong_guess_scores_zero(client: TestClient, seeded: Session):
    q = _todays_first_question(seeded)
    valid = TEMPLATES[q.template_key].valid_player_ids(seeded, q.params)
    wrong = next(p for p in seeded.query(Player) if p.id not in valid)
    body = client.post(
        f"/api/questions/{q.id}/guesses", json={"player_id": wrong.id, "session_id": SESSION_ID}
    ).json()
    assert (body["correct"], body["score"]) == (False, 0)
