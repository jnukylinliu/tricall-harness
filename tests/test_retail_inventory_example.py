"""Offline tests of the public TriCall Core with a synthetic Retail Domain.

Run from repository root:
    python -m unittest discover -s tests -v
These DO NOT evaluate a real model's natural-language understanding.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from examples.retail_inventory.cases import CASES
from examples.retail_inventory.domain import (
    SCENARIO_NOW, SOURCE, assess_stockout_risk, build_registry,
    get_inbound_plan, get_sales_history, get_stock_snapshot,
)
from examples.retail_inventory.run import ScriptedChatModel, build_harness, summary
from examples.retail_inventory.evaluate import PARAPHRASES, TARGETS, QwenGGUFModel, main, run_case, summarize
from tricall_harness.adapters import ModelCompletion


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
        self.assertTrue(all(x["token_usage_reported"] for x in report["phase_events"]))
        self.assertEqual(report["model_tokens_reported"], 54)
        json.dumps(report)


class EvaluationTests(unittest.TestCase):
    def evaluate(self, name, replies=None, **options):
        case = CASES[name]
        model = ScriptedChatModel(case.replies if replies is None else replies)
        row = run_case(case, model, **options)
        self.assertFalse(model.pending)
        return row

    def test_paired_scripted_results_count_each_call_once(self):
        self.assertEqual(set(CASES), set(TARGETS))
        rows = [self.evaluate(name) for name in CASES]
        totals = summarize(rows)
        self.assertEqual(totals["trials"], 9)
        self.assertEqual(totals["one_call"]["coverage"], 8)
        self.assertEqual(totals["tricall"]["coverage"], 9)
        self.assertEqual(totals["recovered"], 1)
        self.assertEqual(totals["insufficient_detected"], 3)
        self.assertEqual(totals["false_sufficient"], 0)
        self.assertEqual(totals["verified_decisions"], 9)
        self.assertEqual(totals["one_call"]["calls"], 9)
        self.assertEqual(totals["tricall"]["calls"], 28)
        self.assertEqual(totals["tricall"]["mean_tokens"], 56)
        self.assertNotIn("answer", rows[0])
        self.assertNotIn("steps", rows[0])

    def test_direct_risk_and_usable_alternative_are_valid(self):
        for name in ("replan", "stock"):
            row = self.evaluate(name, CASES["stockout"].replies)
            self.assertTrue(row["one_call"]["coverage"])
            self.assertTrue(row["tricall"]["exact_selection"])
            self.assertEqual(row["replans"], 0)

    def test_wrong_sku_and_missing_daily_evidence_prevent_coverage(self):
        wrong = self.evaluate("stock", CASES["raw_only"].replies)
        self.assertTrue(wrong["tricall"]["exact_selection"])
        self.assertEqual(wrong["tricall"]["correct_arguments"], 0)
        self.assertFalse(wrong["tricall"]["coverage"])
        self.assertTrue(wrong["false_sufficient"])
        self.assertEqual(summarize([wrong])["verified_decisions"], 0)
        compound = self.evaluate("compound", CASES["stockout"].replies)
        self.assertFalse(compound["tricall"]["coverage"])
        self.assertTrue(compound["false_sufficient"])
        self.assertFalse(self.evaluate("raw_only", CASES["low_risk"].replies)["tricall"]["coverage"])

    def test_ground_truth_is_independent_of_evaluator(self):
        stale = CASES["stale"].replies
        row = self.evaluate("stale", (stale[0], CASES["stock"].replies[1], stale[-1]))
        self.assertTrue(row["tricall"]["coverage"])
        self.assertTrue(row["false_sufficient"])
        self.assertEqual(summarize([row])["insufficient_detected"], 0)
        row = self.evaluate("missing", CASES["unsupported"].replies)
        self.assertFalse(row["tricall"]["coverage"])

    def test_errors_stay_in_denominator_and_never_count_as_abstentions(self):
        failed = self.evaluate("unsupported", ("not json",))
        self.assertEqual(failed["failed_phase"], "planner")
        self.assertFalse(failed["one_call"]["coverage"])
        self.assertIsNone(failed["verdict"])
        followup = self.evaluate("replan", (*CASES["replan"].replies[:2], "bad"))
        self.assertEqual(followup["failed_phase"], "evaluator")
        self.assertIsNone(followup["verdict"])
        self.assertTrue(followup["tricall"]["coverage"])
        totals = summarize([failed, followup])
        self.assertEqual(totals["trials"], 2)
        self.assertEqual(totals["phase_errors"], 2)
        self.assertEqual(totals["insufficient_detected"], 0)
        self.assertEqual(totals["answers_present"], 0)

    def test_repaired_planner_cannot_rewrite_first_attempt(self):
        row = self.evaluate("stock", ("bad", *CASES["stock"].replies), recover=True)
        self.assertFalse(row["one_call"]["coverage"])
        self.assertTrue(row["tricall"]["coverage"])
        self.assertEqual(row["corrections"], 1)
        self.assertEqual(row["one_call"]["tokens"], 18)
        self.assertEqual(row["tricall"]["tokens"], 72)

    def test_two_call_answer_uses_only_initial_execution(self):
        case = CASES["replan"]
        model = ScriptedChatModel((*case.replies, "stock only"))
        row = run_case(case, model, compare=True, details=True)
        arm = row["two_call"]
        self.assertEqual(len(model.calls), 5)
        self.assertEqual((row["tricall"]["calls"], row["tricall"]["tokens"]), (4, 72))
        self.assertEqual((arm["calls"], arm["tokens"], arm["answer"]), (2, 36, "stock only"))
        self.assertFalse(arm["coverage"])
        self.assertTrue(row["tricall"]["coverage"])
        first_answer = model.calls[-1]["messages"][1]["content"]
        self.assertIn("get_stock_snapshot", first_answer)
        self.assertIn("not_evaluated", first_answer)
        self.assertNotIn("assess_stockout_risk", first_answer)
        self.assertNotIn("Risk skill now", first_answer)
        self.assertNotIn("STOCKOUT_BEFORE_INBOUND", first_answer)

    def test_two_call_failure_boundaries_and_hidden_answers(self):
        planner = self.evaluate("stock", ("bad",), compare=True)
        evaluator = self.evaluate("stock", (CASES["stock"].replies[0], "bad", "16"), compare=True)
        self.assertEqual(planner["two_call"]["failed_phase"], "planner")
        self.assertEqual(planner["two_call"]["calls"], 1)
        self.assertEqual(evaluator["failed_phase"], "evaluator")
        self.assertTrue(evaluator["two_call"]["answer_present"])
        self.assertNotIn("answer", evaluator["two_call"])
        totals = summarize([planner, evaluator])["two_call"]
        self.assertEqual((totals["calls"], totals["answers_present"], totals["phase_errors"]), (3, 1, 1))
        self.assertEqual(totals["mean_tokens"], 27)

    def test_zero_replans_keeps_the_first_review_and_initial_evidence(self):
        plan, review = CASES["replan"].replies[:2]
        row = self.evaluate("replan", (plan, review, "unknown", "stock only"), max_replans=0, compare=True)
        self.assertEqual(row["stop_reason"], "max_replans")
        self.assertIs(row["verdict"], False)
        self.assertEqual(row["tricall"]["calls"], 3)
        self.assertEqual(row["two_call"]["calls"], 2)
        self.assertFalse(row["tricall"]["coverage"])

    def test_two_call_includes_planner_repair_and_handles_invalid_answer(self):
        row = self.evaluate("stock", ("bad", *CASES["stock"].replies, None), recover=True, compare=True)
        self.assertFalse(row["one_call"]["coverage"])
        self.assertTrue(row["two_call"]["coverage"])
        self.assertEqual(row["two_call"]["tokens"], 54)
        self.assertEqual(row["two_call"]["failed_phase"], "answer")
        self.assertTrue(row["answer_present"])
        failed = self.evaluate("stock", compare=True)  # No scripted reply left for the control.
        self.assertEqual(failed["two_call"]["failed_phase"], "answer")
        self.assertIsNone(failed["two_call"]["tokens"])

    def test_cli_alternate_wording_and_gguf_lifecycle(self):
        self.assertEqual(set(PARAPHRASES), set(CASES))
        for name, case in CASES.items():
            self.assertNotEqual(case.question, PARAPHRASES[name])
        adapter = ScriptedChatModel((*CASES["stock"].replies, "16") * 2)
        with patch("examples.retail_inventory.evaluate.QwenGGUFModel") as loader, \
                redirect_stdout(io.StringIO()) as buf, redirect_stderr(io.StringIO()):
            loader.return_value.settings = {"mode": "gguf"}
            loader.return_value.complete = adapter.complete
            code = main(["--gguf", __file__, "--node-runtime", ".", "--case", "stock",
                         "--compare", "--paraphrases", "--details", "--json"])
        loader.return_value.close.assert_called_once_with()
        self.assertEqual(code, 0)
        report = json.loads(buf.getvalue())
        self.assertEqual([r["wording"] for r in report["rows"]], ["original", "paraphrase"])
        self.assertIn(PARAPHRASES["stock"], adapter.calls[4]["messages"][1]["content"])
        self.assertEqual(report["summary"]["two_call"]["coverage"], 2)

    def test_scripted_answers_cannot_be_used_for_model_comparisons(self):
        for option in ("--compare", "--paraphrases", "--schema"):
            with self.subTest(option=option), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([option])

    def test_gguf_schema_only_constrains_structured_phases(self):
        case = CASES["stock"]
        with patch("examples.retail_inventory.evaluate.subprocess.Popen") as start:
            worker = start.return_value
            worker.stdout.readline.side_effect = ["{}"] + [
                json.dumps({"text": text, "input": 8, "output": 2, "capped": False})
                for text in (*case.replies, "16")
            ]
            model = QwenGGUFModel(Path("weights.gguf"), Path("."), "cpu", 384, schema=True)
            try:
                row = run_case(case, model, compare=True)
            finally:
                model.close()
        sent = [json.loads(c.args[0]) for c in worker.stdin.write.call_args_list]
        self.assertEqual([s["phase"] for s in sent], ["planner", "evaluator", None, None])
        self.assertEqual(row["tricall"]["tokens"], 30)
        self.assertEqual(row["two_call"]["tokens"], 20)
        self.assertEqual(model.settings["capped_calls"], 0)
        worker.stdin.close.assert_called_once_with()
        worker.stdout.close.assert_called_once_with()

    def test_no_token_mean_for_incomplete_reporting(self):
        class Unmetered:
            def complete(self, messages, *, json_object=False):
                return ModelCompletion("not json")

        missing = run_case(CASES["stock"], Unmetered())
        totals = summarize([missing, self.evaluate("stock")])
        for arm in ("one_call", "tricall"):
            self.assertIsNone(totals[arm]["mean_tokens"])
            self.assertEqual(totals[arm]["usage_complete"], 1)

    def test_compact_prompts_do_not_change_the_domain_or_default_agent(self):
        case = CASES["stock"]
        model = ScriptedChatModel(case.replies)
        row = run_case(case, model, compact=True)
        self.assertTrue(row["tricall"]["coverage"])
        self.assertIn("每个步骤", model.calls[0]["messages"][0]["content"])
        default = ScriptedChatModel(case.replies)
        run_case(case, default)
        self.assertIn("FICTIONAL RETAIL", default.calls[0]["messages"][0]["content"])
        self.assertEqual(model.calls[0]["messages"][1], default.calls[0]["messages"][1])

    def test_cli_is_offline_by_default_and_supports_repeats(self):
        with redirect_stdout(io.StringIO()) as buf:
            code = main(["--case", "replan", "--repeat", "2", "--details", "--json"])
        report = json.loads(buf.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["settings"]["mode"], "scripted")
        self.assertEqual(report["summary"]["trials"], 2)
        self.assertEqual([r["trial"] for r in report["rows"]], [1, 2])
        self.assertEqual(report["rows"][0]["answer"], CASES["replan"].replies[-1])


if __name__ == "__main__":
    unittest.main()
