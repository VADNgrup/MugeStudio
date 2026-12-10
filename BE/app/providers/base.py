from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ServiceRecord:
    id: str
    name: str
    provider: str
    deployment: str
    base_url: str | None
    model: str | None
    enabled: bool
    is_default: bool
    connection_status: str
    last_checked_at: str | None
    # Cloud API key loaded from the local DB. repr=False keeps it out of logs/tracebacks.
    api_key: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class HealthCheckResult:
    online: bool
    latency_ms: int | None
    message: str


@dataclass(frozen=True)
class GenerationJobContext:
    generation_id: str
    project_id: str
    service: ServiceRecord
    mode: str
    prompt: str
    settings: dict[str, Any]
    audio_dir: Path
    on_provider_task_id: Callable[[str], None] | None = None


@dataclass(frozen=True)
class GeneratedAudioResult:
    file_name: str
    media_type: str
    file_extension: str
    is_demo: bool
    asset_id: str | None = None
    relative_path: str | None = None
    duration_ms: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def build_enriched_prompt(prompt: str, settings: dict[str, Any]) -> str:
    """Combine user prompt and structured studio settings into a provider prompt."""
    parts = [prompt.strip()]
    instrument = settings.get("instrument")
    mood = settings.get("mood")
    bpm = settings.get("bpm")
    musical_key = settings.get("key")
    effects = settings.get("effects") or []
    negative = settings.get("negativePrompt")

    if instrument:
        parts.append(f"Instrument: {instrument}")
    if mood:
        parts.append(f"Mood: {mood}")
    if bpm:
        parts.append(f"Tempo: {bpm} BPM")
    if musical_key:
        parts.append(f"Key: {musical_key}")
    if effects:
        parts.append(f"Effects: {', '.join(str(e) for e in effects)}")
    if negative:
        parts.append(f"Avoid: {negative}")

    return ". ".join(p for p in parts if p)


class MusicGenerationProvider(ABC):
    provider_name: str

    @abstractmethod
    async def check_health(self, service: ServiceRecord) -> HealthCheckResult:
        """Check whether the configured AI service is reachable/ready."""

    @abstractmethod
    async def generate(self, ctx: GenerationJobContext) -> GeneratedAudioResult:
        """Generate an audio clip and return either an existing asset_id or saved relative_path."""
