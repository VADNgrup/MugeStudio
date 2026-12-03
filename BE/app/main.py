from __future__ import annotations

import platform
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, settings
from app.db.bootstrap import ensure_runtime_storage
from app.http_utils import register_exception_handlers
from app.routers import ai_services, editor, generations, projects, storage


def _make_lifespan(cfg: Settings):
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        ensure_runtime_storage(cfg)
        yield

    return lifespan


def _health_payload() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "mugestudio-backend",
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def create_app(cfg: Settings | None = None) -> FastAPI:
    active_settings = cfg or settings
    app = FastAPI(
        title="MugeStudio Backend API",
        version="0.1.0",
        lifespan=_make_lifespan(active_settings),
    )
    app.state.settings = active_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(active_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Range"],
        expose_headers=[
            "Content-Length",
            "Content-Range",
            "Accept-Ranges",
            "Content-Disposition",
        ],
    )

    register_exception_handlers(app)

    @app.get("/health")
    @app.get("/api/health")
    async def get_health() -> dict[str, dict[str, str]]:
        return {"data": _health_payload()}

    app.include_router(ai_services.router)
    app.include_router(generations.router)
    app.include_router(storage.router)
    app.include_router(projects.router)
    app.include_router(editor.router)

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
