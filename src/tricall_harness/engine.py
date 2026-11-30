"""Boundary-first TriCall orchestration with lossless execution observability."""
from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from typing import Any, Callable, Iterable

from .core.errors import ContractError, ModelCallError, PhaseExecutionError, TraceExportError
from .core.models import (
    AdmissionTrace,
    AgentRequest,
    ChatMessage,
    Evaluation,
    EvaluationTrace,
    ModelCallData,
    PhaseResponse,
    ReplanTrace,
    RunResult,
    StepProposal,
    StepOutcome,
    TokenUsage,
)
from .control.policies import HarnessConfig
from .core.ports import Answerer, Evaluator, Planner, TraceExporter
from .capabilities.registry import CapabilityRegistry
from .control.admission import Admission, PythonReplanner
from .runtime.executor import RuntimeExecutor
from .core.trace import TraceRecorder



class TriCallHarness:
    """Planner -> Runtime -> Evaluator -> [Python Replanner] -> Answer.

    Planner and Answer are called once in a successful run; Evaluator runs once
    after each execution round. ``max_replans`` caps additional rounds, not
    total LLM calls. The structured Trace preserves the exact phase messages,
    provider request/response bodies (when the adapter exposes them), admission
    decisions and every Tool/Skill/Retriever execution attempt.
    """

    def __init__(
        self,
        *,
        planner: Planner,
        evaluator: Evaluator,
        answerer: Answerer,
        registry: CapabilityRegistry,
        config: HarnessConfig | None = None,
        trace_exporter: TraceExporter | None = None,
    ) -> None:
        self.planner = planner
        self.evaluator = evaluator
        self.answerer = answerer
        self.registry = registry
        self.config = config or HarnessConfig()
        self.trace_exporter = trace_exporter

    def run(
        self,
        question: str,
        *,
        history: Sequence[ChatMessage] = (),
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
        started = time.perf_counter()
        run_id = uuid.uuid4().hex
        config_snapshot = {
            "max_replans": self.config.max_replans,
            "max_steps_per_round": self.config.max_steps_per_round,
            "max_total_steps": self.config.max_total_steps,
            "stop_on_failure": self.config.stop_on_failure,
            "retry": {
                "max_retries": self.config.retry.max_retries,
                "retry_on": [
                    f"{error_type.__module__}.{error_type.__qualname__}"
                    for error_type in self.config.retry.retry_on
                ],
            },
        }
        trace = TraceRecorder(
            run_id,
            request=request,
            allowed_scopes=scopes,
            allow_side_effects=allow_side_effects,
            config=config_snapshot,
        )
        trace.record(
            "run_started",
            allowed_scopes_count=len(set(scopes) | {"public"}),
            allowed_scopes=list(scopes),
            side_effects_enabled=allow_side_effects,
        )
        catalog = self.registry.catalog(scopes, allow_side_effects=allow_side_effects)
        trace.set_catalog(catalog)
        trace.record("catalog_prepared", capability_count=len(catalog))

        current_stop_reason: str | None = None

        def call_phase(
            phase: str,
            callback: Callable[[], Any],
            required_type: Callable[[Any], bool],
            *,
            round_index: int | None = None,
        ) -> tuple[Any, str | None]:
            phase_started = time.perf_counter()
            trace.record("phase_started", phase=phase, round_index=round_index)
            phase_usage = TokenUsage.unavailable()
            model_call_id: str | None = None
            try:
                response = callback()
                if isinstance(response, PhaseResponse):
                    value = response.value
                    phase_usage = response.usage
                    if not isinstance(phase_usage, TokenUsage):
                        raise ContractError("PhaseResponse.usage must be TokenUsage")
                    if response.model_call is not None:
                        model_call_id = trace.record_model_call(
                            phase, round_index, response.model_call
                        )
                else:
                    value = response

                if not required_type(value):
                    raise ContractError(f"{phase} returned a value outside its typed contract")

                duration_ms = (time.perf_counter() - phase_started) * 1000
                trace.record_stage(
                    phase,
                    duration_ms,
                    usage=phase_usage,
                    llm_calls=1 if model_call_id else 0,
                )
                trace.record(
                    "phase_completed",
                    phase=phase,
                    round_index=round_index,
                    duration_ms=round(duration_ms, 2),
                    prompt_tokens=phase_usage.prompt_tokens,
                    completion_tokens=phase_usage.completion_tokens,
                    total_tokens=phase_usage.total_tokens,
                    token_usage_reported=phase_usage.reported,
                    model_call_id=model_call_id,
                )
                return value, model_call_id
            except Exception as exc:
                duration_ms = (time.perf_counter() - phase_started) * 1000
                call_data = (
                    exc.call_data if isinstance(exc, ModelCallError)
                    else getattr(exc, "model_call_data", None)
                )
                if isinstance(call_data, ModelCallData):
                    phase_usage = call_data.usage
                    model_call_id = trace.record_model_call(
                        phase, round_index, call_data
                    )
                trace.record_stage(
                    phase,
                    duration_ms,
                    usage=phase_usage,
                    llm_calls=1 if model_call_id else 0,
                )
                trace.record(
                    "phase_failed",
                    phase=phase,
                    round_index=round_index,
                    error_type=type(exc).__name__,
                    model_call_id=model_call_id,
                )
                trace.record("run_failed", phase=phase)
                partial_trace = trace.snapshot_execution(
                    status="failed",
                    stop_reason=current_stop_reason,
                    duration_ms=(time.perf_counter() - started) * 1000,
                )
                export_error: Exception | None = None
                if self.trace_exporter is not None:
                    try:
                        self.trace_exporter.export(partial_trace)
                    except Exception as export_exc:
                        # Preserve the original model/phase failure and expose
                        # the secondary persistence error separately.
                        export_error = export_exc
                raise PhaseExecutionError(
                    phase,
                    run_id,
                    trace.snapshot(),
                    execution_trace=partial_trace,
                    trace_export_error=export_error,
                ) from exc

        planner_result, _planner_call_id = call_phase(
            "planner",
            lambda: self.planner.plan(request, catalog),
            lambda value: isinstance(value, (list, tuple)) and all(
                isinstance(proposal, StepProposal) for proposal in value
            ),
        )
        proposals = planner_result

        replanner = PythonReplanner(self.registry)
        executor = RuntimeExecutor(self.registry, self.config.retry)
        seen: set[str] = set()
        next_id = 1
        outcomes: list[StepOutcome] = []
        evaluations: list[Evaluation] = []

        def admit(
            batch: Sequence[StepProposal],
            *,
            source: str,
            round_index: int,
            evaluator_call_id: str | None = None,
        ) -> Admission:
            nonlocal next_id
            remaining = max(0, self.config.max_total_steps - (next_id - 1))
            max_new_steps = min(self.config.max_steps_per_round, remaining)
            admission_started = time.perf_counter()
            admission = replanner.admit(
                batch,
                allowed_scopes=scopes,
                seen=seen,
                allow_side_effects=allow_side_effects,
                max_new_steps=max_new_steps,
                next_step_id=next_id,
            )
            duration_ms = (time.perf_counter() - admission_started) * 1000
            next_id = admission.next_step_id
            stage = "runtime" if source == "planner" else "replanner"
            trace.record_stage(stage, duration_ms)

            for step in admission.steps:
                trace.record(
                    "step_admitted",
                    step_id=step.step_id,
                    kind=step.kind,
                    name=step.name,
                    source=source,
                    round_index=round_index,
                )
            for rejected in admission.rejected:
                trace.record(
                    "step_rejected",
                    kind=rejected.kind,
                    name=rejected.name,
                    reason=rejected.reason,
                    source=source,
                    round_index=round_index,
                )

            admission_record = AdmissionTrace(
                source=source,  # type: ignore[arg-type]
                round_index=round_index,
                proposals=tuple(batch),
                admitted=admission.steps,
                rejected=admission.rejected,
                duration_ms=duration_ms,
                max_new_steps=max_new_steps,
                next_step_id=admission.next_step_id,
            )
            admission_index = trace.record_admission(admission_record)

            if source == "evaluator":
                trace.record_replan(ReplanTrace(
                    round_index=round_index,
                    evaluator_call_id=evaluator_call_id,
                    proposals=tuple(batch),
                    admitted=admission.steps,
                    rejected=admission.rejected,
                    admission_index=admission_index,
                    status="accepted" if admission.steps else "no_executable_steps",
                    duration_ms=duration_ms,
                ))
            return admission

        pending = admit(proposals, source="planner", round_index=0).steps
        stop_reason = "no_additional_steps"

        for round_index in range(self.config.max_replans + 1):
            trace.record("round_started", round_index=round_index, step_count=len(pending))
            failed_in_round = False
            for step in pending:
                outcome = executor.execute(
                    step,
                    allowed_scopes=scopes,
                    trace=trace,
                    allow_side_effects=allow_side_effects,
                    round_index=round_index,
                )
                outcomes.append(outcome)
                if outcome.status == "failed":
                    failed_in_round = True
                    if self.config.stop_on_failure:
                        break

            assessment, evaluator_call_id = call_phase(
                "evaluator",
                lambda: self.evaluator.evaluate(
                    request, tuple(outcomes), catalog, round_index
                ),
                lambda value: isinstance(value, Evaluation),
                round_index=round_index,
            )
            evaluations.append(assessment)
            trace.record_evaluation(EvaluationTrace(
                round_index=round_index,
                sufficient=assessment.sufficient,
                reason=assessment.reason,
                additional_steps=assessment.additional_steps,
                model_call_id=evaluator_call_id,
            ))

            if assessment.sufficient:
                stop_reason = "sufficient"
                break
            if failed_in_round and self.config.stop_on_failure:
                stop_reason = "execution_stopped"
                break
            if round_index >= self.config.max_replans:
                stop_reason = "max_replans"
                if assessment.additional_steps:
                    trace.record_replan(ReplanTrace(
                        round_index=round_index,
                        evaluator_call_id=evaluator_call_id,
                        proposals=assessment.additional_steps,
                        admitted=(),
                        rejected=(),
                        admission_index=None,
                        status="blocked_max_replans",
                        duration_ms=0.0,
                    ))
                break
            if not assessment.additional_steps:
                stop_reason = "no_additional_steps"
                break
            if next_id - 1 >= self.config.max_total_steps:
                stop_reason = "step_budget_exhausted"
                trace.record_replan(ReplanTrace(
                    round_index=round_index,
                    evaluator_call_id=evaluator_call_id,
                    proposals=assessment.additional_steps,
                    admitted=(),
                    rejected=(),
                    admission_index=None,
                    status="blocked_step_budget",
                    duration_ms=0.0,
                ))
                break

            pending = admit(
                assessment.additional_steps,
                source="evaluator",
                round_index=round_index,
                evaluator_call_id=evaluator_call_id,
            ).steps
            if not pending:
                stop_reason = "no_executable_steps"
                break
            trace.record(
                "replan_accepted",
                round_index=round_index,
                new_steps=len(pending),
                evaluator_call_id=evaluator_call_id,
            )

        current_stop_reason = stop_reason
        trace.record("run_stopped", stop_reason=stop_reason)
        answer, _answer_call_id = call_phase(
            "answer",
            lambda: self.answerer.answer(
                request, tuple(outcomes), tuple(evaluations), stop_reason
            ),
            lambda value: isinstance(value, str),
        )
        duration_ms = (time.perf_counter() - started) * 1000
        trace.record(
            "run_completed",
            duration_ms=round(duration_ms, 2),
            total_steps=len(outcomes),
            total_tokens=trace.total_usage.total_tokens,
            token_usage_reported=trace.total_usage.reported,
        )
        execution_trace = trace.snapshot_execution(
            status="completed",
            stop_reason=stop_reason,
            duration_ms=duration_ms,
        )
        result = RunResult(
            run_id=run_id,
            answer=answer,
            stop_reason=stop_reason,
            steps=tuple(outcomes),
            evaluations=tuple(evaluations),
            trace=trace.snapshot(),
            usage=trace.total_usage,
            duration_ms=duration_ms,
            execution_trace=execution_trace,
        )
        if self.trace_exporter is not None:
            try:
                self.trace_exporter.export(execution_trace)
            except Exception as exc:
                # Do not make a completed Agent result inaccessible if saving
                # its trace fails. Expose it on the export exception.
                raise TraceExportError(run_id, result) from exc
        return result
