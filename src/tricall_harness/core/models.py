"""Typed, serializable contracts shared across the Harness."""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field, fields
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
    "llm_call_budget_exhausted",
    "token_budget_exhausted",
    "token_usage_unavailable",
    "duration_budget_exhausted",
]
TraceStatus = Literal["completed", "failed"]
TraceLevel = Literal["off", "minimal", "standard", "full"]
CaptureLevel = Literal["transport", "phase_boundary"]

_CAPABILITY_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,127}$")


def _check_argument_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ContractError("All argument object keys must be strings")
            _check_argument_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_argument_keys(item)


def _check_arguments(arguments: dict[str, Any]) -> None:
    if not isinstance(arguments, dict):
        raise ContractError("Step arguments must be an object with string keys")
    try:
        # Reject cycles before walking nested keys. JSON would silently stringify numeric keys.
        json.dumps(arguments, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ContractError("Step arguments must be finite, JSON-compatible values") from exc
    _check_argument_keys(arguments)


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
    duration_percent: float = 0.0
    model_duration_ms: float = 0.0


@dataclass(frozen=True)
class PhaseMetrics:
    """One semantic invocation, including failed calls and repeated evaluations."""

    phase: str
    round_index: int | None
    status: Literal["completed", "failed", "interrupted"]
    duration_ms: float
    model_duration_ms: float | None
    token_usage: TokenUsage
    context_warnings: tuple[str, ...] = ()
    format_retry: bool = False


@dataclass(frozen=True)
class TraceSummary:
    """Content-free run metrics, available even when tracing is off."""

    duration_ms: float
    total_steps: int
    total_llm_calls: int
    token_usage: TokenUsage
    stages: dict[str, StageStatistics]
    run_id: str = ""
    status: TraceStatus = "completed"
    stop_reason: str | None = None
    trace_level: TraceLevel = "full"
    total_replans: int = 0
    total_retries: int = 0
    total_format_retries: int = 0
    failed_steps: int = 0
    rejected_steps: int = 0
    reported_llm_calls: int = 0
    model_duration_ms: float = 0.0
    other_duration_ms: float = 0.0
    export_duration_ms: float | None = None
    phases: tuple[PhaseMetrics, ...] = ()
    usage_coverage: Literal["complete", "partial", "unavailable"] = field(init=False)
    non_model_duration_ms: float = field(init=False)

    def __post_init__(self) -> None:
        usage = self.token_usage
        coverage = "unavailable"
        if usage.reported:
            coverage = "complete"
        elif (usage.prompt_tokens or usage.completion_tokens or usage.total_tokens
              or any(p.token_usage.reported for p in self.phases)):
            coverage = "partial"
        object.__setattr__(self, "usage_coverage", coverage)
        object.__setattr__(self, "non_model_duration_ms", max(0.0, self.duration_ms - self.model_duration_ms))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def estimate_cost(self, *, input_per_million: float, output_per_million: float) -> float | None:
        """Estimate using one host-supplied rate pair. Unknown usage has no price."""
        for rate in (input_per_million, output_per_million):
            if type(rate) not in (int, float) or not math.isfinite(rate) or rate < 0:
                raise ValueError("Token rates must be finite non-negative numbers")
        usage = self.token_usage
        if not usage.reported:
            return None
        return (usage.prompt_tokens * input_per_million
                + usage.completion_tokens * output_per_million) / 1_000_000

    def report(self) -> str:
        """Render a plain-text report using only operational metrics."""
        usage = self.token_usage
        calls = f"LLM calls {self.total_llm_calls}  Usage {self.usage_coverage}"
        if self.total_llm_calls:
            calls += f"  Fully reported calls {self.reported_llm_calls}/{self.total_llm_calls}"
        label_width = 30 if self.total_format_retries or any(
            p.status == "interrupted" for p in self.phases
        ) else 20
        lines = [
            f"TriCall  {self.run_id}  {self.status}  {self.stop_reason or '-'}",
            f"Steps {self.total_steps}  Failed {self.failed_steps}  Rejected {self.rejected_steps}  "
            f"Retries {self.total_retries}  Replans {self.total_replans}  Format retries {self.total_format_retries}",
            calls,
            "",
            f"{'Stage':<{label_width}}{'Time ms':>11}{'Share':>9}{'Model ms':>11}"
            f"{'Input':>10}{'Output':>10}{'Tokens':>10}",
        ]

        def row(label: str, elapsed: float, model: float | None, tokens: TokenUsage | None) -> str:
            share = 100 * elapsed / self.duration_ms if self.duration_ms else 0
            model_time = "-" if model is None else f"{model:.3f}"
            counts = ("-", "-", "-")
            if tokens is not None:
                values = (tokens.prompt_tokens, tokens.completion_tokens, tokens.total_tokens)
                counts = tuple(str(n) if tokens.reported else (f"{n}?" if n else "?") for n in values)
            return (f"{label:<{label_width}}{elapsed:>11.3f}{share:>8.1f}%{model_time:>11}"
                    + "".join(f"{n:>10}" for n in counts))

        warnings = []
        for name, stage in self.stages.items():
            if name in ("runtime", "replanner"):
                lines.append(row(name.title(), stage.duration_ms, None, None))
            else:
                for phase in self.phases:
                    if phase.phase != name:
                        continue
                    label = name.title()
                    if phase.round_index is not None:
                        label += f" #{phase.round_index + 1}"
                    if phase.format_retry:
                        label += " retry"
                    if phase.status != "completed":
                        label += f" {phase.status}"
                    tokens = None if phase.status == "interrupted" else phase.token_usage
                    lines.append(row(label, phase.duration_ms, phase.model_duration_ms, tokens))
                    if phase.context_warnings:
                        warnings.append(f"  {label}  {', '.join(phase.context_warnings)}")
        lines.append(row("Other", self.other_duration_ms, None, None))
        lines.append(row("Total", self.duration_ms, self.model_duration_ms, usage))
        lines.append(f"Outside recorded model calls {self.non_model_duration_ms:.3f} ms (includes runtime)")
        if not usage.reported:
            lines.append("? marks missing usage or a known subtotal from incomplete reporting.")
        if warnings:
            lines.extend(["Context limits reached", *warnings])
        if self.export_duration_ms is not None:
            lines.append(f"Trace export {self.export_duration_ms:.3f} ms (outside total)")
        return "\n".join(lines)


def _json_fields(record: Any) -> dict[str, Any]:
    """Let json traverse nested records without asdict copying all the evidence again."""
    return {item.name: getattr(record, item.name) for item in fields(record)}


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
    trace_level: TraceLevel = "full"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self, default=_json_fields, ensure_ascii=False, indent=indent)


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
    metrics: TraceSummary | None = None

    def report(self) -> str:
        """Return the run report without printing or exposing business content."""
        if self.metrics is not None:
            return self.metrics.report()
        if self.execution_trace is not None:
            return self.execution_trace.summary.report()
        return f"TriCall  {self.run_id}  {self.stop_reason}  {self.duration_ms:.3f} ms"

    @property
    def sufficient(self) -> bool:
        return self.stop_reason == "sufficient"

    def to_dict(self) -> dict[str, Any]:
        """Return the business result, including raw evidence at every trace level."""
        return asdict(self)

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self, default=_json_fields, ensure_ascii=False, indent=indent)
