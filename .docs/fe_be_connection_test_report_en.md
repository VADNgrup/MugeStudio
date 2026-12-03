# MugeStudio Frontend–Backend Connection Test Report (Team Edition)

- **Date**: 2026-12-03
- **Target Branch / Commit**: `connect/fe-be` (`f17aa54 connect FE to BE`)
- **Ground Rule**: **No source code or configuration files were modified during this test.** This report documents the current integration quality, confirmed defects, unconnected areas, and the recommended next-step roadmap for team-wide sharing.

---

## 1. Test Team Structure (Multi-Member Setup)

| Role | Assignee | Scope & Executed Work |
| --- | --- | --- |
| **Test Leader** | Leader | Designed the test plan and checklist, executed live probes against running FE/BE servers, consolidated results across testers, prioritized defects, and authored the action plan |
| **Tester A** | API, CORS & Contract Tester | Verified all 17 BE endpoints on an isolated port (`127.0.0.1:8011`) with a temporary SQLite DB, covering CORS (`localhost:3000` / `127.0.0.1:3000`), SSRF protection, async generation, HTTP `Range` audio streaming, and error responses (`400`/`409`/`422`) |
| **Tester B** | Build Quality & Smoke Tester | Executed FE TypeScript type checking (`npm run typecheck`), BE automated tests (`pytest`), and independent cross-checks of 8 core API endpoints and CORS preflight on an isolated BE instance (`127.0.0.1:18765`) |
| **Tester C** | Code Contract, Config & Script Auditor | Audited FE/BE source files, TypeScript types, `.env.example` files, `scripts/dev*.sh`, and `README.md` on `connect/fe-be` to pinpoint exact file paths and line numbers requiring changes |

---

## 2. Test Execution Method

### 2-1. Target Environment & Startup Commands
- **Backend (FastAPI + SQLite)**
  - Directory: `BE/`
  - Command: `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000`
  - Health Check URL: `http://127.0.0.1:8000/api/health`
- **Frontend (Next.js 15)**
  - Directory: `FE/`
  - Command: `npm run dev` (`http://localhost:3000`)
  - API Base URL: Defaults to `http://127.0.0.1:8000` in `FE/src/lib/api/endpoints.ts:2` when `FE/.env.local` is not set

### 2-2. Execution Procedure
1. **BE API, Contract & CORS Testing (Tester A)**: Started BE on an isolated port (`8011`) with a temporary DB so existing data remained untouched; ran a Python (`httpx`) test script covering all 17 endpoints, CORS preflight, SSRF checks, async generation, HTTP `Range` (`206 Partial Content`), and error paths.
2. **Quality Gate & Cross-Check (Tester B)**: Ran `npm run typecheck` on `FE/` and `uv run pytest -v` on `BE/`, plus an independent Python probe against port `18765` for core endpoints and CORS behavior.
3. **FE↔BE Code Contract & Script Audit (Tester C)**: Cross-checked `client.ts`, `endpoints.ts`, `AIServiceManager.tsx`, `StudioApp.tsx`, `use-studio-data.ts`, `next.config.ts`, `scripts/dev*.sh`, and `README.md` against BE routers and config.
4. **Leader Consolidation**: Verified zero code modifications during testing and compiled all 24 test items (T-01 through T-24) along with a phased action plan.

### 2-3. Evaluation Criteria
- **PASS**: Works and integrates as expected; no changes required.
- **FAIL (Fix Required)**: Live runtime error (`404`/`422`/CORS block/typecheck error), contract mismatch causing incorrect UI behavior, broken cross-OS dev scripts, or unconnected FE features relying solely on `localStorage`/static seed data.
- **WARN (Review / Recommended Fix)**: Happy path works, but config divergence or swallowed errors create integration risks.

---

## 3. Connection Test Checklist & Results

### 3-1. Build Quality, Environment, Proxy, CORS & Dev Scripts

