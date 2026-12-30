"""V2.4 Regression Suite: Real-time Activity Feedback Emitter."""

from __future__ import annotations

import asyncio

import pytest

from app import activity
from app.events import bus


@pytest.mark.parametrize("code", [
    "LISTENING",
    "UNDERSTANDING",
    "VALIDATING_LOCATION",
    "CALCULATING_ROUTE",
    "CALCULATING_DISTANCE",
    "SEARCHING_DRIVERS",
    "CHECKING_AVAILABILITY",
    "CALCULATING_FARE",
    "COMPARING_VEHICLES",
    "CHECKING_SCHEDULE",
    "PROCESSING_BOOKING",
    "BOOKING_SUCCESS",
    "SEARCHING_FOOD",
    "CHECKING_ORDER",
    "CONNECTING_AGENT",
    "RETRYING",
    "SPEAKING",
])
def test_all_activity_codes_have_safe_customer_messages(code):
    ev = activity.emit(code, session_id="sess_v24", turn_id="trn_1")
    assert ev is not None
    assert ev["type"] == "activity_update"
    assert ev["session_id"] == "sess_v24"
    assert ev["turn_id"] == "trn_1"
    assert ev["activity"] == code
    assert isinstance(ev["message"], str) and len(ev["message"]) > 3
    low = ev["message"].lower()
    for banned in ("select ", "insert ", "mysql", "sql", "groq", "prompt", "api_key"):
        assert banned not in low


def test_activity_streams_over_sse_bus_with_session_isolation():
    async def _run():
        q = bus.subscribe()
        try:
            tokens = activity.set_context("sess_iso_a", "trn_a")
            try:
                activity.emit("SEARCHING_DRIVERS")
                activity.emit("CALCULATING_FARE")
            finally:
                activity.reset_context(tokens)
            e1 = q.get_nowait()
            e2 = q.get_nowait()
            assert e1["session_id"] == "sess_iso_a"
            assert e1["activity"] == "SEARCHING_DRIVERS"
            assert e2["activity"] == "CALCULATING_FARE"
            assert e2["message"] == "Calculating your fare..."
        finally:
            bus.unsubscribe(q)

    asyncio.run(_run())


def test_unknown_activity_code_ignored():
    assert activity.emit("FAKE_INTERNAL_STEP", session_id="sess_x") is None
