"""Semantic passenger & luggage arithmetic engine (English, Hindi, Hinglish).

Understands meaning beyond raw digits:
- "Just me" -> 1
- "Me and my wife" / "Main aur meri girlfriend" / "Hum dono" -> 2
- "Me and my two friends" / "My parents and I" -> 3
- "Mere saath teen aur log hain" / "Main, meri wife aur mere do bachhe" -> 4
- "Two adults and three children" -> 5
- "Three people including me" -> 3 (no double-counting)
- "Three people apart from me" -> 4
- "One suitcase and two backpacks" -> 3 luggage items
- "No luggage" / "Saman nahi hai" -> 0
- Negation: "Not four, only two" -> 2, "two bags, not two passengers" -> luggage=2
- Uncertainty: "Maybe three or four", "a few bags", "my whole family" -> AMBIGUOUS
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.understanding.phonetic_resolver import is_bag_head, is_pax_head, match_number_token

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Ambiguity / non-exact expressions that MUST trigger clarification (never guess!)
_FAMILY_AMBIG_RE = re.compile(r"\b(?:my\s+(?:whole\s+)?family|poora\s+parivar|pura\s+parivar|sab\s+log)\b", re.I)
_FEW_BAGS_RE = re.compile(r"\b(?:a\s+few\s+bags?|some\s+bags?|kuch\s+bags?|thoda\s+samaan|thoda\s+saman)\b", re.I)
_RANGE_RE = re.compile(r"\b(?:maybe|around|approx(?:imately)?|shayad)?\s*(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:or|ya)\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\b", re.I)

# Explicit non-cab-entity contexts that must NEVER yield passengers/luggage
_NON_ENTITY_CONTEXT_RE = re.compile(
    r"\b(?:going\s+back\s+home|go\s+back|go\s+to\s+bed|sleep|tired|sector\s+\d+|"
    r"phase\s+\d+|block\s+\d+|terminal\s+\d+|gate\s+\d+)\b",
    re.I,
)

# Zero luggage phrases
_NO_LUGGAGE_RE = re.compile(
    r"\b(?:no\s+(?:bags?|luggage|suitcases?|backpacks?)|zero\s+bags?|without\s+(?:any\s+)?(?:bags?|luggage)|"
    r"(?:saman|samaan|bag|bags?)\s+nahi(?:\s+hai)?|koi\s+(?:saman|samaan|bag)\s+nahi)\b",
    re.I,
)

# Exact semantic relationship phrases
_JUST_ME_RE = re.compile(r"^\W*(?:just\s+me|only\s+me|myself|sirf\s+main|akela|akele|solo|alone)\W*$", re.I)
_HUM_DONO_RE = re.compile(r"\b(?:hum\s+dono|we\s+both|both\s+of\s+us|just\s+(?:the\s+)?two\s+of\s+us|me\s+and\s+(?:my\s+)?(?:wife|husband|partner|girlfriend|boyfriend|friend)|main\s+aur\s+(?:meri|mera)\s+(?:wife|husband|biwi|pati|girlfriend|boyfriend|dost))\b", re.I)
_PARENTS_AND_I_RE = re.compile(r"\b(?:my\s+parents\s+and\s+i|me\s+and\s+my\s+parents|main\s+aur\s+(?:mere\s+)?mummy\s+papa)\b", re.I)
_NEGATED_NUM_RE = re.compile(
    r"\b(?:not|nahi)\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s*[,;]?\s*(?:only\s+|sirf\s+|make\s+it\s+|it(?:'s|\s+is)\s+)?(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\b",
    re.I,
)
_BAGS_NOT_PAX_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:bags?|luggage)\s*[,;]?\s*not\s+(?:\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:people|passengers?|pax)\b",
    re.I,
)
_APART_FROM_ME_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:people|passengers?|friends?|log|aur\s+log)\s+(?:apart\s+from|besides|excluding|except)\s+me\b"
    r"|\b(?:me\s+and\s+(?:my\s+)?|mere\s+saath\s+)(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:more|other|aur)?\s*(?:people|friends?|log|colleagues?|kids?|children|bachhe|bacche)\b",
    re.I,
)
_INCLUDING_ME_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:people|passengers?|log|total\s+log)\s+including\s+(?:me|children|kids|two\s+children|two\s+kids)\b"
    r"|\bwe\s+are\s+(\d+|one|two|three|four|five|six)\s+including\s+(?:two|three|one|\d+)\s+(?:children|kids)\b"
    r"|\bhum\s+total\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+log(?:\s+hain)?\b",
    re.I,
)
_ADULTS_AND_KIDS_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:adults?|bade)\s+(?:and|aur|with)\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:children|kids?|bachhe|bacche)\b",
    re.I,
)
_COUPLE_AND_KIDS_RE = re.compile(
    r"\b(?:my\s+(?:wife|husband)\s+and\s+i|me\s+and\s+my\s+(?:wife|husband)|main\s*,?\s*meri\s+(?:wife|biwi))\s+(?:with|and|aur)\s+(?:mere\s+|my\s+)?(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:children|kids?|bachhe|bacche)\b",
    re.I,
)
_LUGGAGE_SUM_RE = re.compile(
    r"\b(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:suitcases?|trolleys?|bags?)\s+(?:and|aur)\s+(\d+|one|two|three|four|five|six|ek|do|teen|char|chaar|paanch)\s+(?:backpacks?|bags?|suitcases?|trolleys?)\b",
    re.I,
)
_ONLY_ONE_BAG_RE = re.compile(r"\b(?:only|just|sirf)\s+(?:one|ek|1)\s+(?:small\s+|chhota\s+)?(?:bag|backpack|suitcase|trolley)\b", re.I)


@dataclass
class SemanticPaxResult:
    passengers: int | None = None
    passengers_source: str = ""
    passengers_uncertain: bool = False
    passengers_ambiguous: bool = False
    luggage: int | None = None
    luggage_source: str = ""
    luggage_uncertain: bool = False
    luggage_ambiguous: bool = False
    clarification_hint: str | None = None


def resolve_semantic_pax_luggage(
    text: str,
    *,
    expect_passengers: bool = False,
    expect_luggage: bool = False,
    input_mode: str = "text",
) -> SemanticPaxResult:
    """Resolve passenger & luggage counts semantically with context protection."""
    raw = (text or "").strip()
    low = raw.lower()
    out = SemanticPaxResult()

    if not raw:
        return out

    # Guard: never extract pax/luggage from locations or everyday non-booking idioms
    if _NON_ENTITY_CONTEXT_RE.search(low) and not (expect_passengers or expect_luggage):
        return out
    if re.search(r"\b(?:going\s+back\s+home|go\s+to\s+bed)\b", low):
        return out

    # 1. Explicit ambiguity detection (ask instead of guessing!)
    if _FAMILY_AMBIG_RE.search(low):
        out.passengers_ambiguous = True
        out.clarification_hint = "family"
    if _FEW_BAGS_RE.search(low):
        out.luggage_ambiguous = True
        out.clarification_hint = "few_bags"
    if m := _RANGE_RE.search(low):
        if expect_passengers or re.search(r"\b(?:people|passengers?|log|honge)\b", low):
            out.passengers_ambiguous = True
            a, _ = match_number_token(m.group(1))
            b, _ = match_number_token(m.group(2))
            out.clarification_hint = f"range:{a}:{b}"
            return out

    # 2. Negations & targeted corrections
    if m := _BAGS_NOT_PAX_RE.search(low):
        n, _ = match_number_token(m.group(1))
        out.luggage, out.luggage_source = n, "exact_number"
        return out
    if m := _NEGATED_NUM_RE.search(low):
        n, _ = match_number_token(m.group(2))
        if n is not None and (expect_passengers or not expect_luggage):
            out.passengers, out.passengers_source = n, "negation_correction"
        elif n is not None:
            out.luggage, out.luggage_source = n, "negation_correction"

    # 3. Semantic luggage phrases
    if _NO_LUGGAGE_RE.search(low):
        out.luggage, out.luggage_source = 0, "semantic_zero"
    elif m := _LUGGAGE_SUM_RE.search(low):
        a, _ = match_number_token(m.group(1))
        b, _ = match_number_token(m.group(2))
        if a is not None and b is not None:
            out.luggage, out.luggage_source = a + b, "semantic_arithmetic"
    elif _ONLY_ONE_BAG_RE.search(low):
        out.luggage, out.luggage_source = 1, "semantic_arithmetic"

    # 4. Semantic passenger arithmetic (never double-counts totals!)
    if out.passengers is None and not out.passengers_ambiguous:
        if _JUST_ME_RE.match(raw):
            out.passengers, out.passengers_source = 1, "semantic_arithmetic"
        elif m := _COUPLE_AND_KIDS_RE.search(low):
            k, _ = match_number_token(m.group(1))
            if k is not None:
                out.passengers, out.passengers_source = 2 + k, "semantic_arithmetic"
        elif m := _ADULTS_AND_KIDS_RE.search(low):
            a, _ = match_number_token(m.group(1))
            b, _ = match_number_token(m.group(2))
            if a is not None and b is not None:
                out.passengers, out.passengers_source = a + b, "semantic_arithmetic"
        elif _PARENTS_AND_I_RE.search(low):
            out.passengers, out.passengers_source = 3, "semantic_arithmetic"
        elif m := _INCLUDING_ME_RE.search(low):
            n, _ = match_number_token(m.group(1) or m.group(2) or m.group(3))
            if n is not None:
                out.passengers, out.passengers_source = n, "semantic_arithmetic"
        elif m := _APART_FROM_ME_RE.search(low):
            n, _ = match_number_token(m.group(1) or m.group(2))
            if n is not None:
                out.passengers, out.passengers_source = 1 + n, "semantic_arithmetic"
        elif _HUM_DONO_RE.search(low):
            out.passengers, out.passengers_source = 2, "semantic_arithmetic"

    # 5. Generalized token-pair extraction (uses phonetic matching ONLY inside expected slots / voice!)
    allow_ph = (input_mode == "voice" or expect_passengers or expect_luggage)
    tokens = _TOKEN_RE.findall(low)
    for i in range(len(tokens) - 1):
        num, num_ph = match_number_token(tokens[i], allow_phonetic=allow_ph)
        if num is None or num > 30:
            continue
        nxt = tokens[i + 1]
        # Avoid interpreting "for tomorrow" / "to Delhi" as numbers!
        if out.passengers is None and not out.passengers_ambiguous:
            is_px, px_ph = is_pax_head(nxt, allow_phonetic=allow_ph)
            if is_px:
                out.passengers = num
                out.passengers_uncertain = num_ph or px_ph
                out.passengers_source = "phonetic_candidate" if (num_ph or px_ph) else "exact_number"
                continue
        if out.luggage is None and not out.luggage_ambiguous:
            is_bg, bg_ph = is_bag_head(nxt, allow_phonetic=allow_ph)
            if is_bg:
                # Extra guard: skip "back home"
                if nxt == "back" and i + 2 < len(tokens) and tokens[i + 2] == "home":
                    continue
                out.luggage = num
                out.luggage_uncertain = num_ph or bg_ph
                out.luggage_source = "phonetic_candidate" if (num_ph or bg_ph) else "exact_number"

    # 6. Bare single-word number reply when explicitly asked for ONE slot
    if len(tokens) == 1:
        num, num_ph = match_number_token(tokens[0], allow_phonetic=allow_ph)
        if num is not None and num <= 30:
            if expect_luggage and not expect_passengers and out.luggage is None:
                out.luggage = num
                out.luggage_uncertain = num_ph
                out.luggage_source = "phonetic_candidate" if num_ph else "exact_number"
            elif expect_passengers and out.passengers is None:
                out.passengers = num
                out.passengers_uncertain = num_ph
                out.passengers_source = "phonetic_candidate" if num_ph else "exact_number"

    return out
