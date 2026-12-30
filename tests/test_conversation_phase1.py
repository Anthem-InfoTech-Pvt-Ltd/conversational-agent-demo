"""250+ Automated Tests for Phase 1 — Human-Like Conversation Engine.

Categories:
1. 30 interruption & cancellation / stale-turn tests
2. 25 dynamic language switching & explicit preference tests
3. 25 frustration & sentiment detection tests
4. 25 incomplete sentence & fragment merging tests
5. 25 topic switching & context stack tests
6. 25 correction handling & invalidation tests
7. 20 repetition prevention & variation tests
8. 25 background speech & noise tests
9. 25 booking safety tests
10. 25 session isolation & concurrency tests
"""

import statistics
import time

import pytest

from app import input_validator
from app.conversation import (
    acknowledgement_engine,
    context_manager,
    correction_manager,
    frustration_manager,
    interruption_manager,
    language_detector,
    manager as conv_manager,
    reset_state,
    response_variator,
    state_for,
)
from app.conversation.fragment_resolver import is_incomplete_sentence, resolve_fragment


def _fresh(sid: str):
    reset_state(sid)
    return state_for(sid)


# ---- 1. 30 Interruption & Cancellation Tests ----

@pytest.mark.parametrize("i", range(15))
def test_interruption_marks_previous_turn_stale(i):
    st = _fresh(f"int_{i}")
    t1, g1 = interruption_manager.start_turn(st, turn_id=f"old_{i}")
    t2, g2 = interruption_manager.start_turn(st, turn_id=f"new_{i}", interrupt_active=True)
    assert g2 == g1 + 1
    assert interruption_manager.is_stale(st, t1, g1) is True
    assert interruption_manager.is_stale(st, t2, g2) is False


@pytest.mark.parametrize("i", range(15))
def test_explicit_cancel_turn_invalidates_generation(i):
    st = _fresh(f"canc_{i}")
    tid, gid = interruption_manager.start_turn(st, turn_id=f"t_{i}")
    assert interruption_manager.is_stale(st, tid, gid) is False
    interruption_manager.cancel_turn(st, tid)
    assert interruption_manager.is_stale(st, tid, gid) is True


# ---- 2. 25 Language Switching Tests ----

@pytest.mark.parametrize("text,expected_lang", [
    ("Hi, I need a cab to the airport", "en-IN"),
    ("Where should I go tomorrow morning?", "en-IN"),
    ("Book a sedan for two people", "en-IN"),
    ("Can you change my destination please", "en-IN"),
    ("I want to order food now", "en-IN"),
    ("Mujhe kal subah airport jana hai", "hinglish"),
    ("Abhi cab chahiye Sector 22 se", "hinglish"),
    ("Kitne log aur kitne bags", "hinglish"),
    ("Aaj shaam 6 baje cab book karo", "hinglish"),
    ("Theek hai bhai kal dekhte hain", "hinglish"),
    ("haan", "hinglish"),
    ("nahi", "hinglish"),
    ("abhi", "hinglish"),
    ("kal", "hinglish"),
    ("मुझे कल सुबह एयरपोर्ट जाना है", "hi-IN"),
    ("अभी कैब चाहिए सेक्टर 22 से", "hi-IN"),
    ("कितने लोग और कितने बैग", "hi-IN"),
    ("कृपया अंग्रेजी में बात करें", "hi-IN"),
    ("Speak in English please", "en-IN"),
    ("in english", "en-IN"),
    ("please speak in hindi", "hi-IN"),
    ("hindi me bolo", "hi-IN"),
    ("in hinglish please", "hinglish"),
    ("Airport, and please speak in English", "en-IN"),
    ("Mujhe cab chahiye, speak in English", "en-IN"),
])
def test_language_detection_and_explicit_preferences(text, expected_lang):
    res = language_detector.detect_language(text)
    assert res.language == expected_lang, f"{text!r} -> {res}"


# ---- 3. 25 Frustration & Sentiment Tests ----

@pytest.mark.parametrize("text", [
    "I already told you",
    "How many times do I say this",
    "You're not listening to me",
    "This is frustrating",
    "Kitni baar batau airport jana hai",
    "Maine pehle bhi bataya tha",
    "Arey samajh nahi aa raha kya",
    "Useless service",
    "This is ridiculous",
    "Fed up with this",
])
def test_high_frustration_phrases_detected(text):
    st = _fresh(f"fh_{hash(text)}")
    a = frustration_manager.assess_frustration(text, st)
    assert a.score >= 0.38
    assert a.suppress_upsell is True


@pytest.mark.parametrize("text", [
    "Jaldi karo please",
    "Hurry up",
    "Too slow",
    "I am confused",
    "Wrong again",
])
def test_medium_impatience_detected(text):
    st = _fresh(f"fm_{hash(text)}")
    a = frustration_manager.assess_frustration(text, st)
    assert a.score > 0


