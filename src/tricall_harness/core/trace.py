"""Run metrics and optional, level-specific execution records."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import math
from typing import Any, Literal, get_args

from .models import (
    AdmissionTrace,
    AgentRequest,
    CapabilitySpec,
    EvaluationTrace,
    LLMCallTrace,
    ModelCallData,
    PhaseMetrics,
    ReplanTrace,
    RunTrace,
    StageStatistics,
    StepTrace,
    TokenUsage,
    TraceEvent,
    TraceLevel,
    TraceStatus,
    TraceSummary,
)

STAGE_ORDER = ("planner", "runtime", "evaluator", "replanner", "answer")
_MINIMAL_EVENTS = frozenset({
    "run_started", "phase_completed", "phase_failed", "step_failed",
    "step_retry", "phase_format_error", "phase_interrupted", "run_stopped", "run_completed", "run_failed",
})
_EVENT_FIELDS = frozenset({
    "phase", "round_index", "duration_ms", "error_type", "status", "stop_reason", "format_retry",
    "prompt_tokens", "completion_tokens", "total_tokens", "token_usage_reported",
    "total_steps", "step_id", "attempt", "attempts", "step_count", "capability_count",
    "side_effects_enabled", "allowed_scopes_count", "kind", "source", "reason",
    "call_id", "model_call_id", "evaluator_call_id", "capture_level", "admitted",
    "rejected", "sufficient", "additional_step_count", "new_steps",
})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_trace_level(level: TraceLevel) -> TraceLevel:
    if level not in get_args(TraceLevel):
        raise ValueError("trace_level must be off, minimal, standard or full")
    return level


class TraceRecorder:
    """Count work independently of retention. Filter before storing or copying."""

    def __init__(
        self,
        run_id: str,
        *,
        request: AgentRequest | None = None,
        allowed_scopes: tuple[str, ...] = (),
        allow_side_effects: bool = False,
        config: dict[str, Any] | None = None,
        trace_level: TraceLevel = "full",
    ) -> None:
        self.run_id = run_id
        self.level = validate_trace_level(trace_level)
        self.started_at = utc_now()
        self.request = request if request is not None and self.level == "full" else AgentRequest("")
        self.authorized_catalog: tuple[CapabilitySpec, ...] = ()
        self.allowed_scopes = tuple(allowed_scopes) if self.level == "full" else ()
        self.allow_side_effects = allow_side_effects
        self.config = dict(config or {}) if self.level == "full" else {}
        self._events: list[TraceEvent] = []
        self._llm_calls: list[LLMCallTrace] = []
        self._admissions: list[AdmissionTrace] = []
        self._steps: list[StepTrace] = []
        self._evaluations: list[EvaluationTrace] = []
        self._replans: list[ReplanTrace] = []
        self._stage_duration = {name: 0.0 for name in STAGE_ORDER}
        self._stage_invocations = {name: 0 for name in STAGE_ORDER}
        self._stage_llm_calls = {name: 0 for name in STAGE_ORDER}
        self._stage_usage: dict[str, TokenUsage | None] = {name: None for name in STAGE_ORDER}
        self._total_usage = TokenUsage()
        self._phases: list[PhaseMetrics] = []
        self._call_ms: dict[str, float] = {}
        self._total_steps = 0
        self._failed_steps = 0
        self._retries = 0
        self._accepted_replans = 0
        self._rejected_steps = 0

    def set_catalog(self, catalog: tuple[CapabilitySpec, ...]) -> None:
        if self.level == "full":
            self.authorized_catalog = tuple(catalog)

    def record(self, event: str, **details: Any) -> None:
        if self.level == "off" or (self.level == "minimal" and event not in _MINIMAL_EVENTS):
            return
        if self.level != "full":
            details = {k: v for k, v in details.items() if k in _EVENT_FIELDS}
        self._events.append(TraceEvent(
            run_id=self.run_id,
            timestamp=utc_now(),
            event=event,
            details=details,
        ))

    def record_stage(
        self,
        stage: str,
        duration_ms: float,
        *,
        invocations: int = 1,
        usage: TokenUsage | None = None,
        model_call_id: str | None = None,
        round_index: int | None = None,
        status: TraceStatus | Literal["interrupted"] = "completed",
        context_warnings: tuple[str, ...] = (),
        format_retry: bool = False,
    ) -> None:
        if stage not in self._stage_duration:
            raise ValueError(f"Unknown Trace stage: {stage}")
        self._stage_duration[stage] += max(0.0, float(duration_ms))
        self._stage_invocations[stage] += invocations
        self._stage_llm_calls[stage] += int(model_call_id is not None)
        if usage is not None:
            current = self._stage_usage[stage]
            self._stage_usage[stage] = usage if current is None else current + usage
            self._total_usage = self._total_usage + usage
        if usage is not None or status == "interrupted":
            self._phases.append(PhaseMetrics(
                stage, round_index, status, duration_ms,
                self._call_ms[model_call_id] if model_call_id is not None else None,
                usage if usage is not None else TokenUsage.unavailable(),
                context_warnings, format_retry,
            ))

    def record_model_call(
        self,
        phase: str,
        round_index: int | None,
        call_data: ModelCallData,
    ) -> str:
        call_id = f"llm_{len(self._call_ms) + 1:04d}"
        duration = call_data.duration_ms
        self._call_ms[call_id] = (
            duration if type(duration) in (int, float) and math.isfinite(duration) and duration >= 0 else 0.0
        )
        if self.level in ("off", "minimal"):
            return call_id
        if self.level == "standard":
            # Adapter-provided fields can contain arbitrary provider text.
            call_data = ModelCallData(
                request=None, duration_ms=self._call_ms[call_id],
                status="completed" if call_data.status == "completed" else "failed",
                http_status=call_data.http_status if type(call_data.http_status) is int else None,
                capture_level="transport" if call_data.capture_level == "transport" else "phase_boundary",
                usage=call_data.usage if isinstance(call_data.usage, TokenUsage) else TokenUsage.unavailable(),
                error_type=call_data.error_type if isinstance(call_data.error_type, str)
                and call_data.error_type.isidentifier() else None,
            )
        else:
            call_data = deepcopy(call_data)
        self._llm_calls.append(LLMCallTrace(
            call_id=call_id,
            phase=phase,
            round_index=round_index,
            request=call_data.request,
            response=call_data.response,
            request_body=call_data.request_body,
            response_body=call_data.response_body,
            response_body_base64=call_data.response_body_base64,
            parsed_response=call_data.parsed_response,
            model=call_data.model,
            http_status=call_data.http_status,
            duration_ms=call_data.duration_ms,
            status=call_data.status,
            capture_level=call_data.capture_level,
            usage=call_data.usage,
            transport_options=(
                call_data.transport_options if isinstance(call_data.transport_options, dict) else {}
            ),
            error_type=call_data.error_type,
            error_message=call_data.error_message,
        ))
        self.record("llm_call_recorded", call_id=call_id, phase=phase,
                    round_index=round_index, status=call_data.status,
                    capture_level=call_data.capture_level)
        return call_id

    def record_admission(self, admission: AdmissionTrace) -> int | None:
        self._rejected_steps += len(admission.rejected)
        if self.level == "full":
            self._admissions.append(deepcopy(admission))
        elif self.level == "standard":
            # A rejected name is untrusted model text, unlike an admitted identifier.
            self._admissions.append(replace(
                admission, proposals=(),
                admitted=tuple(replace(step, arguments={}) for step in admission.admitted),
                rejected=tuple(replace(item, name="") for item in admission.rejected),
            ))
        self.record(
            "admission_completed", source=admission.source,
            round_index=admission.round_index, admitted=len(admission.admitted),
            rejected=len(admission.rejected), duration_ms=round(admission.duration_ms, 3),
        )
        return len(self._admissions) - 1 if self._admissions else None

    def record_step(self, step: StepTrace) -> None:
        self._total_steps += 1
        self._failed_steps += int(step.status == "failed")
        self._retries += max(0, len(step.attempts) - 1)
        if self.level == "full":
            self._steps.append(deepcopy(step))
        elif self.level == "standard":
            self._steps.append(replace(
                step, arguments={}, output=None, error_message=None, scope=None,
                attempts=tuple(replace(a, output=None, error_message=None) for a in step.attempts),
            ))

    def record_evaluation(self, evaluation: EvaluationTrace) -> None:
        if self.level == "full":
            self._evaluations.append(deepcopy(evaluation))
        elif self.level == "standard":
            self._evaluations.append(replace(evaluation, reason="", additional_steps=()))
        self.record("evaluation_recorded", round_index=evaluation.round_index,
                    sufficient=evaluation.sufficient,
                    additional_step_count=len(evaluation.additional_steps),
                    model_call_id=evaluation.model_call_id)

    def record_replan(self, replan: ReplanTrace) -> None:
        self._accepted_replans += int(replan.status == "accepted")
        if self.level == "full":
            self._replans.append(deepcopy(replan))
        elif self.level == "standard":
            admission = self._admissions[replan.admission_index] if replan.admission_index is not None else None
            self._replans.append(replace(
                replan, proposals=(), admitted=admission.admitted if admission else (),
                rejected=admission.rejected if admission else (),
            ))
        self.record("replan_recorded", round_index=replan.round_index,
                    status=replan.status, admitted=len(replan.admitted),
                    rejected=len(replan.rejected), duration_ms=round(replan.duration_ms, 3))

    @property
    def total_usage(self) -> TokenUsage:
        return self._total_usage

    def snapshot(self) -> tuple[TraceEvent, ...]:
        """Return the original lightweight event timeline."""
        return deepcopy(tuple(self._events))

    def finish(
        self,
        *,
        status: TraceStatus,
        stop_reason: str | None,
        duration_ms: float,
    ) -> tuple[TraceSummary, RunTrace | None]:
        completed_at = utc_now()
        stages = {
            name: StageStatistics(
                stage=name,
                duration_ms=round(self._stage_duration[name], 3),
                invocations=self._stage_invocations[name],
                llm_calls=self._stage_llm_calls[name],
                token_usage=self._stage_usage[name],
                duration_percent=100 * self._stage_duration[name] / duration_ms if duration_ms else 0.0,
                model_duration_ms=sum(p.model_duration_ms or 0.0 for p in self._phases if p.phase == name),
            )
            for name in STAGE_ORDER
        }
        summary = TraceSummary(
            duration_ms=round(float(duration_ms), 3),
            total_steps=self._total_steps,
            total_llm_calls=len(self._call_ms),
            token_usage=self._total_usage,
            stages=stages,
            run_id=self.run_id, status=status, stop_reason=stop_reason, trace_level=self.level,
            total_replans=self._accepted_replans, total_retries=self._retries,
            total_format_retries=sum(p.format_retry for p in self._phases),
            failed_steps=self._failed_steps, rejected_steps=self._rejected_steps,
            reported_llm_calls=sum(p.model_duration_ms is not None and p.token_usage.reported
                                   for p in self._phases),
            model_duration_ms=sum(self._call_ms.values()),
            other_duration_ms=max(0.0, duration_ms - sum(self._stage_duration.values())),
            phases=tuple(self._phases),
        )
        if self.level == "off":
            return summary, None
        return summary, RunTrace(
            schema_version="1.0",
            trace_level=self.level,
            run_id=self.run_id,
            status=status,
            started_at=self.started_at,
            completed_at=completed_at,
            request=self.request,
            authorized_catalog=self.authorized_catalog,
            allowed_scopes=self.allowed_scopes,
            allow_side_effects=self.allow_side_effects,
            config=dict(self.config),
            stop_reason=stop_reason,
            # Stage records are frozen, but the host can edit the metrics mapping.
            summary=replace(summary, stages=summary.stages.copy()),
            llm_calls=tuple(self._llm_calls),
            admissions=tuple(self._admissions),
            steps=tuple(self._steps),
            evaluations=tuple(self._evaluations),
            replans=tuple(self._replans),
            timeline=tuple(self._events),
        )
