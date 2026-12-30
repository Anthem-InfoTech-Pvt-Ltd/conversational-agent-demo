"""Modular speech recognition provider interface.

Allows swapping between:
- Provider A: Browser Web Speech API (default, zero server cost)
- Provider B: Optional local Faster-Whisper multilingual CPU/INT8 (disabled by default)
- Provider C: Direct text input
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProviderHealth:
    name: str
    available: bool
    detail: str


class SpeechProvider(Protocol):
    name: str

    def health(self) -> ProviderHealth: ...


class BrowserSpeechProvider:
    name = "browser_web_speech"

    def health(self) -> ProviderHealth:
        return ProviderHealth(self.name, True, "Client-side Web Speech API with maxAlternatives=3")


class TextInputProvider:
    name = "text_input"

    def health(self) -> ProviderHealth:
        return ProviderHealth(self.name, True, "Direct text input (no STT required)")


class OptionalFasterWhisperProvider:
    """Feature-flagged local Faster-Whisper provider (never downloads models at startup)."""

    name = "faster_whisper_local"

    def health(self) -> ProviderHealth:
        try:
            import faster_whisper  # type: ignore  # noqa: F401
            return ProviderHealth(self.name, True, "faster-whisper installed (INT8 CPU ready)")
        except Exception:
            return ProviderHealth(self.name, False, "Optional package not installed; using browser STT")
