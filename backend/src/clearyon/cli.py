"""Command line: `uv run clearyon --help`."""

from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

import typer
from rich import print as rprint
from sqlalchemy import select
from sqlalchemy.orm import Session

from clearyon.config import get_settings
from clearyon.db import SessionLocal, backup_sqlite, restore_sqlite, sqlite_path
from clearyon.game import schedule, service, stats
from clearyon.game.generator import generate_puzzle
from clearyon.game.names import MatchKind
from clearyon.models import Player, PuzzleQuestion
from clearyon.pipeline import ingest as ingest_mod
from clearyon.pipeline import seed as seed_mod

app = typer.Typer(help="Clearyon: daily NRL rarest-answer game", no_args_is_help=True)


@app.command()
def ingest(
    raw_db: Annotated[Path | None, typer.Argument(help="Scraper's nrl.db")] = None,
    seasons_only: Annotated[
        bool, typer.Option(help="Only refresh season totals, not matches (needs less memory)")
    ] = False,
) -> None:
    """Load the scraper's database into the game's tables."""
    settings = get_settings()
    path = raw_db or settings.raw_db_path
    with SessionLocal() as session:
        result = ingest_mod.ingest(session, path, settings.season_window, seasons_only=seasons_only)
    rprint(
        f"[green]Loaded {result.season_rows} player-season rows, {result.matches} matches "
        f"and {result.appearances} appearances from {path}[/green]"
    )


@app.command()
def seed(players: int = 600) -> None:
    """Fill the database with fake data (for trying things without the scraper)."""
    with SessionLocal() as session:
        n = seed_mod.seed(session, players)
    rprint(f"[green]Seeded {n} fake player-season rows[/green]")


@app.command()
def generate(
    start: Annotated[str | None, typer.Option(help="YYYY-MM-DD, default today")] = None,
    days: Annotated[int, typer.Option(help="How many consecutive days to generate")] = 1,
    quiet: Annotated[
        bool,
        typer.Option(
            help="Print no questions or player names, only counts. For logs others can read "
            "(the nightly GitHub Action's logs are public)."
        ),
    ] = False,
) -> None:
    """Generate daily puzzles (skips days that already have one) and flag rarest-answer ties."""
    first = date.fromisoformat(start) if start else service.today()
    settings = get_settings()
    tied_dates: list[date] = []
    with SessionLocal() as session:
        for offset in range(days):
            d = first + timedelta(days=offset)
            puzzle = generate_puzzle(
                session,
                d,
                n_questions=settings.questions_per_puzzle,
                min_answers=settings.min_answers_per_question,
            )
            if quiet:
                if any(service.rarest_tie(session, q) for q in puzzle.questions):
                    tied_dates.append(d)
                continue
            rprint(f"[bold]{d}[/bold]")
            for q in puzzle.questions:
                rprint(f"  {q.position}. {q.prompt}  [dim](question {q.id})[/dim]")
                _warn_tie(session, q)
        if quiet:
            last = stats.last_puzzle_date(session)
            ahead = (last - service.today()).days if last else -1
            rprint(f"Puzzles ready through {last} ({ahead} days ahead).")
            if tied_dates:
                listed = ", ".join(str(d) for d in tied_dates)
                rprint(f"Rarest-answer ties to pick on the #admin page: {listed}")


@app.command()
def remake(
    start: Annotated[str, typer.Argument(help="First day, YYYY-MM-DD")],
    end: Annotated[str, typer.Argument(help="Last day, YYYY-MM-DD")],
) -> None:
    """Replace upcoming days' questions with new ones.

    Skips days that are live, already played, or have answers set by hand. Prints dates
    only, never questions.
    """
    settings = get_settings()
    today = service.today()
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    with SessionLocal() as session:
        for offset in range((last - first).days + 1):
            d = first + timedelta(days=offset)
            puzzle = service.get_puzzle(session, d)
            if puzzle is None:
                rprint(f"{d} [yellow]skipped: no puzzle[/yellow]")
            elif reason := schedule.keep_reason(session, puzzle, today):
                rprint(f"{d} [yellow]skipped: {reason}[/yellow]")
            else:
                schedule.remake(
                    session,
                    puzzle,
                    today,
                    n_questions=settings.questions_per_puzzle,
                    min_answers=settings.min_answers_per_question,
                )
                rprint(f"{d} [green]remade[/green]")


@app.command("refresh-fame")
def refresh_fame() -> None:
    """Recalculate how well known every player is, after changing the fame numbers in rarity.py.

    Today, and upcoming days you've sorted by hand, keep every answer in its current band.
    Prints dates only.
    """
    with SessionLocal() as session:
        for d in service.pin_reviewed_tiers(session, service.today()):
            rprint(f"{d} kept as it is")
        ingest_mod.recompute_player_totals(session)
        session.commit()
    rprint("[green]Fame recalculated: every other upcoming day uses the new numbers[/green]")


def _warn_tie(session: Session, question: PuzzleQuestion) -> None:
    tied = service.rarest_tie(session, question)
    if tied:
        names = ", ".join(p.name for p in tied)
        rprint(f"     [yellow]! {len(tied)} tied for rarest: {names}[/yellow]")
        rprint(
            f'     [yellow]  pick one: uv run clearyon set-winner {question.id} "<name>"[/yellow]'
        )


