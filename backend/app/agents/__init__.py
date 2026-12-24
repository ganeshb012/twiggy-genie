"""Twiggy Genie LangGraph agent package (Phase 4A & 4B1)."""

from backend.app.agents.confirmation import (
    ApprovalDecision,
    PendingConfirmation,
    PendingConfirmationStore,
    classify_confirmation_reply,
)
from backend.app.agents.crypto import (
    ConfirmationCryptoError,
    decrypt_confirmation_token,
    encrypt_confirmation_token,
    hash_confirmation_token,
)
from backend.app.agents.db_confirmation_store import (
    DatabasePendingConfirmationStore,
    build_default_confirmation_store,
)
from backend.app.agents.memory import (
    ConversationMemory,
    build_memory_context_block,
    load_conversation_memory,
    save_conversation_memory,
    update_memory_from_tool_result,
    update_memory_from_user_message,
)
from backend.app.agents.constraints import (
    ALLOWED_PHASE_4B1_TOOLS,
    ALLOWED_PHASE_4B2_LLM_TOOLS,
    MUTATING_CART_TOOLS,
    enforce_budget_on_tool_args,
    extract_explicit_budget,
)
from backend.app.agents.conversational import (
    AgentTurnResult,
    ConversationalGenieState,
    build_conversational_graph,
    run_conversational_turn,
)
from backend.app.agents.order_agent import (
    OrderAgentTurnResult,
    run_order_agent_turn,
)
from backend.app.agents.graph import READ_ONLY_TOOLS, build_foundation_graph
from backend.app.agents.llm import (
    SUPPORTED_LLM_PROVIDERS,
    LLMConfig,
    LLMConfigurationError,
    build_chat_model,
    inspect_llm_config,
    validate_llm_config,
)
from backend.app.agents.mcp_client import (
    AuthenticatedMCPClient,
    DiscoveredMCPTool,
    MCPClientError,
)
from backend.app.agents.state import GenieAgentState

__all__ = [
    "ALLOWED_PHASE_4B1_TOOLS",
    "ALLOWED_PHASE_4B2_LLM_TOOLS",
    "AgentTurnResult",
    "ApprovalDecision",
    "AuthenticatedMCPClient",
    "ConversationalGenieState",
    "DiscoveredMCPTool",
    "GenieAgentState",
    "LLMConfig",
    "LLMConfigurationError",
    "MCPClientError",
    "MUTATING_CART_TOOLS",
    "OrderAgentTurnResult",
    "PendingConfirmation",
    "PendingConfirmationStore",
    "DatabasePendingConfirmationStore",
    "build_default_confirmation_store",
    "ConversationMemory",
    "load_conversation_memory",
    "save_conversation_memory",
    "update_memory_from_user_message",
    "update_memory_from_tool_result",
    "build_memory_context_block",
    "ConfirmationCryptoError",
    "encrypt_confirmation_token",
    "decrypt_confirmation_token",
    "hash_confirmation_token",
    "READ_ONLY_TOOLS",
    "SUPPORTED_LLM_PROVIDERS",
    "build_chat_model",
    "build_conversational_graph",
    "build_foundation_graph",
    "classify_confirmation_reply",
    "enforce_budget_on_tool_args",
    "extract_explicit_budget",
    "inspect_llm_config",
    "run_conversational_turn",
    "run_order_agent_turn",
    "validate_llm_config",
]
