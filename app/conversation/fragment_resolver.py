"""Incomplete sentence detection & safe fragment buffering/merging."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from app.conversation.conversation_config import DEFAULT_P1_CONFIG, ConversationPhase1Config
from app.conversation.conversation_state import HumanConversationState

_TRAILING_INCOMPLETE_RE = re.compile(
    r"(?:\.{2,}|…|"
    r"\b(?:from|to|at|for|with|and|or|because|if|want\s+to|need\s+to|going\s+to|"
    r"mujhe|mera|meri|kal|aaj|parso|se|ko|ke|ka|ki|aur|actually|wait,?\s+the\s+pickup\s+is|"
    r"tomorrow\s+at|today\s+at|the\s+pickup\s+is|destination\s+is|i\s+want\s+to|i\s+need\s+to|"
    r"from\s+[a-z\s]{2,25}\s+to)\s*)$",
    re.I,
)

_COMPLETE_SHORT_RE = re.compile(
    r"^\W*(?:yes|no|skip|now|later|cash|upi|ok|okay|sure|haan|nahi|abhi|kal|aaj|parso|"
    r"(?:upi|cash|g\s*pay|google\s*pay|phone\s*pe|phonepe|paytm|card|online|qr|wallet)\s+se|"
    r"mini|sedan|suv|auto|veg|mild|hot|medium|book\s+it|cancel|hi|hello|hey|bye|thanks|\d+)\W*$",
    re.I,
)


@dataclass(frozen=True)
class FragmentResolution:
    text: str
    is_incomplete: bool
    merged: bool
    wait_ms: int


def is_incomplete_sentence(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    # Explicit trailing ellipsis ("Kal...", "Mujhe...") is always an incomplete pause
    if raw.endswith("...") or raw.endswith("…"):
        return True
    if _COMPLETE_SHORT_RE.match(raw):
        return False
    if _TRAILING_INCOMPLETE_RE.search(raw):
        return True
    words = raw.split()
    if len(words) == 1 and raw.lower().rstrip(".,") in ("mujhe", "actually", "from", "to", "wait", "kal", "aaj"):
        return True
    return False


def resolve_fragment(
    state: HumanConversationState,
    text: str,
    *,
    now: float | None = None,
    config: ConversationPhase1Config = DEFAULT_P1_CONFIG,
) -> FragmentResolution:
    """Buffer partial speech fragments and merge compatible consecutive utterances."""
    raw = (text or "").strip()
    ts = time.monotonic() if now is None else now

    # Expire stale fragment
    if state.pending_fragment and (ts - state.pending_fragment_ts) > config.fragment_ttl_s:
        state.pending_fragment = ""

    if not raw:
        return FragmentResolution("", False, False, config.complete_pause_ms)

    # Prevent duplicate fragment concatenation
    if state.pending_fragment and raw.lower() == state.pending_fragment.lower():
        return FragmentResolution(
            raw,
            is_incomplete_sentence(raw),
            False,
            config.incomplete_pause_ms if is_incomplete_sentence(raw) else config.complete_pause_ms,
        )

    if is_incomplete_sentence(raw):
        combined = f"{state.pending_fragment} {raw}".strip() if state.pending_fragment else raw
        if len(combined.split()) > config.max_fragment_words:
            combined = raw
        state.pending_fragment = combined
        state.pending_fragment_ts = ts
        return FragmentResolution(combined, True, bool(combined != raw), config.incomplete_pause_ms)

    if state.pending_fragment:
        # Merge buffered fragment + newly completed tail cleanly
        merged_text = re.sub(r"\s+", " ", f"{state.pending_fragment} {raw}").strip()
        # Clean stray ellipses between merged clauses ("Mujhe... Kal... airport")
        merged_text = re.sub(r"\.{2,}|…", "", merged_text)
        merged_text = re.sub(r"\s+", " ", merged_text).strip()
        state.pending_fragment = ""
        state.pending_fragment_ts = 0.0
        return FragmentResolution(merged_text, False, True, config.complete_pause_ms)

    return FragmentResolution(raw, False, False, config.complete_pause_ms)
