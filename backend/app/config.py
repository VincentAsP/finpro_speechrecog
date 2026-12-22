import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DEFAULT_MODEL_DIR = Path(
    os.environ.get(
        "TLC_MODEL_DIR",
        str(Path(__file__).parent.parent / "models"),
    )
)
DEFAULT_DATA_DIR = Path(
    os.environ.get(
        "TLC_DATA_DIR",
        str(Path(__file__).parent.parent / "data"),
    )
)

CaptureMode = Literal["mic", "system", "mixed"]


@dataclass
class AudioConfig:
    """Configuration for microphone / loopback capture and streaming buffering."""

    rate: int = 16000
    chunk: int = 1024
    channels: int = 1
    sample_width: int = 2  # 16-bit PCM
    step_seconds: float = 0.2
    min_seconds: float = 0.5
    max_seconds: float = 5.0
    pause_seconds: float = 0.8
    capture_mode: CaptureMode = "mic"
    mic_device: int | None = None
    loopback_device: int | None = None

    @property
    def step_frames(self) -> int:
        return int(self.step_seconds * self.rate)


@dataclass
class WhisperConfig:
    """Configuration for Faster-Whisper model loading and inference."""

    model_size: str = "small"
    language: str | None = None  # None = auto-detect
    compute_type: str = "int8"
    beam_size: int = 1
    repetition_penalty: float = 1.1
    vad_filter: bool = True
    device: str = "auto"  # "auto", "cuda", or "cpu"
    model_dir: Path = field(default_factory=lambda: DEFAULT_MODEL_DIR)


@dataclass
class StorageConfig:
    """Paths for SQLite database and saved WAV audio files."""

    data_dir: Path = field(default_factory=lambda: DEFAULT_DATA_DIR)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "teacher_live_caption.db"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
