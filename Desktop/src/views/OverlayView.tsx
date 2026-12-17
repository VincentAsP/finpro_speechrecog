import { useEffect, useState } from "react";
import {
  getOverlayState,
  loadOverlaySettings,
  onOverlaySettingsChanged,
  onOverlayStateChanged,
} from "../tauriCommands";
import type { OverlaySettings, OverlayState } from "../types";
import { useTranscriptionSocket } from "../websocket";

export function OverlayView() {
  const { segments, interim } = useTranscriptionSocket();
  const [settings, setSettings] = useState<OverlaySettings>(() =>
    loadOverlaySettings()
  );
  const [overlayState, setOverlayState] = useState<OverlayState>({
    visible: true,
    click_through: false,
  });

  useEffect(() => {
    document.documentElement.style.background = "transparent";
    document.body.style.background = "transparent";

    getOverlayState()
      .then(setOverlayState)
      .catch(() => {});

    let unlistenSettings: (() => void) | undefined;
    let unlistenState: (() => void) | undefined;

    onOverlaySettingsChanged(setSettings)
      .then((fn) => {
        unlistenSettings = fn;
      })
      .catch(() => {});

    onOverlayStateChanged(setOverlayState)
      .then((fn) => {
        unlistenState = fn;
      })
      .catch(() => {});

    return () => {
      unlistenSettings?.();
      unlistenState?.();
    };
  }, []);

  const visibleSegments = segments.slice(-settings.maxLines);

  return (
    <div
      data-tauri-drag-region={!overlayState.click_through ? true : undefined}
      style={{
        fontSize: `${settings.fontSize}px`,
        opacity: settings.opacity,
        background: "rgba(0, 0, 0, 0.7)",
        color: "#ffffff",
        padding: "8px 12px",
        minHeight: "100vh",
        boxSizing: "border-box",
      }}
    >
      {visibleSegments.map((seg) => (
        <div key={seg.id}>{seg.text}</div>
      ))}
      {interim && (
        <div style={{ opacity: 0.6, fontStyle: "italic" }}>{interim}</div>
      )}
    </div>
  );
}
