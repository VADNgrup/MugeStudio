-- MugeStudio database schema (SQLite 3.37+ / STRICT tables)
-- Audio binaries are stored on the local filesystem under MUGE_DATA_DIR/audio/
-- and referenced by validated relative paths in audio_assets.relative_path.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    detail          TEXT NOT NULL DEFAULT '',
    mood            TEXT NOT NULL DEFAULT '',
    color           TEXT NOT NULL DEFAULT 'project-lilac',
    icon            TEXT NOT NULL DEFAULT '✳',
    owner           TEXT NOT NULL DEFAULT 'Local user',
    bpm             REAL CHECK (bpm IS NULL OR bpm > 0),
    musical_key     TEXT,
    status          TEXT NOT NULL DEFAULT 'Draft'
                    CHECK (status IN ('Draft', 'In progress', 'Complete')),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE IF NOT EXISTS tracks (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'audio'
                    CHECK (kind IN ('instrument', 'audio')),
    color           TEXT NOT NULL DEFAULT 'blue',
    sort_order      INTEGER NOT NULL DEFAULT 0,
    volume          REAL NOT NULL DEFAULT 100
                    CHECK (volume >= 0 AND volume <= 100),
    muted           INTEGER NOT NULL DEFAULT 0 CHECK (muted IN (0, 1)),
    solo            INTEGER NOT NULL DEFAULT 0 CHECK (solo IN (0, 1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (project_id, id)
) STRICT;

-- Metadata for audio files stored on local filesystem (relative to audio root).
CREATE TABLE IF NOT EXISTS audio_assets (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT REFERENCES projects(id) ON DELETE SET NULL,
    name                TEXT NOT NULL,
    file_name           TEXT NOT NULL,
    relative_path       TEXT NOT NULL,
    media_type          TEXT NOT NULL,
    file_extension      TEXT NOT NULL,
    size_bytes          INTEGER NOT NULL CHECK (size_bytes >= 0),
    sha256              TEXT NOT NULL CHECK (length(sha256) = 64),
    duration_ms         INTEGER CHECK (duration_ms IS NULL OR duration_ms >= 0),
    sample_rate_hz      INTEGER CHECK (sample_rate_hz IS NULL OR sample_rate_hz > 0),
    channels            INTEGER CHECK (channels IS NULL OR channels > 0),
    waveform_peaks_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(waveform_peaks_json)),
    source_kind         TEXT NOT NULL
                        CHECK (source_kind IN ('demo', 'upload', 'generation', 'export')),
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE IF NOT EXISTS clips (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    track_id        TEXT NOT NULL,
    asset_id        TEXT NOT NULL REFERENCES audio_assets(id) ON DELETE RESTRICT,
    name            TEXT NOT NULL,
    color           TEXT NOT NULL DEFAULT 'blue',
    start_ms        INTEGER NOT NULL CHECK (start_ms >= 0),
    duration_ms     INTEGER NOT NULL CHECK (duration_ms > 0),
    volume          REAL CHECK (volume IS NULL OR (volume >= 0 AND volume <= 100)),
    fade_in_ms      INTEGER NOT NULL DEFAULT 0 CHECK (fade_in_ms >= 0),
    fade_out_ms     INTEGER NOT NULL DEFAULT 0 CHECK (fade_out_ms >= 0),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (project_id, track_id) REFERENCES tracks(project_id, id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS ai_services (
    id                TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    provider          TEXT NOT NULL CHECK (provider IN ('dummy', 'ace-step', 'gemini-lyria', 'custom')),
    deployment        TEXT NOT NULL CHECK (deployment IN ('local', 'cloud')),
    base_url          TEXT,
    model             TEXT,
    enabled           INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    is_default        INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    connection_status TEXT NOT NULL DEFAULT 'unknown'
                      CHECK (connection_status IN ('unknown', 'online', 'offline')),
    last_checked_at   TEXT,
    -- Cloud AI API key stored in the local DB file (local single-user app).
    -- Write-only via API: never returned to the FE (only hasSecret: boolean).
    api_key           TEXT,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_services_single_default
    ON ai_services (is_default) WHERE is_default = 1;

CREATE TABLE IF NOT EXISTS generations (
    id                   TEXT PRIMARY KEY,
    project_id           TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    service_id           TEXT NOT NULL REFERENCES ai_services(id) ON DELETE RESTRICT,
    version_no           INTEGER NOT NULL CHECK (version_no > 0),
    mode                 TEXT NOT NULL CHECK (mode IN ('prompt', 'reference', 'humming')),
    status               TEXT NOT NULL DEFAULT 'queued'
                         CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'canceled')),
    clip_name            TEXT NOT NULL DEFAULT '',
    prompt               TEXT NOT NULL,
    settings_json        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings_json)),
    input_snapshot_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(input_snapshot_json)),
    provider_task_id     TEXT,
    error_code           TEXT,
    error_message        TEXT,
    result_asset_id      TEXT REFERENCES audio_assets(id) ON DELETE SET NULL,
    result_metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(result_metadata_json)),
    is_demo              INTEGER NOT NULL DEFAULT 1 CHECK (is_demo IN (0, 1)),
    created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    started_at           TEXT,
    finished_at          TEXT,
    UNIQUE (project_id, version_no),
    CHECK (
        (status IN ('queued', 'running') AND finished_at IS NULL)
        OR status IN ('succeeded', 'failed', 'canceled')
    )
) STRICT;

CREATE TABLE IF NOT EXISTS generation_inputs (
    generation_id       TEXT NOT NULL REFERENCES generations(id) ON DELETE CASCADE,
    asset_id            TEXT NOT NULL REFERENCES audio_assets(id) ON DELETE RESTRICT,
    clip_id             TEXT REFERENCES clips(id) ON DELETE SET NULL,
    track_name_snapshot TEXT,
    file_name_snapshot  TEXT NOT NULL,
    PRIMARY KEY (generation_id, asset_id)
) STRICT;

CREATE TABLE IF NOT EXISTS storage_items (
    id              TEXT PRIMARY KEY,
    project_id      TEXT REFERENCES projects(id) ON DELETE SET NULL,
    parent_id       TEXT REFERENCES storage_items(id) ON DELETE CASCADE,
    asset_id        TEXT REFERENCES audio_assets(id) ON DELETE SET NULL,
    name            TEXT NOT NULL,
    item_type       TEXT NOT NULL CHECK (item_type IN ('folder', 'file')),
    color           TEXT NOT NULL DEFAULT 'blue',
    name_locked     INTEGER NOT NULL DEFAULT 0 CHECK (name_locked IN (0, 1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (
        (item_type = 'folder' AND asset_id IS NULL)
        OR item_type = 'file'
    )
) STRICT;

CREATE TABLE IF NOT EXISTS project_logs (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    action          TEXT NOT NULL,
    detail          TEXT NOT NULL DEFAULT '',
    type            TEXT NOT NULL CHECK (type IN ('create', 'edit', 'generate', 'import', 'export')),
    actor_name      TEXT NOT NULL DEFAULT 'Local user',
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE INDEX IF NOT EXISTS idx_tracks_project_sort
    ON tracks (project_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_clips_project_track
    ON clips (project_id, track_id);
CREATE INDEX IF NOT EXISTS idx_audio_assets_project_created
    ON audio_assets (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_generations_project_created
    ON generations (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_generations_status_created
    ON generations (status, created_at);
CREATE INDEX IF NOT EXISTS idx_storage_items_parent
    ON storage_items (parent_id);
CREATE INDEX IF NOT EXISTS idx_project_logs_project_created
    ON project_logs (project_id, created_at DESC);
