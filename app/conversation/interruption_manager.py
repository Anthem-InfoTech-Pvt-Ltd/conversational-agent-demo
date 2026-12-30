"""Turn IDs, speech generation IDs, and stale-response cancellation protection."""

from __future__ import annotations

import uuid

from app.conversation.conversation_state import HumanConversationState


def start_turn(state: HumanConversationState, *, turn_id: str | None = None, interrupt_active: bool = False) -> tuple[str, int]:
    tid = turn_id or f"trn_{uuid.uuid4().hex[:10]}"
    if interrupt_active and state.active_turn_id and state.active_turn_id != tid:
        state.cancelled_turns.add(state.active_turn_id)
    state.active_turn_id = tid
    gen_id = state.next_speech_gen()
    return tid, gen_id


def is_stale(state: HumanConversationState, turn_id: str, speech_gen_id: int | None = None) -> bool:
    if turn_id in state.cancelled_turns:
        return True
    if state.active_turn_id and turn_id != state.active_turn_id:
        return True
    if speech_gen_id is not None and speech_gen_id < state.speech_generation_id:
        return True
    return False


def cancel_turn(state: HumanConversationState, turn_id: str) -> None:
    state.cancelled_turns.add(turn_id)
    if len(state.cancelled_turns) > 64:
        state.cancelled_turns.clear()
    state.next_speech_gen()
