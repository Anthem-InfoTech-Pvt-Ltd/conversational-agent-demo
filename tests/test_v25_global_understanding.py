"""V2.5 Comprehensive Regression Suite: Global Understanding, Corrections & Memory Recall."""

from __future__ import annotations

import asyncio

import pytest

from app import global_understanding, pipeline, selling
from app.global_understanding import DialogueAct
from app.local_engine.entities import EntityExtractor

_EXT = EntityExtractor()


# -------------------------------------------------------------------------
# 1. Exact V2.5 Reported Conversation Replay
# -------------------------------------------------------------------------

def test_exact_v25_conversation_replay():
    sid = "pytest_v25_exact_replay"
    sess = pipeline.session_for(sid)
    sess.clear_task()

    o1 = asyncio.run(pipeline.run_turn(sid, "Can you book a cab for me?"))
    assert "pick" in (o1.get("reply") or "").lower()

    o2 = asyncio.run(pipeline.run_turn(sid, "Chandigarh to Delhi"))
    assert sess.slots.get("pickup") == "Chandigarh"
    assert sess.slots.get("drop") == "Delhi"

    o3 = asyncio.run(pipeline.run_turn(sid, "One back"))
    assert sess.prefs.get("luggage") == 1

    # Hindi bare number "do" -> 2 passengers
    o4 = asyncio.run(pipeline.run_turn(sid, "do"))
    assert sess.prefs.get("passengers") == 2

    # User explicitly updates passenger count to 14 -> accepted as passengers
    o5 = asyncio.run(pipeline.run_turn(sid, "14 people"))
    assert sess.prefs.get("passengers") == 14

    # Global correction with STT homophone + negation scope: "I say for I say for not 14"
    o6 = asyncio.run(pipeline.run_turn(sid, "I say for I say for not 14"))
    assert "4" in (o6.get("reply") or "")
    assert "14" in (o6.get("reply") or "")
    assert "did you mean" in (o6.get("reply") or "").lower()
    assert sess.slots.get("time") is None

    # Informational question with "right now" MUST NOT set time='now'!
    o7 = asyncio.run(pipeline.run_turn(sid, "Tell me the number of people you are booking right now"))
    assert "14" in (o7.get("reply") or "")
    assert sess.slots.get("time") is None


# -------------------------------------------------------------------------
# 2. Global Correction Engine & Negation Scope
# -------------------------------------------------------------------------

@pytest.mark.parametrize("text,exp_cand,exp_rej", [
    ("I say for I say for not 14", 4, 14),
    ("I said four, not fourteen", 4, 14),
    ("Not fourteen, four", 4, 14),
    ("I meant four", 4, 14),
    ("Actually there are four people", 4, 14),
    ("Maine chaar bola tha", 4, 14),
    ("Chaudah nahi chaar", 4, 14),
    ("Do nahi teen", 3, 2),
    ("Sirf chaar log hain", 4, 14),
    ("I said fifteen, not fifty", 15, 50),
    ("Not twenty, two", 2, 20),
])
def test_correction_negation_scope(text, exp_cand, exp_rej):
    res, negated = global_understanding.detect_correction(
        text,
        slots={"pickup": "Chandigarh", "drop": "Delhi"},
        prefs={"passengers": 14, "luggage": 1},
    )
    assert res.detected is True, f"{text!r} not detected as correction"
    assert res.candidate_value == exp_cand, f"{text!r} -> cand={res.candidate_value}"
    # Negated number must NEVER become the candidate replacement!
    assert res.candidate_value not in negated


def test_bag_correction_targets_luggage():
    res, negated = global_understanding.detect_correction(
        "Ek bag nahi do bag",
        slots={"pickup": "Chandigarh", "drop": "Delhi"},
        prefs={"passengers": 2, "luggage": 1},
    )
    assert res.detected is True
    assert res.target_entity == "luggage"
    assert res.candidate_value == 2
    assert res.rejected_value == 1


# -------------------------------------------------------------------------
# 3. Multilingual Number Context (no false positives!)
# -------------------------------------------------------------------------

