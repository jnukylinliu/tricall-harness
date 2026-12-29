"""Capture the exact phase-boundary messages and model adapter result."""
from __future__ import annotations

import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterator, Sequence

from .errors import ContractError, ModelCallError
from .models import ModelCallData, ModelCompletion, TokenUsage


@dataclass(frozen=True)
class ModelAttempt:
    """Execution settings scoped to one phase attempt, including nested runs."""

    check_budget: Callable[[], None] | None = None
    allow_json_wrappers: bool = False
    correction: str = ""


_attempt: ContextVar[ModelAttempt] = ContextVar("tricall_model_attempt", default=ModelAttempt())


@contextmanager
def model_attempt(settings: ModelAttempt) -> Iterator[None]:
    token = _attempt.set(settings)
    try:
        yield
    finally:
        _attempt.reset(token)


def current_attempt() -> ModelAttempt:
    return _attempt.get()


def complete_with_trace(
    model: Any,
    messages: Sequence[dict[str, str]],
    *,
    json_object: bool = False,
) -> tuple[ModelCompletion, ModelCallData]:
    """Call a ChatModel and guarantee a trace record even for custom adapters.

    The built-in HTTP adapter supplies transport-level request/response bodies.
    Other adapters receive phase-boundary capture: the exact messages passed to
    ``complete`` and the exact text returned by it. The capture level makes this
    distinction explicit rather than fabricating an HTTP envelope.
    """
    phase_request = {"messages": [dict(message) for message in messages], "json_object": json_object}
    check = current_attempt().check_budget
    if check is not None:
        check()
    started = time.perf_counter()
    try:
        reply = model.complete(messages, json_object=json_object)
    except ModelCallError:
        raise
    except Exception as exc:
        data = ModelCallData(
            request=phase_request,
            duration_ms=(time.perf_counter() - started) * 1000,
            status="failed",
            capture_level="phase_boundary",
            usage=TokenUsage.unavailable(),
            error_type=type(exc).__name__,
            error_message=str(exc),
        )
        raise ModelCallError("ChatModel call failed", data) from exc

    duration_ms = (time.perf_counter() - started) * 1000
    if not isinstance(reply, ModelCompletion):
        data = ModelCallData(
            request=phase_request,
            duration_ms=duration_ms,
            status="failed",
            capture_level="phase_boundary",
            error_type="InvalidModelCompletion",
            error_message=f"Expected ModelCompletion, received {type(reply).__name__}",
        )
        raise ModelCallError("ChatModel returned an invalid completion", data)

    if reply.call_data is not None:
        call_data = reply.call_data
        if call_data.duration_ms <= 0:
            call_data = replace(call_data, duration_ms=duration_ms)
        if call_data.usage != reply.usage:
            call_data = replace(call_data, usage=reply.usage)
    else:
        call_data = ModelCallData(
            request=phase_request,
            response={"content": reply.text},
            duration_ms=duration_ms,
            status="completed",
            capture_level="phase_boundary",
            usage=reply.usage,
        )
    if not isinstance(reply.usage, TokenUsage):
        error = ContractError("ModelCompletion.usage must be TokenUsage")
        raise mark_parse_failure(replace(call_data, usage=TokenUsage.unavailable()), error)
    return reply, call_data


def mark_parse_failure(call_data: ModelCallData, exc: Exception, *, structured: bool = False) -> ContractError:
    """Attach the raw model call to a parse error without changing its type."""
    failed = replace(
        call_data,
        status="failed",
        error_type=type(exc).__name__,
        error_message=str(exc),
    )
    if isinstance(exc, ContractError):
        exc.format_error = structured
        setattr(exc, "model_call_data", failed)
        return exc
    wrapped = ContractError(str(exc))
    setattr(wrapped, "model_call_data", failed)
    return wrapped
