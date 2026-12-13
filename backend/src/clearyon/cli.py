"""Command line: `uv run clearyon --help`."""

from datetime import date, timedelta
from pathlib import Path
from typing import Annotated

import typer
from rich import print as rprint
from sqlalchemy.orm import Session

from clearyon.config import get_settings
from clearyon.db import SessionLocal
from clearyon.game import service
from clearyon.game.generator import generate_puzzle
from clearyon.models import Player
from clearyon.pipeline import ingest as ingest_mod
from clearyon.pipeline import seed as seed_mod

app = typer.Typer(help="Clearyon: daily NRL rarest-answer game", no_args_is_help=True)


@app.command()
def ingest(
    raw_db: Annotated[Path | None, typer.Argument(help="Scraper's nrl.db")] = None,
) -> None:
    """Load the scraper's database into the game's tables."""
    settings = get_settings()
    path = raw_db or settings.raw_db_path
    with SessionLocal() as session:
        n = ingest_mod.ingest(session, path, settings.season_window)
    rprint(f"[green]Loaded {n} player-season rows from {path}[/green]")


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
) -> None:
    """Generate daily puzzles (skips days that already have one)."""
    first = date.fromisoformat(start) if start else service.today()
    settings = get_settings()
    with SessionLocal() as session:
        for offset in range(days):
            d = first + timedelta(days=offset)
            puzzle = generate_puzzle(
                session,
                d,
                n_questions=settings.questions_per_puzzle,
                min_answers=settings.min_answers_per_question,
            )
            rprint(f"[bold]{d}[/bold]")
            for q in puzzle.questions:
                rprint(f"  {q.position}. {q.prompt}")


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
            player = _pick_player(session)
            result = service.score_guess(session, q, player)
            if result.correct:
                total += result.score
                rprint(
                    f"[green]✓ {player.name}: rarity {result.score}/100[/green] "
                    f"({player.career_games} games, {result.valid_answer_count} valid answers)"
                )
            else:
                rprint(f"[red]✗ {player.name} doesn't fit. 0 points.[/red]")
        rprint(f"\n[bold]Total: {total}/{100 * len(puzzle.questions)}[/bold]")


def _pick_player(session: Session) -> Player:
    while True:
        matches = service.search_players(session, typer.prompt("Player"), limit=8)
        if not matches:
            rprint("[yellow]No match, try again[/yellow]")
            continue
        for i, p in enumerate(matches, 1):
            rprint(f"  {i}) {p.name} ({p.position}, {p.debut_year}–{p.final_year})")
        choice = typer.prompt("Pick number (0 to search again)", type=int, default=1)
        if 1 <= choice <= len(matches):
            return matches[choice - 1]


@app.command()
def serve(port: int = 8000) -> None:
    """Run the API with auto-reload (development only)."""
    import uvicorn

    uvicorn.run("clearyon.api.main:app", port=port, reload=True)


if __name__ == "__main__":
    app()
