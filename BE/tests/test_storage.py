from __future__ import annotations

import hashlib
import io
import wave
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db.bootstrap import build_template_db
from app.db.client import get_connection
from app.main import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings]:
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
    return TestClient(create_app(cfg)), cfg


def _make_wav_bytes(
    *,
    duration_ms: int = 500,
    sample_rate: int = 22050,
    channels: int = 1,
) -> bytes:
    num_frames = int(sample_rate * duration_ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames * channels)
    return buf.getvalue()


def test_create_folder_and_validation(tmp_path: Path) -> None:
    client, _cfg = _make_client(tmp_path)
    with client:
        # Root folder
        res = client.post("/api/storage/folders", json={"name": "Synth Packs", "color": "purple"})
        assert res.status_code == 201
        root = res.json()["data"]
        assert root["name"] == "Synth Packs"
        assert root["type"] == "folder"
        assert root["parentId"] is None
        assert root["color"] == "purple"
        assert root["nameLocked"] is False

        # Subfolder
        sub_res = client.post(
            "/api/storage/folders",
            json={"name": "Pads", "parentId": root["id"]},
        )
        assert sub_res.status_code == 201
        sub = sub_res.json()["data"]
        assert sub["parentId"] == root["id"]
        assert sub["color"] == "blue"

        # Invalid parentId -> 404
        missing_parent = client.post(
            "/api/storage/folders",
            json={"name": "Orphan", "parentId": "folder-does-not-exist"},
        )
        assert missing_parent.status_code == 404
        assert missing_parent.json()["errorCode"] == "PARENT_NOT_FOUND"

        # Invalid projectId -> 404
        missing_project = client.post(
            "/api/storage/folders",
            json={"name": "Bad Project", "projectId": "no-such-project"},
        )
        assert missing_project.status_code == 404
        assert missing_project.json()["errorCode"] == "PROJECT_NOT_FOUND"

        # Blank name -> 422
        blank = client.post("/api/storage/folders", json={"name": "   "})
        assert blank.status_code == 422


def test_upload_file_wav_metadata_and_streaming(tmp_path: Path) -> None:
    client, cfg = _make_client(tmp_path)
    with client:
        folder_res = client.post("/api/storage/folders", json={"name": "Uploads"})
        assert folder_res.status_code == 201
        folder_id = folder_res.json()["data"]["id"]

        wav_bytes = _make_wav_bytes(duration_ms=500, sample_rate=22050, channels=2)
        expected_sha = hashlib.sha256(wav_bytes).hexdigest()

        upload_res = client.post(
            "/api/storage/files",
            files={"file": ("warm-pad.wav", wav_bytes, "audio/wav")},
            data={"parentId": folder_id, "color": "mint"},
        )
        assert upload_res.status_code == 201
        item = upload_res.json()["data"]
        assert item["name"] == "warm-pad.wav"
        assert item["type"] == "file"
        assert item["parentId"] == folder_id
        assert item["color"] == "mint"
        assert item["format"] == "WAV"
        assert item["size"] == len(wav_bytes)
        assert item["audioUrl"].startswith("/api/storage/files/asset-")

        # Verify audio_assets metadata & file on disk
        conn = get_connection(cfg.db_path)
        try:
            row = conn.execute(
                """
                SELECT a.*
                FROM storage_items s
                JOIN audio_assets a ON a.id = s.asset_id
                WHERE s.id = ?
                """,
                (item["id"],),
            ).fetchone()
        finally:
            conn.close()

        assert row is not None
        assert row["sha256"] == expected_sha
        assert row["size_bytes"] == len(wav_bytes)
        assert row["duration_ms"] == 500
        assert row["sample_rate_hz"] == 22050
        assert row["channels"] == 2
        assert row["source_kind"] == "upload"
        assert row["relative_path"].startswith("uploads/")
        saved_file = cfg.audio_dir / row["relative_path"]
        assert saved_file.is_file()
        assert saved_file.read_bytes() == wav_bytes

        # Stream uploaded audio via audioUrl
        stream_res = client.get(item["audioUrl"])
        assert stream_res.status_code == 200
        assert stream_res.content == wav_bytes

        # Path traversal filename is safely sanitized
        mp3_bytes = b"ID3fake-mp3-payload"
        traversal_res = client.post(
            "/api/storage/files",
            files={"file": ("..\\..\\evil.mp3", mp3_bytes, "audio/mpeg")},
        )
        assert traversal_res.status_code == 201
        assert traversal_res.json()["data"]["name"] == "evil.mp3"
        assert traversal_res.json()["data"]["format"] == "MP3"

        # Uploading into a file parent -> 400 INVALID_PARENT
        bad_parent = client.post(
            "/api/storage/files",
            files={"file": ("note.wav", wav_bytes, "audio/wav")},
            data={"parentId": item["id"]},
        )
        assert bad_parent.status_code == 400
        assert bad_parent.json()["errorCode"] == "INVALID_PARENT"


