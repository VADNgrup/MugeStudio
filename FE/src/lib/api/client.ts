import { apiEndpoints, resolveApiUrl } from "./endpoints";
import type {
  AIService,
  GenerationSettings,
  GenerationStatus,
  Project,
  ProjectLog,
  StorageItem,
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

async function requestData<T>(endpoint: string, init?: RequestInit): Promise<T> {
  const url = resolveApiUrl(endpoint);
  const response = await fetch(url, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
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
  getProjectLogs: (projectId: string) => requestData<ProjectLog[]>(apiEndpoints.projectLogs(projectId)),

  getAIServices: () => requestData<AIService[]>(apiEndpoints.aiServices),
  createAIService: (body: {
    name: string;
    provider: AIService["provider"];
    deployment: AIService["deployment"];
    baseUrl?: string;
    model?: string;
    enabled?: boolean;
    isDefault?: boolean;
    secretRef?: string | null;
  }) =>
    requestData<AIService>(apiEndpoints.aiServices, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAIService: (
    serviceId: string,
    body: Partial<Pick<AIService, "name" | "provider" | "deployment" | "baseUrl" | "model" | "enabled" | "isDefault" | "secretRef">>,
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
