"""V2.4 Real-time Activity Feedback Emitter.

Publishes customer-friendly progress events over the existing in-process SSE
event bus (app/events.py -> /events). All messages are safe for end users and
never expose SQL queries, prompts, credentials, or internal reasoning.
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from app.events import bus

# Current active session & turn context so deep services (cab_booking, pricing)
# can emit real activity updates without changing every function signature.
_active_session: ContextVar[str | None] = ContextVar("activity_session_id", default=None)
_active_turn: ContextVar[str | None] = ContextVar("activity_turn_id", default=None)

ACTIVITIES: dict[str, tuple[str, str]] = {
    "LISTENING": ("Listening...", "listening"),
    "UNDERSTANDING": ("Understanding your request...", "understanding"),
    "VALIDATING_LOCATION": ("Checking your location...", "searching"),
    "CALCULATING_ROUTE": ("Checking your route...", "calculating"),
    "CALCULATING_DISTANCE": ("Calculating travel distance...", "calculating"),
    "SEARCHING_DRIVERS": ("Finding available drivers...", "searching"),
    "CHECKING_AVAILABILITY": ("Checking available cabs...", "searching"),
    "CALCULATING_FARE": ("Calculating your fare...", "calculating"),
    "COMPARING_VEHICLES": ("Finding the best ride for you...", "searching"),
    "CHECKING_SCHEDULE": ("Checking your preferred time...", "calculating"),
    "PROCESSING_BOOKING": ("Confirming your booking...", "calculating"),
    "BOOKING_SUCCESS": ("Your ride is booked!", "success"),
    "SEARCHING_FOOD": ("Finding available food options...", "searching"),
    "CHECKING_ORDER": ("Checking your order status...", "searching"),
    "CHECKING_BOOKING": ("Checking your booking...", "searching"),
    "VERIFYING_BOOKING_ID": ("Verifying booking ID...", "searching"),
    "RETRIEVING_RIDE_DETAILS": ("Retrieving ride details...", "searching"),
    "LOOKING_UP_RIDE": ("Looking up your ride...", "searching"),
    "CHECKING_DRIVER_STATUS": ("Checking driver status...", "searching"),
    "CHECKING_PAYMENT_DETAILS": ("Checking payment details...", "calculating"),
    "REVIEWING_REQUEST": ("Reviewing your request...", "understanding"),
    "CONNECTING_AGENT": ("Connecting you with our support team...", "searching"),
    "RETRYING": ("Let me check that again...", "understanding"),
    "SPEAKING": ("Speaking...", "speaking"),
}


def set_context(session_id: str | None, turn_id: str | None) -> tuple[Any, Any]:
    """Bind session_id and turn_id for the current async task."""
    t1 = _active_session.set(session_id)
    t2 = _active_turn.set(turn_id)
    return t1, t2


def reset_context(tokens: tuple[Any, Any]) -> None:
    _active_session.reset(tokens[0])
    _active_turn.reset(tokens[1])


def emit(
    activity: str,
    *,
    session_id: str | None = None,
    turn_id: str | None = None,
    message: str | None = None,
) -> dict[str, Any] | None:
    """Emit a real-time activity_update event to the SSE bus safely."""
    spec = ACTIVITIES.get(activity)
    if not spec:
        return None
    default_msg, robot_state = spec
    sid = session_id if session_id is not None else _active_session.get()
    tid = turn_id if turn_id is not None else _active_turn.get()
    if not sid:
        return None
    event: dict[str, Any] = {
        "type": "activity_update",
        "session_id": sid,
        "turn_id": tid,
        "activity": activity,
        "message": message or default_msg,
        "robot_state": robot_state,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    try:
        asyncio.get_running_loop()
        bus.publish(event)
    except RuntimeError:
        # Sync test or worker thread without running event loop — skip live broadcast safely.
        pass
    return event
