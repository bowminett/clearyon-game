"""FastAPI app. Run locally with: uv run clearyon serve"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from clearyon.api.routes import router
from clearyon.config import get_settings


def create_app() -> FastAPI:
    app = FastAPI(title="Clearyon", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    return app


app = create_app()
