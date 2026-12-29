"""Regression tests for optional, atomic, lossless trace persistence."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tricall_harness import (
    CapabilityRegistry,
    JsonFileTraceExporter,
    PhaseExecutionError,
    PromptAnswerer,
    PromptEvaluator,
    PromptPlanner,
    TraceExportError,
    TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion


class QueueModel:
    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, messages, *, json_object=False):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ModelCompletion(reply)


def make_harness(*, exporter=None, replies=None, tools=True, trace_level="full"):
    registry = CapabilityRegistry()
    if tools:
        registry.register_tool(
            "get_data", lambda: {"message": "重要数据", "items": list(range(50))},
            description="Read test data",
        )
    model = QueueModel(replies or [
        '{"steps":[{"kind":"tool","name":"get_data","arguments":{}}]}',
        '{"sufficient":true,"reason":"done","additional_steps":[]}',
        'Analysis completed.',
    ])
    return TriCallHarness(
        planner=PromptPlanner(model),
        evaluator=PromptEvaluator(model),
        answerer=PromptAnswerer(model),
        registry=registry,
        trace_exporter=exporter,
        trace_level=trace_level,
    )


class FailingExporter:
    def export(self, trace):
        raise OSError("disk unavailable")


class PersistenceTests(unittest.TestCase):
    def test_filtered_exports_and_failed_phase_metrics(self):
        for level in ("off", "minimal", "standard"):
            with self.subTest(level=level), tempfile.TemporaryDirectory() as directory:
                exporter = JsonFileTraceExporter(directory)
                result = make_harness(exporter=exporter, trace_level=level).run("PRIVATE_INPUT")
                self.assertEqual(result.metrics.total_llm_calls, 3)
                self.assertIn("unavailable", result.report())
                harness = make_harness(exporter=exporter, trace_level=level, replies=[
                    '{"steps":[{"kind":"tool","name":"get_data","arguments":{}}]}',
                    RuntimeError("PRIVATE_ERROR"),
                ])
                with self.assertRaises(PhaseExecutionError) as caught:
                    harness.run("PRIVATE_INPUT")
                exc = caught.exception
                self.assertEqual(exc.metrics.status, "failed")
                self.assertEqual(exc.metrics.total_llm_calls, 2)
                self.assertEqual(exc.metrics.total_steps, 1)
                self.assertEqual(exc.metrics.phases[-1].status, "failed")
                self.assertNotIn("PRIVATE", exc.metrics.report())
                paths = list(Path(directory).iterdir())
                if level == "off":
                    self.assertIsNone(exc.execution_trace)
                    self.assertEqual(exc.trace, ())
                    self.assertIsNone(result.metrics.export_duration_ms)
                    self.assertEqual(paths, [])
                    continue
                self.assertGreaterEqual(exc.metrics.export_duration_ms, 0)
                self.assertGreaterEqual(result.metrics.export_duration_ms, 0)
                self.assertIsNone(result.execution_trace.summary.export_duration_ms)
                self.assertEqual(len(paths), 2)
                for item in (result, exc):
                    body = (Path(directory) / f"run_{item.run_id}.json").read_text(encoding="utf-8")
                    self.assertEqual(body, item.execution_trace.to_json())
                    for sensitive in ("PRIVATE", "重要数据", "Analysis completed", "DOMAIN INSTRUCTIONS"):
                        self.assertNotIn(sensitive, body)

    def test_normal_run_exports_exact_json_and_all_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            exporter = JsonFileTraceExporter(Path(directory) / "nested" / "trace")
            result = make_harness(exporter=exporter).run("Read the data")
            target = exporter.directory / f"run_{result.run_id}.json"
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_text(encoding="utf-8"),
                             result.execution_trace.to_json(indent=2))
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "completed")
            self.assertEqual(data["steps"][0]["output"]["message"], "重要数据")
            self.assertEqual(data["steps"][0]["output"]["items"], list(range(50)))
            self.assertEqual(len(data["llm_calls"]), 3)
            self.assertEqual(len(data["summary"]["stages"]), 5)

    def test_failed_phase_exports_partial_trace_without_changing_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            exporter = JsonFileTraceExporter(directory)
            harness = make_harness(exporter=exporter, replies=[ConnectionError("offline")])
            with self.assertRaises(PhaseExecutionError) as caught:
                harness.run("A failed run")
            exc = caught.exception
            self.assertEqual(exc.phase, "planner")
            self.assertIsInstance(exc.__cause__, Exception)
            self.assertIsNone(exc.trace_export_error)
            target = exporter.directory / f"run_{exc.run_id}.json"
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "failed")
            self.assertEqual(data["request"]["question"], "A failed run")
            self.assertEqual(data, json.loads(exc.execution_trace.to_json()))

    def test_evaluator_failure_preserves_completed_runtime_step(self):
        with tempfile.TemporaryDirectory() as directory:
            exporter = JsonFileTraceExporter(directory)
            harness = make_harness(exporter=exporter, replies=[
                '{"steps":[{"kind":"tool","name":"get_data","arguments":{}}]}',
                ConnectionError("evaluator disconnected"),
            ])
            with self.assertRaises(PhaseExecutionError) as caught:
                harness.run("Fetch then evaluate")
            exc = caught.exception
            self.assertEqual(exc.phase, "evaluator")
            stored = json.loads((Path(directory) / f"run_{exc.run_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["steps"][0]["output"]["message"], "重要数据")
            self.assertEqual(stored["status"], "failed")

    def test_answer_failure_preserves_planning_and_evaluation(self):
        with tempfile.TemporaryDirectory() as directory:
            exporter = JsonFileTraceExporter(directory)
            harness = make_harness(exporter=exporter, replies=[
                '{"steps":[{"kind":"tool","name":"get_data","arguments":{}}]}',
                '{"sufficient":true,"reason":"done","additional_steps":[]}',
                TimeoutError("answer timed out"),
            ])
            with self.assertRaises(PhaseExecutionError) as caught:
                harness.run("Fetch then answer")
            exc = caught.exception
            self.assertEqual(exc.phase, "answer")
            stored = json.loads((Path(directory) / f"run_{exc.run_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(len(stored["steps"]), 1)
            self.assertEqual(len(stored["evaluations"]), 1)
            self.assertEqual(stored["llm_calls"][-1]["status"], "failed")

    def test_completed_run_export_failure_keeps_result(self):
        with self.assertRaises(TraceExportError) as caught:
            make_harness(exporter=FailingExporter()).run("Complete despite disk")
        exc = caught.exception
        self.assertEqual(exc.run_result.answer, "Analysis completed.")
        self.assertGreaterEqual(exc.run_result.metrics.export_duration_ms, 0)
        self.assertEqual(exc.run_id, exc.run_result.run_id)
        self.assertIsInstance(exc.__cause__, OSError)

    def test_failed_run_and_export_failure_keep_original_phase_error(self):
        with self.assertRaises(PhaseExecutionError) as caught:
            make_harness(
                exporter=FailingExporter(), replies=[ConnectionError("offline")]
            ).run("Original error must remain")
        exc = caught.exception
        self.assertIsInstance(exc.trace_export_error, OSError)
        self.assertGreaterEqual(exc.metrics.export_duration_ms, 0)
        self.assertIsNotNone(exc.execution_trace)
        self.assertIn("trace export also failed", str(exc))
        self.assertIsInstance(exc.__cause__, Exception)

    def test_atomic_replace_failure_removes_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            result = make_harness().run("A complete trace")
            exporter = JsonFileTraceExporter(directory)
            with patch("tricall_harness.exporters.json_file.os.replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    exporter.export(result.execution_trace)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_duplicate_run_id_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            result = make_harness().run("First save")
            exporter = JsonFileTraceExporter(directory)
            target = exporter.export(result.execution_trace)
            saved = target.read_bytes()
            with self.assertRaises(FileExistsError):
                exporter.export(result.execution_trace)
            self.assertEqual(target.read_bytes(), saved)
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    def test_default_remains_non_persistent(self):
        with tempfile.TemporaryDirectory() as directory:
            _ = make_harness().run("No exporter configured")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_rejects_untrusted_path_shaped_run_id(self):
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as directory:
            trace = make_harness().run("Complete").execution_trace
            invalid = replace(trace, run_id="../../escape")
            with self.assertRaises(ValueError):
                JsonFileTraceExporter(directory).export(invalid)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
