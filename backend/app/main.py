"""FastAPI application. Binds to loopback only (see Procfile.dev)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app import __version__
from app.api import (
    acled_weekly,
    actors,
    border,
    charts,
    claims,
    clusters,
    crime,
    designations,
    documents,
    events,
    firearms,
    grid_labels,
    health,
    labels,
    llm,
    patterns,
    persons,
    precursors,
    priority,
    reference,
    route_indicators,
    snapshots,
    strategic,
    uxs_labels,
)
from app.core.config import get_settings
from app.core.logging import configure_logging

CLASSIFICATION = "UNCLASSIFIED — OPEN-SOURCE INFORMATION ONLY"


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    configure_logging(get_settings().log_level)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Cartel OSINT Dashboard API",
        version=__version__,
        description=CLASSIFICATION,
        lifespan=_lifespan,
    )
    app.add_middleware(GZipMiddleware, minimum_size=2048)  # map layers are large GeoJSON
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "DELETE",
        ],  # writes: /labels, /grid/labels, /uxs/labels, /claims; POST: /charts/render
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(reference.router)
    app.include_router(events.router)
    app.include_router(acled_weekly.router)
    app.include_router(border.router)
    app.include_router(actors.router)
    for module in (
        documents,
        clusters,
        designations,
        crime,
        llm,
        labels,
        grid_labels,
        uxs_labels,
        charts,
        persons,
        priority,
        patterns,
        claims,
        snapshots,
        route_indicators,
        precursors,
        firearms,
        strategic,
    ):
        app.include_router(module.router)
    return app


app = create_app()
