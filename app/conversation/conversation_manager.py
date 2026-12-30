"""Orchestrator for Phase 1 Human-Like Conversation Engine."""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.conversation import (
    acknowledgement_engine,
    context_manager,
    correction_manager,
    frustration_manager,
    interruption_manager,
    language_detector,
    response_variator,
)
from app.conversation.conversation_state import HumanConversationState, state_for
from app.conversation.fragment_resolver import resolve_fragment


@dataclass
class TurnIntelligence:
    turn_id: str
    speech_gen_id: int
    effective_text: str
    is_incomplete_fragment: bool
    merged_fragment: bool
    language: str
    speech_locale: str
    language_confidence: float
    frustration_score: float
    frustration_level: str
    suppress_upsell: bool
    offer_handoff: bool
    is_correction: bool
    faq_answer: str | None
    robot_mood: str
    latency_ms: float

    def to_event(self) -> dict:
        return {
            "turn_id": self.turn_id,
            "speech_gen_id": self.speech_gen_id,
            "language": self.language,
            "speech_locale": self.speech_locale,
            "frustration_score": self.frustration_score,
            "frustration_level": self.frustration_level,
            "is_correction": self.is_correction,
            "merged_fragment": self.merged_fragment,
            "is_incomplete_fragment": self.is_incomplete_fragment,
            "robot_mood": self.robot_mood,
            "latency_ms": self.latency_ms,
        }


class ConversationManager:
    """Thin, fast (<1ms) Phase 1 intelligence layer invoked by app/pipeline.py."""

    def analyze_turn(
        self,
        session_id: str,
        text: str,
        *,
        turn_id: str | None = None,
        interrupt_active: bool = False,
        repeated_question: bool = False,
    ) -> TurnIntelligence:
        t0 = time.perf_counter()
        st = state_for(session_id)
        tid, gen_id = interruption_manager.start_turn(st, turn_id=turn_id, interrupt_active=interrupt_active)

        # 1. Partial fragment merging
        frag = resolve_fragment(st, text)
        eff = frag.text

        # 2. Dynamic language detection (respects explicit lock)
        lang_res = language_detector.detect_language(
            eff,
            current_language=st.current_language,
            preferred_language=st.preferred_language,
            explicit_preference=st.explicit_language_preference,
        )
        st.detected_language = lang_res.language
        st.language_confidence = lang_res.confidence
        if lang_res.explicit_change:
            st.preferred_language = lang_res.language
            st.explicit_language_preference = True
            st.current_language = lang_res.language
        elif not st.explicit_language_preference:
            st.current_language = lang_res.language

        # 3. Correction phrase check
        is_corr = correction_manager.detect_correction_phrase(eff)

        # 4. Sentiment / frustration scoring
        frust = frustration_manager.assess_frustration(
            eff,
            st,
            is_correction=is_corr,
            repeated_question=repeated_question,
        )

        # 5. Temporary FAQ interruption (e.g. "Can I pay via UPI?")
        faq = context_manager.detect_faq_interruption(eff, st.current_language)

        # 6. Derive 3D robot mood hint
        if frust.level == "HANDOFF":
            mood = "HANDOFF"
        elif frust.level in ("MEDIUM", "HIGH"):
            mood = "EMPATHETIC"
        elif frag.is_incomplete:
            mood = "WAITING"
        elif is_corr:
            mood = "ACKNOWLEDGING"
        else:
            mood = "THINKING"

        return TurnIntelligence(
            turn_id=tid,
            speech_gen_id=gen_id,
            effective_text=eff,
            is_incomplete_fragment=frag.is_incomplete,
            merged_fragment=frag.merged,
            language=st.current_language,
            speech_locale=lang_res.speech_locale,
            language_confidence=lang_res.confidence,
            frustration_score=frust.score,
            frustration_level=frust.level,
            suppress_upsell=frust.suppress_upsell,
            offer_handoff=frust.offer_handoff,
            is_correction=is_corr,
            faq_answer=faq.faq_answer,
            robot_mood=mood,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )

    def polish_reply(
        self,
        session_id: str,
        reply: str,
        *,
        ask_key: str | None = None,
        is_correction: bool = False,
        allow_safety_repeat: bool = False,
    ) -> str:
        st = state_for(session_id)
        if not reply:
            return reply
        if allow_safety_repeat:
            return reply
        varied, _ = response_variator.vary_question(
            st, ask_key, reply, language=st.current_language, allow_safety_repeat=allow_safety_repeat
        )
        if is_correction:
            ack = acknowledgement_engine.pick_acknowledgement(st, kind="correction", force=True)
            if ack and not varied.lower().startswith(ack.lower().rstrip(".")):
                return f"{ack} {varied}"
        return varied

    def state(self, session_id: str) -> HumanConversationState:
        return state_for(session_id)


manager = ConversationManager()