@pytest.mark.parametrize("text,ask_key,exp_pax", [
    ("do", "passengers", 2),
    ("ek", "passengers", 1),
    ("teen", "passengers", 3),
    ("chaar", "passengers", 4),
    ("दो", "passengers", 2),
    ("चार", "passengers", 4),
    ("14", "passengers", 14),
    ("Do you have an SUV?", "passengers", None),
    ("Sector 14 to Sector 4", "passengers", None),
])
def test_multilingual_bare_numbers_and_guards(text, ask_key, exp_pax):
    ent = _EXT.extract(text, ask_key=ask_key)
    assert ent.passengers == exp_pax, f"{text!r} -> {ent}"


def test_four_people_at_four_pm_separated():
    ent = _EXT.extract("I need a cab for four people at four PM", ask_key="passengers")
    assert ent.passengers == 4
    assert ent.time is not None


# -------------------------------------------------------------------------
# 4. Booking Memory Recall & Question-Time Guard
# -------------------------------------------------------------------------

@pytest.mark.parametrize("question,exp_act,must_contain", [
    ("How many people did I say?", DialogueAct.ASK_PASSENGER_COUNT.value, "4"),
    ("Tell me the number of people you are booking right now", DialogueAct.ASK_PASSENGER_COUNT.value, "4"),
    ("Kitne log select kiye hain?", DialogueAct.ASK_PASSENGER_COUNT.value, "4"),
    ("Maine kitne bag bataye the?", DialogueAct.ASK_LUGGAGE_COUNT.value, "1"),
    ("Where am I going?", DialogueAct.ASK_DESTINATION.value, "Delhi"),
    ("What is my pickup?", DialogueAct.ASK_PICKUP_LOCATION.value, "Chandigarh"),
    ("Have you booked my cab?", DialogueAct.ASK_BOOKING_STATUS.value, "draft"),
    ("Tell me my booking details", DialogueAct.ASK_FOR_SUMMARY.value, "Chandigarh"),
    ("How much would it cost right now?", DialogueAct.ASK_CURRENT_FARE.value, "8253"),
])
def test_booking_memory_recall_does_not_mutate_state(question, exp_act, must_contain):
    analysis = global_understanding.analyze_turn(
        question,
        intent="cab_booking",
        stage="collecting",
        ask_key="time",
        ask_text="Is this for now, or later?",
        slots={"pickup": "Chandigarh", "drop": "Delhi"},
        prefs={"passengers": 4, "luggage": 1},
        quote={"total_inr": 8253},
    )
    assert analysis.is_question is True
    assert exp_act in analysis.dialogue_acts
    assert must_contain.lower() in (analysis.question_reply or "").lower()
    # Question containing "right now" must NOT extract time='now'
    assert _EXT.extract(question, ask_key="time").time is None


# -------------------------------------------------------------------------
# 5. Vehicle Capacity Validation (14 passengers)
# -------------------------------------------------------------------------

def test_fourteen_passengers_never_recommends_single_suv():
    opts = selling.cab_options({"pickup": "Chandigarh", "drop": "Delhi"}, {"passengers": 14, "luggage": 1})
    assert selling.recommended(opts) is None
    verdict = global_understanding.validate_vehicle_capacity(14, 1, opts)
    assert verdict["capacity_ok"] is False
    assert verdict["needs_multiple_vehicles"] is True
    assert verdict["fitting_vehicles"] == []
    assert "multiple vehicles" in verdict["message"].lower()


def test_four_passengers_fits_single_sedan_or_suv():
    opts = selling.cab_options({"pickup": "Chandigarh", "drop": "Delhi"}, {"passengers": 4, "luggage": 1})
    verdict = global_understanding.validate_vehicle_capacity(4, 1, opts)
    assert verdict["capacity_ok"] is True
    assert verdict["needs_multiple_vehicles"] is False
    assert "mini" in verdict["fitting_vehicles"] or "sedan" in verdict["fitting_vehicles"]
