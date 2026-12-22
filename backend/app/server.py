import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .audio_capture import list_audio_devices
from .config import CaptureMode
from .storage import RecordingStorage
from .transcriber import Transcriber
from .whisper_engine import SUPPORTED_LANGUAGES, WhisperEngine
from .ws_manager import ConnectionManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


# ----------------------------------------------------------------------
# Request Schemas
# ----------------------------------------------------------------------


class AudioConfigRequest(BaseModel):
    capture_mode: CaptureMode | None = None
    mic_device: int | None = None
    loopback_device: int | None = None


class LanguageRequest(BaseModel):
    language: str | None = None  # "auto" or None for auto-detect


class SaveDraftRequest(BaseModel):
    title: str = ""
    save_audio: bool = True
    save_transcript: bool = True
    folder_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    is_favorite: bool = False


class UpdateRecordingRequest(BaseModel):
    title: str | None = None
    folder_id: int | None = None
    is_favorite: bool | None = None
    tags: list[str] | None = None


class SegmentInput(BaseModel):
    start_sec: float = 0.0
    end_sec: float = 0.0
    text: str


class UpdateSegmentsRequest(BaseModel):
    segments: list[SegmentInput]


class FolderRequest(BaseModel):
    name: str


# ----------------------------------------------------------------------
# App Factory
# ----------------------------------------------------------------------


