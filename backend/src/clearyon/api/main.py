"""FastAPI app. Run locally with: uv run clearyon serve"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from clearyon.api import admin
from clearyon.api.routes import router
from clearyon.config import get_settings


def create_app() -> FastAPI:
    app = FastAPI(title="Clearyon", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Admin-Token"],
    )
    app.include_router(router)
    app.include_router(admin.router)
    return app


app = create_app()
