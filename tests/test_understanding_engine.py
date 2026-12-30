"""Comprehensive Generalized Understanding Engine Regression Suite.

Tests:
- Phonetic & STT corruption generalization (zero hardcoded typo lists)
- Semantic passenger & luggage arithmetic (EN / HI / Hinglish)
- Context-sensitive word safety ("to", "for", "back", "bed", "Sector 22 to 35")
- Negations, corrections, & uncertainty clarifications
- Multi-alternative STT scoring
- Entity-level confidence (missing confidence never treated as 100%)
- Performance benchmark (<20ms P95 target)
"""

import statistics
import time

import pytest

from app.understanding import (
    RecognitionAlternative,
    UnderstandingContext,
    interpret,
)
from app.understanding.phonetic_resolver import match_number_token, phonetic_key


def _ctx(
    text: str,
    *,
    expected=("passengers", "luggage"),
    input_mode="voice",
    language="en-IN",
    stt_confidence=None,
    alts=(),
    known=None,
) -> UnderstandingContext:
    return UnderstandingContext(
        active_intent="cab_booking",
        previous_question="How many passengers and bags?",
        expected_entities=expected,
        known_entities=known or {},
        stage="collecting",
        input_mode=input_mode,
        language=language,
        raw_transcript=text,
        stt_confidence=stt_confidence,
        alternatives=tuple(alts),
    )


# ---- 1. Mandatory STT Corruption Cases ----

@pytest.mark.parametrize("phrase,exp_pax,exp_bag", [
    ("to people to back", 2, 2),
    ("two people to bag", 2, 2),
    ("to bed two people", 2, 2),
    ("too people too bags", 2, 2),
    ("2 people to beg", 2, 2),
    ("one passenger won back", 1, 1),
    ("for people two bags", 4, 2),
    ("to passengers", 2, None),
    ("too passengers", 2, None),
    ("for passengers", 4, None),
    ("won back", None, 1),
    ("tu people tu bag", 2, 2),
    ("2 people 2 bages", 2, 2),
])
def test_stt_corruption_generalized_with_clarification(phrase, exp_pax, exp_bag):
    res = interpret(_ctx(phrase))
    if exp_pax is not None:
        assert res.entities["passengers"].value == exp_pax, f"{phrase!r} -> {res.entities}"
    if exp_bag is not None:
        assert res.entities["luggage"].value == exp_bag, f"{phrase!r} -> {res.entities}"
    # Phonetic-inferred entities must trigger clarification instead of blind commit
    assert res.possible_stt_error is True
    assert res.requires_clarification is True
    assert res.clarification_question


# ---- 2. Semantic Passenger & Luggage Arithmetic (EN / HI / Hinglish) ----

@pytest.mark.parametrize("phrase,exp_pax", [
    ("just me", 1),
    ("only me", 1),
    ("solo", 1),
    ("alone", 1),
    ("akela", 1),
    ("me and my wife", 2),
    ("me and my husband", 2),
    ("me and my girlfriend", 2),
    ("main aur meri girlfriend", 2),
    ("hum dono", 2),
    ("we both", 2),
    ("both of us", 2),
    ("me and my two friends", 3),
    ("my parents and I", 3),
    ("main aur mere mummy papa", 3),
    ("mere saath teen aur log hain", 4),
    ("main, meri wife aur mere do bachhe", 4),
    ("my wife and I with two children", 4),
    ("two adults and three children", 5),
    ("do bade aur do bachhe", 4),
    ("three people including me", 3),
    ("teen log including me", 3),
    ("three people apart from me", 4),
    ("hum total teen log hain", 3),
    ("we are four including two children", 4),
    ("chaar log hain do bag hain", 4),
])
def test_semantic_passenger_arithmetic(phrase, exp_pax):
    res = interpret(_ctx(phrase, input_mode="text"))
    assert "passengers" in res.entities, f"Missing pax for {phrase!r}: {res}"
    assert res.entities["passengers"].value == exp_pax, f"{phrase!r} -> {res.entities['passengers']}"


@pytest.mark.parametrize("phrase,exp_bags", [
    ("no luggage", 0),
    ("no bags", 0),
    ("zero bags", 0),
    ("saman nahi hai", 0),
    ("koi bag nahi", 0),
    ("one suitcase and two backpacks", 3),
    ("two suitcases and one bag", 3),
    ("ek bag aur do backpack", 3),
    ("only one small bag", 1),
    ("sirf ek chhota backpack hai", 1),
    ("chaar log hain do bag hain", 2),
    ("two bags, not two passengers", 2),
])
def test_semantic_luggage_understanding(phrase, exp_bags):
    res = interpret(_ctx(phrase, input_mode="text"))
    assert "luggage" in res.entities, f"Missing luggage for {phrase!r}: {res}"
    assert res.entities["luggage"].value == exp_bags


