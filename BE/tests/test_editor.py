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


def test_tracks_crud_and_errors(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. List seeded tracks sorted by sort_order ASC, id ASC
        res = client.get("/api/projects/midnight-in-kyoto/tracks")
        assert res.status_code == 200
        tracks = res.json()["data"]
        assert [t["id"] for t in tracks] == ["melody", "drums", "bass"]
        assert tracks[0] == {
            "id": "melody",
            "name": "Melody",
            "kind": "instrument",
            "color": "blue",
            "volume": 82.0,
            "muted": False,
            "solo": False,
            "sortOrder": 0,
        }

        # Non-existent project -> 404 PROJECT_NOT_FOUND
        missing_proj = client.get("/api/projects/no-such-project/tracks")
        assert missing_proj.status_code == 404
        assert missing_proj.json()["errorCode"] == "PROJECT_NOT_FOUND"

        # 2. Create track with defaults
        created = client.post(
            "/api/projects/midnight-in-kyoto/tracks",
            json={"name": "Vocals"},
        )
        assert created.status_code == 201
        track = created.json()["data"]
        track_id = track["id"]
        assert track["name"] == "Vocals"
        assert track["kind"] == "audio"
        assert track["color"] == "blue"
        assert track["volume"] == 80.0
        assert track["muted"] is False
        assert track["solo"] is False
        assert track["sortOrder"] == 3

        # Validation error on blank name / invalid kind
        bad_name = client.post(
            "/api/projects/midnight-in-kyoto/tracks",
            json={"name": "   "},
        )
        assert bad_name.status_code == 422
        assert bad_name.json()["errorCode"] == "VALIDATION_ERROR"

        bad_kind = client.post(
            "/api/projects/midnight-in-kyoto/tracks",
            json={"name": "Synth", "kind": "midi"},
        )
        assert bad_kind.status_code == 422
        assert bad_kind.json()["errorCode"] == "VALIDATION_ERROR"

        # 3. Partial update track
        patched = client.patch(
            f"/api/projects/midnight-in-kyoto/tracks/{track_id}",
            json={
                "name": "Lead Vocals",
                "kind": "instrument",
                "color": "pink",
                "volume": 65,
                "muted": True,
                "solo": True,
                "sortOrder": 0,
            },
        )
        assert patched.status_code == 200
        updated = patched.json()["data"]
        assert updated == {
            "id": track_id,
            "name": "Lead Vocals",
            "kind": "instrument",
            "color": "pink",
            "volume": 65.0,
            "muted": True,
            "solo": True,
            "sortOrder": 0,
        }

        # Verify ordering after sortOrder change (both track_id and melody have sortOrder=0, ordered by id ASC)
        relisted = client.get("/api/projects/midnight-in-kyoto/tracks").json()["data"]
        assert len(relisted) == 4
        assert relisted[0]["sortOrder"] == 0
        assert relisted[1]["sortOrder"] == 0

        # Non-existent track -> 404 TRACK_NOT_FOUND
        missing_track = client.patch(
            "/api/projects/midnight-in-kyoto/tracks/does-not-exist",
            json={"volume": 50},
        )
        assert missing_track.status_code == 404
        assert missing_track.json()["errorCode"] == "TRACK_NOT_FOUND"

        # 4. Delete track
        deleted = client.delete(f"/api/projects/midnight-in-kyoto/tracks/{track_id}")
        assert deleted.status_code == 200
        assert deleted.json()["data"] == {"id": track_id, "deleted": True}

        after_delete = client.delete(f"/api/projects/midnight-in-kyoto/tracks/{track_id}")
        assert after_delete.status_code == 404
        assert after_delete.json()["errorCode"] == "TRACK_NOT_FOUND"


def test_clips_crud_duplicate_and_asset_resolution(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. List seeded clips
        res = client.get("/api/projects/midnight-in-kyoto/clips")
        assert res.status_code == 200
        clips = res.json()["data"]
        assert len(clips) == 6
        first = next(c for c in clips if c["id"] == "c1")
        assert first == {
            "id": "c1",
            "projectId": "midnight-in-kyoto",
            "trackId": "melody",
            "assetId": "asset-demo-piano",
            "name": "Intro melody",
            "startMs": 0,
            "durationMs": 8000,
            "trimStartMs": 0,
            "trimEndMs": 8000,
            "volume": 100.0,
            "fadeInMs": 0,
            "fadeOutMs": 0,
            "color": "blue",
            "audioUrl": "/api/storage/files/asset-demo-piano/content",
        }

        # Non-existent project -> 404 PROJECT_NOT_FOUND
        missing_proj = client.get("/api/projects/unknown-proj/clips")
        assert missing_proj.status_code == 404
        assert missing_proj.json()["errorCode"] == "PROJECT_NOT_FOUND"

        # 2. Create clip with explicit assetId
        created = client.post(
            "/api/projects/midnight-in-kyoto/clips",
            json={
                "trackId": "melody",
                "assetId": "asset-demo-piano",
                "name": "Bridge Motif",
                "startMs": 16000,
                "durationMs": 6000,
                "volume": 75,
                "fadeInMs": 200,
                "fadeOutMs": 300,
                "color": "purple",
            },
        )
        assert created.status_code == 201
        clip = created.json()["data"]
        clip_id = clip["id"]
        assert clip["projectId"] == "midnight-in-kyoto"
        assert clip["trackId"] == "melody"
        assert clip["assetId"] == "asset-demo-piano"
        assert clip["name"] == "Bridge Motif"
        assert clip["startMs"] == 16000
        assert clip["durationMs"] == 6000
        assert clip["trimStartMs"] == 0
        assert clip["trimEndMs"] == 6000
        assert clip["volume"] == 75.0
        assert clip["fadeInMs"] == 200
        assert clip["fadeOutMs"] == 300
        assert clip["color"] == "purple"
        assert clip["audioUrl"] == "/api/storage/files/asset-demo-piano/content"

        # Create clip using fileId (storage_items.id compatibility)
        from_file = client.post(
            "/api/projects/midnight-in-kyoto/clips",
            json={"trackId": "drums", "fileId": "file-drum-loop", "startMs": 12000},
        )
        assert from_file.status_code == 201
        from_file_clip = from_file.json()["data"]
        assert from_file_clip["assetId"] == "asset-demo-drum"
        assert from_file_clip["durationMs"] == 8000
        assert from_file_clip["volume"] == 80.0

        # Create clip without assetId/fileId -> falls back to existing project/demo asset
        fallback = client.post(
            "/api/projects/midnight-in-kyoto/clips",
            json={"trackId": "bass"},
        )
        assert fallback.status_code == 201
        assert fallback.json()["data"]["assetId"].startswith("asset-demo-")

        # Non-existent assetId -> 404 ASSET_NOT_FOUND
        bad_asset = client.post(
            "/api/projects/midnight-in-kyoto/clips",
            json={"trackId": "melody", "assetId": "asset-does-not-exist"},
        )
        assert bad_asset.status_code == 404
        assert bad_asset.json()["errorCode"] == "ASSET_NOT_FOUND"

        # Non-existent trackId -> 404 TRACK_NOT_FOUND
        bad_track = client.post(
            "/api/projects/midnight-in-kyoto/clips",
            json={"trackId": "nonexistent-track", "assetId": "asset-demo-piano"},
        )
        assert bad_track.status_code == 404
        assert bad_track.json()["errorCode"] == "TRACK_NOT_FOUND"

        # 3. Patch clip (including moving to another track)
        patched = client.patch(
            f"/api/projects/midnight-in-kyoto/clips/{clip_id}",
            json={
                "trackId": "bass",
                "name": "Bridge Bass",
                "startMs": 18000,
                "durationMs": 4000,
                "volume": 90,
                "fadeInMs": 100,
                "fadeOutMs": 150,
                "color": "green",
            },
        )
        assert patched.status_code == 200
        updated = patched.json()["data"]
        assert updated["trackId"] == "bass"
        assert updated["name"] == "Bridge Bass"
        assert updated["startMs"] == 18000
        assert updated["durationMs"] == 4000
        assert updated["trimEndMs"] == 4000
        assert updated["volume"] == 90.0
        assert updated["fadeInMs"] == 100
        assert updated["fadeOutMs"] == 150
        assert updated["color"] == "green"

        # Patch clip to invalid track -> 404 TRACK_NOT_FOUND
        bad_move = client.patch(
            f"/api/projects/midnight-in-kyoto/clips/{clip_id}",
            json={"trackId": "no-track"},
        )
        assert bad_move.status_code == 404
        assert bad_move.json()["errorCode"] == "TRACK_NOT_FOUND"

        # 4. Duplicate clip with explicit startMs and default startMs
        dup_explicit = client.post(
            f"/api/projects/midnight-in-kyoto/clips/{clip_id}/duplicate",
            json={"startMs": 24000},
        )
        assert dup_explicit.status_code == 201
        dup1 = dup_explicit.json()["data"]
        assert dup1["id"] != clip_id
        assert dup1["trackId"] == "bass"
        assert dup1["assetId"] == "asset-demo-piano"
        assert dup1["name"] == "Bridge Bass"
        assert dup1["startMs"] == 24000
        assert dup1["durationMs"] == 4000

        dup_default = client.post(
            f"/api/projects/midnight-in-kyoto/clips/{clip_id}/duplicate",
        )
        assert dup_default.status_code == 201
        dup2 = dup_default.json()["data"]
        assert dup2["id"] != clip_id
        assert dup2["startMs"] == 22000  # 18000 + 4000

        # 5. Delete clip
        deleted = client.delete(f"/api/projects/midnight-in-kyoto/clips/{clip_id}")
        assert deleted.status_code == 200
        assert deleted.json()["data"] == {"id": clip_id, "deleted": True}

        missing_clip = client.delete(f"/api/projects/midnight-in-kyoto/clips/{clip_id}")
        assert missing_clip.status_code == 404
        assert missing_clip.json()["errorCode"] == "CLIP_NOT_FOUND"


def test_export_project_logs_and_errors(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Export with explicit settings
        res = client.post(
            "/api/projects/midnight-in-kyoto/exports",
            json={"format": "mp3", "sampleRate": 48000, "bitDepth": 24},
        )
        assert res.status_code == 202
        data = res.json()["data"]
        assert data["exportId"].startswith("export_")
        assert data["projectId"] == "midnight-in-kyoto"
        assert data["status"] == "completed"
        assert data["format"] == "mp3"
        assert data["sampleRate"] == 48000
        assert data["bitDepth"] == 24
        assert data["clipCount"] == 6

        # Export with defaults (empty body)
        default_res = client.post("/api/projects/midnight-in-kyoto/exports")
        assert default_res.status_code == 202
        default_data = default_res.json()["data"]
        assert default_data["format"] == "wav"
        assert default_data["sampleRate"] == 44100
        assert default_data["bitDepth"] == 16
        assert default_data["clipCount"] == 6

        # Verify export logs were recorded in project_logs
        logs_res = client.get("/api/projects/midnight-in-kyoto/logs")
        assert logs_res.status_code == 200
        export_logs = [entry for entry in logs_res.json()["data"] if entry["type"] == "export"]
        assert len(export_logs) == 2
        assert export_logs[0]["action"] == "Project exported"

        # Non-existent project -> 404 PROJECT_NOT_FOUND
        missing = client.post(
            "/api/projects/no-such-project/exports",
            json={"format": "wav"},
        )
        assert missing.status_code == 404
        assert missing.json()["errorCode"] == "PROJECT_NOT_FOUND"
