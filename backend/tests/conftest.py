"""Shared test fixtures: a fresh in-memory database for every test."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from clearyon.api.main import create_app
from clearyon.db import get_session
from clearyon.models import Base
from clearyon.pipeline.ingest import SeasonRow, load_rows
from clearyon.pipeline.seed import fake_rows


@pytest.fixture
def session() -> Iterator[Session]:
    # StaticPool: every connection shares one in-memory database.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as s:
        yield s


@pytest.fixture
def seeded(session: Session) -> Session:
    load_rows(session, fake_rows(n_players=400))
    return session


def row(
    name: str, club: str, season: int, games: int = 10, tries: int = 0, position: str = "Prop"
) -> SeasonRow:
    return SeasonRow(name, name, position, club, season, games, tries)


@pytest.fixture
def client(seeded: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: seeded
    return TestClient(app)
