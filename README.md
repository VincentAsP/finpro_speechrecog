# TeacherLiveCaption — Classroom Live Subtitle & Speech Recognition

Local desktop application built with **Tauri v2 (Rust + React + TypeScript)** and a local **Python (FastAPI + Faster-Whisper + SQLite FTS5)** backend for real-time classroom subtitles, audio recording, transcript editing, playback, and full-text search.

## Project Structure

```text
speech-recognition-classroom-live-subtitle/
├── backend/                     # Local Python ASR & storage server
│   ├── app/
│   │   ├── config.py            # Audio, Whisper, and storage dataclasses
│   │   ├── audio_capture.py     # Mic, Windows WASAPI loopback, and mixed capture + level meter
│   │   ├── whisper_engine.py    # Faster-Whisper loader & live language switching
│   │   ├── transcriber.py       # Streaming buffer, timestamps, pause/resume, draft state
│   │   ├── storage.py           # SQLite + FTS5 full-text search, folders, tags, WAV storage
│   │   ├── ws_manager.py        # Thread-safe WebSocket JSON event hub
│   │   └── server.py            # FastAPI REST + WebSocket entrypoint
│   ├── testing/                 # Automated backend tests & prototype scripts
│   ├── models/                  # Cached Faster-Whisper weights (gitignored)
│   ├── data/                    # SQLite DB & saved .wav recordings (gitignored)
│   └── requirements.txt
├── desktop/                     # Tauri v2 + React + TypeScript desktop app
│   ├── src/                     # Views (Live, Library, Editor, Settings, Overlay) & API/WS clients
│   └── src-tauri/               # Rust core (overlay window, click-through, global hotkeys, sidecar)
├── .gitignore
└── README.md
```

## Prerequisites

- **Python 3.10+** (Conda or venv)
- **Node.js 18+** & **Rust / Cargo** (for Tauri v2)

## Running Locally

### 1. Start the Python Backend

```powershell
# Activate your Python environment (e.g., conda activate sr-project)
pip install -r backend/requirements.txt

# Run from project root:
uvicorn backend.app.server:app --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/`
- Interactive API docs: `http://127.0.0.1:8000/docs`
- WebSocket stream: `ws://127.0.0.1:8000/ws/transcribe`

### 2. Start the Tauri Desktop App

```powershell
cd Desktop
npm install
npm run tauri dev
```

## Running Backend Tests

```powershell
python -m unittest backend.testing.test_backend -v
```
