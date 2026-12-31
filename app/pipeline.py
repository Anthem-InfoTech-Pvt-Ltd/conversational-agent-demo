"""One conversation turn: decide, fire, reply, speak.

Groq decides (app/decider.py) and app/dialogue.py applies the slot, quote, handoff,
frustration and multi-task rules: a cab or food request is quoted and fires only after
a yes. Button taps (app/actions.py) take the same path without Groq. Sarvam writes the
reply and speaks it (app/sarvam.py); offline or past the ₹900 stop, template text stands
in and there is no audio. Without a GROQ_API_KEY, keyword rules stand in for Groq.

Every response carries `view` (what the screen draws) and `state` (a signed snapshot of
the session, app/state.py, which the browser sends back so the conversation survives a
server instance changing).

Every event of a turn goes out on the SSE bus and also comes back in the turn's
own response, so the page works where streaming doesn't (serverless).
"""

import json
import asyncio
import re
import time
import uuid

from app import (actions, activity, budget, config, currency, db, decider, desk, fallback_router, global_understanding, handoff, input_validator, lang, phrases, post_booking, sarvam, selling,
                 services, sessionlog, state as saved_state, support_strategy, tracking)
from app.local_engine import create_engine
from app.conversation import manager as conv_manager
from app.decider import Decision, Slots

_local_engine = create_engine()
from app.dialogue import Session, Step, step
from app.events import bus
from app.services.food_ordering import _NUMBER_WORDS

# Order matters: handoff and conflict come first, so "my cab driver was rude"
# is a complaint and not a new booking.
_RULES = [
    ("human_handoff", r"\b(human|real person|agent|representative|manager|talk to (someone|a person)|emergency|unsafe|police|ambulance|insaan)\b"),
    ("tracking", r"\b(where is my|where's my|track|status of|kab aayega|kab aayegi|kahan hai)\b"),
    ("conflict_resolution", r"\b(refund|complain\w*|dispute|wrong|late|cold|missing|rude|overcharg\w*|charged|cancel\w* my|not deliver\w*|never (came|arrived)|bad|problem|issue|galat|shikayat|paise wapas)\b"),
    ("cab_booking", r"\b(cab|taxi|ride|uber|ola|auto|rickshaw|pick ?up|drop|airport|station)\b"),
    ("food_ordering", r"\b(order|food|hungry|pizza|biryani|burger|dosas?|menu|restaurant|dinner|lunch|breakfast|khana|deliver)\b"),
]

_REPLIES = {
    "conflict_resolution": "Sorry about that. I've opened ticket {ticket_id}. {resolution}.",
    "food_ordering": "Your order {order_id} is confirmed and should arrive in about {eta_minutes} minutes.",
    "cab_booking": "Booked! {driver} in {vehicle} will reach you in about {eta_minutes} minutes.",
    "cab_later": "Booked! {driver} in {vehicle} will pick you up at {time}.",
    "human_handoff": "Connecting you to a person now. You're number {queue_position} in the queue.",
}


def match(text: str) -> str | None:
    """The intent whose keywords the text has, or None."""
    text = text.lower()
    return next((intent for intent, pattern in _RULES if re.search(pattern, text)), None)


def classify(text: str) -> str:
    """Pick an intent by keyword. No match goes to a human."""
    return match(text) or "human_handoff"


_END = r"(?=[\s.,!?]|$)"
_GREETING = re.compile(
    r"^\W*(hi+|hello+|hey+|helo|hlo|hola|namaste|namaskar|good\s+(morning|afternoon|evening)|"
    r"gm|gn|sup|yo|kaise\s+ho|kya\s+haal\s+hai|नमस्ते|नमस्कार|हैलो|हेलो|हाय)\W*$", re.I)
_THANKS = re.compile(r"^\W*(thanks?|thank\s+you|thx|tysm|shukriya|dhanyawa?d|धन्यवाद|शुक्रिया)\W*$", re.I)
_BYE = re.compile(r"^\W*(bye+|goodbye|good\s+bye|see\s+you|cya|alvida|अलविदा|बाय)\W*$", re.I)
_FAST_CAB = re.compile(
    r"^\W*(book\s+(a\s+)?(cab|taxi|ride)|i\s+(need|want)\s+(a\s+)?(cab|taxi|ride)|"
    r"(need|want)\s+(a\s+)?(cab|taxi|ride)|(cab|taxi|ride)|cab\s+book\s+karo|cab\s+chahiye)\W*$", re.I)
_FAST_FOOD = re.compile(
    r"^\W*(order\s+(some\s+)?food|i\s+(want|need)\s+(some\s+)?food|food|khana|"
    r"khana\s+order\s+karo|food\s+order\s+karo|khana\s+chahiye)\W*$", re.I)
_FAST_HANDOFF = re.compile(
    r"^\W*(human|agent|real\s+person|talk\s+to\s+(a\s+)?(human|person|agent|someone|representative)|"
    r"connect\s+to\s+(an?\s+)?agent|insaan\s+se\s+baat\s+karo)\W*$", re.I)

_IDENTITY = re.compile(
    r"^\W*(who\s+are\s+(?:you|u)|what(?:'s|\s+is)\s+your\s+name|your\s+name|what\s+can\s+you\s+do|introduce\s+yourself|"
    r"tum\s+kaun\s+ho|aap\s+kaun\s+ho|kaun\s+ho|tera\s+naam\s+kya\s+hai|aapka\s+naam\s+kya\s+hai|"
    r"आप\s+कौन\s+हैं|तुम\s+कौन\s+हो|आपका\s+नाम\s+क्या\s+है)\W*$", re.I)

_FAST_SMALLTALK_REPLIES = {
    "identity": {
        "en-IN": "I'm Aira, your AI receptionist. I can help you book a cab, order food, track an order, or connect you with support.",
        "hi-IN": "मैं आइरा हूँ, आपकी AI रिसेप्शनिस्ट। मैं कैब बुक करने, खाना ऑर्डर करने, ऑर्डर ट्रैक करने या सपोर्ट से जोड़ने में मदद कर सकती हूँ।",
        "hinglish": "Main Aira hoon, aapki AI receptionist. Main cab book karne, food order karne, order track karne ya support se connect karne me madad kar sakti hoon.",
    },
    "greeting": {
        "en-IN": "Hi! I can help you book a cab, order food, track an order, or sort out a complaint. What would you like to do?",
        "hi-IN": "नमस्ते! मैं कैब बुक करने, खाना ऑर्डर करने, ट्रैक करने या शिकायत में मदद कर सकता हूँ। क्या करना चाहेंगे?",
        "hinglish": "Hi! Main cab book karne, food order karne, track karne ya complaint me madad kar sakta hoon. Kya karna chahenge?",
    },
    "thanks": {
        "en-IN": "You're welcome! Let me know if you need anything else.",
        "hi-IN": "आपका स्वागत है! कुछ और मदद चाहिए तो बताइए।",
        "hinglish": "You're welcome! Kuch aur madad chahiye to batao.",
    },
    "bye": {
        "en-IN": "Goodbye! Have a great day.",
        "hi-IN": "अलविदा! आपका दिन शुभ हो।",
        "hinglish": "Bye! Have a great day.",
    },
}