| ID | Category | Check Item | Assignee | Expected Result | Result | Required Changes (File, Line & Details) |
| --- | --- | --- | --- | --- | --- | --- |
| **T-01** | Health Check | BE `GET /health` and `GET /api/health` return healthy responses | Tester A / B | HTTP `200`, `{"data": {"status": "ok", ...}}` | **PASS** | None required (both returned `200 OK`, Python 3.12.15 / SQLite 3.53.1). Note: FE `studioApi.getHealth` (`FE/src/lib/api/client.ts:78`) is currently unused. |
| **T-02** | CORS (`localhost`) | `OPTIONS` / `GET` from `Origin: http://localhost:3000` are permitted | Tester A / B | `Access-Control-Allow-Origin: http://localhost:3000` | **PASS** | None required (`OPTIONS`/`GET` returned `200 OK` with expected allow/expose headers). |
| **T-03** | CORS (`127.0.0.1`) | CORS behavior when accessing from `Origin: http://127.0.0.1:3000` | Tester A / B / C | Allowed | **FAIL (Fix Required)** | Live test returned **`400 Disallowed CORS origin`** on `OPTIONS` and no `Access-Control-Allow-Origin` on `GET`.<br>• `BE/app/config.py:24, 51`: Change single-string `cors_origin` to support comma-separated multiple origins (e.g., `http://localhost:3000,http://127.0.0.1:3000`).<br>• `BE/app/main.py:47-59`: Pass parsed origin list to `allow_origins`.<br>• `BE/.env.example:4`: Update example for multi-origin format. |
| **T-04** | FE→BE Proxy & Relative Audio URLs | `/api/*` proxy setup and resolution of relative audio URLs (`/api/storage/files/{id}/content`) | Leader / Tester C | Reaches BE instead of 404 | **FAIL (Fix Required)** | `FE/next.config.ts:3-5` has no `rewrites`, so relative paths returned by BE hit `:3000` and return **`404`**.<br>• `FE/src/lib/api/endpoints.ts:5-9`: Add a helper (e.g., `resolveMediaUrl`) that prefixes `API_BASE_URL` only for `/api/` paths (preserving `/demo-audio/*.wav` and `data:` URLs).<br>• `FE/src/lib/components/StudioApp.tsx:505, 605, 609, 631`, `FE/src/lib/storage/files.ts:48-49`: Resolve `audioUrl` before `new Audio()` / `fetch()`.<br>• (If using proxy mode) Add `rewrites()` in `FE/next.config.ts:3-5` after removing legacy demo routes (T-22). |
| **T-05** | Environment Config Consistency | Alignment across `FE/.env.example`, `BE/.env.example`, and `BE/app/config.py` | Tester B / C | `.env.example` matches code defaults | **WARN (Review)** | • `BE/.env.example:8` sets `MUGE_AUDIO_DIR=./storage`, while `BE/app/config.py:34-37` defaults to `./data/audio` → unify (recommended: `./data/audio`).<br>• Host mismatch between `FE/.env.example:2` (`127.0.0.1`) and `BE/.env.example:4` (`localhost`). |
| **T-23** | Build & Automated Test Gate | FE TypeScript typecheck (`npm run typecheck`) and BE tests (`pytest`) | Tester B | Zero errors / all tests pass | **FAIL (Fix Required)** | • **BE `pytest`**: **PASS** (`8 passed, 0 failed` in 1.70s).<br>• **FE `typecheck`**: **FAIL (6 TypeScript errors)**:<br>  - `FE/src/lib/components/StudioApp.tsx:896` (`TS2345`, `TS7006`): functional updater and implicit `any` on `setPrompt((current) => ...)`.<br>  - `FE/src/lib/components/StudioApp.tsx:1210` (`TS2322`): `Uint8Array<ArrayBufferLike>` incompatible with `BlobPart`.<br>  - `FE/src/lib/storage/files.ts:115` (`TS2322` ×3): same `BlobPart` incompatibility in `new Blob([...])`. |
| **T-24** | Dev Startup Scripts | Cross-platform usability of `scripts/dev.sh`, `dev-be.sh`, `dev-fe.sh` | Tester C | Clean start/stop on Windows, macOS & Linux | **FAIL (Fix Required)** | • `scripts/dev.sh`, `dev-be.sh`, `dev-fe.sh`: Stored with **CRLF** line endings and git mode `100644` (non-executable) → causes `Permission denied` / `bad interpreter` on macOS/Linux/WSL. Convert to **LF** and set executable (`100755`).<br>• `scripts/dev-be.sh:21-22`: Hardcodes `.venv/bin/uvicorn` (breaks Windows `.venv/Scripts/uvicorn.exe`) and L9-15 ignores `HOST`/`PORT` set in `BE/.env`.<br>• `scripts/dev.sh:10-14`: `kill "$pid"` does not terminate child process trees (`uvicorn --reload` / `next dev`), leaving ports `:8000`/`:3000` occupied. |