@app.command("set-winner")
def set_winner(
    question_id: Annotated[int, typer.Argument(help="Question id (shown by `generate`)")],
    name: Annotated[str, typer.Argument(help="Exact player name")],
) -> None:
    """Choose the single match-winner answer for a question with a rarest-answer tie."""
    with SessionLocal() as session:
        question = session.get(PuzzleQuestion, question_id)
        player = session.scalar(select(Player).where(Player.name == name))
        if question is None or player is None:
            rprint("[red]Unknown question id or player name[/red]")
            raise typer.Exit(1)
        try:
            service.set_match_winner(session, question, player)
        except ValueError as err:
            rprint(f"[red]{err}[/red]")
            raise typer.Exit(1) from None
        rprint(f"[green]{player.name} is the match winner for: {question.prompt}[/green]")


@app.command()
def play(day: Annotated[str | None, typer.Option(help="YYYY-MM-DD, default today")] = None) -> None:
    """Play a puzzle in the terminal. Nothing is saved."""
    d = date.fromisoformat(day) if day else service.today()
    with SessionLocal() as session:
        puzzle = service.get_puzzle(session, d)
        if puzzle is None:
            rprint(f"[red]No puzzle for {d}. Run: uv run clearyon generate[/red]")
            raise typer.Exit(1)
        total = 0
        for q in puzzle.questions:
            rprint(f"\n[bold]{q.position}. {q.prompt}[/bold]")
            while True:  # same rule as the web game: a wrong player just means try again
                result = service.best_guess(session, q, _ask_for_player(session, q))
                if result.correct:
                    break
                name = result.player.name if result.player else "That player"
                rprint(f"[red]{name} doesn't fit. Try again.[/red]")
            total += result.band.points
            player = result.player
            assert player is not None
            rprint(
                f"[green]{result.band.label}! +{result.band.points}[/green] "
                f"({player.name}, {player.career_games} games, "
                f"{result.valid_answer_count} valid answers)"
            )
        rprint(f"\n[bold]Total: {total}/{100 * len(puzzle.questions)}[/bold]")


def _ask_for_player(session: Session, question: PuzzleQuestion) -> list[Player]:
    """Same rules as the web game: exact name, or confirm one suggested spelling."""
    while True:
        match = service.match_answer(session, question, typer.prompt("Player"))
        if match.kind is MatchKind.SUGGESTION and match.suggestion:
            if not typer.confirm(f"Did you mean {match.suggestion}?", default=True):
                continue
            match = service.match_answer(session, question, match.suggestion)
        if match.kind is MatchKind.EXACT:
            return [p for pid in match.player_ids if (p := session.get(Player, pid))]
        if match.kind is MatchKind.SEVERAL:
            rprint("[yellow]More than one player has that last name, type the full name[/yellow]")
            continue
        rprint("[yellow]No player by that name, try their full name[/yellow]")


@app.command()
def backup(
    folder: Annotated[
        Path | None, typer.Argument(help="Where to put the copy (default: backups/ by the DB)")
    ] = None,
    keep: Annotated[int, typer.Option(min=1, help="How many copies to keep")] = 14,
) -> None:
    """Save a consistent copy of the SQLite game database, dropping the oldest copies."""
    url = get_settings().database_url
    try:
        dest = backup_sqlite(url, folder or _backup_dir(url), keep)
    except (ValueError, FileNotFoundError) as err:
        rprint(f"[red]Backup failed: {err}[/red]")
        raise typer.Exit(1) from None
    rprint(f"[green]Backed up to {dest} ({dest.stat().st_size // 1024} KB)[/green]")


def _backup_dir(database_url: str) -> Path:
    """backups/ next to the database file: on production's volume, so copies survive deploys."""
    path = sqlite_path(database_url)
    return path.parent / "backups" if path else Path("backups")


@app.command()
def restore(
    backup_file: Annotated[Path, typer.Argument(help="A copy made by `clearyon backup`")],
    folder: Annotated[
        Path | None, typer.Option(help="Where the safety copy goes (default: backups/ by the DB)")
    ] = None,
) -> None:
    """Put a backup back as the live database. Saves a copy of the current one first."""
    url = get_settings().database_url
    if not backup_file.is_file():
        rprint(f"[red]No such file: {backup_file}[/red]")
        raise typer.Exit(1)
    try:
        safety = backup_sqlite(url, folder or _backup_dir(url), keep=1000)
        restore_sqlite(backup_file, url)
    except (ValueError, FileNotFoundError) as err:
        rprint(f"[red]Restore failed: {err}[/red]")
        raise typer.Exit(1) from None
    rprint(f"[green]Restored {backup_file}. The database as it was is saved at {safety}[/green]")


@app.command("stats")
def show_stats(days: Annotated[int, typer.Option(help="How many recent days")] = 14) -> None:
    """Players per day (one per browser), and how far ahead puzzles exist."""
    last_day = service.today()
    with SessionLocal() as session:
        counts = stats.daily_players(session, last_day - timedelta(days=days - 1), last_day)
        for offset in range(days - 1, -1, -1):
            d = last_day - timedelta(days=offset)
            rprint(f"{d}  {counts.get(d, 0):>6} players")
        rprint(f"Puzzles exist through {stats.last_puzzle_date(session)}")


@app.command()
def serve(port: int = 8000) -> None:
    """Run the API with auto-reload (development only)."""
    import uvicorn

    uvicorn.run("clearyon.api.main:app", port=port, reload=True)


if __name__ == "__main__":
    app()
