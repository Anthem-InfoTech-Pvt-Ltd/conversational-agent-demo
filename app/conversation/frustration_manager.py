"""Lightweight local sentiment & frustration manager.

Detects impatience, repeated unanswered questions, explicit complaints, and
human requests — while NEVER treating friendly "bhai" or "yaar" alone as frustration.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.conversation.conversation_config import DEFAULT_P1_CONFIG, ConversationPhase1Config
from app.conversation.conversation_state import HumanConversationState

_HANDOFF_RE = re.compile(
    r"\b(?:talk\s+to\s+(?:a\s+)?(?:human|person|agent|representative|someone)|"
    r"connect\s+(?:me\s+)?(?:to|with)\s+(?:a\s+)?(?:human|agent|support|person)|"
    r"customer\s+(?:care|support)|real\s+person|"
    r"(?:agent|insaan|human|support)\s+se\s+baat)\b",
    re.I,
)

_HIGH_FRUSTRATION_RE = re.compile(
    r"\b(?:i\s+already\s+told\s+you|already\s+told\s+you|how\s+many\s+times|"
    r"you'?re\s+not\s+listening|not\s+listening|useless|ridiculous|terrible|worst|"
    r"this\s+is\s+frustrating|so\s+frustrat\w*|fed\s+up|pathetic|rubbish|"
    r"kitni\s+baar\s+(?:batau|bataun|bolu)|pehle\s+bhi\s+bataya|"
    r"samajh\s+nahi\s+aa\s+raha|dimag\s+kharab|bakwas|pagal)\b",
    re.I,
)

_MEDIUM_FRUSTRATION_RE = re.compile(
    r"\b(?:frustrat\w*|annoyed|annoying|irritat\w*|hurry\s+up|be\s+quick|too\s+slow|"
    r"wasting\s+my\s+time|confused|don'?t\s+understand|not\s+working|wrong\s+again|"
    r"jaldi\s+karo|jaldi|phir\s+se|dobara\s+kyu|samjhe\s+nahi)\b",
    re.I,
)

_COMPLAINT_RE = re.compile(
    r"\b(?:refund|damaged|missing\s+item|cold\s+food|late\s+delivery|overcharged|scam|cheated)\b",
    re.I,
)


@dataclass(frozen=True)
class FrustrationAssessment:
    score: float  # 0.0 .. 1.0
    level: str  # "LOW" | "MEDIUM" | "HIGH" | "HANDOFF"
    signals: tuple[str, ...]
    shorten_replies: bool
    suppress_upsell: bool
    offer_handoff: bool


def assess_frustration(
    text: str,
    state: HumanConversationState,
    *,
    is_correction: bool = False,
    repeated_question: bool = False,
    recognition_failed: bool = False,
    config: ConversationPhase1Config = DEFAULT_P1_CONFIG,
) -> FrustrationAssessment:
    raw = (text or "").strip()
    signals: list[str] = []
    delta = 0.0

    if _HANDOFF_RE.search(raw):
        state.handoff_requested = True
        state.frustration_score = min(1.0, max(state.frustration_score, 0.85))
        return FrustrationAssessment(
            score=round(state.frustration_score, 2),
            level="HANDOFF",
            signals=("explicit_human_request",),
            shorten_replies=True,
            suppress_upsell=True,
            offer_handoff=True,
        )

    if _HIGH_FRUSTRATION_RE.search(raw):
        delta += 0.48
        signals.append("explicit_frustration")
    elif _MEDIUM_FRUSTRATION_RE.search(raw):
        delta += 0.25
        signals.append("impatience_or_confusion")

    if _COMPLAINT_RE.search(raw):
        delta += 0.18
        signals.append("complaint")

    if is_correction:
        state.correction_count += 1
        if state.correction_count >= 3:
            delta += 0.16
            signals.append("repeated_corrections")

    if repeated_question:
        state.repeated_question_count += 1
        delta += 0.18
        signals.append("repeated_question")

    if recognition_failed:
        state.consecutive_failures += 1
        delta += 0.15
        signals.append("recognition_failure")
    elif not signals:
        state.consecutive_failures = 0

    if delta > 0:
        state.frustration_score = min(1.0, state.frustration_score + delta)
    else:
        state.frustration_score = max(0.0, state.frustration_score - config.frustration_decay)

    score = round(state.frustration_score, 2)
    if score >= config.frustration_high:
        level = "HIGH"
    elif score >= config.frustration_medium:
        level = "MEDIUM"
    else:
        level = "LOW"

    return FrustrationAssessment(
        score=score,
        level=level,
        signals=tuple(signals),
        shorten_replies=level in ("MEDIUM", "HIGH"),
        suppress_upsell=level in ("MEDIUM", "HIGH"),
        offer_handoff=level == "HIGH",
    )
