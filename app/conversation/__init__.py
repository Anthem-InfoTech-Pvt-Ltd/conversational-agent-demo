"""Phase 1 Human-Like Conversation Engine (modular, local-first, zero new paid APIs)."""

from app.conversation.conversation_manager import ConversationManager, TurnIntelligence, manager
from app.conversation.conversation_state import HumanConversationState, reset_state, state_for

__all__ = [
    "ConversationManager",
    "HumanConversationState",
    "TurnIntelligence",
    "manager",
    "reset_state",
    "state_for",
]
