"""Typed, serializable boundaries shared across the core components."""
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
    # Captured admitted input, so the Evaluator can review inputs and outputs.
    # Appended with a default to preserve existing positional constructions.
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
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def __add__(self, other: TokenUsage) -> TokenUsage:
        return TokenUsage(
            self.prompt_tokens + other.prompt_tokens,
            self.completion_tokens + other.completion_tokens,
            self.total_tokens + other.total_tokens,
        )


@dataclass(frozen=True)
class ModelCompletion:
    """Provider-neutral model reply; used by ChatModel and concrete adapters."""

    text: str
    usage: TokenUsage = field(default_factory=TokenUsage)


T = TypeVar("T")


@dataclass(frozen=True)
class PhaseResponse(Generic[T]):
    value: T
    usage: TokenUsage = field(default_factory=TokenUsage)


@dataclass(frozen=True)
class TraceEvent:
    run_id: str
    timestamp: str
    event: str
    details: dict[str, Any]


@dataclass(frozen=True)
class RunResult:
    run_id: str
    answer: str
    stop_reason: StopReason
    steps: tuple[StepOutcome, ...]
    evaluations: tuple[Evaluation, ...]
    trace: tuple[TraceEvent, ...]
    usage: TokenUsage
    duration_ms: float

    @property
    def sufficient(self) -> bool:
        return self.stop_reason == "sufficient"

    def to_dict(self) -> dict[str, Any]:
        """Includes raw tool inputs and outputs: review sensitivity before sharing."""
        return asdict(self)
