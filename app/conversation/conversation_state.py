"""Session-scoped conversation intelligence state (isolated per session_id)."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SuspendedContext:
    intent: str
    stage: str | None
    slots: dict[str, Any]
    prefs: dict[str, Any]
    pending_question: str | None
    ask_key: str | None
    created_at: float = field(default_factory=time.monotonic)


@dataclass
class CorrectionRecord:
    field: str
    old_value: Any
    new_value: Any
    ts: float = field(default_factory=time.time)


@dataclass
class HumanConversationState:
    session_id: str
    # Language
    current_language: str = "en-IN"
    preferred_language: str | None = None
    detected_language: str = "en-IN"
    language_confidence: float = 0.8
    explicit_language_preference: bool = False

    # Frustration / sentiment
    frustration_score: float = 0.0
    consecutive_failures: int = 0
    correction_count: int = 0
    repeated_question_count: int = 0
    last_successful_turn: float = field(default_factory=time.monotonic)
    handoff_requested: bool = False

    # Turn / interruption lifecycle
    active_turn_id: str | None = None
    speech_generation_id: int = 0
    cancelled_turns: set[str] = field(default_factory=set)

    # Fragment buffering
    pending_fragment: str = ""
    pending_fragment_ts: float = 0.0

    # Context stack
    suspended_intents: list[SuspendedContext] = field(default_factory=list)
    temporary_topic: str | None = None
    last_resolved_intent: str | None = None
    previous_question: str | None = None

    # Repetition tracking
    recent_replies: deque[str] = field(default_factory=lambda: deque(maxlen=10))
    recent_acks: deque[str] = field(default_factory=lambda: deque(maxlen=4))
    recent_questions: deque[str] = field(default_factory=lambda: deque(maxlen=6))

    # Correction audit
    correction_history: list[CorrectionRecord] = field(default_factory=list)

    def next_speech_gen(self) -> int:
        self.speech_generation_id += 1
        return self.speech_generation_id


_STORE: dict[str, HumanConversationState] = {}


def state_for(session_id: str) -> HumanConversationState:
    st = _STORE.get(session_id)
    if st is None:
        st = HumanConversationState(session_id=session_id)
        _STORE[session_id] = st
    return st


def reset_state(session_id: str) -> None:
    _STORE.pop(session_id, None)
