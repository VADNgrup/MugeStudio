from __future__ import annotations

import ipaddress
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.config import Settings
from app.db.client import get_connection, immediate_transaction
from app.http_utils import ApiError, json_data
from app.providers.base import ServiceRecord
from app.providers.registry import get_provider

router = APIRouter(prefix="/api/ai-services", tags=["ai-services"])

_API_KEY_MAX_LENGTH = 512


class CreateAIServiceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider: Literal["dummy", "ace-step", "gemini-lyria", "custom"]
    deployment: Literal["local", "cloud"]
    baseUrl: str | None = None
    model: str | None = Field(default=None, max_length=120)
    enabled: bool = True
    isDefault: bool = False
    # Write-only: stored in the local DB, never returned in responses.
    apiKey: str | None = Field(default=None, max_length=_API_KEY_MAX_LENGTH)


class UpdateAIServiceRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    provider: Literal["dummy", "ace-step", "gemini-lyria", "custom"] | None = None
    deployment: Literal["local", "cloud"] | None = None
    baseUrl: str | None = None
    model: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    isDefault: bool | None = None
    # Write-only. Omit to keep the current key; send "" or null to clear it.
    apiKey: str | None = Field(default=None, max_length=_API_KEY_MAX_LENGTH)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _validate_base_url(deployment: str, provider: str, raw_url: str | None) -> str | None:
    if raw_url is None or not raw_url.strip():
        if provider == "dummy":
            return None
        raise ApiError(400, "INVALID_BASE_URL", "baseUrl is required for non-dummy providers")

    normalized = raw_url.strip().rstrip("/")
    parsed = urlparse(normalized)
    host = (parsed.hostname or "").lower()
    if not host:
        raise ApiError(400, "INVALID_BASE_URL", "baseUrl must include a valid hostname")

    if deployment == "local":
        if parsed.scheme not in ("http", "https"):
            raise ApiError(400, "INVALID_BASE_URL", "Local baseUrl must use http or https")
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ApiError(
                400,
                "SSRF_BLOCKED",
                "Local AI services must target loopback addresses (127.0.0.1 or localhost)",
            )
    else:
        if parsed.scheme != "https":
            raise ApiError(400, "INVALID_BASE_URL", "Cloud AI services must use https")
        if host in ("localhost", "127.0.0.1", "::1"):
            raise ApiError(400, "SSRF_BLOCKED", "Cloud AI services cannot target localhost")
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise ApiError(
                    400, "SSRF_BLOCKED", "Cloud AI services cannot target private IP ranges"
                )
        except ValueError:
            pass

    return normalized


def _normalize_api_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        return None
    if any(ch.isspace() or not ch.isprintable() for ch in cleaned):
        raise ApiError(
            400,
            "INVALID_API_KEY",
            "apiKey must not contain whitespace or control characters",
        )
    return cleaned


def _row_to_record(row: sqlite3.Row) -> ServiceRecord:
    return ServiceRecord(
        id=row["id"],
        name=row["name"],
        provider=row["provider"],
        deployment=row["deployment"],
        base_url=row["base_url"],
        model=row["model"],
        enabled=bool(row["enabled"]),
        is_default=bool(row["is_default"]),
        connection_status=row["connection_status"],
        last_checked_at=row["last_checked_at"],
        api_key=row["api_key"],
    )


def serialize_service(row: sqlite3.Row) -> dict[str, Any]:
    # Never include the raw API key; the FE only needs to know whether one is set.
    has_secret = bool((row["api_key"] or "").strip())
    return {
        "id": row["id"],
        "name": row["name"],
        "provider": row["provider"],
        "deployment": row["deployment"],
        "baseUrl": row["base_url"] or "",
        "model": row["model"] or "",
        "enabled": bool(row["enabled"]),
        "isDefault": bool(row["is_default"]),
        "connection": row["connection_status"],
        "lastCheckedAt": row["last_checked_at"],
        "hasSecret": has_secret,
    }


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("")
async def list_ai_services(request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM ai_services ORDER BY is_default DESC, created_at ASC, id ASC"
        ).fetchall()
        return json_data([serialize_service(row) for row in rows])
    finally:
        conn.close()


