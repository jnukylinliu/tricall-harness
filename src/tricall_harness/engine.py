"""Boundary-first TriCall orchestration; no business-specific dependencies."""
from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from typing import Any, Callable, Iterable, TypeVar

from .core.errors import ContractError, PhaseExecutionError
from .core.models import (
    AgentRequest, ChatMessage, Evaluation, PhaseResponse, RunResult, StepProposal,
    StepOutcome, TokenUsage,
)
from .control.policies import HarnessConfig
from .core.ports import Answerer, Evaluator, Planner
from .capabilities.registry import CapabilityRegistry
from .control.admission import Admission, PythonReplanner
from .runtime.executor import RuntimeExecutor
from .core.trace import TraceRecorder

T = TypeVar("T")


class TriCallHarness:
    """Planner -> Runtime -> Evaluator -> [Python Replanner] -> Answer.

    Planner and Answer are called once in a successful run; Evaluator runs
    once after each execution round. `max_replans` caps *additional rounds*,
    not total LLM calls. No Step-level LLM replanning is performed.
    """

    def __init__(
        self, *, planner: Planner, evaluator: Evaluator, answerer: Answerer,
        registry: CapabilityRegistry, config: HarnessConfig | None = None,
    ) -> None:
        self.planner = planner
        self.evaluator = evaluator
        self.answerer = answerer
        self.registry = registry
        self.config = config or HarnessConfig()

    def run(
        self, question: str, *, history: Sequence[ChatMessage] = (),
        allowed_scopes: Iterable[str] = (),
        allow_side_effects: bool = False,
    ) -> RunResult:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be nonempty text")
        if not all(isinstance(item, ChatMessage) for item in history):
            raise ContractError("history must contain ChatMessage objects")
        if type(allow_side_effects) is not bool:
            raise ValueError("allow_side_effects must be a bool")
        if isinstance(allowed_scopes, str):
            raise ValueError("allowed_scopes must be an iterable of scope names, not a string")
        scopes = tuple(allowed_scopes)
        if not all(isinstance(s, str) and s.strip() for s in scopes):
            raise ValueError("allowed_scopes must contain nonempty strings")

        request = AgentRequest(question=question, history=tuple(history))
        started = time.monotonic()
        run_id = uuid.uuid4().hex
        trace = TraceRecorder(run_id)
        trace.record(
            "run_started", allowed_scopes_count=len(set(scopes) | {"public"}),
            side_effects_enabled=allow_side_effects,
        )
        catalog = self.registry.catalog(scopes, allow_side_effects=allow_side_effects)
        trace.record("catalog_prepared", capability_count=len(catalog))

        usage = TokenUsage()

        def call_phase(phase: str, callback: Callable[[], Any], required_type: Any) -> Any:
            nonlocal usage
            phase_start = time.monotonic()
            trace.record("phase_started", phase=phase)
            try:
                response = callback()
                if isinstance(response, PhaseResponse):
                    value = response.value
                    phase_usage = response.usage
                    if not isinstance(phase_usage, TokenUsage):
                        raise ContractError("PhaseResponse.usage must be TokenUsage")
                else:
                    value = response
                    phase_usage = TokenUsage()
                if not required_type(value):
                    raise ContractError(f"{phase} returned a value outside its typed contract")
                usage = usage + phase_usage
                trace.record("phase_completed", phase=phase,
                             duration_ms=round((time.monotonic() - phase_start) * 1000, 2),
                             prompt_tokens=phase_usage.prompt_tokens,
                             completion_tokens=phase_usage.completion_tokens,
                             total_tokens=phase_usage.total_tokens)
                return value
            except Exception as exc:
                trace.record("phase_failed", phase=phase, error_type=type(exc).__name__)
                raise PhaseExecutionError(phase, run_id, trace.snapshot()) from exc

        proposals = call_phase(
            "planner", lambda: self.planner.plan(request, catalog),
            lambda value: isinstance(value, (list, tuple)) and all(
                isinstance(p, StepProposal) for p in value),
        )

        replanner = PythonReplanner(self.registry)
        executor = RuntimeExecutor(self.registry, self.config.retry)
        seen: set[str] = set()
        next_id = 1
        outcomes: list[StepOutcome] = []
        evaluations: list[Evaluation] = []

        def admit(batch: Sequence[StepProposal]) -> Admission:
            nonlocal next_id
            remaining = max(0, self.config.max_total_steps - (next_id - 1))
            admission = replanner.admit(
                batch, allowed_scopes=scopes, seen=seen,
                allow_side_effects=allow_side_effects,
                max_new_steps=min(self.config.max_steps_per_round, remaining),
                next_step_id=next_id,
            )
            next_id = admission.next_step_id
            for step in admission.steps:
                trace.record("step_admitted", step_id=step.step_id,
                             kind=step.kind, name=step.name)
            for rejected in admission.rejected:
                trace.record("step_rejected", kind=rejected.kind,
                             name=rejected.name, reason=rejected.reason)
            return admission

        pending = admit(proposals).steps
        stop_reason: str = "no_additional_steps"

        for round_index in range(self.config.max_replans + 1):
            trace.record("round_started", round_index=round_index, step_count=len(pending))
            failed_in_round = False
            for step in pending:
                outcome = executor.execute(
                    step, allowed_scopes=scopes, trace=trace,
                    allow_side_effects=allow_side_effects,
                )
                outcomes.append(outcome)
                if outcome.status == "failed":
                    failed_in_round = True
                    if self.config.stop_on_failure:
                        break

            assessment = call_phase(
                "evaluator",
                lambda: self.evaluator.evaluate(request, tuple(outcomes), catalog, round_index),
                lambda value: isinstance(value, Evaluation),
            )
            evaluations.append(assessment)
            trace.record("evaluation_recorded", round_index=round_index,
                         sufficient=assessment.sufficient,
                         additional_step_count=len(assessment.additional_steps))

            if assessment.sufficient:
                stop_reason = "sufficient"
                break
            if failed_in_round and self.config.stop_on_failure:
                stop_reason = "execution_stopped"
                break
            if round_index >= self.config.max_replans:
                stop_reason = "max_replans"
                break
            if not assessment.additional_steps:
                stop_reason = "no_additional_steps"
                break
            if next_id - 1 >= self.config.max_total_steps:
                stop_reason = "step_budget_exhausted"
                break
            pending = admit(assessment.additional_steps).steps
            if not pending:
                stop_reason = "no_executable_steps"
                break
            trace.record("replan_accepted", round_index=round_index, new_steps=len(pending))

        trace.record("run_stopped", stop_reason=stop_reason)
        answer = call_phase(
            "answer",
            lambda: self.answerer.answer(request, tuple(outcomes),
                                         tuple(evaluations), stop_reason),
            lambda value: isinstance(value, str),
        )
        duration = (time.monotonic() - started) * 1000
        trace.record("run_completed", duration_ms=round(duration, 2),
                     total_steps=len(outcomes), total_tokens=usage.total_tokens)
        return RunResult(
            run_id=run_id, answer=answer, stop_reason=stop_reason,
            steps=tuple(outcomes), evaluations=tuple(evaluations),
            trace=trace.snapshot(), usage=usage, duration_ms=duration,
        )
