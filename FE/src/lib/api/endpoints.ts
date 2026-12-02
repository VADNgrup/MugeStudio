export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

export function resolveApiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}

export const apiEndpoints = {
  health: "/api/health",
  projects: "/api/projects",
  project: (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}`,
  projectLogs: (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/logs`,
  storage: "/api/storage",
  storageFileContent: (assetId: string) => `/api/storage/files/${encodeURIComponent(assetId)}/content`,
  aiServices: "/api/ai-services",
  aiService: (serviceId: string) => `/api/ai-services/${encodeURIComponent(serviceId)}`,
  aiServiceHealth: (serviceId: string) => `/api/ai-services/${encodeURIComponent(serviceId)}/health`,
  projectGenerations: (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}/generations`,
  generation: (generationId: string) => `/api/generations/${encodeURIComponent(generationId)}`,
  cancelGeneration: (generationId: string) => `/api/generations/${encodeURIComponent(generationId)}/cancel`,
} as const;
