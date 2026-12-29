"""TriCall orchestration with run metrics and optional execution traces."""
from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from dataclasses import replace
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
    RunTrace,
    StepProposal,
    StepOutcome,
    TokenUsage,
    TraceLevel,
    TraceStatus,
    TraceSummary,
)
from .control.policies import BudgetStop, HarnessConfig, RunBudget
from .core.model_call import ModelAttempt, model_attempt
from .core.phase_json import format_correction
from .core.context import CompactContextBuilder, capture_context_warnings
from .core.ports import Answerer, ChatModel, Evaluator, Planner, TraceExporter
from .capabilities.registry import CapabilityRegistry
from .control.admission import Admission, PythonReplanner
from .runtime.executor import RuntimeExecutor
from .core.trace import TraceRecorder, validate_trace_level
from .planner import PromptPlanner
from .evaluator import PromptEvaluator
from .answer import PromptAnswerer


class TriCallHarness:
    """Planner -> Runtime -> Evaluator -> [Python Replanner] -> Answer.

    Normal runs have one planning phase, one evaluation per execution round
    and one answer. Optional JSON correction attempts consume the same run
    budgets. The default full trace preserves the exact phase messages,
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
        trace_level: TraceLevel = "full",
    ) -> None:
        self.trace_level = validate_trace_level(trace_level)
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
        budget = RunBudget(self.config, started)
        run_id = uuid.uuid4().hex
        config_snapshot = {
            "max_replans": self.config.max_replans,
            "max_steps_per_round": self.config.max_steps_per_round,
            "max_total_steps": self.config.max_total_steps,
            "stop_on_failure": self.config.stop_on_failure,
            "max_llm_calls": self.config.max_llm_calls,
            "max_total_tokens": self.config.max_total_tokens,
            "max_duration_seconds": self.config.max_duration_seconds,
            "allow_json_wrappers": self.config.allow_json_wrappers,
            "max_format_retries": self.config.max_format_retries,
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
            trace_level=self.trace_level,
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

        def finish_run(
            status: TraceStatus, duration_ms: float,
        ) -> tuple[TraceSummary, RunTrace | None, Exception | None]:
            metrics, execution = trace.finish(
                status=status, stop_reason=current_stop_reason, duration_ms=duration_ms,
            )
            export_error = None
            if self.trace_exporter is not None and execution is not None:
                export_started = time.perf_counter()
                try:
                    self.trace_exporter.export(execution)
                except Exception as exc:
                    export_error = exc
                # The exported snapshot cannot contain the duration of its own write.
                metrics = replace(metrics, export_duration_ms=(time.perf_counter() - export_started) * 1000)
            return metrics, execution, export_error

        def call_phase(
            phase: str,
            callback: Callable[[], Any],
            required_type: Callable[[Any], bool],
            *,
            round_index: int | None = None,
        ) -> tuple[Any, str | None]:
            correction = ""
            while True:
                budget.check()
                settings = ModelAttempt(budget.check, self.config.allow_json_wrappers, correction)
                phase_started = time.perf_counter()
                trace.record("phase_started", phase=phase, round_index=round_index,
                             format_retry=bool(correction))
                usage = TokenUsage.unavailable()
                call_data = None
                failure = None
                with capture_context_warnings() as warnings, model_attempt(settings):
                    try:
                        response = callback()
                        if isinstance(response, PhaseResponse):
                            value = response.value
                            if not isinstance(response.usage, TokenUsage):
                                raise ContractError("PhaseResponse.usage must be TokenUsage")
                            usage = response.usage
                            if response.model_call is not None and not isinstance(response.model_call, ModelCallData):
                                raise ContractError("PhaseResponse.model_call must be ModelCallData")
                            call_data = response.model_call
                        else:
                            value = response
                        if not required_type(value):
                            raise ContractError(f"{phase} returned a value outside its typed contract")
                    except BudgetStop as stop:
                        # Context preparation took the remaining time. Attribute it
                        # to this stage without fabricating a model call or usage.
                        duration_ms = (time.perf_counter() - phase_started) * 1000
                        trace.record_stage(phase, duration_ms, status="interrupted",
                                           round_index=round_index, context_warnings=tuple(sorted(warnings)))
                        trace.record("phase_interrupted", phase=phase, round_index=round_index,
                                     duration_ms=round(duration_ms, 2), stop_reason=stop.reason)
                        raise
                    except Exception as exc:
                        failure = exc
                        failed_call = (exc.call_data if isinstance(exc, ModelCallError)
                                       else getattr(exc, "model_call_data", None))
                        if isinstance(failed_call, ModelCallData):
                            call_data = failed_call
                            if not isinstance(call_data.usage, TokenUsage):
                                call_data = replace(call_data, usage=TokenUsage.unavailable())
                            usage = call_data.usage

                call_id = trace.record_model_call(phase, round_index, call_data) if call_data else None
                budget.charge(usage)
                duration_ms = (time.perf_counter() - phase_started) * 1000
                trace.record_stage(
                    phase, duration_ms, usage=usage, model_call_id=call_id,
                    round_index=round_index, status="completed" if failure is None else "failed",
                    context_warnings=tuple(sorted(warnings)), format_retry=bool(correction),
                )
                details = dict(
                    phase=phase, round_index=round_index, model_call_id=call_id,
                    duration_ms=round(duration_ms, 2), format_retry=bool(correction),
                    prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                    total_tokens=usage.total_tokens, token_usage_reported=usage.reported,
                )
                if failure is None:
                    trace.record("phase_completed", **details)
                    return value, call_id

                built_in_json = ((phase == "planner" and type(self.planner) is PromptPlanner)
                                 or (phase == "evaluator" and type(self.evaluator) is PromptEvaluator))
                if (built_in_json and not correction and self.config.max_format_retries
                        and isinstance(failure, ContractError) and failure.format_error):
                    trace.record("phase_format_error", error_type=type(failure).__name__, **details)
                    # Never interpolate untrusted model text into system instructions.
                    correction = format_correction(failure, phase=phase)
                    continue

                trace.record("phase_failed", error_type=type(failure).__name__, **details)
                trace.record("run_failed", phase=phase)
                metrics, partial_trace, export_error = finish_run(
                    "failed", (time.perf_counter() - started) * 1000,
                )
                raise PhaseExecutionError(
                    phase, run_id, trace.snapshot(), execution_trace=partial_trace,
                    trace_export_error=export_error, metrics=metrics,
                ) from failure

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

        def run_rounds() -> str:
            proposals, _ = call_phase(
                "planner",
                lambda: self.planner.plan(request, catalog),
                lambda value: isinstance(value, (list, tuple)) and all(
                    isinstance(proposal, StepProposal) for proposal in value
                ),
            )
            budget.check()
            pending = admit(proposals, source="planner", round_index=0).steps
            stop_reason = "no_additional_steps"

            for round_index in range(self.config.max_replans + 1):
                trace.record("round_started", round_index=round_index, step_count=len(pending))
                failed_in_round = False
                for step in pending:
                    budget.check()
                    outcome = executor.execute(
                        step,
                        allowed_scopes=scopes,
                        trace=trace, budget=budget,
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

                budget.check()
                # Keep one slot for Answer instead of starting a round we cannot finish.
                if not budget.has_calls(2):
                    stop_reason = "llm_call_budget_exhausted"
                    trace.record_replan(ReplanTrace(
                        round_index=round_index, evaluator_call_id=evaluator_call_id,
                        proposals=assessment.additional_steps, admitted=(), rejected=(),
                        admission_index=None, status="blocked_call_budget", duration_ms=0.0,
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
            return stop_reason

        try:
            stop_reason = run_rounds()
            current_stop_reason = stop_reason
            answer, _ = call_phase(
                "answer",
                lambda: self.answerer.answer(request, tuple(outcomes), tuple(evaluations), stop_reason),
                lambda value: isinstance(value, str),
            )
        except BudgetStop as stop:
            current_stop_reason = stop_reason = stop.reason
            answer = ""
        trace.record("run_stopped", stop_reason=stop_reason)
        duration_ms = (time.perf_counter() - started) * 1000
        trace.record(
            "run_completed",
            duration_ms=round(duration_ms, 2),
            total_steps=len(outcomes),
            total_tokens=trace.total_usage.total_tokens,
            token_usage_reported=trace.total_usage.reported,
        )
        metrics, execution_trace, export_error = finish_run("completed", duration_ms)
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
            metrics=metrics,
        )
        if export_error is not None:
            raise TraceExportError(run_id, result) from export_error
        return result


class Agent(TriCallHarness):
    """Assemble the standard three phases with an application-supplied model.

    Listing a function in tools, skills or retrievers explicitly declares it
    public and read-only. For scoped or side-effecting handlers, supply a
    CapabilityRegistry instead. Permissions are still granted per run.
    """

    def __init__(
        self,
        *,
        model: ChatModel,
        domain_prompt: str | None = None,
        planner_prompt: str | None = None,
        evaluator_prompt: str | None = None,
        answer_prompt: str | None = None,
        tools: Iterable[Callable[..., Any]] = (),
        skills: Iterable[Callable[..., Any]] = (),
        retrievers: Iterable[Callable[..., Any]] = (),
        registry: CapabilityRegistry | None = None,
        context: CompactContextBuilder | None = None,
        config: HarnessConfig | None = None,
        trace_exporter: TraceExporter | None = None,
        trace_level: TraceLevel = "full",
    ) -> None:
        if not callable(getattr(model, "complete", None)):
            raise TypeError("model must provide complete(messages, *, json_object=False)")
        if registry is None:
            registry = CapabilityRegistry()
            for handler in tools:
                registry._register_public_read("tool", handler)
            for handler in skills:
                registry._register_public_read("skill", handler)
            for handler in retrievers:
                registry._register_public_read("retrieval", handler)
        elif not isinstance(registry, CapabilityRegistry):
            raise TypeError("registry must be a CapabilityRegistry")
        elif tools or skills or retrievers:
            raise ValueError("Supply either registry or tools/skills/retrievers")

        def instructions(specific: str | None) -> str:
            parts = (domain_prompt, specific)
            if any(part is not None and not isinstance(part, str) for part in parts):
                raise TypeError("Agent prompts must be strings or None")
            return "\n\n".join(part.strip() for part in parts if part and part.strip())

        super().__init__(
            planner=PromptPlanner(model, context, domain_prompt=instructions(planner_prompt)),
            evaluator=PromptEvaluator(model, context, domain_prompt=instructions(evaluator_prompt)),
            answerer=PromptAnswerer(model, context, domain_prompt=instructions(answer_prompt)),
            registry=registry,
            config=config,
            trace_exporter=trace_exporter,
            trace_level=trace_level,
        )
