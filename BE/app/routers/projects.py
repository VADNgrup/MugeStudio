from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from app.config import Settings
from app.db.client import get_connection, immediate_transaction
from app.http_utils import ApiError, json_data

router = APIRouter(prefix="/api/projects", tags=["projects"])

ProjectStatus = Literal["Draft", "In progress", "Complete"]
_SLUG_RE = re.compile(r"[^a-z0-9]+")


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    detail: str = Field(default="", max_length=500)
    mood: str = Field(default="", max_length=120)
    color: str = Field(default="project-lilac", max_length=64)
    icon: str = Field(default="✳", max_length=16)
    owner: str = Field(default="Local user", max_length=120)
    bpm: float | None = Field(default=96.0, gt=0)
    musicalKey: str | None = Field(default="C major", max_length=64)
    status: ProjectStatus = "Draft"

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class UpdateProjectRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    detail: str | None = Field(default=None, max_length=500)
    mood: str | None = Field(default=None, max_length=120)
    color: str | None = Field(default=None, max_length=64)
    icon: str | None = Field(default=None, max_length=16)
    owner: str | None = Field(default=None, max_length=120)
    bpm: float | None = Field(default=None, gt=0)
    musicalKey: str | None = Field(default=None, max_length=64)
    status: ProjectStatus | None = None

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


def _slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", name.lower()).strip("-")
    if not slug:
        slug = "project"
    return slug[:64].rstrip("-") or "project"


