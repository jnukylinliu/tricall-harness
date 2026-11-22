from __future__ import annotations

import json
import unittest
from dataclasses import asdict
from unittest.mock import patch

from tricall_harness import (
    CapabilityRegistry,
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
