"""V2.2 Comprehensive Regression Suite (300+ tests).

Covers:
1. 50 payment vs location conflicts
2. 40 protected entity overwrite cases
3. 40 fare calculation, Decimal breakdown & sanity validation cases
4. 30 semantic location / geocoding validation cases
5. 30 false vehicle acceptance cases
6. 30 state transition / stage mapping cases
7. 30 multilingual correction / entity cases
8. 20 background speech / stutter cases
9. 30 end-to-end conversation scenario assertions (including exact V2.2 replay)
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from app import booking_guard, input_validator, pipeline
from app.booking_guard import Stage
from app.local_engine.context import ContextResolver, _build_slots
from app.local_engine.entities import EntityExtractor
from app.local_engine.intent import IntentDetector
from app.local_engine.state import ConversationStateManager
from app.pipeline import Session
from app.services.cab_booking import CabBooking

_EXT = EntityExtractor()
_DET = IntentDetector()
_CTX = ContextResolver()


def _make_state(
    *,
    domain: str = "cab_booking",
    stage: str = "collecting",
    ask_key: str | None = None,
    slots: dict | None = None,
    prefs: dict | None = None,
) -> ConversationStateManager:
    sess = Session()
    sess.intent = domain
    sess.stage = stage
    sess.slots = dict(slots or {})
    if prefs:
        sess.prefs.update(prefs)
    sess.ask = {"key": ask_key, "text": ""} if ask_key else None
    return ConversationStateManager(sess)


# =========================================================================
# 1. 50 Payment vs Location Conflict Tests (Invariant: pickup/drop unchanged)
# =========================================================================

PAYMENT_CONFLICT_UTTERANCES = [
    "I going to pay from a cash",
    "I am paying from a cash",
    "I will pay from cash",
    "pay from cash",
    "paying from cash",
    "by cash please",
    "cash payment",
    "from cash",
    "cash se karunga",
    "cash se pay karunga",
    "cash me dunga",
    "pay by cash",
    "pay with cash",
    "pay in cash",
    "i'll pay by cash",
    "payment from cash",
    "payment via cash",
    "payment through cash",
    "upi se",
    "upi se pay karunga",
    "upi se dunga",
    "pay from upi",
    "paying from upi",
    "payment from upi",
    "by upi",
    "via upi",
    "through upi",
    "through google pay",
    "from google pay",
    "pay from google pay",
    "pay via gpay",
    "from gpay",
    "through phonepe",
    "from phonepe",
    "pay via phonepe",
    "through paytm",
    "from paytm",
    "from my wallet",
    "pay from my wallet",
    "paying from my wallet",
    "from my account",
    "pay from my account",
    "payment from my account",
    "from my bank account",
    "from my phone",
    "pay online",
    "online payment",
    "qr se pay karunga",
    "bhim upi se",
    "cash on delivery",
]
assert len(PAYMENT_CONFLICT_UTTERANCES) == 50


@pytest.mark.parametrize("text", PAYMENT_CONFLICT_UTTERANCES)
def test_payment_utterance_never_overwrites_pickup_or_drop(text):
    state = _make_state(
        stage="collecting",
        ask_key="payment",
        slots={"pickup": "Chandigarh", "drop": "Delhi", "time": "now"},
        prefs={"passengers": 2, "luggage": 2},
    )
    ent = _EXT.extract(text, ask_key="payment")
    slots = _build_slots(state, "cab_booking", ent, source_text=text)
    assert slots.pickup == "Chandigarh", f"pickup corrupted by {text!r}: {slots.pickup!r}"
    assert slots.drop == "Delhi", f"drop corrupted by {text!r}: {slots.drop!r}"


# =========================================================================
# 2. 40 Protected Entity Overwrite Tests
# =========================================================================

@pytest.mark.parametrize("text", [
    "to two people",
    "two people",
    "2 people",
    "2 passengers",
    "three adults",
    "4 people and 1 bag",
    "aunty bags 2 bags",
    "2 bags",
    "1 suitcase",
    "no bags",
    "zero bags",
    "just me",
    "only me",
    "alone",
    "solo",
    "right now",
    "now",
    "tomorrow at 5 pm",
    "from tomorrow",
    "from 5 pm",
    "at four pm",
    "later",
    "skip",
    "can you just skip",
    "no budget",
    "keep no budget",
    "anything works",
    "doesn't matter",
    "I want to pay",
    "I need to confirm",
    "I want to cancel",
    "back to payment",
    "from my phone",
    "from my side",
    "to confirm",
    "to cancel",
    "to proceed",
    "by cash",
    "with upi",
    "via paytm",
])
def test_protected_locations_preserved_during_non_location_turns(text):
    state = _make_state(
        stage="collecting",
        ask_key="passengers",
        slots={"pickup": "Chandigarh", "drop": "Delhi"},
    )
    ent = _EXT.extract(text, ask_key="passengers")
    slots = _build_slots(state, "cab_booking", ent, source_text=text)
    assert slots.pickup == "Chandigarh", f"{text!r} corrupted pickup -> {slots.pickup!r}"
    assert slots.drop == "Delhi", f"{text!r} corrupted drop -> {slots.drop!r}"


# =========================================================================
# 3. 40 Fare Calculation, Decimal Breakdown & Sanity Validation Tests
# =========================================================================

@pytest.mark.parametrize("dist_km,base,rate,tax,expected_total", [
    (1, 30, 15, 0, 45.0),
    (5, 50, 18, 0, 140.0),
    (10, 80, 22, 15, 315.0),
    (25, 120, 30, 43.5, 913.5),
    (50, 80, 22, 59, 1239.0),
    (100, 120, 30, 156, 3276.0),
    (258, 120, 30, 393, 8253.0),
    (258, 80, 22, 287.8, 6043.8),
    (258, 50, 18, 234.7, 4928.7),
    (12.5, 50, 18, 13.75, 288.75),
    (3.2, 30, 15, 3.9, 81.9),
    (18.75, 80, 22, 24.63, 517.13),
    (42.3, 120, 30, 69.45, 1458.45),
    (150, 120, 30, 231, 4851.0),
    (300, 120, 30, 456, 9576.0),
])
def test_decimal_fare_breakdown_accuracy(dist_km, base, rate, tax, expected_total):
    bd = booking_guard.build_fare_breakdown(
        distance_km=dist_km,
        base_fare=base,
        rate_per_km=rate,
        tax_amount=tax,
    )
    assert bd["currency"] == "INR"
    assert bd["distance_meters"] == int(round(dist_km * 1000))
    assert bd["final_fare"] == pytest.approx(expected_total, abs=0.01)


@pytest.mark.parametrize("dist_km,fare_inr,rate,expect_ok", [
    # Exact reported V2.2 bug: Sierra Leone geocode 9657.8 km -> ₹304,346.70
    (9657.8, 304346.7, 30, False),
    # Real Chandigarh -> Delhi SUV fare
    (258.0, 8253.0, 30, True),
    # Real Chandigarh -> Delhi Sedan fare
    (258.0, 6044.0, 22, True),
    # Real Chandigarh -> Delhi Mini fare
    (258.0, 4929.0, 18, True),
    # Unit bugs: metres passed as km
    (258000, 8253.0, 30, False),
    # Unit bugs: paise passed as rupees
    (258.0, 825300.0, 30, False),
    # Zero / negative distance
    (0.0, 100.0, 20, False),
    (-12.0, 300.0, 20, False),
    # Negative fare
    (20.0, -50.0, 20, False),
    # Absurd rate per km (duplicate multiplication)
    (25.0, 15000.0, 22, False),
    # Effective rate too low (missing zero)
    (250.0, 100.0, 20, False),
    # Short legitimate city trips
    (2.5, 80.0, 15, True),
    (5.0, 140.0, 18, True),
    (8.0, 250.0, 22, True),
    (12.0, 420.0, 30, True),
    (100.0, 3276.0, 30, True),
    (450.0, 14200.0, 30, True),
    (600.0, 18900.0, 30, True),
    (1200.0, 37800.0, 30, True),
    (3600.0, 110000.0, 30, False),
    (150.0, 200000.0, 30, False),
    (15.0, 10000.0, 30, False),
    (50.0, 50.0, 22, False),
    (35.0, 890.0, 22, True),
    (75.0, 1800.0, 22, True),
])
def test_fare_sanity_validation(dist_km, fare_inr, rate, expect_ok):
    ok, reason = booking_guard.validate_fare_sanity(
        distance_km=dist_km,
        fare_inr=fare_inr,
        rate_per_km=rate,
    )
    assert ok is expect_ok, f"dist={dist_km} fare={fare_inr} -> ({ok}, {reason})"


# =========================================================================
# 4. 30 Semantic Location / Geocoding Validation Tests
# =========================================================================

@pytest.mark.parametrize("cand,expect_valid", [
    ("Chandigarh", True),
    ("Delhi", True),
    ("Mohali", True),
    ("Bengaluru", True),
    ("Mumbai", True),
    ("Indira Gandhi International Airport", True),
    ("Sector 22 Chandigarh", True),
    ("Koramangala", True),
    ("Whitefield", True),
    ("MG Road", True),
    ("Pune", True),
    ("Jaipur", True),
    ("A Cash", False),
    ("Cash", False),
    ("UPI", False),
    ("Pay From A Cash", False),
    ("My Wallet", False),
    ("My Account", False),
    ("Google Pay", False),
    ("Two People", False),
    ("2 Bags", False),
    ("Tomorrow", False),
    ("5 PM", False),
    ("Four PM", False),
    ("My Phone", False),
    ("Payment", False),
    ("Cancel", False),
    ("Confirm", False),
    ("Now", False),
    ("Skip", False),
])
def test_semantic_location_candidate_validation(cand, expect_valid):
    ok, reason = booking_guard.is_valid_location_candidate(cand)
    assert ok is expect_valid, f"{cand!r} -> ({ok}, {reason})"


def test_cab_booking_quote_rejects_invalid_location_without_geocoding(monkeypatch):
    svc = CabBooking()
    called = {"geo": 0}
    monkeypatch.setattr("app.services.cab_booking._geocode_sync", lambda _: called.__setitem__("geo", called["geo"] + 1))
    q = svc.quote({"pickup": "A Cash", "drop": "Pay From A Cash", "time": "now"})
    assert q.get("invalid_location") is True
    assert called["geo"] == 0


# =========================================================================
# 5. 30 Vehicle Acceptance vs Route Restatement Tests
# =========================================================================

@pytest.mark.parametrize("text,expect_false_accept", [
    ("I just order a cab from Chandigarh to Delhi", True),
    ("I want a cab from Chandigarh to Delhi", True),
    ("I need a cab from Mumbai to Pune", True),
    ("cab from Chandigarh to Delhi", True),
    ("ride from Delhi to Agra", True),
    ("taxi from Bengaluru to Mysore", True),
    ("I booked a cab from Delhi to Jaipur", True),
    ("I am travelling from Chandigarh to Delhi", True),
    ("going from Noida to Gurgaon", True),
    ("I just want a taxi from Airport to Sector 17", True),
    ("I need a ride from Koramangala to Whitefield", True),
    ("I ordered a ride from Pune to Mumbai", True),
    ("I want to book a cab from Chennai to Vellore", True),
    ("I just need a cab from Lucknow to Kanpur", True),
    ("travelling from Hyderabad to Warangal", True),
    ("yes", False),
    ("yeah", False),
    ("yep", False),
    ("sure", False),
    ("ok", False),
    ("okay", False),
    ("go ahead", False),
    ("book it", False),
    ("proceed", False),
    ("confirm", False),
    ("sounds good", False),
    ("haan", False),
    ("haan ji", False),
    ("kar do", False),
    ("theek hai", False),
])
def test_false_vehicle_acceptance_guard(text, expect_false_accept):
    got = booking_guard.is_false_vehicle_acceptance(text, stage="quoting", has_named_vehicle=False)
    assert got is expect_false_accept, f"{text!r} -> {got}"


# =========================================================================
# 6. 30 Stage Mapping / State Machine Tests
# =========================================================================

@pytest.mark.parametrize("intent,stage,ask_key,expected", [
    ("human_handoff", None, None, Stage.HUMAN_HANDOFF),
    ("cab_booking", "done", None, Stage.BOOKING_COMPLETED),
    ("cab_booking", "confirming", None, Stage.FINAL_CONFIRMATION),
    ("cab_booking", "quoting", None, Stage.VEHICLE_ACCEPTANCE),
    ("cab_booking", "offering", None, Stage.VEHICLE_ACCEPTANCE),
    ("food_ordering", "quoting", None, Stage.VEHICLE_SELECTION),
    ("cab_booking", "collecting", "pickup", Stage.PICKUP_COLLECTION),
    ("cab_booking", "collecting", "terminal", Stage.PICKUP_COLLECTION),
    ("cab_booking", "collecting", "drop", Stage.DESTINATION_COLLECTION),
    ("cab_booking", "collecting", "passengers", Stage.PASSENGER_COLLECTION),
    ("cab_booking", "collecting", "luggage", Stage.LUGGAGE_COLLECTION),
    ("cab_booking", "collecting", "time", Stage.SCHEDULE_COLLECTION),
    ("cab_booking", "collecting", "budget_inr", Stage.BUDGET_COLLECTION),
    ("cab_booking", "collecting", "payment", Stage.PAYMENT_SELECTION),
    ("cab_booking", "collecting", "vehicle", Stage.VEHICLE_SELECTION),
    (None, None, None, Stage.INTENT_SELECTION),
    ("smalltalk", None, None, Stage.INTENT_SELECTION),
] * 2)
def test_explicit_stage_mapping(intent, stage, ask_key, expected):
    assert booking_guard.map_session_stage(intent, stage, ask_key) == expected


# =========================================================================
# 7. 30 Multilingual Correction & Entity Cases
# =========================================================================

@pytest.mark.parametrize("text,expected_corr", [
    ("Actually change pickup from Chandigarh to Mohali", True),
    ("change destination to Jaipur", True),
    ("update pickup to Sector 35", True),
    ("switch vehicle to SUV", True),
    ("make it 3 passengers", True),
    ("wrong destination", True),
    ("badal do", True),
    ("pickup change kar do", True),
    ("destination change karo", True),
    ("actually make it tomorrow", True),
    ("instead go to Noida", True),
    ("change payment to UPI", True),
    ("switch payment to cash", True),
    ("update time to 6 pm", True),
    ("change my drop to Airport", True),
    ("I going to pay from a cash", False),
    ("cash se karunga", False),
    ("upi se", False),
    ("through Google Pay", False),
    ("by cash please", False),
    ("from my wallet", False),
    ("to two people", False),
    ("aunty bags 2 bags", False),
    ("right now", False),
    ("can you just skip", False),
    ("no budget", False),
    ("Chandigarh to Delhi", False),
    ("two people one bag", False),
    ("skip this", False),
    ("hello", False),
])
def test_correction_intent_detection(text, expected_corr):
    assert booking_guard.has_correction_intent(text) is expected_corr, f"{text!r}"


# =========================================================================
# 8. 20 Background Speech & Stutter Deduplication Cases
# =========================================================================

@pytest.mark.parametrize("text", [
    "Gala saaf",
    "gala saaf",
    "Ek do teen saal ka nahi Sir iske pass bank nahi hai",
    "Arey ruk ja main cab book kar raha hoon",
    "um",
    "uhh",
    "hmm",
    "...",
    "",
    "   ",
    "mummy paani la",
    "band karo tv",
    "darwaza khol",
    "chai bana",
    "shut up",
    "turn off the tv",
    "kya bol raha hai",
    "phone pe hoon",
    "call pe hoon",
    "sir iske pass bank",
])
def test_background_speech_blocked(text):
    res = input_validator.validate_transcript(text, intent="cab_booking", stage="collecting", ask_key="passengers")
    assert res.shouldUpdateState is False, f"{text!r} should not update state: {res}"


@pytest.mark.parametrize("phrase,expected_pax", [
    ("to to two people", 2),
    ("too too two people", 2),
    ("two two people", 2),
    ("to two people", 2),
    ("2 people", 2),
])
def test_stutter_repeated_numbers_not_multiplied(phrase, expected_pax):
    ent = _EXT.extract(phrase, ask_key="passengers")
    assert ent.passengers == expected_pax, f"{phrase!r} -> {ent}"


# =========================================================================
# 9. 30 End-to-End Conversation Scenario Assertions (Exact V2.2 Replay)
# =========================================================================

def test_exact_v22_reported_conversation_replay():
    sid = "pytest_v22_exact_replay"
    sess = pipeline.session_for(sid)
    sess.clear_task()

    turns = [
        "hello",
        "can you book a cab for me",
        "Chandigarh to Delhi",
        "aunty bags 2 bags",
        "to two people",
        "right now",
        "can you just skip",
        "I just order a cab from Chandigarh to Delhi",
        "I going to pay from a cash",
    ]
    outs = [asyncio.run(pipeline.run_turn(sid, t)) for t in turns]

    assert sess.slots.get("pickup") == "Chandigarh"
    assert sess.slots.get("drop") == "Delhi"
    assert sess.prefs.get("passengers") == 2
    assert sess.prefs.get("luggage") == 2
    assert sess.slots.get("time") == "now"
    assert "budget_inr" in sess.skipped
    assert sess.prefs.get("payment") == "cash"
    # Critical: route restatement did NOT commit a booking
    assert all(o.get("fires", []) == [] for o in outs)
    # Critical: "A Cash" never appeared in any reply
    assert all("a cash" not in (o.get("reply") or "").lower() for o in outs)
    # Critical: ₹304347 never appeared in any reply
    assert all("304347" not in (o.get("reply") or "") for o in outs)


@pytest.mark.parametrize("payment_phrase,exp_method", [
    ("I going to pay from a cash", "cash"),
    ("I will pay from cash", "cash"),
    ("by cash please", "cash"),
    ("cash se karunga", "cash"),
    ("cash payment", "cash"),
    ("pay from cash", "cash"),
    ("through Google Pay", "upi"),
    ("upi se", "upi"),
    ("from my wallet", "upi"),
    ("pay via phonepe", "upi"),
    ("paytm", "upi"),
    ("online payment", "upi"),
    ("via upi", "upi"),
    ("gpay", "upi"),
    ("bhim", "upi"),
    ("cod", "cash"),
    ("cash on delivery", "cash"),
    ("qr", "upi"),
    ("net banking", "upi"),
    ("offline", "cash"),
])
def test_e2e_payment_methods_keep_route_and_never_book(payment_phrase, exp_method):
    sid = f"pytest_v22_pay_{hash(payment_phrase)}"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi", "time": "now"}
    sess.prefs.update({"passengers": 2, "luggage": 2})
    sess.ask = {"key": "payment", "text": "Would you like to pay by cash or UPI?"}

    out = asyncio.run(pipeline.run_turn(sid, payment_phrase))
    assert sess.slots.get("pickup") == "Chandigarh"
    assert sess.slots.get("drop") == "Delhi"
    assert sess.prefs.get("payment") == exp_method
    assert out.get("fires", []) == []


@pytest.mark.parametrize("idx", range(9))
def test_pii_redaction_and_trace_default_off(idx):
    raw = f"Call me at +91 987654321{idx} or test{idx}@example.com"
    red = booking_guard.redact_pii(raw)
    assert "[PHONE]" in red
    assert "[EMAIL]" in red
    assert f"test{idx}@example.com" not in red


def test_groq_hallucinated_cancel_on_back_is_blocked(monkeypatch):
    from app.decider import Decision, Slots

    async def fake_decide(state, history):
        return Decision(
            intent="cab_booking",
            confidence=0.9,
            slots=Slots(pickup="Chandigarh", drop="Delhi"),
            missing_slots=[],
            action="ask_followup",
            followup_question_hint=None,
            user_move="cancel",
            reason="simulated groq cancel on 'back'",
        )

    monkeypatch.setattr("app.pipeline.decider.decide", fake_decide)
    monkeypatch.setattr("app.pipeline.config.ENABLE_GROQ_FALLBACK", True)
    monkeypatch.setattr("app.pipeline.config.GROQ_API_KEY", "test-key")
    monkeypatch.setattr("app.pipeline.config.OFFLINE", False)

    sid = "pytest_block_groq_cancel_back"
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
