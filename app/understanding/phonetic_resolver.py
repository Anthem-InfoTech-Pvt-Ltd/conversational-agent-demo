"""Lightweight generalized phonetic similarity & edit-distance resolver.

Avoids an ever-growing hardcoded dictionary of individual STT typos by comparing
normalized consonant skeletons and character similarity ONLY when the
conversation context explicitly expects a numeric or domain entity.

Never used for addresses, names, booking IDs, prices, allergies, or yes/no consent.
"""

from __future__ import annotations

import difflib
import re

# Canonical numeric concepts (English + Roman Hindi)
_NUM_CONCEPTS: dict[str, int] = {
    "zero": 0, "none": 0, "nil": 0, "no": 0,
    "one": 1, "ek": 1, "single": 1, "solo": 1, "alone": 1,
    "two": 2, "do": 2, "couple": 2,
    "three": 3, "teen": 3,
    "four": 4, "char": 4, "chaar": 4,
    "five": 5, "paanch": 5, "panch": 5,
    "six": 6, "chhe": 6, "che": 6,
    "seven": 7, "saat": 7,
    "eight": 8, "aath": 8,
    "nine": 9, "nau": 9,
    "ten": 10, "das": 10,
}

# Target concept vocabularies (only compared when expected_entity matches!)
_PAX_HEADS = ("people", "person", "persons", "passenger", "passengers", "pax", "adult", "adults", "log", "logon", "bande", "member", "members")
_BAG_HEADS = ("bag", "bags", "luggage", "suitcase", "suitcases", "backpack", "backpacks", "trolley", "trolleys", "samaan", "saman")

_VOWEL_RE = re.compile(r"[aeiouyh]+")
_NON_ALPHA_RE = re.compile(r"[^a-z]")


def phonetic_key(token: str) -> str:
    """Compact cross-accent phonetic signature (English / Indian English / Roman Hindi)."""
    s = _NON_ALPHA_RE.sub("", (token or "").lower())
    if not s:
        return ""
    # Fold frequent acoustic confusions generically (never word-specific rules)
    s = s.replace("ph", "f").replace("gh", "g").replace("kh", "k").replace("th", "t").replace("bh", "b").replace("dh", "d")
    s = s.replace("w", "v").replace("z", "s").replace("c", "k").replace("q", "k")
    s = s.replace("g", "k").replace("d", "t").replace("p", "b")
    # Collapse duplicate consonants and drop trailing/internal vowels except leading char
    lead = s[0]
    rest = _VOWEL_RE.sub("", s[1:])
    collapsed = lead + re.sub(r"(.)\1+", r"\1", rest)
    return collapsed


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    raw = difflib.SequenceMatcher(None, a, b).ratio()
    pa, pb = phonetic_key(a), phonetic_key(b)
    ph = 1.0 if (pa and pa == pb) else difflib.SequenceMatcher(None, pa, pb).ratio()
    return max(raw, ph * 0.96)


def match_number_token(token: str, *, allow_phonetic: bool = False) -> tuple[int | None, bool]:
    """Return (number, used_phonetic_fallback).

    When `allow_phonetic=False`, only exact digits/canonical number words match.
    When `allow_phonetic=True` (strictly inside expected numeric slot context),
    phonetically equivalent tokens (e.g. 'to'/'too'≈'two', 'won'≈'one', 'for'≈'four')
    are surfaced as UNCERTAIN candidates requiring clarification if needed.
    """
    t = (token or "").strip().lower()
    if not t:
        return None, False
    if t.isdigit():
        return int(t), False
    if t in _NUM_CONCEPTS:
        return _NUM_CONCEPTS[t], False
    if not allow_phonetic:
        return None, False
    # Never match common English prepositions/pronouns with short words unless
    # the caller explicitly verified numeric-slot context.
    best_num: int | None = None
    best_score = 0.0
    pk = phonetic_key(t)
    for word, val in _NUM_CONCEPTS.items():
        if val == 0 and t not in ("none", "nil", "zero"):
            continue
        # Special phonetic equality for short monosyllables (e.g. to/too->two, won->one, for->four)
        if word == "two" and t in ("to", "too", "tu"):
            return 2, True
        if word == "one" and t in ("won", "wan"):
            return 1, True
        if word == "four" and t in ("for", "fore"):
            return 4, True
        sc = similarity(t, word)
        if pk and pk == phonetic_key(word) and len(t) >= 3:
            sc = max(sc, 0.88)
        if sc > best_score:
            best_score = sc
            best_num = val
    if best_num is not None and best_score >= 0.82:
        return best_num, True
    return None, False


def is_bag_head(token: str, *, allow_phonetic: bool = False) -> tuple[bool, bool]:
    """Return (matched, used_phonetic_fallback)."""
    t = (token or "").strip().lower()
    if t in _BAG_HEADS:
        return True, False
    if not allow_phonetic or len(t) < 3:
        return False, False
    # Generalized phonetic match (handles unseen CVC stop substitutions like bag/back/beg/bed/bak)
    pk = phonetic_key(t)
    for head in ("bag", "bags", "luggage", "backpack", "suitcase"):
        if pk == phonetic_key(head) or similarity(t, head) >= 0.78:
            return True, True
    # Only inside explicit luggage context: short single-syllable b + vowel + stop consonant ("beg", "bed", "bak")
    if re.fullmatch(r"b[aeiou]+[kgtdc]s?", t):
        return True, True
    return False, False


def is_pax_head(token: str, *, allow_phonetic: bool = False) -> tuple[bool, bool]:
    t = (token or "").strip().lower()
    if t in _PAX_HEADS:
        return True, False
    if not allow_phonetic or len(t) < 3:
        return False, False
    for head in _PAX_HEADS:
        if similarity(t, head) >= 0.80:
            return True, True
    return False, False
