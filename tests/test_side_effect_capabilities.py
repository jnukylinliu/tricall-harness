"""Regression tests for opt-in side-effect execution with existing TriCall roles.

No external files are changed; the only file-write test uses a temporary folder.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tricall_harness import (
    CapabilityRegistry, Evaluation, HarnessConfig, RetryPolicy,
    StepProposal, TriCallHarness,
)


class FixedPlanner:
    def __init__(self, *steps):
        self.proposals = steps
        self.visible = None

    def plan(self, request, catalog):
        self.visible = {(spec.kind, spec.name) for spec in catalog}
        return self.proposals


class OnceEvaluator:
    def __init__(self, sufficient=True):
        self.sufficient = sufficient
        self.calls = 0

    def evaluate(self, request, outcomes, catalog, round_index):
        self.calls += 1
        return Evaluation(self.sufficient, "judgement from domain test", ())


class FixedAnswerer:
    def answer(self, request, outcomes, evaluations, stop_reason):
        return f"{stop_reason}: {len(outcomes)} executed"


class SupplementalEvaluator:
    def __init__(self):
        self.calls = 0

    def evaluate(self, request, outcomes, catalog, round_index):
        self.calls += 1
        if round_index == 0:
            return Evaluation(False, "Need a write step", (
                StepProposal("skill", "apply_excel_format", {"target": "D2:D6"}),
            ))
        return Evaluation(True, "Write step done", ())


class SideEffectCapabilityTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.registry = CapabilityRegistry()
        self.registry.register_tool(
            "read_cells", lambda: {"value": 1},
            description="Read cell data", scope="excel.read",
        )
        self.registry.register_skill(
            "apply_excel_format", self.format_cells,
            description="Format a sheet range", scope="excel.write", read_only=False,
        )

    def format_cells(self, target):
        self.calls.append(target)
        return {"status": "saved", "target": target}

    def make(self, planner, evaluator=None, config=None):
        return TriCallHarness(
            planner=planner, evaluator=evaluator or OnceEvaluator(),
            answerer=FixedAnswerer(), registry=self.registry, config=config,
        )

    def test_original_read_only_defaults_remain_unchanged(self):
        names = {(x.kind, x.name) for x in self.registry.catalog(["excel.read", "excel.write"])}
        self.assertEqual(names, {("tool", "read_cells")})
        self.assertIsNone(self.registry.resolve("skill", "apply_excel_format", ["excel.write"]))

    def test_write_needs_both_scope_and_explicit_opt_in(self):
        self.assertIsNone(self.registry.resolve(
            "skill", "apply_excel_format", allow_side_effects=True))
        self.assertEqual(self.registry.catalog(allow_side_effects=True), ())
        self.assertEqual(
            {(x.kind, x.name) for x in self.registry.catalog(
                ["excel.read", "excel.write"], allow_side_effects=True)},
            {("tool", "read_cells"), ("skill", "apply_excel_format")},
        )

    def test_write_not_executed_by_default_even_if_planner_proposes_it(self):
        planner = FixedPlanner(StepProposal("skill", "apply_excel_format", {"target": "A1"}))
        result = self.make(planner, OnceEvaluator(False)).run(
            "Format A1", allowed_scopes=("excel.write",))
        self.assertEqual(result.steps, ())
        self.assertEqual(self.calls, [])
        self.assertNotIn(("skill", "apply_excel_format"), planner.visible)
        self.assertTrue(any(
            e.event == "step_rejected" and e.details.get("reason") == "not_in_allowed_catalog"
            for e in result.trace
        ))

    def test_explicitly_authorized_write_skill_executes(self):
        planner = FixedPlanner(StepProposal("skill", "apply_excel_format", {"target": "A1:B3"}))
        evaluator = OnceEvaluator()
        result = self.make(planner, evaluator).run(
            "Format A1:B3", allowed_scopes=("excel.write",), allow_side_effects=True)
        self.assertEqual(self.calls, ["A1:B3"])
        self.assertEqual(result.steps[0].status, "completed")
        self.assertEqual(result.steps[0].arguments, {"target": "A1:B3"})
        self.assertEqual(result.steps[0].output["status"], "saved")
        self.assertTrue(result.sufficient)
        self.assertEqual(evaluator.calls, 1)
        self.assertIn(("skill", "apply_excel_format"), planner.visible)

    def test_authorized_replan_can_propose_write_after_read(self):
        planner = FixedPlanner(StepProposal("tool", "read_cells"))
        evaluator = SupplementalEvaluator()
        result = self.make(planner, evaluator).run(
            "Read then format", allowed_scopes=("excel.read", "excel.write"),
            allow_side_effects=True)
        self.assertEqual([x.name for x in result.steps], ["read_cells", "apply_excel_format"])
        self.assertEqual(evaluator.calls, 2)
        self.assertEqual(self.calls, ["D2:D6"])
        self.assertTrue(result.sufficient)

    def test_supplemental_write_is_rejected_without_opt_in(self):
        evaluator = SupplementalEvaluator()
        result = self.make(FixedPlanner(StepProposal("tool", "read_cells")), evaluator).run(
            "Read then format", allowed_scopes=("excel.read", "excel.write"))
        self.assertEqual([x.name for x in result.steps], ["read_cells"])
        self.assertEqual(result.stop_reason, "no_executable_steps")
        self.assertEqual(self.calls, [])

    def test_write_capability_is_never_automatically_retried(self):
        attempts = []
        def flaky_save():
            attempts.append(True)
            raise TimeoutError("simulated uncertain write result")
        self.registry.register_tool(
            "flaky_save", flaky_save,
            description="An intentionally failing save operation",
            scope="excel.write", read_only=False,
        )
        harness = self.make(
            FixedPlanner(StepProposal("tool", "flaky_save")),
            OnceEvaluator(False),
            HarnessConfig(retry=RetryPolicy(max_retries=3)),
        )
        result = harness.run("Save", allowed_scopes=("excel.write",), allow_side_effects=True)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(result.steps[0].attempts, 1)
        self.assertEqual(result.steps[0].error_type, "TimeoutError")

    def test_existing_read_only_retry_still_works(self):
        attempts = []
        def flaky_read():
            attempts.append(True)
            if len(attempts) < 2:
                raise TimeoutError()
            return {"ok": True}
        self.registry.register_tool("flaky_read", flaky_read, description="Read-only retry")
        result = self.make(FixedPlanner(StepProposal("tool", "flaky_read"))).run("Read")
        self.assertEqual(result.steps[0].attempts, 2)
        self.assertTrue(result.sufficient)

    def test_duplicate_write_step_is_rejected_in_replan(self):
        class DuplicateEvaluator:
            def evaluate(self, request, outcomes, catalog, round_index):
                return Evaluation(False, "Need same again", (
                    StepProposal("skill", "apply_excel_format", {"target": "A1"}),
                ))
        result = self.make(
            FixedPlanner(StepProposal("skill", "apply_excel_format", {"target": "A1"})),
            DuplicateEvaluator(),
        ).run("Format", allowed_scopes=("excel.write",), allow_side_effects=True)
        self.assertEqual(self.calls, ["A1"])
        self.assertEqual(result.stop_reason, "no_executable_steps")
        self.assertTrue(any(x.details.get("reason") == "duplicate_step" for x in result.trace))

    def test_opt_in_must_be_boolean(self):
        with self.assertRaises(ValueError):
            self.registry.catalog(allow_side_effects="yes")
        with self.assertRaises(ValueError):
            self.registry.resolve("tool", "read_cells", allow_side_effects=1)
        with self.assertRaises(ValueError):
            self.make(FixedPlanner()).run("x", allow_side_effects="yes")

    def test_domain_path_check_remains_in_domain_not_core(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            allowed_path = root / "report.txt"
            outside_path = root.parent / (root.name + "_forbidden.txt")
            def save_report(path: str, text: str):
                target = Path(path).resolve()
                if not target.is_relative_to(root):
                    raise PermissionError("outside domain-selected root")
                target.write_text(text, encoding="utf-8")
                return {"saved": True, "name": target.name}
            self.registry.register_tool(
                "save_report", save_report, description="Write within selected root",
                scope="excel.write", read_only=False,
            )
            run = self.make(FixedPlanner(StepProposal("tool", "save_report", {
                "path": str(allowed_path), "text": "ok",
            }))).run("Save", allowed_scopes=("excel.write",), allow_side_effects=True)
            self.assertTrue(run.sufficient)
            self.assertEqual(allowed_path.read_text(encoding="utf-8"), "ok")
            denied = self.make(FixedPlanner(StepProposal("tool", "save_report", {
                "path": str(outside_path), "text": "bad",
            })), OnceEvaluator(False)).run(
                "Save outside", allowed_scopes=("excel.write",), allow_side_effects=True,
            )
            self.assertEqual(denied.steps[0].error_type, "PermissionError")
            self.assertFalse(outside_path.exists())


if __name__ == "__main__":
    unittest.main()
