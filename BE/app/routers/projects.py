from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Request

from app.config import Settings
from app.db.client import get_connection
from app.http_utils import ApiError, json_data

router = APIRouter(prefix="/api/projects", tags=["projects"])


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


@router.get("/{project_id}")
async def get_project(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute(
            """
            SELECT p.*, COUNT(t.id) AS track_count
            FROM projects p
            LEFT JOIN tracks t ON t.project_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
            """,
            (project_id,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")
        return json_data(_serialize_project(row, int(row["track_count"])))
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
