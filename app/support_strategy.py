"""V2.6 + V2.7 + V2.8 AI-First Customer Support, Booking ID Intelligence & DB Lookup.

Maintains persistent session-level support context (in memory, no new DB tables)
with:
- Explicit expected_answer_type ("BOOKING_ID" when asking for booking reference)
- Voice/text booking ID extraction (EN/HI spoken digits, double/triple, leading zeros)
- Format validation (CAB-XXXXXXXX / complete digits vs incomplete like "32455", "324")
- Parameterized MySQL lookup on cab_bookings with ownership verification
- Non-repetitive 3-step loop prevention (never repeats the same question forever)
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from app import activity, db, tracking

_EMERGENCY_RE = re.compile(r"\b(?:emergency|unsafe|police|ambulance|accident|danger)\b", re.I)
_DIRECT_OR_DECLINE_AI_RE = re.compile(
    r"\b(?:direct(?:ly)?|no\s+questions?|don'?t\s+want\s+ai|not\s+ai|no\s+ai|skip|"
    r"just\s+connect|escalate|manager\s+now|now\s+please|refuse|nahi\s+batana|seedha\s+connect)\b",
    re.I,
)
_HUMAN_ESCALATION_RE = re.compile(
    r"\b(?:human|real\s+person|live\s+agent|customer\s+(?:care|support)|representative|manager|"
    r"connect\s+(?:me\s+)?(?:to|with)|agent\s+se\s+baat|insaan\s+se\s+baat)\b",
    re.I,
)
_EXPLICIT_NEW_BOOKING_RE = re.compile(
    r"\b(?:another\s+(?:cab|ride|taxi)|new\s+(?:cab|ride|taxi|booking)|book\s+another|"
    r"want\s+(?:another|a\s+new)\s+(?:cab|ride|taxi)|today\s+(?:too|also)|dusri\s+cab|nayi\s+cab)\b",
    re.I,
)
_EXIT_SUPPORT_RE = re.compile(
    r"\b(?:never\s*mind|exit\s+support|leave\s+support|back\s+to\s+main|go\s+back|that'?s\s+all|resolved|fixed|thanks,?\s+got\s+it)\b",
    re.I,
)
_BOOKING_ID_RE = re.compile(r"\b((?:CAB|FD|TK|HO)[-\s]?\d{4,12})\b", re.I)

_DIGIT_WORDS: dict[str, str] = {
    "zero": "0", "oh": "0", "shunya": "0", "शून्य": "0",
    "one": "1", "ek": "1", "एक": "1",
    "two": "2", "do": "2", "दो": "2",
    "three": "3", "teen": "3", "तीन": "3",
    "four": "4", "char": "4", "chaar": "4", "चार": "4",
    "five": "5", "paanch": "5", "panch": "5", "पांच": "5", "पाँच": "5",
    "six": "6", "chhe": "6", "che": "6", "छह": "6",
    "seven": "7", "saat": "7", "सात": "7",
    "eight": "8", "aath": "8", "आठ": "8",
    "nine": "9", "nau": "9", "नौ": "9",
}

_DRIVER_NOT_ARRIVED_RE = re.compile(
    r"\b(?:not\s+here|hasn'?t\s+arrived|haven'?t\s+arrived|did\s+not\s+arrive|didn'?t\s+arrive|"
    r"not\s+coming|not\s+come|no\s+show|abhi\s+tak\s+nahi\s+aay[ai]|nahi\s+aay[ai]|"
    r"nahi\s+pohunch|cab\s+nahi\s+aayi|driver\s+nahi\s+aaya|still\s+waiting|where\s+is\s+(?:my\s+)?(?:cab|driver|ride))\b",
    re.I,
)
_DRIVER_DELAYED_RE = re.compile(r"\b(?:late|delay(?:ed)?|taking\s+(?:too\s+)?long|stuck|bahut\s+late|der\s+ho\s+rahi)\b", re.I)
_DRIVER_NOT_RESPONDING_RE = re.compile(r"\b(?:not\s+(?:picking|answering|responding)|unreachable|phone\s+off|call\s+nahi\s+utha)\b", re.I)
_DRIVER_CANCELLED_RE = re.compile(r"\b(?:driver\s+cancelled|driver\s+canceled|he\s+cancelled|cab\s+cancelled\s+by\s+driver)\b", re.I)
_PAYMENT_ISSUE_RE = re.compile(
    r"\b(?:paid\s+but|payment\s+(?:deducted|failed|issue|error)|money\s+deducted|charged\s+twice|double\s+charg\w*|"
    r"paise\s+kat\s+gaye|amount\s+deducted|not\s+showing|booking\s+missing|no\s+confirmation)\b",
    re.I,
)
_REFUND_RE = re.compile(r"\b(?:refund|paise\s+wapas|money\s+back)\b", re.I)
_FOOD_DELAYED_RE = re.compile(
    r"\b(?:food\s+(?:order|hasn'?t\s+arrived|haven'?t\s+arrived|not\s+arrived|is\s+late|nahi\s+aaya)|"
    r"order\s+(?:is\s+)?(?:delayed|late|not\s+received)|khana\s+nahi\s+aaya|delivery\s+late)\b",
    re.I,
)
_EXISTING_BOOKED_RE = re.compile(
    r"\b(?:already\s+book(?:ed)?|i\s+booked|i\s+book\s+(?:the\s+|a\s+)?cab|cab\s+book\s+ki\s+thi|"
    r"existing\s+booking|my\s+booking|have\s+a\s+booking|earlier\s+booking)\b",
    re.I,
)
_AFFIRM_COMPLAINT_RE = re.compile(r"^\W*(?:yes|yeah|yep|sure|ok|okay|please|go\s+ahead|register\s+it|open\s+ticket|haan|han|ji|kar\s+do)\W*$", re.I)

_OFFER_REPLY = {
    "en-IN": (
        "Of course! Could you briefly tell me what you need help with? "
        "I may be able to resolve it immediately, or you can say 'human support' to connect right away."
    ),
    "hinglish": (
        "Ji bilkul! Thoda bata sakte hain kis cheez me help chahiye? "
        "Main turant resolve karne ki koshish karunga, ya 'human support' bol kar seedha connect ho sakte hain."
    ),
    "hi-IN": (
        "जी बिल्कुल! क्या आप संक्षेप में बता सकते हैं कि किस चीज़ में मदद चाहिए? "
        "मैं तुरंत हल करने की कोशिश करूँगा, या आप 'ह्यूमन सपोर्ट' बोल सकते हैं।"
    ),
}

_ESCALATION_OFFER = {
    "en-IN": "I'm sorry, I'm having trouble resolving this. Would you like to speak with our support team?",
    "hinglish": "Sorry, mujhe ye resolve karne me dikkat aa rahi hai. Kya aap humari support team se baat karna chahenge?",
    "hi-IN": "क्षमा कीजिए, मुझे इसे हल करने में परेशानी हो रही है। क्या आप हमारी सपोर्ट टीम से बात करना चाहेंगे?",
}


@dataclass
class SupportState:
    human_support_requested: bool = False
    ai_assistance_offered: bool = False
    support_request_count: int = 0
    support_mode: bool = False
    support_issue: str | None = None
    support_category: str | None = None
    existing_booking_reference: str | None = None
    pending_support_question: str | None = None
    expected_answer_type: str | None = None
    awaiting_booking_id: bool = False
    booking_lookup_attempts: int = 0
    invalid_reference_attempts: int = 0
    consecutive_understanding_failures: int = 0
    last_candidate_reference: str | None = None
    last_lookup_result: str | None = None
    last_assistant_question: str | None = None
    repeated_question_count: int = 0
    resolution_attempts: int = 0
    customer_requested_human: bool = False
    customer_declined_ai: bool = False
    support_resolution_status: str = "idle"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_STATES: dict[str, SupportState] = {}


def state(session_id: str) -> SupportState:
    return _STATES.setdefault(session_id, SupportState())


def reset(session_id: str) -> None:
    _STATES.pop(session_id, None)


def mask_reference(ref: str | None) -> str | None:
    if not ref:
        return None
    if len(ref) <= 4:
        return "*" * len(ref)
    return f"{ref[:4]}***{ref[-2:]}"


def extract_booking_reference(text: str) -> str | None:
    """Extract a booking reference from text or spoken EN/HI digits (preserving leading zeros)."""
    raw = (text or "").strip()
    if not raw:
        return None
    # 1. Prefixed IDs: "CAB-38424125", "CAB 38424125", "FD-123456"
    if m := _BOOKING_ID_RE.search(raw):
        cleaned = re.sub(r"\s+", "-", m.group(1).upper())
        if "-" not in cleaned:
            cleaned = re.sub(r"^([A-Z]+)(\d+)$", r"\1-\2", cleaned)
        return cleaned

    # 2. Spoken EN/HI digits including "double five" / "triple two"
    tokens = re.findall(r"[\w\u0900-\u097f]+", raw.lower())
    digits: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("double", "triple") and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            d = nxt if (nxt.isdigit() and len(nxt) == 1) else _DIGIT_WORDS.get(nxt)
            if d is not None:
                digits.append(d * (2 if tok == "double" else 3))
                i += 2
                continue
        if tok.isdigit():
            digits.append(tok)
        elif tok in _DIGIT_WORDS:
            digits.append(_DIGIT_WORDS[tok])
        i += 1
    if digits:
        return "".join(digits)
    return None


def validate_booking_reference(cand: str | None) -> tuple[bool, str]:
    """Validate candidate booking reference against real CAB-XXXXXXXX format rules."""
    if not cand:
        return False, "INVALID_FORMAT"
    s = cand.strip().upper()
    if re.fullmatch(r"(?:CAB|FD|TK|HO)-\d{6,12}", s):
        return True, "VALID_PREFIXED"
    if re.fullmatch(r"\d{6,12}", s):
        return True, "VALID_DIGITS"
    if re.fullmatch(r"(?:CAB|FD|TK|HO)-\d{1,5}", s) or re.fullmatch(r"\d{1,5}", s):
        return False, "INCOMPLETE_REFERENCE"
    return False, "INVALID_FORMAT"


def _lookup_booking_db(ride_id: str, session_id: str) -> tuple[str, dict[str, Any] | None]:
    """Parameterized lookup on existing MySQL cab_bookings table with ownership check."""
    if not db.is_enabled():
        return "DATABASE_UNAVAILABLE", None
    lookup_id = ride_id if "-" in ride_id else f"CAB-{ride_id}"
    try:
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """SELECT ride_id, session_id, status, pickup, drop_location, vehicle,
                          driver, distance_km, fare_inr, scheduled_pickup_at
                   FROM cab_bookings WHERE ride_id = %s LIMIT 1""",
                (lookup_id,),
            )
            row = cur.fetchone()
    except Exception:
        return "DATABASE_UNAVAILABLE", None
    if not row:
        return "BOOKING_NOT_VERIFIED", None
    # Strict ownership check: NEVER disclose another session's booking details.
    owner = row.get("session_id")
    if owner and owner != session_id:
        return "ADDITIONAL_VERIFICATION_REQUIRED", None
    status = str(row.get("status") or "").lower()
    if status == "completed":
        return "VERIFIED_COMPLETED_BOOKING", row
    if status == "cancelled":
        return "VERIFIED_CANCELLED_BOOKING", row
    return "VERIFIED_ACTIVE_BOOKING", row


def _non_repetitive_id_prompt(st: SupportState, status: str, candidate: str | None) -> str:
    """Escalate helpfully instead of repeating the exact same question forever."""
    attempt = st.booking_lookup_attempts
    if status == "DATABASE_UNAVAILABLE":
        return "I'm having trouble accessing booking details right now. Please give me a moment, or type the booking ID again."
    if status == "ADDITIONAL_VERIFICATION_REQUIRED":
        return "For your privacy, I can't share details for that booking ID without extra verification. Please say 'human support' for assistance."
    if attempt <= 1:
        if status == "INCOMPLETE_REFERENCE":
            return (
                f"'{candidate}' doesn't appear to be a complete booking ID (they usually look like CAB-12345678). "
                f"Could you check your confirmation message and share the full ID?"
            )
        if status == "BOOKING_NOT_VERIFIED":
            return f"I couldn't verify booking reference '{candidate}'. Could you double-check the number from your confirmation?"
        return "That doesn't appear to be a valid booking ID. Could you check your confirmation message (e.g. CAB-12345678)?"
    if attempt == 2:
        return (
            f"I still couldn't match '{candidate or 'that reference'}'. "
            f"You can type the full booking ID in the text box (e.g. CAB-12345678), or read the digits slowly."
        )
    return (
        "I'm having trouble verifying your booking ID. "
        "Please type it directly in the chat, or say 'human support' to connect with our support team."
    )


def record_resolution_attempt(session_id: str, issue: str | None = None) -> SupportState:
    st = state(session_id)
    st.resolution_attempts += 1
    if issue and not st.support_issue:
        st.support_issue = issue.strip()[:200]
    return st


def should_offer_ai_first(
    session_id: str,
    text: str,
    *,
    language: str = "en-IN",
    reason: str = "",
) -> tuple[bool, str | None]:
    """V2.6 gate: offer AI help once on a general first request for customer care."""
    st = state(session_id)
    raw = (text or "").strip()
    st.human_support_requested = True
    st.customer_requested_human = True
    st.support_request_count += 1

    if _EMERGENCY_RE.search(raw) or "upset" in (reason or "").lower():
        st.customer_declined_ai = True
        st.support_resolution_status = "escalated"
        return False, None

    if _DIRECT_OR_DECLINE_AI_RE.search(raw):
        st.customer_declined_ai = True
        st.support_resolution_status = "escalated"
        return False, None

    if st.ai_assistance_offered or st.support_request_count >= 2:
        st.customer_declined_ai = True
        st.support_resolution_status = "escalated"
        return False, None

    st.ai_assistance_offered = True
    st.support_mode = True
    st.expected_answer_type = "SUPPORT_ISSUE"
    st.support_resolution_status = "awaiting_issue"
    st.pending_support_question = "briefly tell me what you need help with"
    return True, _OFFER_REPLY.get(language, _OFFER_REPLY["en-IN"])


def classify_support_category(text: str) -> str | None:
    """Semantically classify an existing-booking / support utterance."""
    raw = (text or "").strip()
    if not raw:
        return None
    if _EXPLICIT_NEW_BOOKING_RE.search(raw):
        return "NEW_CAB_BOOKING"
    if _PAYMENT_ISSUE_RE.search(raw):
        return "PAYMENT_DEDUCTED"
    if _REFUND_RE.search(raw):
        return "REFUND_ENQUIRY"
    if _FOOD_DELAYED_RE.search(raw):
        return "FOOD_ORDER_DELAYED"
    if _DRIVER_CANCELLED_RE.search(raw):
        return "DRIVER_CANCELLED"
    if _DRIVER_NOT_RESPONDING_RE.search(raw):
        return "DRIVER_NOT_RESPONDING"
    if _DRIVER_NOT_ARRIVED_RE.search(raw):
        return "DRIVER_NOT_ARRIVED"
    if _DRIVER_DELAYED_RE.search(raw):
        return "DRIVER_DELAYED"
    if _EXISTING_BOOKED_RE.search(raw):
        return "EXISTING_BOOKING_ENQUIRY"
    if _BOOKING_ID_RE.search(raw):
        return "EXISTING_BOOKING_ENQUIRY"
    return None


def is_existing_booking_issue(text: str) -> bool:
    cat = classify_support_category(text)
    return cat is not None and cat != "NEW_CAB_BOOKING"


def _session_bookings(session_id: str, kind: str | None = None) -> list[dict[str, Any]]:
    ids = list(tracking._by_session.get(session_id, []))
    out = []
    for bid in ids:
        st = tracking.status(bid)
        if not st:
            continue
        if kind and st.get("kind") != kind:
            continue
        if st.get("session_id") == session_id:
            out.append(st)
    return out


def handle_support_turn(
    session_id: str,
    text: str,
    *,
    language: str = "en-IN",
    turn_id: str | None = None,
) -> dict[str, Any] | None:
    """Intercept and resolve existing-booking / support turns BEFORE new-booking routing."""
    st = state(session_id)
    raw = (text or "").strip()
    if not raw:
        return None

    cat = classify_support_category(raw)
    if cat == "NEW_CAB_BOOKING":
        st.support_mode = False
        st.awaiting_booking_id = False
        st.expected_answer_type = None
        st.pending_support_question = None
        return None

    if not st.support_mode and not is_existing_booking_issue(raw):
        return None

    if st.support_mode and _EXIT_SUPPORT_RE.search(raw) and not is_existing_booking_issue(raw):
        st.support_mode = False
        st.awaiting_booking_id = False
        st.expected_answer_type = None
        st.pending_support_question = None
        st.support_resolution_status = "resolved"
        return {
            "action": "chat",
            "reply": "Got it! Let me know if you need anything else — I can book a cab, order food, or help with an order.",
            "handoff": False,
            "category": "EXIT_SUPPORT",
            "booking_found": False,
        }

    # Multi-intent priority: if customer combines a specific issue with a FIRST-TIME
    # general customer care request ("My cab is not here I want to talk to customer care"),
    # acknowledge the specific issue and offer AI resolution ONCE before dummy handoff.
    if _HUMAN_ESCALATION_RE.search(raw) or _EMERGENCY_RE.search(raw) or _DIRECT_OR_DECLINE_AI_RE.search(raw):
        is_emergency = bool(_EMERGENCY_RE.search(raw))
        is_direct = bool(_DIRECT_OR_DECLINE_AI_RE.search(raw))
        if (
            cat
            and cat != "NEW_CAB_BOOKING"
            and not is_emergency
            and not is_direct
            and not st.ai_assistance_offered
            and st.support_request_count == 0
        ):
            st.support_mode = True
            st.human_support_requested = True
            st.customer_requested_human = True
            st.ai_assistance_offered = True
            st.support_request_count = 1
            st.support_category = cat
            st.support_issue = raw[:200]
            st.support_resolution_status = "awaiting_ai_choice"
            offer_by_cat = {
                "DRIVER_NOT_ARRIVED": (
                    "I'm sorry your cab hasn't arrived. I can check your ride status right away, "
                    "or you can speak directly with customer support. Would you like me to check first?"
                ),
                "DRIVER_DELAYED": (
                    "I'm sorry your driver is delayed. I can check your ride status right away, "
                    "or you can speak directly with customer support. Would you like me to check first?"
                ),
                "FOOD_ORDER_DELAYED": (
                    "I'm sorry your food order hasn't arrived yet. I can check your order status right away, "
                    "or you can speak directly with customer support. Would you like me to check first?"
                ),
                "PAYMENT_DEDUCTED": (
                    "I'm sorry about the payment issue. I can check your booking and payment details right away, "
                    "or you can speak directly with customer support. Would you like me to check first?"
                ),
            }
            return {
                "action": "ask_followup",
                "reply": offer_by_cat.get(
                    cat,
                    "I'm sorry about that. I can check this right away, or you can speak directly with customer support. Would you like me to check first?",
                ),
                "handoff": False,
                "category": cat,
                "booking_found": False,
            }
        st.support_request_count += 1
        st.customer_declined_ai = True
        st.support_resolution_status = "escalated"
        return {
            "action": "handoff",
            "reply": None,
            "handoff": True,
            "category": "HUMAN_ESCALATION",
            "booking_found": False,
        }

    # Customer declined AI after being offered once ("No, I want a human").
    if st.support_resolution_status == "awaiting_ai_choice" and re.match(
        r"^\W*(?:no|nope|nah|nahi|not\s+really)\b", raw, re.I
    ):
        st.support_request_count += 1
        st.customer_declined_ai = True
        st.support_resolution_status = "escalated"
        return {
            "action": "handoff",
            "reply": None,
            "handoff": True,
            "category": "HUMAN_ESCALATION",
            "booking_found": False,
        }

    st.support_mode = True
    st.resolution_attempts += 1
    if cat:
        st.support_category = cat
    if not st.support_issue and cat != "EXISTING_BOOKING_ENQUIRY":
        st.support_issue = raw[:200]

    if st.support_resolution_status == "awaiting_consent" and _AFFIRM_COMPLAINT_RE.match(raw):
        st.support_resolution_status = "escalated"
        return {
            "action": "handoff",
            "reply": None,
            "handoff": True,
            "category": "CUSTOMER_COMPLAINT",
            "booking_found": False,
        }

    # V2.8: Context-aware booking ID extraction (runs whenever awaiting BOOKING_ID OR prefixed ID present).
    explicit_prefixed = _BOOKING_ID_RE.search(raw)
    if st.awaiting_booking_id or explicit_prefixed:
        cand = extract_booking_reference(raw)
        if cand is not None:
            st.booking_lookup_attempts += 1
            st.last_candidate_reference = mask_reference(cand)
            activity.emit("VERIFYING_BOOKING_ID", session_id=session_id, turn_id=turn_id)
            valid, fmt_status = validate_booking_reference(cand)
            if not valid:
                st.invalid_reference_attempts += 1
                st.last_lookup_result = fmt_status
                st.expected_answer_type = "BOOKING_ID"
                st.awaiting_booking_id = True
                reply = _non_repetitive_id_prompt(st, fmt_status, cand)
                st.last_assistant_question = reply
                return {
                    "action": "ask_followup",
                    "reply": reply,
                    "handoff": False,
                    "category": st.support_category or fmt_status,
                    "booking_found": False,
                    "lookup_status": fmt_status,
                }

            # Check in-memory session tracking first (fast path, strict ownership).
            norm_id = cand if "-" in cand else f"CAB-{cand}"
            item = tracking.status(norm_id)
            if item:
                if item.get("session_id") != session_id:
                    st.last_lookup_result = "ADDITIONAL_VERIFICATION_REQUIRED"
                    reply = _non_repetitive_id_prompt(st, "ADDITIONAL_VERIFICATION_REQUIRED", norm_id)
                    return {
                        "action": "ask_followup",
                        "reply": reply,
                        "handoff": False,
                        "category": "BOOKING_NOT_AUTHORIZED",
                        "booking_found": False,
                        "lookup_status": "ADDITIONAL_VERIFICATION_REQUIRED",
                    }
                st.existing_booking_reference = norm_id
                st.awaiting_booking_id = False
                st.expected_answer_type = None
                st.last_lookup_result = "VERIFIED_ACTIVE_BOOKING"
                st.support_resolution_status = "resolved"
                return {
                    "action": "track",
                    "reply": f"I've found your booking {norm_id}: {item.get('title')} — current status is {item.get('label')}. Would you like me to help with anything else?",
                    "handoff": False,
                    "category": st.support_category or "BOOKING_STATUS",
                    "booking_found": True,
                    "lookup_status": "VERIFIED_ACTIVE_BOOKING",
                }

            # Real parameterized MySQL lookup on cab_bookings.
            activity.emit("RETRIEVING_RIDE_DETAILS", session_id=session_id, turn_id=turn_id)
            db_status, row = _lookup_booking_db(norm_id, session_id)
            st.last_lookup_result = db_status
            if row and db_status in ("VERIFIED_ACTIVE_BOOKING", "VERIFIED_COMPLETED_BOOKING", "VERIFIED_CANCELLED_BOOKING"):
                st.existing_booking_reference = row["ride_id"]
                st.awaiting_booking_id = False
                st.expected_answer_type = None
                st.support_resolution_status = "resolved"
                activity.emit("CHECKING_DRIVER_STATUS", session_id=session_id, turn_id=turn_id)
                return {
                    "action": "track",
                    "reply": (
                        f"I've found your booking {row['ride_id']} ({row.get('pickup')} → {row.get('drop_location')}). "
                        f"Status: {row.get('status')}, driver: {row.get('driver') or 'not assigned yet'}. "
                        f"Is there anything else you need help with?"
                    ),
                    "handoff": False,
                    "category": st.support_category or db_status,
                    "booking_found": True,
                    "lookup_status": db_status,
                }
            reply = _non_repetitive_id_prompt(st, db_status, norm_id)
            st.last_assistant_question = reply
            return {
                "action": "ask_followup",
                "reply": reply,
                "handoff": False,
                "category": st.support_category or db_status,
                "booking_found": False,
                "lookup_status": db_status,
            }

    # Emit context-accurate live robot activity message.
    if st.support_category in ("PAYMENT_DEDUCTED", "REFUND_ENQUIRY"):
        activity.emit("CHECKING_PAYMENT_DETAILS", session_id=session_id, turn_id=turn_id)
    elif st.support_category in ("DRIVER_NOT_ARRIVED", "DRIVER_DELAYED", "DRIVER_NOT_RESPONDING", "DRIVER_CANCELLED"):
        activity.emit("CHECKING_DRIVER_STATUS", session_id=session_id, turn_id=turn_id)
    elif st.support_category == "FOOD_ORDER_DELAYED":
        activity.emit("CHECKING_ORDER", session_id=session_id, turn_id=turn_id)
    else:
        activity.emit("CHECKING_BOOKING", session_id=session_id, turn_id=turn_id)

    kind = "food_ordering" if st.support_category == "FOOD_ORDER_DELAYED" else "cab_booking"
    bookings = _session_bookings(session_id, kind=kind)

    if len(bookings) > 1:
        ids = ", ".join(b["id"] for b in bookings[:3])
        st.support_resolution_status = "awaiting_booking_id"
        st.expected_answer_type = "BOOKING_ID"
        st.awaiting_booking_id = True
        st.pending_support_question = "which booking ID"
        return {
            "action": "ask_followup",
            "reply": f"I found multiple bookings on this session ({ids}). Which booking ID are you referring to?",
            "handoff": False,
            "category": st.support_category or "EXISTING_BOOKING_ENQUIRY",
            "booking_found": True,
        }

    if len(bookings) == 1:
        b = bookings[0]
        st.existing_booking_reference = b["id"]
        st.awaiting_booking_id = False
        st.expected_answer_type = None
        label = b.get("label") or b.get("stage")
        eta = b.get("minutes_left")
        st.support_resolution_status = "awaiting_consent"
        if st.support_category in ("DRIVER_NOT_ARRIVED", "DRIVER_DELAYED", "DRIVER_NOT_RESPONDING"):
            eta_msg = f" Estimated time remaining: about {eta} minutes." if eta is not None else " I don't currently have a verified arrival time for your driver."
            reply = (
                f"I found your booking {b['id']} ({b.get('title')}). Current status: {label}.{eta_msg} "
                f"Would you like me to register a complaint or connect you with support?"
            )
        elif st.support_category == "PAYMENT_DEDUCTED":
            reply = (
                f"I found booking {b['id']} ({b.get('title')}), status: {label}. "
                f"For payment verification, would you like me to connect you with support?"
            )
        else:
            reply = (
                f"I found your booking {b['id']} ({b.get('title')}). Current status: {label}. "
                f"Is there anything else you need help with?"
            )
        return {
            "action": "track",
            "reply": reply,
            "handoff": False,
            "category": st.support_category or "BOOKING_STATUS",
            "booking_found": True,
        }

    # No active booking linked to this session — set expected_answer_type = BOOKING_ID!
    st.support_resolution_status = "awaiting_booking_id"
    st.expected_answer_type = "BOOKING_ID"
    st.awaiting_booking_id = True
    st.pending_support_question = "booking ID"
    if st.resolution_attempts >= 2 and cat == "EXISTING_BOOKING_ENQUIRY":
        reply = "I understand. You don't need to book again. I just need your booking ID to check its status."
    elif st.support_category == "PAYMENT_DEDUCTED":
        reply = "I couldn't find an active booking linked to this session. Could you share your booking ID so I can review the payment issue? You can also say 'human support' anytime."
    elif st.support_category == "FOOD_ORDER_DELAYED":
        reply = "I couldn't find an active food order linked to this session. Could you share your order ID (e.g. FD-...)?"
    else:
        reply = "I couldn't find an active booking linked to this session. Could you share your booking ID?"
    st.last_assistant_question = reply
    return {
        "action": "ask_followup",
        "reply": reply,
        "handoff": False,
        "category": st.support_category or "BOOKING_NOT_FOUND",
        "booking_found": False,
    }


def proactive_escalation_offer(language: str = "en-IN") -> str:
    return _ESCALATION_OFFER.get(language, _ESCALATION_OFFER["en-IN"])