### 3-2. AI Services Management (`/ai-services` ↔ `/api/ai-services`)

| ID | Category | Check Item | Assignee | Expected Result | Result | Required Changes (File, Line & Details) |
| --- | --- | --- | --- | --- | --- | --- |
| **T-06** | List AI Services | FE fetches `GET /api/ai-services` on mount and renders 3 seeded services | Tester A / C | `200 OK`, 3 services synced | **PASS** | None required (BE `200 OK`, 3 items; FE `StudioApp.tsx:211` connected). Note: consider surfacing offline warning instead of silent `.catch(() => {})` at `StudioApp.tsx:222-224`. |
| **T-07** | Create AI Service | `POST /api/ai-services` (`201`) persists to SQLite | Tester A / C | `201 Created`, 400 errors surfaced | **WARN (Review)** | BE returns `201 Created` properly. `FE/src/lib/components/AIServiceManager.tsx:47-62` catches BE `400` errors (`INVALID_BASE_URL`/`SSRF_BLOCKED`) and still adds a fake local ID `ai-${Date.now()}` → separate network failure from 4xx validation errors and abort creation on 4xx. |
| **T-08** | Update / Default Toggle | `PATCH /api/ai-services/{id}` (`200`), disabling default returns `409` | Tester A / C | `200` / `409` accurately reflected in UI | **FAIL (Fix Required)** | BE returns `200 OK` and `409 CANNOT_DISABLE_DEFAULT` properly. `FE/src/lib/components/AIServiceManager.tsx:41-44, 70-75, 86-89` swallows BE errors in `catch`, updates local state anyway, and shows a success toast → abort update and display BE error. |
| **T-09** | Delete AI Service | `DELETE /api/ai-services/{id}` (`200`), default/last protected with `409` | Tester A / C | `200` / `409` accurately reflected in UI | **FAIL (Fix Required)** | BE returns `200 OK` and `409 DEFAULT_SERVICE_PROTECTED` properly. `FE/src/lib/components/AIServiceManager.tsx:96-100` swallows `409` (`SERVICE_IN_USE`, etc.) and removes the item from UI → keep item and show error toast on `409`. |
| **T-10** | AI Health Check | `POST /api/ai-services/{id}/health` result accurately shown in UI | Tester A / C | BE response matches FE type; online status and message shown properly | **FAIL (Critical Fix Required)** | **Confirmed Response Key Mismatch**: BE (`BE/app/routers/ai_services.py:354-361`) returns `{"data": {"service", "online": true, "latencyMs": 1, "message": "..."}}`, but FE reads `ok`/`detail`, so **even healthy services (`online: true`) always display `"is unreachable"`**.<br>• `FE/src/lib/api/client.ts:111-115`: Update return type to `{ service: AIService; online: boolean; latencyMs?: number | null; message?: string }`.<br>• `FE/src/lib/components/AIServiceManager.tsx:110-112`: Replace `result.ok` / `result.detail` with `result.online` / `result.message` (also update outdated prototype copy at L142, L156). |
| **T-11** | SSRF & Secret Protection | Rejects invalid/private URLs (`400`) and exposes only `hasSecret` | Tester A | `400` rejected, raw secret never leaked | **PASS** | None required (all 4 SSRF test vectors rejected with `400`; configured `secretRef` returns `hasSecret: true` with zero secret leakage). |

### 3-3. Music Generation Flow (`/workspace/[projectId]/generation` ↔ `/api/generations`)

