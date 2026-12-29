"""Model-agnostic LLM adapter."""

from fraud_workbench.llm.adapter import (
    LLMAdapter,
    LLMResponse,
    get_adapter,
    get_analyst_adapter,
    get_auditor_adapter,
)

__all__ = [
    "LLMAdapter",
    "LLMResponse",
    "get_adapter",
    "get_analyst_adapter",
    "get_auditor_adapter",
]
