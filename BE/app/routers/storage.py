from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from app.config import Settings, resolve_safe_audio_path
from app.db.client import get_connection
from app.http_utils import ApiError, json_data

router = APIRouter(prefix="/api/storage", tags=["storage"])


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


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

        items: list[dict[str, Any]] = []
        for row in rows:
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
            items.append(item)

        return json_data(items)
    finally:
        conn.close()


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
