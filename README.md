# Clearyon

A daily NRL game: six questions, and for each one you name the **rarest** player you can
that still fits. Obvious answers score closer to 0 whilst the rarest "Match Winner" scores 100.

## How it fits together

```
nrl-scraper/nrl.db  ──ingest──▶  game database  ──▶  FastAPI (backend/)  ──▶  React (web/)
 (your scraper,                  players, seasons,     /api/puzzles/today
  sibling folder)                puzzles, guesses      /api/players/search
                                                       /api/questions/{id}/guesses
```

| Folder | What | Stack |
|---|---|---|
| `backend/src/clearyon/pipeline` | Turn the scraper's per-match rows into per-season rows | Python, SQLAlchemy |
| `backend/src/clearyon/game` | Question templates, rarity scoring, daily generator | Python |
| `backend/src/clearyon/api` | HTTP API | FastAPI, Pydantic |
| `backend/migrations` | Database schema history | Alembic |
| `web/` | The game UI | TypeScript, React, Vite |

## First-time setup (Windows, PowerShell)

Needs [uv](https://docs.astral.sh/uv/) and Node (via `fnm`: `fnm install --lts`).

```powershell
cd backend
uv sync                      # create .venv and install everything
uv run pre-commit install    # run lint checks on every commit
uv run alembic upgrade head  # create the database tables
uv run clearyon ingest       # load the scraper's nrl.db
uv run clearyon generate --days 7
cd ..\web
npm install
```

## Day to day

Two terminals:

```powershell
cd backend; uv run clearyon serve    # API on http://localhost:8000 (docs at /docs)
```
```powershell
cd web; npm run dev                  # game on http://localhost:5173
```

Other commands: `uv run clearyon --help` (`play` lets you play a puzzle in the terminal,
`seed` fills the database with fake players).

## Checks (the same ones CI runs)

```powershell
cd backend; uv run ruff format .; uv run ruff check .; uv run pyright; uv run pytest
cd web; npm run lint; npm test; npm run build
```

## Common changes

- **Scraper schema changed** → edit the `RAW_*_SQL` queries in `pipeline/ingest.py`; `test_reads_scraper_schema` shows the expected shape.
- **New question type** → add a class to `game/templates.py` and register it in `TEMPLATES`, plus a test. Season-level questions query `player_seasons`; match-level ones (finals, grand finals, opponents) query `matches` + `appearances`. Find finals with `Match.stage`, never round numbers. Raise `NoQuestionError` from `sample_params` when the data has nothing to ask.
- **How a day is put together** → `LIMITS` in `game/generator.py`: one question per family and club, two of the newer kinds (`FEATURED` in `templates.py`), easiest first. To stop asking a type, add its key to `RETIRED` rather than deleting it, so old days keep working.
- **New column or table** → edit `models.py`, then `uv run alembic revision --autogenerate -m "what changed"` and review the generated file.
- **Tune rarity** → `game/rarity.py` is pure functions; change them test-first.
- **Rarest-answer tie** → `generate` flags it; choose the match winner with `uv run clearyon set-winner <question id> "<player name>"`. Until you do, tied players get try time and nobody gets match winner.
- **Player art / pitch look** → sprites are text grids in `web/src/pitch/sprites.ts` (one character per pixel, colours in `PALETTE`); pitch layout and colours in `web/src/pitch/draw.ts`; run speed in `web/src/pitch/motion.ts`; the answer reveal's timing and band ladder in `web/src/pitch/reveal.ts`; sound effects in `web/src/sound.ts`.
- **Scoring bands** → points live in `game/rarity.py` (`TRY_TIME`, `LINE_BREAK`, ...); how answers are shared between bands by rank and pool size is in `rank_band` and the constants above it.
- **Title, description, icon or link preview** → words are in `web/index.html`; the icons and share image are drawn by `web/scripts/make-images.ts` (run `node scripts/make-images.ts` from `web/`, needs Edge or Chrome).
- **Review and move tiers by hand** → set `CLEARYON_ADMIN_TOKEN` in `.env`, restart the API, open http://localhost:5173/#admin. Pick a date, check each question's answers sorted into tiers, and use ▲ ▼ to move a player (↺ hands them back to the algorithm). Click several players first to move them all together. Moves are per question, stored in `tier_overrides`, and only affect guesses made afterwards.
- **Questions per day** → `questions_per_puzzle` in `config.py` (6: a six-tackle set).

## Known limits / next steps

- Players are identified by nrl.com's **Player ID**, so namesakes stay apart and name changes merge. Every spelling is kept in `player_aliases` and accepted as an answer.
- A **last name alone** is offered back ("Did you mean ...?") when it can only mean one player: the only one with that name, or the only one who fits the question. Rules and typo limits are in `backend/src/clearyon/game/names.py`.
- Rarity blends **games in the question's context** (e.g. for that club; each template's `relevant_games`) with **career games**, 70/30 (`rarity.blended_scores`). Careers start at the first scraped season (2010), so earlier games aren't counted. Crowd pick-rates (`rarity.blend`) are ready to be wired in once guesses build up.
- Questions about one season lean recent (`templates.pick_season`): the latest 10 seasons are 4x as likely as older ones.
- nrl.com occasionally gives one player two ids: add the pair to `pipeline/player_merges.csv` and re-ingest (from a fresh database, so the old duplicate disappears).
- Deploy: one Fly.io machine in Singapore serves the API and the built game, with SQLite on a volume. Merges to `main` deploy automatically, and a nightly GitHub Action backs up and keeps puzzles two weeks ahead. See [docs/deploy.md](docs/deploy.md).
