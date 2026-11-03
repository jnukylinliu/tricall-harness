"""TriCall Harness — A boundary-based Harness philosophy."""
from .core.context import CompactContextBuilder, ContextLimits
from .engine import TriCallHarness
from .core.errors import ContractError, PhaseExecutionError, TriCallError
from .core.models import (
    AgentRequest, CapabilitySpec, ChatMessage, Evaluation, PhaseResponse, PlanStep,
    RunResult, StepOutcome, StepProposal, TokenUsage, TraceEvent,
)
from .planner import PromptPlanner
from .evaluator import PromptEvaluator
from .answer import PromptAnswerer
from .control.policies import HarnessConfig, RetryPolicy
from .capabilities.registry import CapabilityRegistry

__all__ = [
    "AgentRequest", "CapabilityRegistry", "CapabilitySpec", "ChatMessage",
    "CompactContextBuilder", "ContextLimits", "ContractError", "Evaluation",
    "HarnessConfig", "PhaseExecutionError", "PhaseResponse", "PlanStep",
    "PromptAnswerer", "PromptEvaluator", "PromptPlanner", "RetryPolicy",
    "RunResult", "StepOutcome", "StepProposal", "TokenUsage", "TraceEvent",
    "TriCallError", "TriCallHarness",
]
