"use client";

import { useCallback, useEffect } from "react";
import { ApiClientError, studioApi } from "../api/client";
import { API_BASE_URL } from "../api/endpoints";
import { initialClips, initialProjects, initialTracks, initialStorageItems, initialLogs, storedSounds } from "../data/seed";
import type { Dispatch, SetStateAction } from "react";
import type { Clip, Project, ProjectLog, StorageItem, StoredSound, Track } from "../types";
import { usePersistentState } from "./use-persistent-state";

const EMPTY_CLIPS: Clip[] = [];

const DEMO_ASSET_KEY_BY_CANONICAL_URL: Record<string, string> = {
  "/api/storage/files/asset-demo-drum/content": "demo:drum",
  "/demo-audio/warm-drum-loop.wav": "demo:drum",
  "/api/storage/files/asset-demo-piano/content": "demo:piano",
  "/demo-audio/kyoto-piano-sketch.wav": "demo:piano",
  "/api/storage/files/asset-demo-bass/content": "demo:bass",
  "/demo-audio/deep-bass-loop.wav": "demo:bass",
};

const OFFLINE_DEMO_AUDIO_BY_API_PATH: Record<string, string> = {
  "/api/storage/files/asset-demo-drum/content": "/demo-audio/warm-drum-loop.wav",
  "/api/storage/files/asset-demo-piano/content": "/demo-audio/kyoto-piano-sketch.wav",
  "/api/storage/files/asset-demo-bass/content": "/demo-audio/deep-bass-loop.wav",
};

export function canonicalizeAudioUrl(url?: string | null): string {
  if (!url) return "";
  let normalized = url.trim();
  if (!normalized) return "";
  if (API_BASE_URL && normalized.startsWith(`${API_BASE_URL}/`)) {
    normalized = normalized.slice(API_BASE_URL.length);
  } else if (API_BASE_URL && normalized === API_BASE_URL) {
    return "";
  }
  return normalized.replace(/^https?:\/\/[^/]+(?=\/api\/)/i, "");
}

export function canonicalAudioAssetKey(url?: string | null): string {
  const canonical = canonicalizeAudioUrl(url);
  if (!canonical) return "";
  return DEMO_ASSET_KEY_BY_CANONICAL_URL[canonical] ?? canonical;
}

function mergeRemoteStorageItems(current: StorageItem[], remoteItems: StorageItem[]): StorageItem[] {
  const remoteIds = new Set<string>();
  const remoteFolderIdByProject = new Map<string, string>();
  for (const item of remoteItems) {
    remoteIds.add(item.id);
    if (item.type === "folder" && item.projectId && !remoteFolderIdByProject.has(item.projectId)) {
      remoteFolderIdByProject.set(item.projectId, item.id);
    }
  }
  const currentFoldersById = new Map<string, StorageItem>();
  for (const item of current) {
    if (item.type === "folder") currentFoldersById.set(item.id, item);
  }
  const preservedFolders = new Map<string, StorageItem>();
  const preservedMeta: StorageItem[] = [];
  for (const item of current) {
    const isClientMeta = item.format === "META" || item.id.startsWith("meta-");
    if (!isClientMeta || remoteIds.has(item.id)) continue;
    const effectiveProjectId = item.projectId ?? (item.parentId ? currentFoldersById.get(item.parentId)?.projectId : undefined);
    const remoteFolderId = effectiveProjectId ? remoteFolderIdByProject.get(effectiveProjectId) : undefined;
    if (remoteFolderId) {
      preservedMeta.push(item.parentId === remoteFolderId ? item : { ...item, parentId: remoteFolderId });
    } else if (item.parentId && remoteIds.has(item.parentId)) {
      preservedMeta.push(item);
    } else if (item.parentId && currentFoldersById.has(item.parentId)) {
      const localFolder = currentFoldersById.get(item.parentId)!;
      preservedFolders.set(localFolder.id, localFolder);
      preservedMeta.push(item);
    } else {
      preservedMeta.push(item.parentId === null ? item : { ...item, parentId: null });
    }
  }
  if (preservedFolders.size === 0 && preservedMeta.length === 0) return remoteItems;
  return [...remoteItems, ...preservedFolders.values(), ...preservedMeta];
}

