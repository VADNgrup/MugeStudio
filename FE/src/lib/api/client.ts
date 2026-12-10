import { apiEndpoints, resolveApiUrl } from "./endpoints";
import type {
  AIService,
  GenerationSettings,
  GenerationStatus,
  Project,
  ProjectLog,
  SoundColor,
  StorageItem,
  Track,
} from "../types";

type DataResponse<T> = { data: T };
type ErrorResponse = { error?: string; errorCode?: string };

export class ApiClientError extends Error {
  status: number;
  errorCode?: string;

  constructor(message: string, status: number, errorCode?: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.errorCode = errorCode;
  }
}

export type StartGenerationPayload = {
  serviceId?: string;
  mode?: string;
  clipName?: string;
  input: GenerationSettings;
};

export type StartGenerationResponse = {
  generationId: string;
  projectId: string;
  serviceId: string;
  versionNo: number;
  status: GenerationStatus;
  isDemo: boolean;
  pollUrl: string;
};

export type GenerationRecord = {
  generationId: string;
  projectId: string;
  serviceId: string;
  versionNo: number;
  mode: string;
  status: GenerationStatus;
  clipName: string;
  prompt: string;
  settings: GenerationSettings;
  isDemo: boolean;
  pollUrl: string;
  createdAt: string;
  startedAt?: string | null;
  finishedAt?: string | null;
  error?: { code: string; message: string };
  result?: {
    assetId: string;
    audioUrl: string;
    fileName: string;
    mediaType: string;
    durationSeconds?: number;
    bpm?: number;
    key?: string;
    waveformPeaks?: number[];
  };
};

export type BackendClipRecord = {
  id: string;
  projectId: string;
  trackId: string;
  assetId: string;
  name: string;
  startMs: number;
  durationMs: number;
  trimStartMs: number;
  trimEndMs: number;
  volume: number;
  fadeInMs: number;
  fadeOutMs: number;
  color: SoundColor;
  audioUrl: string;
};

