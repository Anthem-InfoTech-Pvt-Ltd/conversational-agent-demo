"""Configuration constants for Phase 1 Human-Like Conversation Engine."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ConversationPhase1Config:
    # Frustration scoring (0.0 .. 1.0)
    frustration_medium: float = 0.38
    frustration_high: float = 0.72
    frustration_decay: float = 0.14  # gentle decay per smooth turn

    # Fragment merging timeouts (ms)
    complete_pause_ms: int = 550
    incomplete_pause_ms: int = 1400
    thinking_pause_ms: int = 2500
    fragment_ttl_s: float = 12.0
    max_fragment_words: int = 32

    # Repetition prevention
    recent_reply_window: int = 10
    recent_ack_window: int = 4

    # Context stack
    context_ttl_s: float = 600.0
    max_suspended_contexts: int = 3

    # Interruption target
    barge_in_target_ms: int = 300


DEFAULT_P1_CONFIG = ConversationPhase1Config()
