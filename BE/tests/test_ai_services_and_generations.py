from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db.bootstrap import build_template_db
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "data"
    cfg = Settings(
        host="127.0.0.1",
        port=8000,
        cors_origin="http://localhost:3000",
        data_dir=data_dir,
        audio_dir=data_dir / "audio",
        db_path=data_dir / "mugestudio.db",
        template_db_path=tmp_path / "db" / "template.db",
        demo_audio_source_dir=settings.demo_audio_source_dir,
        acestep_base_url="http://127.0.0.1:8001",
    )
    build_template_db(
        template_path=cfg.template_db_path,
        demo_audio_source_dir=cfg.demo_audio_source_dir,
    )
    return TestClient(create_app(cfg))


def test_ai_services_crud_ssrf_and_health(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUGE_DUMMY_DELAY_SECONDS", "0")
    # API keys must come from the DB only; an env var must have no effect.
    monkeypatch.setenv("GEMINI_API_KEY", "env-key-must-be-ignored")

    with _make_client(tmp_path) as client:
        # List seeded services
        res = client.get("/api/ai-services")
        assert res.status_code == 200
        services = res.json()["data"]
        assert len(services) == 3
        assert services[0]["id"] == "dummy-audio"
        assert services[0]["isDefault"] is True

        # SSRF protection: local service cannot target metadata IP
        bad_local = client.post(
            "/api/ai-services",
            json={
                "name": "Bad Local",
                "provider": "custom",
                "deployment": "local",
                "baseUrl": "http://169.254.169.254/latest",
            },
        )
        assert bad_local.status_code == 400
        assert bad_local.json()["errorCode"] == "SSRF_BLOCKED"

        # SSRF protection: cloud service must use https and non-private IP
        bad_cloud = client.post(
            "/api/ai-services",
            json={
                "name": "Bad Cloud",
                "provider": "custom",
                "deployment": "cloud",
                "baseUrl": "https://10.0.0.1/api",
            },
        )
        assert bad_cloud.status_code == 400
        assert bad_cloud.json()["errorCode"] == "SSRF_BLOCKED"

        # Create valid custom local service
        created = client.post(
            "/api/ai-services",
            json={
                "name": "Local Test Synth",
                "provider": "custom",
                "deployment": "local",
                "baseUrl": "http://127.0.0.1:9009",
                "model": "test-v1",
            },
        )
        assert created.status_code == 201
        new_id = created.json()["data"]["id"]

        # Cannot disable active default service
        disable_default = client.patch(
            "/api/ai-services/dummy-audio", json={"enabled": False}
        )
        assert disable_default.status_code == 409

        # Switch default to new service, then switch back and delete
        switched = client.patch(f"/api/ai-services/{new_id}", json={"isDefault": True})
        assert switched.status_code == 200
        assert switched.json()["data"]["isDefault"] is True

        delete_default = client.delete(f"/api/ai-services/{new_id}")
        assert delete_default.status_code == 409

        client.patch("/api/ai-services/dummy-audio", json={"isDefault": True})
        deleted = client.delete(f"/api/ai-services/{new_id}")
        assert deleted.status_code == 200
        assert deleted.json()["data"]["deleted"] is True

        # Health check: dummy-audio is online
        h_dummy = client.post("/api/ai-services/dummy-audio/health")
        assert h_dummy.status_code == 200
        assert h_dummy.json()["data"]["online"] is True

        # Health check: gemini-lyria uses the API key stored in the DB (env var ignored)
        h_gemini_off = client.post("/api/ai-services/gemini-lyria-cloud/health")
        assert h_gemini_off.status_code == 200
        assert h_gemini_off.json()["data"]["online"] is False
        assert h_gemini_off.json()["data"]["service"]["hasSecret"] is False

        # Invalid API key format is rejected
        bad_key = client.patch(
            "/api/ai-services/gemini-lyria-cloud", json={"apiKey": "abc def"}
        )
        assert bad_key.status_code == 400
        assert bad_key.json()["errorCode"] == "INVALID_API_KEY"

        # Save API key via API -> stored in DB, never echoed back
        set_key = client.patch(
            "/api/ai-services/gemini-lyria-cloud", json={"apiKey": "  test-secret-key  "}
        )
        assert set_key.status_code == 200
        assert set_key.json()["data"]["hasSecret"] is True
        assert "apiKey" not in set_key.json()["data"]
        assert "test-secret-key" not in set_key.text

        listed = client.get("/api/ai-services")
        assert "test-secret-key" not in listed.text

        db_path = tmp_path / "data" / "mugestudio.db"
        with sqlite3.connect(db_path) as raw:
            stored = raw.execute(
                "SELECT api_key FROM ai_services WHERE id = 'gemini-lyria-cloud'"
            ).fetchone()[0]
        assert stored == "test-secret-key"

        h_gemini_on = client.post("/api/ai-services/gemini-lyria-cloud/health")
        assert h_gemini_on.status_code == 200
        assert h_gemini_on.json()["data"]["online"] is True
        assert "test-secret-key" not in h_gemini_on.text

        # Updating other fields without apiKey keeps the stored key
        renamed = client.patch(
            "/api/ai-services/gemini-lyria-cloud", json={"name": "Gemini Renamed"}
        )
        assert renamed.json()["data"]["hasSecret"] is True

        # Empty string clears the key
        cleared = client.patch("/api/ai-services/gemini-lyria-cloud", json={"apiKey": ""})
        assert cleared.status_code == 200
        assert cleared.json()["data"]["hasSecret"] is False

        # Create a cloud service with an API key in one request
        created_cloud = client.post(
            "/api/ai-services",
            json={
                "name": "Cloud With Key",
                "provider": "gemini-lyria",
                "deployment": "cloud",
                "baseUrl": "https://generativelanguage.googleapis.com/v1beta/interactions",
                "model": "lyria-3.5",
                "apiKey": "another-secret",
            },
        )
        assert created_cloud.status_code == 201
        assert created_cloud.json()["data"]["hasSecret"] is True
        assert "another-secret" not in created_cloud.text


def test_legacy_runtime_db_is_migrated_with_api_key_column(tmp_path: Path) -> None:
    from app.db.client import get_connection, migrate_schema

    db_path = tmp_path / "legacy.db"
    conn = get_connection(db_path, enable_wal=False)
    try:
        conn.execute(
            "CREATE TABLE ai_services (id TEXT PRIMARY KEY, name TEXT NOT NULL, secret_ref TEXT)"
        )
        migrate_schema(conn)
        migrate_schema(conn)  # idempotent
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(ai_services)")}
    finally:
        conn.close()
    assert "api_key" in cols


def test_async_generation_flow_and_audio_range_streaming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUGE_DUMMY_DELAY_SECONDS", "0")

    with _make_client(tmp_path) as client:
        # 1. Start generation (202 Accepted)
        start = client.post(
            "/api/projects/midnight-in-kyoto/generations",
            json={
                "serviceId": "dummy-audio",
                "mode": "prompt",
                "clipName": "Warm tape drums",
                "input": {
                    "prompt": "Warm lo-fi drum groove",
                    "instrument": "Drum",
                    "mood": "Lo-fi",
                    "bpm": 96,
                    "key": "C minor",
                    "durationSeconds": 8,
                    "effects": ["Reverb"],
                    "negativePrompt": "vocals",
                },
            },
        )
        assert start.status_code == 202
        queued = start.json()["data"]
        assert queued["status"] == "queued"
        assert queued["versionNo"] == 4
        assert queued["isDemo"] is True
        gen_id = queued["generationId"]

        # 2. Poll generation result (BackgroundTasks completes before returning in TestClient)
        polled = client.get(f"/api/generations/{gen_id}")
        assert polled.status_code == 200
        gen = polled.json()["data"]
        assert gen["status"] == "succeeded"
        assert gen["result"]["assetId"] == "asset-demo-drum"
        assert gen["result"]["audioUrl"] == "/api/storage/files/asset-demo-drum/content"
        assert len(gen["result"]["waveformPeaks"]) == 36

        # 3. Update generation metadata
        patched = client.patch(
            f"/api/generations/{gen_id}",
            json={"clipName": "Warm tape drums v2"},
        )
        assert patched.status_code == 200
        assert patched.json()["data"]["clipName"] == "Warm tape drums v2"

        # 4. Stream audio asset with HTTP Range request (206 Partial Content)
        full_audio = client.get(gen["result"]["audioUrl"])
        assert full_audio.status_code == 200
        assert full_audio.headers["accept-ranges"] == "bytes"
        assert len(full_audio.content) == 352844

        partial_audio = client.get(
            gen["result"]["audioUrl"], headers={"Range": "bytes=0-1023"}
        )
        assert partial_audio.status_code == 206
        assert partial_audio.headers["content-range"] == "bytes 0-1023/352844"
        assert len(partial_audio.content) == 1024

        # Canceling an already-succeeded generation preserves result payload (P2-9)
        cancel_done = client.post(f"/api/generations/{gen_id}/cancel")
        assert cancel_done.status_code == 200
        assert cancel_done.json()["data"]["status"] == "succeeded"
        assert cancel_done.json()["data"]["result"]["assetId"] == gen["result"]["assetId"]

        # 5. Failure fixture ([fail]) marks generation as failed cleanly
        failed_start = client.post(
            "/api/projects/midnight-in-kyoto/generations",
            json={"mode": "prompt", "prompt": "Trigger [fail] test"},
        )
        assert failed_start.status_code == 202
        failed_id = failed_start.json()["data"]["generationId"]
        failed_poll = client.get(f"/api/generations/{failed_id}")
        assert failed_poll.status_code == 200
        assert failed_poll.json()["data"]["status"] == "failed"
        assert failed_poll.json()["data"]["error"]["code"] == "PROVIDER_ERROR"

        # 6. Unsupported mode ('hum' normalized to 'humming') returns 422
        unsupported = client.post(
            "/api/projects/midnight-in-kyoto/generations",
            json={"mode": "hum", "prompt": "Hummed melody"},
        )
        assert unsupported.status_code == 422
        assert unsupported.json()["errorCode"] == "UNSUPPORTED_MODE"

        # 7. Existing Read APIs serve SQLite-backed data
        projects_res = client.get("/api/projects")
        assert projects_res.status_code == 200
        assert projects_res.json()["data"][0]["id"] == "midnight-in-kyoto"
        assert projects_res.json()["data"][0]["tracks"] == 3

        logs_res = client.get("/api/projects/midnight-in-kyoto/logs")
        assert logs_res.status_code == 200
        assert len(logs_res.json()["data"]) >= 5  # 4 seeded + 1 generated

        storage_res = client.get("/api/storage")
        assert storage_res.status_code == 200
        assert len(storage_res.json()["data"]) == 4


def test_ace_step_provider_sends_bearer_auth_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import httpx
    from app.providers.ace_step import AceStepProvider
    from app.providers.base import ServiceRecord

    captured_headers: list[dict[str, str]] = []

    class FakeAsyncClient:
        def __init__(self, *args, headers=None, **kwargs):
            captured_headers.append(dict(headers or {}))

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, **kwargs):
            return httpx.Response(200, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.providers.ace_step.httpx.AsyncClient", FakeAsyncClient)

    provider = AceStepProvider()
    svc_with_key = ServiceRecord(
        id="custom-1",
        name="Custom Cloud",
        provider="custom",
        deployment="cloud",
        base_url="https://api.example.com",
        model="v1",
        enabled=True,
        is_default=False,
        connection_status="unknown",
        last_checked_at=None,
        api_key="sk-test-secret-1234",
    )
    svc_without_key = ServiceRecord(
        id="local-1",
        name="Local ACE",
        provider="ace-step",
        deployment="local",
        base_url="http://127.0.0.1:8001",
        model="v1",
        enabled=True,
        is_default=False,
        connection_status="unknown",
        last_checked_at=None,
        api_key=None,
    )

    res1 = asyncio.run(provider.check_health(svc_with_key))
    res2 = asyncio.run(provider.check_health(svc_without_key))
    assert res1.online is True
    assert res2.online is True
    assert captured_headers[0] == {"Authorization": "Bearer sk-test-secret-1234"}
    assert captured_headers[1] == {}