async function requestData<T>(endpoint: string, init?: RequestInit): Promise<T> {
  const url = resolveApiUrl(endpoint);
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const response = await fetch(url, {
    ...init,
    headers: {
      ...(init?.body && !isFormData ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status}): ${endpoint}`;
    let errorCode: string | undefined;
    try {
      const err = (await response.json()) as ErrorResponse;
      if (err.error) message = err.error;
      if (err.errorCode) errorCode = err.errorCode;
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiClientError(message, response.status, errorCode);
  }

  const payload = (await response.json()) as DataResponse<T>;
  if (!("data" in payload)) {
    throw new Error(`Unexpected API response from ${endpoint}`);
  }
  return payload.data;
}

export const studioApi = {
  getHealth: () => requestData<{ status: string; service: string }>(apiEndpoints.health),
  getProjects: () => requestData<Project[]>(apiEndpoints.projects),
  getProject: (projectId: string) => requestData<Project>(apiEndpoints.project(projectId)),
  createProject: (payload: {
    name: string;
    description?: string;
    detail?: string;
    mood?: string;
    color?: Project["color"];
    icon?: string;
    owner?: string;
    bpm?: number;
    musicalKey?: string;
    status?: Project["status"];
  }) =>
    requestData<Project>(apiEndpoints.projects, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateProject: (
    projectId: string,
    payload: Partial<
      Pick<
        Project,
        "name" | "description" | "detail" | "mood" | "color" | "icon" | "owner" | "bpm" | "musicalKey" | "status"
      >
    >,
  ) =>
    requestData<Project>(apiEndpoints.project(projectId), {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteProject: (projectId: string) =>
    requestData<{ id: string; deleted: boolean }>(apiEndpoints.project(projectId), {
      method: "DELETE",
    }),
  getStorageItems: () => requestData<StorageItem[]>(apiEndpoints.storage),
  createStorageFolder: (payload: {
    name: string;
    parentId?: string | null;
    color?: StorageItem["color"];
    projectId?: string | null;
  }) =>
    requestData<StorageItem>(`${apiEndpoints.storage}/folders`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  uploadStorageFile: (
    file: File,
    options?: {
      parentId?: string | null;
      color?: StorageItem["color"];
      projectId?: string | null;
    },
  ) => {
    const formData = new FormData();
    formData.append("file", file);
    if (options?.parentId) formData.append("parentId", options.parentId);
    if (options?.color) formData.append("color", options.color);
    if (options?.projectId) formData.append("projectId", options.projectId);
    return requestData<StorageItem>(`${apiEndpoints.storage}/files`, {
      method: "POST",
      body: formData,
    });
  },
  updateStorageItem: (
    itemId: string,
    payload: {
      name?: string;
      parentId?: string | null;
      color?: StorageItem["color"];
    },
  ) =>
    requestData<StorageItem>(`${apiEndpoints.storage}/items/${encodeURIComponent(itemId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteStorageItem: (itemId: string) =>
    requestData<{ id: string; deleted: boolean; deletedItemCount: number }>(
      `${apiEndpoints.storage}/items/${encodeURIComponent(itemId)}`,
      {
        method: "DELETE",
      },
    ),
  getStorageDownloadUrl: (itemId: string) =>
    resolveApiUrl(`/api/storage/items/${encodeURIComponent(itemId)}/download`),
  getProjectLogs: (projectId: string) => requestData<ProjectLog[]>(apiEndpoints.projectLogs(projectId)),

  getProjectTracks: (projectId: string) =>
    requestData<Track[]>(`${apiEndpoints.project(projectId)}/tracks`),
  createTrack: (
    projectId: string,
    payload: {
      name: string;
      kind?: Track["kind"];
      color?: Track["color"];
      volume?: number;
      muted?: boolean;
      solo?: boolean;
    },
  ) =>
    requestData<Track>(`${apiEndpoints.project(projectId)}/tracks`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTrack: (
    projectId: string,
    trackId: string,
    payload: Partial<Pick<Track, "name" | "kind" | "color" | "volume" | "muted" | "solo">>,
  ) =>
    requestData<Track>(`${apiEndpoints.project(projectId)}/tracks/${encodeURIComponent(trackId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteTrack: (projectId: string, trackId: string) =>
    requestData<{ id: string; deleted: boolean }>(
      `${apiEndpoints.project(projectId)}/tracks/${encodeURIComponent(trackId)}`,
      {
        method: "DELETE",
      },
    ),

  getProjectClips: (projectId: string) =>
    requestData<BackendClipRecord[]>(`${apiEndpoints.project(projectId)}/clips`),
  createClip: (
    projectId: string,
    payload: {
      trackId: string;
      assetId?: string;
      fileId?: string;
      name?: string;
      startMs?: number;
      durationMs?: number;
      volume?: number;
      fadeInMs?: number;
      fadeOutMs?: number;
      color?: SoundColor;
    },
  ) =>
    requestData<BackendClipRecord>(`${apiEndpoints.project(projectId)}/clips`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateClip: (
    projectId: string,
    clipId: string,
    payload: {
      trackId?: string;
      name?: string;
      startMs?: number;
      durationMs?: number;
      volume?: number;
      fadeInMs?: number;
      fadeOutMs?: number;
      color?: SoundColor;
    },
  ) =>
    requestData<BackendClipRecord>(
      `${apiEndpoints.project(projectId)}/clips/${encodeURIComponent(clipId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
    ),
  duplicateClip: (projectId: string, clipId: string, payload?: { startMs?: number }) =>
    requestData<BackendClipRecord>(
      `${apiEndpoints.project(projectId)}/clips/${encodeURIComponent(clipId)}/duplicate`,
      {
        method: "POST",
        ...(payload ? { body: JSON.stringify(payload) } : {}),
      },
    ),
  deleteClip: (projectId: string, clipId: string) =>
    requestData<{ id: string; deleted: boolean }>(
      `${apiEndpoints.project(projectId)}/clips/${encodeURIComponent(clipId)}`,
      {
        method: "DELETE",
      },
    ),
  exportProjectMix: (
    projectId: string,
    payload?: { format?: string; sampleRate?: number; bitDepth?: number },
  ) =>
    requestData<{
      exportId: string;
      projectId: string;
      status: string;
      format: string;
      sampleRate: number;
      bitDepth: number;
      clipCount: number;
    }>(`${apiEndpoints.project(projectId)}/exports`, {
      method: "POST",
      ...(payload ? { body: JSON.stringify(payload) } : {}),
    }),

  getAIServices: () => requestData<AIService[]>(apiEndpoints.aiServices),
  createAIService: (body: {
    name: string;
    provider: AIService["provider"];
    deployment: AIService["deployment"];
    baseUrl?: string;
    model?: string;
    enabled?: boolean;
    isDefault?: boolean;
    /** Write-only. Stored in the backend DB; never returned in responses. */
    apiKey?: string | null;
  }) =>
    requestData<AIService>(apiEndpoints.aiServices, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAIService: (
    serviceId: string,
    body: Partial<Pick<AIService, "name" | "provider" | "deployment" | "baseUrl" | "model" | "enabled" | "isDefault">> & {
      /** Write-only. Omit to keep the current key; "" or null clears it. */
      apiKey?: string | null;
    },
  ) =>
    requestData<AIService>(apiEndpoints.aiService(serviceId), {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteAIService: (serviceId: string) =>
    requestData<{ deleted: boolean; id: string }>(apiEndpoints.aiService(serviceId), {
      method: "DELETE",
    }),
  checkAIServiceHealth: (serviceId: string) =>
    requestData<{
      service: AIService;
      online: boolean;
      latencyMs?: number | null;
      message?: string;
    }>(
      apiEndpoints.aiServiceHealth(serviceId),
      { method: "POST" },
    ),

  startGeneration: (projectId: string, body: StartGenerationPayload, init?: { signal?: AbortSignal }) =>
    requestData<StartGenerationResponse>(apiEndpoints.projectGenerations(projectId), {
      method: "POST",
      body: JSON.stringify(body),
      signal: init?.signal,
    }),
  getGeneration: (generationId: string, init?: { signal?: AbortSignal }) =>
    requestData<GenerationRecord>(apiEndpoints.generation(generationId), {
      signal: init?.signal,
    }),
  listProjectGenerations: (projectId: string) =>
    requestData<GenerationRecord[]>(apiEndpoints.projectGenerations(projectId)),
  updateGeneration: (
    generationId: string,
    body: { clipName?: string; prompt?: string; settings?: Partial<GenerationSettings> },
  ) =>
    requestData<GenerationRecord>(apiEndpoints.generation(generationId), {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  cancelGeneration: (generationId: string) =>
    requestData<GenerationRecord>(apiEndpoints.cancelGeneration(generationId), {
      method: "POST",
    }),
};
