"""FastAPI application entry point: `uvicorn app.main:app --reload`."""
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import auth, players, recommendations, sessions, teams
from app.core.config import get_settings
from app.rules import RuleSetError

API_PREFIX = "/api/v1"
logger = logging.getLogger(__name__)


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

    @app.exception_handler(RuleSetError)
    def rule_set_error(_: Request, exc: RuleSetError) -> JSONResponse:
        logger.error("Recommendation rules cannot be used: %s", exc)
        return JSONResponse({"detail": "Recommendation rules are misconfigured, see the server log"}, status_code=503)

    for module in (auth, teams, players, sessions, recommendations):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
