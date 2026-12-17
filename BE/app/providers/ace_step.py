from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.providers.base import (
    GeneratedAudioResult,
    GenerationJobContext,
    HealthCheckResult,
    MusicGenerationProvider,
    ServiceRecord,
    build_enriched_prompt,
)


class AceStepProvider(MusicGenerationProvider):
    """Adapter for local ACE-Step 1.5 REST API (default http://127.0.0.1:8001)."""

    provider_name = "ace-step"

    @staticmethod
    def _auth_headers(service: ServiceRecord) -> dict[str, str]:
        api_key = (service.api_key or "").strip()
        if not api_key:
            return {}
        return {"Authorization": f"Bearer {api_key}"}

    async def check_health(self, service: ServiceRecord) -> HealthCheckResult:
        if not service.base_url:
            return HealthCheckResult(False, None, "Base URL is not configured")

        url = f"{service.base_url.rstrip('/')}/health"
        headers = self._auth_headers(service)
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=5.0, headers=headers) as client:
                res = await client.get(url)
            latency_ms = round((time.perf_counter() - started) * 1000)
            if res.is_success:
                return HealthCheckResult(True, latency_ms, f"ACE-Step reachable ({res.status_code})")
            return HealthCheckResult(False, latency_ms, f"ACE-Step returned HTTP {res.status_code}")
        except httpx.HTTPError as exc:
            return HealthCheckResult(False, None, f"Could not reach ACE-Step: {exc}")

    async def generate(self, ctx: GenerationJobContext) -> GeneratedAudioResult:
        if not ctx.service.base_url:
            raise RuntimeError("ACE-Step base_url is not configured")

        base_url = ctx.service.base_url.rstrip("/")
        enriched_prompt = build_enriched_prompt(ctx.prompt, ctx.settings)
        duration_seconds = int(ctx.settings.get("durationSeconds") or 8)
        payload: dict[str, Any] = {
            "prompt": enriched_prompt,
            "audio_duration": duration_seconds,
            "audio_format": "wav",
        }
        if ctx.settings.get("bpm"):
            payload["bpm"] = ctx.settings["bpm"]
        if ctx.service.model:
            payload["model"] = ctx.service.model

        headers = self._auth_headers(ctx.service)
        async with httpx.AsyncClient(timeout=30.0, headers=headers) as client:
            submit_res = await client.post(f"{base_url}/release_task", json=payload)
            submit_res.raise_for_status()
            submit_body = submit_res.json()
            data = submit_body.get("data", submit_body)
            task_id = str(data.get("task_id") or "")
            if not task_id:
                raise RuntimeError("ACE-Step /release_task did not return a task_id")

            if ctx.on_provider_task_id:
                ctx.on_provider_task_id(task_id)

            audio_path: str | None = None
            deadline = time.monotonic() + float(os.getenv("MUGE_ACESTEP_TIMEOUT_SECONDS", "180"))
            while time.monotonic() < deadline:
                poll_res = await client.post(
                    f"{base_url}/query_result", json={"task_id_list": [task_id]}
                )
                poll_res.raise_for_status()
                poll_body = poll_res.json()
                entries = poll_body.get("data", [])
                entry = entries[0] if isinstance(entries, list) and entries else {}
                status = entry.get("status")

                if status == 1:
                    raw_result = entry.get("result")
                    parsed = json.loads(raw_result) if isinstance(raw_result, str) else raw_result
                    first = parsed[0] if isinstance(parsed, list) and parsed else parsed
                    if isinstance(first, dict):
                        audio_path = first.get("file") or first.get("path") or first.get("url")
                    break
                if status == 2:
                    raise RuntimeError(str(entry.get("error") or "ACE-Step generation failed"))

                await asyncio.sleep(1.5)

            if not audio_path:
                raise RuntimeError("ACE-Step generation timed out or returned no audio path")

            is_external_url = audio_path.startswith("http://") or audio_path.startswith("https://")
            download_url = (
                audio_path
                if is_external_url
                else f"{base_url}/v1/audio?path={quote(audio_path, safe='')}"
            )
            download_headers = headers if (not is_external_url or download_url.startswith(base_url)) else {}
            audio_res = await client.get(download_url, headers=download_headers, timeout=60.0)
            audio_res.raise_for_status()

        rel_path = f"projects/{ctx.project_id}/{ctx.generation_id}.wav"
        tmp_path = ctx.audio_dir / "tmp" / f"{ctx.generation_id}.wav.part"
        final_path = ctx.audio_dir / "projects" / ctx.project_id / f"{ctx.generation_id}.wav"
        tmp_path.parent.mkdir(parents=True, exist_ok=True)
        final_path.parent.mkdir(parents=True, exist_ok=True)

        tmp_path.write_bytes(audio_res.content)
        os.replace(tmp_path, final_path)

        return GeneratedAudioResult(
            asset_id=None,
            relative_path=rel_path,
            file_name=f"{ctx.generation_id}.wav",
            media_type="audio/wav",
            file_extension="wav",
            is_demo=False,
            duration_ms=duration_seconds * 1000,
            metadata={
                "durationSeconds": duration_seconds,
                "bpm": ctx.settings.get("bpm"),
                "key": ctx.settings.get("key"),
                "model": ctx.service.model,
                "provider": "ace-step",
                "providerTaskId": task_id,
            },
        )