def _fast_step(session: Session, text: str) -> tuple[Step, str | None] | None:
    """Zero-cost rule layer for short, unambiguous messages before calling Groq.
    Returns (step, instant_reply_key) or None to fall through to Groq."""
    clean = text.strip()
    if not clean or len(clean) > 60:
        return None
    if _FAST_HANDOFF.match(clean):
        return step(session, Decision(intent="human_handoff", confidence=1.0, slots=Slots(),
                                      missing_slots=[], action="handoff", followup_question_hint=None,
                                      reason="Fast-path: user asked for a human agent.")), None
    if _IDENTITY.match(clean):
        return step(session, Decision(intent="smalltalk", confidence=1.0, slots=Slots(),
                                      missing_slots=[], action="chat", followup_question_hint=None,
                                      reason="Fast-path: identity (skipped Groq).")), "identity"
    if _GREETING.match(clean):
        return step(session, Decision(intent="smalltalk", confidence=1.0, slots=Slots(),
                                      missing_slots=[], action="chat", followup_question_hint=None,
                                      reason="Fast-path: greeting (skipped Groq).")), "greeting"
    if _THANKS.match(clean):
        return step(session, Decision(intent="smalltalk", confidence=1.0, slots=Slots(),
                                      missing_slots=[], action="chat", followup_question_hint=None,
                                      reason="Fast-path: thanks (skipped Groq).")), "thanks"
    if _BYE.match(clean):
        return step(session, Decision(intent="smalltalk", confidence=1.0, slots=Slots(),
                                      missing_slots=[], action="chat", followup_question_hint=None,
                                      reason="Fast-path: goodbye (skipped Groq).")), "bye"

    idle = session.intent is None or session.stage == "booked"
    if idle and _FAST_CAB.match(clean):
        return step(session, Decision(intent="cab_booking", confidence=1.0, slots=Slots(),
                                      missing_slots=["pickup", "drop"], action="ask_followup",
                                      followup_question_hint="ask for the pickup location",
                                      reason="Fast-path: start cab booking (skipped Groq).")), None
    if idle and _FAST_FOOD.match(clean):
        return step(session, Decision(intent="food_ordering", confidence=1.0, slots=Slots(),
                                      missing_slots=["dish"], action="ask_followup",
                                      followup_question_hint="ask what dish they want",
                                      reason="Fast-path: start food ordering (skipped Groq).")), None

    if session.stage == "confirming" and session.intent in selling.TASKS:
        if _YES.match(clean):
            return actions.apply(session, "confirm"), None
        if _NO.match(clean):
            return actions.apply(session, "cancel"), None
    if session.stage == "offering" and session.intent in selling.TASKS:
        if _YES.match(clean):
            return actions.apply(session, "accept_offer"), None
        if _NO.match(clean):
            return actions.apply(session, "decline_offer"), None
    return None


_TOO_EXPENSIVE = re.compile(r"too (expensive|costly|much)|cheaper|mehe?nga|sasta|महंगा|महँगा|सस्ता", re.I)
_CANCEL = re.compile(r"^\W*cancel\W*(it|that)?\W*$|\bcancel\b.*\b(cab|ride|taxi|order|food)\b|"
                     r"\b(cab|ride|taxi|order|food)\b.*\bcancel\b|कैंसल", re.I)
_CHANGE = re.compile(r"\bchange\b.*?\b(drop|pick ?up)\b.*?\bto\s+(?:the\s+)?(.+?)[.?!]*$", re.I)
_YES = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok|okay|go ahead|book it|confirm|confirmed|please do|do it|"
                  r"haan|han|haa|ha|theek hai|thik hai|kar do|ji|हाँ|हां|जी|ठीक है|कर दो)" + _END, re.I)
_NO = re.compile(r"^\W*(no|nope|nah|not now|don't|dont|cancel|nahi|nahin|mat|नहीं|नही|रहने दो)" + _END, re.I)
_REMOVE = re.compile(r"^\W*(?:please )?(?:remove|take off|drop|hata do)\b(.*)", re.I)
_RECOMMEND = re.compile(r"what'?s good|what is good|recommend|suggest|kya accha|क्या अच्छा", re.I)
_QUESTION = re.compile(r"^\W*(is|does|are|how)\b.*\b(spicy|hot|veg|contain|have|nuts?|dairy|gluten)\b|कितना तीखा", re.I)
_NUMBER = re.compile(r"^\W*(\d{1,2}|" + "|".join(w for w in _NUMBER_WORDS if w.isascii()) + r")\W*$", re.I)


def _number(text: str) -> int | None:
    m = _NUMBER.match(text)
    return None if not m else int(m[1]) if m[1].isdigit() else _NUMBER_WORDS[m[1].lower()]


def _stub_slots(intent: str, text: str) -> dict:
    """Crude slots from the words, for running without a Groq key."""
    if intent == "cab_booking":
        trip = re.search(r"\bfrom\s+(.+?)\s+to\s+(?:the\s+)?(.+?)[.?!]*$", text, re.I)
        if trip:
            return {"pickup": trip[1], "drop": trip[2]}
        to = re.search(r"\bto\s+(?:the\s+)?(.+?)[.?!]*$", text, re.I)
        return {"pickup": "Current location", **({"drop": to[1]} if to else {})}
    if intent == "food_ordering":
        dish = text if services.SERVICES["food_ordering"].dish_names(text) else None
        return {"address": "Saved address", **({"dish": dish} if dish else {})}
    if intent == "conflict_resolution":
        return {"issue": text}
    return {}


def _stub_food_answer(key: str, text: str) -> tuple[dict, str]:
    """Slots and move from an answer to one of the food questions."""
    low = text.lower().strip()
    if key == "allergy":
        return {}, "accept" if _YES.match(low) or "keep" in low else "decline" if _NO.match(low) else "none"
    if key == "diet":
        out = {}
        if re.search(r"\bno allerg|\bnot allergic\b", low):
            out["allergies"] = "none"
        elif said := re.search(r"(?:allergic to|allergy to)\s+(.+?)[.!?]*$", low):
            out["allergies"] = said[1]
        if re.search(r"non[- ]?veg|नॉन", low):
            out["diet"] = "nonveg"
        elif re.search(r"\bveg|शाकाहारी|वेज", low):
            out["diet"] = "veg"
        return out, "decline" if not out and (_NO.match(low) or "skip" in low) else "none"
    if key == "spice":
        level = next((v for v, pattern in (("mild", r"mild|kam|कम"), ("medium", r"medium"),
                                           ("hot", r"hot|spicy|teekha|तीखा")) if re.search(pattern, low)), None)
        if level:
            return {"spice": level}, "none"
    if key == "payment":
        if (n := _number(low)) is not None:
            return {"quantity": n}, "none"
        if method := re.search(r"\b(upi|cash)\b", low):
            return {"payment": method[1]}, "none"
        if not (_NO.match(low) or _YES.match(low) or "skip" in low):
            return {"note": text}, "none"
    return {}, "decline" if _NO.match(low) or _YES.match(low) or "skip" in low else "none"


