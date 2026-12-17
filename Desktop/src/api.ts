import type {
  AudioConfig,
  AudioDevicesResponse,
  CaptureMode,
  Folder,
  LanguagesResponse,
  RecordingDetail,
  RecordingSummary,
  SessionSnapshot,
  StorageSummary,
  TagItem,
} from "./types";

export const API_BASE = "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// Live Recording Controls
export const getSessionState = () => request<SessionSnapshot>("/session/state");
export const startRecord = () => request<{ status: string }>("/start", { method: "POST" });
export const pauseRecord = () => request<{ status: string }>("/pause", { method: "POST" });
export const resumeRecord = () => request<{ status: string }>("/resume", { method: "POST" });
export const stopRecord = () => request<{ status: string }>("/stop", { method: "POST" });
export const discardRecord = () => request<{ status: string }>("/discard", { method: "POST" });

// Audio & Language Config
export const getAudioDevices = () => request<AudioDevicesResponse>("/audio/devices");
export const setAudioConfig = (payload: {
  capture_mode?: CaptureMode;
  mic_device?: number | null;
  loopback_device?: number | null;
}) =>
  request<AudioConfig>("/audio/config", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const getLanguages = () => request<LanguagesResponse>("/whisper/languages");
export const setLanguage = (language: string) =>
  request<{ language: string }>("/whisper/language", {
    method: "POST",
    body: JSON.stringify({ language }),
  });

// Recordings, Search & Playback
export const saveDraft = (payload: {
  title: string;
  save_audio: boolean;
  save_transcript: boolean;
  folder_id?: number | null;
  tags?: string[];
  is_favorite?: boolean;
}) =>
  request<RecordingDetail>("/recordings/save", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export interface RecordingFilters {
  q?: string;
  folder_id?: number | null;
  tag?: string;
  favorite?: boolean;
  date_from?: string;
  date_to?: string;
  min_duration?: number;
  max_duration?: number;
  has_audio?: boolean;
}

export const listRecordings = (filters: RecordingFilters = {}) => {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.folder_id !== undefined && filters.folder_id !== null) {
    params.set("folder_id", String(filters.folder_id));
  }
  if (filters.tag) params.set("tag", filters.tag);
  if (filters.favorite !== undefined) params.set("favorite", String(filters.favorite));
  if (filters.date_from) params.set("date_from", filters.date_from);
  if (filters.date_to) params.set("date_to", filters.date_to);
  if (filters.min_duration !== undefined) {
    params.set("min_duration", String(filters.min_duration));
  }
  if (filters.max_duration !== undefined) {
    params.set("max_duration", String(filters.max_duration));
  }
  if (filters.has_audio !== undefined) params.set("has_audio", String(filters.has_audio));
  const qs = params.toString();
  return request<{ recordings: RecordingSummary[] }>(
    qs ? `/recordings?${qs}` : "/recordings"
  );
};

export const getRecording = (id: string) =>
  request<RecordingDetail>(`/recordings/${id}`);

export const getRecordingAudioUrl = (id: string) =>
  `${API_BASE}/recordings/${id}/audio`;

export const updateRecording = (
  id: string,
  payload: {
    title?: string;
    folder_id?: number | null;
    is_favorite?: boolean;
    tags?: string[];
  }
) =>
  request<RecordingDetail>(`/recordings/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const updateRecordingSegments = (
  id: string,
  segments: Array<{ start_sec: number; end_sec: number; text: string }>
) =>
  request<RecordingDetail>(`/recordings/${id}/segments`, {
    method: "PUT",
    body: JSON.stringify({ segments }),
  });

export const deleteRecordingAudio = (id: string) =>
  request<RecordingDetail>(`/recordings/${id}/audio`, { method: "DELETE" });

export const deleteRecording = (id: string) =>
  request<{ deleted: boolean }>(`/recordings/${id}`, { method: "DELETE" });

// Folders, Tags & Storage
export const listFolders = () => request<{ folders: Folder[] }>("/folders");
export const createFolder = (name: string) =>
  request<Folder>("/folders", { method: "POST", body: JSON.stringify({ name }) });
export const renameFolder = (id: number, name: string) =>
  request<Folder>(`/folders/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
export const deleteFolder = (id: number) =>
  request<{ deleted: boolean }>(`/folders/${id}`, { method: "DELETE" });

export const listTags = () => request<{ tags: TagItem[] }>("/tags");
export const getStorageSummary = () => request<StorageSummary>("/storage/summary");
