from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import sqlite3
import uuid
import wave
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.config import Settings, resolve_safe_audio_path
from app.db.client import get_connection, immediate_transaction
from app.http_utils import ApiError, json_data

router = APIRouter(prefix="/api/storage", tags=["storage"])

_SAFE_EXT_RE = re.compile(r"[^a-z0-9]+")

_EXT_MEDIA_TYPES: dict[str, str] = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "flac": "audio/flac",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "webm": "audio/webm",
    "mid": "audio/midi",
    "midi": "audio/midi",
}


class CreateFolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parentId: str | None = None
    color: str = Field(default="blue", max_length=64)
    projectId: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class UpdateStorageItemRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    parentId: str | None = None
    color: str | None = Field(default=None, max_length=64)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _normalize_optional_id(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _serialize_storage_item(row: sqlite3.Row) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": row["id"],
        "name": row["name"],
        "type": row["item_type"],
        "parentId": row["parent_id"],
        "updatedAt": row["updated_at"],
        "color": row["color"],
        "projectId": row["project_id"],
        "nameLocked": bool(row["name_locked"]),
    }
    if row["item_type"] == "file" and row["asset_id"]:
        item["format"] = str(row["file_extension"] or "").upper()
        item["size"] = row["size_bytes"]
        item["audioUrl"] = f"/api/storage/files/{row['asset_id']}/content"
    return item


def _fetch_storage_item(conn: sqlite3.Connection, item_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            s.id, s.project_id, s.parent_id, s.asset_id, s.name,
            s.item_type, s.color, s.name_locked, s.updated_at,
            a.file_name, a.relative_path, a.media_type, a.file_extension, a.size_bytes
        FROM storage_items s
        LEFT JOIN audio_assets a ON a.id = s.asset_id
        WHERE s.id = ?
        """,
        (item_id,),
    ).fetchone()


def _validate_parent_folder(conn: sqlite3.Connection, parent_id: str) -> sqlite3.Row:
    parent = conn.execute(
        "SELECT id, item_type, project_id FROM storage_items WHERE id = ?",
        (parent_id,),
    ).fetchone()
    if parent is None:
        raise ApiError(404, "PARENT_NOT_FOUND", f"Parent folder not found: {parent_id}")
    if parent["item_type"] != "folder":
        raise ApiError(400, "INVALID_PARENT", f"Parent item is not a folder: {parent_id}")
    return parent


def _validate_project_exists(conn: sqlite3.Connection, project_id: str) -> None:
    project = conn.execute(
        "SELECT id FROM projects WHERE id = ?",
        (project_id,),
    ).fetchone()
    if project is None:
        raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")


def _is_descendant(conn: sqlite3.Connection, ancestor_id: str, candidate_id: str) -> bool:
    row = conn.execute(
        """
        WITH RECURSIVE subtree(id) AS (
            SELECT id FROM storage_items WHERE parent_id = ?
            UNION ALL
            SELECT s.id FROM storage_items s
            INNER JOIN subtree st ON s.parent_id = st.id
        )
        SELECT 1 FROM subtree WHERE id = ? LIMIT 1
        """,
        (ancestor_id, candidate_id),
    ).fetchone()
    return row is not None


def _extract_wav_metadata(content: bytes) -> tuple[int | None, int | None, int | None]:
    try:
        with wave.open(io.BytesIO(content), "rb") as wf:
            frames = wf.getnframes()
            sample_rate_hz = wf.getframerate()
            channels = wf.getnchannels()
            if sample_rate_hz <= 0 or channels <= 0:
                return None, None, None
            duration_ms = round((frames / sample_rate_hz) * 1000)
            return max(0, duration_ms), sample_rate_hz, channels
    except (wave.Error, EOFError, ValueError):
        return None, None, None


def _guess_media_type(file_name: str, file_ext: str, provided_content_type: str | None) -> str:
    if provided_content_type:
        cleaned = provided_content_type.split(";")[0].strip().lower()
        if cleaned and cleaned != "application/octet-stream":
            return cleaned
    if file_ext in _EXT_MEDIA_TYPES:
        return _EXT_MEDIA_TYPES[file_ext]
    guessed, _ = mimetypes.guess_type(file_name)
    return guessed or "application/octet-stream"


def _sanitize_zip_segment(segment: str) -> str:
    cleaned = segment.replace("\\", "_").replace("/", "_").strip()
    if not cleaned or cleaned in {".", ".."}:
        return "item"
    return cleaned


def _dedupe_arcname(arcname: str, used: set[str]) -> str:
    if arcname not in used:
        used.add(arcname)
        return arcname
    is_dir = arcname.endswith("/")
    base_path = arcname[:-1] if is_dir else arcname
    p = Path(base_path)
    parent = "" if str(p.parent) == "." else f"{p.parent.as_posix()}/"
    stem = p.stem if not is_dir else p.name
    suffix = p.suffix if not is_dir else ""
    counter = 2
    while True:
        candidate = f"{parent}{stem} ({counter}){suffix}{'/' if is_dir else ''}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1


def _build_attachment_disposition(filename: str) -> str:
    cleaned = filename.replace("\r", "").replace("\n", "").replace('"', "_")
    ascii_fallback = cleaned.encode("ascii", "ignore").decode("ascii").strip() or "download.zip"
    encoded = quote(cleaned, safe="")
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'


@router.get("")
async def list_storage_items(request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                s.id, s.project_id, s.parent_id, s.asset_id, s.name,
                s.item_type, s.color, s.name_locked, s.updated_at,
                a.file_extension, a.size_bytes
            FROM storage_items s
            LEFT JOIN audio_assets a ON a.id = s.asset_id
            ORDER BY CASE WHEN s.item_type = 'folder' THEN 0 ELSE 1 END, s.updated_at DESC
            """
        ).fetchall()

        return json_data([_serialize_storage_item(row) for row in rows])
    finally:
        conn.close()