def _stub_food(session: Session, text: str) -> tuple[dict, str, str | None] | None:
    """(slots, move, choice) for what only a food order hears, or None."""
    menu = services.SERVICES["food_ordering"]
    ordering = session.intent == "food_ordering"
    if _RECOMMEND.search(text) and session.intent in (None, "food_ordering"):
        return {}, "recommend", None
    named = menu.dish_names(text)
    if _QUESTION.search(text) and (named or ordering):
        return {}, "question", named[0] if named else None
    if not ordering:
        return None
    if session.cart and (cut := _REMOVE.match(text)) and menu.dish_names(cut[1]):
        return {}, "cancel", menu.dish_names(cut[1])[0]
    if session.cart and _TOO_EXPENSIVE.search(text):
        return {}, "too_expensive", None
    if session.stage == "quoting":
        if restaurant := menu.choice(text):
            return restaurant, "none", None
        if named:
            return {"dish": named[0]}, "none", named[0]
    return None


def _stub_answer(key: str, text: str) -> tuple[dict, str]:
    """Slots and move from an answer to one of the optional cab questions."""
    low = text.lower().strip()
    if key == "time":
        return ({"time": "now" if re.search(r"\b(now|abhi)\b|अभी", low) else text}, "none")
    if _NO.match(low) or re.search(r"\bskip\b", low):
        return {}, "decline"
    words = {w: n for w, n in _NUMBER_WORDS.items() if w.isascii()}
    number = r"(\d{1,5}|" + "|".join(words) + r")"
    value = lambda s: int(s) if s.isdigit() else words[s]
    if key == "budget_inr":
        m = re.search(r"\d{2,5}", low.replace(",", ""))
        return ({"budget_inr": int(m[0])} if m else {}), "none"
    out = {}
    if bags := re.search(number + r"\s*(?:bag|suitcase|luggage)", low):
        out["luggage"], low = value(bags[1]), low[:bags.start()] + low[bags.end():]
    elif re.search(r"\bno (bags?|luggage)\b", low):
        out["luggage"] = 0
    if re.search(r"\b(just me|only me|alone|myself)\b", low):
        out["passengers"] = 1
    elif (people := re.search(r"\b" + number + r"\b", low)) and value(people[1]) >= 1:
        out["passengers"] = value(people[1])
    return out, "none"


def _stub_decision(session: Session, text: str) -> Decision:
    """What Groq would have said, from keywords: yes, no and number replies to a quote, an
    answer to the question just asked, or a new request."""
    def decision(intent, action, slots=None, move="none", choice=None):
        return Decision(intent=intent, confidence=1.0, slots=Slots(**{**dict.fromkeys(Slots.model_fields), **(slots or {})}),
                        missing_slots=[], action=action, followup_question_hint=None, reason="Keyword match.",
                        user_move=move, choice=choice)

    if _CANCEL.search(text):
        if re.search(r"\b(cab|ride|taxi)\b", text, re.I):
            about = "cab_booking"
        elif re.search(r"\b(order|food)\b", text, re.I):
            about = "food_ordering"
        else:
            about = session.intent if session.intent in selling.TASKS else "smalltalk"
        return decision(about, "chat", move="cancel")
    if food := _stub_food(session, text):
        slots, move, chosen = food
        return decision("food_ordering", "ask_followup", slots, move, chosen)
    if session.intent is None and (change := _CHANGE.search(text)):
        return decision("cab_booking", "fire_endpoint",
                        {"drop" if change[1].lower() == "drop" else "pickup": change[2]}, move="change")
    if session.intent == "cab_booking" and session.stage in ("quoting", "offering", "confirming"):
        if _TOO_EXPENSIVE.search(text):
            return decision(session.intent, "chat", move="too_expensive")
        if chosen := services.SERVICES["cab_booking"].choice(re.sub(r"[^\w\s]", " ", text).strip()):
            return decision(session.intent, "fire_endpoint", chosen)
    if session.stage in ("quoting", "offering"):
        if _YES.match(text):
            return decision(session.intent, "fire_endpoint", move="accept")
        if _NO.match(text):
            return decision(session.intent, "chat", move="decline")
    if session.stage == "confirming" and session.quote:
        if _YES.match(text):
            return decision(session.intent, "fire_endpoint", move="accept")
        if _NO.match(text):
            return decision(session.intent, "chat", move="decline")
        if session.intent == "food_ordering" and (n := _number(text)):
            return decision(session.intent, "fire_endpoint", {"quantity": n})
    found = match(text) or ("food_ordering" if services.SERVICES["food_ordering"].dish_names(text) else None)
    if session.stage == "collecting" and session.ask and found in (None, session.intent):
        key = session.ask["key"]
        if session.intent == "food_ordering" and key in ("allergy", "diet", "spice", "budget_inr", "payment"):
            slots, move = (_stub_answer if key == "budget_inr" else _stub_food_answer)(key, text)
            return decision(session.intent, "ask_followup", slots, move)
        if key in selling.OPTIONAL:
            slots, move = _stub_answer(key, text)
            return decision(session.intent, "ask_followup", slots, move)
        if key == "address" and (restaurant := services.SERVICES["food_ordering"].choice(text)):
            return decision(session.intent, "ask_followup", restaurant)
        return decision(session.intent, "ask_followup", {key: text})
    intent = found or "human_handoff"
    if intent == "human_handoff":
        return decision(intent, "handoff")
    if intent == "tracking":
        return decision(intent, "track")
    slots = _stub_slots(intent, text)
    for key in ("pickup", "address"):  # a stand-in value never replaces what the customer already said
        if session.intent == intent and session.slots.get(key):
            slots.pop(key, None)
    return decision(intent, "fire_endpoint", slots)


_sessions: dict[str, Session] = {}
_recent_turns: dict[str, tuple[str, float, dict]] = {}  # session_id -> (norm_text, ts, response)
_DEDUP_WINDOW_S = 2.0


def session_for(session_id: str) -> Session:
    return _sessions.setdefault(session_id, Session())


def touch(session_id: str) -> None:
    """Something changed this session outside a turn (the agent desk wrote or handed back).
    A newer revision makes the server's copy win over a snapshot the browser still holds."""
    if session_id in _sessions:
        _sessions[session_id].revision += 1


