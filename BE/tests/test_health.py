from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import resolve_safe_audio_path
from app.main import create_app


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(create_app())
    res = client.get("/api/health")
    assert res.status_code == 200
    payload = res.json()
    assert payload["data"]["status"] == "ok"
    assert payload["data"]["service"] == "mugestudio-backend"
    assert "sqlite" in payload["data"]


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
