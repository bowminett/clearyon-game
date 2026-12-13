"""Database tables (SQLAlchemy 2.0 typed ORM).

Two groups:
- Reference data, rebuilt from the scraper: Club, Player, PlayerSeason
- Game data, created by the game itself: DailyPuzzle, PuzzleQuestion, Guess

Change a model -> create a migration: `uv run alembic revision --autogenerate -m "..."`.
"""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON}  # noqa: RUF012


# --- Reference data -------------------------------------------------------------------


class Club(Base):
    __tablename__ = "clubs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The scraper's own identifier, so re-ingesting updates rather than duplicates.
    # nrl.com data has no player id, so for now this is the player's name.
    external_id: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    # Aggregates derived from seasons at ingest time (see pipeline.ingest).
    position: Mapped[str | None] = mapped_column(String(30))
    debut_year: Mapped[int | None]
    final_year: Mapped[int | None]
    career_games: Mapped[int] = mapped_column(default=0)

    seasons: Mapped[list["PlayerSeason"]] = relationship(
        back_populates="player", cascade="all, delete-orphan"
    )


class PlayerSeason(Base):
    """One row per player, club and season: the core fact table the questions query."""

    __tablename__ = "player_seasons"
    __table_args__ = (UniqueConstraint("player_id", "club_id", "season"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    season: Mapped[int] = mapped_column(index=True)
    games: Mapped[int]
    tries: Mapped[int] = mapped_column(default=0)
    position: Mapped[str | None] = mapped_column(String(30))

    player: Mapped[Player] = relationship(back_populates="seasons")
    club: Mapped[Club] = relationship()


# --- Game data ------------------------------------------------------------------------


class DailyPuzzle(Base):
    __tablename__ = "daily_puzzles"

    id: Mapped[int] = mapped_column(primary_key=True)
    puzzle_date: Mapped[date] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    questions: Mapped[list["PuzzleQuestion"]] = relationship(
        back_populates="puzzle", order_by="PuzzleQuestion.position", cascade="all, delete-orphan"
    )


class PuzzleQuestion(Base):
    __tablename__ = "puzzle_questions"
    __table_args__ = (UniqueConstraint("puzzle_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    puzzle_id: Mapped[int] = mapped_column(ForeignKey("daily_puzzles.id"))
    position: Mapped[int]  # 1..5
    template_key: Mapped[str] = mapped_column(String(50))
    params: Mapped[dict[str, Any]]
    prompt: Mapped[str] = mapped_column(String(300))
    # Set by hand when several answers tie for rarest (`clearyon set-winner`).
    match_winner_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", name="fk_puzzle_questions_match_winner_player_id")
    )

    puzzle: Mapped[DailyPuzzle] = relationship(back_populates="questions")


class Guess(Base):
    """Every answer submitted. Logged from day one so crowd pick-rates can feed rarity later."""

    __tablename__ = "guesses"
    __table_args__ = (
        # One answer per question per player-session.
        UniqueConstraint("question_id", "session_id"),
        Index("ix_guesses_question_player", "question_id", "player_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("puzzle_questions.id"))
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))  # None = time ran out
    session_id: Mapped[str] = mapped_column(String(64))
    is_correct: Mapped[bool]
    score: Mapped[int]  # rarity 0-100
    band: Mapped[str] = mapped_column(String(20))
    points: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
