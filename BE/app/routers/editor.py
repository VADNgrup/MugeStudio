from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Body, Request
from pydantic import BaseModel, Field, field_validator

from app.config import Settings
from app.db.client import get_connection, immediate_transaction
from app.http_utils import ApiError, json_data

router = APIRouter(prefix="/api/projects", tags=["editor"])

TrackKind = Literal["instrument", "audio"]
ExportFormat = Literal["wav", "mp3", "flac", "ogg", "m4a"]


class CreateTrackRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: TrackKind = "audio"
    color: str = Field(default="blue", max_length=64)
    volume: float = Field(default=80.0, ge=0, le=100)
    muted: bool = False
    solo: bool = False
    sortOrder: int | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class UpdateTrackRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    kind: TrackKind | None = None
    color: str | None = Field(default=None, max_length=64)
    volume: float | None = Field(default=None, ge=0, le=100)
    muted: bool | None = None
    solo: bool | None = None
    sortOrder: int | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class CreateClipRequest(BaseModel):
    trackId: str = Field(min_length=1, max_length=120)
    assetId: str | None = Field(default=None, max_length=120)
    fileId: str | None = Field(default=None, max_length=120)
    name: str | None = Field(default=None, max_length=120)
    startMs: int = Field(default=0, ge=0)
    durationMs: int = Field(default=8000, gt=0)
    volume: float = Field(default=80.0, ge=0, le=100)
    fadeInMs: int = Field(default=0, ge=0)
    fadeOutMs: int = Field(default=0, ge=0)
    color: str = Field(default="blue", max_length=64)

    @field_validator("trackId")
    @classmethod
    def _strip_track_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("trackId must not be blank")
        return cleaned


class UpdateClipRequest(BaseModel):
    trackId: str | None = Field(default=None, min_length=1, max_length=120)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    startMs: int | None = Field(default=None, ge=0)
    durationMs: int | None = Field(default=None, gt=0)
    volume: float | None = Field(default=None, ge=0, le=100)
    fadeInMs: int | None = Field(default=None, ge=0)
    fadeOutMs: int | None = Field(default=None, ge=0)
    color: str | None = Field(default=None, max_length=64)

    @field_validator("trackId")
    @classmethod
    def _strip_track_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("trackId must not be blank")
        return cleaned

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class DuplicateClipRequest(BaseModel):
    startMs: int | None = Field(default=None, ge=0)


