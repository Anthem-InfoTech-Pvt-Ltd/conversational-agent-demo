"""V2.5 Global Conversation Understanding, Correction Intelligence & Booking Memory Recall.

Runs BEFORE stage-specific booking logic so that:
- Customers can ask about ANY booking detail at ANY stage without mutating state
  (e.g. "Tell me the number of people you are booking right now" NEVER sets time='now').
- Customers can correct ANY previously accepted entity at ANY stage with proper
  negation scope (e.g. "I say for not 14" rejects 14 and proposes 4, never 14).
- Disputed values are never silently used for pricing, capacity, or confirmation.
- Multilingual bare numbers ("do", "chaar", "दो", "चार") work contextually in
  passenger/luggage prompts without breaking "Do you have an SUV?" or "Sector 14".
- Vehicle capacity violations (e.g. 14 passengers) never recommend a single small car.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from app.local_engine.config import NUMBER_WORDS


class DialogueAct(str, Enum):
    ANSWER_PENDING_QUESTION = "ANSWER_PENDING_QUESTION"
    PROVIDE_NEW_INFORMATION = "PROVIDE_NEW_INFORMATION"
    CORRECT_PREVIOUS_INFORMATION = "CORRECT_PREVIOUS_INFORMATION"
    ASK_BOOKING_DETAILS = "ASK_BOOKING_DETAILS"
    ASK_PASSENGER_COUNT = "ASK_PASSENGER_COUNT"
    ASK_LUGGAGE_COUNT = "ASK_LUGGAGE_COUNT"
    ASK_PICKUP_LOCATION = "ASK_PICKUP_LOCATION"
    ASK_DESTINATION = "ASK_DESTINATION"
    ASK_SELECTED_VEHICLE = "ASK_SELECTED_VEHICLE"
    ASK_CURRENT_FARE = "ASK_CURRENT_FARE"
    ASK_BOOKING_STATUS = "ASK_BOOKING_STATUS"
    ASK_TRAVEL_TIME = "ASK_TRAVEL_TIME"
    ASK_FOR_SUMMARY = "ASK_FOR_SUMMARY"
    ASK_GENERAL_INFORMATION = "ASK_GENERAL_INFORMATION"
    CHANGE_REQUIREMENTS = "CHANGE_REQUIREMENTS"
    REQUEST_REPETITION = "REQUEST_REPETITION"
    CONFIRM_INFORMATION = "CONFIRM_INFORMATION"
    REJECT_INFORMATION = "REJECT_INFORMATION"
    REQUEST_CLARIFICATION = "REQUEST_CLARIFICATION"
    EXPRESS_FRUSTRATION = "EXPRESS_FRUSTRATION"
    PAUSE_CONVERSATION = "PAUSE_CONVERSATION"
    CANCEL_BOOKING = "CANCEL_BOOKING"
    REQUEST_HUMAN_AGENT = "REQUEST_HUMAN_AGENT"
    UNCERTAIN_INPUT = "UNCERTAIN_INPUT"


# Extra Hindi / Hinglish number words for correction & negation scope
_EXTRA_NUM_WORDS: dict[str, int] = {
    "chaudah": 14, "choda": 14, "chaudaha": 14, "चौदह": 14,
    "pandrah": 15, "pandra": 15, "पंद्रह": 15,
    "pachaas": 50, "pachas": 50, "पचास": 50,
    "bees": 20, "bis": 20, "बीस": 20,
    "fourteen": 14, "thirteen": 13, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "thirty": 30, "forty": 40, "fifty": 50,
}
_NON_CORRECTION_NUM_WORDS = frozenset({"no", "none", "nil", "a", "an", "just me", "alone", "solo"})
_ALL_NUM_WORDS: dict[str, int] = {
    k: v for k, v in {**NUMBER_WORDS, **_EXTRA_NUM_WORDS}.items()
    if k not in _NON_CORRECTION_NUM_WORDS
}
# Homophones ONLY allowed inside explicit numeric correction context (never globally!)
_CORRECTION_HOMOPHONES: dict[str, int] = {"for": 4, "to": 2, "too": 2, "won": 1, "tree": 3}

_QUESTION_CUES_RE = re.compile(
    r"\b(?:how\s+many|how\s+much|what(?:'s|\s+is|\s+are|\s+did|\s+time|\s+information)?|"
    r"which\s+(?:car|cab|vehicle)|where\s+(?:am\s+i|is\s+my)|"
    r"tell\s+me|repeat\s+(?:everything|that|my)|show\s+me|"
    r"have\s+you\s+booked|is\s+my\s+booking|are\s+you\s+booking|what\s+are\s+you\s+doing|"
    r"kitn[aei]|kahan|kaun\s+si|kya\s+(?:time|hua|car|cab|booking)|"
    r"maine\s+kitn[aei]|batao|bata\s+do|bataye\s+the)\b",
    re.I,
)

# Specific informational recall patterns
_ASK_PAX_RE = re.compile(
    r"\b(?:how\s+many\s+(?:people|passengers?|persons?|pax)|"
    r"number\s+of\s+(?:people|passengers?|persons?)|"
    r"kitne\s+(?:log|people|passengers?|bande|aadmi)|"
    r"maine\s+kitne\s+(?:log|people|passengers?))\b|^\W*(?:passengers?|people)\W*$",
    re.I,
)
_ASK_LUGGAGE_RE = re.compile(
    r"\b(?:how\s+many\s+(?:bags?|luggage|suitcases?)|"
    r"number\s+of\s+bags?|kitne\s+(?:bags?|luggage|samaan)|"
    r"maine\s+kitne\s+bags?)\b|^\W*(?:bags?|luggage)\W*$",
    re.I,
)
_ASK_PICKUP_RE = re.compile(
    r"\b(?:what(?:'s|\s+is)\s+(?:my\s+)?pickup|where\s+is\s+(?:my\s+)?pickup|pickup\s+(?:kahan|kya)\s+hai)\b|^\W*(?:pickup|pickup\s+location)\W*$",
    re.I,
)
_ASK_DROP_RE = re.compile(
    r"\b(?:where\s+am\s+i\s+going|what(?:'s|\s+is)\s+(?:my\s+)?(?:drop|destination)|kahan\s+ja\s+raha)\b|^\W*(?:destination|drop|drop\s+location)\W*$",
    re.I,
)
_ASK_VEHICLE_RE = re.compile(
    r"\b(?:which\s+(?:car|cab|vehicle)|what\s+(?:car|cab|vehicle)|kaun\s+si\s+(?:car|cab|gaadi))\b|^\W*(?:vehicle|which\s+car|car)\W*$",
    re.I,
)
_ASK_FARE_RE = re.compile(
    r"\b(?:how\s+much\s+(?:am\s+i\s+paying|would\s+it\s+cost|is\s+the\s+fare|will\s+it\s+cost)|what(?:'s|\s+is)\s+the\s+fare|kitna\s+(?:fare|paise|lag(?:ega|ege)))\b|^\W*(?:fare|price|cost)\W*$",
    re.I,
)
_ASK_TIME_RE = re.compile(
    r"\b(?:what\s+time\s+is\s+my|when\s+is\s+my\s+(?:booking|cab|ride)|cab\s+kab\s+hai|booking\s+time\s+kya)\b|^\W*(?:time|pickup\s+time|schedule)\W*$",
    re.I,
)
_ASK_STATUS_RE = re.compile(r"\b(?:have\s+you\s+booked|is\s+(?:my\s+)?(?:booking|cab|ride)\s+confirmed|book\s+ho\s+gaya|confirm\s+hua)\b", re.I)
_ASK_SUMMARY_RE = re.compile(
    r"\b(?:repeat\s+everything|tell\s+me\s+(?:my\s+)?booking\s+details|"
    r"what\s+did\s+i\s+tell\s+you|what\s+information\s+do\s+you\s+have|"
    r"booking\s+summary|mera\s+booking\s+details|sab\s+batao)\b|^\W*(?:summary|details|booking\s+details)\W*$",
    re.I,
)

# Negation / correction cues (EN + Hindi + Hinglish)
_CORRECTION_CUE_RE = re.compile(
    r"\b(?:i\s+(?:said|say|meant|told\s+you)|you\s+(?:heard|got)\s+(?:me|it|the\s+number)\s+wrong|"
    r"not\s+(?:\d+|[a-z]+)|nahi|instead|actually|change\s+that|that(?:'s|\s+is)\s+incorrect|"
    r"maine\s+.+\s+bola\s+tha|sirf\s+.+\s+(?:log|people|bags?|hai)|only\s+\d+)\b",
    re.I,
)


def is_informational_question(text: str) -> bool:
    """True when the sentence asks about booking info/status rather than scheduling 'now'."""
    t = (text or "").strip()
    if not t:
        return False
    if _ASK_PAX_RE.search(t) or _ASK_LUGGAGE_RE.search(t) or _ASK_PICKUP_RE.search(t) or _ASK_DROP_RE.search(t):
        return True
    if _ASK_VEHICLE_RE.search(t) or _ASK_FARE_RE.search(t) or _ASK_TIME_RE.search(t) or _ASK_STATUS_RE.search(t) or _ASK_SUMMARY_RE.search(t):
        return True
    if re.search(r"\b(?:are\s+you\s+booking\s+it\s+now|what\s+are\s+you\s+doing\s+right\s+now|how\s+much\s+would\s+it\s+cost\s+right\s+now)\b", t, re.I):
        return True
    return False


def parse_single_number_token(tok: str, *, allow_homophones: bool = False) -> int | None:
    s = (tok or "").strip().lower().strip(".,!?।")
    if not s:
        return None
    if s.isdigit():
        return int(s)
    if s in _ALL_NUM_WORDS:
        return _ALL_NUM_WORDS[s]
    if allow_homophones and s in _CORRECTION_HOMOPHONES:
        return _CORRECTION_HOMOPHONES[s]
    return None


@dataclass
class CorrectionResult:
    detected: bool = False
    target_entity: str | None = None
    rejected_value: int | None = None
    candidate_value: int | None = None
    possible_stt_error: bool = False
    requires_confirmation: bool = True
    clarification_question: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GlobalAnalysis:
    dialogue_acts: list[str] = field(default_factory=list)
    is_question: bool = False
    question_reply: str | None = None
    correction: CorrectionResult = field(default_factory=CorrectionResult)
    negated_values: list[int] = field(default_factory=list)
    referenced_entities: list[str] = field(default_factory=list)

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "dialogue_acts": self.dialogue_acts,
            "is_question": self.is_question,
            "correction": self.correction.to_dict(),
            "negated_values": self.negated_values,
            "referenced_entities": self.referenced_entities,
        }


def detect_correction(
    text: str,
    *,
    slots: dict[str, Any],
    prefs: dict[str, Any],
) -> tuple[CorrectionResult, list[int]]:
    """Detect numeric/entity corrections with proper negation scope.

    Never treats a negated value ("not 14", "chaudah nahi") as the new candidate.
    """
    raw = (text or "").strip()
    if not raw or not _CORRECTION_CUE_RE.search(raw):
        return CorrectionResult(), []

    low = raw.lower()
    negated: list[int] = []
    # 1. English "not <num>"
    for m in re.finditer(r"\bnot\s+([\w\u0900-\u097f]+)", low):
        v = parse_single_number_token(m.group(1), allow_homophones=False)
        if v is not None:
            negated.append(v)
    # 2. Hindi/Hinglish "<num> [noun] nahi" (e.g. "chaudah nahi", "ek bag nahi do bag")
    for m in re.finditer(r"([\w\u0900-\u097f]+)(?:\s+(?:bags?|people|persons?|passengers?|log|bande|luggage))?\s+nahi\b", low):
        v = parse_single_number_token(m.group(1), allow_homophones=False)
        if v is not None:
            negated.append(v)

    # Identify candidate positive replacement numbers (excluding negated ones!).
    # Allow STT homophones like "for" -> 4 when explicitly inside a correction clause ("I say for not 14").
    has_stt_cue = bool(re.search(r"\b(?:i\s+(?:say|said|meant)|you\s+heard|not\s+\d)\b", low))
    candidates: list[tuple[int, bool]] = []
    tokens = re.findall(r"[\w\u0900-\u097f]+", low)
    neg_indices: set[int] = set()
    for i, tok in enumerate(tokens):
        if tok == "not" and i + 1 < len(tokens):
            neg_indices.add(i + 1)
        if tok == "nahi" and i - 1 >= 0:
            neg_indices.add(i - 1)
            if tokens[i - 1] in ("bag", "bags", "people", "person", "persons", "passenger", "passengers", "log", "bande", "luggage") and i - 2 >= 0:
                neg_indices.add(i - 2)
    for i, tok in enumerate(tokens):
        if i in neg_indices:
            continue
        exact_v = parse_single_number_token(tok, allow_homophones=False)
        if exact_v is not None and exact_v not in negated:
            candidates.append((exact_v, False))
        elif has_stt_cue and tok in _CORRECTION_HOMOPHONES:
            # Skip preposition "for" when immediately followed by people/bags/tomorrow/now/me/you.
            next_tok = tokens[i + 1] if i + 1 < len(tokens) else ""
            if tok == "for" and next_tok in ("me", "you", "now", "later", "tomorrow", "today", "a", "the", "my", "our"):
                continue
            hom_v = _CORRECTION_HOMOPHONES[tok]
            if hom_v not in negated:
                candidates.append((hom_v, True))

    if not candidates and not negated:
        return CorrectionResult(), []

    # Determine target entity: luggage if bag/luggage mentioned, else passengers.
    if re.search(r"\b(?:bags?|luggage|suitcases?|backpacks?)\b", low):
        target = "luggage"
        existing = prefs.get("luggage")
        label = "bags"
    else:
        target = "passengers"
        existing = prefs.get("passengers")
        label = "passengers"

    rejected = negated[0] if negated else (int(existing) if isinstance(existing, int) else None)
    cand_val, used_homophone = candidates[0] if candidates else (None, False)

    # Only emit a correction result when there is either a rejected value or a clear replacement candidate.
    if rejected is None and cand_val is None:
        return CorrectionResult(), negated
    if cand_val is not None and rejected is not None and cand_val == rejected:
        return CorrectionResult(), negated

    if cand_val is not None and rejected is not None:
        q = f"Did you mean {cand_val} {label} instead of {rejected}?"
    elif cand_val is not None:
        q = f"Did you mean {cand_val} {label}?"
    else:
        q = f"Got it, not {rejected} {label}. How many {label} should I set?"

    return CorrectionResult(
        detected=True,
        target_entity=target,
        rejected_value=rejected,
        candidate_value=cand_val,
        possible_stt_error=used_homophone or bool(re.search(r"\bheard\s+me\s+wrong\b", low)),
        requires_confirmation=True,
        clarification_question=q,
    ), negated


def _format_memory_answer(
    acts: list[str],
    *,
    slots: dict[str, Any],
    prefs: dict[str, Any],
    stage: str | None,
    quote: dict[str, Any] | None,
    disputed: dict[str, Any] | None,
    ask_text: str | None,
) -> str:
    parts: list[str] = []
    disputed = disputed or {}
    pickup = slots.get("pickup")
    drop = slots.get("drop")
    pax = prefs.get("passengers")
    lug = prefs.get("luggage")
    time_val = slots.get("time")
    vehicle = slots.get("vehicle") or (quote or {}).get("vehicle")
    fare = (quote or {}).get("total_inr") or (quote or {}).get("fare_inr")

    if DialogueAct.ASK_PASSENGER_COUNT.value in acts:
        if "passengers" in disputed:
            d = disputed["passengers"]
            parts.append(f"I originally heard {d.get('rejected_value')} passengers, but you corrected me. Did you mean {d.get('candidate_value')}?")
        elif pax is not None:
            parts.append(f"I currently have {pax} passenger{'s' if pax != 1 else ''} saved.")
        else:
            parts.append("I haven't received the passenger count yet.")
    elif DialogueAct.ASK_LUGGAGE_COUNT.value in acts:
        if lug is not None:
            parts.append(f"I have {lug} bag{'s' if lug != 1 else ''} saved.")
        else:
            parts.append("I haven't received the luggage count yet.")
    elif DialogueAct.ASK_PICKUP_LOCATION.value in acts:
        parts.append(f"Your pickup is {pickup}." if pickup else "I haven't received your pickup location yet.")
    elif DialogueAct.ASK_DESTINATION.value in acts:
        parts.append(f"Your destination is {drop}." if drop else "I haven't received your destination yet.")
    elif DialogueAct.ASK_SELECTED_VEHICLE.value in acts:
        parts.append(f"The current vehicle is {vehicle}." if vehicle else "No vehicle has been selected yet.")
    elif DialogueAct.ASK_CURRENT_FARE.value in acts:
        parts.append(f"The current estimated fare is ₹{fare}." if fare else "I haven't calculated the final fare yet.")
    elif DialogueAct.ASK_TRAVEL_TIME.value in acts:
        parts.append(f"Your travel time is set to {time_val}." if time_val else "I haven't received your travel time yet.")
    elif DialogueAct.ASK_BOOKING_STATUS.value in acts:
        if stage == "done":
            parts.append("Your booking is confirmed.")
        else:
            parts.append("Your cab is still a draft — it hasn't been booked yet.")
    else:
        # Summary / general booking details
        bits = []
        if pax is not None:
            bits.append(f"{pax} passenger{'s' if pax != 1 else ''}")
        if lug is not None:
            bits.append(f"{lug} bag{'s' if lug != 1 else ''}")
        if pickup and drop:
            bits.append(f"from {pickup} to {drop}")
        elif pickup:
            bits.append(f"pickup {pickup}")
        if time_val:
            bits.append(f"for {time_val}")
        if fare:
            bits.append(f"estimated fare ₹{fare}")
        if bits:
            status = "confirmed" if stage == "done" else "draft (not booked yet)"
            parts.append(f"Current {status}: {', '.join(bits)}.")
        else:
            parts.append("I don't have any booking details saved yet.")

    if ask_text and stage == "collecting":
        parts.append(ask_text)
    return " ".join(parts)


def analyze_turn(
    text: str,
    *,
    intent: str | None,
    stage: str | None,
    ask_key: str | None,
    ask_text: str | None,
    slots: dict[str, Any],
    prefs: dict[str, Any],
    quote: dict[str, Any] | None = None,
    disputed: dict[str, Any] | None = None,
) -> GlobalAnalysis:
    """Classify dialogue acts, detect corrections/negation, and answer memory recall questions."""
    raw = (text or "").strip()
    analysis = GlobalAnalysis()
    if not raw:
        analysis.dialogue_acts.append(DialogueAct.UNCERTAIN_INPUT.value)
        return analysis

    # 1. Check informational / memory recall questions FIRST (before stage-specific logic).
    q_acts: list[str] = []
    if _ASK_SUMMARY_RE.search(raw):
        q_acts.append(DialogueAct.ASK_FOR_SUMMARY.value)
    if _ASK_PAX_RE.search(raw):
        q_acts.append(DialogueAct.ASK_PASSENGER_COUNT.value)
        analysis.referenced_entities.append("passengers")
    if _ASK_LUGGAGE_RE.search(raw):
        q_acts.append(DialogueAct.ASK_LUGGAGE_COUNT.value)
        analysis.referenced_entities.append("luggage")
    if _ASK_PICKUP_RE.search(raw):
        q_acts.append(DialogueAct.ASK_PICKUP_LOCATION.value)
        analysis.referenced_entities.append("pickup")
    if _ASK_DROP_RE.search(raw):
        q_acts.append(DialogueAct.ASK_DESTINATION.value)
        analysis.referenced_entities.append("drop")
    if _ASK_VEHICLE_RE.search(raw):
        q_acts.append(DialogueAct.ASK_SELECTED_VEHICLE.value)
        analysis.referenced_entities.append("vehicle")
    if _ASK_FARE_RE.search(raw):
        q_acts.append(DialogueAct.ASK_CURRENT_FARE.value)
        analysis.referenced_entities.append("fare")
    if _ASK_TIME_RE.search(raw):
        q_acts.append(DialogueAct.ASK_TRAVEL_TIME.value)
        analysis.referenced_entities.append("time")
    if _ASK_STATUS_RE.search(raw):
        q_acts.append(DialogueAct.ASK_BOOKING_STATUS.value)

    if q_acts and intent in ("cab_booking", "food_ordering", None):
        analysis.is_question = True
        analysis.dialogue_acts.extend(q_acts)
        analysis.question_reply = _format_memory_answer(
            q_acts,
            slots=slots,
            prefs=prefs,
            stage=stage,
            quote=quote,
            disputed=disputed,
            ask_text=ask_text,
        )
        return analysis

    # 2. Check numeric/entity corrections with negation scope at ANY stage.
    corr, negated = detect_correction(raw, slots=slots, prefs=prefs)
    analysis.negated_values = negated
    if corr.detected:
        analysis.correction = corr
        analysis.dialogue_acts.append(DialogueAct.CORRECT_PREVIOUS_INFORMATION.value)
        if corr.target_entity:
            analysis.referenced_entities.append(corr.target_entity)
        return analysis

    # 3. Default dialogue act tag
    if ask_key:
        analysis.dialogue_acts.append(DialogueAct.ANSWER_PENDING_QUESTION.value)
    else:
        analysis.dialogue_acts.append(DialogueAct.PROVIDE_NEW_INFORMATION.value)
    return analysis


def validate_vehicle_capacity(
    passengers: int | None,
    luggage: int | None,
    options: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate configured vehicle capacities and flag when multiple vehicles are needed."""
    pax = int(passengers or 1)
    lug = int(luggage or 0)
    fitting = [o for o in options if int(o.get("seats", 0)) >= pax and int(o.get("bags", 0)) >= lug]
    max_seats = max((int(o.get("seats", 0)) for o in options), default=0)
    if fitting:
        return {
            "capacity_ok": True,
            "single_vehicle_available": True,
            "fitting_vehicles": [o.get("id") for o in fitting],
            "needs_multiple_vehicles": False,
            "max_single_seats": max_seats,
        }
    return {
        "capacity_ok": False,
        "single_vehicle_available": False,
        "fitting_vehicles": [],
        "needs_multiple_vehicles": True,
        "max_single_seats": max_seats,
        "message": (
            f"For {pax} passengers, no single vehicle has enough seats (max {max_seats}). "
            f"We'll need multiple vehicles — would you like me to check available combinations?"
        ),
    }
