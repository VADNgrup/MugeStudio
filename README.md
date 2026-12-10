# MugeStudio

**MugeStudio** is a personal AI-assisted music creation studio that lets you configure local or cloud AI music providers, generate audio clips asynchronously from musical prompts and parameters, manage stored audio assets, and arrange clips on a multi-track timeline.

---

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [Music Generation Flow](#2-music-generation-flow)
3. [Management Flows](#3-management-flows)
4. [Folder Structure](#4-folder-structure)
5. [Quick Start (Dev Scripts)](#5-quick-start-dev-scripts)
6. [Detailed Documentation](#6-detailed-documentation)

---

## 1. System Architecture

The application runs locally with two decoupled layers:
- **Frontend (`FE/`)**: Built with **Next.js (App Router), React, and TypeScript**, providing the studio UI (Dashboard, Workspace, Generation, Multi-track Editor, Storage, AI Services Manager, Logs, and API Guide).
- **Backend (`BE/`)**: Built with **Python (FastAPI) and SQLite (`sqlite3`)**, acting as a BFF/API server that stores service configurations and cloud API keys in the local SQLite DB (keys are write-only and never returned to the browser), executes asynchronous generation jobs via a **Provider Adapter Layer**, persists metadata in SQLite, and streams local audio files with HTTP `Range` support.

```mermaid
flowchart TB
  User(["User · Browser"]) --> FE["Next.js Frontend (FE/ · :3000)"]

  subgraph Frontend ["Frontend Modules (FE/src)"]
    Pages["App Router Pages (/dashboard, /workspace, /storage, /ai-services)"]
    Editor["Multi-track Editor & Audio Preview"]
    ApiClient["API Client (FE/src/lib/api/client.ts)"]
  end

  FE --- Frontend
  ApiClient <-->|"REST API (JSON / HTTP Range)"| BE["FastAPI Backend (BE/ · :8000)"]

  subgraph Backend ["Backend Layers (BE/app)"]
    Routers["API Routers (/api/projects, /generations, /storage, /ai-services)"]
    Runner["Background Job Runner (generation_runner.py)"]
    Adapters["Provider Adapter Layer (registry.py)"]
    DB[("SQLite · BE/data/mugestudio.db")]
    FS[("Audio Storage · BE/storage/")]
  end

  BE --- Backend
  Routers --> DB
  Routers --> FS
  Routers --> Runner
  Runner --> Adapters
  Runner --> DB
  Runner --> FS

  Adapters -->|"Offline Demo"| Dummy["DummyProvider (Bundled WAV)"]
  Adapters -->|"Local GPU (:8001)"| Ace["AceStepProvider (ACE-Step 1.5)"]
  Adapters -->|"Cloud API (API key from SQLite DB)"| Gemini["GeminiLyriaProvider (Google Gemini Lyria)"]
```

---

## 2. Music Generation Flow

Music generation runs **asynchronously** so the UI stays responsive while supporting progress polling and job cancellation.

### 2.1. Sequence Diagram

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant FE as Next.js Frontend
  participant API as FastAPI Backend
  participant DB as SQLite (mugestudio.db)
  participant Job as Generation Runner
  participant AI as Provider Adapter (Dummy / ACE-Step / Gemini)
  participant Disk as Audio Storage (BE/storage/)

  U->>FE: Enter prompt, BPM, key, duration & select serviceId
  FE->>API: POST /api/projects/{projectId}/generations
  API->>DB: Insert generation record (status = queued)
  API-->>FE: 202 Accepted (generationId, pollUrl)

  par Background Execution
    Job->>DB: Update status = running
    Job->>AI: Invoke provider adapter for serviceId
    AI-->>Job: Return generated audio bytes / file
    Job->>Disk: Write audio file into BE/storage/
    Job->>Job: Extract waveformPeaks from WAV
    Job->>DB: Save asset & update status = succeeded (or failed)
  and Progress Polling
    loop Poll until terminal state
      FE->>API: GET /api/generations/{generationId}
      API->>DB: Read job status
      API-->>FE: Return status & result (when succeeded)
    end
  end

  U->>FE: Preview or open clip in Multi-track Editor
  FE->>API: GET /api/storage/files/{assetId}/content (Range header)
  API->>Disk: Read requested byte range
  API-->>FE: 206 Partial Content (Audio Stream)
```

### 2.2. Generation Job State Machine

```mermaid
stateDiagram-v2
  [*] --> queued: POST /api/projects/{id}/generations (202)
  queued --> running: generation_runner picks up job
  queued --> canceled: POST /api/generations/{id}/cancel
  running --> succeeded: Audio saved & metadata persisted
  running --> failed: Provider error / timeout / [fail] test
  running --> canceled: POST /api/generations/{id}/cancel
  succeeded --> [*]
  failed --> [*]
  canceled --> [*]
```

---

## 3. Management Flows

Studio management is organized into three domains: **AI Services**, **Projects & Editor**, and **Storage & Database**.

```mermaid
flowchart LR
  subgraph M1 ["1. AI Services Management (/ai-services)"]
    S1["Configure endpoints & models (CRUD /api/ai-services)"]
    S2["Set default service & Enable/Disable"]
    S3["Server-side health checks (SSRF-protected)"]
    S4["Store cloud API keys in local SQLite DB (write-only, hasSecret only)"]
    S1 --> S2 --> S3 --> S4
  end

  subgraph M2 ["2. Project & Timeline Management (/workspace)"]
    P1["Project list & metadata (/api/projects)"]
    P2["Generation history & .meta updates (PATCH /api/generations/{id})"]
    P3["Multi-track Editor (drag-and-drop, trim, seek playhead)"]
    P4["Activity logs (/api/projects/{id}/logs)"]
    P1 --> P2 --> P3 --> P4
  end

  subgraph M3 ["3. Storage & Database Management (/storage)"]
    D1["Template DB (BE/db/template.db · Tracked in Git)"]
    D2["Runtime DB (BE/data/mugestudio.db · Auto-copied on startup)"]
    D3["Folder & audio file tree (/api/storage)"]
    D4["HTTP Range 206 audio streaming from BE/storage/"]
    D1 --> D2 --> D3 --> D4
  end
```

### Management Summary

| Domain | Frontend Route | Primary Backend Endpoints | Notes |
| --- | --- | --- | --- |
| **AI Services** | `/ai-services` | `/api/ai-services`, `/api/ai-services/{id}/health` | Supports `dummy-audio`, `ace-step-local` (`:8001`), and `gemini-lyria-cloud`. Health checks run server-side to avoid CORS and enforce SSRF protection. |
| **Projects & Logs** | `/dashboard`, `/workspace`, `/workspace/[id]/metadata`, `/logs` | `/api/projects`, `/api/projects/{id}`, `/api/projects/{id}/logs` | Default seeded project is `midnight-in-kyoto` with 3 tracks (`melody`, `drums`, `bass`). |
| **Generation & Editor** | `/workspace/[id]/generation`, `/workspace/[id]/edit` | `/api/projects/{id}/generations`, `/api/generations/{id}` | Shares per-project clips; supports metadata editing, settings cloning, clip trimming, and multi-track playback. |
| **Storage & Audio** | `/storage` | `/api/storage`, `/api/storage/files/{assetId}/content` | Audio files are stored on disk under `BE/storage/` (not as SQLite BLOBs) for fast `Range` streaming. |

---

## 4. Folder Structure

```text
MugeStudio/
├── FE/                         # Next.js Frontend (:3000)
│   ├── src/app/                # App Router pages & fallback seed route handlers
│   ├── src/lib/components/     # StudioApp, AIServiceManager, Editor, Storage UI
│   ├── src/lib/api/            # Backend API client & endpoint definitions
│   ├── src/lib/hooks/          # State & persistence hooks
│   ├── fake-data/              # Seed data for standalone frontend mode
│   └── public/demo-audio/      # Bundled demo WAV files (drum, piano, bass)
├── BE/                         # FastAPI Backend (:8000)
│   ├── app/
│   │   ├── main.py             # FastAPI entrypoint, CORS, lifespan startup
│   │   ├── config.py           # Environment & path-traversal config
│   │   ├── routers/            # ai_services, generations, storage, projects
│   │   ├── providers/          # base, dummy, ace_step, gemini_lyria, registry
│   │   ├── services/           # generation_runner.py (background job runner)
│   │   └── db/                 # client, seed, bootstrap, build_template
│   ├── db/template.db          # Pre-seeded SQLite template DB (tracked in Git)
│   ├── data/                   # Runtime SQLite DB (ignored by Git)
│   ├── storage/                # Audio file storage root (README.md tracked; audio ignored)
│   └── tests/                  # Pytest suite
├── scripts/                    # Dev helper scripts (.sh with auto-reload)
└── .docs/                      # Architecture & database schema docs
```

---

## 5. Quick Start (Dev Scripts)

You can launch both Backend (`:8000`, `--reload`) and Frontend (`:3000`, Next.js HMR) with the scripts in `scripts/`:

```bash
# Run both Backend and Frontend together in dev mode (with auto-reload)
./scripts/dev.sh

# Or run them individually in separate terminals:
./scripts/dev-be.sh
./scripts/dev-fe.sh
```

- **Frontend**: `http://localhost:3000`
- **Backend Health**: `http://127.0.0.1:8000/api/health`
- **Backend Swagger UI**: `http://127.0.0.1:8000/docs`

---

## 6. Detailed Documentation

- **Frontend README**: [FE/readme.md](./FE/readme.md)
- **Backend README**: [BE/readme.md](./BE/readme.md)
- **Backend Storage README**: [BE/storage/README.md](./BE/storage/README.md)
- **Frontend API Reference**: [FE/API_REFERENCE.md](./FE/API_REFERENCE.md)
- **Architecture Notes**: [.docs/architecture.md](./.docs/architecture.md)
