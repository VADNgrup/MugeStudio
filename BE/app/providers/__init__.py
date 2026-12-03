"""AI music generation provider adapters."""

from app.providers.base import (
    GeneratedAudioResult,
    GenerationJobContext,
    HealthCheckResult,
    MusicGenerationProvider,
    ServiceRecord,
    build_enriched_prompt,
)
from app.providers.registry import get_provider

__all__ = [
    "GeneratedAudioResult",
    "GenerationJobContext",
    "HealthCheckResult",
    "MusicGenerationProvider",
    "ServiceRecord",
    "build_enriched_prompt",
    "get_provider",
]
