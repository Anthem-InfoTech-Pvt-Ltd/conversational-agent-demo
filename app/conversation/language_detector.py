"""Dynamic language detection (English, Devanagari Hindi, Roman Hindi / Hinglish).

Preserves explicit user preferences ("please speak in English", "Hindi me bolo")
and avoids flipping language because of a single loanword ("airport", "cab", "UPI").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")

_EXPLICIT_EN_RE = re.compile(
    r"\b(?:speak\s+(?:in\s+)?english|in\s+english|english\s+please|talk\s+in\s+english|"
    r"english\s+me(?:in)?\s+bolo|angrezi\s+me(?:in)?)\b",
    re.I,
)
_EXPLICIT_HI_RE = re.compile(
    r"\b(?:speak\s+(?:in\s+)?hindi|in\s+hindi|hindi\s+please|talk\s+in\s+hindi|"
    r"hindi\s+me(?:in)?\s+bolo|hindi\s+me(?:in)?\s+baat)\b|हिंदी\s+में",
    re.I,
)
_EXPLICIT_HINGLISH_RE = re.compile(r"\b(?:hinglish\s+me(?:in)?|in\s+hinglish|hinglish\s+please)\b", re.I)

_ROMAN_HI_MARKERS = frozenset({
    "mujhe", "mera", "meri", "mere", "chahiye", "jana", "jaana", "hai", "hain",
    "kahan", "kaha", "kab", "kitna", "kitne", "kitni", "karo", "kar", "kardo",
    "batao", "bata", "bataiye", "kal", "aaj", "parso", "abhi", "subah", "shaam",
    "raat", "baje", "nahi", "nahin", "haan", "haanji", "theek", "thik", "achha",
    "acha", "accha", "ruko", "zara", "thoda", "thodi", "pehle", "baad", "mein",
    "me", "se", "ko", "ke", "ka", "ki", "aur", "ya", "log", "logon", "bande",
    "ek", "do", "teen", "char", "chaar", "paanch", "sasta", "mehenga", "mahnga",
    "bhook", "khana", "pani", "paani", "insaan", "jaldi", "samajh", "galti",
    "rehne", "wahi", "iski", "uski", "jagah", "kripya", "bhai", "yaar", "ji",
})

_EN_MARKERS = frozenset({
    "the", "is", "are", "was", "need", "want", "book", "from", "to", "where",
    "when", "how", "what", "which", "please", "thank", "thanks", "tomorrow",
    "today", "people", "passengers", "bags", "luggage", "budget", "skip",
    "change", "destination", "pickup", "actually", "sorry", "cancel", "order",
    "human", "support", "agent", "speak", "english", "would", "could", "should",
    "right", "now", "later", "evening", "morning", "affordable", "cheaper",
    "expensive", "switch", "confirm", "ready", "wait", "hold", "minute",
})


@dataclass(frozen=True)
class LanguageResult:
    language: str  # "en-IN" | "hi-IN" | "hinglish"
    confidence: float
    explicit_change: bool = False
    speech_locale: str = "en-IN"  # compatible browser SpeechSynthesis locale


def detect_language(
    text: str,
    *,
    current_language: str = "en-IN",
    preferred_language: str | None = None,
    explicit_preference: bool = False,
) -> LanguageResult:
    raw = (text or "").strip()
    if not raw:
        lang = preferred_language or current_language
        return LanguageResult(lang, 0.5, False, "hi-IN" if lang == "hi-IN" else "en-IN")

    # 1. Explicit preference always wins immediately
    if _EXPLICIT_EN_RE.search(raw):
        return LanguageResult("en-IN", 0.99, True, "en-IN")
    if _EXPLICIT_HI_RE.search(raw):
        return LanguageResult("hi-IN", 0.99, True, "hi-IN")
    if _EXPLICIT_HINGLISH_RE.search(raw):
        return LanguageResult("hinglish", 0.99, True, "en-IN")

    # 2. If user locked an explicit preference earlier, respect it unless Devanagari script is typed
    if explicit_preference and preferred_language:
        if _DEVANAGARI_RE.search(raw):
            return LanguageResult("hi-IN", 0.92, False, "hi-IN")
        return LanguageResult(preferred_language, 0.85, False, "hi-IN" if preferred_language == "hi-IN" else "en-IN")

    # 3. Devanagari Hindi script
    dev_chars = len(_DEVANAGARI_RE.findall(raw))
    if dev_chars >= 2:
        return LanguageResult("hi-IN", min(0.98, 0.72 + dev_chars * 0.03), False, "hi-IN")

    # 4. Roman Hindi / Hinglish vs English token scoring
    tokens = re.findall(r"[a-z]+", raw.lower())
    if not tokens:
        return LanguageResult(current_language, 0.5, False, "hi-IN" if current_language == "hi-IN" else "en-IN")

    hi_hits = sum(1 for t in tokens if t in _ROMAN_HI_MARKERS)
    en_hits = sum(1 for t in tokens if t in _EN_MARKERS)

    # Single token ("ok", "cab", "airport", "yes") never flips language
    if len(tokens) == 1 and hi_hits == 0:
        return LanguageResult(current_language, 0.65, False, "hi-IN" if current_language == "hi-IN" else "en-IN")

    if hi_hits >= 2 and en_hits >= 1:
        return LanguageResult("hinglish", min(0.92, 0.65 + hi_hits * 0.07), False, "en-IN")
    if hi_hits >= 2 and en_hits == 0:
        return LanguageResult("hinglish", min(0.94, 0.70 + hi_hits * 0.06), False, "en-IN")
    if hi_hits == 1 and len(tokens) <= 2 and tokens[0] in ("haan", "nahi", "abhi", "kal", "parso", "ruko"):
        return LanguageResult("hinglish", 0.78, False, "en-IN")
    if en_hits >= 2 and hi_hits == 0:
        return LanguageResult("en-IN", min(0.95, 0.72 + en_hits * 0.05), False, "en-IN")
    if en_hits > hi_hits and hi_hits == 0:
        return LanguageResult("en-IN", 0.78, False, "en-IN")

    return LanguageResult(current_language, 0.6, False, "hi-IN" if current_language == "hi-IN" else "en-IN")
