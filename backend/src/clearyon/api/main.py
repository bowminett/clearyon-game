"""FastAPI app. Run locally with: uv run clearyon serve"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from clearyon.api import admin
from clearyon.api.routes import router
from clearyon.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Clearyon", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )
    app.include_router(router)
    app.include_router(admin.router)

    # In production the same server hands out the built web game. Mounted last, so
    # every /api route above wins over a file of the same name.
    if (settings.web_dist_dir / "index.html").is_file():
        app.middleware("http")(_cache_headers)
        app.mount("/", StaticFiles(directory=settings.web_dist_dir, html=True), name="web")
    return app


async def _cache_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Vite names built files by content hash (assets/index-3f9a.js), so those can be cached
    forever; index.html must be re-checked each visit or players keep yesterday's code."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif not path.startswith("/api"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app = create_app()
