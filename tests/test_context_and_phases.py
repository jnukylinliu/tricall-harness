from __future__ import annotations

import json
import unittest

from tricall_harness import (
    AgentRequest, CapabilityRegistry, ChatMessage, CompactContextBuilder,
    ContextLimits, ContractError, PromptAnswerer, PromptEvaluator, PromptPlanner,
    StepOutcome, TokenUsage,
)
from tricall_harness.adapters import ModelCompletion


class FakeChatModel:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append((messages, json_object))
        return ModelCompletion(next(self.replies), TokenUsage(1, 2, 3))


class ContextAndPhaseTests(unittest.TestCase):
    def test_context_is_bounded_and_deterministic(self):
        builder = CompactContextBuilder(ContextLimits(
            max_history_messages=2, max_history_chars_per_message=10,
            max_chars_per_result=20, max_total_evidence_chars=25,
        ))
        request = AgentRequest("Q", (ChatMessage("user", "a"),
                                     ChatMessage("assistant", "x" * 40),
                                     ChatMessage("user", "b")))
        history = json.loads(builder.history(request))
        self.assertEqual(history["omitted_messages"], 1)
        self.assertTrue(history["messages"][0]["truncated"])
        outcomes = [
            StepOutcome("step_0001", "tool", "one", "completed", 1, 10, output="A" * 500),
            StepOutcome("step_0002", "tool", "two", "failed", 1, 10, error_type="ValueError"),
        ]
        evidence = json.loads(builder.evidence(outcomes))
        self.assertEqual(len(evidence["results"]), 2)
        self.assertTrue(evidence["results"][0]["truncated"])
        self.assertNotIn("A" * 100, builder.evidence(outcomes))

    def test_json_compatible_mixed_dict_keys_are_renderable(self):
        builder = CompactContextBuilder()
        outcome = StepOutcome("step_0001", "tool", "mixed", "completed", 1, 1,
                              output={"a": 1, 2: "two"})
        evidence = json.loads(builder.evidence([outcome]))
        self.assertEqual(len(evidence["results"]), 1)
        self.assertIn("two", evidence["results"][0]["output_excerpt"])

    def test_model_phase_json_contracts_and_usage(self):
        model = FakeChatModel([
            '{"steps":[{"kind":"tool","name":"one","arguments":{}}]}',
            '{"sufficient":true,"reason":"complete","additional_steps":[]}',
            'The documented answer.',
        ])
        registry = CapabilityRegistry()
        registry.register_tool("one", lambda: "one", description="Test")
        request = AgentRequest("Test")
        catalog = registry.catalog()
        plan = PromptPlanner(model).plan(request, catalog)
        self.assertEqual(plan.value[0].name, "one")
        assessment = PromptEvaluator(model).evaluate(request, [], catalog, 0)
        self.assertTrue(assessment.value.sufficient)
        answer = PromptAnswerer(model).answer(request, [], [assessment.value], "sufficient")
        self.assertEqual(answer.value, "The documented answer.")
        self.assertEqual(answer.usage.total_tokens, 3)
        self.assertEqual([is_json for _, is_json in model.calls], [True, True, False])

    def test_model_cannot_assign_step_ids(self):
        model = FakeChatModel([
            '{"steps":[{"step_id":"hacked","kind":"tool",'
            '"name":"one","arguments":{}}]}',
        ])
        with self.assertRaises(ContractError):
            PromptPlanner(model).plan(AgentRequest("Test"), [])

    def test_invalid_evaluation_json_is_rejected(self):
        model = FakeChatModel([
            '{"sufficient":true,"reason":"yes","additional_steps":'
            '[{"kind":"tool","name":"one","arguments":{}}]}',
        ])
        with self.assertRaises(ContractError):
            PromptEvaluator(model).evaluate(AgentRequest("Test"), [], [], 0)

    def test_json_wrapped_in_fence(self):
        model = FakeChatModel(['```json\n{"steps":[]}\n```'])
        response = PromptPlanner(model).plan(AgentRequest("Test"), [])
        self.assertEqual(response.value, ())


if __name__ == "__main__":
    unittest.main()
