"""Explicit execution and retry policies (no unbounded retry loops)."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ..core.models import TokenUsage


@dataclass(frozen=True)
class RetryPolicy:
    """max_retries=1 means at most 2 attempts; only for declared read-only calls."""

    max_retries: int = 1
    retry_on: tuple[type[Exception], ...] = (TimeoutError, ConnectionError)

    def __post_init__(self) -> None:
        if type(self.max_retries) is not int or not 0 <= self.max_retries <= 10:
            raise ValueError("max_retries must be between 0 and 10")
        if not isinstance(self.retry_on, tuple) or not all(
            isinstance(cls, type) and issubclass(cls, Exception) for cls in self.retry_on
        ):
            raise ValueError("retry_on must be a tuple of Exception classes")

    def should_retry(self, exc: Exception, *, attempt: int, read_only: bool) -> bool:
        return bool(read_only and attempt <= self.max_retries and isinstance(exc, self.retry_on))


@dataclass(frozen=True)
class HarnessConfig:
    max_replans: int = 3
    max_steps_per_round: int = 5
    max_total_steps: int = 15
    stop_on_failure: bool = False
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    max_llm_calls: int | None = None
    max_total_tokens: int | None = None
    max_duration_seconds: float | None = None
    allow_json_wrappers: bool = False
    max_format_retries: int = 0

    def __post_init__(self) -> None:
        if type(self.max_replans) is not int or not 0 <= self.max_replans <= 20:
            raise ValueError("max_replans must be between 0 and 20")
        if type(self.max_steps_per_round) is not int or not 1 <= self.max_steps_per_round <= 100:
            raise ValueError("max_steps_per_round must be between 1 and 100")
        if type(self.max_total_steps) is not int or not 1 <= self.max_total_steps <= 1000:
            raise ValueError("max_total_steps must be between 1 and 1000")
        if type(self.stop_on_failure) is not bool:
            raise ValueError("stop_on_failure must be boolean")
        if not isinstance(self.retry, RetryPolicy):
            raise ValueError("retry must be a RetryPolicy")
        for name in ("max_llm_calls", "max_total_tokens"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError(f"{name} must be a positive integer or None")
        seconds = self.max_duration_seconds
        if seconds is not None and (
            type(seconds) not in (int, float) or seconds <= 0
            or (type(seconds) is float and not math.isfinite(seconds))
        ):
            raise ValueError("max_duration_seconds must be positive and finite or None")
        if type(self.allow_json_wrappers) is not bool:
            raise ValueError("allow_json_wrappers must be a bool")
        if type(self.max_format_retries) is not int or self.max_format_retries not in (0, 1):
            raise ValueError("max_format_retries must be 0 or 1")


class BudgetStop(Exception):
    """Internal cooperative stop. Completed work is returned to the host."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


@dataclass
class RunBudget:
    config: HarnessConfig
    started: float
    calls: int = 0
    usage: TokenUsage = field(default_factory=TokenUsage)

    def expired(self) -> bool:
        limit = self.config.max_duration_seconds
        return limit is not None and time.perf_counter() - self.started >= limit

    def has_calls(self, count: int) -> bool:
        limit = self.config.max_llm_calls
        return limit is None or self.calls + count <= limit

    def check(self) -> None:
        if self.expired():
            raise BudgetStop("duration_budget_exhausted")
        limit = self.config.max_total_tokens
        if limit is not None:
            if self.usage.total_tokens >= limit:
                raise BudgetStop("token_budget_exhausted")
            if not self.usage.reported:
                raise BudgetStop("token_usage_unavailable")
        if not self.has_calls(1):
            raise BudgetStop("llm_call_budget_exhausted")

    def charge(self, usage: TokenUsage) -> None:
        # A custom phase is one scheduling slot even if its model calls are opaque.
        self.calls += 1
        self.usage = self.usage + usage
