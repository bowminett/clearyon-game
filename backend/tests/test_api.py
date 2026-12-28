from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game import service
from clearyon.game.generator import generate_puzzle
from clearyon.models import DailyPuzzle, Player, PuzzleQuestion

SESSION_ID = "test-session-123"


def _todays_puzzle(seeded: Session) -> DailyPuzzle:
    return generate_puzzle(seeded, service.today())


def _valid_and_invalid(seeded: Session, q: PuzzleQuestion) -> tuple[Player, Player]:
    scores = service.answer_scores(seeded, q)
    valid_id = min(scores, key=lambda pid: scores[pid])  # least obscure: the "obvious" answer
    valid = seeded.get(Player, valid_id)
    invalid = next(p for p in seeded.query(Player) if p.id not in scores)
    assert valid is not None
    return valid, invalid


def _guess(client: TestClient, q: PuzzleQuestion, name: str | None, sid: str = SESSION_ID):
    return client.post(f"/api/questions/{q.id}/guesses", json={"name": name, "session_id": sid})


def test_health(client: TestClient):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_todays_puzzle_does_not_leak_answers(client: TestClient, seeded: Session):
    _todays_puzzle(seeded)
    body = client.get("/api/puzzles/today").json()
    assert len(body["questions"]) == 6
    assert set(body["questions"][0]) == {"id", "position", "prompt"}


def test_missing_puzzle_is_404(client: TestClient):
    assert client.get("/api/puzzles/2001-01-01").status_code == 404


def test_there_is_no_player_search_to_browse(client: TestClient):
    assert client.get("/api/players/search", params={"q": "smith"}).status_code == 404


def test_obvious_answer_scores_its_band_and_second_guess_is_rejected(
    client: TestClient, seeded: Session
):
    q = _todays_puzzle(seeded).questions[0]
    valid, _ = _valid_and_invalid(seeded, q)

    first = _guess(client, q, valid.name.upper())  # case doesn't matter
    assert first.status_code == 200
    body = first.json()
    assert body["status"] == "scored"
    assert body["result"]["correct"] is True
    expected = service.question_tiers(seeded, q).band(valid.id)
    assert body["result"]["band"] == {
        "key": expected.key,
        "label": expected.label,
        "points": expected.points,
    }

    assert _guess(client, q, valid.name).status_code == 409


def test_typo_gets_a_suggestion_and_is_not_recorded(client: TestClient, seeded: Session):
    q = _todays_puzzle(seeded).questions[0]
    valid, _ = _valid_and_invalid(seeded, q)
    # Drop a letter from the first name (seeded names end in numbers: don't touch those).
    typo = valid.name[:2] + valid.name[3:]

    body = _guess(client, q, typo).json()
    assert body["status"] == "suggestion"
    assert body["suggestion"] == valid.name
    # Nothing was recorded, so accepting the suggestion still counts.
    assert _guess(client, q, valid.name).json()["status"] == "scored"


def test_last_name_alone_is_offered_only_when_it_means_one_player(
    client: TestClient, seeded: Session
):
    q = _todays_puzzle(seeded).questions[0]
    valid, invalid = _valid_and_invalid(seeded, q)
    valid.name, invalid.name = "Al Zedworth", "Bo Zedworth"
    seeded.commit()
    body = _guess(client, q, "zedworth").json()
    assert (body["status"], body["suggestion"]) == ("suggestion", "Al Zedworth")

    valid.name = "Al Other"  # now nobody called Zedworth fits, and two share the name
    another = seeded.scalars(
        select(Player).where(Player.id.not_in(service.answer_scores(seeded, q)))
    ).all()
    next(p for p in another if p.id != invalid.id).name = "Cy Zedworth"
    seeded.commit()
    assert _guess(client, q, "zedworth").json()["status"] == "several"
    assert _guess(client, q, None).json()["status"] == "scored"  # nothing was recorded


