"""Optional persistent local faster-whisper STT provider (zero-cost, offline-capable).

Supports:
- STT_MODE=browser | whisper_local | compare (default: browser)
- WHISPER_MODEL=base | small (default: small)
- WHISPER_DEVICE=auto | cuda | cpu (auto-falls back to CPU INT8 when CUDA unavailable)

Never reloads the model on every request. Gracefully reports unavailable when
faster-whisper is not installed (e.g. lightweight serverless deployments).
"""

from __future__ import annotations

import io
import os
import sys
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

# Allow optional external package install on C: when workspace drive is full.
_EXT_PKG_DIR = os.getenv("WHISPER_PKG_DIR", r"C:\ai-packages\whisper")
if os.path.isdir(_EXT_PKG_DIR) and _EXT_PKG_DIR not in sys.path:
    sys.path.insert(0, _EXT_PKG_DIR)
os.environ.setdefault("HF_HOME", os.getenv("HF_HOME", r"C:\ai-packages\hf-cache"))


def stt_mode() -> str:
    raw = os.getenv("STT_MODE", "browser").strip().lower()
    return raw if raw in ("browser", "whisper_local", "compare") else "browser"


def configured_model() -> str:
    return os.getenv("WHISPER_MODEL", "small").strip() or "small"


def configured_device() -> str:
    raw = os.getenv("WHISPER_DEVICE", "auto").strip().lower()
    return raw if raw in ("auto", "cuda", "cpu") else "auto"


@dataclass
class WhisperResult:
    ok: bool
    transcript: str = ""
    language: str | None = None
    language_prob: float | None = None
    duration_s: float = 0.0
    latency_ms: int = 0
    model: str = ""
    device: str = ""
    compute_type: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class FasterWhisperProvider:
    """Singleton lazy-loaded faster-whisper transcriber with automatic CPU INT8 fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: Any = None
        self._loaded_name: str | None = None
        self._device: str = ""
        self._compute_type: str = ""
        self._load_error: str | None = None

    def _package_status(self) -> tuple[bool, int]:
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            return False, 0
        cuda_count = 0
        try:
            import ctranslate2
            cuda_count = int(ctranslate2.get_cuda_device_count())
        except Exception:
            cuda_count = 0
        return True, cuda_count

    def health(self) -> dict[str, Any]:
        installed, cuda_count = self._package_status()
        return {
            "stt_mode": stt_mode(),
            "faster_whisper_installed": installed,
            "cuda_devices": cuda_count,
            "configured_model": configured_model(),
            "configured_device": configured_device(),
            "loaded": self._model is not None,
            "loaded_model": self._loaded_name,
            "active_device": self._device or None,
            "compute_type": self._compute_type or None,
            "last_error": self._load_error,
        }

    def _ensure_loaded(self) -> bool:
        if self._model is not None:
            return True
        with self._lock:
            if self._model is not None:
                return True
            installed, cuda_count = self._package_status()
            if not installed:
                self._load_error = "faster-whisper is not installed in this Python environment."
                return False
            from faster_whisper import WhisperModel

            name = configured_model()
            pref = configured_device()
            attempts: list[tuple[str, str]] = []
            if pref in ("auto", "cuda") and cuda_count > 0:
                attempts.append(("cuda", "float16"))
            attempts.append(("cpu", "int8"))

            for dev, ctype in attempts:
                try:
                    self._model = WhisperModel(name, device=dev, compute_type=ctype)
                    self._loaded_name = name
                    self._device = dev
                    self._compute_type = ctype
                    self._load_error = None
                    return True
                except Exception as exc:
                    self._load_error = f"{dev}/{ctype} failed: {exc}"
            return False

    def transcribe_bytes(
        self,
        audio_bytes: bytes,
        *,
        language_hint: str | None = None,
        vad_filter: bool = True,
    ) -> WhisperResult:
        if not audio_bytes:
            return WhisperResult(ok=False, error="empty_audio")
        if not self._ensure_loaded():
            return WhisperResult(
                ok=False,
                model=configured_model(),
                error=self._load_error or "model_unavailable",
            )
        t0 = time.perf_counter()
        try:
            lang = None if not language_hint or language_hint == "auto" else language_hint.split("-")[0]
            segments, info = self._model.transcribe(
                io.BytesIO(audio_bytes),
                language=lang,
                vad_filter=vad_filter,
                beam_size=1,
            )
            text = " ".join(s.text.strip() for s in segments if s.text).strip()
            ms = int((time.perf_counter() - t0) * 1000)
            return WhisperResult(
                ok=True,
                transcript=text,
                language=getattr(info, "language", None),
                language_prob=round(float(getattr(info, "language_probability", 0.0)), 3),
                duration_s=round(float(getattr(info, "duration", 0.0)), 3),
                latency_ms=ms,
                model=self._loaded_name or configured_model(),
                device=self._device,
                compute_type=self._compute_type,
            )
        except Exception as exc:
            return WhisperResult(
                ok=False,
                model=self._loaded_name or configured_model(),
                device=self._device,
                compute_type=self._compute_type,
                error=str(exc),
            )


whisper_provider = FasterWhisperProvider()
