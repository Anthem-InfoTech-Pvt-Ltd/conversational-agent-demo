"""V3.1 Permanent Regression Dataset covering all real reported voice failures."""

from __future__ import annotations

import asyncio

import pytest

from app import ai_modes, booking_guard, global_understanding, pipeline, post_booking, support_strategy
from app.local_engine.entities import EntityExtractor

_EXT = EntityExtractor()


def test_song_delhi_to_chandigarh_strips_stt_noise():
    ent = _EXT.extract("song Delhi to Chandigarh", ask_key="pickup")
    assert ent.pickup == "Delhi"
    assert ent.drop == "Chandigarh"


def test_student_delhi_to_chandigarh_not_surat_strips_negation():
    text = "student from Delhi to Chandigarh not Surat"
    ent = _EXT.extract(text, ask_key=None)
    assert ent.pickup == "Delhi"
    assert ent.drop == "Chandigarh"
    assert "surat" not in (ent.drop or "").lower()
    assert booking_guard.has_correction_intent(text) is True


@pytest.mark.parametrize("query,expected_substr", [
    ("destination", "Chandigarh"),
    ("Destination?", "Chandigarh"),
    ("pickup", "Delhi"),
    ("Pickup?", "Delhi"),
    ("time", "9:00 AM"),
    ("passengers", "2"),
    ("bags", "1"),
    ("fare", "6078"),
    ("summary", "Delhi"),
])
def test_short_one_word_global_booking_recall(query, expected_substr):
    analysis = global_understanding.analyze_turn(
        query,
        intent="cab_booking",
        stage="quoting",
        ask_key=None,
        ask_text=None,
        slots={"pickup": "Delhi", "drop": "Chandigarh", "time": "29 Dec, 9:00 AM"},
        prefs={"passengers": 2, "luggage": 1},
        quote={"total_inr": 6078},
    )
    assert analysis.is_question is True
    assert expected_substr.lower() in (analysis.question_reply or "").lower()


def test_nine_baje_updates_schedule_cleanly():
    ent = _EXT.extract("9:00 Baje", ask_key="budget_inr")
    assert ent.time is not None
    assert "09:00 AM" in ent.time


def test_ai_modes_shadow_compare_disagreement():
    cmp = ai_modes.compare_interpretations(
        {"intent": "vehicle_selection", "drop": None},
        {"intent": "ask_booking_details", "drop": "Chandigarh"},
        groq_latency_ms=420,
        estimated_cost_inr=0.002,
    )
    assert cmp.disagreement is True
    assert "intent" in cmp.differing_fields
    assert "drop" in cmp.differing_fields
    assert cmp.groq_latency_ms == 420


def test_permanent_real_failures_checklist():
    # Homophones
    e1 = _EXT.extract("to people to back", ask_key="passengers")
    assert (e1.passengers, e1.luggage) == (2, 2)
    # Single bag
    e2 = _EXT.extract("one back", ask_key="passengers")
    assert e2.luggage == 1
    # Hindi bare number
    e3 = _EXT.extract("do", ask_key="passengers")
    assert e3.passengers == 2
    # Correction negation scope
    corr, neg = global_understanding.detect_correction(
        "I say four not fourteen",
        slots={"pickup": "Chandigarh", "drop": "Delhi"},
        prefs={"passengers": 14, "luggage": 1},
    )
    assert corr.detected is True and corr.candidate_value == 4 and 14 in neg
    # Payment vs location
    e4 = _EXT.extract("I am going to pay from a cash", ask_key="payment")
    assert e4.payment == "cash" and e4.pickup is None and e4.drop is None
    # Existing booking support
    assert support_strategy.classify_support_category("I already booked a cab") == "EXISTING_BOOKING_ENQUIRY"
    assert support_strategy.classify_support_category("My cab is not here") == "DRIVER_NOT_ARRIVED"
    # Booking ID normalization with space
    assert support_strategy.extract_booking_reference("38424 125") == "38424125"
    # Post-booking farewell
    assert post_booking.is_post_booking_farewell("okay thank you thank you", has_completed_booking=True) is True
