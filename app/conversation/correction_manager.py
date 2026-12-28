"""Natural correction detection, history tracking, and dependent-field invalidation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.conversation.conversation_state import CorrectionRecord, HumanConversationState

_CORRECTION_RE = re.compile(
    r"\b(?:actually|sorry,?\s*i\s+meant|no,?\s*change\s+that|change\s+(?:it|that|my|the)|"
    r"instead|make\s+it|leave\s+it|nahi\s+nahi|galti\s+se|uski\s+jagah|pehle\s+wala|"
    r"wahi\s+rehne\s+do|cancel\s+that\s+change|no,?\s*evening|no,?\s*morning)\b",
    re.I,
)

# Which downstream values must be invalidated when a booking field changes
DEPENDENT_INVALIDATIONS: dict[str, tuple[str, ...]] = {
    "pickup": ("distance_km", "fare_inr", "quote", "confirmation"),
    "drop": ("distance_km", "fare_inr", "quote", "confirmation"),
    "time": ("availability", "quote", "confirmation"),
    "passengers": ("vehicle_capacity", "quote", "confirmation"),
    "luggage": ("vehicle_capacity", "quote", "confirmation"),
    "vehicle": ("fare_inr", "quote", "confirmation"),
    "payment": ("confirmation",),
    "budget_inr": ("recommendation",),
}


@dataclass(frozen=True)
class CorrectionResult:
    is_correction: bool
    changed_fields: tuple[str, ...]
    invalidated: tuple[str, ...]
    invalidate_confirmation: bool


def detect_correction_phrase(text: str) -> bool:
    return bool(_CORRECTION_RE.search(text or ""))


def record_corrections(
    state: HumanConversationState,
    old_values: dict[str, Any],
    new_values: dict[str, Any],
    *,
    explicit_phrase: bool = False,
) -> CorrectionResult:
    changed: list[str] = []
    invalidated: set[str] = set()

    for field, new_val in new_values.items():
        if new_val is None or field not in DEPENDENT_INVALIDATIONS:
            continue
        old_val = old_values.get(field)
        if old_val is not None and str(old_val).strip().lower() != str(new_val).strip().lower():
            changed.append(field)
            state.correction_history.append(CorrectionRecord(field=field, old_value=old_val, new_value=new_val))
            invalidated.update(DEPENDENT_INVALIDATIONS[field])

    is_corr = bool(changed or explicit_phrase)
    return CorrectionResult(
        is_correction=is_corr,
        changed_fields=tuple(changed),
        invalidated=tuple(sorted(invalidated)),
        invalidate_confirmation="confirmation" in invalidated,
    )
