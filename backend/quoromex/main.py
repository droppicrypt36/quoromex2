"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import __version__
from .api.v1.router import api_router
from .biosim import catalog  # noqa: F401  (registers the shipped models)
from .config import FRONTEND_DIR, get_settings
from .db.session import create_all
from .logging_conf import configure_logging, get_logger
from .molecular.descriptors import backend_status

logger = get_logger("app")

DESCRIPTION = """
Computational biotechnology platform for research on bacterial communication,
quorum sensing and quorum quenching.

**Two engines.** *BIO-SIM* integrates abstract mathematical models of
population, signal and response dynamics. *MOLECULAR* manages chemical and
protein records and computes molecular descriptors.

**One rule.** A computational prediction is never the same object as an
experimentally demonstrated effect. Every parameter carries a unit and an
evidence level; a prediction only becomes a calibrated simulation parameter
through the Discovery Bridge, which requires a documented, non-circular
calibration and refuses the request otherwise.

Simulation output describes model behaviour. Unless every parameter is
calibrated or experimental, it is not a quantitative statement about biology,
and every response says so in its own payload.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("starting %s %s (%s)", settings.app_name, __version__, settings.environment)
    create_all()
    status = backend_status()
    if not status.available:
        logger.warning(
            "molecular descriptor backend unavailable; descriptor endpoints will "
            "return 503. Install with: %s",
            status.install_hint,
        )
    else:
        logger.info("molecular descriptor backend: %s %s", status.name, status.version)
    if not settings.auth_enabled:
        logger.warning(
            "QUOROMEX_API_KEY is not set: the API is unauthenticated. Set it "
            "before exposing this service beyond localhost."
        )
    yield
    logger.info("shutting down")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix=settings.api_prefix)

    @app.exception_handler(ValidationError)
    def domain_validation_error(_request: Request, exc: ValidationError) -> JSONResponse:
        """Map domain-record validation to 422.

        Request bodies are validated by the route schemas, but the scientific
        record types validate again on construction (SMILES shape, amino-acid
        alphabet, DOI form, a quantitative value without a unit). A rejection
        there is still the caller's input being wrong, so it is reported as 422
        with the offending field, not as a server error.
        """
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {
                        "loc": list(error.get("loc", ())),
                        "msg": error.get("msg"),
                        "type": error.get("type"),
                    }
                    for error in exc.errors()
                ],
                "source": "scientific record validation",
            },
        )

    static_dir = FRONTEND_DIR / "static"
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def dashboard():
        index = FRONTEND_DIR / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse(  # pragma: no cover - only without the frontend
            {
                "application": settings.app_name,
                "version": __version__,
                "api": settings.api_prefix,
                "docs": "/docs",
            }
        )

    return app


app = create_app()


__all__ = ["app", "create_app"]
