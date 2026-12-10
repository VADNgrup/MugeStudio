from __future__ import annotations

import shutil
from pathlib import Path

from app.config import Settings, settings
from app.db.client import apply_schema, get_connection, migrate_schema
from app.db.seed import seed_database


def _remove_sqlite_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        target = Path(f"{db_path}{suffix}")
        if target.exists():
            target.unlink()


def sync_demo_audio_files(source_dir: Path, audio_dir: Path) -> list[Path]:
    """Copy bundled demo WAV files into data/audio/demo/ if not yet present."""
    demo_target_dir = audio_dir / "demo"
    demo_target_dir.mkdir(parents=True, exist_ok=True)
    copied: list[Path] = []

    if not source_dir.exists():
        return copied

    for wav_file in sorted(source_dir.glob("*.wav")):
        dest = demo_target_dir / wav_file.name
        if not dest.exists():
            shutil.copy2(wav_file, dest)
            copied.append(dest)
    return copied


def build_template_db(
    template_path: Path | None = None,
    demo_audio_source_dir: Path | None = None,
) -> Path:
    """Build a clean, single-file, Git-ready SQLite template database."""
    target = (template_path or settings.template_db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    _remove_sqlite_files(target)

    conn = get_connection(target, enable_wal=False)
    try:
        apply_schema(conn)
        seed_database(conn, demo_audio_source_dir=demo_audio_source_dir)
        # Compact into a single file without WAL sidecars for clean Git commits.
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("VACUUM;")
    finally:
        conn.close()

    return target


def ensure_runtime_storage(cfg: Settings | None = None) -> Path:
    """Ensure data directories, demo audio, and runtime mugestudio.db are ready."""
    active = cfg or settings
    active.data_dir.mkdir(parents=True, exist_ok=True)
    (active.audio_dir / "demo").mkdir(parents=True, exist_ok=True)
    (active.audio_dir / "projects").mkdir(parents=True, exist_ok=True)
    (active.audio_dir / "tmp").mkdir(parents=True, exist_ok=True)

    sync_demo_audio_files(active.demo_audio_source_dir, active.audio_dir)

    if not active.db_path.exists():
        active.db_path.parent.mkdir(parents=True, exist_ok=True)
        if active.template_db_path.exists():
            shutil.copy2(active.template_db_path, active.db_path)
        else:
            conn = get_connection(active.db_path, enable_wal=True)
            try:
                apply_schema(conn)
                seed_database(conn, demo_audio_source_dir=active.demo_audio_source_dir)
            finally:
                conn.close()
            return active.db_path

    # Verify connection, enable WAL mode, and migrate older runtime DBs in place
    conn = get_connection(active.db_path, enable_wal=True)
    try:
        migrate_schema(conn)
    finally:
        conn.close()
    return active.db_path


def reset_runtime_db(cfg: Settings | None = None) -> Path:
    """Delete runtime database and recreate it cleanly from template.db."""
    active = cfg or settings
    _remove_sqlite_files(active.db_path)
    return ensure_runtime_storage(active)