async def resume(session_id: str, state: str | None = None) -> dict:
    """The customer goes back to the bot. `state` lets a server that never saw the handoff do it:
    the snapshot returned says the bot is no longer paused."""
    session = session_for(session_id)
    async with session.lock:
        activity.set_context(session_id, None)
        saved_state.restore(session_id, session, state)
        handoff.resume(session_id)
        desk.close(session_id)
        session.revision += 1
        return {"session_id": session_id, "paused": False, **_envelope(session_id, session)}


class Turn:
    """Collects one turn's events while publishing them."""

    def __init__(self, session_id: str):
        self.session_id, self.events = session_id, []

    def emit(self, type_: str | None, **fields) -> dict:
        event = {"id": f"evt_{uuid.uuid4().hex[:10]}", "ts": time.time(), "session_id": self.session_id,
                 **({"type": type_} if type_ else {}), **fields}
        bus.publish(event)
        self.events.append(event)
        return event

    def add(self, event: dict) -> None:
        """An event something else already published, such as an endpoint fire."""
        self.events.append(event)


def _template_reply(result: Step, fired: list[dict], tracked: dict | None) -> str:
    if result.action == "track":
        if not tracked:
            return "I can't find a recent order or ride to track yet."
        return f"{tracked['label']}: {tracked['title']}. About {tracked['minutes_left']} minutes left."
    lines = []
    for event in fired:
        if event["status"] == "ok":
            scheduled = event["response"].get("status") == "scheduled"
            lines.append(_REPLIES["cab_later" if scheduled else event["endpoint"]].format(**event["response"]))
        else:
            lines.append("Sorry, something went wrong. Please try again.")
    if result.action in ("ask_followup", "confirm", "chat"):
        text = result.question  # the hint is for Sarvam, not for the customer
        if result.note:
            lines.append(result.note)
        if text:
            lines.append(text)
        elif result.action == "ask_followup":
            lines.append("Could you tell me a bit more?")
    if not lines:
        return "How can I help? I can order food, book a cab or sort out a complaint."
    return " ".join(lines)


def _tracking_fields(status: dict) -> dict:
    """A tracking status as event fields: the item's own id goes in item_id, not over the event id."""
    return {**{k: v for k, v in status.items() if k not in ("type", "session_id", "id")}, "item_id": status["id"]}


def _credits(turn: Turn) -> None:
    turn.emit("credits", session_inr=round(budget.ledger.session(turn.session_id), 4),
              total_inr=round(budget.ledger.total, 4), limit_inr=config.BUDGET_LIMIT_INR)


async def _sarvam(turn: Turn, fallback, call, *args):
    """Run a Sarvam call; on offline, budget stop or failure, use the fallback."""
    try:
        return await call(turn.session_id, *args), True
    except budget.BudgetStop:
        turn.emit("budget_stop", total_inr=round(budget.ledger.total, 4), limit_inr=config.BUDGET_LIMIT_INR)
    except sarvam.Unavailable:
        pass
    return fallback, False


def _envelope(session_id: str, session: Session) -> dict:
    """What every response adds: the screen's view and the signed state to send back."""
    return {"view": selling.build_view(session, tracking.for_session(session_id)),
            "state": saved_state.snapshot(session_id, session)}


def _offer(session: Session, result: Step) -> dict | None:
    """The offer, with the new order total, so Sarvam never has to add it up."""
    if result.offer and session.intent == "cab_booking":
        chosen = selling.option(selling.cab_options(session.slots, session.prefs), session.slots["vehicle"])
        return {**result.offer, "instead_of": {"vehicle": chosen["id"], "fare_inr": chosen["fare_inr"]}}
    if not result.offer or not session.cart:
        return result.offer
    change = result.offer["price_inr"] if result.offer["kind"] == "addon" else -result.offer["difference_inr"]
    return {**result.offer, "total_if_accepted_inr": selling.food_total(session.cart["items"]) + change}


def _facts(session_id: str, session: Session, result: Step, fired: list[dict], tracked: dict | None,
           cancelled: dict | None, language: str, text: str) -> dict:
    """All Sarvam may talk about this turn. Every price it says must be in here (app/sarvam.py)."""
    done = []
    for event in fired:
        response = dict(event["response"] or {})
        if response.get("status") == "scheduled":
            response.pop("eta_minutes", None)  # minutes to the driver mean nothing for a later ride
        done.append({"endpoint": event["endpoint"], "status": event["status"], "response": response})
    facts = {"action": result.action, "intent": result.intent, "stage": result.stage,
             "language": lang.name(language), "customer_said": text, "say_first": result.note,
             "question_to_ask": result.question, "hint": result.hint, "slots": result.slots,
             "preferences": {k: v for k, v in session.prefs.items() if v is not None},
             "recommended": result.recommended, "offer": _offer(session, result),
             "quote": {"text": selling.quote_text(result.quote), "total_inr": result.quote["total_inr"]}
             if result.quote else None,
             "total_inr": result.quote["total_inr"] if result.quote else None,
             "order_so_far": {"items": [f"{i['quantity']} × {i['name']}, ₹{i['price_inr']} each" for i in session.cart["items"]],
                              "total_including_delivery_inr": selling.food_total(session.cart["items"])}
             if session.cart and not result.quote else None,
             "dish_details": result.details, "cab_fares": result.fares,
             "cancelled": cancelled and {"id": cancelled["id"], "title": cancelled["title"]},
             "endpoints_fired": done, "tracking": tracked}
    if result.action == "chat":
        facts["bookings"] = [{k: t[k] for k in ("id", "title", "total_inr", "label", "minutes_left")}
                             for t in tracking.for_session(session_id)]
    # Nothing empty: a null offer only invites the model to talk about offers.
    return {k: v for k, v in facts.items() if v not in (None, [], {})}


def _paused_reply(session_id: str, session: Session, turn: Turn, text: str, language: str) -> dict:
    handoff.log_paused_input(session_id, text)
    desk.add(session_id, "user", text)
    return {"session_id": session_id, "intent": None, "action": None, "reply": None,
            "events": turn.events, "fires": [], "paused": True, "language": language, "transcript": text,
            **_envelope(session_id, session)}


