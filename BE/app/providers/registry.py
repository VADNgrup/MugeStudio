from __future__ import annotations

from app.providers.ace_step import AceStepProvider
from app.providers.base import MusicGenerationProvider
from app.providers.dummy import DummyProvider
from app.providers.gemini_lyria import GeminiLyriaProvider

_PROVIDERS: dict[str, MusicGenerationProvider] = {
    "dummy": DummyProvider(),
    "ace-step": AceStepProvider(),
    "gemini-lyria": GeminiLyriaProvider(),
    # Custom endpoints follow the ACE-Step-compatible HTTP adapter by default.
    "custom": AceStepProvider(),
}


def get_provider(provider_name: str) -> MusicGenerationProvider:
    provider = _PROVIDERS.get(provider_name)
    if provider is None:
        raise ValueError(f"Unsupported AI provider: {provider_name}")
    return provider
