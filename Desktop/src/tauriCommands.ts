import { invoke } from "@tauri-apps/api/core";
import { emit, listen, type UnlistenFn } from "@tauri-apps/api/event";
import type {
  HotkeyConfig,
  OverlaySettings,
  OverlayState,
  SnapPosition,
} from "./types";

const OVERLAY_SETTINGS_KEY = "tlc_overlay_settings";

export const DEFAULT_OVERLAY_SETTINGS: OverlaySettings = {
  fontSize: 22,
  opacity: 0.85,
  maxLines: 3,
};

export function loadOverlaySettings(): OverlaySettings {
  try {
    const raw = localStorage.getItem(OVERLAY_SETTINGS_KEY);
    if (!raw) return DEFAULT_OVERLAY_SETTINGS;
    return { ...DEFAULT_OVERLAY_SETTINGS, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_OVERLAY_SETTINGS;
  }
}

export async function saveOverlaySettings(
  settings: OverlaySettings
): Promise<void> {
  localStorage.setItem(OVERLAY_SETTINGS_KEY, JSON.stringify(settings));
  try {
    await emit("overlay-settings-changed", settings);
  } catch {
    // Ignore when running in plain browser outside Tauri
  }
}

export const getOverlayState = () => invoke<OverlayState>("get_overlay_state");
export const toggleOverlay = () => invoke<OverlayState>("toggle_overlay");
export const setOverlayVisible = (visible: boolean) =>
  invoke<OverlayState>("set_overlay_visible", { visible });
export const setOverlayClickThrough = (enabled: boolean) =>
  invoke<OverlayState>("set_overlay_click_through", { enabled });
export const snapOverlay = (position: SnapPosition) =>
  invoke<void>("snap_overlay", { position });

export const getHotkeys = () => invoke<HotkeyConfig>("get_hotkeys");
export const updateHotkeys = (config: HotkeyConfig) =>
  invoke<HotkeyConfig>("update_hotkeys", { config });

export function onOverlayStateChanged(
  cb: (state: OverlayState) => void
): Promise<UnlistenFn> {
  return listen<OverlayState>("overlay-state-changed", (e) => cb(e.payload));
}

export function onOverlaySettingsChanged(
  cb: (settings: OverlaySettings) => void
): Promise<UnlistenFn> {
  return listen<OverlaySettings>("overlay-settings-changed", (e) =>
    cb(e.payload)
  );
}

export function onToggleRecordingHotkey(cb: () => void): Promise<UnlistenFn> {
  return listen("hotkey-toggle-recording", () => cb());
}
