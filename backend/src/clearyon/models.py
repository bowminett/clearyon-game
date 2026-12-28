"""Database tables (SQLAlchemy 2.0 typed ORM).

Two groups:
- Reference data, rebuilt from the scraper: Club, Player, PlayerAlias, PlayerSeason,
  Match, Appearance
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
    # nrl.com's numeric playerId (as text), so re-ingesting updates rather than
    # duplicates. It stays the same through name changes and club moves.
    external_id: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(100), index=True)  # most recent spelling
    # Aggregates derived from seasons at ingest time (see pipeline.ingest).
    position: Mapped[str | None] = mapped_column(String(30))
    debut_year: Mapped[int | None]
    final_year: Mapped[int | None]
    career_games: Mapped[int] = mapped_column(default=0)
    # Players already playing in the first scraped season had careers before it that the
    # data can't see. A rough, capped guess at those games, used only for rarity
    # (see pipeline.ingest.estimate_prior_games).
    prior_games_estimate: Mapped[int] = mapped_column(default=0, server_default="0")
    # How well known they are, for rarity (game.rarity.fame_score). Set at ingest.
    fame: Mapped[float] = mapped_column(default=0.0, server_default="0")

    seasons: Mapped[list["PlayerSeason"]] = relationship(
        back_populates="player", cascade="all, delete-orphan"
    )
    aliases: Mapped[list["PlayerAlias"]] = relationship(
        back_populates="player", cascade="all, delete-orphan"
    )


class PlayerAlias(Base):
    """Every spelling a player has appeared under ("Matt Dufty", "Matthew Dufty").

    All of them are accepted as answers; the review shows `Player.name`.
    """

    __tablename__ = "player_aliases"
    __table_args__ = (UniqueConstraint("player_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))

    player: Mapped[Player] = relationship(back_populates="aliases")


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
    # Counts behind the "Skills" questions ("Name a player who was sin-binned in 2024").
    goals: Mapped[int] = mapped_column(default=0, server_default="0")  # conversions, penalties
    field_goals: Mapped[int] = mapped_column(default=0, server_default="0")
    sin_bins: Mapped[int] = mapped_column(default=0, server_default="0")
    intercepts: Mapped[int] = mapped_column(default=0, server_default="0")
    forty_twenties: Mapped[int] = mapped_column(default=0, server_default="0")
    position: Mapped[str | None] = mapped_column(String(30))

    player: Mapped[Player] = relationship(back_populates="seasons")
    club: Mapped[Club] = relationship()


class Match(Base):
    """One NRL match. `stage` says regular season or which finals week."""

    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(30), unique=True)  # nrl.com matchId
    season: Mapped[int] = mapped_column(index=True)
    round: Mapped[int]
    # regular, finals-week-1, finals-week-2, finals-week-3 or grand-final. Use this,
    # not `round`, to find finals: their round numbers differ between seasons.
    stage: Mapped[str] = mapped_column(String(20), index=True)
    home_club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    away_club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    home_score: Mapped[int]
    away_score: Mapped[int]
    winner_club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))  # None = draw


class Appearance(Base):
    """One row per player per match they took the field in."""

    __tablename__ = "appearances"
    __table_args__ = (
        UniqueConstraint("match_id", "player_id"),
        # Marking a guess looks up one club's games (often in one position). Without this
        # SQLite reads all 115k+ rows each time.
        # player_id is in it so counting starts never has to open the rows themselves.
        Index("ix_appearances_club_position", "club_id", "position", "player_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), index=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    tries: Mapped[int] = mapped_column(default=0)
    field_goals: Mapped[int] = mapped_column(default=0, server_default="0")  # 1- and 2-pointers
    # Where they lined up that game: "Hooker", or a bench role like "Interchange".
    position: Mapped[str | None] = mapped_column(String(30))

    match: Mapped[Match] = relationship()
    player: Mapped[Player] = relationship()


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
    position: Mapped[int]  # 1..6, one per tackle
    template_key: Mapped[str] = mapped_column(String(50))
    params: Mapped[dict[str, Any]]
    prompt: Mapped[str] = mapped_column(String(300))
    # Set by hand when several answers tie for rarest (`clearyon set-winner`).
    match_winner_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id", name="fk_puzzle_questions_match_winner_player_id")
    )

    puzzle: Mapped[DailyPuzzle] = relationship(back_populates="questions")


class TierOverride(Base):
    """A hand-picked band for one answer to one question (set on the #admin page).

    Beats the algorithm's band. Match winner isn't stored here: that's
    `PuzzleQuestion.match_winner_player_id`, as there can only be one.
    """

    __tablename__ = "tier_overrides"
    __table_args__ = (UniqueConstraint("question_id", "player_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("puzzle_questions.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    band: Mapped[str] = mapped_column(String(20))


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
