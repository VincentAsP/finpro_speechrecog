import { useEffect, useState } from "react";
import {
  discardRecord,
  getAudioDevices,
  getLanguages,
  getSessionState,
  listFolders,
  pauseRecord,
  resumeRecord,
  saveDraft,
  setAudioConfig,
  setLanguage,
  startRecord,
  stopRecord,
} from "../api";
import { onToggleRecordingHotkey, toggleOverlay } from "../tauriCommands";
import type {
  AudioDevicesResponse,
  CaptureMode,
  Folder,
  LanguageOption,
} from "../types";
import { useTranscriptionSocket } from "../websocket";

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function LiveView({
  onSaved,
}: {
  onSaved: (recordingId: string) => void;
}) {
  const { connected, status, segments, interim, detectedLanguage, rms } =
    useTranscriptionSocket();

  const [devices, setDevices] = useState<AudioDevicesResponse | null>(null);
  const [captureMode, setCaptureMode] = useState<CaptureMode>("mic");
  const [micDevice, setMicDevice] = useState<number | null>(null);
  const [loopbackDevice, setLoopbackDevice] = useState<number | null>(null);
  const [languages, setLanguages] = useState<LanguageOption[]>([]);
  const [selectedLanguage, setSelectedLanguage] = useState("auto");
  const [folders, setFolders] = useState<Folder[]>([]);

  // Draft save form state
  const [title, setTitle] = useState("");
  const [folderId, setFolderId] = useState<number | null>(null);
  const [tagsInput, setTagsInput] = useState("");
  const [saveAudio, setSaveAudio] = useState(true);
  const [saveTranscript, setSaveTranscript] = useState(true);
  const [message, setMessage] = useState("");

  useEffect(() => {
    Promise.all([
      getAudioDevices(),
      getLanguages(),
      getSessionState(),
      listFolders(),
    ])
      .then(([devRes, langRes, stateRes, folderRes]) => {
        setDevices(devRes);
        setLanguages(langRes.languages);
        setSelectedLanguage(langRes.current);
        setCaptureMode(stateRes.audio_config.capture_mode);
        setMicDevice(stateRes.audio_config.mic_device);
        setLoopbackDevice(stateRes.audio_config.loopback_device);
        setFolders(folderRes.folders);
      })
      .catch((err) => setMessage(String(err)));
  }, []);

  useEffect(() => {
    let unlisten: (() => void) | undefined;
    onToggleRecordingHotkey(() => {
      if (status === "recording") {
        void pauseRecord();
      } else if (status === "paused") {
        void resumeRecord();
      } else {
        void startRecord();
      }
    })
      .then((fn) => {
        unlisten = fn;
      })
      .catch(() => {});
    return () => unlisten?.();
  }, [status]);

  const handleAudioConfigChange = async (next: {
    capture_mode?: CaptureMode;
    mic_device?: number | null;
    loopback_device?: number | null;
  }) => {
    try {
      const updated = await setAudioConfig(next);
      setCaptureMode(updated.capture_mode);
      setMicDevice(updated.mic_device);
      setLoopbackDevice(updated.loopback_device);
    } catch (err) {
      setMessage(String(err));
    }
  };

  const handleLanguageChange = async (lang: string) => {
    setSelectedLanguage(lang);
    await setLanguage(lang);
  };

  const handleCopy = async () => {
    const full = [...segments.map((s) => s.text), interim]
      .filter(Boolean)
      .join(" ");
    await navigator.clipboard.writeText(full);
    setMessage("Copied to clipboard");
  };

  const handleSaveDraft = async () => {
    try {
      const tags = tagsInput
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const saved = await saveDraft({
        title,
        save_audio: saveAudio,
        save_transcript: saveTranscript,
        folder_id: folderId,
        tags,
      });
      setTitle("");
      setTagsInput("");
      setMessage(`Saved "${saved.title}"`);
      onSaved(saved.id);
    } catch (err) {
      setMessage(String(err));
    }
  };

  return (
    <section>
      <h2>Live Transcription</h2>
      <p>
        WS: {connected ? "Connected" : "Disconnected"} | Status: {status} |
        Detected: {detectedLanguage ?? "-"}
      </p>

      <div>
        <button onClick={() => void startRecord()} disabled={status === "recording"}>
          Start
        </button>
        <button onClick={() => void pauseRecord()} disabled={status !== "recording"}>
          Pause
        </button>
        <button onClick={() => void resumeRecord()} disabled={status !== "paused"}>
          Resume
        </button>
        <button
          onClick={() => void stopRecord()}
          disabled={status !== "recording" && status !== "paused"}
        >
          Stop
        </button>
        <button onClick={() => void discardRecord()}>Clear audio and text</button>
        <button onClick={() => void toggleOverlay().catch(() => {})}>
          Toggle Overlay
        </button>
        <button onClick={() => void handleCopy()}>Copy Transcript</button>
      </div>

      <div>
        <label>
          Mic Level: <progress max={1} value={Math.min(1, rms * 4)} />{" "}
          {Math.round(Math.min(1, rms * 4) * 100)}%
        </label>
      </div>

      <fieldset>
        <legend>Audio & Language</legend>
        <label>
          Mode:{" "}
          <select
            value={captureMode}
            onChange={(e) =>
              void handleAudioConfigChange({
                capture_mode: e.target.value as CaptureMode,
              })
            }
          >
            <option value="mic">Microphone Only</option>
            <option value="system" disabled={!devices?.supports_loopback}>
              System Audio Only
            </option>
            <option value="mixed" disabled={!devices?.supports_loopback}>
              Mic + System Mixed
            </option>
          </select>
        </label>{" "}
        <label>
          Mic:{" "}
          <select
            value={micDevice ?? ""}
            onChange={(e) =>
              void handleAudioConfigChange({
                mic_device: e.target.value ? Number(e.target.value) : null,
              })
            }
          >
            <option value="">Default Mic</option>
            {devices?.mics.map((d) => (
              <option key={d.index} value={d.index}>
                {d.name}
              </option>
            ))}
          </select>
        </label>{" "}
        <label>
          Loopback:{" "}
          <select
            value={loopbackDevice ?? ""}
            disabled={!devices?.supports_loopback}
            onChange={(e) =>
              void handleAudioConfigChange({
                loopback_device: e.target.value ? Number(e.target.value) : null,
              })
            }
          >
            <option value="">Default Loopback</option>
            {devices?.loopbacks.map((d) => (
              <option key={d.index} value={d.index}>
                {d.name}
              </option>
            ))}
          </select>
        </label>{" "}
        <label>
          Language:{" "}
          <select
            value={selectedLanguage}
            onChange={(e) => void handleLanguageChange(e.target.value)}
          >
            {languages.map((lang) => (
              <option key={lang.code} value={lang.code}>
                {lang.label}
              </option>
            ))}
          </select>
        </label>
      </fieldset>

      {status === "draft" && (
        <fieldset>
          <legend>Save Draft Recording</legend>
          <input
            placeholder="Recording title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />{" "}
          <select
            value={folderId ?? ""}
            onChange={(e) =>
              setFolderId(e.target.value ? Number(e.target.value) : null)
            }
          >
            <option value="">No folder</option>
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>{" "}
          <input
            placeholder="Tags (comma-separated)"
            value={tagsInput}
            onChange={(e) => setTagsInput(e.target.value)}
          />
          <div>
            <label>
              <input
                type="checkbox"
                checked={saveAudio}
                onChange={(e) => setSaveAudio(e.target.checked)}
              />
              Save Audio (.wav)
            </label>{" "}
            <label>
              <input
                type="checkbox"
                checked={saveTranscript}
                onChange={(e) => setSaveTranscript(e.target.checked)}
              />
              Save Transcript
            </label>
          </div>
          <button
            onClick={() => void handleSaveDraft()}
            disabled={!saveAudio && !saveTranscript}
          >
            Save
          </button>
          <button onClick={() => void discardRecord()}>Discard</button>
        </fieldset>
      )}

      <div>
        <h3>Live Transcript</h3>
        {segments.map((seg) => (
          <p key={seg.id}>
            <small>[{formatTime(seg.start_sec)}]</small> {seg.text}
          </p>
        ))}
        {interim && (
          <p style={{ opacity: 0.55, fontStyle: "italic" }}>{interim}</p>
        )}
      </div>

      {message && <p>{message}</p>}
    </section>
  );
}
