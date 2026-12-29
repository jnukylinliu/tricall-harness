from __future__ import annotations

import json
import unittest

from tricall_harness import (
    Agent, AgentRequest, CapabilityRegistry, ChatMessage, CompactContextBuilder,
    ContextLimits, ContractError, HarnessConfig, PhaseExecutionError, PromptAnswerer, PromptEvaluator,
    PromptPlanner, StepOutcome, TokenUsage, TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion
from tricall_harness.prompts import load_prompt


class FakeChatModel:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append((messages, json_object))
        return ModelCompletion(next(self.replies), TokenUsage(1, 2, 3))


class AgentTests(unittest.TestCase):
    def test_functions_and_prompts_use_the_standard_replan_loop(self):
        def find(query, *, limit=1):
            """Find matching IDs."""
            return [query.upper()][:limit]

        def read(key):
            """Read one record."""
            return {"key": key, "values": [1, 2]}

        def total(values):
            """Add the supplied values."""
            return sum(values)

        model = FakeChatModel([
            '{"steps":[{"kind":"retrieval","name":"find","arguments":{"query":"a"}}]}',
            '{"sufficient":false,"reason":"read","additional_steps":'
            '[{"kind":"tool","name":"read","arguments":{"key":"A"}}]}',
            '{"sufficient":false,"reason":"sum","additional_steps":'
            '[{"kind":"skill","name":"total","arguments":{"values":[1,2]}}]}',
            '{"sufficient":true,"reason":"done","additional_steps":[]}',
            "3",
        ])
        agent = Agent(
            model=model, domain_prompt="SHARED", planner_prompt="PLAN_ONLY",
            evaluator_prompt="CHECK_ONLY", answer_prompt="SAY_ONLY",
            tools=[read], retrievers=[find], skills=[total],
        )
        self.assertIsInstance(agent, TriCallHarness)
        self.assertEqual(model.calls, [])
        result = agent.run("Total for a")
        self.assertEqual([s.kind for s in result.steps], ["retrieval", "tool", "skill"])
        self.assertEqual(result.steps[-1].output, 3)
        self.assertEqual(result.answer, "3")
        self.assertTrue(result.sufficient)
        self.assertEqual(len(result.execution_trace.replans), 2)
        self.assertEqual(result.usage.total_tokens, 15)
        expected = {"planner": "PLAN_ONLY", "evaluator": "CHECK_ONLY", "answer": "SAY_ONLY"}
        for call in result.execution_trace.llm_calls:
            system = call.request["messages"][0]["content"]
            self.assertTrue(system.startswith(load_prompt(call.phase)))
            self.assertIn("SHARED", system)
            for phase, text in expected.items():
                self.assertEqual(text in system, phase == call.phase)
        catalog = model.calls[0][0][1]["content"]
        self.assertIn("Find matching IDs.", catalog)
        self.assertIn("query, limit (optional)", catalog)

    def test_agent_defaults_keep_empty_catalog_and_framework_prompts(self):
        model = FakeChatModel([
            '{"steps":[]}', '{"sufficient":false,"reason":"none","additional_steps":[]}', "unknown",
        ])
        first = Agent(model=model)
        second = Agent(model=model, domain_prompt="  ")
        self.assertIsNot(first.registry, second.registry)
        first.registry.register_tool("unused", lambda: 0, description="Unused")
        result = second.run("Test")
        self.assertEqual(result.execution_trace.authorized_catalog, ())
        self.assertEqual(result.stop_reason, "no_additional_steps")
        self.assertEqual([messages[0]["content"] for messages, _ in model.calls],
                         [load_prompt(p) for p in ("planner", "evaluator", "answer")])

    def test_public_bound_method_does_not_expose_defaults_or_annotations(self):
        class Source:
            def lookup(self, key: "InternalType", *, mode="private_default"):
                """Look up a record."""
                return key

        agent = Agent(model=FakeChatModel([]), tools=[Source().lookup])
        spec, = agent.registry.catalog()
        self.assertEqual((spec.name, spec.scope, spec.read_only), ("lookup", "public", True))
        self.assertEqual(spec.description, "Arguments: key, mode (optional). Look up a record.")

    def test_explicit_registry_preserves_permissions_and_options(self):
        writes = []
        registry = CapabilityRegistry()
        registry.register_skill("save", lambda: writes.append(1), description="Save",
                                scope="app.write", read_only=False)
        replies = ['{"steps":[{"kind":"skill","name":"save","arguments":{}}]}',
                   '{"sufficient":false,"reason":"check","additional_steps":[]}', "reply"]
        model = FakeChatModel(replies * 3)
        context = CompactContextBuilder(ContextLimits(max_history_messages=1))
        exports = []

        class Exporter:
            def export(self, trace):
                exports.append(trace)

        agent = Agent(model=model, registry=registry, context=context,
                      config=HarnessConfig(max_replans=0), trace_exporter=Exporter())
        history = [ChatMessage("user", "OMITTED"), ChatMessage("assistant", "KEEP")]
        for options in ({"allowed_scopes": ("app.write",)}, {"allow_side_effects": True}):
            result = agent.run("Test", history=history, **options)
            self.assertEqual(result.stop_reason, "max_replans")
            self.assertEqual(result.steps, ())
            self.assertEqual(writes, [])
        result = agent.run("Test", history=history, allowed_scopes=("app.write",),
                           allow_side_effects=True)
        self.assertEqual(writes, [1])
        self.assertEqual(len(exports), 3)
        self.assertIs(exports[-1], result.execution_trace)
        for messages, _ in model.calls:
            self.assertNotIn("OMITTED", messages[1]["content"])
            self.assertIn("KEEP", messages[1]["content"])

    def test_invalid_setup_fails_before_model_or_handler_calls(self):
        def valid():
            """A public read."""
            self.fail("unexpected handler call")

        def undocumented():
            pass

        async def asynchronous():
            """Unsupported async read."""

        def positional(key, /):
            """Cannot bind key by name."""

        model = FakeChatModel([])
        registry = CapabilityRegistry()
        with self.assertRaises(ValueError):
            Agent(model=model, registry=registry, tools=[valid])
        self.assertEqual(registry.catalog(), ())
        for handlers in ([valid, valid], [undocumented], [asynchronous], [positional], [None]):
            with self.subTest(handlers=handlers), self.assertRaises(ContractError):
                Agent(model=model, skills=handlers)
        with self.assertRaises(TypeError):
            Agent(model=model, domain_prompt=42)
        with self.assertRaises(TypeError):
            Agent(model=model, answer_prompt=False)
        with self.assertRaises(TypeError):
            Agent(model="missing adapter")
        with self.assertRaises(TypeError):
            Agent(model=model, registry={})
        self.assertEqual(model.calls, [])


class ContextAndPhaseTests(unittest.TestCase):
    @staticmethod
    def prompt_examples(phase):
        return [line for line in load_prompt(phase).splitlines() if line.startswith("{")]

    def test_packaged_json_examples_drive_all_three_review_paths(self):
        def lookup():
            """Check whether details are available."""
            return {"has_details": True}

        def inspect():
            """Read the details."""
            return {"value": 42}

        plan, = self.prompt_examples("planner")
        reviews = self.prompt_examples("evaluator")
        self.assertEqual(len(reviews), 3)
        paths = {}
        for example in reviews:
            obj = json.loads(example)
            paths[obj["sufficient"], bool(obj["additional_steps"])] = example

        more, done, blocked = paths[False, True], paths[True, False], paths[False, False]
        model = FakeChatModel([plan, more, done, "42"])
        result = Agent(model=model, skills=[lookup, inspect]).run("Read available details")
        self.assertEqual(result.stop_reason, "sufficient")
        self.assertEqual([(s.name, s.arguments) for s in result.steps],
                         [("lookup", {}), ("inspect", {})])
        self.assertEqual(result.steps[-1].output["value"], 42)

        model = FakeChatModel([plan, blocked, "No source"])
        result = Agent(model=model, skills=[lookup]).run("Read available details")
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason, "no_additional_steps")
        self.assertEqual(len(result.steps), 1)

    def test_prompt_examples_do_not_grant_capabilities_or_override_domain_text(self):
        plan, = self.prompt_examples("planner")
        blocked = '{"sufficient":false,"reason":"No source","additional_steps":[]}'
        model = FakeChatModel([plan, blocked, "Unknown"])
        result = Agent(model=model, domain_prompt="Shared", answer_prompt="Say Unknown").run("Read A1")
        self.assertEqual(result.steps, ())
        self.assertEqual(result.metrics.rejected_steps, 1)
        for phase, (messages, _) in zip(("planner", "evaluator", "answer"), model.calls):
            system = messages[0]["content"]
            self.assertTrue(system.startswith(load_prompt(phase)))
            self.assertTrue(system.endswith("Say Unknown" if phase == "answer" else "Shared"))
            self.assertNotIn("Shared", messages[1]["content"])

    def test_phase_overrides_and_domain_summary_preserve_host_evidence(self):
        def report():
            """Read records."""
            return {"items": [1, 2], "internal": "PRIVATE"}

        def summarize(output):
            output.pop("internal")
            return {"count": len(output["items"])}

        context = CompactContextBuilder(
            planner=ContextLimits(max_history_messages=1), answer=ContextLimits(max_chars_per_result=4),
            summaries={("skill", "report"): summarize},
        )
        model = FakeChatModel([
            '{"steps":[{"kind":"skill","name":"report","arguments":{}}]}',
            '{"sufficient":true,"reason":"done","additional_steps":[]}', "Two",
        ])
        result = Agent(model=model, skills=[report], context=context).run(
            "Count", history=[ChatMessage("user", "EARLY"), ChatMessage("assistant", "RECENT")])
        plan, review, answer = [messages[1]["content"] for messages, _ in model.calls]
        self.assertNotIn("EARLY", plan)
        self.assertIn("EARLY", review)
        self.assertNotIn("PRIVATE", review + answer)
        row = json.loads(review.split("EXECUTED EVIDENCE (JSON):\n")[1])["results"][0]
        self.assertTrue(row["summarized"])
        self.assertEqual(json.loads(row["output_excerpt"]), {"count": 2})
        self.assertNotIn("output_truncated", result.metrics.phases[1].context_warnings)
        self.assertIn("output_truncated", result.metrics.phases[-1].context_warnings)
        self.assertEqual(result.steps[0].output["internal"], "PRIVATE")
        self.assertEqual(result.execution_trace.steps[0].output, result.steps[0].output)

    def test_summary_failure_never_falls_back_to_raw_output(self):
        def read():
            """Read a value."""
            return "PRIVATE"

        context = CompactContextBuilder(summaries={("tool", "read"): lambda output: float("nan")})
        model = FakeChatModel(['{"steps":[{"kind":"tool","name":"read","arguments":{}}]}'])
        with self.assertRaises(PhaseExecutionError) as caught:
            Agent(model=model, tools=[read], context=context, trace_level="standard",
                  config=HarnessConfig(max_format_retries=1)).run("Read")
        self.assertEqual(caught.exception.phase, "evaluator")
        self.assertEqual(len(model.calls), 1)
        self.assertNotIn("PRIVATE", caught.exception.execution_trace.to_json())

    def test_prompt_cap_includes_system_and_escaped_json(self):
        def read(key):
            """Read by key."""
            return key + '\n"\\' * 1800

        model = FakeChatModel([
            '{"steps":[{"kind":"tool","name":"read","arguments":{"key":"first"}},'
            '{"kind":"tool","name":"read","arguments":{"key":"last"}}]}',
            '{"sufficient":true,"reason":"ok","additional_steps":[]}', "ok",
        ])
        context = CompactContextBuilder(ContextLimits(max_prompt_chars=2100))
        result = Agent(model=model, tools=[read], context=context).run(
            "MY_TASK", history=[ChatMessage("user", "x" * 1500)] * 3)
        for messages, _ in model.calls:
            self.assertLessEqual(sum(len(m["content"]) for m in messages), 2100)
            self.assertIn("MY_TASK", messages[1]["content"])
        review = model.calls[1][0][1]["content"].split("EXECUTED EVIDENCE (JSON):\n")[1]
        evidence = json.loads(review)
        self.assertEqual(evidence["omitted_completed_steps"], 1)
        self.assertEqual(evidence["results"][0]["step_id"], result.steps[-1].step_id)
        self.assertTrue(evidence["results"][0]["truncated"])
        self.assertIn("last", evidence["results"][0]["output_excerpt"])
        self.assertIn("prompt_limited", result.report())
        self.assertIn("STOP REASON: sufficient", model.calls[2][0][1]["content"])

    def test_impossible_prompt_cap_stops_before_model(self):
        model = FakeChatModel([])
        context = CompactContextBuilder(planner=ContextLimits(max_prompt_chars=10))
        with self.assertRaises(PhaseExecutionError) as caught:
            Agent(model=model, context=context, config=HarnessConfig(max_format_retries=1)).run("Task")
        self.assertIsInstance(caught.exception.__cause__, ContractError)
        self.assertEqual(model.calls, [])
        self.assertEqual(caught.exception.metrics.total_llm_calls, 0)
        self.assertIn("prompt_limited", caught.exception.metrics.report())

    def test_tight_planner_cap_keeps_authorized_names_and_valid_json(self):
        model = FakeChatModel(['{"steps":[]}', '{"sufficient":true,"reason":"yes","additional_steps":[]}', "OK"])
        registry = CapabilityRegistry()
        for name in ("first", "last"):
            registry.register_tool(name, lambda: None, description="long" * 200)
        registry.register_tool("internal", lambda: None, description="unavailable", scope="private")
        context = CompactContextBuilder(planner=ContextLimits(max_prompt_chars=1050))
        result = Agent(model=model, context=context, registry=registry).run("Task")
        messages = model.calls[0][0]
        catalog = json.loads(messages[1]["content"].split("AUTHORIZED CAPABILITY CATALOG (JSON):\n")[1])
        self.assertEqual([item["name"] for item in catalog], ["first", "last"])
        self.assertTrue(all(item["description"] and item["description_truncated"] for item in catalog))
        self.assertLessEqual(sum(len(m["content"]) for m in messages), 1050)
        self.assertIn("prompt_limited", result.metrics.phases[0].context_warnings)
        self.assertNotIn("prompt_limited", result.metrics.phases[1].context_warnings)

    def test_invalid_context_options_fail_before_use(self):
        for invalid in (True, 0, -1, 1.5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ContextLimits(max_prompt_chars=invalid)
        with self.assertRaises(TypeError):
            CompactContextBuilder(evaluator={})
        with self.assertRaises(ValueError):
            CompactContextBuilder(summaries={"tool": str})
        with self.assertRaises(ValueError):
            CompactContextBuilder(summaries={("tool", "read"): None})

    def test_wrapper_handling_is_opt_in_and_requires_one_intact_object(self):
        wrapped = 'Result follows. {"steps":[]} Done.'
        for text, enabled in ((wrapped, False), ('[{"steps":[]}]', True),
                              ('{"steps":[]} {"steps":[]}', True),
                              ('Result: {"steps":[],"steps":[]}', True),
                              ('Result: {"steps":NaN}', True)):
            with self.subTest(text=text), self.assertRaises(PhaseExecutionError):
                Agent(model=FakeChatModel([text]), config=HarnessConfig(allow_json_wrappers=enabled)).run("Q")
        model = FakeChatModel([wrapped, 'OK: {"sufficient":true,"reason":"yes","additional_steps":[]}', "A"])
        result = Agent(model=model, config=HarnessConfig(allow_json_wrappers=True)).run("Q")
        self.assertEqual(result.answer, "A")
        self.assertEqual(result.metrics.total_llm_calls, 3)
        self.assertEqual(result.execution_trace.llm_calls[0].response["content"], wrapped)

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

    def test_duplicate_keys_are_rejected_including_nested_step_arguments(self):
        for reply in (
            '{"steps":[],"steps":[]}',
            '{"steps":[{"kind":"tool","name":"one","arguments":{"a":[{"id":1,"id":2}]}}]}',
        ):
            with self.subTest(reply=reply), self.assertRaises(ContractError):
                PromptPlanner(FakeChatModel([reply])).plan(AgentRequest("Test"), [])
        reply = '{"sufficient":false,"sufficient":true,"reason":"ok","additional_steps":[]}'
        with self.assertRaises(ContractError):
            PromptEvaluator(FakeChatModel([reply])).evaluate(AgentRequest("Test"), [], [], 0)


if __name__ == "__main__":
    unittest.main()
