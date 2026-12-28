"""V2.3 Regression Suite: Centralized Fallback Router & Speech Recovery."""

from __future__ import annotations

import asyncio

import pytest

from app import fallback_router, pipeline
from app.decider import Decision, Slots
from app.fallback_router import FallbackAction
from app.local_engine.entities import EntityExtractor

_EXT = EntityExtractor()


# -------------------------------------------------------------------------
# 1. Passenger & Luggage Collection — Ambiguous Words & Required Phrases
# -------------------------------------------------------------------------

@pytest.mark.parametrize("phrase,expect_cancel", [
    ("back", False),
    ("bag", False),
    ("one back", False),
    ("one people one bag", False),
    ("one people and one bag", False),
    ("won people won back", False),
    ("one passenger and one backpack", False),
    ("me and one bag", False),
    ("just me and a suitcase", False),
    ("main akela ek bag hai", False),
    ("ek banda ek bag", False),
    ("no bags", False),
    ("two people no luggage", False),
    ("go back", False),
    ("stop speaking", False),
    ("wait a second", False),
    ("cancel my booking", True),
])
def test_cancel_differentiation_during_passenger_collection(phrase, expect_cancel):
    assert fallback_router.is_explicit_cancellation(phrase) is expect_cancel, phrase


@pytest.mark.parametrize("phrase,exp_pax,exp_lug", [
    ("one people one bag", 1, 1),
    ("one people and one bag", 1, 1),
    ("one passenger and one backpack", 1, 1),
    ("me and one bag", None, 1),
    ("just me and a suitcase", 1, None),
    ("no bags", None, 0),
    ("two people no luggage", 2, 0),
    ("ek banda ek bag", 1, 1),
])
def test_entity_extraction_passenger_and_luggage_variants(phrase, exp_pax, exp_lug):
    ent = _EXT.extract(phrase, ask_key="passengers")
    if exp_pax is not None:
        assert ent.passengers == exp_pax, f"{phrase!r} -> {ent}"
    if exp_lug is not None:
        assert ent.luggage == exp_lug, f"{phrase!r} -> {ent}"


def test_back_triggers_context_conflict_not_cancel():
    fb = fallback_router.route_turn(
        transcript="back",
        stage="collecting",
        ask_key="passengers",
        local_intent="cab_booking",
        local_confidence_band="high",
        local_matched="context:passengers",
        extracted_entities={},
        groq_available=True,
    )
    assert fb.decision == FallbackAction.USE_SEMANTIC_FALLBACK
    assert fb.context_conflict is True
    assert fb.cancel_allowed is False
    assert fb.groq_fallback_called is True
    assert fb.trigger_reason == "ambiguous_single_word_missing_expected:back"


def test_back_without_groq_asks_clarification_safely():
    fb = fallback_router.route_turn(
        transcript="back",
        stage="collecting",
        ask_key="passengers",
        local_intent="cab_booking",
        local_confidence_band="high",
        local_matched="context:passengers",
        extracted_entities={},
        groq_available=False,
    )
    assert fb.decision == FallbackAction.ASK_CLARIFICATION
    assert fb.cancel_allowed is False
    assert fb.groq_fallback_called is False
    assert "passengers" in (fb.clarification_question or "").lower()


def test_layer_a_recovery_from_recognition_alternatives():
    fb = fallback_router.route_turn(
        transcript="back",
        stage="collecting",
        ask_key="passengers",
        local_intent="cab_booking",
        local_confidence_band="high",
        local_matched="context:passengers",
        extracted_entities={},
        alternatives=["pack", "one people and one bag"],
        extractor=_EXT,
        groq_available=True,
    )
    assert fb.decision == FallbackAction.RETRY_SPEECH_RECOGNITION
    assert fb.speech_recovery_attempted is True
    assert fb.recovered_transcript == "one people and one bag"
    assert fb.alternatives_checked == 2


def test_stop_speaking_is_tts_interrupt_only():
    fb = fallback_router.route_turn(
        transcript="stop speaking",
        stage="collecting",
        ask_key="passengers",
        local_intent="cancellation",
        local_confidence_band="high",
        local_matched="stop",
        groq_available=True,
    )
    assert fb.decision == FallbackAction.IGNORE_BACKGROUND
    assert fb.cancel_allowed is False


def test_go_back_preserves_booking():
    fb = fallback_router.route_turn(
        transcript="go back to the previous question",
        stage="collecting",
        ask_key="passengers",
        local_intent="cab_booking",
        local_confidence_band="high",
        local_matched="context:passengers",
        groq_available=True,
    )
    assert fb.decision == FallbackAction.ASK_CLARIFICATION
    assert fb.cancel_allowed is False


def test_explicit_cancel_my_booking_allowed():
    fb = fallback_router.route_turn(
        transcript="cancel my booking",
        stage="collecting",
        ask_key="passengers",
        local_intent="cancellation",
        local_confidence_band="high",
        local_matched="cancel my booking",
        groq_available=True,
    )
    assert fb.decision == FallbackAction.ACCEPT_LOCAL
    assert fb.cancel_allowed is True


# -------------------------------------------------------------------------
# 2. Pipeline Fallback Behavior Under Groq Failure / Hallucination
# -------------------------------------------------------------------------

@pytest.mark.parametrize("groq_mode", ["ok_cancel", "unavailable", "none"])
def test_pipeline_never_cancels_on_back_regardless_of_groq_mode(monkeypatch, groq_mode):
    async def fake_decide(state, history):
        if groq_mode == "ok_cancel":
            return Decision(
                intent="cab_booking",
                confidence=0.9,
                slots=Slots(pickup="Chandigarh", drop="Delhi"),
                missing_slots=[],
                action="ask_followup",
                followup_question_hint=None,
                user_move="cancel",
                reason="hallucinated cancel",
            )
        return None

    monkeypatch.setattr("app.pipeline.decider.decide", fake_decide)
    monkeypatch.setattr("app.pipeline.config.ENABLE_GROQ_FALLBACK", groq_mode != "unavailable")
    monkeypatch.setattr("app.pipeline.config.GROQ_API_KEY", "test-key" if groq_mode != "unavailable" else "")
    monkeypatch.setattr("app.pipeline.config.OFFLINE", False)

    sid = f"pytest_v23_back_{groq_mode}"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi"}
    sess.ask = {"key": "passengers", "text": "How many people are travelling, and how many bags?"}

    out = asyncio.run(pipeline.run_turn(sid, "back"))
    assert "nothing is booked" not in (out.get("reply") or "").lower()
    assert sess.slots.get("pickup") == "Chandigarh"
    assert sess.slots.get("drop") == "Delhi"
    assert sess.stage == "collecting"

    fb_events = [e for e in out.get("events", []) if e.get("type") == "fallback_router"]
    assert len(fb_events) == 1
    assert fb_events[0]["cancel_allowed"] is False


def test_low_stt_confidence_without_alternatives_routes_to_fallback():
    fb = fallback_router.route_turn(
        transcript="two people",
        stage="collecting",
        ask_key="passengers",
        local_intent="cab_booking",
        local_confidence_band="high",
        local_matched="context:passengers",
        extracted_entities={"passengers": 2},
        stt_confidence=0.35,
        alternatives=None,
        groq_available=True,
    )
    assert fb.decision == FallbackAction.USE_SEMANTIC_FALLBACK
    assert fb.groq_fallback_called is True
    assert fb.trigger_reason == "low_stt_confidence"