class ExportProjectRequest(BaseModel):
    format: ExportFormat = "wav"
    sampleRate: int = Field(default=44100, gt=0)
    bitDepth: int = Field(default=16, gt=0)

    @field_validator("format", mode="before")
    @classmethod
    def _normalize_format(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _ensure_project_exists(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, name, owner FROM projects WHERE id = ?",
        (project_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")
    return row


def _ensure_track_exists(
    conn: sqlite3.Connection, project_id: str, track_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM tracks WHERE project_id = ? AND id = ?",
        (project_id, track_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "TRACK_NOT_FOUND", f"Track not found: {track_id}")
    return row


def _ensure_clip_exists(
    conn: sqlite3.Connection, project_id: str, clip_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM clips WHERE project_id = ? AND id = ?",
        (project_id, clip_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "CLIP_NOT_FOUND", f"Clip not found: {clip_id}")
    return row


def _resolve_audio_asset(
    conn: sqlite3.Connection,
    project_id: str,
    asset_id: str | None,
    file_id: str | None,
) -> sqlite3.Row:
    clean_asset_id = (asset_id or "").strip() or None
    clean_file_id = (file_id or "").strip() or None

    if clean_asset_id is not None:
        asset = conn.execute(
            "SELECT id, name, duration_ms FROM audio_assets WHERE id = ?",
            (clean_asset_id,),
        ).fetchone()
        if asset is None:
            raise ApiError(404, "ASSET_NOT_FOUND", f"Audio asset not found: {clean_asset_id}")
        return asset

    if clean_file_id is not None:
        storage_row = conn.execute(
            "SELECT asset_id FROM storage_items WHERE id = ? AND item_type = 'file'",
            (clean_file_id,),
        ).fetchone()
        resolved_id = (
            storage_row["asset_id"]
            if storage_row is not None and storage_row["asset_id"]
            else clean_file_id
        )
        asset = conn.execute(
            "SELECT id, name, duration_ms FROM audio_assets WHERE id = ?",
            (resolved_id,),
        ).fetchone()
        if asset is None:
            raise ApiError(404, "ASSET_NOT_FOUND", f"Audio asset not found: {clean_file_id}")
        return asset

    asset = conn.execute(
        """
        SELECT id, name, duration_ms
        FROM audio_assets
        WHERE project_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (project_id,),
    ).fetchone()
    if asset is not None:
        return asset

    asset = conn.execute(
        """
        SELECT id, name, duration_ms
        FROM audio_assets
        WHERE source_kind = 'demo'
        ORDER BY created_at ASC
        LIMIT 1
        """
    ).fetchone()
    if asset is not None:
        return asset

    asset = conn.execute(
        "SELECT id, name, duration_ms FROM audio_assets ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if asset is not None:
        return asset

    raise ApiError(404, "ASSET_NOT_FOUND", "No audio asset available for clip creation")


def _serialize_track(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "color": row["color"],
        "volume": float(row["volume"]),
        "muted": bool(row["muted"]),
        "solo": bool(row["solo"]),
        "sortOrder": int(row["sort_order"]),
    }


def _serialize_clip(row: sqlite3.Row) -> dict[str, Any]:
    duration_ms = int(row["duration_ms"])
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "trackId": row["track_id"],
        "assetId": row["asset_id"],
        "name": row["name"],
        "startMs": int(row["start_ms"]),
        "durationMs": duration_ms,
        "trimStartMs": 0,
        "trimEndMs": duration_ms,
        "volume": float(row["volume"]) if row["volume"] is not None else 80.0,
        "fadeInMs": int(row["fade_in_ms"]),
        "fadeOutMs": int(row["fade_out_ms"]),
        "color": row["color"],
        "audioUrl": f"/api/storage/files/{row['asset_id']}/content",
    }


@router.get("/{project_id}/tracks")
async def list_tracks(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        _ensure_project_exists(conn, project_id)
        rows = conn.execute(
            """
            SELECT * FROM tracks
            WHERE project_id = ?
            ORDER BY sort_order ASC, id ASC
            """,
            (project_id,),
        ).fetchall()
        return json_data([_serialize_track(row) for row in rows])
    finally:
        conn.close()


@router.post("/{project_id}/tracks")
async def create_track(project_id: str, body: CreateTrackRequest, request: Request):
    cfg = _get_settings(request)
    now = _now_iso()
    color = body.color.strip() or "blue"

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            if body.sortOrder is not None:
                sort_order = body.sortOrder
            else:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(sort_order), -1) AS max_sort FROM tracks WHERE project_id = ?",
                    (project_id,),
                ).fetchone()
                sort_order = int(max_row["max_sort"]) + 1 if max_row is not None else 0

            track_id = f"track-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO tracks (
                    id, project_id, name, kind, color, sort_order, volume, muted, solo, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    track_id,
                    project_id,
                    body.name,
                    body.kind,
                    color,
                    sort_order,
                    float(body.volume),
                    1 if body.muted else 0,
                    1 if body.solo else 0,
                    now,
                ),
            )
            row = _ensure_track_exists(conn, project_id, track_id)
        return json_data(_serialize_track(row), status_code=201)
    finally:
        conn.close()


@router.patch("/{project_id}/tracks/{track_id}")
async def update_track(
    project_id: str,
    track_id: str,
    body: UpdateTrackRequest,
    request: Request,
):
    cfg = _get_settings(request)
    fields = body.model_fields_set

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            existing = _ensure_track_exists(conn, project_id, track_id)

            new_name = (
                body.name if ("name" in fields and body.name is not None) else existing["name"]
            )
            new_kind = (
                body.kind if ("kind" in fields and body.kind is not None) else existing["kind"]
            )
            new_color = (
                (body.color.strip() or existing["color"])
                if ("color" in fields and body.color is not None)
                else existing["color"]
            )
            new_volume = (
                float(body.volume)
                if ("volume" in fields and body.volume is not None)
                else float(existing["volume"])
            )
            new_muted = (
                (1 if body.muted else 0)
                if ("muted" in fields and body.muted is not None)
                else int(existing["muted"])
            )
            new_solo = (
                (1 if body.solo else 0)
                if ("solo" in fields and body.solo is not None)
                else int(existing["solo"])
            )
            new_sort_order = (
                body.sortOrder
                if ("sortOrder" in fields and body.sortOrder is not None)
                else int(existing["sort_order"])
            )

            conn.execute(
                """
                UPDATE tracks
                SET name = ?, kind = ?, color = ?, volume = ?, muted = ?, solo = ?, sort_order = ?
                WHERE project_id = ? AND id = ?
                """,
                (
                    new_name,
                    new_kind,
                    new_color,
                    new_volume,
                    new_muted,
                    new_solo,
                    new_sort_order,
                    project_id,
                    track_id,
                ),
            )
            updated = _ensure_track_exists(conn, project_id, track_id)
        return json_data(_serialize_track(updated))
    finally:
        conn.close()


@router.delete("/{project_id}/tracks/{track_id}")
async def delete_track(project_id: str, track_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            _ensure_track_exists(conn, project_id, track_id)
            conn.execute(
                "DELETE FROM tracks WHERE project_id = ? AND id = ?",
                (project_id, track_id),
            )
        return json_data({"id": track_id, "deleted": True})
    finally:
        conn.close()


@router.get("/{project_id}/clips")
async def list_clips(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        _ensure_project_exists(conn, project_id)
        rows = conn.execute(
            """
            SELECT * FROM clips
            WHERE project_id = ?
            ORDER BY start_ms ASC, created_at ASC, id ASC
            """,
            (project_id,),
        ).fetchall()
        return json_data([_serialize_clip(row) for row in rows])
    finally:
        conn.close()


@router.post("/{project_id}/clips")
async def create_clip(project_id: str, body: CreateClipRequest, request: Request):
    cfg = _get_settings(request)
    now = _now_iso()
    color = body.color.strip() or "blue"

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            _ensure_track_exists(conn, project_id, body.trackId)
            asset = _resolve_audio_asset(conn, project_id, body.assetId, body.fileId)

            clip_name = (body.name or "").strip() or asset["name"] or "New clip"
            clip_id = f"clip-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO clips (
                    id, project_id, track_id, asset_id, name, color,
                    start_ms, duration_ms, volume, fade_in_ms, fade_out_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clip_id,
                    project_id,
                    body.trackId,
                    asset["id"],
                    clip_name,
                    color,
                    int(body.startMs),
                    int(body.durationMs),
                    float(body.volume),
                    int(body.fadeInMs),
                    int(body.fadeOutMs),
                    now,
                ),
            )
            row = _ensure_clip_exists(conn, project_id, clip_id)
        return json_data(_serialize_clip(row), status_code=201)
    finally:
        conn.close()


@router.patch("/{project_id}/clips/{clip_id}")
async def update_clip(
    project_id: str,
    clip_id: str,
    body: UpdateClipRequest,
    request: Request,
):
    cfg = _get_settings(request)
    fields = body.model_fields_set

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            existing = _ensure_clip_exists(conn, project_id, clip_id)

            if "trackId" in fields and body.trackId is not None:
                _ensure_track_exists(conn, project_id, body.trackId)
                new_track_id = body.trackId
            else:
                new_track_id = existing["track_id"]

            new_name = (
                body.name if ("name" in fields and body.name is not None) else existing["name"]
            )
            new_start_ms = (
                int(body.startMs)
                if ("startMs" in fields and body.startMs is not None)
                else int(existing["start_ms"])
            )
            new_duration_ms = (
                int(body.durationMs)
                if ("durationMs" in fields and body.durationMs is not None)
                else int(existing["duration_ms"])
            )
            new_volume = (
                float(body.volume)
                if ("volume" in fields and body.volume is not None)
                else existing["volume"]
            )
            new_fade_in_ms = (
                int(body.fadeInMs)
                if ("fadeInMs" in fields and body.fadeInMs is not None)
                else int(existing["fade_in_ms"])
            )
            new_fade_out_ms = (
                int(body.fadeOutMs)
                if ("fadeOutMs" in fields and body.fadeOutMs is not None)
                else int(existing["fade_out_ms"])
            )
            new_color = (
                (body.color.strip() or existing["color"])
                if ("color" in fields and body.color is not None)
                else existing["color"]
            )

            conn.execute(
                """
                UPDATE clips
                SET track_id = ?, name = ?, start_ms = ?, duration_ms = ?,
                    volume = ?, fade_in_ms = ?, fade_out_ms = ?, color = ?
                WHERE project_id = ? AND id = ?
                """,
                (
                    new_track_id,
                    new_name,
                    new_start_ms,
                    new_duration_ms,
                    new_volume,
                    new_fade_in_ms,
                    new_fade_out_ms,
                    new_color,
                    project_id,
                    clip_id,
                ),
            )
            updated = _ensure_clip_exists(conn, project_id, clip_id)
        return json_data(_serialize_clip(updated))
    finally:
        conn.close()


@router.post("/{project_id}/clips/{clip_id}/duplicate")
async def duplicate_clip(
    project_id: str,
    clip_id: str,
    request: Request,
    body: DuplicateClipRequest | None = Body(default=None),
):
    cfg = _get_settings(request)
    now = _now_iso()

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            source = _ensure_clip_exists(conn, project_id, clip_id)

            new_start_ms = (
                int(body.startMs)
                if (body is not None and body.startMs is not None)
                else int(source["start_ms"]) + int(source["duration_ms"])
            )
            new_clip_id = f"clip-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO clips (
                    id, project_id, track_id, asset_id, name, color,
                    start_ms, duration_ms, volume, fade_in_ms, fade_out_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_clip_id,
                    project_id,
                    source["track_id"],
                    source["asset_id"],
                    source["name"],
                    source["color"],
                    new_start_ms,
                    int(source["duration_ms"]),
                    source["volume"],
                    int(source["fade_in_ms"]),
                    int(source["fade_out_ms"]),
                    now,
                ),
            )
            duplicated = _ensure_clip_exists(conn, project_id, new_clip_id)
        return json_data(_serialize_clip(duplicated), status_code=201)
    finally:
        conn.close()


@router.delete("/{project_id}/clips/{clip_id}")
async def delete_clip(project_id: str, clip_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            _ensure_project_exists(conn, project_id)
            _ensure_clip_exists(conn, project_id, clip_id)
            conn.execute(
                "DELETE FROM clips WHERE project_id = ? AND id = ?",
                (project_id, clip_id),
            )
        return json_data({"id": clip_id, "deleted": True})
    finally:
        conn.close()


@router.post("/{project_id}/exports")
async def export_project(
    project_id: str,
    request: Request,
    body: ExportProjectRequest | None = Body(default=None),
):
    cfg = _get_settings(request)
    payload = body or ExportProjectRequest()
    now = _now_iso()
    export_id = f"export_{uuid.uuid4().hex[:12]}"

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            project = _ensure_project_exists(conn, project_id)
            count_row = conn.execute(
                "SELECT COUNT(*) AS clip_count FROM clips WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            clip_count = int(count_row["clip_count"]) if count_row is not None else 0

            log_id = f"log-{uuid.uuid4().hex[:10]}"
            actor_name = project["owner"] or "Local user"
            conn.execute(
                """
                INSERT INTO project_logs (
                    id, project_id, action, detail, type, actor_name, created_at
                ) VALUES (?, ?, ?, ?, 'export', ?, ?)
                """,
                (
                    log_id,
                    project_id,
                    "Project exported",
                    f"Exported as {payload.format.upper()} ({payload.sampleRate}Hz / {payload.bitDepth}-bit, {clip_count} clips)",
                    actor_name,
                    now,
                ),
            )

        return json_data(
            {
                "exportId": export_id,
                "projectId": project_id,
                "status": "completed",
                "format": payload.format,
                "sampleRate": payload.sampleRate,
                "bitDepth": payload.bitDepth,
                "clipCount": clip_count,
            },
            status_code=202,
        )
    finally:
        conn.close()