# ---- 3. Context-Sensitive Word Safety (NEGATIVE tests!) ----

@pytest.mark.parametrize("phrase", [
    "Chandigarh to Delhi",
    "Sector 22 to Sector 35",
    "Sector 22 se Sector 35 jaana hai",
    "book for tomorrow",
    "I am going back home",
    "I want to go to bed",
    "I need a cab for my friend",
    "wait, I am talking to someone else",
])
def test_context_safe_no_false_numbers(phrase):
    res = interpret(_ctx(phrase, expected=("pickup", "drop"), input_mode="text"))
    assert "passengers" not in res.entities, f"False pax in {phrase!r}: {res.entities}"
    assert "luggage" not in res.entities, f"False luggage in {phrase!r}: {res.entities}"


# ---- 4. Negations & Ambiguity Clarifications ----

@pytest.mark.parametrize("phrase,exp_pax", [
    ("not four, only two", 2),
    ("not two, three", 3),
    ("nahi chaar, sirf do", 2),
])
def test_negation_corrections(phrase, exp_pax):
    res = interpret(_ctx(phrase, input_mode="text"))
    assert res.entities["passengers"].value == exp_pax


@pytest.mark.parametrize("ambig", [
    "maybe three or four people",
    "hum teen ya chaar honge",
    "my family is coming",
    "my whole family",
    "poora parivar",
    "a few bags",
    "some bags",
    "thoda samaan",
])
def test_ambiguous_inputs_trigger_clarification(ambig):
    res = interpret(_ctx(ambig, input_mode="text"))
    assert res.requires_clarification is True
    assert res.clarification_question


# ---- 5. Multi-Alternative STT Selection ----

def test_picks_semantically_cleaner_recognition_alternative():
    res = interpret(
        _ctx(
            "to people to back",
            stt_confidence=0.61,
            alts=[
                RecognitionAlternative("two people two bags", 0.55),
            ],
        )
    )
    assert res.chosen_transcript == "two people two bags"
    assert res.entities["passengers"].value == 2
    assert res.entities["passengers"].status == "RELIABLE"
    assert res.entities["luggage"].value == 2
    assert res.entities["luggage"].status == "RELIABLE"
    assert res.requires_clarification is False


# ---- 6. Entity-Level Confidence Protection ----

def test_partial_uncertainty_clarifies_only_uncertain_entity():
    res = interpret(_ctx("two people to back"))
    assert res.entities["passengers"].status == "RELIABLE"
    assert res.entities["luggage"].status == "UNCERTAIN"
    assert "two" in (res.clarification_question or "").lower() or "2" in (res.clarification_question or "")
    assert "bag" in (res.clarification_question or "").lower()


def test_low_stt_confidence_marks_even_exact_match_uncertain():
    res = interpret(_ctx("two people two bags", stt_confidence=0.35))
    assert res.entities["passengers"].status == "UNCERTAIN"
    assert res.entities["luggage"].status == "UNCERTAIN"
    assert res.requires_clarification is True


def test_phonetic_key_unseen_variants():
    assert phonetic_key("bag") == phonetic_key("back")
    num, ph = match_number_token("to", allow_phonetic=True)
    assert num == 2 and ph is True
    num2, _ = match_number_token("to", allow_phonetic=False)
    assert num2 is None


# ---- 7. Session & Latency Benchmark ----

def test_understanding_latency_under_20ms_p95():
    phrases = [
        "to people to back",
        "me and my wife with two children",
        "hum dono",
        "one suitcase and two backpacks",
        "maybe three or four people",
        "Chandigarh to Delhi",
        "I am going back home",
    ] * 25
    times = []
    for p in phrases:
        t0 = time.perf_counter()
        interpret(_ctx(p))
        times.append((time.perf_counter() - t0) * 1000.0)
    p50 = statistics.median(times)
    p95 = sorted(times)[int(0.95 * len(times))]
    print(f"\n[UNDERSTANDING LATENCY] n={len(times)} p50={p50:.3f}ms p95={p95:.3f}ms")
    assert p95 < 20.0