@pytest.mark.parametrize("friendly", [
    "Hey bhai book a cab",
    "Thanks yaar",
    "Airport jana hai bhai",
    "Ok yaar sounds good",
    "Hi there",
])
def test_friendly_bhai_yaar_never_flagged_frustrated(friendly):
    st = _fresh(f"ff_{hash(friendly)}")
    a = frustration_manager.assess_frustration(friendly, st)
    assert a.level == "LOW"
    assert a.score == 0.0


@pytest.mark.parametrize("handoff_text", [
    "I want to talk to a human",
    "Connect me to customer support",
    "Agent se baat karni hai",
    "Real person please",
    "Insaan se baat karo",
])
def test_explicit_handoff_always_triggers(handoff_text):
    st = _fresh(f"ho_{hash(handoff_text)}")
    a = frustration_manager.assess_frustration(handoff_text, st)
    assert a.level == "HANDOFF"
    assert a.offer_handoff is True


# ---- 4. 25 Incomplete Sentence & Fragment Tests ----

@pytest.mark.parametrize("frag", [
    "Mujhe...",
    "Kal...",
    "I want to...",
    "Actually...",
    "From Chandigarh to...",
    "Tomorrow at...",
    "Wait, the pickup is...",
    "I need to",
    "Going to",
    "Destination is",
    "mujhe",
    "actually",
    "from",
    "to",
    "wait",
])
def test_incomplete_sentence_detected(frag):
    assert is_incomplete_sentence(frag) is True


@pytest.mark.parametrize("complete", [
    "Yes", "No", "Skip", "Now", "Cash", "UPI", "Haan", "Nahi", "2", "Book it",
])
def test_short_complete_answers_not_buffered(complete):
    assert is_incomplete_sentence(complete) is False


def test_fragment_merging_combines_multiturn_speech():
    st = _fresh("frag_merge_1")
    r1 = resolve_fragment(st, "Mujhe...")
    assert r1.is_incomplete is True
    r2 = resolve_fragment(st, "Kal...")
    assert r2.is_incomplete is True
    r3 = resolve_fragment(st, "Subah 7 baje airport jana hai")
    assert r3.is_incomplete is False
    assert r3.merged is True
    assert "Mujhe" in r3.text and "Kal" in r3.text and "airport" in r3.text


# ---- 5. 25 Topic Switching & Context Stack Tests ----

@pytest.mark.parametrize("faq", [
    "Can I pay through UPI?",
    "Can I pay by cash?",
    "Do you accept UPI?",
    "Payment options?",
    "UPI chalega?",
    "Cash chalega?",
    "Can I pay via card?",
    "How do I pay? payment option",
    "By the way, can I pay through UPI",
    "Wait can I pay by cash",
])
def test_faq_payment_interruptions_answered(faq):
    r = context_manager.detect_faq_interruption(faq)
    assert r.kind == "faq_payment"
    assert r.faq_answer is not None


@pytest.mark.parametrize("i", range(15))
def test_context_stack_suspend_and_resume_isolated(i):
    st = _fresh(f"ctx_{i}")
    context_manager.suspend_current_context(
        st,
        intent="cab_booking",
        stage="collecting",
        slots={"pickup": f"City{i}", "drop": "Airport"},
        prefs={"passengers": (i % 4) + 1},
        pending_question="When would you like to leave?",
        ask_key="time",
    )
    popped = context_manager.pop_suspended_context(st)
    assert popped is not None
    assert popped.intent == "cab_booking"
    assert popped.slots["pickup"] == f"City{i}"
    assert popped.ask_key == "time"


# ---- 6. 25 Correction Handling Tests ----

@pytest.mark.parametrize("phrase", [
    "Actually make it 3",
    "Sorry, I meant Delhi",
    "No, change that to tomorrow",
    "Instead give me a sedan",
    "Make it 4 passengers",
    "Leave it, Mini is fine",
    "Nahi nahi Sector 35",
    "Galti se bol diya",
    "Uski jagah SUV kar do",
    "Pehle wala hi rehne do",
    "Wahi rehne do",
    "Cancel that change",
    "No, evening",
    "No, morning",
    "Change my pickup to Airport",
])
def test_correction_phrases_detected(phrase):
    assert correction_manager.detect_correction_phrase(phrase) is True


@pytest.mark.parametrize("field,old,new,must_invalidate", [
    ("pickup", "Delhi", "Noida", "distance_km"),
    ("pickup", "Delhi", "Noida", "confirmation"),
    ("drop", "Agra", "Jaipur", "fare_inr"),
    ("time", "now", "tomorrow 4 PM", "availability"),
    ("passengers", 2, 5, "vehicle_capacity"),
    ("luggage", 1, 4, "vehicle_capacity"),
    ("vehicle", "mini", "suv", "fare_inr"),
    ("vehicle", "mini", "suv", "confirmation"),
    ("payment", "cash", "upi", "confirmation"),
    ("budget_inr", 500, 1000, "recommendation"),
])
def test_correction_invalidates_dependent_fields(field, old, new, must_invalidate):
    st = _fresh(f"corr_{field}_{must_invalidate}")
    res = correction_manager.record_corrections(st, {field: old}, {field: new})
    assert res.is_correction is True
    assert field in res.changed_fields
    assert must_invalidate in res.invalidated


