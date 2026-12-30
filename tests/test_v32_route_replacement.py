"""V3.2 Regression Suite: Dynamic Route Replacement, State Invalidation & Schedule-Aware Availability."""

from __future__ import annotations

import asyncio

import pytest

from app import pipeline
from app.local_engine.context import _build_slots
from app.local_engine.entities import EntityExtractor
from app.local_engine.state import ConversationStateManager
from app.pipeline import Session

_EXT = EntityExtractor()


@pytest.mark.parametrize("phrase,exp_p,exp_d", [
    ("Bangalore to Pune", "Bangalore", "Pune"),
    ("Can you book a ride for me from Bangalore to Pune?", "Bangalore", "Pune"),
    ("Make it Bangalore to Pune.", "Bangalore", "Pune"),
    ("Actually I want Delhi to Agra.", "Delhi", "Agra"),
    ("Ab Mumbai se Goa jaana hai.", "Mumbai", "Goa"),
    ("Mumbai to Goa", "Mumbai", "Goa"),
])
def test_full_route_replacement_unlocks_chandigarh_state(phrase, exp_p, exp_d):
    sess = Session()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi", "time": "28 Dec, 11:00 PM", "vehicle": "sedan"}
    sess.quote = {"total_inr": 6078}
    sess.ask = None
    prev_rev = sess.revision
    st = ConversationStateManager(sess)

    ent = _EXT.extract(phrase, ask_key=None)
    slots = _build_slots(st, "cab_booking", ent, source_text=phrase)

    assert slots.pickup == exp_p, f"{phrase!r} -> pickup={slots.pickup!r}"
    assert slots.drop == exp_d, f"{phrase!r} -> drop={slots.drop!r}"
    # Dependency-based invalidation: stale vehicle & quote MUST be cleared on route change!
    assert slots.vehicle is None
    assert sess.quote is None
    assert sess.revision > prev_rev
    # Independent details preserved!
    assert slots.time == "28 Dec, 11:00 PM"


def test_pickup_only_explicit_correction_works():
    sess = Session()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi", "time": "now"}
    sess.ask = None
    st = ConversationStateManager(sess)

    ent = _EXT.extract("Change my pickup to Mohali", ask_key=None)
    slots = _build_slots(st, "cab_booking", ent, source_text="Change my pickup to Mohali")
    assert slots.pickup == "Mohali"
    assert slots.drop == "Delhi"


def test_route_replacement_never_breaks_payment_protection():
    sess = Session()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi", "time": "now"}
    sess.ask = {"key": "payment", "text": "Cash or UPI?"}
    st = ConversationStateManager(sess)

    ent = _EXT.extract("I going to pay from a cash", ask_key="payment")
    slots = _build_slots(st, "cab_booking", ent, source_text="I going to pay from a cash")
    assert slots.pickup == "Chandigarh"
    assert slots.drop == "Delhi"
    assert slots.payment == "cash"


def test_scheduled_booking_survives_route_replacement_and_no_driver_message():
    sid = "pytest_v32_sched_no_driver"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    asyncio.run(pipeline.run_turn(sid, "Book a cab from Chandigarh to Delhi"))
    asyncio.run(pipeline.run_turn(sid, "Two people one back"))
    asyncio.run(pipeline.run_turn(sid, "11 PM tonight"))
    assert "11:00 PM" in str(sess.slots.get("time"))

    # Replace complete route cleanly — MUST NOT stay locked on Chandigarh!
    asyncio.run(pipeline.run_turn(sid, "Bangalore to Pune"))
    assert sess.slots.get("pickup") == "Bangalore"
    assert sess.slots.get("drop") == "Pune"
    # Schedule MUST remain intact (never silently converted to 'now')!
    assert "11:00 PM" in str(sess.slots.get("time"))
