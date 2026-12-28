"""V2.8 Regression Suite: Context-Aware Booking Identification, DB Lookup & Loop Prevention."""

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


def test_exact_v28_reported_loop_is_broken():
    sid = "pytest_v28_exact_loop"
    _reset(sid)

    o0 = asyncio.run(pipeline.run_turn(sid, "Books by the cab is not here."))
    st = support_strategy.state(sid)
    assert st.expected_answer_type == "BOOKING_ID"
    assert st.awaiting_booking_id is True

    o1 = asyncio.run(pipeline.run_turn(sid, "32455"))
    o2 = asyncio.run(pipeline.run_turn(sid, "324"))
    o3 = asyncio.run(pipeline.run_turn(sid, "121"))

    # CRITICAL: Every attempt must produce a DIFFERENT, escalating helpful response!
    replies = [o0["reply"], o1["reply"], o2["reply"], o3["reply"]]
    assert len(set(replies)) == 4, f"Repeated replies detected: {replies}"
    assert "complete booking id" in o1["reply"].lower()
    assert "text box" in o2["reply"].lower()
    assert "human support" in o3["reply"].lower()
    assert st.booking_lookup_attempts == 3
    assert st.invalid_reference_attempts == 3


@pytest.mark.parametrize("phrase,expected", [
    ("32455", "32455"),
    ("My booking ID is 32455", "32455"),
    ("Three two four five five", "32455"),
    ("Three two four double five", "32455"),
    ("Teen do chaar paanch paanch", "32455"),
    ("Mera booking number 32455 hai", "32455"),
    ("Booking number 3 2 4 5 5", "32455"),
    ("00123456", "00123456"),
    ("CAB-38424125", "CAB-38424125"),
    ("My booking ID is CAB 38424125", "CAB-38424125"),
])
def test_booking_reference_extraction_multilingual_and_spoken(phrase, expected):
    assert support_strategy.extract_booking_reference(phrase) == expected


@pytest.mark.parametrize("cand,exp_ok,exp_status", [
    ("CAB-38424125", True, "VALID_PREFIXED"),
    ("38424125", True, "VALID_DIGITS"),
    ("00123456", True, "VALID_DIGITS"),
    ("32455", False, "INCOMPLETE_REFERENCE"),
    ("324", False, "INCOMPLETE_REFERENCE"),
    ("121", False, "INCOMPLETE_REFERENCE"),
    ("CAB-123", False, "INCOMPLETE_REFERENCE"),
    ("hello", False, "INVALID_FORMAT"),
    (None, False, "INVALID_FORMAT"),
])
def test_booking_reference_validation(cand, exp_ok, exp_status):
    ok, status = support_strategy.validate_booking_reference(cand)
    assert ok is exp_ok
    assert status == exp_status


@pytest.mark.parametrize("db_status,expected_word", [
    ("VERIFIED_ACTIVE_BOOKING", "CAB-88776655"),
    ("VERIFIED_COMPLETED_BOOKING", "completed"),
    ("VERIFIED_CANCELLED_BOOKING", "cancelled"),
    ("BOOKING_NOT_VERIFIED", "couldn't verify"),
    ("ADDITIONAL_VERIFICATION_REQUIRED", "privacy"),
    ("DATABASE_UNAVAILABLE", "trouble accessing"),
])
def test_db_lookup_outcomes_handled_distinctly(monkeypatch, db_status, expected_word):
    sid = f"pytest_v28_db_{db_status}"
    _reset(sid)
    asyncio.run(pipeline.run_turn(sid, "My cab is not here."))

    def fake_lookup(ride_id, session_id):
        if db_status.startswith("VERIFIED_"):
            st_map = {
                "VERIFIED_ACTIVE_BOOKING": "driver_assigned",
                "VERIFIED_COMPLETED_BOOKING": "completed",
                "VERIFIED_CANCELLED_BOOKING": "cancelled",
            }
            return db_status, {
                "ride_id": "CAB-88776655",
                "session_id": sid,
                "status": st_map[db_status],
                "pickup": "Chandigarh",
                "drop_location": "Delhi",
                "driver": "Priya Sharma",
            }
        return db_status, None

    monkeypatch.setattr("app.support_strategy._lookup_booking_db", fake_lookup)
    out = asyncio.run(pipeline.run_turn(sid, "CAB-88776655"))
    assert expected_word.lower() in (out["reply"] or "").lower()
    assert support_strategy.state(sid).last_lookup_result == db_status


def test_mask_reference_hides_middle_digits():
    assert support_strategy.mask_reference("CAB-38424125") == "CAB-***25"
    assert support_strategy.mask_reference("324") == "***"
    assert support_strategy.mask_reference(None) is None