export function useStudioData(projectId: string) {
  const [projects, setProjects, projectsHydrated] = usePersistentState<Project[]>("muge.projects", initialProjects);
  const [demoProjectCleanup, setDemoProjectCleanup, projectCleanupHydrated] = usePersistentState<boolean>("muge.demoProjectCleanup", false);
  const [tracksByProject, setTracksByProject, tracksHydrated] = usePersistentState<Record<string, Track[]>>("muge.projectTracks", {});
  const [clipsByProject, setClipsByProject, clipsHydrated] = usePersistentState<Record<string, Clip[]>>("muge.projectClips", {});
  const [demoClipSeeds, setDemoClipSeeds, demoSeedsHydrated] = usePersistentState<Record<string, boolean>>("muge.demoClipSeedsV2", {});
  const [sounds, setSounds, soundsHydrated] = usePersistentState<StoredSound[]>("muge.sounds", storedSounds);
  const [demoSoundsCleanup, setDemoSoundsCleanup, soundsCleanupHydrated] = usePersistentState<boolean>("muge.demoSoundsCleanup", false);
  const [storageItems, setStorageItems, storageHydrated] = usePersistentState<StorageItem[]>("muge.storage", initialStorageItems);
  const [demoStorageCleanup, setDemoStorageCleanup, storageCleanupHydrated] = usePersistentState<boolean>("muge.demoStorageCleanup", false);
  const [demoEditorCleanup, setDemoEditorCleanup, editorCleanupHydrated] = usePersistentState<boolean>("muge.demoEditorCleanupV1", false);
  const [logs, setLogs] = usePersistentState<ProjectLog[]>("muge.logs", initialLogs);
  const tracks = tracksByProject[projectId] ?? initialTracks;
  const clips = clipsByProject[projectId] ?? (projectId === initialProjects[0].id ? initialClips : EMPTY_CLIPS);
  useEffect(() => {
    if (!projectsHydrated || !projectCleanupHydrated || demoProjectCleanup) return;
    setProjects((current) => current.filter((project) => !["soft-focus", "a-little-closer"].includes(project.id)));
    setDemoProjectCleanup(true);
  }, [projectsHydrated, projectCleanupHydrated, demoProjectCleanup, setProjects, setDemoProjectCleanup]);
  useEffect(() => {
    if (!projectsHydrated) return;
    let cancelled = false;
    studioApi.getProjects()
      .then((remoteProjects) => {
        if (cancelled || !Array.isArray(remoteProjects) || !remoteProjects.length) return;
        setProjects(remoteProjects);
      })
      .catch(() => {
        // Backend offline: keep localStorage / initialProjects
      });
    return () => { cancelled = true; };
  }, [projectsHydrated, setProjects]);
  useEffect(() => {
    if (!soundsHydrated || !soundsCleanupHydrated || demoSoundsCleanup) return;
    setSounds((current) => current.filter((sound) => !["Rain on the window", "Vocal idea 04", "Soft keys · take 2"].includes(sound.name)));
    setDemoSoundsCleanup(true);
  }, [soundsHydrated, soundsCleanupHydrated, demoSoundsCleanup, setSounds, setDemoSoundsCleanup]);
  useEffect(() => {
    if (!storageHydrated || !storageCleanupHydrated || demoStorageCleanup) return;
    setStorageItems((current) => {
      const removed = new Set(["folder-soft-focus", "folder-references", "project-storage-soft-focus", "project-storage-a-little-closer", "file-rain", "file-vocal"]);
      let changed = true;
      while (changed) {
        changed = false;
        for (const item of current) {
          if (item.parentId && removed.has(item.parentId) && !removed.has(item.id)) {
            removed.add(item.id);
            changed = true;
          }
        }
      }
      return current.filter((item) => !removed.has(item.id) && !["soft-focus", "a-little-closer"].includes(item.projectId ?? ""));
    });
    setDemoStorageCleanup(true);
  }, [storageHydrated, storageCleanupHydrated, demoStorageCleanup, setStorageItems, setDemoStorageCleanup]);
  useEffect(() => {
    if (!storageHydrated) return;
    let cancelled = false;
    studioApi.getStorageItems()
      .then((remoteItems) => {
        if (cancelled || !Array.isArray(remoteItems)) return;
        setStorageItems((current) => mergeRemoteStorageItems(current, remoteItems));
      })
      .catch((err) => {
        if (cancelled || err instanceof ApiClientError) return;
        // Backend offline: fall back BE demo asset URLs in localStorage to static /demo-audio/*.wav
        setStorageItems((current) => {
          let next = current;
          for (let i = 0; i < next.length; i += 1) {
            const item = next[i];
            const canonical = canonicalizeAudioUrl(item.audioUrl);
            const fallbackUrl = OFFLINE_DEMO_AUDIO_BY_API_PATH[canonical];
            if (fallbackUrl && item.audioUrl !== fallbackUrl) {
              if (next === current) next = [...current];
              next[i] = { ...item, audioUrl: fallbackUrl };
            }
          }
          return next;
        });
      });
    return () => { cancelled = true; };
  }, [storageHydrated, setStorageItems]);
  useEffect(() => {
    const defaultProjectId = initialProjects[0].id;
    if (!tracksHydrated || !clipsHydrated || !projectsHydrated || !editorCleanupHydrated || demoEditorCleanup || projectId !== defaultProjectId) return;
    const oldSampleClipIds = new Set(["c7", "c8"]);
    const currentProjectClips = clipsByProject[defaultProjectId] ?? initialClips;
    setClipsByProject((current) => ({
      ...current,
      [defaultProjectId]: (current[defaultProjectId] ?? initialClips).filter((clip) => !oldSampleClipIds.has(clip.id)),
    }));
    setTracksByProject((current) => {
      const savedTracks = current[defaultProjectId] ?? initialTracks;
      const removedDemoTrackIds = new Set(["fx", "vocal"]);
      const filteredTracks = savedTracks.filter((track) => !removedDemoTrackIds.has(track.id)
        || currentProjectClips.some((clip) => clip.trackId === track.id && !oldSampleClipIds.has(clip.id)));
      return { ...current, [defaultProjectId]: filteredTracks };
    });
    setProjects((current) => current.map((project) => project.id === defaultProjectId
      ? { ...project, tracks: (tracksByProject[defaultProjectId] ?? initialTracks).filter((track) => !["fx", "vocal"].includes(track.id)
        || currentProjectClips.some((clip) => clip.trackId === track.id && !oldSampleClipIds.has(clip.id))).length }
      : project));
    setDemoEditorCleanup(true);
  }, [tracksHydrated, clipsHydrated, projectsHydrated, editorCleanupHydrated, demoEditorCleanup, projectId, clipsByProject, tracksByProject, setClipsByProject, setTracksByProject, setProjects, setDemoEditorCleanup]);
  useEffect(() => {
    const defaultProjectId = initialProjects[0].id;
    if (!clipsHydrated || !demoSeedsHydrated || projectId !== defaultProjectId || demoClipSeeds[defaultProjectId]) return;
    const examples = initialClips.filter((clip) => clip.generation?.projectId === defaultProjectId);
    if (!examples.length) return;
    setClipsByProject((current) => {
      const existing = current[defaultProjectId] ?? initialClips;
      const exampleById = new Map(examples.map((clip) => [clip.id, clip]));
      const presentIds = new Set(existing.map((clip) => clip.id));
      const migrated = existing.map((clip) => {
        const example = exampleById.get(clip.id);
        if (!example) return clip;
        return {
          ...clip,
          ...(clip.audioUrl ? {} : { audioUrl: example.audioUrl }),
          ...(example.generation && !clip.generation ? { duration: example.duration, generation: example.generation } : {}),
        };
      });
      return { ...current, [defaultProjectId]: [...migrated, ...examples.filter((clip) => !presentIds.has(clip.id))] };
    });
    setDemoClipSeeds((current) => ({ ...current, [defaultProjectId]: true }));
  }, [clipsHydrated, demoSeedsHydrated, demoClipSeeds, projectId, setClipsByProject, setDemoClipSeeds]);
  const setTracks: Dispatch<SetStateAction<Track[]>> = useCallback(
    (next) =>
      setTracksByProject((current) => {
        const prev = current[projectId] ?? initialTracks;
        const resolved = typeof next === "function" ? next(prev) : next;
        if (resolved === prev) return current;
        return { ...current, [projectId]: resolved };
      }),
    [projectId, setTracksByProject],
  );
  const setClips: Dispatch<SetStateAction<Clip[]>> = useCallback(
    (next) =>
      setClipsByProject((current) => {
        const defaultClips = projectId === initialProjects[0].id ? initialClips : EMPTY_CLIPS;
        const prev = current[projectId] ?? defaultClips;
        const resolved = typeof next === "function" ? next(prev) : next;
        if (resolved === prev) return current;
        return { ...current, [projectId]: resolved };
      }),
    [projectId, setClipsByProject],
  );

  return { projects, setProjects, tracks, setTracks, clips, setClips, sounds, setSounds, storageItems, setStorageItems, logs, setLogs };
}
