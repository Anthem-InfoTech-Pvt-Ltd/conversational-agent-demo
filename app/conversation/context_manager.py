"""Session-scoped conversation context stack for mid-conversation topic switching."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from app.conversation.conversation_config import DEFAULT_P1_CONFIG, ConversationPhase1Config
from app.conversation.conversation_state import HumanConversationState, SuspendedContext

_PAYMENT_FAQ_RE = re.compile(
    r"\b(?:can\s+i\s+pay\s+(?:by|through|via|with)\s+(?:upi|cash|card)|"
    r"do\s+you\s+accept\s+(?:upi|cash|card)|payment\s+options?|upi\s+chalega|cash\s+chalega)\b",
    re.I,
)
_PRICE_FAQ_RE = re.compile(
    r"\b(?:how\s+much\s+does|what(?:'s|\s+is)\s+the\s+fare|kitna\s+lagega|kitne\s+ka\s+hai|price\s+kya\s+hai)\b",
    re.I,
)


@dataclass(frozen=True)
class TopicSwitchResult:
    kind: str  # "none" | "faq_payment" | "faq_price" | "domain_switch" | "resume"
    faq_answer: str | None = None
    resume_prompt: str | None = None


def detect_faq_interruption(text: str, language: str = "en-IN") -> TopicSwitchResult:
    raw = (text or "").strip()
    if _PAYMENT_FAQ_RE.search(raw):
        ans = (
            "आप नकद (cash) या UPI से भुगतान कर सकते हैं।"
            if language == "hi-IN"
            else "Aap cash ya UPI dono se pay kar sakte hain."
            if language == "hinglish"
            else "You can pay by cash or UPI."
        )
        return TopicSwitchResult("faq_payment", faq_answer=ans)
    if _PRICE_FAQ_RE.search(raw):
        return TopicSwitchResult("faq_price")
    return TopicSwitchResult("none")


def suspend_current_context(
    state: HumanConversationState,
    *,
    intent: str,
    stage: str | None,
    slots: dict[str, Any],
    prefs: dict[str, Any],
    pending_question: str | None,
    ask_key: str | None,
    config: ConversationPhase1Config = DEFAULT_P1_CONFIG,
) -> None:
    if not intent:
        return
    # Prune expired contexts first
    now = time.monotonic()
    state.suspended_intents = [
        c for c in state.suspended_intents if (now - c.created_at) <= config.context_ttl_s
    ]
    # Keep cab and food isolated on stack
    state.suspended_intents.append(
        SuspendedContext(
            intent=intent,
            stage=stage,
            slots=dict(slots),
            prefs=dict(prefs),
            pending_question=pending_question,
            ask_key=ask_key,
            created_at=now,
        )
    )
    if len(state.suspended_intents) > config.max_suspended_contexts:
        state.suspended_intents = state.suspended_intents[-config.max_suspended_contexts :]


def pop_suspended_context(
    state: HumanConversationState,
    *,
    config: ConversationPhase1Config = DEFAULT_P1_CONFIG,
) -> SuspendedContext | None:
    now = time.monotonic()
    while state.suspended_intents:
        ctx = state.suspended_intents.pop()
        if (now - ctx.created_at) <= config.context_ttl_s:
            return ctx
    return None
