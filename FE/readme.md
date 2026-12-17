# MugeStudio frontend

A Next.js prototype for an AI-assisted music creation studio. Routes live under `src/app`, with project data, types, hooks, storage logic, and API clients organized under `src/lib`.

## Pages

- `/dashboard` — recent activity and projects.
- `/workspace` — two tabs: overview and project list.
- `/workspace/[projectId]/metadata` — project details.
- `/workspace/[projectId]/generation` — central per-project clip list with a side settings inspector for the selected clip, plus the bilingual (English/Japanese) generation form. The default project includes three ready-to-play demo clips; each has an immutable ID/filename and editable `.meta` settings. New jobs use demo audio until an AI backend is connected.
- `/workspace/[projectId]/edit` — multi-track editor using the same per-project clips as generation. Play/pause schedules the WAV clips in arrangement time; drag or click the red playhead to seek, and drag sounds from the library onto a track. Includes track renaming, clip trimming, and non-overlapping repositioning.
- `/workspace/[projectId]/logs` — project activity.
- `/storage` — folder and audio-file management, including rename, delete, upload, download, and playback for bundled demo WAV files in `public/demo-audio/`.
- `/ai-services` — configure local/cloud generation endpoints, choose a default, enable/disable services, and check supported `/health` endpoints. Includes ACE-Step local and Gemini Lyria cloud examples.
- `/api-guide` — UI button-to-API mapping with example inputs, outputs, and implementation status.

## Run locally

```bash
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). By default the frontend connects to the local FastAPI backend at `http://127.0.0.1:8000` (configurable via `NEXT_PUBLIC_API_BASE_URL` or server-side `BACKEND_URL` for `/api/*` rewrites). When the backend is offline, demo data from `fake-data/seed.ts` (re-exported through `src/lib/data`) and browser local storage are used as a fallback. Cloud AI API keys entered on `/ai-services` are sent write-only to the local FastAPI backend SQLite database and never stored in browser storage. See [API_REFERENCE.md](./API_REFERENCE.md), `/api-guide`, [frontend architecture](../.docs/architecture.md), or [backend README](../BE/readme.md).
