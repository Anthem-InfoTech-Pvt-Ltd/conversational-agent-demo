"""Typed schemas for the generalized context-aware understanding engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

EntityStatus = Literal["RELIABLE", "UNCERTAIN", "AMBIGUOUS", "CONFLICTING", "INVALID"]


@dataclass(frozen=True)
class RecognitionAlternative:
    transcript: str
    confidence: float | None = None


@dataclass
class UnderstandingContext:
    active_intent: str | None = None
    previous_question: str | None = None
    expected_entities: tuple[str, ...] = ()
    known_entities: dict[str, Any] = field(default_factory=dict)
    stage: str | None = None
    input_mode: Literal["voice", "text"] = "text"
    language: str = "en-IN"
    raw_transcript: str = ""
    stt_confidence: float | None = None
    alternatives: tuple[RecognitionAlternative, ...] = ()
    is_final: bool = True


@dataclass
class EntityAssessment:
    name: str
    value: Any
    status: EntityStatus
    source: str  # "semantic_arithmetic" | "exact_number" | "phonetic_candidate" | "alternative_match" | "ambiguous_range"
    evidence: str = ""
    note: str = ""


@dataclass
class InterpretationResult:
    raw_transcript: str
    normalized_transcript: str
    chosen_transcript: str
    intent: str | None
    entities: dict[str, EntityAssessment] = field(default_factory=dict)
    possible_stt_error: bool = False
    requires_clarification: bool = False
    clarification_question: str | None = None
    should_call_groq: bool = False
    latency_ms: float = 0.0

    def accepted_values(self) -> dict[str, Any]:
        return {k: v.value for k, v in self.entities.items() if v.status == "RELIABLE"}

    def candidate_values(self) -> dict[str, Any]:
        return {k: v.value for k, v in self.entities.items() if v.status in ("RELIABLE", "UNCERTAIN", "AMBIGUOUS")}
