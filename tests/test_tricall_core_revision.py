"""Regression tests for the reviewed TriCall Core. No network, no API key."""
from __future__ import annotations

import json
import unittest

from tricall_harness import (
    AgentRequest, CapabilityRegistry, ChatMessage, CompactContextBuilder,
    ContextLimits, PromptAnswerer, PromptEvaluator, PromptPlanner,
    StepOutcome, TriCallHarness, TokenUsage,
)
from tricall_harness.core.models import ModelCompletion
from tricall_harness.prompts import load_prompt


class RecordingModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append((list(messages), json_object))
        return ModelCompletion(next(self.responses), TokenUsage(3, 2, 5))


class CoreRevisionTests(unittest.TestCase):
    def test_legacy_constructors_keep_exact_original_framework_prompt(self):
        model = RecordingModel(['{"steps":[]}'])
        planner = PromptPlanner(model)
        planner.plan(AgentRequest('Q'), [])
        self.assertEqual(model.calls[0][0][0]['content'], load_prompt('planner'))
        self.assertTrue(model.calls[0][1])

        model = RecordingModel(['{"sufficient":false,"reason":"none","additional_steps":[]}'])
        evaluator = PromptEvaluator(model)
        evaluator.evaluate(AgentRequest('Q'), [], [], 0)
        self.assertEqual(model.calls[0][0][0]['content'], load_prompt('evaluator'))
        self.assertTrue(model.calls[0][1])

        model = RecordingModel(['unknown'])
        answerer = PromptAnswerer(model)
        answerer.answer(AgentRequest('Q'), [], [], 'no_additional_steps')
        self.assertEqual(model.calls[0][0][0]['content'], load_prompt('answer'))
        self.assertFalse(model.calls[0][1])

    def test_all_three_domain_prompts_are_applied_and_contracts_kept(self):
        model = RecordingModel([
            '{"steps":[{"kind":"tool","name":"lookup","arguments":{"id":"X"}}]}',
            '{"sufficient":true,"reason":"domain evidence sufficient","additional_steps":[]}',
            'Domain-compliant answer',
        ])
        registry = CapabilityRegistry()
        registry.register_tool('lookup', lambda id: {"id": id, "value": 3},
                               description='Look up a test record. Input: id string.')
        harness = TriCallHarness(
            planner=PromptPlanner(model, domain_prompt='PLANNER_DOMAIN_ONLY'),
            evaluator=PromptEvaluator(model, domain_prompt='EVALUATOR_DOMAIN_ONLY'),
            answerer=PromptAnswerer(model, domain_prompt='ANSWER_DOMAIN_ONLY'),
            registry=registry,
        )
        result = harness.run('Look up X')
        self.assertTrue(result.sufficient)
        self.assertEqual(result.stop_reason, 'sufficient')
        self.assertEqual(result.steps[0].arguments, {'id': 'X'})
        self.assertEqual(result.steps[0].output, {'id': 'X', 'value': 3})
        self.assertEqual(result.answer, 'Domain-compliant answer')
        self.assertEqual(len(result.evaluations), 1)
        self.assertEqual(len(model.calls), 3)
        self.assertEqual([x[1] for x in model.calls], [True, True, False])
        for i, (messages, _) in enumerate(model.calls):
            self.assertEqual(len(messages), 2)
            self.assertEqual([m['role'] for m in messages], ['system', 'user'])
            phase = ['planner', 'evaluator', 'answer'][i]
            self.assertTrue(messages[0]['content'].startswith(load_prompt(phase)))
            self.assertIn(['PLANNER_DOMAIN_ONLY','EVALUATOR_DOMAIN_ONLY','ANSWER_DOMAIN_ONLY'][i], messages[0]['content'])
            other_prompts = ['PLANNER_DOMAIN_ONLY', 'EVALUATOR_DOMAIN_ONLY', 'ANSWER_DOMAIN_ONLY']
            for j, other in enumerate(other_prompts):
                if j != i:
                    self.assertNotIn(other, messages[0]['content'])
        evidence = json.loads(model.calls[1][0][1]['content'].split('EXECUTED EVIDENCE (JSON):\n', 1)[1])
        self.assertEqual(evidence['results'][0]['arguments_excerpt'], '{"id": "X"}')
        self.assertEqual(json.loads(evidence['results'][0]['output_excerpt'])['value'], 3)
        self.assertEqual(result.usage.total_tokens, 15)

    def test_domain_prompts_allow_none_blank_and_strip_whitespace(self):
        model = RecordingModel(['{"steps":[]}'])
        planner = PromptPlanner(model, domain_prompt='  ')
        planner.plan(AgentRequest('Q'), [])
        self.assertEqual(model.calls[0][0][0]['content'], load_prompt('planner'))
        model2 = RecordingModel(['{"steps":[]}'])
        PromptPlanner(model2, domain_prompt='  Follow domain  ').plan(AgentRequest('Q'), [])
        self.assertIn('Follow domain', model2.calls[0][0][0]['content'])
        self.assertNotIn('  Follow domain  ', model2.calls[0][0][0]['content'])

    def test_invalid_domain_prompt_fails_early(self):
        model = RecordingModel([])
        for cls in [PromptPlanner, PromptEvaluator, PromptAnswerer]:
            with self.subTest(cls=cls.__name__):
                with self.assertRaises(TypeError):
                    cls(model, domain_prompt={'wrong': 'type'})

    def test_positional_context_argument_still_works(self):
        model = RecordingModel(['{"steps":[]}'])
        context = CompactContextBuilder(ContextLimits(max_history_messages=1))
        planner = PromptPlanner(model, context)
        planner.plan(AgentRequest('Q'), [])
        self.assertIs(planner.context, context)

    def test_evaluator_can_read_history_and_executed_arguments(self):
        model = RecordingModel([
            '{"steps":[{"kind":"tool","name":"lookup","arguments":{"id":"B"}}]}',
            '{"sufficient":true,"reason":"ok","additional_steps":[]}',
            'done',
        ])
        registry = CapabilityRegistry()
        registry.register_tool('lookup', lambda id: {'id': id}, description='Example lookup')
        harness = TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=registry,
        )
        result = harness.run('Look up the same item', history=(ChatMessage('user', 'Item B'),))
        self.assertTrue(result.sufficient)
        evaluator_input = model.calls[1][0][1]['content']
        self.assertIn('RECENT HISTORY (JSON):', evaluator_input)
        self.assertIn('Item B', evaluator_input)
        self.assertIn('"arguments_excerpt":', evaluator_input)
        parsed = json.loads(evaluator_input.split('EXECUTED EVIDENCE (JSON):\n', 1)[1])
        self.assertEqual(json.loads(parsed['results'][0]['arguments_excerpt']), {'id': 'B'})
        self.assertEqual(result.to_dict()['steps'][0]['arguments'], {'id':'B'})

    def test_replan_still_uses_three_roles_with_two_evaluations(self):
        model = RecordingModel([
            '{"steps":[{"kind":"tool","name":"one","arguments":{"id":"X"}}]}',
            '{"sufficient":false,"reason":"need two","additional_steps":[{"kind":"tool","name":"two","arguments":{"id":"X"}}]}',
            '{"sufficient":true,"reason":"all present","additional_steps":[]}',
            'complete',
        ])
        registry = CapabilityRegistry()
        registry.register_tool('one', lambda id: {'id': id, 'one': 1}, description='One')
        registry.register_tool('two', lambda id: {'id': id, 'two': 2}, description='Two')
        result = TriCallHarness(
            planner=PromptPlanner(model, domain_prompt='domain one'),
            evaluator=PromptEvaluator(model, domain_prompt='domain two'),
            answerer=PromptAnswerer(model, domain_prompt='domain three'),
            registry=registry,
        ).run('Need one and two')
        self.assertTrue(result.sufficient)
        self.assertEqual(len(result.steps), 2)
        self.assertEqual(len(result.evaluations), 2)
        self.assertEqual(len(model.calls), 4)
        self.assertEqual(result.usage.total_tokens, 20)
        self.assertEqual([s.step_id for s in result.steps], ['step_0001', 'step_0002'])

    def test_evidence_argument_budget_remains_bounded(self):
        context = CompactContextBuilder(ContextLimits(
            max_chars_per_arguments=20, max_chars_per_result=20,
            max_total_evidence_chars=30,
        ))
        outcome = StepOutcome('step_0001', 'tool', 'lookup', 'completed', 1, 4,
                              output={'payload': 'Y'*300}, arguments={'id': 'X'*300})
        evidence = json.loads(context.evidence([outcome]))
        self.assertEqual(len(evidence['results']),1)
        r=evidence['results'][0]
        self.assertTrue(r['arguments_truncated'])
        self.assertTrue(r['truncated'])
        self.assertLessEqual(len(r['arguments_excerpt'])+len(r['output_excerpt']), 30)
        self.assertTrue(r['arguments_excerpt'])

    def test_failed_step_keeps_error_and_input_metadata(self):
        class Broken:
            def __call__(self, x):
                raise ValueError('private details')
        registry=CapabilityRegistry()
        registry.register_tool('broken', Broken(), description='Failure')
        model=RecordingModel([
            '{"steps":[{"kind":"tool","name":"broken","arguments":{"x":"a"}}]}',
            '{"sufficient":false,"reason":"failed","additional_steps":[]}',
            'Failed',
        ])
        result=TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=registry,
        ).run('Try broken')
        self.assertFalse(result.sufficient)
        self.assertEqual(result.steps[0].error_type,'ValueError')
        self.assertEqual(result.steps[0].arguments,{'x':'a'})
        self.assertIn('private details', result.execution_trace.steps[0].error_message)
        self.assertNotIn('private details', json.dumps([event.details for event in result.trace]))
        self.assertIn('arguments_excerpt', model.calls[1][0][1]['content'])

    def test_fails_closed_when_unregistered_step_proposed(self):
        model=RecordingModel([
            '{"steps":[{"kind":"tool","name":"unregistered","arguments":{}}]}',
            '{"sufficient":false,"reason":"unsupported","additional_steps":[]}',
            'Unsupported',
        ])
        result=TriCallHarness(
            planner=PromptPlanner(model),
            evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model),
            registry=CapabilityRegistry(),
        ).run('Run unregistered')
        self.assertEqual(result.steps, ())
        self.assertFalse(result.sufficient)
        self.assertTrue(any(t.event == 'step_rejected' for t in result.trace))
        self.assertEqual(len(result.evaluations), 1)


    def test_original_context_clipping_contract_stays_intact(self):
        builder = CompactContextBuilder(ContextLimits(
            max_history_messages=2,
            max_history_chars_per_message=10,
            max_chars_per_result=20,
            max_total_evidence_chars=25,
        ))
        history = json.loads(builder.history(AgentRequest(
            'Q', (ChatMessage('user', 'a'),
                  ChatMessage('assistant', 'x' * 40),
                  ChatMessage('user', 'b'))
        )))
        self.assertEqual(history['omitted_messages'], 1)
        self.assertTrue(history['messages'][0]['truncated'])
        outcomes = [
            StepOutcome('step_0001', 'tool', 'one', 'completed', 1, 10, output='A' * 500),
            StepOutcome('step_0002', 'tool', 'two', 'failed', 1, 10, error_type='ValueError'),
        ]
        evidence = json.loads(builder.evidence(outcomes))
        self.assertEqual(len(evidence['results']), 2)
        self.assertTrue(evidence['results'][0]['truncated'])
        self.assertNotIn('A' * 100, builder.evidence(outcomes))

    def test_retries_failures_and_trace_do_not_expose_raw_arguments(self):
        import json as json_module
        from tricall_harness import HarnessConfig, RetryPolicy
        calls = []
        def flaky(id):
            calls.append(id)
            if len(calls) == 1:
                raise TimeoutError('sensitive failure details')
            return {'ok': True}
        registry = CapabilityRegistry()
        registry.register_tool('flaky', flaky, description='Flaky')
        model = RecordingModel([
            '{"steps":[{"kind":"tool","name":"flaky","arguments":{"id":"private-id"}}]}',
            '{"sufficient":true,"reason":"done","additional_steps":[]}',
            'done',
        ])
        result = TriCallHarness(
            planner=PromptPlanner(model), evaluator=PromptEvaluator(model),
            answerer=PromptAnswerer(model), registry=registry,
            config=HarnessConfig(retry=RetryPolicy(max_retries=1)),
        ).run('Check flaky')
        self.assertTrue(result.sufficient)
        self.assertEqual(result.steps[0].attempts, 2)
        self.assertEqual(len(calls), 2)
        trace_data = json_module.dumps([t.details for t in result.trace])
        self.assertNotIn('private-id', trace_data)
        self.assertNotIn('sensitive failure details', trace_data)

    def test_default_prompt_required_phrases_remain(self):
        self.assertIn('Select only capabilities', load_prompt('planner'))
        self.assertIn('sufficient to answer', load_prompt('evaluator'))
        self.assertIn('using ONLY', load_prompt('answer'))


if __name__ == '__main__':
    unittest.main()
