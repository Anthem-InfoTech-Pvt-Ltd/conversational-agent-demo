"""Generalized context-aware speech understanding engine (no hardcoded typo lists)."""

from app.understanding.interpretation_schema import (
    EntityAssessment,
    InterpretationResult,
    RecognitionAlternative,
    UnderstandingContext,
)
from app.understanding.understanding_engine import interpret

__all__ = [
    "EntityAssessment",
    "InterpretationResult",
    "RecognitionAlternative",
    "UnderstandingContext",
    "interpret",
]