def _allocate_project_id(conn: sqlite3.Connection, name: str) -> str:
    base = _slugify(name)
    candidate = base
    suffix = 2
    while conn.execute("SELECT 1 FROM projects WHERE id = ?", (candidate,)).fetchone() is not None:
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _fetch_project_row(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT p.*, COUNT(t.id) AS track_count
        FROM projects p
        LEFT JOIN tracks t ON t.project_id = p.id
        WHERE p.id = ?
        GROUP BY p.id
        """,
        (project_id,),
    ).fetchone()


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _serialize_project(row: sqlite3.Row, track_count: int) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "detail": row["detail"],
        "tracks": track_count,
        "mood": row["mood"],
        "color": row["color"],
        "icon": row["icon"],
        "owner": row["owner"],
        "bpm": row["bpm"],
        "musicalKey": row["musical_key"],
        "status": row["status"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


@router.get("")
async def list_projects(request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        rows = conn.execute(
            """
            SELECT p.*, COUNT(t.id) AS track_count
            FROM projects p
            LEFT JOIN tracks t ON t.project_id = p.id
            GROUP BY p.id
            ORDER BY p.updated_at DESC
            """
        ).fetchall()
        return json_data([_serialize_project(row, int(row["track_count"])) for row in rows])
    finally:
        conn.close()


@router.post("")
async def create_project(body: CreateProjectRequest, request: Request):
    cfg = _get_settings(request)
    now = _now_iso()
    owner = body.owner.strip() or "Local user"
    color = body.color.strip() or "project-lilac"
    icon = body.icon.strip() or "✳"
    musical_key = body.musicalKey.strip() if body.musicalKey is not None else None
    if musical_key == "":
        musical_key = None

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            project_id = _allocate_project_id(conn, body.name)
            conn.execute(
                """
                INSERT INTO projects (
                    id, name, description, detail, mood, color, icon, owner,
                    bpm, musical_key, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    body.name,
                    body.description,
                    body.detail,
                    body.mood,
                    color,
                    icon,
                    owner,
                    body.bpm,
                    musical_key,
                    body.status,
                    now,
                    now,
                ),
            )

            folder_id = f"folder-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO storage_items (
                    id, project_id, parent_id, asset_id, name, item_type,
                    color, name_locked, created_at, updated_at
                ) VALUES (?, ?, NULL, NULL, ?, 'folder', 'blue', 0, ?, ?)
                """,
                (folder_id, project_id, body.name, now, now),
            )

            default_track_id = f"track-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO tracks (
                    id, project_id, name, kind, color, sort_order,
                    volume, muted, solo, created_at
                ) VALUES (?, ?, 'Track 1', 'audio', 'blue', 0, 80, 0, 0, ?)
                """,
                (default_track_id, project_id, now),
            )

            log_id = f"log-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO project_logs (
                    id, project_id, action, detail, type, actor_name, created_at
                ) VALUES (?, ?, ?, ?, 'create', ?, ?)
                """,
                (
                    log_id,
                    project_id,
                    "Project created",
                    f'Created project "{body.name}"',
                    owner,
                    now,
                ),
            )

            row = _fetch_project_row(conn, project_id)
        assert row is not None
        return json_data(_serialize_project(row, int(row["track_count"])), status_code=201)
    finally:
        conn.close()


@router.get("/{project_id}")
async def get_project(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = _fetch_project_row(conn, project_id)
        if row is None:
            raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")
        return json_data(_serialize_project(row, int(row["track_count"])))
    finally:
        conn.close()


@router.patch("/{project_id}")
async def update_project(project_id: str, body: UpdateProjectRequest, request: Request):
    cfg = _get_settings(request)
    now = _now_iso()
    fields = body.model_fields_set

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            existing = conn.execute(
                "SELECT * FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if existing is None:
                raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")

            new_name = body.name if ("name" in fields and body.name is not None) else existing["name"]
            new_description = (
                body.description
                if ("description" in fields and body.description is not None)
                else existing["description"]
            )
            new_detail = (
                body.detail
                if ("detail" in fields and body.detail is not None)
                else existing["detail"]
            )
            new_mood = (
                body.mood if ("mood" in fields and body.mood is not None) else existing["mood"]
            )
            new_color = (
                (body.color.strip() or existing["color"])
                if ("color" in fields and body.color is not None)
                else existing["color"]
            )
            new_icon = (
                (body.icon.strip() or existing["icon"])
                if ("icon" in fields and body.icon is not None)
                else existing["icon"]
            )
            new_owner = (
                (body.owner.strip() or existing["owner"])
                if ("owner" in fields and body.owner is not None)
                else existing["owner"]
            )
            new_bpm = body.bpm if "bpm" in fields else existing["bpm"]
            if "musicalKey" in fields:
                new_musical_key = (
                    body.musicalKey.strip() or None if body.musicalKey is not None else None
                )
            else:
                new_musical_key = existing["musical_key"]
            new_status = (
                body.status
                if ("status" in fields and body.status is not None)
                else existing["status"]
            )

            conn.execute(
                """
                UPDATE projects
                SET name = ?, description = ?, detail = ?, mood = ?, color = ?, icon = ?,
                    owner = ?, bpm = ?, musical_key = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_name,
                    new_description,
                    new_detail,
                    new_mood,
                    new_color,
                    new_icon,
                    new_owner,
                    new_bpm,
                    new_musical_key,
                    new_status,
                    now,
                    project_id,
                ),
            )

            changed_labels = sorted(fields)
            log_detail = (
                f"Updated {', '.join(changed_labels)}"
                if changed_labels
                else "Updated project metadata"
            )
            log_id = f"log-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO project_logs (
                    id, project_id, action, detail, type, actor_name, created_at
                ) VALUES (?, ?, ?, ?, 'edit', ?, ?)
                """,
                (
                    log_id,
                    project_id,
                    "Project updated",
                    log_detail,
                    new_owner,
                    now,
                ),
            )

            row = _fetch_project_row(conn, project_id)
        assert row is not None
        return json_data(_serialize_project(row, int(row["track_count"])))
    finally:
        conn.close()


@router.delete("/{project_id}")
async def delete_project(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            existing = conn.execute(
                "SELECT id FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if existing is None:
                raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")

            conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        return json_data({"id": project_id, "deleted": True})
    finally:
        conn.close()


@router.get("/{project_id}/logs")
async def list_project_logs(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, project_id, action, detail, type, actor_name, created_at
            FROM project_logs
            WHERE project_id = ?
            ORDER BY created_at DESC
            """,
            (project_id,),
        ).fetchall()
        return json_data(
            [
                {
                    "id": row["id"],
                    "projectId": row["project_id"],
                    "action": row["action"],
                    "detail": row["detail"],
                    "user": row["actor_name"],
                    "type": row["type"],
                    "createdAt": row["created_at"],
                }
                for row in rows
            ]
        )
    finally:
        conn.close()
