"""Context-aware natural acknowledgements with repetition avoidance."""

from __future__ import annotations

from app.conversation.conversation_state import HumanConversationState

_ACKS = {
    "en-IN": {
        "short": ("Got it.", "Sure.", "Alright.", "Understood.", "That works."),
        "correction": ("Updated.", "Got it, changed.", "Alright, updated."),
        "wait": ("Let me check that.", "One moment.", "Checking right now."),
    },
    "hinglish": {
        "short": ("Theek hai.", "Ji, bilkul.", "Achha, samajh gaya.", "Haan ji."),
        "correction": ("Update kar diya.", "Theek hai, change kar diya.", "Ji, badal diya."),
        "wait": ("Ek second, check karta hoon.", "Bas ek moment."),
    },
    "hi-IN": {
        "short": ("ठीक है।", "जी, बिल्कुल।", "अच्छा, समझ गया।", "हाँ जी।"),
        "correction": ("अपडेट कर दिया।", "ठीक है, बदल दिया।"),
        "wait": ("एक सेकंड, देखता हूँ।", "बस एक पल।"),
    },
}


def pick_acknowledgement(
    state: HumanConversationState,
    *,
    kind: str = "short",
    language: str | None = None,
    frustration_level: str = "LOW",
    force: bool = False,
) -> str | None:
    """Return a concise, non-repetitive acknowledgement or None when skipping feels more natural."""
    lang = language or state.current_language
    pool = _ACKS.get(lang, _ACKS["en-IN"]).get(kind, _ACKS["en-IN"]["short"])

    # Do not over-acknowledge when user is frustrated or already acknowledged last turn.
    if frustration_level in ("HIGH",) and kind == "short" and not force:
        return None
    if not force and state.recent_acks and kind == "short" and len(state.recent_replies) % 2 == 1:
        return None

    chosen = next((p for p in pool if p not in state.recent_acks), pool[0])
    state.recent_acks.append(chosen)
    return chosen