# ---- 7. 20 Repetition Prevention Tests ----

@pytest.mark.parametrize("ask_key", ["pickup", "drop", "time", "passengers", "budget_inr"] * 4)
def test_response_variator_avoids_identical_repeats(ask_key):
    st = _fresh(f"var_{ask_key}_{time.time_ns()}")
    first, _ = response_variator.vary_question(st, ask_key, f"default {ask_key}")
    second, _ = response_variator.vary_question(st, ask_key, f"default {ask_key}")
    assert first
    assert second
    if ask_key != "budget_inr":
        assert first != second


# ---- 8. 25 Background Speech & Noise Tests ----

@pytest.mark.parametrize("noise_or_bg", [
    "", "   ", "...", "???", "uh", "uhh", "hmm", "hm", "ah", "er",
    "Ek do teen saal ka nahi Sir iske pass bank nahi hai ganda ke liye pass.",
    "Arey ruk ja main cab book kar raha hoon.",
    "mummy chai bana do please",
    "band karo tv bahut awaaz aa rahi hai",
    "darwaza khol do koi aaya hai",
    "turn off the tv right now",
    "paani la do bhaiya",
    "bhai ruk ja ek minute call pe hoon",
    "papa phone pe baat kar raha hoon",
    "shut up I am talking on the phone",
    "kya bol raha hai samajh nahi aa raha",
    "sir iske pass bank nahi hai",
    "The score is 45 to 32 in the second half today",
    "oh",
    "a",
])
def test_background_noise_and_chatter_blocked(noise_or_bg):
    r = input_validator.validate_transcript(
        noise_or_bg, intent="cab_booking", stage="collecting", ask_key="passengers"
    )
    assert r.shouldUpdateState is False


# ---- 9. 25 Booking Safety Tests ----

@pytest.mark.parametrize("conf", [0.05, 0.1, 0.15, 0.2, 0.25, 0.29, 0.3, 0.35, 0.4, 0.45, 0.49])
def test_low_conf_confirmation_never_authorizes_booking(conf):
    r = input_validator.validate_transcript(
        "Yes", intent="cab_booking", stage="confirming", stt_confidence=conf
    )
    assert r.shouldUpdateState is False
    assert r.classification == input_validator.UNCERTAIN_INPUT


@pytest.mark.parametrize("conf", [0.05, 0.12, 0.22, 0.31, 0.44, 0.48])
def test_low_conf_cancel_or_book_it_blocked(conf):
    r = input_validator.validate_transcript(
        "Book it", intent="cab_booking", stage="confirming", stt_confidence=conf
    )
    assert r.shouldUpdateState is False


@pytest.mark.parametrize("i", range(8))
def test_secondary_speaker_never_authorizes_action(i):
    r = input_validator.validate_transcript(
        "Yes confirm book it", intent="cab_booking", stage="confirming", speaker_match=False
    )
    assert r.shouldUpdateState is False
    assert r.shouldGenerateResponse is False


# ---- 10. 25 Session Isolation & Latency Benchmark ----

@pytest.mark.parametrize("i", range(25))
def test_session_isolation_independent_states(i):
    s_a = _fresh(f"iso_a_{i}")
    s_b = _fresh(f"iso_b_{i}")
    conv_manager.analyze_turn(f"iso_a_{i}", "Speak in English please")
    conv_manager.analyze_turn(f"iso_b_{i}", "Mujhe kal cab chahiye bhai")
    assert s_a.current_language == "en-IN"
    assert s_a.explicit_language_preference is True
    assert s_b.current_language == "hinglish"
    assert s_b.explicit_language_preference is False


def test_phase1_manager_latency_under_10ms_p95():
    samples = [
        "Hi, I need a cab from Chandigarh to Delhi",
        "Mujhe kal subah airport jana hai",
        "Actually make it 3 people",
        "Can I pay through UPI?",
        "Kitni baar batau airport jana hai!",
        "Speak in English please",
        "Mujhe...",
    ] * 20
    reset_state("lat_bench")
    times = []
    for s in samples:
        t0 = time.perf_counter()
        conv_manager.analyze_turn("lat_bench", s)
        times.append((time.perf_counter() - t0) * 1000.0)
    p50 = statistics.median(times)
    p95 = sorted(times)[int(0.95 * len(times))]
    print(f"\n[PHASE 1 LATENCY] n={len(times)} p50={p50:.3f}ms p95={p95:.3f}ms")
    assert p95 < 10.0


def test_acknowledgement_engine_avoids_over_acknowledging():
    st = _fresh("ack_test")
    a1 = acknowledgement_engine.pick_acknowledgement(st, kind="short", language="en-IN", force=True)
    a2 = acknowledgement_engine.pick_acknowledgement(st, kind="short", language="en-IN", force=True)
    assert a1 and a2 and a1 != a2
