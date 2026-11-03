"""Explicit execution and retry policies (no unbounded retry loops)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RetryPolicy:
    """max_retries=1 means at most 2 attempts; only for declared read-only calls."""

    max_retries: int = 1
    retry_on: tuple[type[Exception], ...] = (TimeoutError, ConnectionError)

    def __post_init__(self) -> None:
        if type(self.max_retries) is not int or not 0 <= self.max_retries <= 10:
            raise ValueError("max_retries must be between 0 and 10")

    def should_retry(self, exc: Exception, *, attempt: int, read_only: bool) -> bool:
        return bool(read_only and attempt <= self.max_retries and isinstance(exc, self.retry_on))


@dataclass(frozen=True)
class HarnessConfig:
    max_replans: int = 3
    max_steps_per_round: int = 5
    max_total_steps: int = 15
    stop_on_failure: bool = False
    retry: RetryPolicy = field(default_factory=RetryPolicy)

    def __post_init__(self) -> None:
        if type(self.max_replans) is not int or not 0 <= self.max_replans <= 20:
            raise ValueError("max_replans must be between 0 and 20")
        if type(self.max_steps_per_round) is not int or not 1 <= self.max_steps_per_round <= 100:
            raise ValueError("max_steps_per_round must be between 1 and 100")
        if type(self.max_total_steps) is not int or not 1 <= self.max_total_steps <= 1000:
            raise ValueError("max_total_steps must be between 1 and 1000")
        if type(self.stop_on_failure) is not bool:
            raise ValueError("stop_on_failure must be boolean")
