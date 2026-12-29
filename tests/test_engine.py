from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from tricall_harness import (
    Agent, CapabilityRegistry, ChatMessage, ContractError, Evaluation, HarnessConfig,
    CompactContextBuilder, ModelCallData, ModelCallError, PhaseExecutionError, PhaseResponse, RetryPolicy,
    StepProposal, TokenUsage, TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion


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


class BudgetAndCorrectionTests(unittest.TestCase):
    PLAN = '{"steps":[{"kind":"skill","name":"save","arguments":{}}]}'
    REVIEW = '{"sufficient":true,"reason":"ok","additional_steps":[]}'
    MORE = ('{"sufficient":false,"reason":"need another step","additional_steps":'
            '[{"kind":"skill","name":"again","arguments":{}}]}')

    def setUp(self):
        self.writes = []
        self.calls = []
        self.registry = CapabilityRegistry()
        for name in ("save", "again"):
            self.registry.register_skill(name, lambda: self.writes.append(1), description=name,
                                         read_only=False)

    def agent(self, replies, *, level="full", context=None, **options):
        calls = self.calls
        queue = iter(replies)

        class Model:
            def complete(self, messages, *, json_object=False):
                calls.append(messages)
                reply = next(queue)
                if isinstance(reply, Exception):
                    raise reply
                if isinstance(reply, ModelCompletion):
                    return reply
                return ModelCompletion(reply, TokenUsage(2, 1, 3))

        return Agent(model=Model(), registry=self.registry, trace_level=level, context=context,
                     config=HarnessConfig(**options))

    def test_format_correction_counts_each_attempt_and_does_not_replay_writes(self):
        replies = ["PRIVATE_INVALID", self.PLAN, '{"sufficient":"yes"}', self.REVIEW, "Saved"]
        result = self.agent(replies, max_format_retries=1, max_llm_calls=5).run("Save", allow_side_effects=True)
        self.assertEqual(self.writes, [1])
        self.assertEqual(result.answer, "Saved")
        self.assertEqual(result.metrics.total_format_retries, 2)
        self.assertEqual(result.metrics.total_retries, 0)
        self.assertEqual(result.metrics.total_llm_calls, 5)
        self.assertEqual(result.metrics.stages["evaluator"].llm_calls, 2)
        self.assertEqual(result.usage, TokenUsage(10, 5, 15))
        self.assertEqual([c.status for c in result.execution_trace.llm_calls],
                         ["failed", "completed", "failed", "completed", "completed"])
        self.assertEqual(result.execution_trace.evaluations[0].model_call_id, "llm_0004")
        self.assertIn("failed validation", self.calls[1][0]["content"])
        self.assertNotIn("PRIVATE_INVALID", str(self.calls[1]))
        self.assertNotIn("failed validation", self.calls[-1][0]["content"])

    def test_empty_array_retry_identifies_the_correct_phase_contract(self):
        replies = ["[]", '{"steps":[]}', "[]", self.REVIEW, "Done"]
        result = self.agent(replies, max_format_retries=1).run("Check")
        self.assertEqual(result.metrics.total_format_retries, 2)
        planner, evaluator = (self.calls[i][0]["content"].split("failed validation.")[-1]
                              for i in (1, 3))
        self.assertIn('{"steps":[]}', planner)
        self.assertNotIn("additional_steps", planner)
        self.assertIn("additional_steps", evaluator)
        self.assertNotIn('{"steps":[]}', evaluator)
        self.assertFalse(self.writes)

    def test_bad_step_kind_retry_does_not_quote_untrusted_kind(self):
        invalid = self.MORE.replace('"kind":"skill"', '"kind":"PRIVATE_KIND"')
        replies = [self.PLAN, invalid, self.MORE, self.REVIEW, "Saved"]
        result = self.agent(replies, max_format_retries=1).run("Save", allow_side_effects=True)
        self.assertEqual(result.metrics.total_format_retries, 1)
        self.assertEqual(self.writes, [1, 1])
        retry = self.calls[2][0]["content"].split("failed validation.")[-1]
        self.assertIn("kind", retry)
        self.assertIn("catalog", retry)
        self.assertNotIn("PRIVATE_KIND", str(self.calls[2]))
        self.assertEqual(self.calls[1][1], self.calls[2][1])

    def test_correction_has_no_extra_permissions_or_admission_retry(self):
        result = self.agent(["bad", self.PLAN, self.REVIEW, "Done"], max_format_retries=1).run("Save")
        self.assertEqual(self.writes, [])
        self.assertEqual(result.metrics.rejected_steps, 1)
        self.assertEqual(len(self.calls), 4)

    def test_bad_correction_fails_with_both_attempts_and_filtered_trace(self):
        agent = self.agent(["PRIVATE_A", "PRIVATE_B"], level="standard", max_format_retries=1)
        with self.assertRaises(PhaseExecutionError) as caught:
            agent.run("Q")
        error = caught.exception
        self.assertIsInstance(error.__cause__, ContractError)
        self.assertEqual(error.metrics.total_llm_calls, 2)
        self.assertEqual(error.metrics.total_format_retries, 1)
        self.assertEqual(error.metrics.token_usage.total_tokens, 6)
        self.assertEqual(len(self.calls), 2)
        self.assertNotIn("PRIVATE", error.execution_trace.to_json())

    def test_no_format_retry_on_transport_or_answer_failure(self):
        for replies in ([TimeoutError()], [self.PLAN, self.REVIEW, ModelCompletion(None)]):
            with self.subTest(replies=replies), self.assertRaises(PhaseExecutionError) as caught:
                self.agent(replies, max_format_retries=1).run("Task")
            self.assertEqual(caught.exception.metrics.total_format_retries, 0)
            self.assertEqual(caught.exception.metrics.total_llm_calls, len(replies))

    def test_call_budget_reserves_answer_before_accepting_a_followup(self):
        result = self.agent([self.PLAN, self.MORE, "Partial"], max_llm_calls=3).run(
            "Save", allow_side_effects=True)
        self.assertEqual(result.stop_reason, "llm_call_budget_exhausted")
        self.assertEqual(result.execution_trace.replans[0].status, "blocked_call_budget")
        self.assertEqual(result.answer, "Partial")
        self.assertIn(result.stop_reason, self.calls[-1][1]["content"])
        self.assertEqual(self.writes, [1])
        self.assertEqual(result.metrics.total_replans, 0)

    def test_call_budget_prevents_a_format_retry(self):
        result = self.agent(["bad"], level="off", max_llm_calls=1, max_format_retries=1).run("Task")
        self.assertEqual(result.stop_reason, "llm_call_budget_exhausted")
        self.assertEqual(result.answer, "")
        self.assertEqual(result.metrics.total_format_retries, 0)
        self.assertEqual(result.metrics.total_llm_calls, 1)
        self.assertIsNone(result.execution_trace)

    def test_exact_budgets_reset_between_runs(self):
        agent = self.agent([self.PLAN, self.REVIEW, "A"] * 2,
                           max_llm_calls=3, max_total_tokens=9, level="minimal")
        for question in ("First", "Second"):
            result = agent.run(question, allow_side_effects=True)
            self.assertTrue(result.sufficient)
            self.assertEqual(result.answer, "A")
            self.assertEqual(result.metrics.total_llm_calls, 3)
            self.assertEqual(result.usage.total_tokens, 9)
        self.assertEqual(self.writes, [1, 1])

    def test_context_preparation_can_expire_before_model_dispatch(self):
        clock = [0.0]

        def summarize(output):
            clock[0] += 1
            return "summary"

        context = CompactContextBuilder(summaries={("skill", "save"): summarize})
        agent = self.agent([self.PLAN], context=context, max_duration_seconds=1)
        with patch("time.perf_counter", side_effect=lambda: clock[0]):
            result = agent.run("Task", allow_side_effects=True)
        self.assertEqual(result.stop_reason, "duration_budget_exhausted")
        self.assertEqual(result.steps[0].status, "completed")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result.metrics.total_llm_calls, 1)
        self.assertEqual(result.metrics.token_usage, TokenUsage(2, 1, 3))
        self.assertEqual(result.metrics.stages["evaluator"].duration_ms, 1000)
        self.assertIn("Evaluator #1 interrupted", result.report())
        self.assertTrue(any(event.event == "phase_interrupted" for event in result.trace))

    def test_token_limit_checks_every_reply_and_unreported_usage(self):
        for reply, reason in ((self.PLAN, "token_budget_exhausted"),
                              (ModelCompletion(self.PLAN), "token_usage_unavailable"),
                              (ModelCompletion(self.PLAN, TokenUsage(1, 0, 0, False)), "token_usage_unavailable"),
                              ("bad", "token_budget_exhausted")):
            result = self.agent([reply], max_total_tokens=3, max_format_retries=1).run(
                "Save", allow_side_effects=True)
            self.assertEqual(result.stop_reason, reason)
            self.assertEqual(result.metrics.total_llm_calls, 1)
            self.assertEqual(self.writes, [])
        result = self.agent([self.PLAN, self.REVIEW], max_total_tokens=5).run("Save", allow_side_effects=True)
        self.assertEqual(result.answer, "")
        self.assertEqual(result.usage.total_tokens, 6)
        self.assertEqual(result.stop_reason, "token_budget_exhausted")
        self.assertFalse(result.sufficient)
        self.assertEqual(self.writes, [1])
        self.assertEqual(result.steps[0].status, "completed")

    def test_duration_stops_before_next_step_and_preserves_write_receipt(self):
        clock = [0.0]

        def slow():
            clock[0] += 1
            return {"saved": True}

        self.registry.register_skill("slow", slow, description="Slow write", read_only=False)
        plan = json.loads(self.PLAN)
        plan["steps"].insert(0, {"kind": "skill", "name": "slow", "arguments": {}})
        with patch("time.perf_counter", side_effect=lambda: clock[0]):
            result = self.agent([json.dumps(plan)], max_duration_seconds=1).run("Task", allow_side_effects=True)
        self.assertEqual(result.stop_reason, "duration_budget_exhausted")
        self.assertEqual(result.metrics.duration_ms, 1000)
        self.assertEqual(result.steps[0].output, {"saved": True})
        self.assertEqual(self.writes, [])
        self.assertEqual(len(self.calls), 1)

    def test_timeout_blocks_read_retry(self):
        clock = [0.0]

        def slow():
            clock[0] += 1
            raise TimeoutError()

        self.registry.register_skill("slow", slow, description="Slow read")
        with patch("time.perf_counter", side_effect=lambda: clock[0]):
            result = self.agent([self.PLAN.replace("save", "slow")], max_duration_seconds=0.5).run("Q")
        self.assertEqual(result.steps[0].attempts, 1)
        self.assertEqual(result.metrics.total_retries, 0)
        self.assertEqual(result.stop_reason, "duration_budget_exhausted")

    def test_invalid_limits_and_format_options_fail_at_setup(self):
        for key, values in (
            ("max_llm_calls", [0, True, 1.1]), ("max_total_tokens", [-1, 1.5, False]),
            ("max_duration_seconds", [True, 0, "8", float("inf"), float("nan")]),
            ("max_format_retries", [2, -1, True]), ("allow_json_wrappers", [0, "yes"]),
        ):
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    HarnessConfig(**{key: value})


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

    def test_retry_uses_original_nested_arguments_and_keeps_admission_evidence(self):
        calls = []

        def lookup(filters):
            calls.append(list(filters["ids"]))
            if len(calls) == 1:
                filters["ids"].pop()
                raise TimeoutError("retry")
            return filters

        self.registry.register_tool("lookup", lookup, description="Read records")
        proposal = StepProposal("tool", "lookup", {"filters": {"ids": [1, 2]}})
        harness, _, _ = self.make([proposal], [Evaluation(True, "read")])
        result = harness.run("Read both records")
        self.assertEqual(calls, [[1, 2], [1, 2]])
        self.assertEqual(result.steps[0].output["ids"], [1, 2])
        self.assertEqual(proposal.arguments, {"filters": {"ids": [1, 2]}})
        proposal.arguments["filters"]["ids"].clear()
        admission = result.execution_trace.admissions[0]
        for step in (admission.proposals[0], admission.admitted[0], result.steps[0]):
            self.assertEqual(step.arguments, {"filters": {"ids": [1, 2]}})

    def test_result_edits_do_not_rewrite_recorded_trace(self):
        self.registry.register_tool("echo", lambda ids: {"ids": ids}, description="Echo IDs")
        extra = StepProposal("tool", "echo", {"ids": [7]})
        harness, _, _ = self.make([], [Evaluation(False, "more", (extra,)), Evaluation(True, "ok")])
        result = harness.run("Read")
        trace = result.execution_trace
        before = trace.to_json()
        result.steps[0].output["ids"].clear()
        result.steps[0].arguments["ids"].append(8)
        result.evaluations[0].additional_steps[0].arguments["ids"].clear()
        result.trace[0].details.clear()
        self.assertEqual(trace.to_json(), before)

    def test_admission_detaches_pending_steps_before_any_handler_runs(self):
        shared = {"ids": [1, 2]}
        self.registry.register_tool(
            "edit", lambda: shared["ids"].clear(), description="Edit list", read_only=False,
        )
        self.registry.register_tool("read", lambda ids: ids, description="Read IDs")
        harness, _, _ = self.make(
            [StepProposal("tool", "edit"), StepProposal("tool", "read", shared)],
            [Evaluation(True, "ok")],
        )
        result = harness.run("Run both", allow_side_effects=True)
        self.assertEqual(shared["ids"], [])
        self.assertEqual(result.steps[1].output, [1, 2])
        self.assertEqual(result.execution_trace.admissions[0].proposals[1].arguments["ids"], [1, 2])

    def test_invalid_retry_configuration_fails_before_execution(self):
        for invalid in ([TimeoutError], (ValueError, 1), (BaseException,), (str,), None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                RetryPolicy(retry_on=invalid)
        with self.assertRaises(ValueError):
            HarnessConfig(retry=None)
        self.assertFalse(RetryPolicy(retry_on=()).should_retry(
            TimeoutError(), attempt=1, read_only=True))

    def test_nested_argument_keys_must_be_strings_before_deduplication(self):
        for nested in ({"a": 1, 2: "b"}, [{1: "bad"}], ({"ok": {None: 1}},)):
            with self.subTest(nested=nested), self.assertRaises(ContractError):
                StepProposal("tool", "one", {"data": nested})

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

    def test_invalid_phase_usage_preserves_contract_error_and_partial_trace(self):
        class InvalidPlanner:
            def plan(self, request, catalog):
                return PhaseResponse([], usage={"total_tokens": 10})
        harness, _, _ = self.make([], [])
        harness.planner = InvalidPlanner()
        with self.assertRaises(PhaseExecutionError) as caught:
            harness.run("Bad usage")
        self.assertIsInstance(caught.exception.__cause__, ContractError)
        trace = caught.exception.execution_trace
        self.assertEqual(trace.status, "failed")
        self.assertEqual(trace.summary.stages["planner"].invocations, 1)
        self.assertFalse(trace.summary.token_usage.reported)

    def test_invalid_error_usage_cannot_mask_model_failure(self):
        error = ModelCallError("offline", ModelCallData(
            request={}, status="failed", usage="bad", transport_options=None,
        ))
        class FailedPlanner:
            def plan(self, request, catalog):
                raise error
        harness, _, _ = self.make([], [])
        harness.planner = FailedPlanner()
        with self.assertRaises(PhaseExecutionError) as caught:
            harness.run("Failure")
        self.assertIs(caught.exception.__cause__, error)
        trace = caught.exception.execution_trace
        self.assertEqual(trace.llm_calls[0].usage, TokenUsage.unavailable())
        self.assertFalse(trace.summary.token_usage.reported)

    def test_evaluation_contract_rejects_sufficient_with_steps(self):
        with self.assertRaises(ContractError):
            Evaluation(True, "done", (StepProposal("tool", "one"),))


if __name__ == "__main__":
    unittest.main()
