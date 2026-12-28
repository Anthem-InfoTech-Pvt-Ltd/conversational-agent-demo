"""Regression tests for optional faster-whisper STT provider & 'pre people' numeric guard."""

from __future__ import annotations

import asyncio

from app import pipeline
from app.decider import Decision, Slots
from app.speech.whisper_provider import FasterWhisperProvider, stt_mode


def test_whisper_health_reports_cleanly():
    p = FasterWhisperProvider()
    h = p.health()
    assert h["stt_mode"] in ("browser", "whisper_local", "compare")
    assert "faster_whisper_installed" in h
    assert "cuda_devices" in h
    assert "configured_model" in h
    assert stt_mode() in ("browser", "whisper_local", "compare")


def test_whisper_empty_audio_handled():
    p = FasterWhisperProvider()
    res = p.transcribe_bytes(b"")
    assert res.ok is False
    assert res.error == "empty_audio"


def test_groq_unsupported_numeric_guess_on_pre_people_is_blocked(monkeypatch):
    async def fake_decide(state, history):
        return Decision(
            intent="cab_booking",
            confidence=0.9,
            slots=Slots(pickup="Chandigarh", drop="Delhi", passengers=4),
            missing_slots=[],
            action="ask_followup",
            followup_question_hint=None,
            user_move="none",
            reason="hallucinated 4 people from 'pre people'",
        )

    monkeypatch.setattr("app.pipeline.decider.decide", fake_decide)
    monkeypatch.setattr("app.pipeline.config.ENABLE_GROQ_FALLBACK", True)
    monkeypatch.setattr("app.pipeline.config.GROQ_API_KEY", "test-key")
    monkeypatch.setattr("app.pipeline.config.OFFLINE", False)

    sid = "pytest_pre_people_guard"
    sess = pipeline.session_for(sid)
    sess.clear_task()
    sess.intent = "cab_booking"
    sess.stage = "collecting"
    sess.slots = {"pickup": "Chandigarh", "drop": "Delhi"}
    sess.ask = {"key": "passengers", "text": "How many people are travelling, and how many bags?"}

    out = asyncio.run(pipeline.run_turn(sid, "pre people"))
    # Must NEVER silently invent passengers=4 from "pre people"!
    assert sess.prefs.get("passengers") is None
    assert "4" not in (out.get("reply") or "")
