# Clearyon

A daily NRL game: five questions, and for each one you name the **rarest** player you can
that still fits. Obvious answers score near 0, deep cuts score near 100.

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

- **Scraper schema changed** → edit `RAW_SEASONS_SQL` in `pipeline/ingest.py`; `test_reads_scraper_schema` shows the expected shape.
- **New question type** → add a class to `game/templates.py` and register it in `TEMPLATES`, plus a test.
- **New column or table** → edit `models.py`, then `uv run alembic revision --autogenerate -m "what changed"` and review the generated file.
- **Tune rarity** → `game/rarity.py` is pure functions; change them test-first.
- **Rarest-answer tie** → `generate` flags it; choose the match winner with `uv run clearyon set-winner <question id> "<player name>"`. Until you do, tied players get try time and nobody gets match winner.
- **Player art / pitch look** → sprites are text grids in `web/src/pitch/sprites.ts` (one character per pixel, colours in `PALETTE`); pitch layout and colours in `web/src/pitch/draw.ts`; run speed in `web/src/pitch/motion.ts`.
- **Scoring bands** → thresholds and points live in `game/rarity.py` (`TRY_TIME`, `LINE_BREAK`, ...).

## Known limits / next steps

- Players are identified by **name** (nrl.com data has no id). Two players with the same name would merge.
- Rarity is currently **games played within the ingested seasons**. Crowd pick-rates (`rarity.blend`) are ready to be wired in once guesses build up.
- Deploy: frontend to Cloudflare Pages/Vercel, API to Fly.io/Render, Postgres on Neon/Supabase, nightly `clearyon generate` via a scheduled GitHub Action.
