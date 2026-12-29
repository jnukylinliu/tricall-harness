"""Explicit contract and execution errors for the Harness boundary."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import ModelCallData, RunResult, RunTrace, TraceEvent, TraceSummary


class TriCallError(Exception):
    """Base exception for framework failures."""


class ContractError(TriCallError, ValueError):
    """A component returned an invalid value for its declared contract."""

    format_error = False


class ModelCallError(TriCallError):
    """A model request or phase-level response parse failed with trace data."""

    def __init__(self, message: str, call_data: ModelCallData):
        self.call_data = call_data
        super().__init__(message)


class TraceExportError(TriCallError):
    """Export failed after a completed run; the original RunResult is retained."""

    def __init__(self, run_id: str, run_result: RunResult):
        self.run_id = run_id
        self.run_result = run_result
        super().__init__(f"Trace export failed (run_id={run_id}); see chained exception")


class PhaseExecutionError(TriCallError):
    """A Planner, Evaluator or Answer component failed.

    Engine failures carry partial metrics. The configured trace level controls
    what is retained in ``trace`` and ``execution_trace``.
    """

    def __init__(
        self,
        phase: str,
        run_id: str,
        trace: tuple[TraceEvent, ...],
        execution_trace: RunTrace | None = None,
        trace_export_error: Exception | None = None,
        metrics: TraceSummary | None = None,
    ):
        self.phase = phase
        self.run_id = run_id
        self.trace = trace
        self.execution_trace = execution_trace
        self.trace_export_error = trace_export_error
        self.metrics = metrics
        suffix = "; trace export also failed" if trace_export_error is not None else ""
        super().__init__(f"{phase} failed (run_id={run_id}){suffix}; see chained exception")
