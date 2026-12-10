# MugeStudio Backend (FastAPI + SQLite)

The backend API server for **MugeStudio**, an AI-assisted music creation studio.  
It is built with **Python (FastAPI)** and **SQLite** (Python's built-in `sqlite3`), designed to run locally on Windows, macOS, or Ubuntu with minimal setup.

---

## Table of Contents

1. [What This Backend Does](#1-what-this-backend-does)
2. [Architecture & Folder Structure](#2-architecture--folder-structure)
3. [Prerequisites](#3-prerequisites)
4. [Quick Start (Step-by-Step)](#4-quick-start-step-by-step)
5. [How the SQLite Database & `template.db` Work](#5-how-the-sqlite-database--templatedb-work)
6. [API Reference & Examples](#6-api-reference--examples)
7. [Connecting Real AI Providers (ACE-Step / Gemini Lyria)](#7-connecting-real-ai-providers-ace-step--gemini-lyria)
8. [Running Tests](#8-running-tests)
9. [Troubleshooting](#9-troubleshooting)

---

## 1. What This Backend Does

- **AI Service Management (`/api/ai-services`)**: Stores local/cloud AI service configurations in SQLite and runs server-side health checks (avoiding browser CORS issues; cloud API keys are stored in the local SQLite DB and never returned to the browser).
- **Asynchronous Music Generation (`/api/projects/{projectId}/generations`)**: Accepts generation requests (`202 Accepted`), runs jobs in the background (`queued -> running -> succeeded | failed`), and lets the frontend poll progress via `GET /api/generations/{generationId}`.
- **Provider Adapter Layer**: Abstracts different AI backends behind one interface:
  - `dummy` (`DummyProvider`): Offline demo provider that returns bundled WAV samples so every team member can test the full workflow without a GPU or API key.
  - `ace-step` (`AceStepProvider`): Adapter for local **ACE-Step 1.5** (`http://127.0.0.1:8001`).
  - `gemini-lyria` (`GeminiLyriaProvider`): Adapter for **Google Gemini Lyria** cloud API (reads the API key stored in the local SQLite DB, entered from the `/ai-services` UI).
- **Audio Streaming (`/api/storage/files/{assetId}/content`)**: Streams WAV/MP3 files from local disk with automatic HTTP `Range` (`206 Partial Content`) support for browser seek/preview playback.
- **Projects, Logs & Storage (`/api/projects`, `/api/storage`)**: Serves persistent project metadata, logs, and folder/file trees from SQLite.

---

## 2. Architecture & Folder Structure

```mermaid
flowchart LR
  FE["Next.js Frontend (:3000)"] --> API["FastAPI Backend (:8000)"]
  API --> DB[("SQLite (BE/data/mugestudio.db)")]
  API --> FS[("Local Audio Files (BE/data/audio/)")]
  API --> ADAPTER["Provider Adapter Layer"]
  ADAPTER -->|Offline demo| DUMMY["DummyProvider"]
  ADAPTER -->|Local GPU| ACE["ACE-Step 1.5 (:8001)"]
  ADAPTER -->|Cloud API| GEMINI["Gemini Lyria"]
```

### Folder Layout (`MugeStudio/BE/`)

```text
BE/
  .env.example              # Template for environment variables (copy to .env)
  pyproject.toml            # Python project & uv dependency configuration
  requirements.txt          # Standard pip dependency list (for non-uv users)
  uv.lock                   # Locked dependency versions for reproducible installs
  schema.sql                # SQLite DDL (STRICT tables, foreign keys, indexes)
  db/
    template.db             # Tracked in Git: clean pre-seeded SQLite template DB
  data/                     # IGNORED by Git: created automatically at startup
    mugestudio.db           # Your local runtime database (copied from template.db)
    audio/
      demo/                 # Bundled demo WAV files copied on first startup
      projects/             # Real AI-generated audio files
      tmp/                  # Temporary files during atomic audio writes
  app/
    main.py                 # FastAPI entrypoint, CORS, lifespan startup hook
    config.py               # Environment loading & path-traversal protection
    http_utils.py           # Consistent { "data": ... } / { "error": ... } responses
    db/
      client.py             # SQLite connection (PRAGMA foreign_keys=ON, WAL, BEGIN IMMEDIATE)
      seed.py               # Deterministic seed data & WAV waveform peak analyzer
      bootstrap.py          # template.db builder & startup auto-copy logic
      build_template.py     # CLI script to rebuild db/template.db
    providers/
      base.py               # Provider interface & prompt builder
      dummy.py              # Offline demo provider
      ace_step.py           # ACE-Step 1.5 REST adapter
      gemini_lyria.py       # Gemini Lyria cloud adapter
      registry.py           # Provider lookup registry
    routers/
      ai_services.py        # /api/ai-services CRUD + health check + SSRF protection
      generations.py        # /api/projects/{id}/generations & /api/generations/{id}
      storage.py            # /api/storage & Range-enabled audio streaming
      projects.py           # /api/projects, /api/projects/{id}, /logs
    services/
      generation_runner.py  # Background job runner that updates SQLite & saves audio
  tests/
    test_health.py
    test_database.py
    test_ai_services_and_generations.py
```

---

## 3. Prerequisites

- **Python 3.11 or newer** (3.12 or 3.13 recommended)
- **Option A (Recommended)**: [`uv`](https://docs.astral.sh/uv/) package manager
- **Option B**: Standard Python `venv` + `pip`

---

## 4. Quick Start (Step-by-Step)

Open a terminal and move into the `BE` directory:

```bash
cd MugeStudio/BE
```

### Step 1: Create your `.env` file (optional for dummy mode)

Copy `.env.example` to `.env`:

- **Windows (PowerShell)**:
  ```powershell
  Copy-Item .env.example .env
  ```
- **Ubuntu / macOS (Bash)**:
  ```bash
  cp .env.example .env
  ```

> **Security Note**: Never commit `.env`, `data/mugestudio.db`, or any real API keys to Git. Both are already excluded by `.gitignore`. Cloud API keys are not set in `.env`; they are entered from the `/ai-services` UI and stored in the local DB.

### Step 2: Install dependencies

- **Using `uv` (Recommended)**:
  ```bash
  uv sync
  ```
- **Using standard `venv` + `pip`**:
  - Windows (PowerShell):
    ```powershell
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    ```
  - Ubuntu / macOS (Bash):
    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    ```

### Step 3: Start the backend server

- **Using `uv`**:
  ```bash
  uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
  ```
- **Using activated `venv`**:
  ```bash
  uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
  ```

### Step 4: Verify it is running

Open these URLs in your browser:
- **Health Check**: `http://127.0.0.1:8000/api/health`
- **Interactive API Docs (Swagger UI)**: `http://127.0.0.1:8000/docs`

On first startup, the server automatically creates `BE/data/mugestudio.db` from `BE/db/template.db` and copies the bundled demo WAV files into `BE/data/audio/demo/`.

---

## 5. How the SQLite Database & `template.db` Work

### Why we separate `db/template.db` and `data/mugestudio.db`

| File | Tracked in Git? | Purpose |
| --- | --- | --- |
| `BE/db/template.db` | **Yes** | Clean, single-file (~128 KB) template database containing the schema and initial demo seed data. |
| `BE/data/mugestudio.db` | **No** (`.gitignore`) | Your local working database. Auto-copied from `template.db` on first startup so local experiments never pollute Git. |
| `BE/data/audio/` | **No** (`.gitignore`) | Local audio files stored on disk (not inside SQLite BLOBs) for fast HTTP `Range` streaming and small DB size. |

### Common Database Commands

- **Rebuild `BE/db/template.db`** (run this after editing `schema.sql` or `app/db/seed.py`):
  ```bash
  uv run python -m app.db.build_template
  ```
- **Reset your local runtime database** back to the clean template state:
  ```bash
  uv run python -c "from app.db.bootstrap import reset_runtime_db; print(reset_runtime_db())"
  ```

### Initial Seed Data Included in `template.db`

- **AI Services**:
  - `dummy-audio` (default, enabled, offline demo provider)
  - `ace-step-local` (`http://127.0.0.1:8001`, enabled)
  - `gemini-lyria-cloud` (disabled by default; enter the API key from the `/ai-services` UI)
- **Project**: `midnight-in-kyoto` with 3 tracks (`melody`, `drums`, `bass`), 3 demo audio assets, 6 timeline clips, 3 generation history entries, 4 storage items, and 4 project logs.

---

## 6. API Reference & Examples

All JSON success responses use `{ "data": ... }`.  
All JSON error responses use `{ "error": "Readable message", "errorCode": "MACHINE_CODE" }`.

### Endpoints Summary

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Backend health check (Python & SQLite versions) |
| `GET` | `/api/ai-services` | List configured AI services (never returns secrets) |
| `POST` | `/api/ai-services` | Register a new local/cloud AI service (SSRF-validated) |
| `PATCH` | `/api/ai-services/{serviceId}` | Update settings, enable/disable, or set default |
| `DELETE` | `/api/ai-services/{serviceId}` | Delete a non-default AI service |
| `POST` | `/api/ai-services/{serviceId}/health` | Run server-side health check and update connection status |
| `POST` | `/api/projects/{projectId}/generations` | Start an async generation job (`202 Accepted`) |
| `POST` | `/api/generations` | Alias for starting a generation job (`projectId` in body) |
| `GET` | `/api/projects/{projectId}/generations` | List generation history for a project |
| `GET` | `/api/generations/{generationId}` | Poll job status (`queued`, `running`, `succeeded`, `failed`, `canceled`) |
| `PATCH` | `/api/generations/{generationId}` | Update clip name, prompt, or generation settings metadata |
| `POST` | `/api/generations/{generationId}/cancel` | Cancel a queued or running job |
| `GET` | `/api/storage` | List folders and audio files |
| `GET` | `/api/storage/files/{assetId}/content` | Stream audio bytes (supports HTTP `Range` / `206 Partial Content`) |
| `GET` | `/api/projects` | List projects |
| `GET` | `/api/projects/{projectId}` | Get single project metadata |
| `GET` | `/api/projects/{projectId}/logs` | Get project activity logs |

### Example 1: Check AI Service Health

```bash
curl -X POST http://127.0.0.1:8000/api/ai-services/dummy-audio/health
```

### Example 2: Start a Generation Job (`202 Accepted`)

```bash
curl -X POST http://127.0.0.1:8000/api/projects/midnight-in-kyoto/generations \
  -H "Content-Type: application/json" \
  -d '{
    "serviceId": "dummy-audio",
    "mode": "prompt",
    "clipName": "Warm Kyoto Piano",
    "input": {
      "prompt": "Soft dreamy piano motif over a warm lo-fi beat",
      "instrument": "Piano",
      "mood": "Dreamy",
      "bpm": 96,
      "key": "C minor",
      "durationSeconds": 8,
      "effects": ["Reverb"],
      "negativePrompt": "vocals"
    }
  }'
```

Response (`202 Accepted`):

```json
{
  "data": {
    "generationId": "gen_a1b2c3d4e5f6",
    "projectId": "midnight-in-kyoto",
    "serviceId": "dummy-audio",
    "versionNo": 4,
    "status": "queued",
    "isDemo": true,
    "pollUrl": "/api/generations/gen_a1b2c3d4e5f6"
  }
}
```

### Example 3: Poll Generation Result

```bash
curl http://127.0.0.1:8000/api/generations/gen_a1b2c3d4e5f6
```

Response when finished (`200 OK`):

```json
{
  "data": {
    "generationId": "gen_a1b2c3d4e5f6",
    "projectId": "midnight-in-kyoto",
    "serviceId": "dummy-audio",
    "versionNo": 4,
    "status": "succeeded",
    "isDemo": true,
    "result": {
      "assetId": "asset-demo-piano",
      "audioUrl": "/api/storage/files/asset-demo-piano/content",
      "fileName": "Melody piano v1.wav",
      "mediaType": "audio/wav",
      "durationSeconds": 8,
      "bpm": 96,
      "key": "C minor",
      "waveformPeaks": [0.12, 0.45, "..."]
    }
  }
}
```

> **Tip (Testing Failure Handling)**: When using `dummy-audio`, include `[fail]` anywhere in `prompt` to simulate a `failed` generation job.

---

## 7. Connecting Real AI Providers (ACE-Step / Gemini Lyria)

### Local: ACE-Step 1.5

1. Start ACE-Step 1.5 locally on port `8001` (see [ACE-Step 1.5 upstream docs](https://github.com/ace-step/ACE-Step-1.5)):
   ```bash
   uv run acestep-api
   ```
2. Verify connection through MugeStudio BE:
   ```bash
   curl -X POST http://127.0.0.1:8000/api/ai-services/ace-step-local/health
   ```
3. Pass `"serviceId": "ace-step-local"` in your generation request (or set it as default via `PATCH /api/ai-services/ace-step-local`).

### Cloud: Gemini Lyria

1. Open the FE `/ai-services` page, click edit on **Gemini · Lyria 3.5**, paste your API key into the **API KEY** field, and save.
   - Or via API (the key is write-only and never returned; responses only include `hasSecret`):
   ```bash
   curl -X PATCH http://127.0.0.1:8000/api/ai-services/gemini-lyria-cloud \
     -H "Content-Type: application/json" -d '{"apiKey": "your_actual_api_key_here", "enabled": true}'
   ```
2. The key is stored in the local SQLite DB (`ai_services.api_key` in `BE/data/mugestudio.db`, Git-ignored). No server restart is needed. Check health via `POST /api/ai-services/gemini-lyria-cloud/health`.
   - To remove the key, send `{"apiKey": ""}`. `BE/db/template.db` (tracked in Git) never contains API keys.

---

## 8. Running Tests

Run the full automated test suite (health checks, SQLite constraints, `template.db` bootstrap, SSRF protection, async generation, and HTTP `Range` streaming):

```bash
uv run pytest -v
```

---

## 9. Troubleshooting

- **Port `8000` is already in use**: Start with a different port, e.g. `--port 8002`, and update `PORT` in `.env`.
- **`python` command opens Microsoft Store on Windows**: Use `uv run ...` instead, or disable the Windows App Execution Alias for `python.exe`.
- **Database looks out of sync after pulling new schema changes**: Run `reset_runtime_db()` (see Section 5) to copy the latest `db/template.db` into `data/mugestudio.db`.
- **Related docs**: [Overall Architecture](../.docs/architecture.md), [Backend Schema Proposal](../.docs/mugestudio-backend-schema-v3.en.md), [Frontend API Reference](../FE/API_REFERENCE.md).
