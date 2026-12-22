"""Standalone entrypoint for running or bundling the FastAPI server with PyInstaller."""

import os
import sys
from pathlib import Path

import uvicorn


def _configure_frozen_paths() -> None:
    if not getattr(sys, "frozen", False):
        return

    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "TeacherLiveCaption"
    os.environ.setdefault("TLC_DATA_DIR", str(base / "data"))
    os.environ.setdefault("TLC_MODEL_DIR", str(base / "models"))


def main() -> None:
    _configure_frozen_paths()
    from backend.app.server import app

    host = os.environ.get("TLC_HOST", "127.0.0.1")
    port = int(os.environ.get("TLC_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
