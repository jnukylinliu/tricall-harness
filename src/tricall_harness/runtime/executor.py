"""Sequential execution with bounded retries and complete per-step Trace."""
from __future__ import annotations

import copy
import json
import time
from typing import Iterable

from ..core.models import (
    PlanStep,
    StepAttemptTrace,
    StepOutcome,
    StepTrace,
)
from ..control.policies import RetryPolicy, RunBudget
from ..capabilities.registry import CapabilityRegistry
from ..core.trace import TraceRecorder, utc_now


class RuntimeExecutor:
    def __init__(self, registry: CapabilityRegistry, retry: RetryPolicy) -> None:
        self.registry = registry
        self.retry = retry

    @staticmethod
    def _json_snapshot(value):
        """Validate the JSON contract, then deep-copy without changing Python types."""
        json.dumps(value, ensure_ascii=False, allow_nan=False)
        return copy.deepcopy(value)

    def execute(
        self,
        step: PlanStep,
        *,
        allowed_scopes: Iterable[str],
        trace: TraceRecorder,
        allow_side_effects: bool = False,
        round_index: int = 0,
        budget: RunBudget | None = None,
    ) -> StepOutcome:
        step_started_at = utc_now()
        step_started = time.perf_counter()
        arguments_snapshot = self._json_snapshot(step.arguments)
        cap = self.registry.resolve(
            step.kind,
            step.name,
            allowed_scopes,
            allow_side_effects=allow_side_effects,
        )

        if cap is None:
            completed_at = utc_now()
            duration_ms = (time.perf_counter() - step_started) * 1000
            trace.record("step_failed", step_id=step.step_id, reason="not_authorized")
            trace.record_step(StepTrace(
                step_id=step.step_id,
                round_index=round_index,
                kind=step.kind,
                name=step.name,
                status="failed",
                arguments=arguments_snapshot,
                output=None,
                attempts=(),
                duration_ms=duration_ms,
                started_at=step_started_at,
                completed_at=completed_at,
                error_type="NotAuthorized",
                error_message="Capability was no longer authorized at execution time",
            ))
            trace.record_stage("runtime", duration_ms)
            return StepOutcome(
                step.step_id, step.kind, step.name, "failed", 0, duration_ms,
                error_type="NotAuthorized", arguments=arguments_snapshot,
            )

        trace.record("step_started", step_id=step.step_id, kind=step.kind, name=step.name)
        attempt_records: list[StepAttemptTrace] = []
        attempts = 0
        if budget is not None:
            budget.check()
        while True:
            attempts += 1
            attempt_started_at = utc_now()
            attempt_started = time.perf_counter()
            try:
                # Handlers may edit nested inputs before raising. Retry the admitted values.
                output = cap.handler(**copy.deepcopy(arguments_snapshot))
                # The existing Runtime contract requires JSON-serializable output.
                output_snapshot = self._json_snapshot(output)
                attempt_duration = (time.perf_counter() - attempt_started) * 1000
                attempt_records.append(StepAttemptTrace(
                    attempt=attempts,
                    status="completed",
                    started_at=attempt_started_at,
                    completed_at=utc_now(),
                    duration_ms=attempt_duration,
                    output=output_snapshot,
                ))
                duration_ms = (time.perf_counter() - step_started) * 1000
                completed_at = utc_now()
                trace.record(
                    "step_completed",
                    step_id=step.step_id,
                    attempts=attempts,
                    duration_ms=round(duration_ms, 2),
                )
                trace.record_step(StepTrace(
                    step_id=step.step_id,
                    round_index=round_index,
                    kind=step.kind,
                    name=step.name,
                    status="completed",
                    arguments=arguments_snapshot,
                    output=output_snapshot,
                    attempts=tuple(attempt_records),
                    duration_ms=duration_ms,
                    started_at=step_started_at,
                    completed_at=completed_at,
                    scope=cap.spec.scope,
                    read_only=cap.spec.read_only,
                ))
                trace.record_stage("runtime", duration_ms)
                return StepOutcome(
                    step.step_id,
                    step.kind,
                    step.name,
                    "completed",
                    attempts,
                    duration_ms,
                    output=output_snapshot,
                    arguments=arguments_snapshot,
                )
            except Exception as exc:
                attempt_duration = (time.perf_counter() - attempt_started) * 1000
                attempt_records.append(StepAttemptTrace(
                    attempt=attempts,
                    status="failed",
                    started_at=attempt_started_at,
                    completed_at=utc_now(),
                    duration_ms=attempt_duration,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                ))
                if (budget is None or not budget.expired()) and self.retry.should_retry(
                    exc, attempt=attempts, read_only=cap.spec.read_only
                ):
                    trace.record(
                        "step_retry",
                        step_id=step.step_id,
                        attempt=attempts,
                        error_type=type(exc).__name__,
                    )
                    continue

                duration_ms = (time.perf_counter() - step_started) * 1000
                completed_at = utc_now()
                trace.record(
                    "step_failed",
                    step_id=step.step_id,
                    attempts=attempts,
                    error_type=type(exc).__name__,
                    duration_ms=round(duration_ms, 2),
                )
                trace.record_step(StepTrace(
                    step_id=step.step_id,
                    round_index=round_index,
                    kind=step.kind,
                    name=step.name,
                    status="failed",
                    arguments=arguments_snapshot,
                    output=None,
                    attempts=tuple(attempt_records),
                    duration_ms=duration_ms,
                    started_at=step_started_at,
                    completed_at=completed_at,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    scope=cap.spec.scope,
                    read_only=cap.spec.read_only,
                ))
                trace.record_stage("runtime", duration_ms)
                return StepOutcome(
                    step.step_id,
                    step.kind,
                    step.name,
                    "failed",
                    attempts,
                    duration_ms,
                    error_type=type(exc).__name__,
                    arguments=arguments_snapshot,
                )
