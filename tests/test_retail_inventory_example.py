"""Offline tests of the public TriCall Core with a synthetic Retail Domain.

Run from repository root:
    python -m unittest discover -s tests -v
These DO NOT evaluate a real model's natural-language understanding.
"""
from __future__ import annotations

import json
import unittest

from examples.retail_inventory.cases import CASES
from examples.retail_inventory.domain import (
    SCENARIO_NOW, SOURCE, assess_stockout_risk, build_registry,
    get_inbound_plan, get_sales_history, get_stock_snapshot,
)
from examples.retail_inventory.run import ScriptedChatModel, build_harness, summary


class DomainTests(unittest.TestCase):
    def test_frozen_synthetic_reference(self):
        self.assertEqual(SCENARIO_NOW.isoformat(), "2026-11-03T10:00:00+08:00")
        self.assertEqual(SOURCE, "synthetic_retail_fixture_v1")

    def test_four_trusted_registered_capabilities(self):
        registry = build_registry()
        catalog = {(c.kind, c.name) for c in registry.catalog()}
        self.assertEqual(catalog, {
            ("tool", "get_stock_snapshot"),
            ("tool", "get_sales_history"),
            ("tool", "get_inbound_plan"),
            ("skill", "assess_stockout_risk"),
        })
        self.assertTrue(all(c.read_only for c in registry.catalog()))

    def test_fresh_stock_and_correct_days(self):
        stock = get_stock_snapshot("canvas_bag")
        self.assertEqual(stock["available"], 16)
        self.assertTrue(stock["quality"]["usable"])
        self.assertEqual(get_inbound_plan("canvas_bag")["days_until_arrival"], 6)

    def test_seven_complete_sales_days(self):
        sales = get_sales_history("canvas_bag")
        self.assertEqual(sales["total_sold"], 37)
        self.assertEqual(sales["daily"][0]["date"], "2026-10-27")
        self.assertEqual(sales["daily"][-1]["date"], "2026-11-02")
        self.assertEqual(len(sales["daily"]), 7)
        self.assertTrue(sales["quality"]["usable"])

    def test_skill_computes_positive_risk_with_domain_rule(self):
        risk = assess_stockout_risk("canvas_bag")
        self.assertEqual(risk["risk_code"], "STOCKOUT_BEFORE_INBOUND")
        self.assertTrue(risk["quality"]["usable"])
        self.assertTrue(risk["stockout_before_inbound"])
        self.assertAlmostEqual(risk["projected_demand_before_arrival"], 31.71)
        self.assertAlmostEqual(risk["projected_shortfall_units"], 15.71)
        self.assertEqual(risk["last_7d_total_sold"], 37)

    def test_skill_computes_opposite_risk(self):
        risk = assess_stockout_risk("ceramic_mug")
        self.assertEqual(risk["risk_code"], "NOT_BEFORE_INBOUND")
        self.assertFalse(risk["stockout_before_inbound"])
        self.assertTrue(risk["quality"]["usable"])

    def test_stale_stock_is_flagged_by_domain_tool_and_skill(self):
        stock = get_stock_snapshot("desk_lamp")
        self.assertIn("STOCK_STALE", stock["quality"]["reason_codes"])
        skill = assess_stockout_risk("desk_lamp")
        self.assertEqual(skill["risk_code"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("STOCK_STALE", skill["invalid_inputs"][0]["reason_codes"])

    def test_missing_sales_is_flagged_by_domain_tool_and_skill(self):
        sales = get_sales_history("paper_notebook")
        self.assertEqual(sales["quality"]["reason_codes"], ["SALES_MISSING"])
        skill = assess_stockout_risk("paper_notebook")
        self.assertFalse(skill["quality"]["usable"])
        self.assertEqual(skill["risk_code"], "INSUFFICIENT_EVIDENCE")

    def test_unknown_sku_cannot_generate_professional_result(self):
        self.assertFalse(get_stock_snapshot("unknown")['quality']["usable"])
        self.assertFalse(assess_stockout_risk("unknown")["quality"]["usable"])


class HarnessIntegrationTests(unittest.TestCase):
    def _run(self, case_name: str):
        case = CASES[case_name]
        model = ScriptedChatModel(case.replies)
        result = build_harness(model).run(case.question)
        self.assertFalse(model.pending)
        return case, model, result

    def test_all_published_scripted_cases_match_expected_paths(self):
        for name in CASES:
            with self.subTest(case=name):
                case, model, result = self._run(name)
                self.assertEqual(tuple(s.name for s in result.steps), case.expected_steps)
                self.assertEqual(result.sufficient, case.expected_sufficient)
                self.assertEqual(len(result.evaluations), case.expected_evaluations)
                self.assertEqual(len(model.calls), case.expected_evaluations + 2)
                self.assertEqual(result.usage.total_tokens, len(model.calls) * 18)
                phases = [event.details.get("phase") for event in result.trace
                          if event.event == "phase_completed"]
                self.assertEqual(phases[0], "planner")
                self.assertEqual(phases[-1], "answer")
                self.assertEqual(phases.count("evaluator"), case.expected_evaluations)

    def test_domain_prompts_enter_three_llm_phases(self):
        _, model, _ = self._run("stockout")
        prompts = [call["messages"][0]["content"] for call in model.calls]
        for text in prompts:
            self.assertIn("DOMAIN INSTRUCTIONS", text)
        self.assertIn("FICTIONAL RETAIL INVENTORY DOMAIN", prompts[0])
        self.assertIn("FICTIONAL RETAIL INVENTORY DOMAIN", prompts[1])
        self.assertIn("FICTIONAL RETAIL INVENTORY DOMAIN", prompts[2])
        self.assertIn("Planner phase", prompts[0])
        self.assertIn("Evaluator phase", prompts[1])
        self.assertIn("Answer phase", prompts[2])
        self.assertEqual([call["json_object"] for call in model.calls], [True, True, False])

    def test_replanner_is_python_and_evaluator_is_called_twice(self):
        _, model, result = self._run("replan")
        self.assertEqual([s.step_id for s in result.steps], ["step_0001", "step_0002"])
        self.assertEqual(len(result.evaluations), 2)
        self.assertEqual(len(model.calls), 4)
        self.assertEqual(sum(x.event == "replan_accepted" for x in result.trace), 1)
        self.assertEqual(result.stop_reason, "sufficient")

    def test_evaluator_sees_actual_inputs_and_outputs(self):
        _, model, _ = self._run("stockout")
        evaluator_input = model.calls[1]["messages"][1]["content"]
        self.assertIn("arguments_excerpt", evaluator_input)
        self.assertIn("canvas_bag", evaluator_input)
        self.assertIn("STOCKOUT_BEFORE_INBOUND", evaluator_input)
        self.assertIn("quality", evaluator_input)

    def test_stale_and_missing_data_produce_insufficient_llm_decisions(self):
        for name, code in (("stale", "STOCK_STALE"), ("missing", "SALES_MISSING")):
            with self.subTest(case=name):
                _, model, result = self._run(name)
                self.assertFalse(result.sufficient)
                self.assertEqual(result.stop_reason, "no_additional_steps")
                self.assertFalse(result.steps[0].output["quality"]["usable"])
                self.assertIn(code, json.dumps(result.steps[0].output))
                self.assertEqual(len(model.calls), 3)

    def test_unsupported_request_does_not_invent_or_execute_tools(self):
        _, model, result = self._run("unsupported")
        self.assertEqual(result.steps, ())
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason, "no_additional_steps")
        self.assertEqual(len(model.calls), 3)

    def test_raw_only_does_not_run_skill(self):
        _, _, result = self._run("raw_only")
        self.assertEqual([s.name for s in result.steps], ["get_stock_snapshot"])
        self.assertTrue(result.sufficient)

    def test_core_does_not_replace_evaluators_domain_quality_judgement(self):
        # Deliberately wrong scripted LLM verdict. The design entrusts the
        # Evaluator to apply Domain rules; Core has no Python business veto.
        case = CASES["stale"]
        replies = list(case.replies)
        replies[1] = json.dumps({
            "sufficient": True,
            "reason": "Intentionally incorrect scripted assessment",
            "additional_steps": [],
        })
        model = ScriptedChatModel(tuple(replies))
        result = build_harness(model).run(case.question)
        self.assertTrue(result.sufficient)
        self.assertFalse(result.steps[0].output["quality"]["usable"])
        self.assertEqual(result.stop_reason, "sufficient")

    def test_python_admission_still_rejects_unknown_capability(self):
        replies = (
            json.dumps({"steps": [{"kind": "tool", "name": "send_payment", "arguments": {}}]}),
            json.dumps({"sufficient": False, "reason": "Unsupported", "additional_steps": []}),
            "无法执行该操作。",
        )
        model = ScriptedChatModel(replies)
        result = build_harness(model).run("请帮我转账")
        self.assertEqual(result.steps, ())
        self.assertFalse(result.sufficient)
        self.assertTrue(any(
            x.event == "step_rejected" and x.details.get("reason") == "not_in_allowed_catalog"
            for x in result.trace
        ))

    def test_result_summary_is_serializable_and_labels_quality(self):
        _, _, result = self._run("stale")
        report = summary(result)
        self.assertFalse(report["sufficient"])
        self.assertIn("quality", report["steps"][0])
        self.assertEqual(len(report["phase_events"]), 3)
        json.dumps(report)


if __name__ == "__main__":
    unittest.main()
