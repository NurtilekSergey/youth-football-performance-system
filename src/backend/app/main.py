"""FastAPI application entry point: `uvicorn app.main:app --reload`."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, players, sessions, teams
from app.core.config import get_settings

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Youth Football Performance Monitoring API",
        version="0.1.0",
        description="Decision-support backend: data entry, KPI engine, rule-based recommendations.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok"}

    for module in (auth, teams, players, sessions):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
