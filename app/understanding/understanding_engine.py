"""Generalized context-aware multi-alternative understanding engine."""

from __future__ import annotations

import time

from app.understanding.confidence_engine import build_clarification, classify_entity
from app.understanding.interpretation_schema import (
    InterpretationResult,
    RecognitionAlternative,
    UnderstandingContext,
)
from app.understanding.semantic_resolver import resolve_semantic_pax_luggage


def _score_candidate(res: InterpretationResult, alt_conf: float | None) -> float:
    score = (alt_conf if alt_conf is not None else 0.5) * 0.4
    for ent in res.entities.values():
        if ent.status == "RELIABLE":
            score += 0.35
        elif ent.status == "UNCERTAIN":
            score += 0.15
    if res.possible_stt_error:
        score -= 0.08
    return score


def _interpret_single(text: str, ctx: UnderstandingContext, stt_conf: float | None) -> InterpretationResult:
    norm = " ".join((text or "").strip().lower().split())
    exp = set(ctx.expected_entities)
    sem = resolve_semantic_pax_luggage(
        text,
        expect_passengers="passengers" in exp,
        expect_luggage="luggage" in exp,
        input_mode=ctx.input_mode,
    )
    res = InterpretationResult(
        raw_transcript=ctx.raw_transcript or text,
        normalized_transcript=norm,
        chosen_transcript=text,
        intent=ctx.active_intent,
    )

    if sem.passengers is not None or sem.passengers_ambiguous:
        res.entities["passengers"] = classify_entity(
            "passengers",
            sem.passengers,
            source=sem.passengers_source or "exact_number",
            used_phonetic=sem.passengers_uncertain,
            is_ambiguous=sem.passengers_ambiguous,
            stt_confidence=stt_conf,
            existing_value=ctx.known_entities.get("passengers"),
            note=sem.clarification_hint or "",
        )
        if sem.passengers_uncertain:
            res.possible_stt_error = True

    if sem.luggage is not None or sem.luggage_ambiguous:
        res.entities["luggage"] = classify_entity(
            "luggage",
            sem.luggage,
            source=sem.luggage_source or "exact_number",
            used_phonetic=sem.luggage_uncertain,
            is_ambiguous=sem.luggage_ambiguous,
            stt_confidence=stt_conf,
            existing_value=ctx.known_entities.get("luggage"),
            note=sem.clarification_hint or "",
        )
        if sem.luggage_uncertain:
            res.possible_stt_error = True

    needs_clar = any(e.status in ("UNCERTAIN", "AMBIGUOUS") for e in res.entities.values())
    if needs_clar:
        res.requires_clarification = True
        res.clarification_question = build_clarification(res, language=ctx.language)
        res.should_call_groq = any(e.status == "UNCERTAIN" for e in res.entities.values())
    return res


def interpret(ctx: UnderstandingContext) -> InterpretationResult:
    """Evaluate primary transcript + any browser STT alternatives against conversation context."""
    t0 = time.perf_counter()
    pool: list[RecognitionAlternative] = []
    if ctx.raw_transcript:
        pool.append(RecognitionAlternative(ctx.raw_transcript, ctx.stt_confidence))
    for alt in ctx.alternatives:
        if alt.transcript and alt.transcript != ctx.raw_transcript:
            pool.append(alt)

    if not pool:
        return InterpretationResult("", "", "", ctx.active_intent, latency_ms=0.0)

    best: InterpretationResult | None = None
    best_score = -999.0
    for alt in pool:
        cand = _interpret_single(alt.transcript, ctx, alt.confidence)
        sc = _score_candidate(cand, alt.confidence)
        if sc > best_score:
            best_score = sc
            best = cand

    assert best is not None
    best.latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return best
