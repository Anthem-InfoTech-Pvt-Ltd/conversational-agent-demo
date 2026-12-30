"""V2.6 Regression Suite: AI-First Customer Support Strategy."""

from __future__ import annotations

import asyncio

import pytest

from app import handoff, pipeline, support_strategy
from app.local_engine.config import RESPONSE_TEMPLATES


def test_initial_greetings_do_not_advertise_human_handoff():
    for lang_key in ("en-IN", "hinglish", "hi-IN"):
        for line in RESPONSE_TEMPLATES["greeting"][lang_key]:
            low = line.lower()
            assert "handoff" not in low, f"Found 'handoff' in {line!r}"
            assert "human agent" not in low, f"Found 'human agent' in {line!r}"
            assert "एजेंट से बात" not in line, f"Found agent pitch in {line!r}"


def test_first_customer_care_request_offers_ai_first():
    sid = "pytest_v26_first_care"
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi"}
    sess.stage = "collecting"
    sess.ask = {"key": "passengers", "text": "How many people are travelling, and how many bags?"}

    out = asyncio.run(pipeline.run_turn(sid, "I want to talk to customer care."))
    assert out["paused"] is False
    assert out["action"] == "ask_followup"
    assert "human support" in (out["reply"] or "").lower()
    st = support_strategy.state(sid)
    assert st.human_support_requested is True
    assert st.ai_assistance_offered is True
    assert st.support_request_count == 1
    # Booking details preserved!
    assert sess.slots == {"pickup": "Chandigarh", "drop": "Delhi"}


def test_second_human_request_enters_dummy_handoff():
    sid = "pytest_v26_twice"
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()

    o1 = asyncio.run(pipeline.run_turn(sid, "Connect me to an agent."))
    assert o1["paused"] is False
    assert "help with" in (o1["reply"] or "").lower()

    o2 = asyncio.run(pipeline.run_turn(sid, "Please connect me to a human."))
    assert o2["paused"] is True
    st = support_strategy.state(sid)
    assert st.support_request_count >= 2
    assert st.customer_declined_ai is True


def test_direct_refusal_enters_dummy_handoff_immediately():
    sid = "pytest_v26_direct"
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()

    out = asyncio.run(pipeline.run_turn(sid, "Connect me directly to a human, no questions."))
    assert out["paused"] is True
    assert support_strategy.state(sid).customer_declined_ai is True


def test_emergency_bypasses_ai_first_offer():
    sid = "pytest_v26_emergency"
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()

    out = asyncio.run(pipeline.run_turn(sid, "This is an emergency, I need help!"))
    assert out["paused"] is True


def test_return_from_dummy_support_preserves_booking_memory():
    sid = "pytest_v26_resume"
    support_strategy.reset(sid)
    handoff.resume(sid)
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi"}
    sess.stage = "collecting"

    asyncio.run(pipeline.run_turn(sid, "Customer care please"))
    asyncio.run(pipeline.run_turn(sid, "Just connect me directly"))
    asyncio.run(pipeline.resume(sid, None))
    assert handoff.is_paused(sid) is False
    assert sess.slots == {"pickup": "Chandigarh", "drop": "Delhi"}


def test_proactive_escalation_offer_multilingual():
    for lang_key in ("en-IN", "hinglish", "hi-IN"):
        msg = support_strategy.proactive_escalation_offer(lang_key)
        assert len(msg) > 15
