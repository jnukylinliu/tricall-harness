"""TriCall Harness — A boundary-based Harness philosophy."""
from .core.context import CompactContextBuilder, ContextLimits
from .core.ports import TraceExporter
from .exporters import JsonFileTraceExporter
from .engine import TriCallHarness
from .core.errors import ContractError, ModelCallError, PhaseExecutionError, TraceExportError, TriCallError
from .core.models import (
    AdmissionTrace,
    AgentRequest,
    CapabilitySpec,
    ChatMessage,
    Evaluation,
    EvaluationTrace,
    LLMCallTrace,
    ModelCallData,
    PhaseResponse,
    PlanStep,
    ReplanTrace,
    RunResult,
    RunTrace,
    StageStatistics,
    StepAttemptTrace,
    StepOutcome,
    StepProposal,
    StepTrace,
    TokenUsage,
    TraceEvent,
    TraceSummary,
)
from .planner import PromptPlanner
from .evaluator import PromptEvaluator
from .answer import PromptAnswerer
from .control.policies import HarnessConfig, RetryPolicy
from .capabilities.registry import CapabilityRegistry

__all__ = [
    "AdmissionTrace", "AgentRequest", "CapabilityRegistry", "CapabilitySpec",
    "ChatMessage", "CompactContextBuilder", "ContextLimits", "ContractError",
    "Evaluation", "EvaluationTrace", "HarnessConfig", "JsonFileTraceExporter", "LLMCallTrace",
    "ModelCallData", "ModelCallError", "PhaseExecutionError", "PhaseResponse",
    "PlanStep", "PromptAnswerer", "PromptEvaluator", "PromptPlanner",
    "ReplanTrace", "RetryPolicy", "RunResult", "RunTrace", "StageStatistics",
    "StepAttemptTrace", "StepOutcome", "StepProposal", "StepTrace", "TokenUsage",
    "TraceEvent", "TraceExporter", "TraceExportError", "TraceSummary", "TriCallError", "TriCallHarness",
]
