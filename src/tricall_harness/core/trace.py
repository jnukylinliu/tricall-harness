"""Lossless structured execution trace and backward-compatible event timeline."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import (
    AdmissionTrace,
    AgentRequest,
    CapabilitySpec,
    EvaluationTrace,
    LLMCallTrace,
    ModelCallData,
    ReplanTrace,
    RunTrace,
    StageStatistics,
    StepTrace,
    TokenUsage,
    TraceEvent,
    TraceSummary,
)

STAGE_ORDER = ("planner", "runtime", "evaluator", "replanner", "answer")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceRecorder:
    """Collects metadata events and complete structured execution evidence.

    Raw prompts, model responses, Tool arguments/outputs and exception messages
    are stored in the structured trace records. The lightweight event timeline
    intentionally contains only control-flow metadata.
    """

    def __init__(
        self,
        run_id: str,
        *,
        request: AgentRequest | None = None,
        allowed_scopes: tuple[str, ...] = (),
        allow_side_effects: bool = False,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.run_id = run_id
        self.started_at = utc_now()
        self.request = request or AgentRequest(question="")
        self.authorized_catalog: tuple[CapabilitySpec, ...] = ()
        self.allowed_scopes = tuple(allowed_scopes)
        self.allow_side_effects = allow_side_effects
        self.config = dict(config or {})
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

    def set_catalog(self, catalog: tuple[CapabilitySpec, ...]) -> None:
        self.authorized_catalog = tuple(catalog)

    def record(self, event: str, **details: Any) -> None:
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
        llm_calls: int = 0,
    ) -> None:
        if stage not in self._stage_duration:
            raise ValueError(f"Unknown Trace stage: {stage}")
        self._stage_duration[stage] += max(0.0, float(duration_ms))
        self._stage_invocations[stage] += invocations
        self._stage_llm_calls[stage] += llm_calls
        if usage is not None:
            current = self._stage_usage[stage]
            self._stage_usage[stage] = usage if current is None else current + usage
            self._total_usage = self._total_usage + usage

    def record_model_call(
        self,
        phase: str,
        round_index: int | None,
        call_data: ModelCallData,
    ) -> str:
        call_id = f"llm_{len(self._llm_calls) + 1:04d}"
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
            transport_options=dict(call_data.transport_options),
            error_type=call_data.error_type,
            error_message=call_data.error_message,
        ))
        self.record("llm_call_recorded", call_id=call_id, phase=phase,
                    round_index=round_index, status=call_data.status,
                    capture_level=call_data.capture_level)
        return call_id

    def record_admission(self, admission: AdmissionTrace) -> int:
        self._admissions.append(admission)
        index = len(self._admissions) - 1
        self.record(
            "admission_completed", source=admission.source,
            round_index=admission.round_index, admitted=len(admission.admitted),
            rejected=len(admission.rejected), duration_ms=round(admission.duration_ms, 3),
        )
        return index

    def record_step(self, step: StepTrace) -> None:
        self._steps.append(step)

    def record_evaluation(self, evaluation: EvaluationTrace) -> None:
        self._evaluations.append(evaluation)
        self.record("evaluation_recorded", round_index=evaluation.round_index,
                    sufficient=evaluation.sufficient,
                    additional_step_count=len(evaluation.additional_steps),
                    model_call_id=evaluation.model_call_id)

    def record_replan(self, replan: ReplanTrace) -> None:
        self._replans.append(replan)
        self.record("replan_recorded", round_index=replan.round_index,
                    status=replan.status, admitted=len(replan.admitted),
                    rejected=len(replan.rejected), duration_ms=round(replan.duration_ms, 3))

    @property
    def total_usage(self) -> TokenUsage:
        return self._total_usage

    def snapshot(self) -> tuple[TraceEvent, ...]:
        """Return the original lightweight event timeline."""
        return tuple(self._events)

    def snapshot_execution(
        self,
        *,
        status: str,
        stop_reason: str | None,
        duration_ms: float,
    ) -> RunTrace:
        completed_at = utc_now()
        stages = {
            name: StageStatistics(
                stage=name,
                duration_ms=round(self._stage_duration[name], 3),
                invocations=self._stage_invocations[name],
                llm_calls=self._stage_llm_calls[name],
                token_usage=self._stage_usage[name],
            )
            for name in STAGE_ORDER
        }
        summary = TraceSummary(
            duration_ms=round(float(duration_ms), 3),
            total_steps=len(self._steps),
            total_llm_calls=len(self._llm_calls),
            token_usage=self._total_usage,
            stages=stages,
        )
        return RunTrace(
            schema_version="1.0",
            run_id=self.run_id,
            status=status,  # type: ignore[arg-type]
            started_at=self.started_at,
            completed_at=completed_at,
            request=self.request,
            authorized_catalog=self.authorized_catalog,
            allowed_scopes=self.allowed_scopes,
            allow_side_effects=self.allow_side_effects,
            config=dict(self.config),
            stop_reason=stop_reason,
            summary=summary,
            llm_calls=tuple(self._llm_calls),
            admissions=tuple(self._admissions),
            steps=tuple(self._steps),
            evaluations=tuple(self._evaluations),
            replans=tuple(self._replans),
            timeline=tuple(self._events),
        )
