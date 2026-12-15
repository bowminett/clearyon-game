from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.game import service
from clearyon.game.rarity import MATCH_WINNER, TRY_TIME
from clearyon.models import Club, DailyPuzzle, Player, PuzzleQuestion
from clearyon.pipeline.ingest import SeasonRow, load_rows
from tests.conftest import row


@pytest.fixture
def tied_question(session: Session) -> PuzzleQuestion:
    """'Played for the Storm in 2025': two answers tied on 1 game, one obvious answer."""
    load_rows(
        session,
        [
            row("Star", "Storm", 2025, games=25),
            row("Cameo A", "Storm", 2025, games=1),
            row("Cameo B", "Storm", 2025, games=1),
        ],
    )
    club_id = session.scalars(select(Club.id)).one()
    q = PuzzleQuestion(
        position=1,
        template_key="club_in_season",
        prompt="Storm 2025",
        params={"club_id": club_id, "season": 2025},
    )
    session.add(DailyPuzzle(puzzle_date=date(2026, 1, 1), questions=[q]))
    session.commit()
    return q


def _player(session: Session, name: str) -> Player:
    return session.scalars(select(Player).where(Player.name == name)).one()


def test_tie_is_flagged_until_a_winner_is_chosen(session: Session, tied_question: PuzzleQuestion):
    tied = service.rarest_tie(session, tied_question)
    assert [p.name for p in tied] == ["Cameo A", "Cameo B"]
    assert service.score_guess(session, tied_question, tied[0]).band == TRY_TIME

    service.set_match_winner(session, tied_question, tied[1])
    assert service.rarest_tie(session, tied_question) == []
    assert service.score_guess(session, tied_question, tied[1]).band == MATCH_WINNER
    assert service.score_guess(session, tied_question, tied[0]).band == TRY_TIME


def test_cannot_choose_an_invalid_winner(session: Session, tied_question: PuzzleQuestion):
    load_rows(session, [row("Eels player", "Eels", 2025)])
    with pytest.raises(ValueError, match="isn't a valid answer"):
        service.set_match_winner(session, tied_question, _player(session, "Eels player"))


def test_same_name_scores_the_namesake_who_fits(session: Session, tied_question: PuzzleQuestion):
    """Two players called 'Sione Katoa': only the Storm one fits 'Storm 2025'."""
    load_rows(
        session,
        [
            SeasonRow("katoa-storm", "Sione Katoa", "Winger", "Storm", 2025, 20),
            SeasonRow("katoa-eels", "Sione Katoa", "Prop", "Eels", 2025, 20),
        ],
    )
    namesakes = list(session.scalars(select(Player).where(Player.name == "Sione Katoa")))
    assert len(namesakes) == 2

    result = service.best_guess(session, tied_question, namesakes)
    assert result.correct
    assert result.player is not None and result.player.external_id == "katoa-storm"


def test_next_puzzle_is_the_coming_sydney_midnight():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from clearyon.game.service import next_puzzle_at

    sydney = ZoneInfo("Australia/Sydney")
    # 11pm UTC on 14 Dec is 10am on 15 Dec in Sydney (AEDT, UTC+11).
    at = next_puzzle_at(datetime(2026, 12, 14, 23, 0, tzinfo=ZoneInfo("UTC")))
    assert at == datetime(2026, 12, 16, 0, 0, tzinfo=sydney)
    assert at.utcoffset() == timedelta(hours=11)