| ID | Category | Check Item | Assignee | Expected Result | Result | Required Changes (File, Line & Details) |
| --- | --- | --- | --- | --- | --- | --- |
| **T-12** | Async Generation & Polling | `POST /api/projects/{id}/generations` (`202`) → `GET /api/generations/{genId}` → `succeeded` | Tester A / C | Completes via BE without validation mismatch or silent fallback | **FAIL (Critical Fix Required)** | BE standalone `202`→`succeeded` passes, but FE↔BE has 3 critical gaps:<br>1. **Fractional `durationSeconds` causes `422` (reproduced live)**: FE UI (`StudioApp.tsx:882`) allows `step="0.5"` (max 10s), while BE (`BE/app/routers/generations.py:30, 47`) requires `int` (1..30) → enforce integer input (`step="1"` / `Math.round`) and align max duration.<br>2. **202 Response Type Mismatch**: BE (`generations.py:218-229`) returns 7 fields on `202`, whereas FE (`client.ts:117-121`) types it as a full `GenerationRecord` → define `StartGenerationResponse`.<br>3. **Silent Demo Fallback on 4xx/5xx**: `StudioApp.tsx:365-380` catches `400`/`404`/`422` and falls back to local demo generation as a success → distinguish network outage from HTTP errors. |
| **T-13** | Generated Audio Playback (`Range`) | Playback and HTTP `Range` seeking of `result.audioUrl` | Tester A / B / C | BE `200`/`206`; FE playback/download succeeds without 404 | **FAIL (Fix Required)** | BE (`GET /api/storage/files/asset-demo-piano/content`) returns `200` (352,844 bytes) and **`206 Partial Content`** for `Range: bytes=0-1023`. FE only applies `resolveApiUrl` at `StudioApp.tsx:338`; preview, Editor, and Storage download (`StudioApp.tsx:505, 609`, `FE/src/lib/storage/files.ts:48-49`) use raw relative paths and hit 404 (same root cause as T-04). |
| **T-14** | Edit Generation Metadata | `PATCH /api/generations/{genId}` (`200`) saves clip name and prompt | Tester A / C | `200 OK`; errors notified | **WARN (Review)** | BE `PATCH` (`200 OK`) passes. `StudioApp.tsx:395-397` ignores failures via `.catch(() => {})` and always shows a success toast → `await` and handle errors explicitly. |
| **T-15** | Error Transitions & Cancel | `[fail]`→`failed`, unsupported mode `422`, `POST /api/generations/{id}/cancel` | Tester A / C | BE error/cancel flows wired to FE | **FAIL (Fix Required)** | BE standalone `[fail]`→`failed`, `mode="reference"`→`422`, and `/cancel`→`200 canceled` all pass. On FE, `cancelGeneration` (`client.ts:134-137`) is never called (no Cancel UI button), and `mode="reference"`/`"hum"` (`StudioApp.tsx:895-911`) still allow submitting, hitting `422` and silently falling back to demo. |
| **T-16** | Generation History Hydration | Reload restores BE generation history via `GET /api/projects/{id}/generations` | Tester C | UI hydrates from BE | **FAIL (Fix Required)** | `listProjectGenerations` (`FE/src/lib/api/client.ts:124-125`) is **never called** in FE. History depends solely on `localStorage`. |

### 3-4. Projects, Storage, Logs & Editor Integration

