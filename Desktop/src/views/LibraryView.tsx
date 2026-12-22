import { useEffect, useState } from "react";
import {
  createFolder,
  deleteFolder,
  deleteRecording,
  deleteRecordingAudio,
  getStorageSummary,
  listFolders,
  listRecordings,
  listTags,
  updateRecording,
} from "../api";
import type {
  Folder,
  RecordingSummary,
  StorageSummary,
  TagItem,
} from "../types";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** idx).toFixed(1)} ${units[idx]}`;
}

export function LibraryView({
  onOpenRecording,
}: {
  onOpenRecording: (
    id: string,
    seekSec?: number,
    highlightSegmentId?: number
  ) => void;
}) {
  const [recordings, setRecordings] = useState<RecordingSummary[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [tags, setTags] = useState<TagItem[]>([]);
  const [storage, setStorage] = useState<StorageSummary | null>(null);

  // Filters
  const [q, setQ] = useState("");
  const [folderId, setFolderId] = useState<number | null>(null);
  const [tag, setTag] = useState("");
  const [favoriteOnly, setFavoriteOnly] = useState(false);
  const [audioFilter, setAudioFilter] = useState<"all" | "with" | "without">("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [minDuration, setMinDuration] = useState("");
  const [maxDuration, setMaxDuration] = useState("");
  const [newFolderName, setNewFolderName] = useState("");

  const refresh = async () => {
    const [recRes, folderRes, tagRes, storageRes] = await Promise.all([
      listRecordings({
        q: q || undefined,
        folder_id: folderId,
        tag: tag || undefined,
        favorite: favoriteOnly ? true : undefined,
        has_audio:
          audioFilter === "all" ? undefined : audioFilter === "with",
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        min_duration: minDuration ? Number(minDuration) : undefined,
        max_duration: maxDuration ? Number(maxDuration) : undefined,
      }),
      listFolders(),
      listTags(),
      getStorageSummary(),
    ]);
    setRecordings(recRes.recordings);
    setFolders(folderRes.folders);
    setTags(tagRes.tags);
    setStorage(storageRes);
  };

  useEffect(() => {
    void refresh();
  }, [
    q,
    folderId,
    tag,
    favoriteOnly,
    audioFilter,
    dateFrom,
    dateTo,
    minDuration,
    maxDuration,
  ]);

  const handleCreateFolder = async () => {
    if (!newFolderName.trim()) return;
    await createFolder(newFolderName.trim());
    setNewFolderName("");
    await refresh();
  };

  return (
    <section>
      <h2>Library & Search</h2>

      {storage && (
        <p>
          Storage: {storage.total_recordings} recordings (
          {storage.recordings_with_audio} with audio,{" "}
          {formatBytes(storage.total_audio_bytes)})
        </p>
      )}

      <fieldset>
        <legend>Search & Filters</legend>
        <input
          placeholder="Full-text search transcripts..."
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />{" "}
        <select
          value={folderId ?? ""}
          onChange={(e) =>
            setFolderId(e.target.value ? Number(e.target.value) : null)
          }
        >
          <option value="">All Folders</option>
          {folders.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name} ({f.recording_count})
            </option>
          ))}
        </select>{" "}
        <select value={tag} onChange={(e) => setTag(e.target.value)}>
          <option value="">All Tags</option>
          {tags.map((t) => (
            <option key={t.name} value={t.name}>
              #{t.name} ({t.recording_count})
            </option>
          ))}
        </select>{" "}
        <select
          value={audioFilter}
          onChange={(e) =>
            setAudioFilter(e.target.value as "all" | "with" | "without")
          }
        >
          <option value="all">Audio: All</option>
          <option value="with">With Audio</option>
          <option value="without">Transcript Only</option>
        </select>{" "}
        <label>
          <input
            type="checkbox"
            checked={favoriteOnly}
            onChange={(e) => setFavoriteOnly(e.target.checked)}
          />
          Favorites only
        </label>
        <div>
          <label>
            From: <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </label>{" "}
          <label>
            To: <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </label>{" "}
          <label>
            Min sec:{" "}
            <input
              type="number"
              value={minDuration}
              onChange={(e) => setMinDuration(e.target.value)}
            />
          </label>{" "}
          <label>
            Max sec:{" "}
            <input
              type="number"
              value={maxDuration}
              onChange={(e) => setMaxDuration(e.target.value)}
            />
          </label>
        </div>
      </fieldset>

      <fieldset>
        <legend>Folders</legend>
        <input
          placeholder="New folder name"
          value={newFolderName}
          onChange={(e) => setNewFolderName(e.target.value)}
        />
        <button onClick={() => void handleCreateFolder()}>Add Folder</button>
        <ul>
          {folders.map((f) => (
            <li key={f.id}>
              {f.name} ({f.recording_count}){" "}
              <button
                onClick={async () => {
                  await deleteFolder(f.id);
                  if (folderId === f.id) setFolderId(null);
                  await refresh();
                }}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </fieldset>

      <ul>
        {recordings.map((rec) => (
          <li key={rec.id}>
            <strong>{rec.title}</strong> ({rec.duration_sec}s) |{" "}
            {rec.has_audio ? formatBytes(rec.audio_size_bytes) : "No audio"} |{" "}
            Tags: {rec.tags.join(", ") || "-"}
            <div>
              <button onClick={() => onOpenRecording(rec.id)}>Open</button>
              <button
                onClick={async () => {
                  await updateRecording(rec.id, { is_favorite: !rec.is_favorite });
                  await refresh();
                }}
              >
                {rec.is_favorite ? "Unfavorite" : "Favorite"}
              </button>
              {rec.has_audio && (
                <button
                  onClick={async () => {
                    await deleteRecordingAudio(rec.id);
                    await refresh();
                  }}
                >
                  Delete audio, keep transcript
                </button>
              )}
              <button
                onClick={async () => {
                  await deleteRecording(rec.id);
                  await refresh();
                }}
              >
                Delete
              </button>
            </div>
            {rec.matches && rec.matches.length > 0 && (
              <ul>
                {rec.matches.map((m) => (
                  <li key={m.segment_id}>
                    <button
                      onClick={() =>
                        onOpenRecording(rec.id, m.start_sec, m.segment_id)
                      }
                    >
                      Jump ({m.start_sec}s)
                    </button>{" "}
                    <span dangerouslySetInnerHTML={{ __html: m.snippet }} />
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
