from __future__ import annotations

import asyncio
import os

from app.providers.base import (
    GeneratedAudioResult,
    GenerationJobContext,
    HealthCheckResult,
    MusicGenerationProvider,
    ServiceRecord,
)

_INSTRUMENT_TO_DEMO_ASSET: dict[str, tuple[str, str]] = {
    "drum": ("asset-demo-drum", "Drum loop · warm.wav"),
    "drums": ("asset-demo-drum", "Drum loop · warm.wav"),
    "percussion": ("asset-demo-drum", "Drum loop · warm.wav"),
    "bass": ("asset-demo-bass", "Bass line · deep.wav"),
    "guitar": ("asset-demo-bass", "Bass line · deep.wav"),
    "piano": ("asset-demo-piano", "Melody piano v1.wav"),
    "keys": ("asset-demo-piano", "Melody piano v1.wav"),
    "synth": ("asset-demo-piano", "Melody piano v1.wav"),
}


class DummyProvider(MusicGenerationProvider):
    """Deterministic offline provider returning bundled demo WAV assets."""

    provider_name = "dummy"

    async def check_health(self, service: ServiceRecord) -> HealthCheckResult:
        return HealthCheckResult(
            online=True,
            latency_ms=1,
            message=f"{service.name} is ready (offline demo provider)",
        )

    async def generate(self, ctx: GenerationJobContext) -> GeneratedAudioResult:
        delay = float(os.getenv("MUGE_DUMMY_DELAY_SECONDS", "0.2"))
        if delay > 0:
            await asyncio.sleep(delay)

        if "[fail]" in ctx.prompt.lower():
            raise RuntimeError("Simulated dummy generation failure ([fail] fixture triggered)")

        instrument = str(ctx.settings.get("instrument") or "piano").strip().lower()
        asset_id, file_name = _INSTRUMENT_TO_DEMO_ASSET.get(
            instrument, ("asset-demo-piano", "Melody piano v1.wav")
        )
        duration_seconds = int(ctx.settings.get("durationSeconds") or 8)

        return GeneratedAudioResult(
            asset_id=asset_id,
            relative_path=None,
            file_name=file_name,
            media_type="audio/wav",
            file_extension="wav",
            is_demo=True,
            duration_ms=duration_seconds * 1000,
            metadata={
                "durationSeconds": duration_seconds,
                "bpm": ctx.settings.get("bpm"),
                "key": ctx.settings.get("key"),
                "model": ctx.service.model or "sample-library-v1",
                "provider": "dummy",
            },
        )
