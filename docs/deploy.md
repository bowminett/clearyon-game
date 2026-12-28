# Running Clearyon in production

How the live game is hosted, and what to type for every routine job. All commands are
PowerShell, run from the repo root unless a step says otherwise. Replace `NAME` with
your Fly app name (the one in `fly.toml`).

## The live game at a glance

| | |
|---|---|
| Site | https://playclearyon.com (also `www.`; `https://clearyon.fly.dev` still works) |
| Admin page | https://playclearyon.com/#admin |
| Fly app | `clearyon`, personal org, region `sin` (Singapore) |
| Domain | `playclearyon.com`, registered at Porkbun, DNS at Porkbun |
| HTTPS | Let's Encrypt certificates issued by Fly, renewed automatically |
| Health check | https://playclearyon.com/api/health |

The share text ends with `playclearyon.com` (`SITE` in `web/src/share.ts`). Change it there
if the domain ever changes.

## How it fits together

```
players ──https──▶ playclearyon.com / NAME.fly.dev ── Fly.io, Singapore ─────────┐
                   │ one machine running the Docker image from ./Dockerfile      │
                   │   uvicorn + FastAPI   /api/*   (the game API)               │
                   │                       /*       (the built React game)       │
                   │   /data  (a 1 GB Fly volume: survives deploys)              │
                   │     clearyon.db   game DB: players, puzzles, guesses        │
                   │     nrl.db        copy of the scraper's DB, for ingest      │
                   │     backups/      nightly copies, newest 14                 │
                   └─────────────────────────────────────────────────────────────┘
GitHub Actions
  CI       every push and PR: lint, types, tests, build
  Deploy   after CI passes on main: backup → fly deploy → check /api/health
  Nightly  16:00 UTC: backup → make puzzles 15 days ahead
```

- **One address for page and API**, so the browser never makes cross-site calls and
  CORS doesn't come into it. `CLEARYON_CORS_ORIGINS` is empty in production.
- **SQLite on a volume.** The game is small (about 9 MB) and has one writer, so a
  database server would be one more thing to run and pay for. If the game outgrows one machine,
  switching to Postgres is a `CLEARYON_DATABASE_URL` change plus a data copy.
- **Migrations run when the machine starts** (`alembic upgrade head` in the Dockerfile's
  `CMD`). Fly's `release_command` can't be used: it runs on a temporary machine that
  doesn't have the volume.
- **The day rolls over at midnight Sydney time** whatever the server's clock says:
  `service.today()` uses `CLEARYON_TIMEZONE` (default `Australia/Sydney`, so AEDT in
  summer and AEST in winter).
- **This repo is public, and so are its Actions logs.** The nightly job runs
  `generate --quiet`, which prints dates and counts only, never questions or answers.
  Don't add steps that print puzzle content or database rows.

## What it costs

Roughly US$4–6 a month: a `shared-cpu-1x` machine with 512 MB (most of it), a 1 GB volume
(cents), and volume snapshots (cents). HTTPS certificates and the shared IPv4 address are
free. Check https://fly.io/pricing for current prices and the dashboard's billing page for
the real number.

## First deploy (once)

**Before you start:** merge the pull requests you want live (at least the gameplay polish
branch: it stops the same question type appearing twice in a set). Step 8 creates two
weeks of puzzles with whatever generator is deployed, and puzzles that already exist are
never regenerated.

