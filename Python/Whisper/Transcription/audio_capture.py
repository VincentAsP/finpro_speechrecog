import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from Python.Whisper.Transcription.config import AudioConfig

logger = logging.getLogger(__name__)

try:
    import pyaudiowpatch as pyaudio  # type: ignore[import-untyped]

    HAS_PYAUDIO_WPATCH = True
except ImportError:
    pyaudio = None
    HAS_PYAUDIO_WPATCH = False

try:
    import sounddevice as sd

    HAS_SOUNDDEVICE = True
except ImportError:
    sd = None
    HAS_SOUNDDEVICE = False

LEVEL_EMIT_INTERVAL_SEC = 1.0 / 15.0  # ~15 Hz level meter updates


def _to_mono_float32(
    raw: bytes | np.ndarray, channels: int, src_rate: int, dst_rate: int
) -> np.ndarray:
    """Convert raw float32 PCM bytes/array to mono float32 resampled to dst_rate."""
    if isinstance(raw, (bytes, bytearray)):
        samples = np.frombuffer(raw, dtype=np.float32)
    else:
        samples = np.asarray(raw, dtype=np.float32)

    if channels > 1:
        usable = (len(samples) // channels) * channels
        samples = samples[:usable].reshape(-1, channels).mean(axis=1)

    if len(samples) == 0:
        return np.zeros(0, dtype=np.float32)

    if src_rate != dst_rate:
        target_len = max(1, round(len(samples) * dst_rate / src_rate))
        src_idx = np.arange(len(samples))
        dst_idx = np.linspace(0, len(samples) - 1, target_len)
        samples = np.interp(dst_idx, src_idx, samples).astype(np.float32)

    return samples.astype(np.float32, copy=False)


def list_audio_devices() -> dict[str, Any]:
    """Return available microphone and WASAPI loopback devices."""
    mics: list[dict[str, Any]] = []
    loopbacks: list[dict[str, Any]] = []

    if HAS_PYAUDIO_WPATCH:
        pa = pyaudio.PyAudio()
        try:
            default_in_idx: int | None = None
            default_loopback_idx: int | None = None

            try:
                wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                default_speakers = pa.get_device_info_by_index(
                    wasapi_info["defaultOutputDevice"]
                )
                if not default_speakers.get("isLoopbackDevice", False):
                    for lb in pa.get_loopback_device_info_generator():
                        if default_speakers["name"] in lb["name"]:
                            default_loopback_idx = int(lb["index"])
                            break
                default_in_idx = int(wasapi_info["defaultInputDevice"])
            except Exception as exc:
                logger.debug("WASAPI default lookup fallback: %s", exc)
                try:
                    default_in_idx = int(pa.get_default_input_device_info()["index"])
                except Exception:
                    default_in_idx = None

            for idx in range(pa.get_device_count()):
                info = pa.get_device_info_by_index(idx)
                if int(info.get("maxInputChannels", 0)) <= 0:
                    continue

                entry = {
                    "index": int(info["index"]),
                    "name": str(info["name"]),
                    "channels": int(info["maxInputChannels"]),
                    "sample_rate": int(info["defaultSampleRate"]),
                }
                if info.get("isLoopbackDevice", False):
                    entry["is_default"] = entry["index"] == default_loopback_idx
                    loopbacks.append(entry)
                else:
                    entry["is_default"] = entry["index"] == default_in_idx
                    mics.append(entry)
        finally:
            pa.terminate()

        return {
            "backend": "pyaudiowpatch",
            "supports_loopback": True,
            "mics": mics,
            "loopbacks": loopbacks,
        }

    if HAS_SOUNDDEVICE:
        default_in = sd.default.device[0] if sd.default.device else None
        for idx, info in enumerate(sd.query_devices()):
            if int(info.get("max_input_channels", 0)) <= 0:
                continue
            mics.append(
                {
                    "index": idx,
                    "name": str(info["name"]),
                    "channels": int(info["max_input_channels"]),
                    "sample_rate": int(info["default_samplerate"]),
                    "is_default": idx == default_in,
                }
            )
        return {
            "backend": "sounddevice",
            "supports_loopback": False,
            "mics": mics,
            "loopbacks": [],
        }

    return {
        "backend": "none",
        "supports_loopback": False,
        "mics": [],
        "loopbacks": [],
    }


class AudioCaptureStream:
    """Captures 16 kHz mono float32 audio from mic, WASAPI loopback, or both mixed."""

    def __init__(
        self,
        config: AudioConfig,
        on_chunk: Callable[[np.ndarray], None],
        on_level: Callable[[float, float], None] | None = None,
    ) -> None:
        self.config = config
        self.on_chunk = on_chunk
        self.on_level = on_level

        self._stop_event = threading.Event()
        self._last_level_time = 0.0
        self._pa: Any = None
        self._streams: list[Any] = []
        self._sd_stream: Any = None
        self._mixer_thread: threading.Thread | None = None

    def _emit_audio(self, mono_chunk: np.ndarray) -> None:
        if len(mono_chunk) == 0:
            return

        self.on_chunk(mono_chunk)

        if self.on_level is not None:
            now = time.monotonic()
            if (now - self._last_level_time) >= LEVEL_EMIT_INTERVAL_SEC:
                self._last_level_time = now
                rms = float(np.sqrt(np.mean(np.square(mono_chunk))))
                peak = float(np.max(np.abs(mono_chunk)))
                self.on_level(round(rms, 4), round(peak, 4))

    def _resolve_pyaudio_device(self, pa: Any, loopback: bool) -> dict[str, Any]:
        if loopback:
            if self.config.loopback_device is not None:
                return pa.get_device_info_by_index(self.config.loopback_device)
            wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = pa.get_device_info_by_index(
                wasapi_info["defaultOutputDevice"]
            )
            if default_speakers.get("isLoopbackDevice", False):
                return default_speakers
            for lb in pa.get_loopback_device_info_generator():
                if default_speakers["name"] in lb["name"]:
                    return lb
            raise RuntimeError("No default WASAPI loopback device found")

        if self.config.mic_device is not None:
            return pa.get_device_info_by_index(self.config.mic_device)
        return pa.get_default_input_device_info()

    def start(self) -> None:
        """Open audio input stream(s) according to config.capture_mode."""
        self._stop_event.clear()
        mode = self.config.capture_mode

        if mode in ("system", "mixed") and not HAS_PYAUDIO_WPATCH:
            raise RuntimeError(
                "System/loopback capture requires 'pyaudiowpatch' on Windows. "
                "Install it with: pip install pyaudiowpatch"
            )

        if HAS_PYAUDIO_WPATCH:
            self._start_pyaudio(mode)
        elif HAS_SOUNDDEVICE:
            self._start_sounddevice()
        else:
            raise RuntimeError("No audio capture library installed (pyaudiowpatch or sounddevice)")

    def _start_sounddevice(self) -> None:
        def callback(
            indata: np.ndarray, frames: int, time_info: Any, status: Any
        ) -> None:
            if status:
                logger.warning("sounddevice status: %s", status)
            mono = indata[:, 0].copy().astype(np.float32)
            self._emit_audio(mono)

        self._sd_stream = sd.InputStream(
            samplerate=self.config.rate,
            channels=self.config.channels,
            dtype="float32",
            blocksize=self.config.chunk,
            device=self.config.mic_device,
            callback=callback,
        )
        self._sd_stream.start()
        logger.info("Started sounddevice mic capture")

    def _start_pyaudio(self, mode: str) -> None:
        self._pa = pyaudio.PyAudio()

        if mode in ("mic", "system"):
            is_loopback = mode == "system"
            dev = self._resolve_pyaudio_device(self._pa, loopback=is_loopback)
            channels = max(1, min(2, int(dev["maxInputChannels"])))
            src_rate = int(dev["defaultSampleRate"])

            def single_callback(
                in_data: bytes, frame_count: int, time_info: Any, status: int
            ) -> tuple[None, int]:
                if not self._stop_event.is_set() and in_data:
                    mono = _to_mono_float32(in_data, channels, src_rate, self.config.rate)
                    self._emit_audio(mono)
                return (None, pyaudio.paContinue)

            stream = self._pa.open(
                format=pyaudio.paFloat32,
                channels=channels,
                rate=src_rate,
                input=True,
                input_device_index=int(dev["index"]),
                frames_per_buffer=self.config.chunk,
                stream_callback=single_callback,
            )
            stream.start_stream()
            self._streams.append(stream)
            logger.info("Started pyaudiowpatch %s capture on '%s'", mode, dev["name"])
            return

        # Mixed mode: open both mic and WASAPI loopback and mix on a dedicated thread
        mic_dev = self._resolve_pyaudio_device(self._pa, loopback=False)
        lb_dev = self._resolve_pyaudio_device(self._pa, loopback=True)

        mic_q: queue.Queue[np.ndarray] = queue.Queue()
        lb_q: queue.Queue[np.ndarray] = queue.Queue()

        mic_ch = max(1, min(2, int(mic_dev["maxInputChannels"])))
        mic_rate = int(mic_dev["defaultSampleRate"])
        lb_ch = max(1, min(2, int(lb_dev["maxInputChannels"])))
        lb_rate = int(lb_dev["defaultSampleRate"])

        def mic_cb(in_data: bytes, frame_count: int, time_info: Any, status: int) -> tuple[None, int]:
            if not self._stop_event.is_set() and in_data:
                mic_q.put(_to_mono_float32(in_data, mic_ch, mic_rate, self.config.rate))
            return (None, pyaudio.paContinue)

        def lb_cb(in_data: bytes, frame_count: int, time_info: Any, status: int) -> tuple[None, int]:
            if not self._stop_event.is_set() and in_data:
                lb_q.put(_to_mono_float32(in_data, lb_ch, lb_rate, self.config.rate))
            return (None, pyaudio.paContinue)

        mic_stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=mic_ch,
            rate=mic_rate,
            input=True,
            input_device_index=int(mic_dev["index"]),
            frames_per_buffer=self.config.chunk,
            stream_callback=mic_cb,
        )
        lb_stream = self._pa.open(
            format=pyaudio.paFloat32,
            channels=lb_ch,
            rate=lb_rate,
            input=True,
            input_device_index=int(lb_dev["index"]),
            frames_per_buffer=self.config.chunk,
            stream_callback=lb_cb,
        )
        mic_stream.start_stream()
        lb_stream.start_stream()
        self._streams.extend([mic_stream, lb_stream])

        def mix_loop() -> None:
            lb_buf = np.zeros(0, dtype=np.float32)
            while not self._stop_event.is_set():
                try:
                    mic_chunks = [mic_q.get(timeout=0.05)]
                except queue.Empty:
                    # If mic yielded nothing, still forward loopback audio if present
                    lb_only: list[np.ndarray] = []
                    while not lb_q.empty():
                        lb_only.append(lb_q.get_nowait())
                    if lb_only:
                        self._emit_audio(np.concatenate(lb_only))
                    continue

                while not mic_q.empty():
                    mic_chunks.append(mic_q.get_nowait())
                mic_audio = np.concatenate(mic_chunks)

                while not lb_q.empty():
                    lb_buf = np.concatenate([lb_buf, lb_q.get_nowait()])

                n = len(mic_audio)
                if len(lb_buf) >= n:
                    sys_audio = lb_buf[:n]
                    lb_buf = lb_buf[n:]
                elif len(lb_buf) > 0:
                    sys_audio = np.pad(lb_buf, (0, n - len(lb_buf)))
                    lb_buf = np.zeros(0, dtype=np.float32)
                else:
                    sys_audio = np.zeros(n, dtype=np.float32)

                mixed = np.clip(mic_audio + sys_audio, -1.0, 1.0).astype(np.float32)
                self._emit_audio(mixed)

        self._mixer_thread = threading.Thread(target=mix_loop, daemon=True)
        self._mixer_thread.start()
        logger.info(
            "Started pyaudiowpatch mixed capture: mic='%s' + loopback='%s'",
            mic_dev["name"],
            lb_dev["name"],
        )

    def stop(self) -> None:
        """Stop and clean up all active audio streams."""
        self._stop_event.set()
        if self._mixer_thread is not None:
            self._mixer_thread.join(timeout=1.0)
            self._mixer_thread = None

        for stream in self._streams:
            try:
                if stream.is_active():
                    stream.stop_stream()
                stream.close()
            except Exception as exc:
                logger.debug("Error closing PyAudio stream: %s", exc)
        self._streams.clear()

        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception as exc:
                logger.debug("Error terminating PyAudio: %s", exc)
            self._pa = None

        if self._sd_stream is not None:
            try:
                self._sd_stream.stop()
                self._sd_stream.close()
            except Exception as exc:
                logger.debug("Error closing sounddevice stream: %s", exc)
            self._sd_stream = None

    def __enter__(self) -> "AudioCaptureStream":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()
