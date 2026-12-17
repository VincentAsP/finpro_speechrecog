import { useEffect, useState } from "react";
import {
  getHotkeys,
  getOverlayState,
  loadOverlaySettings,
  onOverlayStateChanged,
  saveOverlaySettings,
  setOverlayClickThrough,
  snapOverlay,
  toggleOverlay,
  updateHotkeys,
} from "../tauriCommands";
import type {
  HotkeyConfig,
  OverlaySettings,
  OverlayState,
  SnapPosition,
} from "../types";

const SNAP_POSITIONS: SnapPosition[] = [
  "top-left",
  "top-center",
  "top-right",
  "bottom-left",
  "bottom-center",
  "bottom-right",
];

export function SettingsView() {
  const [overlayState, setOverlayState] = useState<OverlayState>({
    visible: false,
    click_through: false,
  });
  const [settings, setSettings] = useState<OverlaySettings>(() =>
    loadOverlaySettings()
  );
  const [hotkeys, setHotkeys] = useState<HotkeyConfig>({
    toggle_recording: "Ctrl+Shift+R",
    toggle_overlay: "Ctrl+Shift+O",
    toggle_click_through: "Ctrl+Shift+L",
  });
  const [message, setMessage] = useState("");

  useEffect(() => {
    getOverlayState()
      .then(setOverlayState)
      .catch(() => {});
    getHotkeys()
      .then(setHotkeys)
      .catch(() => {});

    let unlisten: (() => void) | undefined;
    onOverlayStateChanged(setOverlayState)
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});
    return () => unlisten?.();
  }, []);

  const updateSetting = (patch: Partial<OverlaySettings>) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    void saveOverlaySettings(next);
  };

  const handleSaveHotkeys = async () => {
    try {
      const updated = await updateHotkeys(hotkeys);
      setHotkeys(updated);
      setMessage("Global hotkeys updated");
    } catch (err) {
      setMessage(String(err));
    }
  };

  return (
    <section>
      <h2>Overlay & Hotkey Settings</h2>

      <fieldset>
        <legend>Overlay Window</legend>
        <button
          onClick={() =>
            void toggleOverlay()
              .then(setOverlayState)
              .catch((e) => setMessage(String(e)))
          }
        >
          {overlayState.visible ? "Hide Overlay" : "Show Overlay"}
        </button>{" "}
        <label>
          <input
            type="checkbox"
            checked={overlayState.click_through}
            onChange={(e) =>
              void setOverlayClickThrough(e.target.checked)
                .then(setOverlayState)
                .catch((err) => setMessage(String(err)))
            }
          />
          Click-through mode
        </label>

        <div>
          <label>
            Font Size ({settings.fontSize}px):{" "}
            <input
              type="range"
              min={14}
              max={48}
              value={settings.fontSize}
              onChange={(e) =>
                updateSetting({ fontSize: Number(e.target.value) })
              }
            />
          </label>
        </div>

        <div>
          <label>
            Opacity ({Math.round(settings.opacity * 100)}%):{" "}
            <input
              type="range"
              min={0.2}
              max={1}
              step={0.05}
              value={settings.opacity}
              onChange={(e) =>
                updateSetting({ opacity: Number(e.target.value) })
              }
            />
          </label>
        </div>

        <div>
          <label>
            Max Visible Lines ({settings.maxLines}):{" "}
            <input
              type="range"
              min={1}
              max={8}
              value={settings.maxLines}
              onChange={(e) =>
                updateSetting({ maxLines: Number(e.target.value) })
              }
            />
          </label>
        </div>

        <div>
          Snap Position:{" "}
          {SNAP_POSITIONS.map((pos) => (
            <button
              key={pos}
              onClick={() =>
                void snapOverlay(pos).catch((e) => setMessage(String(e)))
              }
            >
              {pos}
            </button>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend>Global Hotkeys</legend>
        <div>
          <label>
            Start / Pause Recording:{" "}
            <input
              value={hotkeys.toggle_recording}
              onChange={(e) =>
                setHotkeys({ ...hotkeys, toggle_recording: e.target.value })
              }
            />
          </label>
        </div>
        <div>
          <label>
            Toggle Overlay Visibility:{" "}
            <input
              value={hotkeys.toggle_overlay}
              onChange={(e) =>
                setHotkeys({ ...hotkeys, toggle_overlay: e.target.value })
              }
            />
          </label>
        </div>
        <div>
          <label>
            Toggle Click-Through:{" "}
            <input
              value={hotkeys.toggle_click_through}
              onChange={(e) =>
                setHotkeys({ ...hotkeys, toggle_click_through: e.target.value })
              }
            />
          </label>
        </div>
        <button onClick={() => void handleSaveHotkeys()}>Save Hotkeys</button>
      </fieldset>

      {message && <p>{message}</p>}
    </section>
  );
}