async def run_turn(session_id: str, text: str, language: str | None = None, speak: bool = False,
                   stt_ms: int | None = None, started: float | None = None, state: str | None = None,
                   stt_confidence: float | None = None, speaker_match: bool | None = None) -> dict:
    session = session_for(session_id)
    turn = Turn(session_id)
    turn_id = f"trn_{uuid.uuid4().hex[:10]}"
    norm_key = " ".join(text.lower().split())
    now_ts = time.monotonic()
    prev = _recent_turns.get(session_id)
    if prev and prev[0] == norm_key and (now_ts - prev[1]) <= _DEDUP_WINDOW_S:
        # Suppress duplicate STT / WebSocket / retry events within 2s without dropping real repeats later.
        return {**prev[2], "deduplicated": True, "turn_id": turn_id}
    async with session.lock:
        activity.set_context(session_id, turn_id)
        saved_state.restore(session_id, session, state)
        language = lang.follow(language, text, session.language if session.history else None)
        if handoff.is_paused(session_id):
            return _paused_reply(session_id, session, turn, text, language)
        # Context-aware input validation BEFORE appending to history or mutating booking state.
        ask_key_now = session.ask["key"] if session.stage == "collecting" and session.ask else None
        validation = input_validator.validate_transcript(
            text,
            intent=session.intent,
            stage=session.stage,
            ask_key=ask_key_now,
            stt_confidence=stt_confidence,
            speaker_match=speaker_match,
        )
        turn.emit(
            "input_validation",
            classification=validation.classification,
            expected_answer=validation.expectedAnswer,
            accepted=validation.shouldUpdateState or validation.shouldGenerateResponse,
            rejection_reason=validation.rejectionReason,
            latency_ms=validation.latencyMs,
        )
        if not validation.shouldUpdateState and not validation.shouldGenerateResponse:
            return {
                "session_id": session_id,
                "intent": session.intent,
                "action": "ignore",
                "reply": None,
                "ignored": True,
                "continue_listening": validation.shouldContinueListening,
                "validation": validation.to_dict(),
                "events": turn.events,
                "fires": [],
                "paused": False,
                "language": language,
                "transcript": text,
                "turn_id": turn_id,
                **_envelope(session_id, session),
            }
        if validation.classification == input_validator.TEMPORARY_PAUSE:
            reply_text = (
                "ठीक है, कोई बात नहीं — मैं इंतज़ार कर रहा हूँ।"
                if language == "hi-IN"
                else "Theek hai, aaram se — main wait kar raha hoon."
                if language == "hinglish"
                else "Sure, take your time — I'll wait right here."
            )
            return {
                "session_id": session_id,
                "intent": session.intent,
                "action": "pause",
                "reply": reply_text,
                "pause_silence": True,
                "continue_listening": True,
                "validation": validation.to_dict(),
                "events": turn.events,
                "fires": [],
                "paused": False,
                "language": language,
                "transcript": text,
                "turn_id": turn_id,
                **_envelope(session_id, session),
            }
        if validation.classification == input_validator.UNCERTAIN_INPUT and session.stage in ("confirming", "offering"):
            reply_text = (
                "माफ़ कीजिए, आवाज़ साफ नहीं आई — क्या मैं आगे बढ़ूँ?"
                if language == "hi-IN"
                else "Sorry, awaaz clear nahi aayi — confirm kar doon ya nahi?"
                if language == "hinglish"
                else "Sorry, I didn't catch that clearly — shall I go ahead and confirm?"
            )
            return {
                "session_id": session_id,
                "intent": session.intent,
                "action": "ask_followup",
                "reply": reply_text,
                "continue_listening": True,
                "validation": validation.to_dict(),
                "events": turn.events,
                "fires": [],
                "paused": False,
                "language": language,
                "transcript": text,
                "turn_id": turn_id,
                **_envelope(session_id, session),
            }
        # Phase 1 Human-Like Conversation Engine (fragments, language, frustration, FAQ interruption)
        intel = conv_manager.analyze_turn(session_id, text, turn_id=turn_id)
        turn.emit("conversation_meta", **intel.to_event())
        if intel.is_incomplete_fragment and not session.stage == "confirming":
            return {
                "session_id": session_id,
                "intent": session.intent,
                "action": "wait",
                "reply": None,
                "waiting_fragment": True,
                "continue_listening": True,
                "events": turn.events,
                "fires": [],
                "paused": False,
                "language": intel.language,
                "transcript": text,
                "turn_id": turn_id,
                "speech_gen_id": intel.speech_gen_id,
                **_envelope(session_id, session),
            }
        if intel.faq_answer and session.intent in selling.TASKS and session.stage == "collecting" and session.ask:
            faq_reply = f"{intel.faq_answer} {session.ask['text']}"
            return {
                "session_id": session_id,
                "intent": session.intent,
                "action": "ask_followup",
                "reply": faq_reply,
                "continue_listening": True,
                "events": turn.events,
                "fires": [],
                "paused": False,
                "language": intel.language,
                "transcript": text,
                "turn_id": turn_id,
                "speech_gen_id": intel.speech_gen_id,
                **_envelope(session_id, session),
            }
        if intel.merged_fragment:
            text = intel.effective_text
        if intel.language in ("en-IN", "hi-IN", "hinglish") and conv_manager.state(session_id).explicit_language_preference:
            language = intel.language
        start = started or time.perf_counter()
        groq_start = time.perf_counter()
        groq_ms = None
        session.revision += 1
        session.language = language
        session.history.append({"role": "user", "content": text})
        prior_context = {
            "intent": session.intent,
            "stage": session.stage,
            "ask_key": session.ask["key"] if session.ask else None,
            "slots": dict(session.slots),
            "prefs": {k: (list(v) if isinstance(v, list) else v) for k, v in session.prefs.items()},
            "frustration": session.frustration,
        }
        decision = None
        fast_reply_key = None
        local_res = None
        if config.USE_LOCAL_ENGINE and not config.ENABLE_EXTERNAL_LLM:
            # V3.0 Post-Booking Experience: booking ID recall, "latest" scheduling clarification,
            # and natural gratitude farewell after a completed booking.
            _has_cab_done = bool(session.stage == "done" or tracking.booking(session_id, "cab_booking"))
            if post_booking.is_booking_id_recall(text):
                return {
                    "session_id": session_id,
                    "intent": session.intent or "cab_booking",
                    "action": "track",
                    "reply": post_booking.booking_id_recall_reply(session_id),
                    "continue_listening": True,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": False,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            if post_booking.is_post_booking_farewell(text, has_completed_booking=_has_cab_done):
                return {
                    "session_id": session_id,
                    "intent": "goodbye",
                    "action": "chat",
                    "reply": "You're welcome! Have a safe journey. Goodbye!",
                    "continue_listening": False,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": True,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            if post_booking.is_latest_schedule_ambiguity(text, ask_key=ask_key_now):
                return {
                    "session_id": session_id,
                    "intent": session.intent or "cab_booking",
                    "action": "ask_followup",
                    "reply": "Did you mean you'd like to schedule the ride for later?",
                    "continue_listening": True,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": False,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            # V2.7 Persistent Support Context: intercept existing-booking problems
            # ("I book the cab but the cab is not here", "I already book the cab")
            # BEFORE new-booking routing so we NEVER ask for pickup/drop or open
            # premature complaint tickets.
            _sup_out = support_strategy.handle_support_turn(
                session_id, text, language=language, turn_id=turn_id
            )
            if _sup_out is not None:
                turn.emit("support_context", **support_strategy.state(session_id).to_dict())
                if _sup_out.get("handoff"):
                    decision = Decision(
                        intent="human_handoff", confidence=0.95, slots=Slots(),
                        missing_slots=[], action="handoff", followup_question_hint=None,
                        reason=f"Support escalation ({_sup_out.get('category')})",
                    )
                    result = step(session, decision, ride=tracking.booking(session_id, "cab_booking"),
                                  order=tracking.booking(session_id, "food_ordering"))
                    return await _carry_out(session_id, session, turn, result, "support_context", decision, text, language,
                                            speak, stt_ms, None, start, prior_context=prior_context, turn_id=turn_id)
                return {
                    "session_id": session_id,
                    "intent": "support",
                    "action": _sup_out["action"],
                    "reply": _sup_out["reply"],
                    "continue_listening": True,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": False,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            # V2.5 Global Conversation Understanding Layer (runs BEFORE stage-specific booking logic).
            _g_ask_key = session.ask["key"] if (prior_context["stage"] == "collecting" and session.ask) else None
            _g_ask_text = session.ask["text"] if (prior_context["stage"] == "collecting" and session.ask) else None
            _g_analysis = global_understanding.analyze_turn(
                text,
                intent=session.intent,
                stage=session.stage,
                ask_key=_g_ask_key,
                ask_text=_g_ask_text,
                slots=session.slots,
                prefs=session.prefs,
                quote=session.quote,
            )
            turn.emit("global_understanding", **_g_analysis.to_trace_dict())
            if _g_analysis.is_question and _g_analysis.question_reply:
                return {
                    "session_id": session_id,
                    "intent": session.intent or "cab_booking",
                    "action": "ask_followup",
                    "reply": _g_analysis.question_reply,
                    "continue_listening": True,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": False,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            if _g_analysis.correction.detected and _g_analysis.correction.clarification_question:
                return {
                    "session_id": session_id,
                    "intent": session.intent or "cab_booking",
                    "action": "ask_followup",
                    "reply": _g_analysis.correction.clarification_question,
                    "continue_listening": True,
                    "events": turn.events,
                    "fires": [],
                    "paused": False,
                    "end_call": False,
                    "language": language,
                    "transcript": text,
                    "turn_id": turn_id,
                    "speech_gen_id": intel.speech_gen_id,
                    **_envelope(session_id, session),
                }
            activity.emit("UNDERSTANDING", session_id=session_id, turn_id=turn_id)
            await asyncio.sleep(0)
            local_res = _local_engine.process(
                session, text,
                ride=tracking.booking(session_id, "cab_booking"),
                order=tracking.booking(session_id, "food_ordering"),
            )
            # V2.3 Centralized Fallback Router: evaluate context conflict, destructive
            # commands, missing expected entities, and unreliable STT BEFORE accepting local
            # or triggering Groq fallback.
            prior_ask_key = prior_context["ask_key"] if prior_context["stage"] == "collecting" else None
            groq_available = (
                config.ENABLE_GROQ_FALLBACK
                and bool(config.GROQ_API_KEY)
                and not config.OFFLINE
            )
            fb_decision = fallback_router.route_turn(
                transcript=text,
                stage=prior_context["stage"],
                ask_key=prior_ask_key,
                local_intent=local_res.intent_result.intent,
                local_confidence_band=local_res.confidence_band,
                local_matched=local_res.intent_result.matched,
                extracted_entities=local_res.entities.to_slots_dict(),
                stt_confidence=stt_confidence,
                groq_available=groq_available,
            )
            use_groq_fallback = fb_decision.groq_fallback_called and groq_available
            if use_groq_fallback:
                activity.emit("RETRYING", session_id=session_id, turn_id=turn_id)
                await asyncio.sleep(0)
                groq_start = time.perf_counter()
                decision = await decider.decide(session.state(), session.history)
                groq_ms = int((time.perf_counter() - groq_start) * 1000)
                if decision is not None:
                    fb_decision.groq_response_status = "ok"
                    # Never let Groq hallucinate a booking cancellation on ambiguous STT (e.g. "back" -> bag)
                    # while actively collecting details unless the user explicitly asked to cancel.
                    if (
                        prior_context["stage"] == "collecting"
                        and decision.user_move == "cancel"
                        and not fallback_router.is_explicit_cancellation(text)
                    ):
                        fb_decision.context_conflict = True
                        fb_decision.cancel_allowed = False
                        fb_decision.trigger_reason = f"blocked_groq_cancel:{text}"
                        decision = decision.model_copy(update={
                            "intent": prior_context["intent"] or decision.intent,
                            "action": "ask_followup",
                            "user_move": "none",
                            "reason": f"Guard: blocked unconfirmed Groq cancel on {text!r}",
                        })
                    # Guard against Groq hallucinating passenger/luggage counts (e.g. "pre people" -> 4)
                    # when the transcript contains zero numeric evidence.
                    _has_num_evidence = bool(re.search(
                        r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                        r"ek|do|teen|chaar|char|paanch|panch|chhe|saat|aath|nau|das|"
                        r"alone|solo|just\s+me|only\s+me|couple|no\s+bags?|zero|none|nil)\b|"
                        r"एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ|दस",
                        text,
                        re.I,
                    ))
                    if (
                        prior_ask_key in ("passengers", "luggage")
                        and not _has_num_evidence
                        and (decision.slots.passengers is not None or decision.slots.luggage is not None)
                    ):
                        cleaned_slots = decision.slots.model_copy(update={
                            "passengers": prior_context["prefs"].get("passengers"),
                            "luggage": prior_context["prefs"].get("luggage"),
                        })
                        decision = decision.model_copy(update={
                            "intent": prior_context["intent"] or "cab_booking",
                            "slots": cleaned_slots,
                            "action": "ask_followup",
                            "followup_question_hint": "How many passengers? You can just say the number.",
                            "reason": f"Guard: blocked unsupported numeric guess on {text!r}",
                        })
                    source = "groq_fallback"
                    result = step(session, decision, ride=tracking.booking(session_id, "cab_booking"),
                                  order=tracking.booking(session_id, "food_ordering"))
                else:
                    fb_decision.groq_response_status = "unavailable_or_failed"
                    result = local_res.step
                    decision = local_res.decision
                    fast_reply_key = local_res.reply_key
                    source = "local_engine"
                    groq_ms = None
            else:
                result = local_res.step
                decision = local_res.decision
                fast_reply_key = local_res.reply_key
                source = "local_engine"
                groq_ms = None  # Never report local engine time under the "Groq" timing row.
            turn.emit("fallback_router", **fb_decision.to_trace_dict())
        elif config.GROQ_API_KEY and (fast := _fast_step(session, text)):
            result, fast_reply_key = fast
            source = "fast_path"
        elif config.GROQ_API_KEY:
            decision = await decider.decide(session.state(), session.history)
            groq_ms = int((time.perf_counter() - groq_start) * 1000)
            said, source = decision, "groq"
            result = step(session, said, ride=tracking.booking(session_id, "cab_booking"),
                          order=tracking.booking(session_id, "food_ordering"))
        else:
            said, source = _stub_decision(session, text), "stub"
            result = step(session, said, ride=tracking.booking(session_id, "cab_booking"),
                          order=tracking.booking(session_id, "food_ordering"))
        # Always confirm extracted passengers/luggage numbers back to the user so they know
        # exactly what the AI understood even when browser STT shows a homophone ("to people one back").
        if session.intent == "cab_booking" and result.stage == "collecting" and result.action == "ask_followup":
            old_p = prior_context["prefs"].get("passengers")
            old_l = prior_context["prefs"].get("luggage")
            new_p = session.prefs.get("passengers")
            new_l = session.prefs.get("luggage")
            parts: list[str] = []
            if new_p is not None and new_p != old_p:
                if language == "hi-IN":
                    parts.append(f"{new_p} लोग")
                elif language == "hinglish":
                    parts.append(f"{new_p} log")
                else:
                    parts.append(f"{new_p} {'person' if new_p == 1 else 'people'}")
            if new_l is not None and new_l != old_l:
                if language == "hi-IN":
                    parts.append(f"{new_l} बैग")
                else:
                    parts.append(f"{new_l} {'bag' if new_l == 1 else 'bags'}")
            if parts:
                ack_prefix = (
                    f"ठीक है — {', '.join(parts)}।"
                    if language == "hi-IN"
                    else f"Theek hai — {', '.join(parts)}."
                    if language == "hinglish"
                    else f"Got it — {', '.join(parts)}."
                )
                result.note = f"{ack_prefix} {result.note}".strip() if result.note else ack_prefix
        resp = await _carry_out(session_id, session, turn, result, source, decision, text, language,
                                speak, stt_ms, groq_ms, start, fast_reply_key=fast_reply_key,
                                prior_context=prior_context, turn_id=turn_id)
        _recent_turns[session_id] = (norm_key, time.monotonic(), resp)
        return resp


async def run_action(session_id: str, type_: str, value=None, state: str | None = None,
                     speak: bool = False) -> dict:
    """A button tap. Server rules only: this never calls Groq."""
    session = session_for(session_id)
    turn = Turn(session_id)
    async with session.lock:
        activity.set_context(session_id, None)
        saved_state.restore(session_id, session, state)
        if handoff.is_paused(session_id):
            return _paused_reply(session_id, session, turn, f"[tapped {type_}]", session.language)
        start = time.perf_counter()
        session.revision += 1
        booking = tracking.booking(session_id, wanted=str(value)) if type_ == "cancel" and value else None
        result = actions.apply(session, type_, value, booking)
        text = f"[tapped {type_}{'' if value is None else ' ' + json.dumps(value, ensure_ascii=False)}]"
        session.history.append({"role": "user", "content": text})
        return await _carry_out(session_id, session, turn, result, "tap", None, text, session.language,
                                speak, None, None, start)


async def _carry_out(session_id: str, session: Session, turn: Turn, result: Step, source: str,
                     decision: Decision | None, text: str, language: str, speak: bool,
                     stt_ms: int | None, groq_ms: int | None, start: float,
                     fast_reply_key: str | None = None,
                     prior_context: dict | None = None,
                     turn_id: str | None = None) -> dict:
    """Everything after the decision: events, endpoint fires, the reply, its audio, the log."""
    turn.emit("language", code=language, name=lang.name(language))
    turn.emit("decision", source=source, ms=groq_ms,
              json=decision.model_dump() if source in ("groq", "groq_fallback", "local_engine") and decision else None,
              final_action=result.action, final_reason=result.reason)
    turn.emit("slots", intent=result.intent, confidence=result.confidence,
              slots=result.slots, missing_slots=result.missing_slots,
              action=result.action, reason=result.reason, stage=result.stage)
    turn.emit("frustration", value=round(result.frustration, 2),
              escalated=result.action == "handoff" and "upset" in result.reason)

    # V2.6 AI-First Customer Support Gate: on a general first request for customer care,
    # politely offer AI assistance once before triggering the existing dummy handoff.
    if result.action == "handoff" and source != "tap":
        offer_first, offer_reply = support_strategy.should_offer_ai_first(
            session_id, text, language=language, reason=result.reason or ""
        )
        if offer_first and offer_reply:
            # Restore prior booking state cleared by dialogue.step(human_handoff) so nothing is lost!
            if prior_context:
                session.intent = prior_context["intent"]
                session.stage = prior_context["stage"]
                session.slots = dict(prior_context["slots"])
                session.prefs = {k: (list(v) if isinstance(v, list) else v) for k, v in prior_context["prefs"].items()}
            turn.emit("support_strategy", **support_strategy.state(session_id).to_dict())
            return {
                "session_id": session_id,
                "intent": session.intent or "smalltalk",
                "action": "ask_followup",
                "reply": offer_reply,
                "continue_listening": True,
                "events": turn.events,
                "fires": [],
                "paused": False,
                "end_call": False,
                "language": language,
                "transcript": text,
                "turn_id": turn_id,
                **_envelope(session_id, session),
            }

    if result.action == "handoff":
        # Preserve active booking details across dummy support handoff so Return to AI keeps them.
        if prior_context and prior_context.get("slots") and not session.slots:
            session.slots = dict(prior_context["slots"])
            session.intent = prior_context["intent"]
            session.stage = prior_context["stage"]
            session.prefs = {k: (list(v) if isinstance(v, list) else v) for k, v in prior_context["prefs"].items()}
        activity.emit("CONNECTING_AGENT", session_id=session_id, turn_id=turn_id)
        await asyncio.sleep(0)
    elif result.action == "track":
        activity.emit("CHECKING_ORDER", session_id=session_id, turn_id=turn_id)
        await asyncio.sleep(0)
    elif result.fires and result.intent == "cab_booking":
        activity.emit("PROCESSING_BOOKING", session_id=session_id, turn_id=turn_id)
        await asyncio.sleep(0)
    elif result.intent == "food_ordering" and result.stage == "quoting":
        activity.emit("SEARCHING_FOOD", session_id=session_id, turn_id=turn_id)
        await asyncio.sleep(0)

    fired, tracked = [], None
    chat_ms, chat_live = 0, False
    if result.action == "handoff":
        ctx_obj = session
        if prior_context and prior_context.get("intent"):
            from types import SimpleNamespace
            ctx_obj = SimpleNamespace(**prior_context)
        template = handoff.summary(
            session_id, text,
            session=ctx_obj,
            reason=result.reason,
            tracked=tracking.for_session(session_id),
        )
        t0 = time.perf_counter()
        if source in ("local_engine", "groq_fallback") and not config.ENABLE_EXTERNAL_LLM:
            summary, chat_live = template, False
        else:
            summary, chat_live = await _sarvam(turn, template, sarvam.handoff_summary, session.history)
        chat_ms += int((time.perf_counter() - t0) * 1000)
        event = services.fire("human_handoff", {"reason": result.reason, "summary": summary},
                              source=source, session_id=session_id)
        turn.add(event)
        fired.append(event)
        if event["status"] == "ok":
            handoff.pause(session_id)
            desk.open_case(session_id, event["response"], session.history)
            db.save_handoff(session_id, {"reason": result.reason, "summary": summary}, event["response"], language)
    cancelled = None
    if result.cancel and (cancelled := tracking.cancel(result.cancel)):
        turn.emit("tracking", **_tracking_fields(cancelled))
        db.update_status(cancelled["id"], "cancelled")
    for intent, slots in result.fires:
        event = services.fire(intent, slots, source=source, session_id=session_id)
        turn.add(event)
        fired.append(event)
        if event["status"] == "ok":
            if intent == "cab_booking":
                db.save_cab_booking(session_id, slots, event["response"], language)
            elif intent == "food_ordering":
                db.save_food_order(session_id, slots, event["response"], language)
            elif intent == "conflict_resolution":
                db.save_conflict(session_id, slots, event["response"], language)
            if t := tracking.start(session_id, intent, event["response"], request=slots):
                turn.emit("tracking", **_tracking_fields(t))
    if result.action == "track":
        tracked = tracking.find(session_id, result.order_id)
        if tracked:
            turn.emit("tracking", **_tracking_fields(tracked))

    # With an allergy noted, every food reply says it can't be guaranteed.
    food = result.intent == "food_ordering" or any(e["endpoint"] == "food_ordering" for e in fired)
    warning = selling.allergy_note(session.prefs) if food and not result.cancel else None
    facts = _facts(session_id, session, result, fired, tracked, cancelled, language, text)
    # When clarifying "yes" on pickup time, show the exact clarifying question instead of re-asking "now or later?".
    if source == "local_engine" and result.action == "ask_followup" and result.hint == "Would you like the cab right now?":
        template = " ".join(filter(None, ["Would you like the cab right now?", warning]))
    else:
        template = " ".join(filter(None, [_template_reply(result, fired, tracked), warning]))
    template = phrases.translate(template, language)
    free_turn = (source in ("fast_path", "tap") and result.action != "handoff") or (
        source in ("local_engine", "groq_fallback") and not config.ENABLE_EXTERNAL_LLM
    )
    if free_turn:
        rendered = None
        if source == "local_engine":
            if fast_reply_key and not (result.question and fast_reply_key not in ("greeting", "acknowledgement", "goodbye")):
                rendered = _local_engine.responses.render(fast_reply_key, language)
            elif result.cancel and cancelled:
                rendered = _local_engine.responses.render("cancelled", language)
            elif result.action == "handoff" and fired:
                resp = fired[0]["response"]
                rendered = _local_engine.responses.render(
                    "handoff", language,
                    agent=resp.get("agent", "Support"),
                    queue_position=resp.get("queue_position", 1),
                    wait_minutes=resp.get("wait_minutes", 2),
                )
            elif fired and fired[-1]["endpoint"] == "cab_booking":
                resp = fired[-1]["response"]
                if resp.get("status") == "no_driver_available":
                    rendered = (f"Sorry, no online driver is available for {resp.get('vehicle', 'that category')} "
                                f"right now. You can try another cab type or ask an admin to bring a driver online.")
                elif resp.get("status") != "scheduled":
                    rendered = _local_engine.responses.render("booking_confirmed", language, **resp)
            elif fired and fired[-1]["endpoint"] == "food_ordering":
                resp = fired[-1]["response"]
                base = _local_engine.responses.render("order_confirmed", language, **resp)
                if base:
                    rendered = " ".join(filter(None, [base, phrases.translate(warning, language) if warning else None]))
        elif fast_reply_key and not result.question:
            bucket = _FAST_SMALLTALK_REPLIES[fast_reply_key]
            rendered = bucket.get(language) or bucket["en-IN"]
        reply = rendered or template
        live = False
        reply_source = source
    else:
        t0 = time.perf_counter()
        reply, live = await _sarvam(turn, template, sarvam.reply, language, facts, session.history[:-1])
        if live and warning:  # the template already has it
            reply = sarvam.with_warning(reply, lang.allergy_warning(language))
        chat_ms += int((time.perf_counter() - t0) * 1000)
        reply_source = "sarvam" if live else "template"
    chat_ms = chat_ms if live or chat_live else None

    envelope = _envelope(session_id, session)
    active_currency = "INR"
    if fired and fired[-1].get("endpoint") == "cab_booking":
        resp_c = (fired[-1].get("response") or {}).get("currency")
        if resp_c:
            active_currency = resp_c
    elif (envelope.get("view") or {}).get("currency") == "USD":
        active_currency = "USD"
    elif (result.intent == "cab_booking" or session.intent == "cab_booking"):
        pickup_val = str(result.slots.get("pickup") or session.slots.get("pickup") or "")
        drop_val = str(result.slots.get("drop") or session.slots.get("drop") or "")
        active_currency = currency.currency_for_city(pickup_val, drop=drop_val)["code"]
    if active_currency == "USD" and reply:
        reply = currency.apply_currency_symbol(reply, "USD")

    audio, tts_ms = None, None
    # Use Sarvam TTS for all spoken replies when USE_SARVAM_VOICE is enabled (text-only turns send speak=False).
    if speak and reply and (stt_ms is not None or not free_turn or config.USE_SARVAM_VOICE):
        t0 = time.perf_counter()
        audio, _ = await _sarvam(turn, None, sarvam.tts, reply, language)
        tts_ms = int((time.perf_counter() - t0) * 1000) if audio else None

    session.history.append({"role": "assistant", "content": reply})
    session.trim_history()
    handoff.record(session_id, text, reply)
    timings = {"stt_ms": stt_ms, "groq_ms": groq_ms, "chat_ms": chat_ms, "tts_ms": tts_ms,
               "total_ms": int((time.perf_counter() - start) * 1000)}
    turn.emit("timings", **timings)
    _credits(turn)
    sessionlog.write(session_id, {
        "transcript": text, "language": language, "voice": stt_ms is not None,
        "action_json": decision.model_dump() if source == "groq" and decision else None, "source": source,
        "action": result.action, "intent": result.intent, "slots": result.slots, "stage": result.stage,
        "endpoints": [{"endpoint": e["endpoint"], "status": e["status"], "request": e["request"],
                       "response": e["response"]} for e in fired],
        "tracking": tracked, "reply": reply, "reply_source": reply_source,
        "timings": timings, "cost_inr": round(budget.ledger.session(session_id), 4)})
    end_call = result.hint == "END_CALL"
    return {"session_id": session_id, "turn_id": turn_id, "intent": result.intent, "action": result.action,
            "reply": reply, "events": turn.events, "fires": fired, "paused": handoff.is_paused(session_id),
            "end_call": end_call, "language": language, "audio": audio, "transcript": text,
            "currency": active_currency,
            **_envelope(session_id, session)}
