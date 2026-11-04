"""Sequential execution with explicit, limited retries and structured state."""
from __future__ import annotations

import json
import time
from typing import Iterable

from ..core.models import PlanStep, StepOutcome
from ..control.policies import RetryPolicy
from ..capabilities.registry import CapabilityRegistry
from ..core.trace import TraceRecorder


class RuntimeExecutor:
    def __init__(self, registry: CapabilityRegistry, retry: RetryPolicy) -> None:
        self.registry = registry
        self.retry = retry

    def execute(
        self, step: PlanStep, *, allowed_scopes: Iterable[str], trace: TraceRecorder,
        allow_side_effects: bool = False,
    ) -> StepOutcome:
        cap = self.registry.resolve(
            step.kind, step.name, allowed_scopes,
            allow_side_effects=allow_side_effects,
        )
        if cap is None:
            # Second check so a removed/deauthorized capability cannot execute.
            trace.record("step_failed", step_id=step.step_id, reason="not_authorized")
            return StepOutcome(step.step_id, step.kind, step.name, "failed", 0, 0.0,
                               error_type="NotAuthorized", arguments=dict(step.arguments))

        started = time.monotonic()
        attempts = 0
        trace.record("step_started", step_id=step.step_id, kind=step.kind, name=step.name)
        while True:
            attempts += 1
            try:
                output = cap.handler(**step.arguments)
                # Tool results must be JSON-compatible so prompt rendering is stable.
                json.dumps(output, ensure_ascii=False, allow_nan=False)
                duration = (time.monotonic() - started) * 1000
                trace.record("step_completed", step_id=step.step_id, attempts=attempts,
                             duration_ms=round(duration, 2))
                return StepOutcome(step.step_id, step.kind, step.name, "completed",
                                   attempts, duration, output=output,
                                   arguments=dict(step.arguments))
            except Exception as exc:
                if self.retry.should_retry(exc, attempt=attempts, read_only=cap.spec.read_only):
                    trace.record("step_retry", step_id=step.step_id, attempt=attempts,
                                 error_type=type(exc).__name__)
                    continue
                duration = (time.monotonic() - started) * 1000
                # Intentionally do not put the raw exception message into LLM
                # context or default telemetry: it may contain secrets.
                trace.record("step_failed", step_id=step.step_id, attempts=attempts,
                             error_type=type(exc).__name__, duration_ms=round(duration, 2))
                return StepOutcome(step.step_id, step.kind, step.name, "failed",
                                   attempts, duration, error_type=type(exc).__name__,
                                   arguments=dict(step.arguments))