@router.post("/folders")
async def create_folder(body: CreateFolderRequest, request: Request):
    cfg = _get_settings(request)
    now = _now_iso()
    parent_id = _normalize_optional_id(body.parentId)
    project_id = _normalize_optional_id(body.projectId)
    color = body.color.strip() or "blue"

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            parent_row = _validate_parent_folder(conn, parent_id) if parent_id is not None else None
            if project_id is not None:
                _validate_project_exists(conn, project_id)
            elif parent_row is not None:
                project_id = parent_row["project_id"]

            folder_id = f"folder-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO storage_items (
                    id, project_id, parent_id, asset_id, name, item_type,
                    color, name_locked, created_at, updated_at
                ) VALUES (?, ?, ?, NULL, ?, 'folder', ?, 0, ?, ?)
                """,
                (folder_id, project_id, parent_id, body.name, color, now, now),
            )
            row = _fetch_storage_item(conn, folder_id)
        assert row is not None
        return json_data(_serialize_storage_item(row), status_code=201)
    finally:
        conn.close()


@router.post("/files")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    parentId: str | None = Form(default=None),
    color: str = Form(default="blue"),
    projectId: str | None = Form(default=None),
):
    cfg = _get_settings(request)
    now = _now_iso()
    parent_id = _normalize_optional_id(parentId)
    project_id = _normalize_optional_id(projectId)
    clean_color = (color or "").strip() or "blue"

    raw_filename = (file.filename or "").replace("\\", "/")
    file_name = Path(raw_filename).name.strip() or "untitled.bin"
    raw_ext = Path(file_name).suffix.lstrip(".").lower()
    file_ext = _SAFE_EXT_RE.sub("", raw_ext) or "bin"

    content = await file.read()
    size_bytes = len(content)
    sha256 = hashlib.sha256(content).hexdigest()
    media_type = _guess_media_type(file_name, file_ext, file.content_type)

    duration_ms: int | None = None
    sample_rate_hz: int | None = None
    channels: int | None = None
    if file_ext == "wav" or media_type in {"audio/wav", "audio/x-wav", "audio/wave"}:
        duration_ms, sample_rate_hz, channels = _extract_wav_metadata(content)

    asset_id = f"asset-{uuid.uuid4().hex[:12]}"
    item_id = f"file-{uuid.uuid4().hex[:10]}"
    relative_path = f"uploads/{asset_id}.{file_ext}"
    try:
        target_path = resolve_safe_audio_path(relative_path, audio_root=cfg.audio_dir)
    except ValueError as exc:
        raise ApiError(400, "INVALID_ASSET_PATH", str(exc)) from exc

    written = False
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            parent_row = _validate_parent_folder(conn, parent_id) if parent_id is not None else None
            if project_id is not None:
                _validate_project_exists(conn, project_id)
            elif parent_row is not None:
                project_id = parent_row["project_id"]

            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_bytes(content)
            written = True

            asset_display_name = Path(file_name).stem or file_name
            conn.execute(
                """
                INSERT INTO audio_assets (
                    id, project_id, name, file_name, relative_path, media_type,
                    file_extension, size_bytes, sha256, duration_ms, sample_rate_hz,
                    channels, waveform_peaks_json, source_kind, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', 'upload', ?)
                """,
                (
                    asset_id,
                    project_id,
                    asset_display_name,
                    file_name,
                    relative_path,
                    media_type,
                    file_ext,
                    size_bytes,
                    sha256,
                    duration_ms,
                    sample_rate_hz,
                    channels,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO storage_items (
                    id, project_id, parent_id, asset_id, name, item_type,
                    color, name_locked, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'file', ?, 0, ?, ?)
                """,
                (item_id, project_id, parent_id, asset_id, file_name, clean_color, now, now),
            )
            row = _fetch_storage_item(conn, item_id)
        assert row is not None
        return json_data(_serialize_storage_item(row), status_code=201)
    except BaseException:
        if written and target_path.exists():
            target_path.unlink(missing_ok=True)
        raise
    finally:
        conn.close()


