"""TriCall Harness — A boundary-based Harness philosophy."""
from .context import CompactContextBuilder, ContextLimits
from .engine import TriCallHarness
from .errors import ContractError, PhaseExecutionError, TriCallError
from .models import (
    AgentRequest, CapabilitySpec, ChatMessage, Evaluation, PhaseResponse, PlanStep,
    RunResult, StepOutcome, StepProposal, TokenUsage, TraceEvent,
)
from .phases import PromptAnswerer, PromptEvaluator, PromptPlanner
from .policies import HarnessConfig, RetryPolicy
from .registry import CapabilityRegistry

__all__ = [
    "AgentRequest", "CapabilityRegistry", "CapabilitySpec", "ChatMessage",
    "CompactContextBuilder", "ContextLimits", "ContractError", "Evaluation",
    "HarnessConfig", "PhaseExecutionError", "PhaseResponse", "PlanStep",
    "PromptAnswerer", "PromptEvaluator", "PromptPlanner", "RetryPolicy",
    "RunResult", "StepOutcome", "StepProposal", "TokenUsage", "TraceEvent",
    "TriCallError", "TriCallHarness",
]
