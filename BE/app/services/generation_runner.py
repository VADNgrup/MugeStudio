from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings, resolve_safe_audio_path
from app.db.client import get_connection, immediate_transaction
from app.db.seed import inspect_wav_file
from app.providers.base import GenerationJobContext, ServiceRecord
from app.providers.registry import get_provider


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _inspect_generated_file(file_path: Path, ext: str) -> dict[str, Any]:
    if ext.lower() == "wav":
        return inspect_wav_file(file_path)
    raw = file_path.read_bytes()
    return {
        "size_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "duration_ms": None,
        "sample_rate_hz": None,
        "channels": None,
        "waveform_peaks": [0.35] * 36,
    }


async def run_generation_job(cfg: Settings, generation_id: str) -> None:
    """Execute a queued generation job in the background and persist status/results."""
    conn = get_connection(cfg.db_path)
    try:
        gen = conn.execute(
            "SELECT * FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        if gen is None or gen["status"] != "queued":
            return

        svc_row = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (gen["service_id"],)
        ).fetchone()
        if svc_row is None:
            with immediate_transaction(conn):
                conn.execute(
                    """
                    UPDATE generations
                    SET status = 'failed', error_code = 'SERVICE_MISSING',
                        error_message = 'Configured AI service no longer exists',
                        finished_at = ?
                    WHERE id = ?
                    """,
                    (_now_iso(), generation_id),
                )
            return

        service = ServiceRecord(
            id=svc_row["id"],
            name=svc_row["name"],
            provider=svc_row["provider"],
            deployment=svc_row["deployment"],
            base_url=svc_row["base_url"],
            model=svc_row["model"],
            enabled=bool(svc_row["enabled"]),
            is_default=bool(svc_row["is_default"]),
            connection_status=svc_row["connection_status"],
            last_checked_at=svc_row["last_checked_at"],
            secret_ref=svc_row["secret_ref"],
        )

        with immediate_transaction(conn):
            conn.execute(
                "UPDATE generations SET status = 'running', started_at = ? WHERE id = ? AND status = 'queued'",
                (_now_iso(), generation_id),
            )

        project_id = str(gen["project_id"])
        clip_name = str(gen["clip_name"] or gen["prompt"][:40])
        gen_settings = json.loads(gen["settings_json"])
        mode = str(gen["mode"])
        prompt = str(gen["prompt"])
    finally:
        conn.close()

    def _save_provider_task_id(task_id: str) -> None:
        c = get_connection(cfg.db_path)
        try:
            with immediate_transaction(c):
                c.execute(
                    "UPDATE generations SET provider_task_id = ? WHERE id = ?",
                    (task_id, generation_id),
                )
        finally:
            c.close()

    ctx = GenerationJobContext(
        generation_id=generation_id,
        project_id=project_id,
        service=service,
        mode=mode,
        prompt=prompt,
        settings=gen_settings,
        audio_dir=cfg.audio_dir,
        on_provider_task_id=_save_provider_task_id,
    )

    try:
        provider = get_provider(service.provider)
        result = await provider.generate(ctx)
    except Exception as exc:
        err_conn = get_connection(cfg.db_path)
        try:
            with immediate_transaction(err_conn):
                err_conn.execute(
                    """
                    UPDATE generations
                    SET status = 'failed',
                        error_code = 'PROVIDER_ERROR',
                        error_message = ?,
                        finished_at = ?
                    WHERE id = ? AND status IN ('queued', 'running')
                    """,
                    (str(exc), _now_iso(), generation_id),
                )
        finally:
            err_conn.close()
        return

    finish_conn = get_connection(cfg.db_path)
    try:
        current = finish_conn.execute(
            "SELECT status FROM generations WHERE id = ?", (generation_id,)
        ).fetchone()
        if current is None or current["status"] == "canceled":
            return

        now = _now_iso()
        asset_id = result.asset_id
        metadata = dict(result.metadata)

        with immediate_transaction(finish_conn):
            if asset_id is None:
                if not result.relative_path:
                    raise RuntimeError("Provider returned neither asset_id nor relative_path")
                saved_file = resolve_safe_audio_path(result.relative_path, audio_root=cfg.audio_dir)
                file_meta = _inspect_generated_file(saved_file, result.file_extension)
                asset_id = f"asset_{generation_id}"
                duration_ms = file_meta["duration_ms"] or result.duration_ms
                if duration_ms is not None and "durationSeconds" not in metadata:
                    metadata["durationSeconds"] = round(duration_ms / 1000, 2)

                finish_conn.execute(
                    """
                    INSERT INTO audio_assets (
                        id, project_id, name, file_name, relative_path, media_type,
                        file_extension, size_bytes, sha256, duration_ms, sample_rate_hz,
                        channels, waveform_peaks_json, source_kind, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'generation', ?)
                    """,
                    (
                        asset_id,
                        project_id,
                        clip_name,
                        result.file_name,
                        result.relative_path,
                        result.media_type,
                        result.file_extension,
                        file_meta["size_bytes"],
                        file_meta["sha256"],
                        duration_ms,
                        file_meta["sample_rate_hz"],
                        file_meta["channels"],
                        json.dumps(file_meta["waveform_peaks"]),
                        now,
                    ),
                )

                # Register generated audio in Storage under project folder if present
                folder = finish_conn.execute(
                    "SELECT id FROM storage_items WHERE project_id = ? AND item_type = 'folder' LIMIT 1",
                    (project_id,),
                ).fetchone()
                parent_id = folder["id"] if folder else None
                finish_conn.execute(
                    """
                    INSERT INTO storage_items (
                        id, project_id, parent_id, asset_id, name, item_type,
                        color, name_locked, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'file', 'blue', 1, ?, ?)
                    """,
                    (
                        f"file_{generation_id}",
                        project_id,
                        parent_id,
                        asset_id,
                        result.file_name,
                        now,
                        now,
                    ),
                )

            finish_conn.execute(
                """
                UPDATE generations
                SET status = 'succeeded',
                    result_asset_id = ?,
                    result_metadata_json = ?,
                    is_demo = ?,
                    finished_at = ?
                WHERE id = ?
                """,
                (
                    asset_id,
                    json.dumps(metadata),
                    1 if result.is_demo else 0,
                    now,
                    generation_id,
                ),
            )

            finish_conn.execute(
                """
                INSERT INTO project_logs (id, project_id, action, detail, type, actor_name, created_at)
                VALUES (?, ?, 'Sound generated', ?, 'generate', 'Local user', ?)
                """,
                (
                    f"log_{uuid.uuid4().hex[:10]}",
                    project_id,
                    f"Generated “{clip_name}” via {service.name}",
                    now,
                ),
            )
    finally:
        finish_conn.close()
