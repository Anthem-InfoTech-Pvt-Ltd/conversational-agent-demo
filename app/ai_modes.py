"""V3.1 Configurable AI Inference Modes & Shadow Comparison Telemetry.

Supports:
- AI_MODE=local_only | hybrid | shadow_compare (default: hybrid)
- AI_SHADOW_COMPARE=false (dev/eval only — never force in production)
- AI_DEBUG_TRACE=false
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class AIMode(str, Enum):
    LOCAL_ONLY = "local_only"
    HYBRID = "hybrid"
    SHADOW_COMPARE = "shadow_compare"


def current_mode() -> AIMode:
    raw = os.getenv("AI_MODE", "hybrid").strip().lower()
    if raw == "local_only":
        return AIMode.LOCAL_ONLY
    if raw == "shadow_compare":
        return AIMode.SHADOW_COMPARE
    return AIMode.HYBRID


def shadow_compare_enabled() -> bool:
    return (
        current_mode() == AIMode.SHADOW_COMPARE
        or os.getenv("AI_SHADOW_COMPARE", "false").strip().lower() in ("1", "true", "yes", "on")
    )


def debug_trace_enabled() -> bool:
    return os.getenv("AI_DEBUG_TRACE", "false").strip().lower() in ("1", "true", "yes", "on")


@dataclass
class ComparisonRecord:
    local_intent: str | None
    groq_intent: str | None
    disagreement: bool
    differing_fields: list[str]
    groq_latency_ms: int | None = None
    estimated_cost_inr: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compare_interpretations(
    local_data: dict[str, Any],
    groq_data: dict[str, Any],
    *,
    groq_latency_ms: int | None = None,
    estimated_cost_inr: float = 0.0,
) -> ComparisonRecord:
    """Compare local vs Groq structured interpretations without mutating booking state."""
    fields_to_check = (
        "intent", "pickup", "drop", "passengers", "luggage",
        "time", "budget_inr", "vehicle", "payment",
    )
    diffs: list[str] = []
    for f in fields_to_check:
        lv = local_data.get(f)
        gv = groq_data.get(f)
        if str(lv or "").strip().lower() != str(gv or "").strip().lower():
            diffs.append(f)
    return ComparisonRecord(
        local_intent=local_data.get("intent"),
        groq_intent=groq_data.get("intent"),
        disagreement=bool(diffs),
        differing_fields=diffs,
        groq_latency_ms=groq_latency_ms,
        estimated_cost_inr=round(float(estimated_cost_inr or 0.0), 6),
    )
