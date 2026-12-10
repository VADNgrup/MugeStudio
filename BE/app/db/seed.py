from __future__ import annotations

import hashlib
import json
import sqlite3
import struct
import wave
from pathlib import Path
from typing import Any

from app.config import settings
from app.db.client import immediate_transaction


def inspect_wav_file(file_path: Path, peak_count: int = 36) -> dict[str, Any]:
    """Read real WAV metadata (size, sha256, duration, sample rate, channels, peaks)."""
    if not file_path.exists():
        return {
            "size_bytes": 0,
            "sha256": "0" * 64,
            "duration_ms": 8000,
            "sample_rate_hz": 22050,
            "channels": 1,
            "waveform_peaks": [0.35] * peak_count,
        }

    raw = file_path.read_bytes()
    size_bytes = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()

    duration_ms = 8000
    sample_rate_hz = 22050
    channels = 1
    peaks: list[float] = [0.35] * peak_count

    with wave.open(str(file_path), "rb") as wf:
        channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        sample_rate_hz = wf.getframerate()
        frame_count = wf.getnframes()
        if sample_rate_hz > 0:
            duration_ms = round((frame_count / sample_rate_hz) * 1000)

        if sample_width == 2 and frame_count > 0:
            frames = wf.readframes(frame_count)
            total_samples = len(frames) // 2
            samples = struct.unpack(f"<{total_samples}h", frames)
            bucket_size = max(1, total_samples // peak_count)
            computed: list[float] = []
            for i in range(peak_count):
                start = i * bucket_size
                end = min(total_samples, start + bucket_size)
                if start >= total_samples:
                    computed.append(0.1)
                    continue
                max_amp = max(abs(s) for s in samples[start:end])
                computed.append(round(max_amp / 32768.0, 3))
            peaks = computed

    return {
        "size_bytes": size_bytes,
        "sha256": sha256,
        "duration_ms": duration_ms,
        "sample_rate_hz": sample_rate_hz,
        "channels": channels,
        "waveform_peaks": peaks,
    }


def seed_database(
    conn: sqlite3.Connection,
    demo_audio_source_dir: Path | None = None,
) -> None:
    """Insert deterministic initial seed data matching FE/fake-data/seed.ts."""
    demo_dir = demo_audio_source_dir or settings.demo_audio_source_dir

    piano_meta = inspect_wav_file(demo_dir / "kyoto-piano-sketch.wav")
    drum_meta = inspect_wav_file(demo_dir / "warm-drum-loop.wav")
    bass_meta = inspect_wav_file(demo_dir / "deep-bass-loop.wav")

    with immediate_transaction(conn):
        # 1. AI Services (dummy default + real local/cloud service definitions; no API keys in template)
        conn.executemany(
            """
            INSERT OR IGNORE INTO ai_services (
                id, name, provider, deployment, base_url, model,
                enabled, is_default, connection_status, api_key,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "dummy-audio",
                    "Dummy Audio Service",
                    "dummy",
                    "local",
                    None,
                    "sample-library-v1",
                    1,
                    1,
                    "online",
                    None,
                    "2026-11-24T08:00:00.000Z",
                    "2026-11-24T08:00:00.000Z",
                ),
                (
                    "ace-step-local",
                    "ACE-Step 1.5 · Ubuntu",
                    "ace-step",
                    "local",
                    "http://127.0.0.1:8001",
                    "acestep-v15-turbo",
                    1,
                    0,
                    "unknown",
                    None,
                    "2026-11-24T08:00:00.000Z",
                    "2026-11-24T08:00:00.000Z",
                ),
                (
                    "gemini-lyria-cloud",
                    "Gemini · Lyria 3.5",
                    "gemini-lyria",
                    "cloud",
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    "lyria-3.5",
                    0,
                    0,
                    "unknown",
                    None,  # API key is entered via the AI Services UI and stored in the runtime DB only
                    "2026-11-24T08:00:00.000Z",
                    "2026-11-24T08:00:00.000Z",
                ),
            ],
        )

        # 2. Initial demo project
        conn.execute(
            """
            INSERT OR IGNORE INTO projects (
                id, name, description, detail, mood, color, icon, owner,
                bpm, musical_key, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "midnight-in-kyoto",
                "Midnight in Kyoto",
                "A little late-night magic, one layer at a time.",
                "Demo project · ready to edit",
                "Dream pop",
                "project-lilac",
                "✳",
                "Duc Anh",
                96.0,
                "C minor",
                "In progress",
                "2026-11-08T01:14:00.000Z",
                "2026-11-24T08:04:00.000Z",
            ),
        )

        # 3. Tracks
        conn.executemany(
            """
            INSERT OR IGNORE INTO tracks (
                id, project_id, name, kind, color, sort_order, volume, muted, solo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("melody", "midnight-in-kyoto", "Melody", "instrument", "blue", 0, 82.0, 0, 0, "2026-11-08T01:14:00.000Z"),
                ("drums", "midnight-in-kyoto", "Drums", "instrument", "green", 1, 76.0, 0, 0, "2026-11-08T01:14:00.000Z"),
                ("bass", "midnight-in-kyoto", "Bass line", "instrument", "purple", 2, 68.0, 0, 0, "2026-11-08T01:14:00.000Z"),
            ],
        )

        # 4. Shared demo audio assets (stored on local filesystem under data/audio/demo/)
        conn.executemany(
            """
            INSERT OR IGNORE INTO audio_assets (
                id, project_id, name, file_name, relative_path, media_type, file_extension,
                size_bytes, sha256, duration_ms, sample_rate_hz, channels,
                waveform_peaks_json, source_kind, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "asset-demo-piano",
                    "midnight-in-kyoto",
                    "Melody piano v1",
                    "Melody piano v1.wav",
                    "demo/kyoto-piano-sketch.wav",
                    "audio/wav",
                    "wav",
                    piano_meta["size_bytes"],
                    piano_meta["sha256"],
                    piano_meta["duration_ms"],
                    piano_meta["sample_rate_hz"],
                    piano_meta["channels"],
                    json.dumps(piano_meta["waveform_peaks"]),
                    "demo",
                    "2026-11-24T08:00:00.000Z",
                ),
                (
                    "asset-demo-drum",
                    "midnight-in-kyoto",
                    "Drum loop · warm",
                    "Drum loop · warm.wav",
                    "demo/warm-drum-loop.wav",
                    "audio/wav",
                    "wav",
                    drum_meta["size_bytes"],
                    drum_meta["sha256"],
                    drum_meta["duration_ms"],
                    drum_meta["sample_rate_hz"],
                    drum_meta["channels"],
                    json.dumps(drum_meta["waveform_peaks"]),
                    "demo",
                    "2026-11-24T08:02:00.000Z",
                ),
                (
                    "asset-demo-bass",
                    "midnight-in-kyoto",
                    "Bass line · deep",
                    "Bass line · deep.wav",
                    "demo/deep-bass-loop.wav",
                    "audio/wav",
                    "wav",
                    bass_meta["size_bytes"],
                    bass_meta["sha256"],
                    bass_meta["duration_ms"],
                    bass_meta["sample_rate_hz"],
                    bass_meta["channels"],
                    json.dumps(bass_meta["waveform_peaks"]),
                    "demo",
                    "2026-11-24T08:04:00.000Z",
                ),
            ],
        )

        # 5. Arrangement clips
        conn.executemany(
            """
            INSERT OR IGNORE INTO clips (
                id, project_id, track_id, asset_id, name, color,
                start_ms, duration_ms, volume, fade_in_ms, fade_out_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("c1", "midnight-in-kyoto", "melody", "asset-demo-piano", "Intro melody", "blue", 0, 8000, 100.0, 0, 0, "2026-11-24T08:00:00.000Z"),
                ("c2", "midnight-in-kyoto", "melody", "asset-demo-drum", "Chorus hook", "blue", 8000, 8000, 100.0, 0, 0, "2026-11-24T08:02:00.000Z"),
                ("c3", "midnight-in-kyoto", "drums", "asset-demo-drum", "Kick · 01", "green", 0, 4000, 100.0, 0, 0, "2026-11-24T08:02:00.000Z"),
                ("c4", "midnight-in-kyoto", "drums", "asset-demo-drum", "Snare · 02", "green", 4000, 4000, 100.0, 0, 0, "2026-11-24T08:02:00.000Z"),
                ("c5", "midnight-in-kyoto", "drums", "asset-demo-drum", "Kick · 01", "green", 8000, 4000, 100.0, 0, 0, "2026-11-24T08:02:00.000Z"),
                ("c6", "midnight-in-kyoto", "bass", "asset-demo-bass", "Bass loop", "purple", 0, 8000, 100.0, 0, 0, "2026-11-24T08:04:00.000Z"),
            ],
        )

        # 6. Initial demo generation history
        conn.executemany(
            """
            INSERT OR IGNORE INTO generations (
                id, project_id, service_id, version_no, mode, status, clip_name,
                prompt, settings_json, input_snapshot_json, provider_task_id,
                result_asset_id, result_metadata_json, is_demo,
                created_at, started_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "gen-demo-1",
                    "midnight-in-kyoto",
                    "dummy-audio",
                    1,
                    "prompt",
                    "succeeded",
                    "Intro melody",
                    "Soft piano motif for a quiet Kyoto night",
                    json.dumps({
                        "prompt": "Soft piano motif for a quiet Kyoto night",
                        "instrument": "Piano",
                        "mood": "Cinematic",
                        "bpm": 82,
                        "key": "C minor",
                        "durationSeconds": 8,
                        "effects": ["Reverb"],
                        "negativePrompt": "vocals",
                    }),
                    json.dumps({}),
                    None,
                    "asset-demo-piano",
                    json.dumps({"durationSeconds": 8, "bpm": 82, "key": "C minor"}),
                    1,
                    "2026-11-24T08:00:00.000Z",
                    "2026-11-24T08:00:00.500Z",
                    "2026-11-24T08:00:02.000Z",
                ),
                (
                    "gen-demo-2",
                    "midnight-in-kyoto",
                    "dummy-audio",
                    2,
                    "prompt",
                    "succeeded",
                    "Chorus hook",
                    "A warm restrained drum loop for a lo-fi chorus",
                    json.dumps({
                        "prompt": "A warm restrained drum loop for a lo-fi chorus",
                        "instrument": "Drum",
                        "mood": "Lo-fi",
                        "bpm": 96,
                        "key": "C minor",
                        "durationSeconds": 8,
                        "effects": ["Tape saturation", "Reverb"],
                        "negativePrompt": "vocals",
                    }),
                    json.dumps({}),
                    None,
                    "asset-demo-drum",
                    json.dumps({"durationSeconds": 8, "bpm": 96, "key": "C minor"}),
                    1,
                    "2026-11-24T08:02:00.000Z",
                    "2026-11-24T08:02:00.500Z",
                    "2026-11-24T08:02:02.000Z",
                ),
                (
                    "gen-demo-3",
                    "midnight-in-kyoto",
                    "dummy-audio",
                    3,
                    "prompt",
                    "succeeded",
                    "Bass loop",
                    "A mellow deep bass phrase under a soft pop groove",
                    json.dumps({
                        "prompt": "A mellow deep bass phrase under a soft pop groove",
                        "instrument": "Guitar",
                        "mood": "Pop",
                        "bpm": 96,
                        "key": "C minor",
                        "durationSeconds": 8,
                        "effects": ["Chorus"],
                        "negativePrompt": "vocals",
                    }),
                    json.dumps({}),
                    None,
                    "asset-demo-bass",
                    json.dumps({"durationSeconds": 8, "bpm": 96, "key": "C minor"}),
                    1,
                    "2026-11-24T08:04:00.000Z",
                    "2026-11-24T08:04:00.500Z",
                    "2026-11-24T08:04:02.000Z",
                ),
            ],
        )

        # 7. Storage hierarchy
        conn.executemany(
            """
            INSERT OR IGNORE INTO storage_items (
                id, project_id, parent_id, asset_id, name, item_type,
                color, name_locked, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("folder-midnight", "midnight-in-kyoto", None, None, "Midnight in Kyoto", "folder", "blue", 0, "2026-11-08T01:14:00.000Z", "2026-11-11T08:00:00.000Z"),
                ("file-drum-loop", "midnight-in-kyoto", "folder-midnight", "asset-demo-drum", "Drum loop · warm.wav", "file", "green", 1, "2026-11-11T08:00:00.000Z", "2026-11-11T08:00:00.000Z"),
                ("file-melody", "midnight-in-kyoto", "folder-midnight", "asset-demo-piano", "Melody piano v1.wav", "file", "blue", 1, "2026-11-10T08:00:00.000Z", "2026-11-10T08:00:00.000Z"),
                ("file-bass", "midnight-in-kyoto", "folder-midnight", "asset-demo-bass", "Bass line · deep.wav", "file", "purple", 1, "2026-11-09T08:00:00.000Z", "2026-11-09T08:00:00.000Z"),
            ],
        )

        # 8. Project activity logs
        conn.executemany(
            """
            INSERT OR IGNORE INTO project_logs (
                id, project_id, action, detail, type, actor_name, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("log-1", "midnight-in-kyoto", "Sound generated", "Created “Chorus hook” from a text prompt", "generate", "Duc Anh", "2026-11-24T08:42:00.000Z"),
                ("log-2", "midnight-in-kyoto", "Track updated", "Adjusted Melody track volume to 82%", "edit", "Duc Anh", "2026-11-24T08:30:00.000Z"),
                ("log-3", "midnight-in-kyoto", "Sound imported", "Added “Drum loop · warm” to the arrangement", "import", "Duc Anh", "2026-11-24T07:55:00.000Z"),
                ("log-4", "midnight-in-kyoto", "Project created", "Started a new project from scratch", "create", "Duc Anh", "2026-11-08T01:14:00.000Z"),
            ],
        )
