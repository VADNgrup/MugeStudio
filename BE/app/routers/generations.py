from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, Field

from app.config import Settings
from app.db.client import (
    allocate_next_generation_version,
    get_connection,
    immediate_transaction,
)
from app.http_utils import ApiError, json_data
from app.services.generation_runner import run_generation_job

router = APIRouter(tags=["generations"])


class GenerationInputSettings(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    instrument: str | None = Field(default="Piano", max_length=64)
    mood: str | None = Field(default="Dreamy", max_length=64)
    bpm: float | None = Field(default=96, gt=0, le=300)
    key: str | None = Field(default="C major", max_length=32)
    durationSeconds: int = Field(default=8, ge=1, le=30)
    effects: list[str] = Field(default_factory=list)
    negativePrompt: str = Field(default="", max_length=500)


class CreateGenerationRequest(BaseModel):
    projectId: str | None = None
    serviceId: str | None = None
    mode: str = Field(default="prompt")
    clipName: str | None = Field(default=None, max_length=120)
    # Supports both nested `input` (schema-v3 / BE/readme.md) and flat fields (FE/API_REFERENCE.md)
    input: GenerationInputSettings | None = None
    prompt: str | None = Field(default=None, max_length=2000)
    instrument: str | None = Field(default=None, max_length=64)
    mood: str | None = Field(default=None, max_length=64)
    bpm: float | None = Field(default=None, gt=0, le=300)
    key: str | None = Field(default=None, max_length=32)
    durationSeconds: int | None = Field(default=None, ge=1, le=30)
    effects: list[str] | None = None
    negativePrompt: str | None = Field(default=None, max_length=500)


class UpdateGenerationMetadataRequest(BaseModel):
    clipName: str | None = Field(default=None, min_length=1, max_length=120)
    prompt: str | None = Field(default=None, min_length=1, max_length=2000)
    settings: dict[str, Any] | None = None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _normalize_mode(raw_mode: str) -> str:
    cleaned = raw_mode.strip().lower()
    if cleaned == "hum":
        return "humming"
    if cleaned not in ("prompt", "reference", "humming"):
        raise ApiError(422, "INVALID_MODE", f"Unsupported generation mode: {raw_mode}")
    return cleaned


def _extract_input(body: CreateGenerationRequest) -> GenerationInputSettings:
    if body.input is not None:
        return body.input
    if not body.prompt or not body.prompt.strip():
        raise ApiError(422, "MISSING_PROMPT", "prompt is required")
    return GenerationInputSettings(
        prompt=body.prompt.strip(),
        instrument=body.instrument or "Piano",
        mood=body.mood or "Dreamy",
        bpm=body.bpm if body.bpm is not None else 96,
        key=body.key or "C major",
        durationSeconds=body.durationSeconds if body.durationSeconds is not None else 8,
        effects=body.effects or [],
        negativePrompt=body.negativePrompt or "",
    )


def serialize_generation(
    row: sqlite3.Row,
    asset: sqlite3.Row | None = None,
) -> dict[str, Any]:
    settings_data = json.loads(row["settings_json"])
    result_meta = json.loads(row["result_metadata_json"])
    payload: dict[str, Any] = {
        "generationId": row["id"],
        "projectId": row["project_id"],
        "serviceId": row["service_id"],
        "versionNo": row["version_no"],
        "mode": row["mode"],
        "status": row["status"],
        "clipName": row["clip_name"],
        "prompt": row["prompt"],
        "settings": settings_data,
        "isDemo": bool(row["is_demo"]),
        "pollUrl": f"/api/generations/{row['id']}",
        "createdAt": row["created_at"],
        "startedAt": row["started_at"],
        "finishedAt": row["finished_at"],
    }

    if row["status"] == "failed":
        payload["error"] = {
            "code": row["error_code"] or "GENERATION_FAILED",
            "message": row["error_message"] or "Generation failed",
        }

    if row["status"] == "succeeded" and asset is not None:
        duration_sec = result_meta.get("durationSeconds")
        if duration_sec is None and asset["duration_ms"] is not None:
            duration_sec = round(asset["duration_ms"] / 1000, 2)
        payload["result"] = {
            "assetId": asset["id"],
            "audioUrl": f"/api/storage/files/{asset['id']}/content",
            "fileName": asset["file_name"],
            "mediaType": asset["media_type"],
            "durationSeconds": duration_sec,
            "bpm": result_meta.get("bpm", settings_data.get("bpm")),
            "key": result_meta.get("key", settings_data.get("key")),
            "waveformPeaks": json.loads(asset["waveform_peaks_json"]),
        }

    return payload


def _start_generation(
    project_id: str,
    body: CreateGenerationRequest,
    background_tasks: BackgroundTasks,
    cfg: Settings,
):
    mode = _normalize_mode(body.mode)
    if mode != "prompt":
        raise ApiError(
            422,
            "UNSUPPORTED_MODE",
            f"Generation mode '{mode}' is not implemented yet in this MVP; use 'prompt'",
        )

    gen_input = _extract_input(body)
    now = _now_iso()
    generation_id = f"gen_{uuid.uuid4().hex[:12]}"
    clip_name = (body.clipName or "").strip() or gen_input.prompt[:42].strip()

    conn = get_connection(cfg.db_path)
    try:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")

        if body.serviceId:
            service = conn.execute(
                "SELECT * FROM ai_services WHERE id = ?", (body.serviceId,)
            ).fetchone()
            if service is None:
                raise ApiError(
                    404, "SERVICE_NOT_FOUND", f"AI service not found: {body.serviceId}"
                )
            if not bool(service["enabled"]):
                raise ApiError(
                    400, "SERVICE_DISABLED", f"AI service is disabled: {body.serviceId}"
                )
        else:
            service = conn.execute(
                "SELECT * FROM ai_services WHERE is_default = 1 AND enabled = 1 LIMIT 1"
            ).fetchone()
            if service is None:
                raise ApiError(
                    400, "NO_DEFAULT_SERVICE", "No enabled default AI service is configured"
                )

        is_demo = 1 if service["provider"] == "dummy" else 0
        settings_dict = gen_input.model_dump()

        with immediate_transaction(conn):
            version_no = allocate_next_generation_version(conn, project_id)
            conn.execute(
                """
                INSERT INTO generations (
                    id, project_id, service_id, version_no, mode, status, clip_name,
                    prompt, settings_json, input_snapshot_json, is_demo, created_at
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)
                """,
                (
                    generation_id,
                    project_id,
                    service["id"],
                    version_no,
                    mode,
                    clip_name,
                    gen_input.prompt,
                    json.dumps(settings_dict),
                    json.dumps({"serviceId": service["id"], "mode": mode}),
                    is_demo,
                    now,
                ),
            )
    finally:
        conn.close()

    background_tasks.add_task(run_generation_job, cfg, generation_id)

    return json_data(
        {
            "generationId": generation_id,
            "projectId": project_id,
            "serviceId": service["id"],
            "versionNo": version_no,
            "status": "queued",
            "isDemo": bool(is_demo),
            "pollUrl": f"/api/generations/{generation_id}",
        },
        status_code=202,
    )


@router.post("/api/projects/{project_id}/generations")
async def create_project_generation(
    project_id: str,
    body: CreateGenerationRequest,
    background_tasks: BackgroundTasks,
    request: Request,
):
    return _start_generation(project_id, body, background_tasks, _get_settings(request))


@router.post("/api/generations")
async def create_generation_alias(
    body: CreateGenerationRequest,
    background_tasks: BackgroundTasks,
    request: Request,
):
    if not body.projectId:
        raise ApiError(422, "MISSING_PROJECT_ID", "projectId is required")
    return _start_generation(body.projectId, body, background_tasks, _get_settings(request))


@router.get("/api/projects/{project_id}/generations")
async def list_project_generations(project_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if project is None:
            raise ApiError(404, "PROJECT_NOT_FOUND", f"Project not found: {project_id}")

        rows = conn.execute(
            "SELECT * FROM generations WHERE project_id = ? ORDER BY version_no DESC",
            (project_id,),
        ).fetchall()

        results = []
        for row in rows:
            asset = None
            if row["result_asset_id"]:
                asset = conn.execute(
                    "SELECT * FROM audio_assets WHERE id = ?", (row["result_asset_id"],)
                ).fetchone()
            results.append(serialize_generation(row, asset))
        return json_data(results)
    finally:
        conn.close()


@router.get("/api/generations/{generation_id}")
async def get_generation(generation_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        if row is None:
            raise ApiError(
                404, "GENERATION_NOT_FOUND", f"Generation not found: {generation_id}"
            )
        asset = None
        if row["result_asset_id"]:
            asset = conn.execute(
                "SELECT * FROM audio_assets WHERE id = ?", (row["result_asset_id"],)
            ).fetchone()
        return json_data(serialize_generation(row, asset))
    finally:
        conn.close()


@router.patch("/api/generations/{generation_id}")
async def update_generation_metadata(
    generation_id: str,
    body: UpdateGenerationMetadataRequest,
    request: Request,
):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        if row is None:
            raise ApiError(
                404, "GENERATION_NOT_FOUND", f"Generation not found: {generation_id}"
            )

        next_clip_name = body.clipName.strip() if body.clipName is not None else row["clip_name"]
        next_prompt = body.prompt.strip() if body.prompt is not None else row["prompt"]
        merged_settings = json.loads(row["settings_json"])
        if body.settings:
            merged_settings.update(body.settings)
        merged_settings["prompt"] = next_prompt

        with immediate_transaction(conn):
            conn.execute(
                """
                UPDATE generations
                SET clip_name = ?, prompt = ?, settings_json = ?
                WHERE id = ?
                """,
                (next_clip_name, next_prompt, json.dumps(merged_settings), generation_id),
            )

        updated = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        asset = None
        if updated["result_asset_id"]:
            asset = conn.execute(
                "SELECT * FROM audio_assets WHERE id = ?", (updated["result_asset_id"],)
            ).fetchone()
        return json_data(serialize_generation(updated, asset))
    finally:
        conn.close()


@router.post("/api/generations/{generation_id}/cancel")
async def cancel_generation(generation_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        if row is None:
            raise ApiError(
                404, "GENERATION_NOT_FOUND", f"Generation not found: {generation_id}"
            )
        if row["status"] in ("succeeded", "failed", "canceled"):
            asset = None
            if row["result_asset_id"]:
                asset = conn.execute(
                    "SELECT * FROM audio_assets WHERE id = ?", (row["result_asset_id"],)
                ).fetchone()
            return json_data(serialize_generation(row, asset))

        with immediate_transaction(conn):
            conn.execute(
                """
                UPDATE generations
                SET status = 'canceled', finished_at = ?
                WHERE id = ? AND status IN ('queued', 'running')
                """,
                (_now_iso(), generation_id),
            )
        updated = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        asset = None
        if updated["result_asset_id"]:
            asset = conn.execute(
                "SELECT * FROM audio_assets WHERE id = ?", (updated["result_asset_id"],)
            ).fetchone()
        return json_data(serialize_generation(updated, asset))
    finally:
        conn.close()
