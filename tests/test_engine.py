from __future__ import annotations

import json
import unittest

from tricall_harness import (
    CapabilityRegistry, ChatMessage, ContractError, Evaluation, HarnessConfig,
    PhaseExecutionError, PhaseResponse, RetryPolicy, StepProposal, TokenUsage,
    TriCallHarness,
)


class FixedPlanner:
    def __init__(self, proposals):
        self.proposals = proposals
        self.calls = 0
        self.catalog = None

    def plan(self, request, catalog):
        self.calls += 1
        self.catalog = catalog
        return self.proposals


class ScriptEvaluator:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.calls = 0

    def evaluate(self, request, outcomes, catalog, round_index):
        self.calls += 1
        return self.decisions[min(round_index, len(self.decisions) - 1)]


class SimpleAnswerer:
    def answer(self, request, outcomes, evaluations, stop_reason):
        return f"{stop_reason}: {len(outcomes)} step(s)"


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.registry = CapabilityRegistry()
        self.registry.register_tool("one", lambda: {"value": 1}, description="Return one")
        self.registry.register_tool("two", lambda: {"value": 2}, description="Return two")

    def make(self, initial, decisions, **kwargs):
        planner = FixedPlanner(initial)
        evaluator = ScriptEvaluator(decisions)
        harness = TriCallHarness(planner=planner, evaluator=evaluator,
                                 answerer=SimpleAnswerer(), registry=self.registry,
                                 config=HarnessConfig(**kwargs))
        return harness, planner, evaluator

    def test_normal_path_three_phase_roles(self):
        harness, planner, evaluator = self.make(
            [StepProposal("tool", "one")], [Evaluation(True, "enough")]
        )
        result = harness.run("What is one?", history=[ChatMessage("user", "Previous question")])
        self.assertTrue(result.sufficient)
        self.assertEqual(planner.calls, 1)
        self.assertEqual(evaluator.calls, 1)
        self.assertEqual(result.steps[0].step_id, "step_0001")
        self.assertEqual(result.steps[0].output, {"value": 1})
        self.assertEqual(result.stop_reason, "sufficient")
        self.assertEqual(len([x for x in result.trace if x.event == "phase_completed"]), 3)
        json.dumps(result.to_dict())

    def test_python_replan_adds_only_new_steps(self):
        harness, planner, evaluator = self.make(
            [StepProposal("tool", "one")], [
                Evaluation(False, "need two", (StepProposal("tool", "two"),)),
                Evaluation(True, "enough"),
            ]
        )
        result = harness.run("Combine these values")
        self.assertTrue(result.sufficient)
        self.assertEqual([(s.step_id, s.name) for s in result.steps],
                         [("step_0001", "one"), ("step_0002", "two")])
        self.assertEqual(planner.calls, 1)
        self.assertEqual(evaluator.calls, 2)
        self.assertEqual(len([x for x in result.trace if x.event == "replan_accepted"]), 1)

    def test_duplicate_step_cannot_loop(self):
        harness, _, _ = self.make(
            [StepProposal("tool", "one")],
            [Evaluation(False, "again", (StepProposal("tool", "one"),))],
        )
        result = harness.run("Test duplicate")
        self.assertEqual(result.stop_reason, "no_executable_steps")
        self.assertEqual(len(result.steps), 1)
        self.assertTrue(any(x.details.get("reason") == "duplicate_step" for x in result.trace))

    def test_unknown_and_private_capabilities_never_executed(self):
        called = []
        self.registry.register_tool(
            "private", lambda: called.append(True), description="Private", scope="tenant-a",
        )
        harness, planner, _ = self.make(
            [StepProposal("tool", "private"), StepProposal("tool", "unknown")],
            [Evaluation(False, "none")],
        )
        result = harness.run("Private request")
        self.assertEqual(called, [])
        self.assertEqual(result.steps, ())
        self.assertEqual(result.stop_reason, "no_additional_steps")
        self.assertNotIn("private", [cap.name for cap in planner.catalog])
        self.assertEqual(len([x for x in result.trace if x.event == "step_rejected"]), 2)
        # Explicit scope is required to authorize a private capability.
        visible = self.registry.catalog(["tenant-a"])
        self.assertIn("private", [spec.name for spec in visible])

    def test_side_effecting_capabilities_blocked(self):
        called = []
        self.registry.register_tool("send_email", lambda: called.append(1),
                                    description="Side effect", read_only=False)
        harness, _, _ = self.make([StepProposal("tool", "send_email")],
                                  [Evaluation(False, "not allowed")])
        result = harness.run("Send email")
        self.assertEqual(called, [])
        self.assertEqual(result.steps, ())

    def test_invalid_arguments_rejected_without_invocation(self):
        harness, _, _ = self.make([StepProposal("tool", "one", {"unexpected": 1})],
                                  [Evaluation(False, "missing")])
        result = harness.run("Args")
        self.assertEqual(result.steps, ())
        self.assertTrue(any(x.details.get("reason") == "invalid_arguments" for x in result.trace))

    def test_retries_only_allowed_failure_types(self):
        calls = []
        def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError("temporary timeout; never log message")
            return {"ok": True}
        self.registry.register_tool("flaky", flaky, description="Read only flaky")
        harness, _, _ = self.make([StepProposal("tool", "flaky")],
                                  [Evaluation(True, "ok")], retry=RetryPolicy(max_retries=2))
        result = harness.run("Try retry")
        self.assertEqual(result.steps[0].attempts, 2)
        self.assertEqual(result.steps[0].status, "completed")
        self.assertEqual(len([x for x in result.trace if x.event == "step_retry"]), 1)
        self.assertNotIn("temporary timeout", json.dumps([x.details for x in result.trace]))

    def test_nonretryable_error_and_stop_on_failure(self):
        calls = []
        def broken():
            calls.append(1)
            raise ValueError("secret 123")
        self.registry.register_tool("broken", broken, description="Broken")
        harness, _, _ = self.make(
            [StepProposal("tool", "broken"), StepProposal("tool", "one")],
            [Evaluation(False, "missing")], stop_on_failure=True,
        )
        result = harness.run("Error")
        self.assertEqual(result.stop_reason, "execution_stopped")
        self.assertEqual(len(result.steps), 1)
        self.assertEqual(calls, [1])
        self.assertEqual(result.steps[0].error_type, "ValueError")
        self.assertIn("secret 123", result.execution_trace.steps[0].error_message)
        self.assertNotIn("secret 123", json.dumps([event.details for event in result.trace]))

    def test_step_budget_stops_replan(self):
        harness, _, _ = self.make(
            [StepProposal("tool", "one")],
            [Evaluation(False, "need more", (StepProposal("tool", "two"),))],
            max_total_steps=1,
        )
        result = harness.run("Budget")
        self.assertEqual(result.stop_reason, "step_budget_exhausted")
        self.assertEqual(len(result.steps), 1)

    def test_max_replans_is_extra_rounds_not_three_llm_calls(self):
        harness, _, evaluator = self.make(
            [StepProposal("tool", "one")],
            [Evaluation(False, "more", (StepProposal("tool", "two"),)),
             Evaluation(False, "need more")],
            max_replans=1,
        )
        result = harness.run("Limit")
        self.assertEqual(result.stop_reason, "max_replans")
        self.assertEqual(evaluator.calls, 2)

    def test_phase_token_usage_is_aggregated(self):
        class MeteredPlanner:
            def plan(self, request, catalog):
                return PhaseResponse([StepProposal("tool", "one")], TokenUsage(2, 3, 5))
        harness = TriCallHarness(
            planner=MeteredPlanner(), evaluator=ScriptEvaluator([Evaluation(True, "yes")]),
            answerer=SimpleAnswerer(), registry=self.registry,
        )
        result = harness.run("Tokens")
        self.assertEqual(result.usage.total_tokens, 5)

    def test_invalid_phase_contract_exposes_phase_and_trace(self):
        class InvalidEvaluator:
            def evaluate(self, request, outcomes, catalog, round_index):
                return {"sufficient": "true"}
        harness = TriCallHarness(
            planner=FixedPlanner([]), evaluator=InvalidEvaluator(),
            answerer=SimpleAnswerer(), registry=self.registry,
        )
        with self.assertRaises(PhaseExecutionError) as ctx:
            harness.run("Bad response")
        self.assertEqual(ctx.exception.phase, "evaluator")
        self.assertTrue(any(e.event == "phase_failed" for e in ctx.exception.trace))

    def test_evaluation_contract_rejects_sufficient_with_steps(self):
        with self.assertRaises(ContractError):
            Evaluation(True, "done", (StepProposal("tool", "one"),))


if __name__ == "__main__":
    unittest.main()
