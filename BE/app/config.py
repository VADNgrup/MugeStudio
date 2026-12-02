from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BE_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(BE_ROOT / ".env", override=False)


def _resolve_from_root(raw_path: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate.resolve()
    return (BE_ROOT / candidate).resolve()


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    cors_origin: str
    data_dir: Path
    audio_dir: Path
    db_path: Path
    template_db_path: Path
    demo_audio_source_dir: Path
    acestep_base_url: str


def load_settings() -> Settings:
    data_dir = _resolve_from_root(os.getenv("MUGE_DATA_DIR", "./data"))
    audio_dir = _resolve_from_root(
        os.getenv("MUGE_AUDIO_DIR", str(data_dir / "audio"))
    )
    db_path = _resolve_from_root(
        os.getenv("MUGE_DB_PATH", str(data_dir / "mugestudio.db"))
    )
    template_db_path = _resolve_from_root(
        os.getenv("MUGE_TEMPLATE_DB_PATH", "./db/template.db")
    )
    demo_audio_source_dir = _resolve_from_root(
        os.getenv("MUGE_DEMO_AUDIO_SOURCE_DIR", "../FE/public/demo-audio")
    )

    return Settings(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        cors_origin=os.getenv("CORS_ORIGIN", "http://localhost:3000"),
        data_dir=data_dir,
        audio_dir=audio_dir,
        db_path=db_path,
        template_db_path=template_db_path,
        demo_audio_source_dir=demo_audio_source_dir,
        acestep_base_url=os.getenv("ACESTEP_BASE_URL", "http://127.0.0.1:8001").rstrip("/"),
    )


settings = load_settings()


def resolve_safe_audio_path(relative_path: str, audio_root: Path | None = None) -> Path:
    """Resolve an audio asset relative path strictly inside audio_root."""
    cleaned = relative_path.strip()
    if not cleaned:
        raise ValueError("Invalid audio relative path: empty path")

    rel = Path(cleaned)
    if rel.is_absolute() or rel.drive:
        raise ValueError(f"Invalid audio relative path: {relative_path}")

    root = (audio_root or settings.audio_dir).resolve()
    resolved = (root / rel).resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError(f"Invalid audio relative path: {relative_path}")

    return resolved