| ID | Category | Check Item | Assignee | Expected Result | Result | Required Changes (File, Line & Details) |
| --- | --- | --- | --- | --- | --- | --- |
| **T-17** | Fetch Projects | `GET /api/projects` & `GET /api/projects/{id}` connected to BE | Tester A / B / C | Displays SQLite data from BE | **FAIL (Fix Required)** | BE (`200 OK`) passes, but FE (`FE/src/lib/hooks/use-studio-data.ts:10`) uses only `localStorage` + `seed.ts`; `studioApi.getProjects`/`getProject` (`client.ts:79-80`) are unused. Also conflicts with `README.md:156-158`. |
| **T-18** | Create / Update Projects | Project creation & metadata save persisted via BE | Tester C | Persisted via `POST / PATCH /api/projects` | **FAIL (Fix Required)** | • **BE Missing**: Implement `POST /api/projects`, `PATCH /api/projects/{projectId}`, and `DELETE` in `BE/app/routers/projects.py`.<br>• **FE Unconnected**: `StudioApp.tsx:443-447, 477-488` update local state only (generating audio in a locally created project fails on BE with `404 PROJECT_NOT_FOUND`). |
| **T-19** | Storage Fetch & Operations | `/storage` connected to `GET /api/storage` and write APIs | Tester A / B / C | Connected to BE Storage API | **FAIL (Fix Required)** | • **Read Unconnected**: BE `GET /api/storage` (`200 OK`, 4 items) passes, but `use-studio-data.ts:17` never calls `studioApi.getStorageItems`.<br>• **Write Missing on BE**: `BE/app/routers/storage.py` lacks folder creation (`POST /api/storage/folders`), file upload (`POST /api/storage/files`), rename/move (`PATCH /api/storage/items/{itemId}`), delete (`DELETE /api/storage/items/{itemId}`), and archive download (`GET /api/storage/items/{itemId}/download`). |
| **T-20** | Fetch Project Logs | Logs tab fetches `GET /api/projects/{id}/logs` from BE | Tester A / B / C | Displays `project_logs` from BE | **FAIL (Fix Required)** | BE (`200 OK`, generation logs stored in SQLite) passes, but `use-studio-data.ts:20`, `StudioApp.tsx:204-206, 448` never call `studioApi.getProjectLogs`. |
| **T-21** | Editor Tracks & Clips | Track/clip editing and Export Mix connected to BE | Tester C | Persisted via BE API | **FAIL (Fix Required)** | • **BE Missing**: Routers for `/api/projects/{projectId}/tracks`, `/clips`, and `/exports` are not yet created.<br>• **FE Unconnected**: `StudioApp.tsx:254-274, 452-476, 763` rely entirely on `localStorage` or placeholder toasts. |
| **T-22** | Next.js Demo Route Conflict | Legacy `FE/src/app/api/**/route.ts` 4 files do not conflict with BE | Tester B / C | Aligned with BE integration | **FAIL (Fix Required)** | 4 static mock Route Handlers remain with schema divergence from BE (`updatedAt`, `projectId`) and override `next.config.ts` `rewrites`. Remove or proxy to BE:<br>• `FE/src/app/api/projects/route.ts`<br>• `FE/src/app/api/projects/[projectId]/route.ts`<br>• `FE/src/app/api/projects/[projectId]/logs/route.ts`<br>• `FE/src/app/api/storage/route.ts` |

---

## 4. Test Results Summary

- **Total Items (24)**: **PASS: 4** (T-01, T-02, T-06, T-11) / **WARN: 3** (T-05, T-07, T-14) / **FAIL (Fix Required): 17** (T-03, T-04, T-08, T-09, T-10, T-12, T-13, T-15, T-16, T-17, T-18, T-19, T-20, T-21, T-22, T-23, T-24)
- **Overall Assessment**:
  - **Backend standalone quality** is solid: all 17 implemented endpoints and all 8 `pytest` cases pass (the only config gap is single-origin CORS).
  - **FE↔BE integration and developer tooling** have concrete **P0 contract bugs** in already-connected flows (`ai-services`, `generations`), plus **6 FE TypeScript errors** and **cross-OS dev script issues** that should be resolved first.

---

## 5. Next Steps & Action Plan

To reach a stable, team-ready full-stack integration without merge conflicts, we recommend executing the following **3 phases** in order.

### Phase 1: Fix P0 Contract Bugs & Stabilize Dev/Build Gates (Immediate — on `connect/fe-be`)
Make existing connected features (`ai-services` and `generations`) rock-solid and ensure every teammate can build and run the app cleanly.

