"""V3.0 Regression Suite: Post-Booking Experience, Natural Closure & NLG Polish."""

from __future__ import annotations

import asyncio

import pytest

from app import pipeline, post_booking, tracking


@pytest.mark.parametrize("phrase", [
    "Thank you",
    "Thanks",
    "Okay thanks",
    "Thank you thank you",
    "That's all",
    "Okay bye",
    "Dhanyavaad",
    "Shukriya",
    "Theek hai bhai",
    "Bas itna hi",
])
def test_post_booking_gratitude_closes_call_naturally(phrase):
    sid = f"pytest_v30_bye_{hash(phrase)}"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.stage = "done"
    tracking.start(sid, "cab_booking", {
        "ride_id": "CAB-55443322",
        "pickup": "Chandigarh",
        "drop": "Delhi",
        "driver": "Arjun Verma",
        "distance_km": 258,
        "eta_minutes": 5,
    })

    out = asyncio.run(pipeline.run_turn(sid, phrase))
    assert out["end_call"] is True
    assert "safe journey" in (out["reply"] or "").lower()
    assert "how can i help" not in (out["reply"] or "").lower()


def test_thank_you_with_another_cab_request_does_not_close_call():
    assert post_booking.is_post_booking_farewell(
        "Thank you, can you also book another cab?",
        has_completed_booking=True,
    ) is False


def test_booking_id_recall_returns_verified_ride_id():
    sid = "pytest_v30_recall"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.stage = "done"
    tracking.start(sid, "cab_booking", {
        "ride_id": "CAB-99001122",
        "pickup": "Chandigarh",
        "drop": "Delhi",
        "driver": "Arjun Verma",
        "distance_km": 258,
        "eta_minutes": 5,
    })

    for q in ("What is my booking ID?", "Repeat my booking number.", "Meri booking ID kya hai?"):
        out = asyncio.run(pipeline.run_turn(sid, q))
        assert "CAB-99001122" in (out["reply"] or "")
        assert out["end_call"] is False


def test_latest_clarifies_later_instead_of_repeating():
    sid = "pytest_v30_latest"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi"}
    sess.ask = {"key": "time", "text": "Is this for now, or later?"}

    out = asyncio.run(pipeline.run_turn(sid, "Latest"))
    assert "later" in (out["reply"] or "").lower()
    assert "did you mean" in (out["reply"] or "").lower()
    assert sess.slots == {"pickup": "Chandigarh", "drop": "Delhi"}


def test_nlg_polish_fixes_preposition_and_double_dots():
    cleaned = post_booking.polish_reply("Will pick you up at tomorrow 11:00 a.m..")
    assert cleaned == "Will pick you up tomorrow at 11:00 AM."
