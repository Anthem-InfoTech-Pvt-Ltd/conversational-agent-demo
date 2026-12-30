"""Response variation & repetition prevention engine (tracks last 10 replies)."""

from __future__ import annotations

from app.conversation.conversation_state import HumanConversationState

_VARIATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "pickup": {
        "en-IN": (
            "Where should the cab pick you up?",
            "What's your pickup location?",
            "Where will you be travelling from?",
            "Tell me the pickup point — e.g., Chandigarh Airport or Sector 22.",
        ),
        "hinglish": (
            "Pickup kahan se rahega?",
            "Aapko kahan se pick karna hai?",
            "Kahan se cab chahiye — jaise Airport ya Sector 22?",
        ),
        "hi-IN": (
            "पिकअप कहाँ से रहेगा?",
            "आपको कहाँ से पिक करना है?",
            "कहाँ से कैब चाहिए — जैसे एयरपोर्ट या सेक्टर 22?",
        ),
    },
    "drop": {
        "en-IN": (
            "Where would you like to go?",
            "What's your destination?",
            "Where should I drop you off?",
            "Tell me the drop location — e.g., Delhi or Airport.",
        ),
        "hinglish": (
            "Jaana kahan hai?",
            "Drop location kya rahegi?",
            "Kahan tak jana hai — jaise Delhi ya Airport?",
        ),
        "hi-IN": (
            "जाना कहाँ है?",
            "ड्रॉप लोकेशन क्या रहेगी?",
            "कहाँ तक जाना है — जैसे दिल्ली या एयरपोर्ट?",
        ),
    },
    "time": {
        "en-IN": (
            "Is this for now, or later? If later, what time?",
            "When would you like to leave?",
            "Should I book it for right now or a later time?",
        ),
        "hinglish": (
            "Abhi jaana hai ya baad mein?",
            "Kab ke liye cab chahiye?",
            "Abhi ke liye book karoon ya kisi aur time?",
        ),
        "hi-IN": (
            "अभी जाना है या बाद में?",
            "कब के लिए कैब चाहिए?",
        ),
    },
    "passengers": {
        "en-IN": (
            "How many people are travelling, and how many bags?",
            "How many passengers and bags will there be?",
            "Just tell me how many people and bags (e.g., 2 people, 1 bag).",
        ),
        "hinglish": (
            "Kitne log hain aur kitne bags?",
            "Kitne passengers aur luggage rahega?",
            "Bas bata dijiye — jaise 2 log, 1 bag.",
        ),
        "hi-IN": (
            "कितने लोग हैं और कितने बैग?",
            "कितने पैसेंजर और सामान रहेगा?",
        ),
    },
    "budget_inr": {
        "en-IN": (
            "Do you have a budget in mind? It's fine to skip this.",
            "Any budget preference, or should I skip that?",
            "Would you like to set a max fare, or skip it?",
        ),
        "hinglish": (
            "Koi budget hai kya? Skip bhi kar sakte ho.",
            "Max fare ka idea hai, ya skip kar dein?",
        ),
        "hi-IN": (
            "कोई बजट है क्या? आप इसे स्किप भी कर सकते हैं।",
        ),
    },
}


def vary_question(
    state: HumanConversationState,
    ask_key: str | None,
    default_text: str,
    *,
    language: str | None = None,
    allow_safety_repeat: bool = False,
) -> tuple[str, bool]:
    """Return (reply_text, was_repeated). Never repeats identical phrasing unnecessarily."""
    if allow_safety_repeat:
        state.recent_replies.append(default_text)
        return default_text, False

    lang = language or state.current_language
    variants = _VARIATIONS.get(ask_key or "", {}).get(lang) or _VARIATIONS.get(ask_key or "", {}).get("en-IN")

    norm_default = " ".join(default_text.lower().split())
    was_repeated = any(" ".join(r.lower().split()) == norm_default for r in state.recent_replies)

    if variants:
        if was_repeated or len(state.recent_questions) > 0 and ask_key in state.recent_questions:
            # Prefer a fresh variation (and if repeated twice, pick the helpful example variation at the end)
            fresh = [v for v in variants if v not in state.recent_replies]
            chosen = fresh[-1] if (was_repeated and len(fresh) > 0 and len(variants) >= 3) else (fresh[0] if fresh else variants[-1])
        else:
            chosen = next((v for v in variants if v not in state.recent_replies), variants[0])
    else:
        chosen = default_text

    if ask_key:
        state.recent_questions.append(ask_key)
    state.recent_replies.append(chosen)
    return chosen, was_repeated
