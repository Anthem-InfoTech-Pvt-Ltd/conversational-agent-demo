"""V2.7 Regression Suite: Context-Aware Customer Support & Existing Booking Intelligence."""

from __future__ import annotations

import asyncio

import pytest

from app import handoff, pipeline, support_strategy, tracking


def _reset(sid: str):
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()
    return sess


def test_exact_v27_reported_conversation_replay():
    sid = "pytest_v27_exact_replay"
    _reset(sid)

    o1 = asyncio.run(pipeline.run_turn(sid, "Can you connect me with customer care?"))
    assert o1["paused"] is False
    assert "help with" in (o1["reply"] or "").lower()
    assert o1["fires"] == []

    o2 = asyncio.run(pipeline.run_turn(sid, "I book the cab but the cab is not here."))
    assert "pick you up" not in (o2["reply"] or "").lower()
    assert "booking id" in (o2["reply"] or "").lower()
    assert o2["fires"] == []

    o3 = asyncio.run(pipeline.run_turn(sid, "I already book the cab."))
    assert "cr-" not in (o3["reply"] or "").lower()
    assert "don't need to book again" in (o3["reply"] or "").lower()
    assert "booking id" in (o3["reply"] or "").lower()
    assert o3["fires"] == []


@pytest.mark.parametrize("phrase,expected_cat", [
    ("I book cab but cab not coming.", "DRIVER_NOT_ARRIVED"),
    ("My driver hasn't arrived yet.", "DRIVER_NOT_ARRIVED"),
    ("Meri cab abhi tak nahi aayi.", "DRIVER_NOT_ARRIVED"),
    ("Cab book ki thi lekin driver nahi aaya.", "DRIVER_NOT_ARRIVED"),
    ("My driver is very late.", "DRIVER_DELAYED"),
    ("Driver is not responding to my calls.", "DRIVER_NOT_RESPONDING"),
    ("Driver cancelled my ride.", "DRIVER_CANCELLED"),
    ("I paid but booking is not showing.", "PAYMENT_DEDUCTED"),
    ("I want a refund.", "REFUND_ENQUIRY"),
    ("My food order is delayed.", "FOOD_ORDER_DELAYED"),
    ("I already booked a cab.", "EXISTING_BOOKING_ENQUIRY"),
    ("I booked yesterday and want another cab today.", "NEW_CAB_BOOKING"),
    ("I want to book a new cab.", "NEW_CAB_BOOKING"),
])
def test_semantic_support_category_classification(phrase, expected_cat):
    assert support_strategy.classify_support_category(phrase) == expected_cat


def test_single_existing_booking_returns_verified_status_without_ticket():
    sid = "pytest_v27_one_booking"
    _reset(sid)
    tracking.start(sid, "cab_booking", {
        "ride_id": "CAB-77112233",
        "pickup": "Chandigarh",
        "drop": "Delhi",
        "driver": "Priya Sharma",
        "distance_km": 258,
        "eta_minutes": 6,
    })

    out = asyncio.run(pipeline.run_turn(sid, "My cab hasn't arrived yet."))
    assert "CAB-77112233" in (out["reply"] or "")
    assert "Priya Sharma" in (out["reply"] or "")
    assert out["fires"] == []
    assert "cr-" not in (out["reply"] or "").lower()


def test_multiple_existing_bookings_asks_which_id():
    sid = "pytest_v27_multi_booking"
    _reset(sid)
    tracking.start(sid, "cab_booking", {"ride_id": "CAB-10001111", "pickup": "A", "drop": "B", "driver": "D1", "distance_km": 10, "eta_minutes": 5})
    tracking.start(sid, "cab_booking", {"ride_id": "CAB-10002222", "pickup": "C", "drop": "D", "driver": "D2", "distance_km": 15, "eta_minutes": 7})

    out = asyncio.run(pipeline.run_turn(sid, "Where is my cab?"))
    assert "multiple bookings" in (out["reply"] or "").lower()
    assert "CAB-10001111" in (out["reply"] or "")
    assert "CAB-10002222" in (out["reply"] or "")


