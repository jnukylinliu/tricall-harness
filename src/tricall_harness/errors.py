"""Explicit contract and execution errors for the Harness boundary."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import TraceEvent


class TriCallError(Exception):
    """Base exception for framework failures."""


class ContractError(TriCallError, ValueError):
    """A component returned an invalid value for its declared contract."""


class PhaseExecutionError(TriCallError):
    """A Planner, Evaluator or Answer component failed.

    A partial safe-metadata trace is preserved to support debugging. The
    original exception is available through Python exception chaining.
    """

    def __init__(self, phase: str, run_id: str, trace: tuple[TraceEvent, ...]):
        self.phase = phase
        self.run_id = run_id
        self.trace = trace
        super().__init__(f"{phase} failed (run_id={run_id}); see chained exception")
