from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings, resolve_safe_audio_path
from app.main import create_app


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())
    res = client.get("/api/health")
    assert res.status_code == 200
    payload = res.json()
    assert payload["data"]["status"] == "ok"
    assert payload["data"]["service"] == "mugestudio-backend"
    assert "sqlite" in payload["data"]


@pytest.mark.parametrize(
    "origin",
    ["http://localhost:3000", "http://127.0.0.1:3000"],
)
def test_cors_allows_default_local_origins(
    origin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("CORS_ORIGIN", raising=False)
    client = TestClient(create_app(load_settings()))

    preflight = client.options(
        "/api/health",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == origin

    res = client.get("/api/health", headers={"Origin": origin})
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == origin


def test_cors_loads_multiple_origins_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setenv(
        "CORS_ORIGIN", "http://localhost:3000, http://127.0.0.1:3000/"
    )
    cfg = load_settings()
    assert cfg.cors_origins == (
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    )
    assert cfg.cors_origin == "http://localhost:3000"

    monkeypatch.setenv("CORS_ORIGINS", "http://example.local:3000,http://127.0.0.1:4000")
    cfg_primary = load_settings()
    assert cfg_primary.cors_origins == (
        "http://example.local:3000",
        "http://127.0.0.1:4000",
    )


def test_unknown_route_returns_standard_404_envelope() -> None:
    client = TestClient(create_app())
    res = client.get("/api/does-not-exist")
    assert res.status_code == 404
    payload = res.json()
    assert payload["errorCode"] == "NOT_FOUND"
    assert "Route not found" in payload["error"]


def test_resolve_safe_audio_path_blocks_traversal(tmp_path: Path) -> None:
    valid = resolve_safe_audio_path("demo/kyoto-piano-sketch.wav", audio_root=tmp_path)
    assert valid == (tmp_path / "demo" / "kyoto-piano-sketch.wav").resolve()

    with pytest.raises(ValueError, match="Invalid audio relative path"):
        resolve_safe_audio_path("../../.env", audio_root=tmp_path)
