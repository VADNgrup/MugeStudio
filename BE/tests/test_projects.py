from __future__ import annotations

from pathlib import Path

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


def test_create_project_defaults_slug_storage_and_log(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        res = client.post("/api/projects", json={"name": "Lo-Fi Sunrise"})
        assert res.status_code == 201
        project = res.json()["data"]
        assert project["id"] == "lo-fi-sunrise"
        assert project["name"] == "Lo-Fi Sunrise"
        assert project["bpm"] == 96.0
        assert project["musicalKey"] == "C major"
        assert project["status"] == "Draft"
        assert project["owner"] == "Local user"
        assert project["color"] == "project-lilac"
        assert project["icon"] == "✳"
        assert project["tracks"] == 1
        assert project["createdAt"]
        assert project["updatedAt"]

        # Default initial track is created so Editor Import / Generation never 404
        tracks_res = client.get("/api/projects/lo-fi-sunrise/tracks")
        assert tracks_res.status_code == 200
        tracks_data = tracks_res.json()["data"]
        assert len(tracks_data) == 1
        assert tracks_data[0]["name"] == "Track 1"
        assert tracks_data[0]["kind"] == "audio"

        # Fetch created project
        fetched = client.get("/api/projects/lo-fi-sunrise")
        assert fetched.status_code == 200
        assert fetched.json()["data"]["name"] == "Lo-Fi Sunrise"

        # Initial root folder is created in storage_items
        storage_res = client.get("/api/storage")
        assert storage_res.status_code == 200
        folders = [
            item
            for item in storage_res.json()["data"]
            if item["projectId"] == "lo-fi-sunrise" and item["type"] == "folder"
        ]
        assert len(folders) == 1
        assert folders[0]["name"] == "Lo-Fi Sunrise"
        assert folders[0]["parentId"] is None

        # Creation log is recorded
        logs_res = client.get("/api/projects/lo-fi-sunrise/logs")
        assert logs_res.status_code == 200
        logs = logs_res.json()["data"]
        assert len(logs) == 1
        assert logs[0]["type"] == "create"
        assert logs[0]["action"] == "Project created"
        assert logs[0]["user"] == "Local user"

        # Duplicate name receives unique numeric suffix
        dup_res = client.post("/api/projects", json={"name": "Lo-Fi Sunrise"})
        assert dup_res.status_code == 201
        assert dup_res.json()["data"]["id"] == "lo-fi-sunrise-2"

        # Non-ASCII name falls back to a valid slug
        jp_res = client.post(
            "/api/projects",
            json={
                "name": "夜の散歩",
                "description": "Late night walk sketch",
                "detail": "Custom detail",
                "mood": "Ambient",
                "color": "project-mint",
                "icon": "♪",
                "owner": "Yuu",
                "bpm": 112,
                "musicalKey": "D minor",
                "status": "In progress",
            },
        )
        assert jp_res.status_code == 201
        jp_proj = jp_res.json()["data"]
        assert jp_proj["id"] == "project"
        assert jp_proj["name"] == "夜の散歩"
        assert jp_proj["description"] == "Late night walk sketch"
        assert jp_proj["detail"] == "Custom detail"
        assert jp_proj["mood"] == "Ambient"
        assert jp_proj["color"] == "project-mint"
        assert jp_proj["icon"] == "♪"
        assert jp_proj["owner"] == "Yuu"
        assert jp_proj["bpm"] == 112.0
        assert jp_proj["musicalKey"] == "D minor"
        assert jp_proj["status"] == "In progress"


def test_create_project_validation_errors(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        blank = client.post("/api/projects", json={"name": "   "})
        assert blank.status_code == 422
        assert blank.json()["errorCode"] == "VALIDATION_ERROR"

        too_long = client.post("/api/projects", json={"name": "a" * 121})
        assert too_long.status_code == 422
        assert too_long.json()["errorCode"] == "VALIDATION_ERROR"

        bad_bpm = client.post("/api/projects", json={"name": "Bad BPM", "bpm": 0})
        assert bad_bpm.status_code == 422
        assert bad_bpm.json()["errorCode"] == "VALIDATION_ERROR"

        bad_status = client.post("/api/projects", json={"name": "Bad Status", "status": "Archived"})
        assert bad_status.status_code == 422
        assert bad_status.json()["errorCode"] == "VALIDATION_ERROR"


def test_patch_project_partial_update_log_and_404(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        created = client.post(
            "/api/projects",
            json={
                "name": "Initial Sketch",
                "description": "Original description",
                "mood": "Chill",
                "bpm": 90,
                "musicalKey": "A minor",
            },
        )
        assert created.status_code == 201
        proj = created.json()["data"]
        project_id = proj["id"]
        original_updated_at = proj["updatedAt"]

        patched = client.patch(
            f"/api/projects/{project_id}",
            json={
                "name": "Refined Sketch",
                "bpm": 124,
                "status": "Complete",
            },
        )
        assert patched.status_code == 200
        updated = patched.json()["data"]
        assert updated["id"] == project_id
        assert updated["name"] == "Refined Sketch"
        assert updated["description"] == "Original description"
        assert updated["mood"] == "Chill"
        assert updated["bpm"] == 124.0
        assert updated["musicalKey"] == "A minor"
        assert updated["status"] == "Complete"
        assert updated["updatedAt"] >= original_updated_at

        # Edit log is recorded alongside creation log
        logs_res = client.get(f"/api/projects/{project_id}/logs")
        assert logs_res.status_code == 200
        logs = logs_res.json()["data"]
        log_types = {entry["type"] for entry in logs}
        assert {"create", "edit"} <= log_types
        edit_logs = [entry for entry in logs if entry["type"] == "edit"]
        assert len(edit_logs) == 1
        assert edit_logs[0]["action"] == "Project updated"

        # Non-existent project returns 404 PROJECT_NOT_FOUND
        missing = client.patch("/api/projects/no-such-project", json={"name": "Ghost"})
        assert missing.status_code == 404
        assert missing.json()["errorCode"] == "PROJECT_NOT_FOUND"


def test_delete_project_and_404(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Create and delete a new project
        created = client.post("/api/projects", json={"name": "Temp Beat"})
        assert created.status_code == 201
        project_id = created.json()["data"]["id"]

        deleted = client.delete(f"/api/projects/{project_id}")
        assert deleted.status_code == 200
        assert deleted.json()["data"] == {"id": project_id, "deleted": True}

        after_get = client.get(f"/api/projects/{project_id}")
        assert after_get.status_code == 404
        assert after_get.json()["errorCode"] == "PROJECT_NOT_FOUND"

        # Deleting a seeded project with tracks/clips/generations/logs succeeds via cascade
        seeded_del = client.delete("/api/projects/midnight-in-kyoto")
        assert seeded_del.status_code == 200
        assert seeded_del.json()["data"] == {"id": "midnight-in-kyoto", "deleted": True}

        # Deleting a non-existent project returns 404 PROJECT_NOT_FOUND
        missing = client.delete("/api/projects/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["errorCode"] == "PROJECT_NOT_FOUND"
