"""Entity-level confidence assessment & smart focused clarification engine."""

from __future__ import annotations

from app.understanding.interpretation_schema import EntityAssessment, InterpretationResult


def build_clarification(res: InterpretationResult, language: str = "en-IN") -> str | None:
    """Generate a short, targeted clarification ONLY for uncertain/ambiguous entities."""
    pax = res.entities.get("passengers")
    bag = res.entities.get("luggage")

    pax_unc = pax is not None and pax.status in ("UNCERTAIN", "AMBIGUOUS")
    bag_unc = bag is not None and bag.status in ("UNCERTAIN", "AMBIGUOUS")
    pax_ok = pax is not None and pax.status == "RELIABLE"
    bag_ok = bag is not None and bag.status == "RELIABLE"

    if pax and pax.note == "family":
        return "Including you, total kitne passengers honge?" if language == "hinglish" else "Including you, how many passengers in total?"
    if bag and bag.note == "few_bags":
        return "Lagbhag kitne bags honge?" if language == "hinglish" else "Roughly how many bags will you have?"
    if pax and pax.note.startswith("range:"):
        _, a, b = pax.note.split(":", 2)
        return f"Final passenger count {a} rahega ya {b}?" if language == "hinglish" else f"Should I count {a} or {b} passengers?"

    if pax_unc and bag_unc and pax.value is not None and bag.value is not None:
        return (
            f"{pax.value} passengers aur {bag.value} bags, sahi hai?"
            if language == "hinglish"
            else f"{pax.value} passengers and {bag.value} bags, correct?"
        )
    if pax_ok and bag_unc and bag.value is not None:
        return (
            f"Got it, {pax.value} passengers. Did you say {bag.value} bags?"
            if language != "hinglish"
            else f"Theek hai, {pax.value} passengers. Kya {bag.value} bags kaha aapne?"
        )
    if bag_ok and pax_unc and pax.value is not None:
        return (
            f"Got it, {bag.value} bags. Did you say {pax.value} passengers?"
            if language != "hinglish"
            else f"Theek hai, {bag.value} bags. Kya {pax.value} passengers kaha aapne?"
        )
    if pax_unc and pax.value is not None:
        return f"Did you mean {pax.value} passengers?"
    if bag_unc and bag.value is not None:
        return f"Did you mean {bag.value} bags?"
    return None


def classify_entity(
    name: str,
    value,
    *,
    source: str,
    used_phonetic: bool,
    is_ambiguous: bool,
    stt_confidence: float | None,
    existing_value=None,
    note: str = "",
) -> EntityAssessment:
    """Assign entity-level reliability without assuming missing STT confidence is 100%."""
    if is_ambiguous:
        return EntityAssessment(name=name, value=value, status="AMBIGUOUS", source="ambiguous_range", note=note)
    if value is None:
        return EntityAssessment(name=name, value=None, status="INVALID", source=source, note=note)
    if used_phonetic:
        # Phonetic candidate always clarifies before committing unless confirmed by user
        return EntityAssessment(name=name, value=value, status="UNCERTAIN", source="phonetic_candidate", note=note)
    if stt_confidence is not None and stt_confidence < 0.50:
        return EntityAssessment(name=name, value=value, status="UNCERTAIN", source=source, note=note)
    if existing_value is not None and str(existing_value) != str(value):
        return EntityAssessment(name=name, value=value, status="RELIABLE", source=source, note="updates_existing")
    return EntityAssessment(name=name, value=value, status="RELIABLE", source=source, note=note)