@router.patch("/items/{item_id}")
async def update_storage_item(
    item_id: str,
    body: UpdateStorageItemRequest,
    request: Request,
):
    cfg = _get_settings(request)
    now = _now_iso()
    fields = body.model_fields_set

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            existing = conn.execute(
                "SELECT * FROM storage_items WHERE id = ?",
                (item_id,),
            ).fetchone()
            if existing is None:
                raise ApiError(404, "ITEM_NOT_FOUND", f"Storage item not found: {item_id}")

            if "name" in fields and body.name is not None and body.name != existing["name"]:
                if existing["name_locked"]:
                    raise ApiError(
                        403,
                        "ITEM_NAME_LOCKED",
                        f"Storage item name is locked: {item_id}",
                    )
                new_name = body.name
            else:
                new_name = existing["name"]

            if "parentId" in fields:
                new_parent_id = _normalize_optional_id(body.parentId)
                if new_parent_id is not None:
                    if new_parent_id == item_id:
                        raise ApiError(400, "INVALID_PARENT", "Cannot move an item into itself")
                    _validate_parent_folder(conn, new_parent_id)
                    if existing["item_type"] == "folder" and _is_descendant(
                        conn, item_id, new_parent_id
                    ):
                        raise ApiError(
                            400,
                            "INVALID_PARENT",
                            "Cannot move a folder into its own descendant",
                        )
            else:
                new_parent_id = existing["parent_id"]

            if "color" in fields and body.color is not None:
                new_color = body.color.strip() or existing["color"]
            else:
                new_color = existing["color"]

            conn.execute(
                """
                UPDATE storage_items
                SET name = ?, parent_id = ?, color = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_name, new_parent_id, new_color, now, item_id),
            )
            row = _fetch_storage_item(conn, item_id)
        assert row is not None
        return json_data(_serialize_storage_item(row))
    finally:
        conn.close()


@router.delete("/items/{item_id}")
async def delete_storage_item(item_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            existing = conn.execute(
                "SELECT id FROM storage_items WHERE id = ?",
                (item_id,),
            ).fetchone()
            if existing is None:
                raise ApiError(404, "ITEM_NOT_FOUND", f"Storage item not found: {item_id}")

            subtree_rows = conn.execute(
                """
                WITH RECURSIVE subtree(id, asset_id) AS (
                    SELECT id, asset_id FROM storage_items WHERE id = ?
                    UNION ALL
                    SELECT s.id, s.asset_id FROM storage_items s
                    INNER JOIN subtree st ON s.parent_id = st.id
                )
                SELECT id, asset_id FROM subtree
                """,
                (item_id,),
            ).fetchall()
            deleted_count = len(subtree_rows)
            candidate_asset_ids = list(
                {str(row["asset_id"]) for row in subtree_rows if row["asset_id"]}
            )

            conn.execute("DELETE FROM storage_items WHERE id = ?", (item_id,))

            orphan_paths: list[str] = []
            for asset_id in candidate_asset_ids:
                asset_row = conn.execute(
                    "SELECT id, relative_path, source_kind FROM audio_assets WHERE id = ?",
                    (asset_id,),
                ).fetchone()
                if asset_row is None or asset_row["source_kind"] == "demo":
                    continue
                still_referenced = (
                    conn.execute(
                        "SELECT 1 FROM storage_items WHERE asset_id = ? LIMIT 1",
                        (asset_id,),
                    ).fetchone()
                    or conn.execute(
                        "SELECT 1 FROM clips WHERE asset_id = ? LIMIT 1",
                        (asset_id,),
                    ).fetchone()
                    or conn.execute(
                        "SELECT 1 FROM generations WHERE result_asset_id = ? LIMIT 1",
                        (asset_id,),
                    ).fetchone()
                    or conn.execute(
                        "SELECT 1 FROM generation_inputs WHERE asset_id = ? LIMIT 1",
                        (asset_id,),
                    ).fetchone()
                )
                if not still_referenced:
                    conn.execute("DELETE FROM audio_assets WHERE id = ?", (asset_id,))
                    orphan_paths.append(str(asset_row["relative_path"]))

        for rel_path in orphan_paths:
            try:
                file_path = resolve_safe_audio_path(rel_path, cfg.audio_dir)
                if file_path.is_file():
                    file_path.unlink()
            except (OSError, ValueError):
                pass

        return json_data(
            {
                "id": item_id,
                "deleted": True,
                "deletedItemCount": deleted_count,
            }
        )
    finally:
        conn.close()


@router.get("/items/{item_id}/download")
async def download_storage_item(item_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        item = _fetch_storage_item(conn, item_id)
        if item is None:
            raise ApiError(404, "ITEM_NOT_FOUND", f"Storage item not found: {item_id}")

        if item["item_type"] == "file":
            if not item["asset_id"] or not item["relative_path"]:
                raise ApiError(404, "ASSET_NOT_FOUND", f"Audio asset not found for item: {item_id}")

            try:
                file_path = resolve_safe_audio_path(item["relative_path"], audio_root=cfg.audio_dir)
            except ValueError as exc:
                raise ApiError(400, "INVALID_ASSET_PATH", str(exc)) from exc

            if not file_path.is_file():
                raise ApiError(
                    404,
                    "AUDIO_FILE_MISSING",
                    f"Audio file missing on disk for item: {item_id}",
                )

            download_name = item["name"]
            ext = str(item["file_extension"] or "").strip().lower()
            if ext and not Path(download_name).suffix:
                download_name = f"{download_name}.{ext}"

            return FileResponse(
                path=file_path,
                media_type=item["media_type"] or "application/octet-stream",
                filename=download_name,
                content_disposition_type="attachment",
            )

        descendants = conn.execute(
            """
            WITH RECURSIVE tree(id, parent_id, name, item_type, asset_id, rel_path) AS (
                SELECT id, parent_id, name, item_type, asset_id, ''
                FROM storage_items
                WHERE id = ?
                UNION ALL
                SELECT
                    s.id,
                    s.parent_id,
                    s.name,
                    s.item_type,
                    s.asset_id,
                    CASE
                        WHEN t.rel_path = '' THEN s.name
                        ELSE t.rel_path || '/' || s.name
                    END
                FROM storage_items s
                INNER JOIN tree t ON s.parent_id = t.id
            )
            SELECT
                t.id, t.parent_id, t.name, t.item_type, t.rel_path,
                a.relative_path AS asset_relative_path,
                a.file_extension AS asset_file_extension
            FROM tree t
            LEFT JOIN audio_assets a ON a.id = t.asset_id
            WHERE t.id != ?
            ORDER BY CASE WHEN t.item_type = 'folder' THEN 0 ELSE 1 END, t.rel_path ASC
            """,
            (item_id, item_id),
        ).fetchall()
    finally:
        conn.close()

    parent_ids_with_children = {row["parent_id"] for row in descendants if row["parent_id"]}
    buf = io.BytesIO()
    used_arcnames: set[str] = set()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for row in descendants:
            parts = [_sanitize_zip_segment(part) for part in str(row["rel_path"]).split("/") if part]
            if not parts:
                continue
            if row["item_type"] == "folder":
                if row["id"] not in parent_ids_with_children:
                    dir_arcname = _dedupe_arcname(f"{'/'.join(parts)}/", used_arcnames)
                    zf.writestr(dir_arcname, "")
                continue

            if not row["asset_relative_path"]:
                continue
            try:
                file_path = resolve_safe_audio_path(
                    row["asset_relative_path"], audio_root=cfg.audio_dir
                )
            except ValueError:
                continue
            if not file_path.is_file():
                continue

            ext = str(row["asset_file_extension"] or "").strip().lower()
            if ext and not Path(parts[-1]).suffix:
                parts[-1] = f"{parts[-1]}.{ext}"
            file_arcname = _dedupe_arcname("/".join(parts), used_arcnames)
            zf.write(file_path, arcname=file_arcname)

    buf.seek(0)
    zip_filename = f"{_sanitize_zip_segment(item['name'])}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": _build_attachment_disposition(zip_filename)},
    )


@router.get("/files/{asset_id}/content")
async def stream_audio_asset(asset_id: str, request: Request):
    """Stream an audio asset with automatic HTTP Range (206) support via FileResponse."""
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        asset = conn.execute(
            "SELECT id, file_name, relative_path, media_type FROM audio_assets WHERE id = ?",
            (asset_id,),
        ).fetchone()
    finally:
        conn.close()

    if asset is None:
        raise ApiError(404, "ASSET_NOT_FOUND", f"Audio asset not found: {asset_id}")

    try:
        file_path = resolve_safe_audio_path(asset["relative_path"], audio_root=cfg.audio_dir)
    except ValueError as exc:
        raise ApiError(400, "INVALID_ASSET_PATH", str(exc)) from exc

    if not file_path.is_file():
        raise ApiError(404, "AUDIO_FILE_MISSING", f"Audio file missing on disk for asset: {asset_id}")

    return FileResponse(
        path=file_path,
        media_type=asset["media_type"],
        filename=asset["file_name"],
        content_disposition_type="inline",
    )
