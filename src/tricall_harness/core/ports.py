"""Dependency inversion: applications supply phase implementations."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, Sequence

from .models import (
    AgentRequest, CapabilitySpec, Evaluation, ModelCompletion, PhaseResponse, RunTrace, StepOutcome, StepProposal,
)


class ChatModel(Protocol):
    """Provider-independent interface for the three model-driven phases."""

    def complete(
        self, messages: Sequence[dict[str, str]], *, json_object: bool = False,
    ) -> ModelCompletion: ...


class Planner(Protocol):
    def plan(
        self, request: AgentRequest, catalog: Sequence[CapabilitySpec]
    ) -> Sequence[StepProposal] | PhaseResponse[Sequence[StepProposal]]: ...


class Evaluator(Protocol):
    def evaluate(
        self, request: AgentRequest, outcomes: Sequence[StepOutcome],
        catalog: Sequence[CapabilitySpec], round_index: int,
    ) -> Evaluation | PhaseResponse[Evaluation]: ...


class Answerer(Protocol):
    def answer(
        self, request: AgentRequest, outcomes: Sequence[StepOutcome],
        evaluations: Sequence[Evaluation], stop_reason: str,
    ) -> str | PhaseResponse[str]: ...


class TraceExporter(Protocol):
    """Application-owned destination for a complete or partial execution trace."""

    def export(self, trace: RunTrace) -> Path: ...
