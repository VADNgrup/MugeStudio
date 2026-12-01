-- MugeStudio database schema (PostgreSQL)
-- Scope: dummy-generation API MVP with all deliverables stored in the database.
-- Audio/file bytes are stored in BYTEA; keep a configurable API upload limit.

BEGIN;

CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    bpm             NUMERIC(6, 2),
    musical_key     TEXT,
    status          TEXT NOT NULL DEFAULT 'Draft'
                    CHECK (status IN ('Draft', 'In progress', 'Complete')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (bpm IS NULL OR bpm > 0)
);

CREATE TABLE IF NOT EXISTS tracks (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'audio'
                    CHECK (kind IN ('instrument', 'audio')),
    color           TEXT NOT NULL DEFAULT 'blue',
    sort_order      INTEGER NOT NULL DEFAULT 0,
    volume          NUMERIC(5, 2) NOT NULL DEFAULT 100
                    CHECK (volume >= 0 AND volume <= 100),
    muted           BOOLEAN NOT NULL DEFAULT FALSE,
    solo            BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (project_id, id)
);

-- Stores every audio or other generated deliverable as raw bytes.
-- Examples: audio/wav, audio/mpeg, audio/midi, application/json.
CREATE TABLE IF NOT EXISTS artifacts (
    id              TEXT PRIMARY KEY,
    project_id      TEXT REFERENCES projects(id) ON DELETE SET NULL,
    file_name       TEXT NOT NULL,
    media_type      TEXT NOT NULL,
    file_extension  TEXT NOT NULL,
    size_bytes      BIGINT NOT NULL CHECK (size_bytes >= 0),
    content         BYTEA NOT NULL,
    sha256          CHAR(64) NOT NULL,
    duration_ms     BIGINT CHECK (duration_ms IS NULL OR duration_ms >= 0),
    sample_rate_hz  INTEGER CHECK (sample_rate_hz IS NULL OR sample_rate_hz > 0),
    channels        SMALLINT CHECK (channels IS NULL OR channels > 0),
    source_kind     TEXT NOT NULL
                    CHECK (source_kind IN ('demo', 'upload', 'generation', 'export')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (octet_length(content) = size_bytes)
);

CREATE TABLE IF NOT EXISTS clips (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    track_id        TEXT NOT NULL,
    artifact_id     TEXT NOT NULL REFERENCES artifacts(id) ON DELETE RESTRICT,
    name            TEXT NOT NULL,
    start_ms        BIGINT NOT NULL CHECK (start_ms >= 0),
    duration_ms     BIGINT NOT NULL CHECK (duration_ms > 0),
    volume          NUMERIC(5, 2) CHECK (volume IS NULL OR (volume >= 0 AND volume <= 100)),
    fade_in_ms      BIGINT NOT NULL DEFAULT 0 CHECK (fade_in_ms >= 0),
    fade_out_ms     BIGINT NOT NULL DEFAULT 0 CHECK (fade_out_ms >= 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (project_id, track_id) REFERENCES tracks(project_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ai_services (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    provider        TEXT NOT NULL CHECK (provider IN ('dummy', 'ace-step', 'gemini-lyria', 'custom')),
    deployment      TEXT NOT NULL CHECK (deployment IN ('local', 'cloud')),
    base_url        TEXT,
    model           TEXT,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    is_default      BOOLEAN NOT NULL DEFAULT FALSE,
    secret_ref      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_services_single_default
    ON ai_services (is_default) WHERE is_default = TRUE;

CREATE TABLE IF NOT EXISTS generations (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    service_id          TEXT NOT NULL REFERENCES ai_services(id) ON DELETE RESTRICT,
    version_no          INTEGER NOT NULL CHECK (version_no > 0),
    mode                TEXT NOT NULL CHECK (mode IN ('prompt', 'reference', 'humming')),
    status              TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'canceled')),
    prompt              TEXT NOT NULL,
    settings            JSONB NOT NULL DEFAULT '{}'::jsonb,
    input_snapshot      JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_code          TEXT,
    error_message       TEXT,
    result_artifact_id  TEXT REFERENCES artifacts(id) ON DELETE SET NULL,
    result_metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_demo             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at          TIMESTAMPTZ,
    finished_at         TIMESTAMPTZ,
    UNIQUE (project_id, version_no),
    CHECK (
        (status IN ('queued', 'running') AND finished_at IS NULL)
        OR status IN ('succeeded', 'failed', 'canceled')
    )
);

CREATE TABLE IF NOT EXISTS generation_inputs (
    generation_id       TEXT NOT NULL REFERENCES generations(id) ON DELETE CASCADE,
    artifact_id         TEXT NOT NULL REFERENCES artifacts(id) ON DELETE RESTRICT,
    clip_id             TEXT REFERENCES clips(id) ON DELETE SET NULL,
    track_name_snapshot TEXT,
    file_name_snapshot  TEXT NOT NULL,
    PRIMARY KEY (generation_id, artifact_id)
);

CREATE TABLE IF NOT EXISTS project_logs (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    action          TEXT NOT NULL,
    detail          TEXT NOT NULL DEFAULT '',
    type            TEXT NOT NULL CHECK (type IN ('create', 'edit', 'generate', 'import', 'export')),
    actor_name      TEXT NOT NULL DEFAULT 'Local user',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tracks_project_sort
    ON tracks (project_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_clips_project_track
    ON clips (project_id, track_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_project_created
    ON artifacts (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_generations_project_created
    ON generations (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_generations_status_created
    ON generations (status, created_at);
CREATE INDEX IF NOT EXISTS idx_project_logs_project_created
    ON project_logs (project_id, created_at DESC);

-- Dummy provider seed. Real credentials must never be stored in this file.
INSERT INTO ai_services (id, name, provider, deployment, model, enabled, is_default)
VALUES ('dummy-audio', 'Dummy Audio Service', 'dummy', 'local', 'sample-library-v1', TRUE, TRUE)
ON CONFLICT (id) DO NOTHING;

COMMIT;
