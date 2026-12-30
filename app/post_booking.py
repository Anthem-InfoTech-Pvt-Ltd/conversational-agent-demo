"""V3.0 Post-Booking Experience: Natural Gratitude Closure, ID Recall & NLG Polish."""

from __future__ import annotations

import re

from app import tracking

_GRATITUDE_CLOSE_RE = re.compile(
    r"^\W*(?:ok(?:ay)?[,\s]+)?(?:thank\s+you(?:\s+thank\s+you|\s+so\s+much|\s+very\s+much)?|"
    r"thanks?(?:\s+a\s+lot|\s+thanks?)?|dhany[vw]?a+d|dhanyavaad|shukriya|theek\s+hai\s+bhai|"
    r"thik\s+hai\s+bhai|bas\s+itna\s+hi|that'?s\s+all|okay\s+bye|ok\s+bye|bye+)\W*$",
    re.I,
)
_EXTRA_REQUEST_RE = re.compile(
    r"\b(?:another|book|order|cab|ride|taxi|food|change|cancel|track|when|where|what|how|why|help|status|id|number)\b",
    re.I,
)
_ASK_BOOKING_ID_RE = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+my\s+(?:booking|ride)\s*(?:id|number|ref(?:erence)?)|"
    r"repeat\s+my\s+(?:booking|ride)\s*(?:id|number)|"
    r"meri?\s+booking\s*(?:id|number)\s+kya\s+hai|"
    r"tell\s+me\s+my\s+booking\s*(?:id|number))\b",
    re.I,
)
_LATEST_FOR_LATER_RE = re.compile(r"^\W*(?:latest|latter|later\s+please)\W*$", re.I)


def is_post_booking_farewell(text: str, *, has_completed_booking: bool) -> bool:
    """True when user expresses gratitude/closing after a booking with no new request."""
    if not has_completed_booking:
        return False
    raw = (text or "").strip()
    if not raw or _EXTRA_REQUEST_RE.search(raw):
        return False
    return bool(_GRATITUDE_CLOSE_RE.match(raw))


def is_booking_id_recall(text: str) -> bool:
    return bool(_ASK_BOOKING_ID_RE.search(text or ""))


def booking_id_recall_reply(session_id: str) -> str:
    ids = list(tracking._by_session.get(session_id, []))
    cab_ids = [bid for bid in ids if str(bid).startswith("CAB-")]
    if not cab_ids:
        return "I don't have a confirmed cab booking ID in this session yet."
    latest = cab_ids[-1]
    st = tracking.status(latest)
    if st:
        return f"Your booking ID is {latest} ({st.get('title')}, status: {st.get('label')})."
    return f"Your booking ID is {latest}."


def is_latest_schedule_ambiguity(text: str, *, ask_key: str | None) -> bool:
    return ask_key == "time" and bool(_LATEST_FOR_LATER_RE.match(text or ""))


def polish_reply(text: str | None) -> str | None:
    """Clean awkward prepositions and duplicate punctuation in generated replies."""
    if not text:
        return text
    s = text
    # "at tomorrow 11:00 a.m.." -> "tomorrow at 11:00 AM."
    s = re.sub(r"\bat\s+(tomorrow|today)\s+(\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?))", r"\1 at \2", s, flags=re.I)
    s = re.sub(r"\ba\.m\.", "AM", s, flags=re.I)
    s = re.sub(r"\bp\.m\.", "PM", s, flags=re.I)
    # Remove duplicate trailing punctuation like ".." or "?. "
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"\?\.", "?", s)
    s = re.sub(r"!\.", "!", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s
