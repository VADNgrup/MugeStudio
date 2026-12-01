from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db.bootstrap import build_template_db, ensure_runtime_storage, reset_runtime_db
from app.db.client import allocate_next_generation_version, get_connection, immediate_transaction
from app.main import create_app


def _make_test_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    return Settings(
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


def test_build_template_db_creates_seeded_single_file_db(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    built = build_template_db(
        template_path=cfg.template_db_path,
        demo_audio_source_dir=cfg.demo_audio_source_dir,
    )

    assert built.exists()
    assert not Path(f"{built}-wal").exists()
    assert not Path(f"{built}-shm").exists()

    conn = get_connection(built, enable_wal=False)
    try:
        projects = conn.execute("SELECT id, name, bpm FROM projects").fetchall()
        assert len(projects) == 1
        assert projects[0]["id"] == "midnight-in-kyoto"

        services = conn.execute(
            "SELECT id, provider, is_default FROM ai_services ORDER BY id"
        ).fetchall()
        assert [row["id"] for row in services] == [
            "ace-step-local",
            "dummy-audio",
            "gemini-lyria-cloud",
        ]

        asset = conn.execute(
            "SELECT size_bytes, duration_ms, sample_rate_hz, channels, waveform_peaks_json "
            "FROM audio_assets WHERE id = 'asset-demo-piano'"
        ).fetchone()
        assert asset is not None
        assert asset["size_bytes"] == 352844
        assert asset["duration_ms"] == 8000
        assert asset["sample_rate_hz"] == 22050
        assert asset["channels"] == 1
        assert len(json.loads(asset["waveform_peaks_json"])) == 36

        storage_count = conn.execute("SELECT COUNT(*) AS c FROM storage_items").fetchone()["c"]
        assert storage_count == 4
    finally:
        conn.close()


def test_sqlite_constraints_and_version_allocation(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    build_template_db(
        template_path=cfg.template_db_path,
        demo_audio_source_dir=cfg.demo_audio_source_dir,
    )
    ensure_runtime_storage(cfg)

    conn = get_connection(cfg.db_path)
    try:
        # 1. Partial unique index blocks a second default AI service
        with pytest.raises(sqlite3.IntegrityError):
            with immediate_transaction(conn):
                conn.execute(
                    """
                    INSERT INTO ai_services (id, name, provider, deployment, enabled, is_default)
                    VALUES ('second-default', 'Duplicate Default', 'custom', 'local', 1, 1)
                    """
                )

        # 2. Foreign key constraint blocks invalid project_id
        with pytest.raises(sqlite3.IntegrityError):
            with immediate_transaction(conn):
                conn.execute(
                    """
                    INSERT INTO project_logs (id, project_id, action, type)
                    VALUES ('log-bad', 'non-existent-project', 'Test', 'edit')
                    """
                )

        # 3. Version allocation inside immediate_transaction returns 4 after 3 demo generations
        with immediate_transaction(conn):
            next_v = allocate_next_generation_version(conn, "midnight-in-kyoto")
            assert next_v == 4
    finally:
        conn.close()


def test_lifespan_bootstraps_runtime_db_and_preserves_changes(tmp_path: Path) -> None:
    cfg = _make_test_settings(tmp_path)
    build_template_db(
        template_path=cfg.template_db_path,
        demo_audio_source_dir=cfg.demo_audio_source_dir,
    )

    assert not cfg.db_path.exists()
    with TestClient(create_app(cfg)) as client:
        res = client.get("/api/health")
        assert res.status_code == 200

    assert cfg.db_path.exists()
    assert (cfg.audio_dir / "demo" / "kyoto-piano-sketch.wav").exists()

    # Mutate runtime DB and verify next startup preserves it (does not overwrite from template)
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            conn.execute(
                "INSERT INTO projects (id, name) VALUES ('user-project', 'User Track')"
            )
    finally:
        conn.close()

    ensure_runtime_storage(cfg)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute("SELECT name FROM projects WHERE id = 'user-project'").fetchone()
        assert row is not None and row["name"] == "User Track"
    finally:
        conn.close()

    # reset_runtime_db cleanly restores from template.db
    reset_runtime_db(cfg)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute("SELECT name FROM projects WHERE id = 'user-project'").fetchone()
        assert row is None
    finally:
        conn.close()
