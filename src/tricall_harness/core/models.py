"""Typed, serializable contracts shared across the Harness."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Generic, Literal, TypeVar

from .errors import ContractError

StepKind = Literal["tool", "skill", "retrieval"]
StepStatus = Literal["completed", "failed"]
StopReason = Literal[
    "sufficient",
    "no_additional_steps",
    "no_executable_steps",
    "max_replans",
    "step_budget_exhausted",
    "execution_stopped",
]
TraceStatus = Literal["completed", "failed"]
CaptureLevel = Literal["transport", "phase_boundary"]

_CAPABILITY_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")


def _check_arguments(arguments: dict[str, Any]) -> None:
    if not isinstance(arguments, dict) or not all(isinstance(k, str) for k in arguments):
        raise ContractError("Step arguments must be an object with string keys")
    try:
        json.dumps(arguments, allow_nan=False)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ContractError("Step arguments must be finite, JSON-compatible values") from exc


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str

    def __post_init__(self) -> None:
        if self.role not in ("user", "assistant") or not isinstance(self.content, str):
            raise ContractError("History messages must have user/assistant roles and text content")


@dataclass(frozen=True)
class AgentRequest:
    question: str
    history: tuple[ChatMessage, ...] = ()


@dataclass(frozen=True)
class CapabilitySpec:
    kind: StepKind
    name: str
    description: str
    scope: str = "public"
    read_only: bool = True


@dataclass(frozen=True)
class StepProposal:
    """LLM-authored content. No step_id is accepted from a model."""

    kind: StepKind
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in ("tool", "skill", "retrieval"):
            raise ContractError(f"Unsupported step kind: {self.kind!r}")
        if not isinstance(self.name, str) or not _CAPABILITY_NAME.fullmatch(self.name):
            raise ContractError("Capability name must match [A-Za-z][A-Za-z0-9_.-]*")
        _check_arguments(self.arguments)


@dataclass(frozen=True)
class PlanStep:
    """Python-assigned ID plus validated proposal content."""

    step_id: str
    kind: StepKind
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class StepOutcome:
    step_id: str
    kind: StepKind
    name: str
    status: StepStatus
    attempts: int
    duration_ms: float
    output: Any = None
    error_type: str | None = None
    # The admitted inputs are part of the evidence reviewed by Evaluator.
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Evaluation:
    sufficient: bool
    reason: str
    additional_steps: tuple[StepProposal, ...] = ()

    def __post_init__(self) -> None:
        if type(self.sufficient) is not bool or not isinstance(self.reason, str):
            raise ContractError("Evaluation requires a boolean sufficient and string reason")
        if not isinstance(self.additional_steps, tuple) or not all(
            isinstance(s, StepProposal) for s in self.additional_steps
        ):
            raise ContractError("additional_steps must be a tuple of StepProposal")
        if self.sufficient and self.additional_steps:
            raise ContractError("sufficient=true requires additional_steps=[]")


@dataclass(frozen=True)
class TokenUsage:
    """Provider-reported token counts.

    Numeric zeroes remain useful for backwards compatibility. ``reported``
    distinguishes a real provider-reported zero from unavailable usage.
    Aggregation keeps the known numeric subtotal but marks the aggregate as
    unreported if any included phase lacked provider usage.
    """

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reported: bool = True

    def __post_init__(self) -> None:
        for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if type(self.reported) is not bool:
            raise ValueError("reported must be a bool")

    @classmethod
    def unavailable(cls) -> "TokenUsage":
        return cls(0, 0, 0, reported=False)

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        if not isinstance(other, TokenUsage):
            return NotImplemented
        return TokenUsage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
            self.total_tokens + other.total_tokens,
            reported=self.reported and other.reported,
        )


@dataclass(frozen=True)
class ModelCallData:
    """One model call as observed at the model-adapter boundary.

    ``request`` and ``response`` are native JSON-compatible objects when the
    adapter exposes them. The body strings preserve the exact serialized HTTP
    JSON bodies. Authorization headers and API keys are deliberately excluded.
    """

    request: Any
    response: Any = None
    request_body: str | None = None
    response_body: str | None = None
    response_body_base64: str | None = None
    parsed_response: Any = None
    model: str | None = None
    http_status: int | None = None
    duration_ms: float = 0.0
    status: TraceStatus = "completed"
    capture_level: CaptureLevel = "transport"
    usage: TokenUsage = field(default_factory=TokenUsage.unavailable)
    transport_options: dict[str, Any] = field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class ModelCompletion:
    """Provider-neutral model reply plus optional transport-level capture."""

    text: str
    usage: TokenUsage = field(default_factory=TokenUsage.unavailable)
    call_data: ModelCallData | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class PhaseResponse(Generic[T]):
    value: T
    usage: TokenUsage = field(default_factory=TokenUsage.unavailable)
    model_call: ModelCallData | None = None


@dataclass(frozen=True)
class TraceEvent:
    run_id: str
    timestamp: str
    event: str
    details: dict[str, Any]


@dataclass(frozen=True)
class LLMCallTrace:
    call_id: str
    phase: str
    round_index: int | None
    request: Any
    response: Any
    request_body: str | None
    response_body: str | None
    response_body_base64: str | None
    parsed_response: Any
    model: str | None
    http_status: int | None
    duration_ms: float
    status: TraceStatus
    capture_level: CaptureLevel
    usage: TokenUsage
    transport_options: dict[str, Any] = field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class StepAttemptTrace:
    attempt: int
    status: StepStatus
    started_at: str
    completed_at: str
    duration_ms: float
    output: Any = None
    error_type: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class StepTrace:
    step_id: str
    round_index: int
    kind: StepKind
    name: str
    status: StepStatus
    arguments: dict[str, Any]
    output: Any
    attempts: tuple[StepAttemptTrace, ...]
    duration_ms: float
    started_at: str
    completed_at: str
    error_type: str | None = None
    error_message: str | None = None
    scope: str | None = None
    read_only: bool | None = None


@dataclass(frozen=True)
class AdmissionTrace:
    source: Literal["planner", "evaluator"]
    round_index: int
    proposals: tuple[StepProposal, ...]
    admitted: tuple[PlanStep, ...]
    rejected: tuple[Any, ...]
    duration_ms: float
    max_new_steps: int
    next_step_id: int


@dataclass(frozen=True)
class EvaluationTrace:
    round_index: int
    sufficient: bool
    reason: str
    additional_steps: tuple[StepProposal, ...]
    model_call_id: str | None = None


@dataclass(frozen=True)
class ReplanTrace:
    round_index: int
    evaluator_call_id: str | None
    proposals: tuple[StepProposal, ...]
    admitted: tuple[PlanStep, ...]
    rejected: tuple[Any, ...]
    admission_index: int | None
    status: str
    duration_ms: float


@dataclass(frozen=True)
class StageStatistics:
    stage: str
    duration_ms: float
    invocations: int
    llm_calls: int
    token_usage: TokenUsage | None


@dataclass(frozen=True)
class TraceSummary:
    duration_ms: float
    total_steps: int
    total_llm_calls: int
    token_usage: TokenUsage
    stages: dict[str, StageStatistics]


@dataclass(frozen=True)
class RunTrace:
    schema_version: str
    run_id: str
    status: TraceStatus
    started_at: str
    completed_at: str
    request: AgentRequest
    authorized_catalog: tuple[CapabilitySpec, ...]
    allowed_scopes: tuple[str, ...]
    allow_side_effects: bool
    config: dict[str, Any]
    stop_reason: str | None
    summary: TraceSummary
    llm_calls: tuple[LLMCallTrace, ...]
    admissions: tuple[AdmissionTrace, ...]
    steps: tuple[StepTrace, ...]
    evaluations: tuple[EvaluationTrace, ...]
    replans: tuple[ReplanTrace, ...]
    timeline: tuple[TraceEvent, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


@dataclass(frozen=True)
class RunResult:
    run_id: str
    answer: str
    stop_reason: str
    steps: tuple[StepOutcome, ...]
    evaluations: tuple[Evaluation, ...]
    trace: tuple[TraceEvent, ...]
    usage: TokenUsage
    duration_ms: float
    execution_trace: RunTrace | None = None

    @property
    def sufficient(self) -> bool:
        return self.stop_reason == "sufficient"

    def to_dict(self) -> dict[str, Any]:
        """Return the complete result, including the lossless execution trace."""
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
