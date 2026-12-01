from __future__ import annotations

import platform
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.http_utils import register_exception_handlers


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Step 2 will hook runtime SQLite initialization from db/template.db here.
    yield


def _health_payload() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "mugestudio-backend",
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def create_app() -> FastAPI:
    app = FastAPI(
        title="MugeStudio Backend API",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.cors_origin],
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

    # Step 3 router mount points:
    # - /api/ai-services
    # - /api/projects & /api/projects/{project_id}/generations
    # - /api/generations
    # - /api/storage

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)
