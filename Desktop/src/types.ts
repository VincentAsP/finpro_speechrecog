export type CaptureMode = "mic" | "system" | "mixed";
export type SessionStatus = "idle" | "recording" | "paused" | "draft";

export interface TranscriptSegment {
  id: number;
  seq_index?: number;
  start_sec: number;
  end_sec: number;
  text: string;
}

export interface AudioDevice {
  index: number;
  name: string;
  channels: number;
  sample_rate: number;
  is_default: boolean;
}

export interface AudioDevicesResponse {
  backend: string;
  supports_loopback: boolean;
  mics: AudioDevice[];
  loopbacks: AudioDevice[];
}

export interface AudioConfig {
  capture_mode: CaptureMode;
  mic_device: number | null;
  loopback_device: number | null;
}

export interface LanguageOption {
  code: string;
  label: string;
}

export interface LanguagesResponse {
  current: string;
  languages: LanguageOption[];
}

export interface SessionSnapshot {
  status: SessionStatus;
  segments: TranscriptSegment[];
  interim: string;
  detected_language: string | null;
  duration_sec: number;
  has_audio: boolean;
  has_transcript: boolean;
  language: string;
  audio_config: AudioConfig;
}

export interface SearchMatch {
  segment_id: number;
  start_sec: number;
  end_sec: number;
  snippet: string;
}

export interface RecordingSummary {
  id: string;
  title: string;
  created_at: string;
  duration_sec: number;
  language: string | null;
  folder_id: number | null;
  folder_name: string | null;
  is_favorite: boolean;
  audio_size_bytes: number;
  has_audio: boolean;
  has_transcript: boolean;
  tags: string[];
  matches?: SearchMatch[];
}

export interface RecordingDetail extends RecordingSummary {
  segments: TranscriptSegment[];
}

export interface Folder {
  id: number;
  name: string;
  created_at: string;
  recording_count: number;
}

export interface TagItem {
  name: string;
  recording_count: number;
}

export interface StorageSummary {
  total_recordings: number;
  recordings_with_audio: number;
  total_audio_bytes: number;
  recordings: Array<{
    id: string;
    title: string;
    created_at: string;
    duration_sec: number;
    audio_size_bytes: number;
    has_audio: boolean;
    has_transcript: boolean;
  }>;
}

export interface OverlayState {
  visible: boolean;
  click_through: boolean;
}

export interface OverlaySettings {
  fontSize: number;
  opacity: number;
  maxLines: number;
}

export type SnapPosition =
  | "top-left"
  | "top-center"
  | "top-right"
  | "bottom-left"
  | "bottom-center"
  | "bottom-right";

export interface HotkeyConfig {
  toggle_recording: string;
  toggle_overlay: string;
  toggle_click_through: string;
}

export type WsEvent =
  | {
      type: "transcript_update";
      segments: TranscriptSegment[];
      interim: string;
      detected_language: string | null;
    }
  | {
      type: "audio_level";
      rms: number;
      peak: number;
    }
  | {
      type: "session_state";
      status: SessionStatus;
    };
