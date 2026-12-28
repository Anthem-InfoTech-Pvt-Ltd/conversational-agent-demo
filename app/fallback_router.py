"""V2.3 Central Fallback Router & Two-Layer Speech Recovery Engine.

Evaluates every incoming turn BEFORE any destructive state transition or local
accept, deciding between:
- ACCEPT_LOCAL
- RETRY_SPEECH_RECOGNITION
- USE_SEMANTIC_FALLBACK
- ASK_CLARIFICATION
- IGNORE_BACKGROUND
- REQUEST_EXPLICIT_CONFIRMATION
- HUMAN_HANDOFF

Never hardcodes pronunciation dictionaries; recovers via context-aware
alternative selection (Layer A) and structured semantic fallback (Layer B).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class FallbackAction(str, Enum):
    ACCEPT_LOCAL = "ACCEPT_LOCAL"
    RETRY_SPEECH_RECOGNITION = "RETRY_SPEECH_RECOGNITION"
    USE_SEMANTIC_FALLBACK = "USE_SEMANTIC_FALLBACK"
    ASK_CLARIFICATION = "ASK_CLARIFICATION"
    IGNORE_BACKGROUND = "IGNORE_BACKGROUND"
    REQUEST_EXPLICIT_CONFIRMATION = "REQUEST_EXPLICIT_CONFIRMATION"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"


# Explicit destructive cancellation requires clear phrasing, never a bare ambiguous word.
_EXPLICIT_CANCEL_RE = re.compile(
    r"\b(?:cancel\s+(?:this|my|the)?\s*(?:cab|ride|taxi|booking|order)?|"
    r"stop\s+booking|don'?t\s+book|never\s*mind|forget\s+it|drop\s+(?:this|the)\s+(?:booking|ride|cab|order)|"
    r"abort|mat\s+karo|rehne\s+do|nahi\s+chahiye|no\s+thanks?|no\s+thank\s+you)\b|"
    r"कैंसल|रद्द",
    re.I,
)

# Navigation back ("go back", "previous question") — must NOT cancel/wipe accepted state.
_NAV_BACK_RE = re.compile(
    r"\b(?:go\s+back|back\s+to\s+(?:the\s+)?previous|previous\s+question|last\s+question|peeche\s+jao)\b",
    re.I,
)

# TTS interruption ("stop speaking", "be quiet") — interrupt audio only, never cancel booking.
_STOP_SPEAKING_RE = re.compile(
    r"\b(?:stop\s+(?:speaking|talking|reading)|shut\s+up|be\s+quiet|chup\s+ho\s+jao|bolna\s+band\s+karo)\b",
    re.I,
)

# Pause request ("wait a second", "hold on") — pause without cancelling.
_PAUSE_RE = re.compile(
    r"\b(?:wait\s+(?:a\s+)?(?:sec(?:ond)?|min(?:ute)?|moment)|hold\s+on|ek\s+(?:sec(?:ond)?|min(?:ute)?)|ruko\s*zara)\b",
    re.I,
)

# Single ambiguous words that frequently collide with STT errors or navigation/interrupts.
_AMBIGUOUS_SINGLE_WORDS = frozenset({
    "back", "stop", "no", "leave", "nothing", "return", "wait", "cancel",
    "bed", "beg", "pack", "bag", "cap", "care", "keep",
})

_EXPECTED_BY_ASK: dict[str, list[str]] = {
    "pickup": ["pickup"],
    "drop": ["drop"],
    "terminal": ["pickup"],
    "passengers": ["passengers", "luggage"],
    "luggage": ["luggage"],
    "time": ["time"],
    "budget_inr": ["budget_inr"],
    "payment": ["payment"],
    "vehicle": ["vehicle"],
}

_CLARIFY_BY_ASK: dict[str, str] = {
    "passengers": "Sorry, how many passengers and bags did you say?",
    "luggage": "Sorry, how many bags will you have?",
    "pickup": "Sorry, could you repeat your pickup location?",
    "drop": "Sorry, could you repeat your destination?",
    "time": "Sorry, is this for right now or a later time?",
    "budget_inr": "Sorry, did you have a budget in mind, or should I skip it?",
    "payment": "Sorry, would you like to pay by cash or UPI?",
}


@dataclass
class FallbackDecision:
    decision: FallbackAction
    context_conflict: bool = False
    speech_recovery_attempted: bool = False
    recovered_transcript: str | None = None
    groq_fallback_called: bool = False
    trigger_reason: str | None = None
    skip_reason: str | None = None
    groq_response_status: str | None = None
    clarification_question: str | None = None
    cancel_allowed: bool = False
    expected_entities: list[str] = field(default_factory=list)
    alternatives_checked: int = 0

    def to_trace_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["decision"] = self.decision.value
        return d


def is_explicit_cancellation(text: str) -> bool:
    """True only when the user unambiguously asked to cancel the booking/order."""
    t = (text or "").strip()
    if not t:
        return False
    # Exclude navigation ("go back"), TTS interrupt ("stop speaking"), and luggage ("no bags").
    if _NAV_BACK_RE.search(t) or _STOP_SPEAKING_RE.search(t):
        return False
    if re.fullmatch(r"\W*(?:no\s+bags?|zero\s+bags?|no\s+luggage)\W*", t, re.I):
        return False
    # Bare single word "back"/"stop"/"leave"/"return" is NEVER an explicit cancellation.
    if t.lower().strip(".,!? ") in ("back", "stop", "leave", "return", "wait", "nothing"):
        return False
    return bool(_EXPLICIT_CANCEL_RE.search(t))


def is_navigation_back(text: str) -> bool:
    return bool(_NAV_BACK_RE.search(text or ""))


def is_stop_speaking(text: str) -> bool:
    return bool(_STOP_SPEAKING_RE.search(text or ""))


def is_pause_request(text: str) -> bool:
    return bool(_PAUSE_RE.search(text or ""))


def recover_from_alternatives(
    alternatives: list[str] | tuple[str, ...] | None,
    *,
    ask_key: str | None,
    extractor: Any,
) -> tuple[str | None, dict[str, Any]]:
    """Layer A: test alternate STT transcripts against context without fabricating words."""
    if not alternatives or not ask_key:
        return None, {}
    expected = _EXPECTED_BY_ASK.get(ask_key, [])
    for alt in alternatives:
        cand = (alt or "").strip()
        if not cand:
            continue
        ent = extractor.extract(cand, ask_key=ask_key)
        slots = ent.to_slots_dict()
        if any(k in slots for k in expected):
            return cand, slots
    return None, {}


def route_turn(
    *,
    transcript: str,
    stage: str | None,
    ask_key: str | None,
    local_intent: str,
    local_confidence_band: str,
    local_matched: str = "",
    extracted_entities: dict[str, Any] | None = None,
    stt_confidence: float | None = None,
    alternatives: list[str] | tuple[str, ...] | None = None,
    extractor: Any = None,
    groq_available: bool = False,
) -> FallbackDecision:
    """Central routing decision BEFORE executing local state updates or cancellations."""
    raw = (transcript or "").strip()
    low = raw.lower().strip(".,!? ")
    entities = extracted_entities or {}
    expected = _EXPECTED_BY_ASK.get(ask_key or "", [])
    clarify = _CLARIFY_BY_ASK.get(ask_key or "", "Sorry, could you say that again?")

    # 1. Explicit TTS interrupt ("stop speaking") — never touch booking state.
    if is_stop_speaking(raw):
        return FallbackDecision(
            decision=FallbackAction.IGNORE_BACKGROUND,
            trigger_reason="tts_interrupt_only",
            skip_reason="tts_interrupt_handled_locally",
            expected_entities=expected,
        )

    # 2. Pause request ("wait a second") — preserve state and pause.
    if is_pause_request(raw):
        return FallbackDecision(
            decision=FallbackAction.ACCEPT_LOCAL,
            skip_reason="pause_request_preserved_state",
            expected_entities=expected,
        )

    # 3. Navigation back ("go back to previous question") — never wipe booking.
    if is_navigation_back(raw):
        return FallbackDecision(
            decision=FallbackAction.ASK_CLARIFICATION,
            context_conflict=False,
            trigger_reason="navigation_back_without_reset",
            skip_reason="navigation_preserves_booking",
            clarification_question=clarify,
            cancel_allowed=False,
            expected_entities=expected,
        )

    # 4. Explicit cancellation ("cancel my booking") — allowed!
    if is_explicit_cancellation(raw):
        return FallbackDecision(
            decision=FallbackAction.ACCEPT_LOCAL,
            cancel_allowed=True,
            skip_reason="explicit_cancellation_confirmed",
            expected_entities=expected,
        )

    # 5. Layer A: Speech Recovery via recognition alternatives when expected entity is missing.
    missing_expected = bool(expected) and not any(k in entities for k in expected)
    is_non_entity_valid = local_intent in ("accept", "reject", "human_handoff", "tracking", "conflict_resolution", "goodbye")
    if stage == "collecting" and missing_expected and not is_non_entity_valid and alternatives and extractor is not None:
        recovered_text, recovered_slots = recover_from_alternatives(
            alternatives, ask_key=ask_key, extractor=extractor
        )
        if recovered_text:
            return FallbackDecision(
                decision=FallbackAction.RETRY_SPEECH_RECOGNITION,
                speech_recovery_attempted=True,
                recovered_transcript=recovered_text,
                trigger_reason="recovered_from_stt_alternatives",
                skip_reason="layer_a_recovery_succeeded",
                expected_entities=expected,
                alternatives_checked=len(alternatives),
            )

    # 6. Ambiguous single word during active collection (e.g. "back" while asking passengers/luggage).
    if (
        stage == "collecting"
        and missing_expected
        and not is_non_entity_valid
        and low in _AMBIGUOUS_SINGLE_WORDS
    ):
        action = FallbackAction.USE_SEMANTIC_FALLBACK if groq_available else FallbackAction.ASK_CLARIFICATION
        return FallbackDecision(
            decision=action,
            context_conflict=True,
            speech_recovery_attempted=bool(alternatives),
            groq_fallback_called=groq_available,
            trigger_reason=f"ambiguous_single_word_missing_expected:{low}",
            skip_reason=None if groq_available else "groq_unavailable_safe_clarification",
            clarification_question=clarify,
            cancel_allowed=False,
            expected_entities=expected,
            alternatives_checked=len(alternatives or ()),
        )

    # 7. Destructive intent conflict (local engine says cancellation without explicit cancel phrasing).
    if local_intent == "cancellation" and not is_explicit_cancellation(raw):
        action = FallbackAction.USE_SEMANTIC_FALLBACK if groq_available else FallbackAction.ASK_CLARIFICATION
        return FallbackDecision(
            decision=action,
            context_conflict=True,
            groq_fallback_called=groq_available,
            trigger_reason="ambiguous_cancellation_blocked",
            skip_reason=None if groq_available else "groq_unavailable_blocked_cancel",
            clarification_question=clarify,
            cancel_allowed=False,
            expected_entities=expected,
        )

    # 8. Unreliable STT confidence or fuzzy/low local confidence → semantic fallback.
    is_fuzzy = local_matched.startswith("fuzzy")
    if (
        (stt_confidence is not None and stt_confidence < 0.45)
        or local_confidence_band != "high"
        or is_fuzzy
        or (stage == "collecting" and missing_expected and not is_non_entity_valid)
    ):
        if groq_available:
            reason = (
                "low_stt_confidence" if (stt_confidence is not None and stt_confidence < 0.45)
                else "fuzzy_match" if is_fuzzy
                else "expected_entity_missing" if (stage == "collecting" and missing_expected and not is_non_entity_valid)
                else f"local_confidence_{local_confidence_band}"
            )
            return FallbackDecision(
                decision=FallbackAction.USE_SEMANTIC_FALLBACK,
                context_conflict=bool(stage == "collecting" and missing_expected),
                groq_fallback_called=True,
                trigger_reason=reason,
                expected_entities=expected,
                alternatives_checked=len(alternatives or ()),
            )
        return FallbackDecision(
            decision=FallbackAction.ASK_CLARIFICATION,
            context_conflict=bool(stage == "collecting" and missing_expected),
            trigger_reason="local_uncertain_groq_unavailable",
            skip_reason="groq_unavailable_safe_clarification",
            clarification_question=clarify,
            expected_entities=expected,
            alternatives_checked=len(alternatives or ()),
        )

    return FallbackDecision(
        decision=FallbackAction.ACCEPT_LOCAL,
        skip_reason="high_confidence_context_aligned",
        expected_entities=expected,
    )
