import json
import logging
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import StorageConfig

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recordings (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    language TEXT,
    folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
    is_favorite INTEGER NOT NULL DEFAULT 0,
    audio_path TEXT,
    audio_size_bytes INTEGER NOT NULL DEFAULT 0,
    has_audio INTEGER NOT NULL DEFAULT 0,
    has_transcript INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    seq_index INTEGER NOT NULL,
    start_sec REAL NOT NULL,
    end_sec REAL NOT NULL,
    text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_segments_recording_seq
    ON segments(recording_id, seq_index);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS recording_tags (
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (recording_id, tag_id)
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5(
    text,
    content='segments',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS segments_ai AFTER INSERT ON segments BEGIN
    INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
END;

CREATE TRIGGER IF NOT EXISTS segments_ad AFTER DELETE ON segments BEGIN
    INSERT INTO segments_fts(segments_fts, rowid, text)
    VALUES ('delete', old.id, old.text);
END;

CREATE TRIGGER IF NOT EXISTS segments_au AFTER UPDATE ON segments BEGIN
    INSERT INTO segments_fts(segments_fts, rowid, text)
    VALUES ('delete', old.id, old.text);
    INSERT INTO segments_fts(rowid, text) VALUES (new.id, new.text);
END;
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _build_fts_query(raw_query: str) -> str:
    """Sanitize a free-text query into a safe FTS5 prefix MATCH expression."""
    tokens = re.findall(r"\w+", raw_query, flags=re.UNICODE)
    if not tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in tokens)


class RecordingStorage:
    """SQLite + FTS5 persistence layer for recordings, segments, folders, tags, and WAV files."""

    def __init__(self, config: StorageConfig | None = None) -> None:
        self.config = config or StorageConfig()
        self.config.ensure_dirs()
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.config.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def allocate_audio_path(self, recording_id: str) -> Path:
        self.config.ensure_dirs()
        return self.config.audio_dir / f"{recording_id}.wav"

    def generate_recording_id(self) -> str:
        return uuid.uuid4().hex[:12]

    def _sync_tags(
        self, conn: sqlite3.Connection, recording_id: str, tag_names: list[str]
    ) -> None:
        conn.execute(
            "DELETE FROM recording_tags WHERE recording_id = ?", (recording_id,)
        )
        cleaned = sorted({t.strip() for t in tag_names if t and t.strip()})
        for name in cleaned:
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
            row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (name,)
            ).fetchone()
            if row:
                conn.execute(
                    "INSERT OR IGNORE INTO recording_tags (recording_id, tag_id) VALUES (?, ?)",
                    (recording_id, row["id"]),
                )

    def _get_tags_for_recording(
        self, conn: sqlite3.Connection, recording_id: str
    ) -> list[str]:
        rows = conn.execute(
            """
            SELECT t.name
            FROM tags t
            JOIN recording_tags rt ON rt.tag_id = t.id
            WHERE rt.recording_id = ?
            ORDER BY t.name ASC
            """,
            (recording_id,),
        ).fetchall()
        return [str(r["name"]) for r in rows]

    def _format_recording(
        self, conn: sqlite3.Connection, row: sqlite3.Row, include_segments: bool = False
    ) -> dict[str, Any]:
        rec_id = str(row["id"])
        result: dict[str, Any] = {
            "id": rec_id,
            "title": str(row["title"]),
            "created_at": str(row["created_at"]),
            "duration_sec": float(row["duration_sec"]),
            "language": row["language"],
            "folder_id": row["folder_id"],
            "folder_name": row["folder_name"] if "folder_name" in row.keys() else None,
            "is_favorite": bool(row["is_favorite"]),
            "audio_size_bytes": int(row["audio_size_bytes"]),
            "has_audio": bool(row["has_audio"]),
            "has_transcript": bool(row["has_transcript"]),
            "tags": self._get_tags_for_recording(conn, rec_id),
        }
        if include_segments:
            seg_rows = conn.execute(
                """
                SELECT id, seq_index, start_sec, end_sec, text
                FROM segments
                WHERE recording_id = ?
                ORDER BY seq_index ASC
                """,
                (rec_id,),
            ).fetchall()
            result["segments"] = [
                {
                    "id": int(s["id"]),
                    "seq_index": int(s["seq_index"]),
                    "start_sec": float(s["start_sec"]),
                    "end_sec": float(s["end_sec"]),
                    "text": str(s["text"]),
                }
                for s in seg_rows
            ]
        return result

    # ------------------------------------------------------------------
    # Recordings CRUD
    # ------------------------------------------------------------------

    def save_recording(
        self,
        recording_id: str,
        title: str,
        duration_sec: float,
        language: str | None,
        segments: list[dict[str, Any]],
        audio_path: Path | None,
        audio_size_bytes: int,
        save_audio: bool,
        save_transcript: bool,
        folder_id: int | None = None,
        tags: list[str] | None = None,
        is_favorite: bool = False,
    ) -> dict[str, Any]:
        has_audio = bool(save_audio and audio_path is not None and audio_size_bytes > 0)
        has_transcript = bool(save_transcript and len(segments) > 0)
        created_at = _utc_now_iso()

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO recordings (
                    id, title, created_at, duration_sec, language,
                    folder_id, is_favorite, audio_path, audio_size_bytes,
                    has_audio, has_transcript
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    recording_id,
                    title.strip() or f"Recording {created_at}",
                    created_at,
                    float(duration_sec),
                    language,
                    folder_id,
                    1 if is_favorite else 0,
                    str(audio_path) if has_audio else None,
                    int(audio_size_bytes) if has_audio else 0,
                    1 if has_audio else 0,
                    1 if has_transcript else 0,
                ),
            )

            if save_transcript:
                for idx, seg in enumerate(segments):
                    text = str(seg.get("text", "")).strip()
                    if not text:
                        continue
                    conn.execute(
                        """
                        INSERT INTO segments (recording_id, seq_index, start_sec, end_sec, text)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            recording_id,
                            idx,
                            float(seg.get("start_sec", 0.0)),
                            float(seg.get("end_sec", 0.0)),
                            text,
                        ),
                    )

            if tags:
                self._sync_tags(conn, recording_id, tags)

        rec = self.get_recording(recording_id)
        assert rec is not None
        return rec

    def get_recording(self, recording_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT r.*, f.name AS folder_name
                FROM recordings r
                LEFT JOIN folders f ON f.id = r.folder_id
                WHERE r.id = ?
                """,
                (recording_id,),
            ).fetchone()
            if row is None:
                return None
            return self._format_recording(conn, row, include_segments=True)

    def get_recording_audio_path(self, recording_id: str) -> Path | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT audio_path, has_audio FROM recordings WHERE id = ?",
                (recording_id,),
            ).fetchone()
            if row is None or not row["has_audio"] or not row["audio_path"]:
                return None
            path = Path(str(row["audio_path"]))
            return path if path.exists() else None

    def list_recordings(
        self,
        q: str | None = None,
        folder_id: int | None = None,
        tag: str | None = None,
        favorite: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        min_duration: float | None = None,
        max_duration: float | None = None,
        has_audio: bool | None = None,
    ) -> list[dict[str, Any]]:
        where_clauses: list[str] = []
        params: list[Any] = []

        if folder_id is not None:
            where_clauses.append("r.folder_id = ?")
            params.append(folder_id)
        if favorite is not None:
            where_clauses.append("r.is_favorite = ?")
            params.append(1 if favorite else 0)
        if date_from:
            where_clauses.append("r.created_at >= ?")
            params.append(date_from)
        if date_to:
            where_clauses.append("r.created_at <= ?")
            params.append(date_to)
        if min_duration is not None:
            where_clauses.append("r.duration_sec >= ?")
            params.append(min_duration)
        if max_duration is not None:
            where_clauses.append("r.duration_sec <= ?")
            params.append(max_duration)
        if has_audio is not None:
            where_clauses.append("r.has_audio = ?")
            params.append(1 if has_audio else 0)
        if tag:
            where_clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM recording_tags rt
                    JOIN tags t ON t.id = rt.tag_id
                    WHERE rt.recording_id = r.id AND LOWER(t.name) = LOWER(?)
                )
                """
            )
            params.append(tag.strip())

        fts_query = _build_fts_query(q) if q and q.strip() else ""
        matches_by_rec: dict[str, list[dict[str, Any]]] = {}

        with self._connect() as conn:
            if fts_query:
                match_rows = conn.execute(
                    """
                    SELECT
                        s.id AS segment_id,
                        s.recording_id,
                        s.start_sec,
                        s.end_sec,
                        snippet(segments_fts, 0, '<mark>', '</mark>', '...', 18) AS snippet
                    FROM segments_fts
                    JOIN segments s ON s.id = segments_fts.rowid
                    WHERE segments_fts MATCH ?
                    ORDER BY bm25(segments_fts)
                    """,
                    (fts_query,),
                ).fetchall()
                for m in match_rows:
                    rec_id = str(m["recording_id"])
                    matches_by_rec.setdefault(rec_id, []).append(
                        {
                            "segment_id": int(m["segment_id"]),
                            "start_sec": float(m["start_sec"]),
                            "end_sec": float(m["end_sec"]),
                            "snippet": str(m["snippet"]),
                        }
                    )

                title_like = f"%{q.strip()}%"
                if matches_by_rec:
                    placeholders = ",".join("?" for _ in matches_by_rec)
                    where_clauses.append(
                        f"(r.id IN ({placeholders}) OR r.title LIKE ?)"
                    )
                    params.extend(matches_by_rec.keys())
                    params.append(title_like)
                else:
                    where_clauses.append("r.title LIKE ?")
                    params.append(title_like)

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            rows = conn.execute(
                f"""
                SELECT r.*, f.name AS folder_name
                FROM recordings r
                LEFT JOIN folders f ON f.id = r.folder_id
                {where_sql}
                ORDER BY r.created_at DESC
                """,
                params,
            ).fetchall()

            results: list[dict[str, Any]] = []
            for row in rows:
                item = self._format_recording(conn, row, include_segments=False)
                if fts_query:
                    item["matches"] = matches_by_rec.get(item["id"], [])
                results.append(item)
            return results

    def update_recording(
        self,
        recording_id: str,
        title: str | None = None,
        folder_id: int | None = None,
        update_folder: bool = False,
        is_favorite: bool | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT id FROM recordings WHERE id = ?", (recording_id,)
            ).fetchone()
            if exists is None:
                return None

            sets: list[str] = []
            params: list[Any] = []
            if title is not None:
                sets.append("title = ?")
                params.append(title.strip())
            if update_folder:
                sets.append("folder_id = ?")
                params.append(folder_id)
            if is_favorite is not None:
                sets.append("is_favorite = ?")
                params.append(1 if is_favorite else 0)

            if sets:
                params.append(recording_id)
                conn.execute(
                    f"UPDATE recordings SET {', '.join(sets)} WHERE id = ?", params
                )

            if tags is not None:
                self._sync_tags(conn, recording_id, tags)

        return self.get_recording(recording_id)

    def update_segments(
        self, recording_id: str, segments: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        """Replace/save manually edited transcript segments (keeps FTS5 synced via triggers)."""
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT id FROM recordings WHERE id = ?", (recording_id,)
            ).fetchone()
            if exists is None:
                return None

            conn.execute(
                "DELETE FROM segments WHERE recording_id = ?", (recording_id,)
            )
            inserted = 0
            for idx, seg in enumerate(segments):
                text = str(seg.get("text", "")).strip()
                if not text:
                    continue
                conn.execute(
                    """
                    INSERT INTO segments (recording_id, seq_index, start_sec, end_sec, text)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        recording_id,
                        idx,
                        float(seg.get("start_sec", 0.0)),
                        float(seg.get("end_sec", 0.0)),
                        text,
                    ),
                )
                inserted += 1

            conn.execute(
                "UPDATE recordings SET has_transcript = ? WHERE id = ?",
                (1 if inserted > 0 else 0, recording_id),
            )

        return self.get_recording(recording_id)

    def delete_recording_audio(self, recording_id: str) -> dict[str, Any] | None:
        """Delete only the WAV file on disk while preserving the transcript and metadata."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT audio_path FROM recordings WHERE id = ?", (recording_id,)
            ).fetchone()
            if row is None:
                return None

            audio_path_str = row["audio_path"]
            if audio_path_str:
                audio_path = Path(str(audio_path_str))
                if audio_path.exists():
                    audio_path.unlink()
                    logger.info("Deleted audio file: %s", audio_path)

            conn.execute(
                """
                UPDATE recordings
                SET audio_path = NULL, audio_size_bytes = 0, has_audio = 0
                WHERE id = ?
                """,
                (recording_id,),
            )

        return self.get_recording(recording_id)

    def delete_recording(self, recording_id: str) -> bool:
        """Delete a recording, its segments/FTS entries, and its audio file if present."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT audio_path FROM recordings WHERE id = ?", (recording_id,)
            ).fetchone()
            if row is None:
                return False

            audio_path_str = row["audio_path"]
            conn.execute("DELETE FROM recordings WHERE id = ?", (recording_id,))

        if audio_path_str:
            audio_path = Path(str(audio_path_str))
            if audio_path.exists():
                audio_path.unlink()
                logger.info("Deleted audio file: %s", audio_path)
        return True

    # ------------------------------------------------------------------
    # Folders, Tags & Storage Summary
    # ------------------------------------------------------------------

    def list_folders(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT f.id, f.name, f.created_at, COUNT(r.id) AS recording_count
                FROM folders f
                LEFT JOIN recordings r ON r.folder_id = f.id
                GROUP BY f.id
                ORDER BY f.name ASC
                """
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "name": str(r["name"]),
                    "created_at": str(r["created_at"]),
                    "recording_count": int(r["recording_count"]),
                }
                for r in rows
            ]

    def create_folder(self, name: str) -> dict[str, Any]:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Folder name cannot be empty")
        created_at = _utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO folders (name, created_at) VALUES (?, ?)",
                (cleaned, created_at),
            )
            folder_id = int(cursor.lastrowid)
        return {
            "id": folder_id,
            "name": cleaned,
            "created_at": created_at,
            "recording_count": 0,
        }

    def rename_folder(self, folder_id: int, name: str) -> dict[str, Any] | None:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Folder name cannot be empty")
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE folders SET name = ? WHERE id = ?", (cleaned, folder_id)
            )
            if cursor.rowcount == 0:
                return None
            row = conn.execute(
                """
                SELECT f.id, f.name, f.created_at, COUNT(r.id) AS recording_count
                FROM folders f
                LEFT JOIN recordings r ON r.folder_id = f.id
                WHERE f.id = ?
                GROUP BY f.id
                """,
                (folder_id,),
            ).fetchone()
            assert row is not None
            return {
                "id": int(row["id"]),
                "name": str(row["name"]),
                "created_at": str(row["created_at"]),
                "recording_count": int(row["recording_count"]),
            }

    def delete_folder(self, folder_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            return cursor.rowcount > 0

    def list_tags(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT t.name, COUNT(rt.recording_id) AS recording_count
                FROM tags t
                JOIN recording_tags rt ON rt.tag_id = t.id
                GROUP BY t.id
                ORDER BY t.name ASC
                """
            ).fetchall()
            return [
                {"name": str(r["name"]), "recording_count": int(r["recording_count"])}
                for r in rows
            ]

    def get_storage_summary(self) -> dict[str, Any]:
        with self._connect() as conn:
            totals = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_recordings,
                    SUM(CASE WHEN has_audio = 1 THEN 1 ELSE 0 END) AS recordings_with_audio,
                    COALESCE(SUM(audio_size_bytes), 0) AS total_audio_bytes
                FROM recordings
                """
            ).fetchone()
            items = conn.execute(
                """
                SELECT id, title, created_at, duration_sec, audio_size_bytes, has_audio, has_transcript
                FROM recordings
                ORDER BY audio_size_bytes DESC, created_at DESC
                """
            ).fetchall()

            return {
                "total_recordings": int(totals["total_recordings"] or 0),
                "recordings_with_audio": int(totals["recordings_with_audio"] or 0),
                "total_audio_bytes": int(totals["total_audio_bytes"] or 0),
                "recordings": [
                    {
                        "id": str(r["id"]),
                        "title": str(r["title"]),
                        "created_at": str(r["created_at"]),
                        "duration_sec": float(r["duration_sec"]),
                        "audio_size_bytes": int(r["audio_size_bytes"]),
                        "has_audio": bool(r["has_audio"]),
                        "has_transcript": bool(r["has_transcript"]),
                    }
                    for r in items
                ],
            }

    # ------------------------------------------------------------------
    # Key-Value Settings Persistence
    # ------------------------------------------------------------------

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                return default
            try:
                return json.loads(str(row["value"]))
            except json.JSONDecodeError:
                return default

    def set_setting(self, key: str, value: Any) -> None:
        encoded = json.dumps(value)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, encoded),
            )