def test_unknown_name_is_not_found_and_not_recorded(client: TestClient, seeded: Session):
    q = _todays_puzzle(seeded).questions[0]
    assert _guess(client, q, "Nobody Atall").json()["status"] == "not_found"
    assert _guess(client, q, None).json()["status"] == "scored"  # can still answer


def test_wrong_player_is_invalid_and_not_recorded(client: TestClient, seeded: Session):
    q = _todays_puzzle(seeded).questions[0]
    valid, invalid = _valid_and_invalid(seeded, q)
    body = _guess(client, q, invalid.name).json()
    assert body == {
        "status": "invalid",
        "result": None,
        "suggestion": None,
        "invalid_name": invalid.name,
    }
    # Nothing was recorded, so a right answer still counts.
    assert _guess(client, q, valid.name).json()["result"]["correct"] is True


def test_timeout_is_recorded_and_cannot_be_retried(client: TestClient, seeded: Session):
    q = _todays_puzzle(seeded).questions[0]
    result = _guess(client, q, None).json()["result"]
    assert result["timed_out"] is True
    assert result["band"]["key"] == "time_up"
    assert result["player"] is None
    valid, _ = _valid_and_invalid(seeded, q)
    assert _guess(client, q, valid.name).status_code == 409


def test_review_is_locked_until_every_tackle_is_answered(client: TestClient, seeded: Session):
    puzzle = _todays_puzzle(seeded)
    url = f"/api/puzzles/{puzzle.puzzle_date}/review"
    for q in puzzle.questions[:-1]:
        _guess(client, q, None)
    assert client.get(url, params={"session_id": SESSION_ID}).status_code == 403

    valid, _ = _valid_and_invalid(seeded, puzzle.questions[-1])
    _guess(client, puzzle.questions[-1], valid.name)
    body = client.get(url, params={"session_id": SESSION_ID}).json()

    band = service.question_tiers(seeded, puzzle.questions[-1]).band(valid.id)
    assert body["total_points"] == band.points  # five timeouts + one correct answer
    assert body["max_points"] == 600
    last = body["questions"][-1]
    assert last["your_answer"]["id"] == valid.id
    assert 1 <= len(last["rarest"]) <= 3
    assert last["most_picked"] == [{"player": last["your_answer"], "percent": 100}]


def test_review_gives_your_rank_today(client: TestClient, seeded: Session):
    puzzle = _todays_puzzle(seeded)
    url = f"/api/puzzles/{puzzle.puzzle_date}/review"
    # Three other players: two time out everywhere, one gets a hit-up on the last question.
    for sid in ("other-player-1", "other-player-2", "other-player-3"):
        for q in puzzle.questions[:-1]:
            _guess(client, q, None, sid)
    for sid in ("other-player-1", "other-player-2"):
        _guess(client, puzzle.questions[-1], None, sid)
    valid, _ = _valid_and_invalid(seeded, puzzle.questions[-1])
    _guess(client, puzzle.questions[-1], valid.name, "other-player-3")

    first = client.get(url, params={"session_id": "other-player-1"}).json()
    # Only the 3 who finished count; player 3 is ahead, player 2 ties for second.
    assert (first["players"], first["rank"]) == (3, 2)

    for q in puzzle.questions:  # you: a hit-up on every question
        v, _ = _valid_and_invalid(seeded, q)
        _guess(client, q, v.name)
    body = client.get(url, params={"session_id": SESSION_ID}).json()
    assert (body["players"], body["rank"]) == (4, 1)
    assert body["next_puzzle_at"].endswith("+11:00") or body["next_puzzle_at"].endswith("+10:00")


def test_first_to_finish_ranks_first(client: TestClient, seeded: Session):
    puzzle = _todays_puzzle(seeded)
    for q in puzzle.questions:
        _guess(client, q, None)
    body = client.get(
        f"/api/puzzles/{puzzle.puzzle_date}/review", params={"session_id": SESSION_ID}
    )
    assert (body.json()["players"], body.json()["rank"]) == (1, 1)
