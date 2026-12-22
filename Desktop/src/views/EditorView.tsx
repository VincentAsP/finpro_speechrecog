import { useEffect, useRef, useState } from "react";
import {
  deleteRecordingAudio,
  getRecording,
  getRecordingAudioUrl,
  listFolders,
  updateRecording,
  updateRecordingSegments,
} from "../api";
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
  const segmentRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const [recording, setRecording] = useState<RecordingDetail | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [title, setTitle] = useState("");
  const [folderId, setFolderId] = useState<number | null>(null);
  const [tagsInput, setTagsInput] = useState("");
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [highlightedSegmentId, setHighlightedSegmentId] = useState<
    number | null
  >(initialSegmentId ?? null);
  const [activeSegmentId, setActiveSegmentId] = useState<number | null>(null);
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
  }, [initialSeekSec, recording]);

  useEffect(() => {
    setHighlightedSegmentId(initialSegmentId ?? null);
    if (initialSegmentId !== undefined && recording) {
      const target = segmentRefs.current[initialSegmentId];
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [initialSegmentId, recording]);

  const handleTimeUpdate = () => {
    const t = audioRef.current?.currentTime;
    if (t === undefined) return;
    const match = segments.find((s) => t >= s.start_sec && t <= s.end_sec);
    setActiveSegmentId(match ? match.id : null);
  };

  const seekTo = (sec: number) => {
    if (!audioRef.current) return;
    audioRef.current.currentTime = sec;
    void audioRef.current.play().catch(() => {});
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
    setStatusMsg("Metadata saved");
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
    setStatusMsg("Transcript edits saved");
  };

  const handleCopy = async (withTimestamps: boolean) => {
    const text = withTimestamps
      ? segments.map((s) => `[${formatTime(s.start_sec)}] ${s.text}`).join("\n")
      : segments.map((s) => s.text).join(" ");
    await navigator.clipboard.writeText(text);
    setStatusMsg("Copied to clipboard");
  };

  if (!recording) return <p>Loading recording...</p>;

  return (
    <section>
      <button onClick={onBack}>Back to Library</button>
      <h2>Edit & Review Recording</h2>

      <fieldset>
        <legend>Metadata</legend>
        <input value={title} onChange={(e) => setTitle(e.target.value)} />{" "}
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
        />{" "}
        <button onClick={() => void handleSaveMeta()}>Save Metadata</button>
      </fieldset>

      {recording.has_audio ? (
        <div>
          <audio
            ref={audioRef}
            controls
            src={getRecordingAudioUrl(recording.id)}
            onTimeUpdate={handleTimeUpdate}
          />
          <button
            onClick={async () => {
              const updated = await deleteRecordingAudio(recording.id);
              setRecording(updated);
              setStatusMsg("Audio deleted, transcript kept");
            }}
          >
            Delete audio, keep transcript
          </button>
        </div>
      ) : (
        <p>No audio attached (transcript only).</p>
      )}

      <div>
        <button onClick={() => void handleCopy(false)}>Copy Plain Text</button>
        <button onClick={() => void handleCopy(true)}>
          Copy With Timestamps
        </button>
        <button onClick={() => void handleSaveSegments()}>
          Save Transcript Edits
        </button>
      </div>

      <div>
        <h3>Segments (click timestamp to seek)</h3>
        {segments.map((seg, idx) => {
          const isHighlighted = highlightedSegmentId === seg.id;
          const isActive = activeSegmentId === seg.id;
          return (
            <div
              key={seg.id}
              ref={(el) => {
                segmentRefs.current[seg.id] = el;
              }}
              data-highlighted={isHighlighted ? "true" : undefined}
              data-active={isActive ? "true" : undefined}
              style={
                isHighlighted || isActive
                  ? { outline: "2px solid currentColor", padding: "2px" }
                  : undefined
              }
            >
              <button onClick={() => seekTo(seg.start_sec)}>
                {formatTime(seg.start_sec)}
              </button>{" "}
              <input
                value={seg.text}
                onChange={(e) => {
                  const next = [...segments];
                  next[idx] = { ...seg, text: e.target.value };
                  setSegments(next);
                }}
              />
            </div>
          );
        })}
      </div>

      {statusMsg && <p>{statusMsg}</p>}
    </section>
  );
}
