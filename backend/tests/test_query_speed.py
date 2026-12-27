"""The answer queries must use an index: they run on every guess, over every game played."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session


@pytest.mark.parametrize("extra", ["", " AND position = 'Fullback'"])
def test_club_appearances_use_the_index(session: Session, extra: str):
    plan = session.execute(
        text(
            "EXPLAIN QUERY PLAN SELECT player_id, count(*) FROM appearances "
            f"WHERE club_id = 1{extra} GROUP BY player_id"
        )
    ).all()
    assert any("ix_appearances_club_position" in row.detail for row in plan), plan
