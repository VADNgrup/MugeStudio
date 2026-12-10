from __future__ import annotations

import base64
import os
from typing import Any

import httpx

from app.providers.base import (
    GeneratedAudioResult,
    GenerationJobContext,
    HealthCheckResult,
    MusicGenerationProvider,
    ServiceRecord,
    build_enriched_prompt,
)


def _extract_base64_audio(payload: dict[str, Any]) -> tuple[bytes, str]:
    """Extract base64 audio bytes and mime type from a Gemini Interactions response."""
    outputs = payload.get("outputs") or []
    for item in outputs:
        if not isinstance(item, dict):
            continue
        mime_type = str(item.get("mime_type") or item.get("mimeType") or "")
        data = item.get("data")
        if data and mime_type.startswith("audio/"):
            return base64.b64decode(data), mime_type
        inline = item.get("inline_data") or item.get("inlineData")
        if isinstance(inline, dict) and inline.get("data"):
            inline_mime = str(inline.get("mime_type") or inline.get("mimeType") or "audio/wav")
            return base64.b64decode(inline["data"]), inline_mime
    raise RuntimeError("Gemini Lyria response did not contain audio output")


class GeminiLyriaProvider(MusicGenerationProvider):
    """Cloud adapter for Google Gemini Lyria Interactions API (API key stored in the local BE DB)."""

    provider_name = "gemini-lyria"

    def _get_api_key(self, service: ServiceRecord) -> str | None:
        value = (service.api_key or "").strip()
        return value or None

    async def check_health(self, service: ServiceRecord) -> HealthCheckResult:
        api_key = self._get_api_key(service)
        if not api_key:
            return HealthCheckResult(
                online=False,
                latency_ms=None,
                message="API key is not set. Enter it in the AI Services settings.",
            )
        return HealthCheckResult(
            online=True,
            latency_ms=1,
            message="Gemini Lyria API key is configured",
        )

    async def generate(self, ctx: GenerationJobContext) -> GeneratedAudioResult:
        api_key = self._get_api_key(ctx.service)
        if not api_key:
            raise RuntimeError("Gemini Lyria API key is not configured for this AI service")

        endpoint = (
            ctx.service.base_url
            or "https://generativelanguage.googleapis.com/v1beta/interactions"
        )
        model = ctx.service.model or "lyria-3.5"
        enriched_prompt = build_enriched_prompt(ctx.prompt, ctx.settings)

        async with httpx.AsyncClient(timeout=120.0) as client:
            res = await client.post(
                endpoint,
                headers={
                    "x-goog-api-key": api_key,
                    "Api-Revision": "2026-05-20",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "input": enriched_prompt,
                    "response_format": {"type": "audio"},
                },
            )
            res.raise_for_status()
            audio_bytes, mime_type = _extract_base64_audio(res.json())

        ext = "mp3" if "mpeg" in mime_type or "mp3" in mime_type else "wav"
        rel_path = f"projects/{ctx.project_id}/{ctx.generation_id}.{ext}"
        tmp_path = ctx.audio_dir / "tmp" / f"{ctx.generation_id}.{ext}.part"
        final_path = ctx.audio_dir / "projects" / ctx.project_id / f"{ctx.generation_id}.{ext}"
        tmp_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.parent.mkdir(parents=True, exist_ok=True)

        tmp_path.write_bytes(audio_bytes)
        os.replace(tmp_path, final_path)

        return GeneratedAudioResult(
            asset_id=None,
            relative_path=rel_path,
            file_name=f"{ctx.generation_id}.{ext}",
            media_type=mime_type,
            file_extension=ext,
            is_demo=False,
            duration_ms=None,
            metadata={
                "bpm": ctx.settings.get("bpm"),
                "key": ctx.settings.get("key"),
                "model": model,
                "provider": "gemini-lyria",
            },
        )
