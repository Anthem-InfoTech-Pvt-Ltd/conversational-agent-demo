"""V2.2 Conversation State Integrity, Entity Isolation & Fare Sanity Guard.

Provides deterministic, zero-cost protections between extraction and state commit:
- Explicit conversation stage model (Stage enum)
- Semantic location candidate validation (prevents "A Cash", "Two People", "5 PM" -> location)
- Protected booking entity conflict resolution (Extract -> Validate -> Resolve -> Commit)
- False vehicle acceptance detection (restating route != accepting offered vehicle)
- Decimal-based fare breakdown & configurable sanity bounds
- Development-only redacted debug trace builder
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any


class Stage(str, Enum):
    GREETING = "GREETING"
    INTENT_SELECTION = "INTENT_SELECTION"
    PICKUP_COLLECTION = "PICKUP_COLLECTION"
    DESTINATION_COLLECTION = "DESTINATION_COLLECTION"
    PASSENGER_COLLECTION = "PASSENGER_COLLECTION"
    LUGGAGE_COLLECTION = "LUGGAGE_COLLECTION"
    SCHEDULE_COLLECTION = "SCHEDULE_COLLECTION"
    BUDGET_COLLECTION = "BUDGET_COLLECTION"
    VEHICLE_SELECTION = "VEHICLE_SELECTION"
    VEHICLE_ACCEPTANCE = "VEHICLE_ACCEPTANCE"
    PAYMENT_SELECTION = "PAYMENT_SELECTION"
    FINAL_CONFIRMATION = "FINAL_CONFIRMATION"
    BOOKING_PROCESSING = "BOOKING_PROCESSING"
    BOOKING_COMPLETED = "BOOKING_COMPLETED"
    CANCELLED = "CANCELLED"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"


# Configurable fare & distance sanity limits (INR & km)
MAX_CAB_DISTANCE_KM = float(os.getenv("MAX_CAB_DISTANCE_KM", "3500"))
MAX_CAB_FARE_INR = Decimal(os.getenv("MAX_CAB_FARE_INR", "150000"))
MAX_EFFECTIVE_RATE_PER_KM = Decimal(os.getenv("MAX_EFFECTIVE_RATE_PER_KM", "250"))
MIN_EFFECTIVE_RATE_PER_KM = Decimal(os.getenv("MIN_EFFECTIVE_RATE_PER_KM", "2"))

# Supported payment methods in business config
SUPPORTED_PAYMENT_METHODS = frozenset({"cash", "upi"})

# Explicit correction cues that permit overwriting an already-accepted protected entity
_CORRECTION_INTENT_RE = re.compile(
    r"\b(?:actually|instead|change\s+(?:my\s+|the\s+)?(?:pickup|drop|destination|location|from|to|time|date|passengers?|people|bags?|luggage|vehicle|car|cab|payment|budget)|"
    r"update\s+(?:my\s+|the\s+)?(?:pickup|drop|destination|location|time|date|passengers?|bags?|vehicle|payment)|"
    r"switch\s+(?:my\s+|the\s+)?(?:pickup|drop|destination|vehicle|car|cab|payment)|"
    r"make\s+(?:it|pickup|drop|destination)|"
    r"wrong\s+(?:pickup|drop|destination|location|time|vehicle|payment)|"
    r"not\s+(?:from|to|at)\b|badal\s+do|change\s+kar|pickup\s+change|destination\s+change|"
    r"\bnot\s+[A-Z][a-z]{2,}|"
    r"nahi[,\s]+(?:mera\s+)?(?:pickup|drop|destination|time|vehicle))\b",
    re.I,
)

# Payment-only words & clauses that MUST NEVER become pickup/destination
_PAYMENT_ONLY_RE = re.compile(
    r"\b(?:cash|cod|upi|g\s*pay|google\s*pay|phone\s*pe|phonepe|paytm|bhim|qr|wallet|"
    r"card|debit|credit|net\s*banking|bank\s*account|my\s+account|account|online\s+pay(?:ment)?|"
    r"pay\s+(?:by|via|with|from|in|through)|paying\s+(?:by|via|with|from|in|through)|"
    r"payment\s+(?:by|via|with|from|in|through)|cash\s+se|upi\s+se|online)\b",
    re.I,
)

# Non-location semantic patterns for generic prepositions ("from X", "to Y", "in Z", "at W")
_NON_LOCATION_WHOLE_RE = re.compile(
    r"^(?:a\s+|an\s+|the\s+|my\s+|our\s+|this\s+|that\s+)?"
    r"(?:cash|upi|g\s*pay|google\s*pay|phone\s*pe|phonepe|paytm|bhim|wallet|account|bank|card|debit\s*card|credit\s*card|"
    r"online|offline|cod|payment|pay|money|rupees?|rs|inr|"
    r"phone|mobile|laptop|app|website|here|there|home\s+screen|screen|menu|page|desk|support|"
    r"tomorrow|today|tonight|yesterday|now|right\s+now|later|morning|evening|afternoon|night|"
    r"kal|aaj|parso|abhi|baad\s+mein|shaam|subah|raat|"
    r"skip|none|nothing|any|anything|whatever|yes|no|yeah|nope|nah|ok|okay|sure|fine|please|"
    r"cancel|confirm|proceed|book|order|change|update|switch|go|back|help|agent|human|"
    r"people|persons?|pax|passengers?|bags?|backs?|luggage|suitcases?|members?|adults?|kids?|riders?|log|bande|"
    r"budget|price|fare|cost|cheap|cheaper|expensive|"
    r"auto|mini|sedan|suv|hatchback|cab|taxi|ride|car|gaadi|"
    r"me|you|him|her|us|them|it|someone|anyone|my\s+side|your\s+side)$",
    re.I,
)

_NON_LOCATION_CONTAINS_RE = re.compile(
    r"\b(?:paying|pay\s+from|pay\s+by|pay\s+via|pay\s+with|pay\s+in|from\s+a?\s*cash|from\s+my\s+wallet|"
    r"from\s+my\s+account|from\s+upi|from\s+my\s+phone|to\s+pay|to\s+confirm|to\s+cancel|to\s+proceed|"
    r"back\s+to\s+payment|back\s+to\s+menu|want\s+to|need\s+to|going\s+to|like\s+to|trying\s+to|"
    r"how\s+to|able\s+to|have\s+to|i\s+am|i'?m|gonna|"
    r"people|persons?|passengers?|pax|bags?|luggage|suitcases?|"
    r"\d{1,2}\s*(?::\d{2})?\s*(?:am|pm|o'?clock|baje)|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen|char|chaar|paanch)\s+(?:am|pm|o'?clock|baje|people|persons?|bags?|luggage|passengers?)|"
    r"tomorrow|tonight|right\s+now|next\s+week|next\s+month|yesterday)\b",
    re.I,
)

_LEADING_PREPOSITIONS_RE = re.compile(r"^(?:a|an|the|my|our|from|to|too|at|in|near|by|via|with)\s+", re.I)
_TRAILING_FILLER_RE = re.compile(r"\s+(?:please|pls|bro|yaar|bhai|ji|only|too|also|now)$", re.I)

# Bare explicit vehicle acceptance tokens (for VEHICLE_ACCEPTANCE stage)
_EXPLICIT_VEHICLE_ACCEPT_RE = re.compile(
    r"^\W*(?:yes|yeah|yep|yup|sure|ok|okay|alright|fine|sounds\s+good|go\s+ahead|"
    r"book\s+it|book\s+this(?:\s+one|\s+cab|\s+car)?|proceed|confirm(?:ed)?|"
    r"accept|take\s+it|i'?ll\s+take\s+it|let'?s\s+go|do\s+it|please\s+do|"
    r"yes\s+please|yes\s+proceed|yes\s+book\s+it|okay\s+book\s+it|ok\s+proceed|"
    r"haan(?:\s+ji|\s+kar\s*do|\s+book\s+kar\s*do)?|han|haa|ha|ji(?:\s+haan)?|"
    r"theek\s+hai|thik\s+hai|kar\s+do|kardo|book\s+kar\s*do|चलो|हाँ|ठीक\s+है|कर\s+दो)\W*$",
    re.I,
)

_ROUTE_RESTATEMENT_RE = re.compile(
    r"\b(?:i\s+(?:just\s+)?(?:want|need|order|ordered|book|booked)\s+(?:a\s+)?(?:cab|ride|taxi)|"
    r"(?:cab|ride|taxi)\s+from\s+.+\s+to\s+.+|"
    r"travel(?:l)?ing\s+from\s+.+\s+to\s+.+|"
    r"going\s+from\s+.+\s+to\s+.+)\b",
    re.I,
)


def map_session_stage(intent: str | None, stage: str | None, ask_key: str | None) -> Stage:
    """Map legacy session fields onto the explicit V2.2 Stage enum."""
    if intent == "human_handoff":
        return Stage.HUMAN_HANDOFF
    if stage == "done":
        return Stage.BOOKING_COMPLETED
    if stage == "confirming":
        return Stage.FINAL_CONFIRMATION
    if stage == "quoting":
        return Stage.VEHICLE_ACCEPTANCE if intent == "cab_booking" else Stage.VEHICLE_SELECTION
    if stage == "offering":
        return Stage.VEHICLE_ACCEPTANCE
    if stage == "collecting":
        mapping = {
            "pickup": Stage.PICKUP_COLLECTION,
            "terminal": Stage.PICKUP_COLLECTION,
            "drop": Stage.DESTINATION_COLLECTION,
            "passengers": Stage.PASSENGER_COLLECTION,
            "luggage": Stage.LUGGAGE_COLLECTION,
            "time": Stage.SCHEDULE_COLLECTION,
            "budget_inr": Stage.BUDGET_COLLECTION,
            "payment": Stage.PAYMENT_SELECTION,
            "vehicle": Stage.VEHICLE_SELECTION,
        }
        if ask_key in mapping:
            return mapping[ask_key]
    if not intent or intent == "smalltalk":
        return Stage.INTENT_SELECTION
    return Stage.INTENT_SELECTION


def has_correction_intent(text: str) -> bool:
    """True only when the customer explicitly asks to change/correct a previous value."""
    return bool(_CORRECTION_INTENT_RE.search(text or ""))


def is_payment_only_utterance(text: str) -> bool:
    """True when the sentence expresses payment method without explicit route correction."""
    t = (text or "").strip()
    if not t:
        return False
    if has_correction_intent(t):
        return False
    return bool(_PAYMENT_ONLY_RE.search(t))


def is_valid_location_candidate(
    raw: str | None,
    *,
    ask_key: str | None = None,
    full_text: str | None = None,
    correction: bool = False,
) -> tuple[bool, str]:
    """Validate whether a raw extracted phrase is semantically plausible as a location.

    Returns (is_valid, reason). Never relies purely on a tiny static word blacklist.
    """
    if not raw or not isinstance(raw, str):
        return False, "empty"
    s = raw.strip(" .,!?।").strip()
    if not s or len(s) < 2:
        return False, "too_short"
    # Strip outer articles / fillers just for validation.
    core = s
    for _ in range(2):
        core = _LEADING_PREPOSITIONS_RE.sub("", core).strip()
        core = _TRAILING_FILLER_RE.sub("", core).strip()
    if not core or len(core) < 2:
        return False, "only_fillers"

    # Reject pure numbers or clock times.
    if re.fullmatch(r"[\d\s:.\-/]+", core):
        return False, "numeric_only"

    # Reject exact non-location single words / phrases.
    if _NON_LOCATION_WHOLE_RE.match(s) or _NON_LOCATION_WHOLE_RE.match(core):
        return False, f"non_location_token:{core.lower()}"

    # Reject clauses containing payment/time/action/people semantics.
    if _NON_LOCATION_CONTAINS_RE.search(s) or _NON_LOCATION_CONTAINS_RE.search(core):
        return False, "contains_non_location_semantics"

    # Reject standalone payment keywords inside candidate.
    if _PAYMENT_ONLY_RE.search(core) and not re.search(
        r"\b(?:road|street|nagar|sector|airport|station|chowk|colony|mall|park|city|town|circle|avenue|marg)\b",
        core,
        re.I,
    ):
        return False, "payment_term_in_location"

    # Reject overly long conversational clauses unless it looks like a real address.
    words = core.split()
    has_address_cue = bool(
        re.search(
            r"\b(?:airport|terminal|station|railway|metro|bus|sector|phase|block|road|street|lane|"
            r"nagar|colony|enclave|vihar|marg|chowk|circle|cross|main|extension|tower|park|mall|hospital|university|campus)\b",
            core,
            re.I,
        )
    )
    if len(words) > 5 and not has_address_cue:
        return False, "too_long_conversational_clause"

    # If the user is answering a payment, passenger, luggage, time, or budget question
    # AND did NOT express a correction intent, do not accept incidental location candidates
    # unless the full utterance explicitly contains a route ("X to Y" with non-filler ends).
    if ask_key in ("payment", "passengers", "luggage", "budget_inr", "time") and not correction:
        if full_text and is_payment_only_utterance(full_text):
            return False, "payment_context_blocks_location"
        if ask_key in ("passengers", "luggage", "payment", "budget_inr"):
            return False, f"stage_protects_location:{ask_key}"

    return True, "ok"


def is_false_vehicle_acceptance(
    text: str,
    *,
    stage: str | None,
    has_named_vehicle: bool = False,
) -> bool:
    """Detect when a user restates route/booking intent instead of accepting the offered cab."""
    if stage not in ("quoting", "offering"):
        return False
    t = (text or "").strip()
    if not t:
        return False
    if has_named_vehicle:
        return False
    if _EXPLICIT_VEHICLE_ACCEPT_RE.match(t):
        return False
    if _ROUTE_RESTATEMENT_RE.search(t):
        return True
    return False


def vehicle_acceptance_clarification(pickup: str | None, drop: str | None, vehicle_label: str | None = None) -> str:
    p = pickup or "your pickup"
    d = drop or "your destination"
    if vehicle_label:
        return f"You're travelling from {p} to {d}. Would you like to proceed with the {vehicle_label}?"
    return f"You're travelling from {p} to {d}. Would you like to proceed with the offered vehicle?"


def _q2(val: Decimal | float | int) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_fare_breakdown(
    *,
    distance_km: float | Decimal,
    base_fare: float | Decimal,
    rate_per_km: float | Decimal,
    duration_seconds: float | int = 0,
    time_charge: float | Decimal = 0,
    additional_charges: float | Decimal = 0,
    tax_amount: float | Decimal = 0,
    final_fare: float | Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    """Build an authoritative fixed-point (Decimal) fare breakdown dict."""
    dist_km = _q2(max(Decimal("0"), Decimal(str(distance_km))))
    dist_m = int((dist_km * Decimal("1000")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    base = _q2(base_fare)
    rate = _q2(rate_per_km)
    dist_charge = _q2(dist_km * rate)
    t_charge = _q2(time_charge)
    add_charge = _q2(additional_charges)
    tax = _q2(tax_amount)
    computed_total = _q2(base + dist_charge + t_charge + add_charge + tax)
    final = _q2(final_fare) if final_fare is not None else computed_total
    return {
        "distance_meters": dist_m,
        "distance_km": float(dist_km),
        "duration_seconds": int(max(0, round(float(duration_seconds or 0)))),
        "base_fare": float(base),
        "rate_per_km": float(rate),
        "distance_charge": float(dist_charge),
        "time_charge": float(t_charge),
        "additional_charges": float(add_charge),
        "tax": float(tax),
        "final_fare": float(final),
        "currency": currency,
    }


def validate_fare_sanity(
    *,
    distance_km: float | Decimal,
    fare_inr: float | Decimal,
    rate_per_km: float | Decimal | None = None,
    min_fare: float | Decimal = 0,
    max_distance_km: float | None = None,
    max_fare_inr: Decimal | None = None,
) -> tuple[bool, str | None]:
    """Validate fare & distance against configurable sanity bounds.

    Catches geocoding mistakes (e.g. 'Two People' -> Sierra Leone 9,657.8 km -> ₹304,347)
    and unit-conversion bugs (metres as km, paise as rupees, duplicate multiplication).
    """
    dist = Decimal(str(distance_km))
    fare = Decimal(str(fare_inr))
    cap_dist = Decimal(str(max_distance_km if max_distance_km is not None else MAX_CAB_DISTANCE_KM))
    cap_fare = max_fare_inr if max_fare_inr is not None else MAX_CAB_FARE_INR

    if dist <= 0:
        return False, "distance_non_positive"
    if dist > cap_dist:
        return False, f"distance_exceeds_service_max:{dist:.1f}km>{cap_dist:.1f}km"
    if fare < 0:
        return False, "fare_negative"
    if fare > cap_fare:
        return False, f"fare_exceeds_sanity_max:{fare:.2f}>{cap_fare:.2f}"
    if min_fare and fare < Decimal(str(min_fare)):
        return False, f"fare_below_min:{fare:.2f}<{Decimal(str(min_fare)):.2f}"
    # Check effective rate per km only on trips >= 10 km so base fare doesn't distort short rides.
    if dist >= Decimal("10"):
        eff_rate = fare / dist
        if eff_rate > MAX_EFFECTIVE_RATE_PER_KM:
            return False, f"effective_rate_too_high:{eff_rate:.2f}/km"
        if eff_rate < MIN_EFFECTIVE_RATE_PER_KM:
            return False, f"effective_rate_too_low:{eff_rate:.2f}/km"
    if rate_per_km is not None and dist >= Decimal("10"):
        rpk = Decimal(str(rate_per_km))
        if rpk > 0 and (fare / dist) > (rpk * Decimal("5")):
            return False, f"fare_multiplier_anomaly:{(fare / dist):.2f}vs{rpk:.2f}"
    return True, None


@dataclass
class ProtectedField:
    value: Any = None
    previous_value: Any = None
    source_turn_id: str | None = None
    extraction_method: str | None = None
    validation_status: str = "empty"
    correction_intent: bool = False
    confirmed: bool = False


@dataclass
class TurnTrace:
    """Development-only redacted trace for diagnosing extraction & state transitions."""
    raw_transcript: str = ""
    normalized_transcript: str = ""
    previous_question: str | None = None
    current_stage: str = ""
    detected_intent: str = ""
    expected_entities: list[str] = field(default_factory=list)
    extracted_candidates: dict[str, Any] = field(default_factory=dict)
    accepted_entities: dict[str, Any] = field(default_factory=dict)
    rejected_entities: dict[str, Any] = field(default_factory=dict)
    rejection_reasons: dict[str, str] = field(default_factory=dict)
    previous_state: dict[str, Any] = field(default_factory=dict)
    updated_state: dict[str, Any] = field(default_factory=dict)
    changed_fields: list[str] = field(default_factory=list)
    transition_reason: str = ""
    groq_fallback_used: bool = False
    geocoding_calls: int = 0
    routing_calls: int = 0
    availability_calls: int = 0
    fare_breakdown: dict[str, Any] | None = None
    response_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def redact_pii(text: str) -> str:
    """Redact phone numbers and emails from dev traces."""
    if not text:
        return ""
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[EMAIL]", text)
    s = re.sub(r"\b(?:\+?\d[\d\s\-]{8,13}\d)\b", "[PHONE]", s)
    return s


def debug_trace_enabled() -> bool:
    return os.getenv("DEBUG_TRACE", "0").strip().lower() in ("1", "true", "yes", "on")
