from __future__ import annotations

import json
import unittest
from dataclasses import asdict
from unittest.mock import patch

from tricall_harness import (
    Agent,
    CapabilityRegistry,
    ChatMessage,
    CompactContextBuilder,
    ContextLimits,
    Evaluation,
    HarnessConfig,
    PhaseExecutionError,
    PromptAnswerer,
    PromptEvaluator,
    PromptPlanner,
    StepProposal,
    TokenUsage,
    TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion, OpenAICompatibleChatModel


class QueueModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append({"messages": list(messages), "json_object": json_object})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FixedEvaluator:
    def __init__(self, decisions):
        self.decisions = list(decisions)

    def evaluate(self, request, outcomes, catalog, round_index):
        return self.decisions[round_index]


class FixedAnswerer:
    def answer(self, request, outcomes, evaluations, stop_reason):
        return "answer"


class FakeHTTPResponse:
    def __init__(self, body, status=200):
        self._body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        if size < 0:
            body, self._body = self._body, b""
            return body
        body, self._body = self._body[:size], self._body[size:]
        return body


class ObservabilityTests(unittest.TestCase):
    def test_context_warnings_are_phase_local_and_do_not_retain_content(self):
        def read(key):
            """Read one record."""
            return {"value": "PRIVATE_OUTPUT"}

        model = QueueModel([
            ModelCompletion('{"steps":[{"kind":"tool","name":"read","arguments":{"key":"A"}},'
                            '{"kind":"tool","name":"read","arguments":{"key":"B"}}]}'),
            ModelCompletion('{"sufficient":false,"reason":"cannot see evidence","additional_steps":[]}'),
            ModelCompletion("Unknown"),
            RuntimeError("PRIVATE_ERROR"),
            ModelCompletion('{"steps":[]}'),
            ModelCompletion('{"sufficient":true,"reason":"ok","additional_steps":[]}'),
            ModelCompletion("Done"),
        ])
        limits = ContextLimits(max_history_messages=1, max_history_chars_per_message=1,
                               max_description_chars=2, max_total_evidence_chars=1)
        agent = Agent(model=model, tools=[read], context=CompactContextBuilder(limits),
                      trace_level="off")
        history = (ChatMessage("user", "PRIVATE_A"), ChatMessage("assistant", "PRIVATE_B"))
        result = agent.run("Read", history=history)
        planner, evaluator, answer = result.metrics.phases
        history_codes = {"history_omitted", "history_truncated"}
        evidence_codes = {"arguments_truncated", "output_truncated", "evidence_omitted"}
        self.assertEqual(set(planner.context_warnings), history_codes | {"description_truncated"})
        self.assertEqual(set(evaluator.context_warnings), set(planner.context_warnings) | evidence_codes)
        self.assertEqual(set(answer.context_warnings), history_codes | evidence_codes)
        self.assertIn("output_truncated", result.report())
        self.assertNotIn("PRIVATE", result.report())
        self.assertEqual(result.steps[-1].output["value"], "PRIVATE_OUTPUT")
        with self.assertRaises(PhaseExecutionError) as caught:
            agent.run("Read again", history=history)
        self.assertEqual(caught.exception.metrics.phases[0].context_warnings, planner.context_warnings)
        fresh = agent.run("New question")
        self.assertEqual(fresh.metrics.phases[0].context_warnings, ("description_truncated",))
        self.assertEqual(fresh.metrics.phases[-1].context_warnings, ())

    def test_metrics_and_evidence_are_independent_of_retention(self):
        for level in ("full", "standard", "minimal", "off"):
            with self.subTest(level=level):
                attempts = []

                def read(key):
                    attempts.append(key)
                    if len(attempts) == 1:
                        raise TimeoutError("PRIVATE_TIMEOUT")
                    return {"value": "PRIVATE_OUTPUT"}

                registry = CapabilityRegistry()
                registry.register_tool("read_item", read, description="PRIVATE_DESCRIPTION",
                                       scope="PRIVATE_SCOPE")
                model = QueueModel([
                    ModelCompletion('{"steps":[{"kind":"tool","name":"PRIVATE_UNKNOWN","arguments":{}}]}',
                                    TokenUsage(10, 1, 11)),
                    ModelCompletion('{"sufficient":false,"reason":"PRIVATE_REASON","additional_steps":'
                                    '[{"kind":"tool","name":"read_item","arguments":{"key":"PRIVATE_KEY"}}]}',
                                    TokenUsage(20, 2, 22)),
                    ModelCompletion('{"sufficient":true,"reason":"PRIVATE_OK","additional_steps":[]}',
                                    TokenUsage(30, 3, 33)),
                    ModelCompletion("PRIVATE_ANSWER", TokenUsage(40, 4, 44)),
                ])
                agent = Agent(model=model, domain_prompt="PRIVATE_RULE", registry=registry,
                              trace_level=level)
                result = agent.run("PRIVATE_QUESTION", allowed_scopes=["PRIVATE_SCOPE"],
                                   history=[ChatMessage("user", "PRIVATE_HISTORY")])
                self.assertEqual(result.answer, "PRIVATE_ANSWER")
                self.assertEqual(result.steps[0].output, {"value": "PRIVATE_OUTPUT"})
                self.assertIn("PRIVATE_OUTPUT", model.calls[-1]["messages"][1]["content"])
                self.assertEqual(attempts, ["PRIVATE_KEY", "PRIVATE_KEY"])
                m = result.metrics
                self.assertEqual(m.trace_level, level)
                self.assertEqual(m.total_llm_calls, 4)
                self.assertEqual(m.reported_llm_calls, 4)
                self.assertEqual(m.token_usage, TokenUsage(100, 10, 110))
                self.assertEqual(m.stages["evaluator"].token_usage, TokenUsage(50, 5, 55))
                self.assertEqual((m.total_steps, m.failed_steps, m.total_retries), (1, 0, 1))
                self.assertEqual((m.total_replans, m.rejected_steps), (1, 1))
                self.assertEqual([p.round_index for p in m.phases], [None, 0, 1, None])
                self.assertEqual([p.token_usage.total_tokens for p in m.phases], [11, 22, 33, 44])
                self.assertAlmostEqual(m.duration_ms, result.duration_ms, places=2)
                self.assertAlmostEqual(sum(s.duration_ms for s in m.stages.values())
                                       + m.other_duration_ms, m.duration_ms, delta=0.01)
                self.assertGreaterEqual(m.model_duration_ms, 0)
                self.assertLessEqual(m.model_duration_ms, m.duration_ms + 0.001)
                self.assertAlmostEqual(m.non_model_duration_ms + m.model_duration_ms, m.duration_ms,
                                       delta=0.001)
                self.assertEqual(result.to_dict()["metrics"], m.to_dict())
                self.assertAlmostEqual(m.estimate_cost(input_per_million=2, output_per_million=6),
                                       0.00026)
                self.assertNotIn("PRIVATE", json.dumps(m.to_dict()))
                report = result.report()
                self.assertIn("110", report)
                self.assertIn("Evaluator #2", report)
                self.assertNotIn("PRIVATE", report)
                trace = result.execution_trace
                if level == "off":
                    self.assertIsNone(trace)
                    self.assertEqual(result.trace, ())
                    continue
                self.assertEqual(trace.summary, m)
                self.assertIsNot(trace.summary.stages, m.stages)
                self.assertEqual(trace.timeline, result.trace)
                if level == "full":
                    self.assertIn("PRIVATE_TIMEOUT", trace.to_json())
                    self.assertIn("PRIVATE_KEY", trace.to_json())
                else:
                    self.assertNotIn("PRIVATE", trace.to_json())
                    self.assertNotIn("PRIVATE", repr(result.trace))
                    if level == "standard":
                        self.assertEqual(trace.steps[0].name, "read_item")
                        self.assertEqual(trace.steps[0].attempts[0].error_type, "TimeoutError")
                        self.assertEqual(trace.replans[0].status, "accepted")
                        self.assertEqual(trace.admissions[0].rejected[0].reason, "not_in_allowed_catalog")
                        self.assertTrue(trace.evaluations[-1].sufficient)
                    else:
                        self.assertNotIn("read_item", trace.to_json())
                        self.assertFalse(trace.steps or trace.admissions or trace.llm_calls)

    def test_metrics_distinguish_missing_partial_and_reported_zero(self):
        for usage, label in ((TokenUsage(), "complete"), (TokenUsage.unavailable(), "partial")):
            model = QueueModel([
                ModelCompletion('{"steps":[]}', TokenUsage(5, 2, 7)),
                ModelCompletion('{"sufficient":true,"reason":"ok","additional_steps":[]}', usage),
                ModelCompletion("OK", TokenUsage()),
            ])
            result = Agent(model=model, trace_level="off").run("question")
            self.assertEqual(result.metrics.token_usage.total_tokens, 7)
            self.assertEqual(result.metrics.reported_llm_calls, 3 if usage.reported else 2)
            self.assertIn(label, result.report())
            self.assertEqual(result.metrics.usage_coverage, label)
            cost = result.metrics.estimate_cost(input_per_million=1, output_per_million=1)
            if usage.reported:
                self.assertAlmostEqual(cost, 0.000007)
            else:
                self.assertIsNone(cost)

    def test_invalid_trace_level_rejected_at_construction(self):
        for invalid in ("verbose", "", None, True, []):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Agent(model=QueueModel([]), trace_level=invalid)

    def test_failed_step_and_blocked_followup_are_not_counted_as_a_replan(self):
        def read():
            """Read the item."""
            raise TimeoutError("PRIVATE_FAILURE")

        model = QueueModel([
            ModelCompletion('{"steps":[{"kind":"tool","name":"read","arguments":{}}]}'),
            ModelCompletion('{"sufficient":false,"reason":"PRIVATE_REASON","additional_steps":'
                            '[{"kind":"tool","name":"PRIVATE_NAME","arguments":{}}]}'),
            ModelCompletion("Unable to read."),
        ])
        result = Agent(model=model, tools=[read], config=HarnessConfig(max_replans=0),
                       trace_level="standard").run("Read")
        metrics = result.metrics
        self.assertEqual(metrics.stop_reason, "max_replans")
        self.assertEqual((metrics.total_steps, metrics.failed_steps, metrics.total_retries), (1, 1, 1))
        self.assertEqual((metrics.total_replans, metrics.rejected_steps), (0, 0))
        self.assertEqual(result.execution_trace.replans[0].status, "blocked_max_replans")
        self.assertNotIn("PRIVATE", result.execution_trace.to_json())
        for invalid in (-1, True, "1", float("nan"), float("inf")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                metrics.estimate_cost(input_per_million=invalid, output_per_million=2)

    def test_standard_trace_excludes_raw_transport_data_on_parse_failure(self):
        body = json.dumps({
            "choices": [{"message": {"content": "PRIVATE_BAD_JSON"}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        }).encode()
        model = OpenAICompatibleChatModel(
            base_url="https://provider.example", model="PRIVATE_MODEL", api_key="PRIVATE_KEY"
        )
        with patch("tricall_harness.adapters.openai_compatible.urlopen",
                   return_value=FakeHTTPResponse(body)), self.assertRaises(PhaseExecutionError) as caught:
            Agent(model=model, trace_level="standard").run("PRIVATE_INPUT")
        exc = caught.exception
        self.assertEqual(exc.metrics.token_usage, TokenUsage(7, 3, 10))
        self.assertIn("Planner failed", exc.metrics.report())
        self.assertNotIn("PRIVATE", exc.execution_trace.to_json())
        call = exc.execution_trace.llm_calls[0]
        self.assertEqual((call.http_status, call.status, call.capture_level), (200, "failed", "transport"))
        self.assertIsNone(call.response_body)
        self.assertIsNone(call.request)
        self.assertIsNone(call.error_message)

    def test_full_model_messages_raw_response_and_stage_aggregation(self):
        registry = CapabilityRegistry()
        registry.register_tool(
            "read_one", lambda: {"value": 1}, description="Return one value"
        )
        registry.register_tool(
            "read_two", lambda: {"value": 2}, description="Return another value"
        )
        model = QueueModel([
            ModelCompletion(
                '{"steps":[{"kind":"tool","name":"read_one","arguments":{}}]}',
                TokenUsage(10, 2, 12),
            ),
            ModelCompletion(
                '{"sufficient":false,"reason":"Need second value",'
                '"additional_steps":[{"kind":"tool","name":"read_two","arguments":{}}]}',
                TokenUsage(20, 3, 23),
            ),
            ModelCompletion(
                '{"sufficient":true,"reason":"Both values are available",'
                '"additional_steps":[]}',
                TokenUsage(25, 4, 29),
            ),
            ModelCompletion("Both values are 1 and 2.", TokenUsage(30, 5, 35)),
        ])
        harness = TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=registry,
        )

        result = harness.run("Read both values")
        run_trace = result.execution_trace
        self.assertIsNotNone(run_trace)
        self.assertEqual(
            [call.phase for call in run_trace.llm_calls],
            ["planner", "evaluator", "evaluator", "answer"],
        )
        self.assertEqual(
            [call.round_index for call in run_trace.llm_calls],
            [None, 0, 1, None],
        )
        self.assertEqual(run_trace.request.question, "Read both values")
        self.assertEqual([spec.name for spec in run_trace.authorized_catalog], ["read_one", "read_two"])
        self.assertEqual(run_trace.allowed_scopes, ())
        self.assertFalse(run_trace.allow_side_effects)
        self.assertEqual(run_trace.config["max_replans"], 3)
        self.assertEqual(run_trace.llm_calls[0].capture_level, "phase_boundary")
        self.assertEqual(
            run_trace.llm_calls[0].request["messages"][0]["role"], "system"
        )
        self.assertIn("AUTHORIZED CAPABILITY CATALOG", run_trace.llm_calls[0].request["messages"][1]["content"])
        self.assertIn("read_one", run_trace.llm_calls[0].response["content"])
        self.assertEqual(
            run_trace.llm_calls[0].parsed_response["steps"][0]["name"], "read_one"
        )
        self.assertEqual(run_trace.summary.token_usage.total_tokens, 99)
        self.assertTrue(run_trace.summary.token_usage.reported)
        self.assertEqual(
            set(run_trace.summary.stages),
            {"planner", "runtime", "evaluator", "replanner", "answer"},
        )
        self.assertEqual(run_trace.summary.stages["planner"].llm_calls, 1)
        self.assertEqual(run_trace.summary.stages["evaluator"].llm_calls, 2)
        self.assertEqual(run_trace.summary.stages["evaluator"].token_usage.total_tokens, 52)
        self.assertEqual(run_trace.summary.stages["runtime"].invocations, 3)
        self.assertIsNone(run_trace.summary.stages["runtime"].token_usage)
        self.assertEqual(run_trace.summary.stages["replanner"].invocations, 1)
        self.assertEqual(run_trace.summary.stages["answer"].token_usage.total_tokens, 35)
        self.assertEqual(len(run_trace.admissions), 2)
        self.assertEqual([a.source for a in run_trace.admissions], ["planner", "evaluator"])
        self.assertEqual([s.name for s in run_trace.steps], ["read_one", "read_two"])
        self.assertEqual(run_trace.steps[0].output, {"value": 1})
        self.assertEqual(run_trace.steps[0].scope, "public")
        self.assertTrue(run_trace.steps[0].read_only)
        self.assertEqual(run_trace.steps[1].arguments, {})
        # The exported structure is directly JSON serializable and preserves
        # the native message list rather than a prose summary.
        exported = json.loads(run_trace.to_json())
        self.assertEqual(exported["llm_calls"][0]["request"]["messages"][0]["role"], "system")
        self.assertEqual(json.loads(result.to_json())["execution_trace"]["schema_version"], "1.0")
        for record in (result, run_trace):
            for indent in (0, 2):
                expected = json.dumps(record.to_dict(), ensure_ascii=False, indent=indent)
                self.assertEqual(record.to_json(indent=indent), expected)

    def test_openai_compatible_adapter_captures_native_http_payloads_without_headers(self):
        response_payload = {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "model": "test-model",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": '{"ok":true}'},
                "finish_reason": "stop",
            }],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
        }
        response_body = json.dumps(response_payload, ensure_ascii=False).encode("utf-8")
        captured = {}

        def fake_urlopen(request, timeout):
            captured["request_body"] = request.data.decode("utf-8")
            captured["headers"] = dict(request.header_items())
            captured["timeout"] = timeout
            return FakeHTTPResponse(response_body)

        model = OpenAICompatibleChatModel(
            base_url="https://provider.example/v1",
            model="test-model",
            api_key="DO_NOT_CAPTURE_THIS_KEY",
        )
        with patch("tricall_harness.adapters.openai_compatible.urlopen", fake_urlopen):
            completion = model.complete(
                [{"role": "system", "content": "system"},
                 {"role": "user", "content": "question"}],
                json_object=True,
            )

        call = completion.call_data
        self.assertEqual(call.capture_level, "transport")
        self.assertEqual(call.request["model"], "test-model")
        self.assertEqual(call.request["messages"][1]["content"], "question")
        self.assertEqual(call.response, response_payload)
        self.assertEqual(call.response_body, response_body.decode("utf-8"))
        self.assertEqual(call.transport_options["timeout_seconds"], 45.0)
        self.assertEqual(call.request_body, captured["request_body"])
        self.assertNotIn("DO_NOT_CAPTURE_THIS_KEY", call.request_body)
        self.assertNotIn("DO_NOT_CAPTURE_THIS_KEY", json.dumps(asdict(call)))
        self.assertEqual(completion.usage.total_tokens, 10)
        self.assertTrue(completion.usage.reported)


    def test_adapter_does_not_truncate_large_response_bodies(self):
        large_text = "x" * 4_100_000
        payload = {
            "id": "large-response",
            "model": "test-model",
            "choices": [{"message": {"role": "assistant", "content": large_text}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        body = json.dumps(payload).encode("utf-8")
        model = OpenAICompatibleChatModel(
            base_url="https://provider.example/v1", model="test-model", api_key="not-in-trace"
        )
        with patch("tricall_harness.adapters.openai_compatible.urlopen", lambda request, timeout: FakeHTTPResponse(body)):
            completion = model.complete([{"role": "user", "content": "large"}])
        self.assertEqual(len(completion.text), 4_100_000)
        self.assertEqual(len(completion.call_data.response_body), len(body.decode("utf-8")))

    def test_partial_or_malformed_provider_usage_preserves_reply_and_valid_counts(self):
        model = OpenAICompatibleChatModel(
            base_url="https://provider.example", model="offline", api_key="dummy"
        )
        cases = [
            ({}, TokenUsage.unavailable()),
            ({"prompt_tokens": 4}, TokenUsage(4, 0, 0, reported=False)),
            ({"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, TokenUsage()),
        ]
        for bad in (True, -1, 7.5, "7", "bad", None):
            raw = {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": bad}
            cases.append((raw, TokenUsage(4, 3, 0, reported=False)))
        for raw, expected in cases:
            body = json.dumps({"choices": [{"message": {"content": "ok"}}], "usage": raw})
            with self.subTest(raw=raw), patch(
                "tricall_harness.adapters.openai_compatible.urlopen",
                return_value=FakeHTTPResponse(body.encode()),
            ):
                reply = model.complete([])
                self.assertEqual(reply.text, "ok")
                self.assertEqual(reply.usage, expected)
                self.assertEqual(reply.call_data.usage, expected)
                self.assertEqual(reply.call_data.response_body, body)

    def test_invalid_provider_json_preserves_raw_transport_error(self):
        model = OpenAICompatibleChatModel(
            base_url="https://provider.example", model="offline", api_key="dummy"
        )
        harness = TriCallHarness(planner=PromptPlanner(model), evaluator=FixedEvaluator([]),
                                 answerer=FixedAnswerer(), registry=CapabilityRegistry())
        for invalid in ('"extra":1,"extra":2', '"extra":NaN', '"extra":1e999'):
            body = '{"choices":[{"message":{"content":"{}"}}],' + invalid + '}'
            with self.subTest(invalid=invalid), patch(
                "tricall_harness.adapters.openai_compatible.urlopen",
                return_value=FakeHTTPResponse(body.encode()),
            ), self.assertRaises(PhaseExecutionError) as caught:
                harness.run("Test")
            call = caught.exception.execution_trace.llm_calls[0]
            self.assertEqual(call.error_type, "InvalidJSONResponse")
            self.assertEqual(call.response_body, body)
            self.assertIsNone(call.response)
            self.assertEqual(call.http_status, 200)

    def test_custom_model_cannot_change_recorded_phase_messages(self):
        class EditingModel:
            def complete(self, messages, *, json_object=False):
                messages[0]["content"] = "overwritten"
                return ModelCompletion('{"steps":[]}')

        result = TriCallHarness(
            planner=PromptPlanner(EditingModel()), evaluator=FixedEvaluator([Evaluation(True, "ok")]),
            answerer=FixedAnswerer(), registry=CapabilityRegistry(),
        ).run("Read")
        messages = result.execution_trace.llm_calls[0].request["messages"]
        self.assertIn("Planner phase", messages[0]["content"])

    def test_invalid_custom_model_usage_keeps_raw_reply_in_failed_trace(self):
        model = QueueModel([ModelCompletion('{"steps":[]}', usage="bad")])
        harness = TriCallHarness(planner=PromptPlanner(model), evaluator=FixedEvaluator([]),
                                 answerer=FixedAnswerer(), registry=CapabilityRegistry())
        with self.assertRaises(PhaseExecutionError) as caught:
            harness.run("Read")
        trace = caught.exception.execution_trace
        self.assertEqual(trace.summary.total_llm_calls, 1)
        self.assertEqual(trace.llm_calls[0].response["content"], '{"steps":[]}')
        self.assertEqual(trace.llm_calls[0].status, "failed")
        self.assertEqual(trace.llm_calls[0].usage, TokenUsage.unavailable())

    def test_failed_model_phase_exposes_partial_lossless_trace(self):
        registry = CapabilityRegistry()
        model = QueueModel([ConnectionError("provider unavailable")])
        harness = TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=FixedEvaluator([Evaluation(False, "not reached")]),
            answerer=FixedAnswerer(),
            registry=registry,
        )
        with self.assertRaises(PhaseExecutionError) as caught:
            harness.run("Will fail in Planner")
        partial = caught.exception.execution_trace
        self.assertEqual(partial.status, "failed")
        self.assertEqual(len(partial.llm_calls), 1)
        self.assertEqual(partial.llm_calls[0].status, "failed")
        self.assertEqual(partial.llm_calls[0].error_type, "ConnectionError")
        self.assertEqual(partial.llm_calls[0].request["messages"][1]["content"], "CURRENT QUESTION:\nWill fail in Planner\nRECENT HISTORY (JSON):\n{\"messages\": [], \"omitted_messages\": 0}\nAUTHORIZED CAPABILITY CATALOG (JSON):\n[]")

    def test_runtime_trace_preserves_each_retry_attempt_and_full_error(self):
        calls = []

        def flaky_tool():
            calls.append(len(calls) + 1)
            if len(calls) == 1:
                raise TimeoutError("transient provider-side detail")
            return {"ok": True, "items": [1, 2, 3]}

        registry = CapabilityRegistry()
        registry.register_tool("flaky", flaky_tool, description="Retrying read")
        model = QueueModel([
            ModelCompletion('{"steps":[{"kind":"tool","name":"flaky","arguments":{}}]}', TokenUsage(1, 1, 2)),
            ModelCompletion('{"sufficient":true,"reason":"done","additional_steps":[]}', TokenUsage(1, 1, 2)),
            ModelCompletion("done", TokenUsage(1, 1, 2)),
        ])
        result = TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=registry,
            config=HarnessConfig(),
        ).run("Run flaky tool")
        step = result.execution_trace.steps[0]
        self.assertEqual(step.status, "completed")
        self.assertEqual(len(step.attempts), 2)
        self.assertEqual(step.attempts[0].error_message, "transient provider-side detail")
        self.assertEqual(step.attempts[1].output, {"ok": True, "items": [1, 2, 3]})
        self.assertEqual(step.output, {"ok": True, "items": [1, 2, 3]})

    def test_unreported_usage_is_not_misrepresented_as_reported_zero(self):
        registry = CapabilityRegistry()
        model = QueueModel([
            ModelCompletion('{"steps":[]}'),
            ModelCompletion('{"sufficient":false,"reason":"no data","additional_steps":[]}'),
            ModelCompletion("not enough evidence"),
        ])
        result = TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=registry,
        ).run("No capabilities available")
        self.assertEqual(result.usage.total_tokens, 0)
        self.assertFalse(result.usage.reported)
        self.assertFalse(result.execution_trace.summary.token_usage.reported)


if __name__ == "__main__":
    unittest.main()
