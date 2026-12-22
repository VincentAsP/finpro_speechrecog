import { useEffect, useRef, useState } from "react";
import {
  deleteRecordingAudio,
  getRecording,
  getRecordingAudioUrl,
  listFolders,
  updateRecording,
  updateRecordingSegments,
} from "../api";
import { BackIcon, CopyIcon, TrashIcon } from "../components/Icons";
import type { Folder, RecordingDetail, TranscriptSegment } from "../types";

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function EditorView({
  recordingId,
  initialSeekSec,
  initialSegmentId,
  onBack,
}: {
  recordingId: string;
  initialSeekSec?: number;
  initialSegmentId?: number;
  onBack: () => void;
}) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const segRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const [recording, setRecording] = useState<RecordingDetail | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [title, setTitle] = useState("");
  const [folderId, setFolderId] = useState<number | null>(null);
  const [tagsInput, setTagsInput] = useState("");
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [activeSegId, setActiveSegId] = useState<number | null>(
    initialSegmentId ?? null
  );
  const [statusMsg, setStatusMsg] = useState("");

  useEffect(() => {
    Promise.all([getRecording(recordingId), listFolders()]).then(
      ([rec, folderRes]) => {
        setRecording(rec);
        setTitle(rec.title);
        setFolderId(rec.folder_id);
        setTagsInput(rec.tags.join(", "));
        setSegments(rec.segments);
        setFolders(folderRes.folders);
      }
    );
  }, [recordingId]);

  useEffect(() => {
    if (initialSeekSec !== undefined && audioRef.current) {
      audioRef.current.currentTime = initialSeekSec;
    }
    if (initialSegmentId !== undefined) {
      setActiveSegId(initialSegmentId);
      segRefs.current[initialSegmentId]?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }
  }, [initialSeekSec, initialSegmentId, recording]);

  const showNotice = (msg: string) => {
    setStatusMsg(msg);
    setTimeout(() => setStatusMsg((cur) => (cur === msg ? "" : cur)), 2500);
  };

  const seekTo = (sec: number, segId: number) => {
    setActiveSegId(segId);
    if (!audioRef.current) return;
    audioRef.current.currentTime = sec;
    void audioRef.current.play().catch(() => {});
  };

  const handleTimeUpdate = () => {
    if (!audioRef.current) return;
    const t = audioRef.current.currentTime;
    const match = segments.find((s) => t >= s.start_sec && t <= s.end_sec);
    if (match) setActiveSegId(match.id);
  };

  const handleSaveMeta = async () => {
    const tags = tagsInput
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);
    const updated = await updateRecording(recordingId, {
      title,
      folder_id: folderId,
      tags,
    });
    setRecording(updated);
    showNotice("Metadata saved");
  };

  const handleSaveSegments = async () => {
    const updated = await updateRecordingSegments(
      recordingId,
      segments.map((s) => ({
        start_sec: s.start_sec,
        end_sec: s.end_sec,
        text: s.text,
      }))
    );
    setRecording(updated);
    setSegments(updated.segments);
    showNotice("Transcript edits saved");
  };

  const handleCopy = async (withTimestamps: boolean) => {
    const text = withTimestamps
      ? segments.map((s) => `[${formatTime(s.start_sec)}] ${s.text}`).join("\n")
      : segments.map((s) => s.text).join(" ");
    await navigator.clipboard.writeText(text);
    showNotice("Copied to clipboard");
  };

  if (!recording) {
    return (
      <div className="view-scroll">
        <p className="muted">Loading recording...</p>
      </div>
    );
  }

  return (
    <>
      <div className="view-scroll">
        <div className="view-stack">
          <div className="row-between">
            <button className="btn" onClick={onBack}>
              <BackIcon small />
              <span>Library</span>
            </button>

            <div className="row">
              <button className="btn" onClick={() => void handleCopy(false)}>
                <CopyIcon small />
                <span>Copy Text</span>
              </button>
              <button className="btn" onClick={() => void handleCopy(true)}>
                Copy w/ Timestamps
              </button>
              <button
                className="btn btn-primary"
                onClick={() => void handleSaveSegments()}
              >
                Save Edits
              </button>
            </div>
          </div>

          <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="row-between">
              <div className="grid-3" style={{ flex: 1 }}>
                <input
                  className="input"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Recording title"
                />
                <select
                  className="select"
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
                </select>
                <input
                  className="input"
                  placeholder="Tags (comma-separated)"
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                />
              </div>
              <button className="btn" onClick={() => void handleSaveMeta()}>
                Save Info
              </button>
            </div>

            {recording.has_audio ? (
              <div className="row">
                <audio
                  ref={audioRef}
                  className="audio-player"
                  style={{ flex: 1 }}
                  controls
                  src={getRecordingAudioUrl(recording.id)}
                  onTimeUpdate={handleTimeUpdate}
                />
                <button
                  className="btn btn-icon btn-ghost"
                  title="Delete audio, keep transcript"
                  aria-label="Delete audio, keep transcript"
                  onClick={async () => {
                    const updated = await deleteRecordingAudio(recording.id);
                    setRecording(updated);
                    showNotice("Audio deleted, transcript kept");
                  }}
                >
                  <TrashIcon small />
                </button>
              </div>
            ) : (
              <span className="muted" style={{ fontSize: 12, fontStyle: "italic" }}>
                No audio attached — transcript remains editable and searchable.
              </span>
            )}
          </div>

          <div className="panel">
            <div className="panel-header">
              <span>Transcript Segments</span>
              <span>Click timestamp to seek · Edit inline</span>
            </div>

            {segments.map((seg, idx) => (
              <div
                key={seg.id}
                ref={(el) => {
                  segRefs.current[seg.id] = el;
                }}
                className={`segment-row ${activeSegId === seg.id ? "highlighted" : ""}`}
              >
                <button
                  className="btn mono"
                  style={{ padding: "3px 7px", fontSize: 11 }}
                  onClick={() => seekTo(seg.start_sec, seg.id)}
                >
                  {formatTime(seg.start_sec)}
                </button>
                <input
                  className="segment-input"
                  value={seg.text}
                  onChange={(e) => {
                    const next = [...segments];
                    next[idx] = { ...seg, text: e.target.value };
                    setSegments(next);
                  }}
                />
              </div>
            ))}

            {segments.length === 0 && (
              <p className="muted" style={{ fontSize: 13 }}>
                No transcript segments saved for this recording.
              </p>
            )}
          </div>
        </div>
      </div>

      {statusMsg && <div className="status-banner">{statusMsg}</div>}
    </>
  );
}
