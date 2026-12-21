# One image that runs the whole game: FastAPI serves /api/* and the built React page.
# Built by `fly deploy` (on Fly's builders, not your PC). Try it locally with:
#   docker build -t clearyon .
#   docker run --rm -p 8080:8080 -v clearyon-data:/data clearyon

# --- Stage 1: build the web game into static files (web/dist) ------------------------
FROM node:26-slim AS web
WORKDIR /app/web
# Copy the lockfile first so Docker can reuse the npm install layer when only code changes.
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- Stage 2: the Python app ---------------------------------------------------------
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1
WORKDIR /app/backend
# Dependencies first (cached between deploys), then the project itself.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --locked --no-dev
COPY --from=web /app/web/dist /app/web/dist

# `clearyon`, `alembic` and `uvicorn` on the PATH, so `fly ssh console -C "clearyon ..."` works.
ENV PATH="/app/backend/.venv/bin:$PATH" \
    CLEARYON_WEB_DIST_DIR=/app/web/dist \
    CLEARYON_DATABASE_URL=sqlite:////data/clearyon.db \
    CLEARYON_RAW_DB_PATH=/data/nrl.db \
    CLEARYON_CORS_ORIGINS=[]

EXPOSE 8080
# Migrations run here, at start-up, because only the running machine can see the /data
# volume (Fly's release_command runs on a separate machine without it). One uvicorn
# worker: SQLite has one writer at a time anyway, and the game is light.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn clearyon.api.main:app --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips='*'"]