1. **Resolve FE/BE Contract Bugs (FE + BE)**
   - **T-10**: Update `FE/src/lib/api/client.ts` and `AIServiceManager.tsx` to read `online` and `message` instead of `ok` and `detail`.
   - **T-12**: Enforce integer `durationSeconds` (`step="1"`) in `StudioApp.tsx:882` and introduce a dedicated `StartGenerationResponse` type for `202` responses.
   - **T-04 / T-13**: Add a `/api/`-specific media URL resolver in `FE/src/lib/api/endpoints.ts` and apply it consistently in `AudioPreviewButton`, `EditorView`, and `files.ts`.
   - **T-07–T-09 / T-12 / T-14**: Separate network reachability errors from BE `4xx`/`5xx` business errors in `AIServiceManager.tsx` and `StudioApp.tsx`; stop swallowing `400`/`404`/`409`/`422` errors or falling back to local demo clips on business errors.
2. **Fix CORS, Config, Typecheck & Scripts (BE + FE)**
   - **T-03**: Support comma-separated `CORS_ORIGINS` (`http://localhost:3000,http://127.0.0.1:3000`) in `BE/app/config.py` and `BE/app/main.py`.
   - **T-05**: Align `MUGE_AUDIO_DIR` in `BE/.env.example` to `./data/audio`.
   - **T-23**: Fix the 6 TypeScript errors in `StudioApp.tsx:896, 1210` and `FE/src/lib/storage/files.ts:115`, and require `npm run typecheck` + `pytest` before merging PRs.
   - **T-24**: Convert `scripts/dev*.sh` to **LF** with executable bit (`100755`), support Windows `.venv/Scripts/uvicorn.exe` (or provide a companion `scripts/dev.ps1`), read `HOST`/`PORT` from `BE/.env`, and ensure clean process-tree shutdown.

- **Phase 1 Exit Criteria**: `npm run typecheck` passes (0 errors), `pytest` passes (all green), and AI service CRUD, health check, prompt generation, audio playback/seeking, and error handling all work end-to-end against live BE.

### Phase 2: Wire Already-Implemented BE Read/Cancel APIs & Clean Up Demo Routes (Short-Term)
Replace `localStorage`/static seed reads with real BE endpoints that are already built.

1. **Connect Existing Read & Cancel Endpoints (T-15, T-16, T-17, T-19, T-20)**
   - Update `FE/src/lib/hooks/use-studio-data.ts` and `StudioApp.tsx` to hydrate `getProjects`, `getStorageItems`, `getProjectLogs`, and `listProjectGenerations` from BE on mount / project switch.
   - Add a Cancel button in `GenerateView` wired to `studioApi.cancelGeneration()`.
   - Explicitly disable or guard unsupported `reference` / `hum` generation modes in the UI until BE support is added.
2. **Remove Legacy Demo Routes & Align Docs (T-22)**
   - Remove the 4 mock files under `FE/src/app/api/**/route.ts` (or convert to BE proxies if adopting Next.js `rewrites`).
   - Update `README.md` so the documented integration matrix matches actual implementation.

- **Phase 2 Exit Criteria**: Reloading the browser cleanly restores Projects, Generations, Storage, and Logs from SQLite with no fallback to legacy Next.js demo routes.

### Phase 3: Implement Remaining BE Write APIs & Real AI Provider E2E Verification (Mid/Long-Term)
Complete full-stack persistence across all studio workflows and verify real AI providers.

1. **Add Missing BE Write Endpoints & Wire FE (T-18, T-19, T-21)**
   - **Projects**: `POST /api/projects`, `PATCH /api/projects/{projectId}`, `DELETE /api/projects/{projectId}`
   - **Storage**: `POST /api/storage/folders`, `POST /api/storage/files` (multipart upload), `PATCH / DELETE /api/storage/items/{itemId}`, `GET /api/storage/items/{itemId}/download` (ZIP support)
   - **Editor**: `/api/projects/{projectId}/tracks`, `/clips` (create, move, volume/fade, duplicate, delete), and `/exports` (mixdown)
   - **Generation Modes**: Multipart reference audio upload (`reference`) and humming recording (`humming`)
2. **Real AI Provider & Automated Browser E2E Testing**
   - Verify end-to-end generation, waveform rendering, and HTTP `Range` streaming with **ACE-Step 1.5** (`127.0.0.1:8001` on GPU) and **Gemini Lyria** (`GEMINI_API_KEY`).
   - Introduce automated browser E2E checks (e.g., Playwright or Chrome DevTools remote debugging) to catch regressions automatically on every PR.