@router.post("")
async def create_ai_service(body: CreateAIServiceRequest, request: Request):
    cfg = _get_settings(request)
    base_url = _validate_base_url(body.deployment, body.provider, body.baseUrl)
    api_key = _normalize_api_key(body.apiKey)
    service_id = f"ai-{uuid.uuid4().hex[:10]}"
    now = _now_iso()
    enabled = True if body.isDefault else body.enabled

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            if body.isDefault:
                conn.execute(
                    "UPDATE ai_services SET is_default = 0, updated_at = ? WHERE is_default = 1",
                    (now,),
                )
            conn.execute(
                """
                INSERT INTO ai_services (
                    id, name, provider, deployment, base_url, model,
                    enabled, is_default, connection_status, api_key,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    service_id,
                    body.name.strip(),
                    body.provider,
                    body.deployment,
                    base_url,
                    (body.model or "").strip() or None,
                    1 if enabled else 0,
                    1 if body.isDefault else 0,
                    "online" if body.provider == "dummy" else "unknown",
                    api_key,
                    now,
                    now,
                ),
            )
        row = conn.execute("SELECT * FROM ai_services WHERE id = ?", (service_id,)).fetchone()
        return json_data(serialize_service(row), status_code=201)
    finally:
        conn.close()


@router.patch("/{service_id}")
async def update_ai_service(
    service_id: str, body: UpdateAIServiceRequest, request: Request
):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (service_id,)
        ).fetchone()
        if existing is None:
            raise ApiError(404, "SERVICE_NOT_FOUND", f"AI service not found: {service_id}")

        next_provider = body.provider or existing["provider"]
        next_deployment = body.deployment or existing["deployment"]
        raw_url = body.baseUrl if body.baseUrl is not None else existing["base_url"]
        next_base_url = _validate_base_url(next_deployment, next_provider, raw_url)
        api_key_changed = "apiKey" in body.model_fields_set
        next_api_key = (
            _normalize_api_key(body.apiKey) if api_key_changed else existing["api_key"]
        )
        next_name = body.name.strip() if body.name is not None else existing["name"]
        next_model = (
            body.model.strip() or None if body.model is not None else existing["model"]
        )
        next_is_default = (
            body.isDefault if body.isDefault is not None else bool(existing["is_default"])
        )
        next_enabled = body.enabled if body.enabled is not None else bool(existing["enabled"])

        if next_is_default and not next_enabled:
            if body.isDefault is True and body.enabled is None:
                next_enabled = True
            else:
                raise ApiError(
                    409,
                    "CANNOT_DISABLE_DEFAULT",
                    "Choose another default service before disabling this one",
                )

        now = _now_iso()
        url_or_provider_changed = (
            next_base_url != existing["base_url"]
            or next_provider != existing["provider"]
            or next_api_key != existing["api_key"]
        )
        next_connection = "unknown" if url_or_provider_changed else existing["connection_status"]

        with immediate_transaction(conn):
            if next_is_default and not bool(existing["is_default"]):
                conn.execute(
                    "UPDATE ai_services SET is_default = 0, updated_at = ? WHERE is_default = 1",
                    (now,),
                )
            conn.execute(
                """
                UPDATE ai_services
                SET name = ?, provider = ?, deployment = ?, base_url = ?, model = ?,
                    enabled = ?, is_default = ?, connection_status = ?, api_key = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    next_name,
                    next_provider,
                    next_deployment,
                    next_base_url,
                    next_model,
                    1 if next_enabled else 0,
                    1 if next_is_default else 0,
                    next_connection,
                    next_api_key,
                    now,
                    service_id,
                ),
            )

        updated = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (service_id,)
        ).fetchone()
        return json_data(serialize_service(updated))
    finally:
        conn.close()


@router.delete("/{service_id}")
async def delete_ai_service(service_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (service_id,)
        ).fetchone()
        if existing is None:
            raise ApiError(404, "SERVICE_NOT_FOUND", f"AI service not found: {service_id}")

        total = conn.execute("SELECT COUNT(*) AS c FROM ai_services").fetchone()["c"]
        if total <= 1:
            raise ApiError(409, "LAST_SERVICE_PROTECTED", "Keep at least one AI service configured")
        if bool(existing["is_default"]):
            raise ApiError(
                409,
                "DEFAULT_SERVICE_PROTECTED",
                "Choose another default service before removing this one",
            )

        try:
            with immediate_transaction(conn):
                conn.execute("DELETE FROM ai_services WHERE id = ?", (service_id,))
        except sqlite3.IntegrityError as exc:
            raise ApiError(
                409,
                "SERVICE_IN_USE",
                "Cannot delete an AI service referenced by existing generations",
            ) from exc

        return json_data({"id": service_id, "deleted": True})
    finally:
        conn.close()


@router.post("/{service_id}/health")
async def check_ai_service_health(service_id: str, request: Request):
    cfg = _get_settings(request)
    conn = get_connection(cfg.db_path)
    try:
        row = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (service_id,)
        ).fetchone()
        if row is None:
            raise ApiError(404, "SERVICE_NOT_FOUND", f"AI service not found: {service_id}")
        record = _row_to_record(row)
    finally:
        conn.close()

    provider = get_provider(record.provider)
    result = await provider.check_health(record)
    now = _now_iso()
    status = "online" if result.online else "offline"

    conn = get_connection(cfg.db_path)
    try:
        with immediate_transaction(conn):
            conn.execute(
                """
                UPDATE ai_services
                SET connection_status = ?, last_checked_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, now, now, service_id),
            )
        updated = conn.execute(
            "SELECT * FROM ai_services WHERE id = ?", (service_id,)
        ).fetchone()
        return json_data(
            {
                "service": serialize_service(updated),
                "online": result.online,
                "latencyMs": result.latency_ms,
                "message": result.message,
            }
        )
    finally:
        conn.close()
