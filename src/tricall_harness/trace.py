"""Structured telemetry. By default no question, arguments, or result values are logged."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import TraceEvent


class TraceRecorder:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self._events: list[TraceEvent] = []

    def record(self, event: str, **details: Any) -> None:
        self._events.append(TraceEvent(
            run_id=self.run_id,
            timestamp=datetime.now(timezone.utc).isoformat(),
            event=event,
            details=details,
        ))

    def snapshot(self) -> tuple[TraceEvent, ...]:
        return tuple(self._events)