def test_patch_storage_item_rename_move_and_name_lock(tmp_path: Path) -> None:
    client, cfg = _make_client(tmp_path)
    with client:
        f1 = client.post("/api/storage/folders", json={"name": "Folder A"}).json()["data"]
        f2 = client.post("/api/storage/folders", json={"name": "Folder B"}).json()["data"]
        sub = client.post(
            "/api/storage/folders", json={"name": "Sub A", "parentId": f1["id"]}
        ).json()["data"]

        # Rename, move, and change color
        patched = client.patch(
            f"/api/storage/items/{sub['id']}",
            json={"name": "Sub B", "parentId": f2["id"], "color": "amber"},
        )
        assert patched.status_code == 200
        updated = patched.json()["data"]
        assert updated["name"] == "Sub B"
        assert updated["parentId"] == f2["id"]
        assert updated["color"] == "amber"

        # Move back to root
        to_root = client.patch(
            f"/api/storage/items/{sub['id']}",
            json={"parentId": None},
        )
        assert to_root.status_code == 200
        assert to_root.json()["data"]["parentId"] is None

        # Cycle prevention: move folder into itself or its own descendant
        self_move = client.patch(
            f"/api/storage/items/{f1['id']}",
            json={"parentId": f1["id"]},
        )
        assert self_move.status_code == 400
        assert self_move.json()["errorCode"] == "INVALID_PARENT"

        child = client.post(
            "/api/storage/folders", json={"name": "Child", "parentId": f1["id"]}
        ).json()["data"]
        cycle_move = client.patch(
            f"/api/storage/items/{f1['id']}",
            json={"parentId": child["id"]},
        )
        assert cycle_move.status_code == 400
        assert cycle_move.json()["errorCode"] == "INVALID_PARENT"

        # Lock name in DB and verify rename protection
        conn = get_connection(cfg.db_path)
        try:
            conn.execute("UPDATE storage_items SET name_locked = 1 WHERE id = ?", (f1["id"],))
        finally:
            conn.close()

        locked_rename = client.patch(
            f"/api/storage/items/{f1['id']}",
            json={"name": "Cannot Rename"},
        )
        assert locked_rename.status_code == 403
        assert locked_rename.json()["errorCode"] == "ITEM_NAME_LOCKED"

        # Color update on name_locked item still succeeds
        locked_color = client.patch(
            f"/api/storage/items/{f1['id']}",
            json={"color": "rose"},
        )
        assert locked_color.status_code == 200
        assert locked_color.json()["data"]["color"] == "rose"
        assert locked_color.json()["data"]["name"] == "Folder A"

        # Nonexistent item -> 404 ITEM_NOT_FOUND
        missing = client.patch("/api/storage/items/missing-id", json={"name": "X"})
        assert missing.status_code == 404
        assert missing.json()["errorCode"] == "ITEM_NOT_FOUND"


def test_delete_storage_item_recursive(tmp_path: Path) -> None:
    client, _cfg = _make_client(tmp_path)
    with client:
        root = client.post("/api/storage/folders", json={"name": "Root"}).json()["data"]
        sub = client.post(
            "/api/storage/folders", json={"name": "Sub", "parentId": root["id"]}
        ).json()["data"]
        wav_bytes = _make_wav_bytes(duration_ms=200)
        file_item = client.post(
            "/api/storage/files",
            files={"file": ("kick.wav", wav_bytes, "audio/wav")},
            data={"parentId": sub["id"]},
        ).json()["data"]

        del_res = client.delete(f"/api/storage/items/{root['id']}")
        assert del_res.status_code == 200
        assert del_res.json()["data"] == {
            "id": root["id"],
            "deleted": True,
            "deletedItemCount": 3,
        }

        remaining_ids = {item["id"] for item in client.get("/api/storage").json()["data"]}
        assert root["id"] not in remaining_ids
        assert sub["id"] not in remaining_ids
        assert file_item["id"] not in remaining_ids

        # Deleting again -> 404 ITEM_NOT_FOUND
        del_again = client.delete(f"/api/storage/items/{root['id']}")
        assert del_again.status_code == 404
        assert del_again.json()["errorCode"] == "ITEM_NOT_FOUND"


def test_download_file_and_folder_zip(tmp_path: Path) -> None:
    client, _cfg = _make_client(tmp_path)
    with client:
        root = client.post("/api/storage/folders", json={"name": "夜のサンプル"}).json()["data"]
        sub = client.post(
            "/api/storage/folders", json={"name": "Drums", "parentId": root["id"]}
        ).json()["data"]
        empty_sub = client.post(
            "/api/storage/folders", json={"name": "Empty", "parentId": root["id"]}
        ).json()["data"]
        assert empty_sub["id"]

        wav_a = _make_wav_bytes(duration_ms=100)
        wav_b = _make_wav_bytes(duration_ms=250)
        file_a = client.post(
            "/api/storage/files",
            files={"file": ("lead.wav", wav_a, "audio/wav")},
            data={"parentId": root["id"]},
        ).json()["data"]
        client.post(
            "/api/storage/files",
            files={"file": ("snare.wav", wav_b, "audio/wav")},
            data={"parentId": sub["id"]},
        )

        # Single file download
        file_dl = client.get(f"/api/storage/items/{file_a['id']}/download")
        assert file_dl.status_code == 200
        assert "attachment" in file_dl.headers.get("content-disposition", "").lower()
        assert file_dl.content == wav_a

        # Folder ZIP download
        zip_dl = client.get(f"/api/storage/items/{root['id']}/download")
        assert zip_dl.status_code == 200
        assert zip_dl.headers.get("content-type", "").startswith("application/zip")
        assert "attachment" in zip_dl.headers.get("content-disposition", "").lower()

        with zipfile.ZipFile(io.BytesIO(zip_dl.content), "r") as zf:
            names = set(zf.namelist())
            assert "lead.wav" in names
            assert "Drums/snare.wav" in names
            assert "Empty/" in names
            assert zf.read("lead.wav") == wav_a
            assert zf.read("Drums/snare.wav") == wav_b

        # Nonexistent item -> 404 ITEM_NOT_FOUND
        missing = client.get("/api/storage/items/does-not-exist/download")
        assert missing.status_code == 404
        assert missing.json()["errorCode"] == "ITEM_NOT_FOUND"