def create_app(
    engine: WhisperEngine | None = None,
    storage: RecordingStorage | None = None,
    load_model_on_startup: bool = True,
) -> FastAPI:
    ws_manager = ConnectionManager()
    whisper_engine = engine or WhisperEngine()
    recording_storage = storage or RecordingStorage()
    live_transcriber = Transcriber(
        engine=whisper_engine,
        on_event=ws_manager.broadcast_threadsafe,
    )

    # Restore persisted language & audio settings from SQLite
    saved_language = recording_storage.get_setting("language")
    if isinstance(saved_language, str):
        whisper_engine.set_language(saved_language)

    saved_audio = recording_storage.get_setting("audio_config")
    if isinstance(saved_audio, dict):
        live_transcriber.update_audio_config(
            capture_mode=saved_audio.get("capture_mode"),
            mic_device=saved_audio.get("mic_device"),
            loopback_device=saved_audio.get("loopback_device"),
            update_mic="mic_device" in saved_audio,
            update_loopback="loopback_device" in saved_audio,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ws_manager.set_event_loop(asyncio.get_running_loop())
        if load_model_on_startup:
            whisper_engine.load()
        yield
        live_transcriber.stop()

    app = FastAPI(title="TeacherLiveCaption ASR Engine", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Expose components on app.state for inspection/testing
    app.state.manager = ws_manager
    app.state.engine = whisper_engine
    app.state.storage = recording_storage
    app.state.transcriber = live_transcriber

    # ------------------------------------------------------------------
    # Health & Live Session State
    # ------------------------------------------------------------------

    @app.get("/")
    def health_check() -> dict[str, Any]:
        return {
            "status": "online",
            "engine": "Faster-Whisper (Local Int8)",
            "model_loaded": whisper_engine.is_loaded,
            "language": whisper_engine.language,
        }

    @app.get("/session/state")
    def get_session_state() -> dict[str, Any]:
        snapshot = live_transcriber.get_snapshot()
        snapshot["language"] = whisper_engine.language
        snapshot["audio_config"] = {
            "capture_mode": live_transcriber.config.capture_mode,
            "mic_device": live_transcriber.config.mic_device,
            "loopback_device": live_transcriber.config.loopback_device,
        }
        return snapshot

    # ------------------------------------------------------------------
    # Recording Controls
    # ------------------------------------------------------------------

    @app.post("/start")
    def start_record() -> dict[str, str]:
        live_transcriber.start()
        return {"status": live_transcriber.status}

    @app.post("/pause")
    def pause_record() -> dict[str, str]:
        live_transcriber.pause()
        return {"status": live_transcriber.status}

    @app.post("/resume")
    def resume_record() -> dict[str, str]:
        live_transcriber.resume()
        return {"status": live_transcriber.status}

    @app.post("/stop")
    def stop_record() -> dict[str, Any]:
        live_transcriber.stop()
        return {
            "status": live_transcriber.status,
            "draft": live_transcriber.get_draft_data(),
        }

    @app.post("/discard")
    def discard_record() -> dict[str, str]:
        live_transcriber.clear_data()
        return {"status": live_transcriber.status}

    # ------------------------------------------------------------------
    # Audio & Language Configuration
    # ------------------------------------------------------------------

    @app.get("/audio/devices")
    def get_audio_devices() -> dict[str, Any]:
        return list_audio_devices()

    @app.post("/audio/config")
    def set_audio_config(body: AudioConfigRequest) -> dict[str, Any]:
        fields = body.model_fields_set
        updated = live_transcriber.update_audio_config(
            capture_mode=body.capture_mode,
            mic_device=body.mic_device,
            loopback_device=body.loopback_device,
            update_mic="mic_device" in fields,
            update_loopback="loopback_device" in fields,
        )
        recording_storage.set_setting("audio_config", updated)
        return updated

    @app.get("/whisper/languages")
    def get_languages() -> dict[str, Any]:
        return {
            "current": whisper_engine.language,
            "languages": SUPPORTED_LANGUAGES,
        }

    @app.post("/whisper/language")
    def set_language(body: LanguageRequest) -> dict[str, str]:
        updated = whisper_engine.set_language(body.language)
        recording_storage.set_setting("language", updated)
        return {"language": updated}

    # ------------------------------------------------------------------
    # Recordings, Draft Save, Playback & Editing
    # ------------------------------------------------------------------

    @app.post("/recordings/save")
    def save_draft(body: SaveDraftRequest) -> dict[str, Any]:
        if not body.save_audio and not body.save_transcript:
            raise HTTPException(
                status_code=400,
                detail="At least one of save_audio or save_transcript must be true",
            )

        if live_transcriber.is_recording:
            live_transcriber.stop()

        draft = live_transcriber.get_draft_data()
        if not draft["has_audio"] and not draft["has_transcript"]:
            raise HTTPException(
                status_code=400,
                detail="No recorded audio or transcript available to save",
            )

        recording_id = recording_storage.generate_recording_id()
        audio_path = None
        audio_size = 0

        if body.save_audio and draft["has_audio"]:
            audio_path = recording_storage.allocate_audio_path(recording_id)
            audio_size = live_transcriber.save_audio(audio_path)

        saved = recording_storage.save_recording(
            recording_id=recording_id,
            title=body.title,
            duration_sec=draft["duration_sec"],
            language=draft["language"],
            segments=draft["segments"],
            audio_path=audio_path,
            audio_size_bytes=audio_size,
            save_audio=body.save_audio,
            save_transcript=body.save_transcript,
            folder_id=body.folder_id,
            tags=body.tags,
            is_favorite=body.is_favorite,
        )
        live_transcriber.clear_data()
        return saved

    @app.get("/recordings")
    def list_recordings(
        q: str | None = Query(default=None),
        folder_id: int | None = Query(default=None),
        tag: str | None = Query(default=None),
        favorite: bool | None = Query(default=None),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        min_duration: float | None = Query(default=None),
        max_duration: float | None = Query(default=None),
        has_audio: bool | None = Query(default=None),
    ) -> dict[str, Any]:
        items = recording_storage.list_recordings(
            q=q,
            folder_id=folder_id,
            tag=tag,
            favorite=favorite,
            date_from=date_from,
            date_to=date_to,
            min_duration=min_duration,
            max_duration=max_duration,
            has_audio=has_audio,
        )
        return {"recordings": items}

    @app.get("/recordings/{recording_id}")
    def get_recording(recording_id: str) -> dict[str, Any]:
        rec = recording_storage.get_recording(recording_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        return rec

    @app.get("/recordings/{recording_id}/audio")
    def stream_recording_audio(recording_id: str) -> FileResponse:
        audio_path = recording_storage.get_recording_audio_path(recording_id)
        if audio_path is None:
            raise HTTPException(status_code=404, detail="Audio file not found")
        return FileResponse(
            path=str(audio_path),
            media_type="audio/wav",
            filename=f"{recording_id}.wav",
        )

    @app.patch("/recordings/{recording_id}")
    def update_recording(
        recording_id: str, body: UpdateRecordingRequest
    ) -> dict[str, Any]:
        fields = body.model_fields_set
        rec = recording_storage.update_recording(
            recording_id=recording_id,
            title=body.title,
            folder_id=body.folder_id,
            update_folder="folder_id" in fields,
            is_favorite=body.is_favorite,
            tags=body.tags,
        )
        if rec is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        return rec

    @app.put("/recordings/{recording_id}/segments")
    def update_recording_segments(
        recording_id: str, body: UpdateSegmentsRequest
    ) -> dict[str, Any]:
        rec = recording_storage.update_segments(
            recording_id=recording_id,
            segments=[seg.model_dump() for seg in body.segments],
        )
        if rec is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        return rec

    @app.delete("/recordings/{recording_id}/audio")
    def delete_recording_audio(recording_id: str) -> dict[str, Any]:
        rec = recording_storage.delete_recording_audio(recording_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Recording not found")
        return rec

    @app.delete("/recordings/{recording_id}")
    def delete_recording(recording_id: str) -> dict[str, bool]:
        deleted = recording_storage.delete_recording(recording_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Recording not found")
        return {"deleted": True}

    # ------------------------------------------------------------------
    # Folders, Tags & Storage Management
    # ------------------------------------------------------------------

    @app.get("/folders")
    def list_folders() -> dict[str, Any]:
        return {"folders": recording_storage.list_folders()}

    @app.post("/folders")
    def create_folder(body: FolderRequest) -> dict[str, Any]:
        try:
            return recording_storage.create_folder(body.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Folder with that name already exists"
            ) from exc

    @app.patch("/folders/{folder_id}")
    def rename_folder(folder_id: int, body: FolderRequest) -> dict[str, Any]:
        try:
            folder = recording_storage.rename_folder(folder_id, body.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="Folder with that name already exists"
            ) from exc
        if folder is None:
            raise HTTPException(status_code=404, detail="Folder not found")
        return folder

    @app.delete("/folders/{folder_id}")
    def delete_folder(folder_id: int) -> dict[str, bool]:
        deleted = recording_storage.delete_folder(folder_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Folder not found")
        return {"deleted": True}

    @app.get("/tags")
    def list_tags() -> dict[str, Any]:
        return {"tags": recording_storage.list_tags()}

    @app.get("/storage/summary")
    def storage_summary() -> dict[str, Any]:
        return recording_storage.get_storage_summary()

    # ------------------------------------------------------------------
    # WebSocket Live Stream
    # ------------------------------------------------------------------

    @app.websocket("/ws/transcribe")
    async def websocket_transcribe(websocket: WebSocket) -> None:
        """Streams structured transcript_update, audio_level, and session_state events."""
        await ws_manager.connect(websocket)
        snapshot = live_transcriber.get_snapshot()
        await ws_manager.send_json(
            {"type": "session_state", "status": snapshot["status"]}, websocket
        )
        await ws_manager.send_json(
            {
                "type": "transcript_update",
                "segments": snapshot["segments"],
                "interim": snapshot["interim"],
                "detected_language": snapshot["detected_language"],
            },
            websocket,
        )
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)

    return app


app = create_app()