def test_other_users_booking_id_blocked_for_privacy():
    sid_owner = "pytest_v27_owner"
    sid_other = "pytest_v27_other"
    _reset(sid_owner)
    _reset(sid_other)
    tracking.start(sid_owner, "cab_booking", {"ride_id": "CAB-99887766", "pickup": "Delhi", "drop": "Agra", "driver": "Secret Driver", "distance_km": 200, "eta_minutes": 5})

    out = asyncio.run(pipeline.run_turn(sid_other, "Check status of CAB-99887766"))
    assert "Secret Driver" not in (out["reply"] or "")
    assert "privacy" in (out["reply"] or "").lower()


def test_invalid_booking_id_handled_safely():
    sid = "pytest_v27_bad_id"
    _reset(sid)
    out = asyncio.run(pipeline.run_turn(sid, "My cab ID is CAB-00000000 and it is not here"))
    low = (out["reply"] or "").lower()
    assert any(k in low for k in ("couldn't find", "couldn't verify", "trouble accessing"))
    assert out["fires"] == []


def test_explicit_new_booking_exits_support_mode():
    sid = "pytest_v27_exit_to_new"
    _reset(sid)
    asyncio.run(pipeline.run_turn(sid, "I book the cab but the cab is not here."))
    assert support_strategy.state(sid).support_mode is True

    asyncio.run(pipeline.run_turn(sid, "Actually I want to book another cab today."))
    assert support_strategy.state(sid).support_mode is False


def test_support_mode_escalation_triggers_dummy_handoff():
    sid = "pytest_v27_escalate"
    _reset(sid)
    o1 = asyncio.run(pipeline.run_turn(sid, "I book the cab but the cab is not here."))
    assert o1["paused"] is False

    o2 = asyncio.run(pipeline.run_turn(sid, "Please connect me to a human agent."))
    assert o2["paused"] is True


@pytest.mark.parametrize("phrase,expected_word", [
    ("My cab is not here I want to talk to customer care", "cab hasn't arrived"),
    ("My cab is not here, I want customer care.", "cab hasn't arrived"),
    ("My food hasn't arrived, connect me to support.", "food order hasn't arrived"),
    ("My payment failed, I need customer care.", "payment issue"),
    ("Meri cab nahi aayi customer care se baat karni hai.", "cab hasn't arrived"),
])
def test_multi_intent_issue_plus_customer_care_offers_ai_first(phrase, expected_word):
    sid = f"pytest_multi_intent_{hash(phrase)}"
    _reset(sid)
    out = asyncio.run(pipeline.run_turn(sid, phrase))
    assert out["paused"] is False
    assert out["action"] == "ask_followup"
    assert expected_word in (out["reply"] or "").lower()
    assert "check first" in (out["reply"] or "").lower()
    st = support_strategy.state(sid)
    assert st.ai_assistance_offered is True
    assert st.human_support_requested is True
    assert st.support_mode is True


def test_multi_intent_accept_ai_checks_booking_and_refuse_escalates():
    sid_yes = "pytest_multi_yes"
    _reset(sid_yes)
    asyncio.run(pipeline.run_turn(sid_yes, "My cab is not here I want to talk to customer care"))
    o_yes = asyncio.run(pipeline.run_turn(sid_yes, "Yes, check first"))
    assert o_yes["paused"] is False
    assert "booking id" in (o_yes["reply"] or "").lower()

    sid_no = "pytest_multi_no"
    _reset(sid_no)
    asyncio.run(pipeline.run_turn(sid_no, "My cab is not here I want to talk to customer care"))
    o_no = asyncio.run(pipeline.run_turn(sid_no, "No, I want a human."))
    assert o_no["paused"] is True