1. **Install the Fly CLI** and sign up. Signing up asks for a card.
   ```powershell
   iwr https://fly.io/install.ps1 -useb | iex
   ```
   Open a new terminal so `fly` is on your PATH (it installs to `%USERPROFILE%\.fly\bin`;
   if `fly` still isn't found, run it as `& "$env:USERPROFILE\.fly\bin\flyctl.exe"`), then:
   ```powershell
   fly auth signup
   ```
   (`fly auth login` if you already have an account.)

2. **Create the app.** The name becomes `NAME.fly.dev`, and must be unused across all of Fly.
   ```powershell
   fly apps create NAME
   ```
   Put the same name in `fly.toml` (`app = "NAME"`), commit it, and merge.

3. **Create the volume** for the database, in Singapore (Fly's closest region to Australia now that it has no Sydney), with snapshots kept for 30 days.
   Fly warns that one volume means no redundancy: that's expected, answer `y`.
   ```powershell
   fly volumes create clearyon_data --app NAME --region sin --size 1 --snapshot-retention 30
   ```

4. **Set the admin password** as a Fly secret: stored encrypted, given to the app as an
   environment variable, never in git. Use a long random string and keep it in your
   password manager. You type it on the `#admin` page.
   ```powershell
   fly secrets set --app NAME CLEARYON_ADMIN_TOKEN=paste-your-long-random-string
   ```

5. **Deploy.** Fly builds the Docker image on its servers, starts the machine, and the
   machine creates the empty database tables.
   ```powershell
   fly deploy
   ```

6. **Upload the scraper's data.** Run this from the folder that holds `nrl.db`, which
   avoids quoting the space in Windows paths:
   ```powershell
   cd ..\nrl-scraper
   fly ssh sftp put nrl.db /data/nrl.db --app NAME
   cd ..\clearyon
   ```

7. **Load it into the game DB** (`CLEARYON_RAW_DB_PATH` already points at `/data/nrl.db`).
   A full ingest needs about 350 MB on top of the running game, which is more than the
   512 MB machine has: it gets killed ("Out of memory" in `fly logs`, exit code 255).
   So raise the memory for the ingest and lower it again afterwards. Each change restarts
   the machine, a few seconds offline:
   ```powershell
   fly scale memory 1024 --app NAME
   fly ssh console -C "clearyon ingest"
   fly scale memory 512 --app NAME
   ```
   Everything else (the game, nightly `generate` and `backup`) fits in 512 MB easily: the
   nightly jobs peak at about 80 MB.

8. **Make puzzles** for today and the next two weeks. This prints the questions and any
   rarest-answer ties to your own terminal only.
   ```powershell
   fly ssh console -C "clearyon generate --days 15"
   ```
   Resolve any ties at `https://NAME.fly.dev/#admin`.

9. **Play it** at `https://NAME.fly.dev`.

10. **Let GitHub deploy for you.** Create a deploy token. It can deploy and SSH into this app
    only, not the rest of your Fly account.
    ```powershell
    fly tokens create deploy --app NAME --expiry 8760h
    ```
    Copy the whole output, starting `FlyV1`. On GitHub go to the repo's **Settings → Secrets
    and variables → Actions → New repository secret**, name it `FLY_API_TOKEN` and paste the
    token. It expires in a year (8760 h): repeat this step then. Next, open **Actions → Nightly
    → Run workflow** once and check it goes green.

11. **Uptime alerts.** Sign up for a free uptime checker (for example UptimeRobot or
    Better Stack). Add two HTTP monitors, every 5 minutes, alerting your email:
    - `https://NAME.fly.dev/api/health`: the site is up;
    - `https://NAME.fly.dev/api/puzzles/today`: today's puzzle exists. It returns 404 when
      there isn't one.

12. **Your own domain (optional).** Buy it from any registrar, then:
    ```powershell
    fly certs add yourdomain.com --app NAME
    fly certs add www.yourdomain.com --app NAME
    ```
    Each command prints the DNS records to create at your registrar. For Clearyon these
    are, for both `@` (the bare domain) and `www`:

    | Type | Value |
    |---|---|
    | `A` | `66.241.125.38` (the app's shared IPv4) |
    | `AAAA` | `2a09:8280:1::264:b072:0` (the app's own IPv6) |

    Delete any "parking" or URL-forwarding records the registrar added on `@` or `www`.
    On Cloudflare, set the records to "DNS only" (grey cloud), or Fly can't issue the
    certificate. Fly issues it within minutes of DNS pointing at it. Check with:
    ```powershell
    fly certs check yourdomain.com --app NAME
    ```
    `NAME.fly.dev` keeps working too. If your own PC says the domain doesn't exist after
    others can reach it, Windows is remembering an older answer: run `ipconfig /flushdns`.

## Redeploying (everyday)

Merge a pull request into `main`. CI runs; when it's green, **Deploy** backs up the
database, ships the new version and checks `/api/health`. Watch it in the repo's
**Actions** tab. The site is unavailable for roughly 10–20 seconds while the one machine
restarts.

Merging several pull requests close together is fine: each run ships the newest commit on
`main` that has passed CI, so an older one can't end up live last.

To redeploy without a code change: **Actions → Deploy → Run workflow** (leave the box
blank). From your PC, `fly deploy` does the same.

## Rolling back

**Actions → Deploy → Run workflow**, and enter the commit SHA of the last good version
(from the commit list on GitHub). It deploys that exact code.

**If the bad version added a migration,** the old code doesn't know the new database
revision and the machine won't start. Undo the migration first, while the bad version is
still running:
```powershell
fly ssh console -C "alembic downgrade -1"
```
then deploy the old commit. When in doubt, restore the backup that Deploy took just before
the bad version (see Backups).

## Puzzles

The Nightly workflow keeps puzzles 15 days ahead, so a few failed nights don't matter.
GitHub emails you when a run fails. If any upcoming question has a rarest-answer tie, the
run shows a yellow warning with the date: pick the match winner on the `#admin` page. Until
you do, nobody can score Match winner on that question.

By hand:
```powershell
fly ssh console -C "clearyon generate --days 15"
fly ssh console -C "clearyon set-winner QUESTION_ID 'Player Name'"
```

A day that already has a puzzle is never regenerated by `generate`. To replace upcoming days
with new questions, back up, then give the first and last day:
```powershell
fly ssh console -C "clearyon backup"
fly ssh console -C "clearyon remake 2027-01-05 2027-01-11"
```
It skips days that are live, already played, or have answers you set by hand.

GitHub pauses scheduled workflows in a public repo after 60 days without commits. It emails
a warning first. Re-enable Nightly from the Actions tab.

## New season data (re-ingest)

Re-scrape in `nrl-scraper` as usual, then upload and ingest. Ingest updates players in
place and rebuilds matches, so guesses and puzzles are kept. Back up first anyway:
```powershell
fly ssh console -C "clearyon backup"
fly ssh console -C "rm /data/nrl.db"
cd ..\nrl-scraper
fly ssh sftp put nrl.db /data/nrl.db --app NAME
cd ..\clearyon
fly scale memory 1024 --app NAME
fly ssh console -C "clearyon ingest"
fly scale memory 512 --app NAME
```
If only season totals need refreshing (say, a new count column on `player_seasons`), run
`clearyon ingest --seasons-only` instead: it leaves matches alone and needs no memory bump.

After changing the fame numbers in `rarity.py`, run `clearyon backup` then
`clearyon refresh-fame`: deploying alone doesn't change the fame stored for each player. Today
and the days you've sorted by hand keep their bands; other upcoming days use the new numbers.

(`sftp put` never overwrites a file, hence the `rm` first. The memory bump is explained
in first deploy step 7.)
To add a `player_merges.csv` pair, the README says to re-ingest from a fresh database. In
production that would lose guesses, so don't. Ingest merges new rows into existing
players, and a stale duplicate player only matters if questions keep choosing them.

## Backups

Two layers:

1. **Copies on the volume** (`/data/backups`, newest 14), made by `clearyon backup` every
   night and before every deploy (`backups/` sits beside the database file, so on the volume).
   Quick to restore. They protect against mistakes (a bad
   ingest, a bad migration), but they live on the same disk.
2. **Fly volume snapshots**, daily, kept 30 days, stored apart from the volume. They
   protect against losing the volume itself.

**Download a copy to your PC** before anything risky, or monthly for peace of mind:
```powershell
fly ssh console -C "ls -l /data/backups"
fly ssh sftp get /data/backups/clearyon-YYYYMMDDTHHMMSSZ.db backups\clearyon-latest.db
```
(`backups\` is a folder of your choosing outside git. `*.db` is already ignored.)

**Restore from a copy on the volume.** `restore` first saves the current database as
another backup, so it can be undone:
```powershell
fly ssh console -C "clearyon restore /data/backups/clearyon-YYYYMMDDTHHMMSSZ.db"
```

**Restore a copy from your PC:** upload it with `fly ssh sftp put file.db
/data/upload.db --app NAME`, then `clearyon restore /data/upload.db` as above. The game picks up the restored data at once, with no restart.

**Restore a whole volume snapshot** (the volume is lost or broken): list snapshots with
`fly volumes list` and `fly volumes snapshots list VOLUME_ID`. Then create a new volume
from one with `fly volumes create clearyon_data --snapshot-id SNAPSHOT_ID --region sin`
and move the machine onto it. Fly's guide on restoring from a snapshot has the current
steps: https://fly.io/docs/volumes/snapshots/

## Monitoring

- **Is it up?** The uptime checker emails you (step 11). Fly also restarts the machine
  if `/api/health` stops answering.
- **Errors:** `fly logs` streams the server's output live, including Python tracebacks.
  The Fly dashboard's Monitoring tab shows the same logs and CPU and memory graphs.
- **How many people play:** open the admin page's **Stats** tab for players per day, how
  many come back or finish, and how each question went. It's all counted from the game's
  own guesses, so there are no tracking scripts and no cookie banner. For just the daily
  counts in a terminal:
  ```powershell
  fly ssh console -C "clearyon stats --days 14"
  ```
  One "player" is one browser, so a phone and a laptop count as two.
- **Machine state:** `fly status`. **A shell on the server:** `fly ssh console`.

## Settings reference

Set in the `Dockerfile` (same for every deploy) or with `fly secrets set` (secret or
per-environment). See `backend/src/clearyon/config.py` for all of them.

| Setting | Production value | Where |
|---|---|---|
| `CLEARYON_DATABASE_URL` | `sqlite:////data/clearyon.db` | Dockerfile |
| `CLEARYON_RAW_DB_PATH` | `/data/nrl.db` | Dockerfile |
| `CLEARYON_WEB_DIST_DIR` | `/app/web/dist` | Dockerfile |
| `CLEARYON_CORS_ORIGINS` | `[]` (same-site, none needed) | Dockerfile |
| `CLEARYON_ADMIN_TOKEN` | your long random string | `fly secrets set` |
| `FLY_API_TOKEN` | deploy token | GitHub repo secret |
