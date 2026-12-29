"""Offline Excel Domain regression tests: real files, scripted model responses.

Install examples/excel_agent/requirements.txt first. These tests do not call a
provider and do not measure live LLM planning/evaluation quality.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

try:
    import openpyxl
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("Install examples/excel_agent/requirements.txt to run the optional Excel Domain tests.") from exc

from tricall_harness.adapters import ModelCompletion
from examples.excel_agent.app import build_harness, run_agent
from examples.excel_agent.cases import CASES, step
from examples.excel_agent.errors import DomainError
from examples.excel_agent.fixtures import initialize_demo
from examples.excel_agent.operations import apply_operations
from examples.excel_agent.permissions import FilePermissions
from examples.excel_agent.registry import build_registry
from examples.excel_agent.run import main, result_details
from examples.excel_agent.scripted import ScriptedModel
from examples.excel_agent.skills import ExcelSkills
from examples.excel_agent.tools import ExcelTools
from examples.excel_agent.workbooks import WorkbookSession, digest, load_bounded


class SequenceModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append((messages, json_object))
        response = next(self.responses)
        return ModelCompletion(response if isinstance(response, str) else json.dumps(response))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.paths = initialize_demo(self.root)
        self.session = self.new_session()
        self.tools, self.skills = ExcelTools(self.session), ExcelSkills(self.session)

    def new_session(self, allow_write=True):
        return WorkbookSession(FilePermissions(self.root, self.paths, allow_write=allow_write))

    def tearDown(self):
        self.temp.cleanup()

    def edit(self, operations, workbooks=None):
        return self.skills.edit_workbooks(workbooks or ["sales_north"], operations)

    def load_current(self, name="sales_north"):
        return self.session.load(name)


class ExcelPermissionTests(Fixture):
    def test_read_only_host_blocks_direct_domain_write(self):
        session = self.new_session(False)
        result = ExcelSkills(session).build_sales_report(["sales_north"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "WRITE_NOT_AUTHORIZED")
        self.assertFalse((self.root/"output").exists())

    def test_file_outside_workspace_rejected(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other)/"outside.xlsx"
            shutil.copyfile(self.paths[0], outside)
            with self.assertRaises(DomainError) as context:
                FilePermissions(self.root, [outside])
            self.assertEqual(context.exception.code, "PATH_NOT_AUTHORIZED")

    def test_model_cannot_supply_an_arbitrary_path(self):
        result = self.tools.inspect_workbook("../../secret.xlsx")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "UNKNOWN_WORKBOOK")

    def test_duplicate_batch_targets_rejected(self):
        result = self.skills.build_sales_report(["sales_north", "sales_north"])
        self.assertEqual(result["error"]["code"], "DUPLICATE_TARGET")
        self.assertEqual(self.session.saved_receipts, [])

    def test_legacy_xls_extension_rejected(self):
        path = self.root/"old.xls"
        path.write_bytes(b"not an xlsx")
        with self.assertRaises(DomainError) as context:
            FilePermissions(self.root, [path])
        self.assertEqual(context.exception.code, "UNSUPPORTED_FILE")

    def test_external_modification_detected(self):
        self.paths[0].write_bytes(self.paths[0].read_bytes() + b"changed")
        result = self.tools.inspect_workbook("sales_north")
        self.assertEqual(result["error"]["code"], "WORKBOOK_CHANGED")

    def test_unsupported_embedded_part_rejected(self):
        path = self.root/"embedded.xlsx"
        shutil.copyfile(self.paths[0], path)
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("xl/embeddings/oleObject1.bin", b"untrusted object")
        with self.assertRaises(DomainError) as context:
            load_bounded(path)
        self.assertEqual(context.exception.code, "UNSUPPORTED_WORKBOOK_FEATURE")

    def test_fixture_initialization_never_overwrites_user_edits(self):
        initialize_demo(self.root)
        self.paths[0].write_bytes(b"user data")
        with self.assertRaises(DomainError):
            initialize_demo(self.root)
        self.assertEqual(self.paths[0].read_bytes(), b"user data")


class ExcelReadTests(Fixture):
    def test_manifest_contains_only_selected_workbooks(self):
        result = self.tools.list_workbooks()
        self.assertEqual([x["workbook"] for x in result["workbooks"]], ["sales_north", "sales_south"])

    def test_inspect_names_dimensions_and_headers(self):
        result = self.tools.inspect_workbook("sales_north")
        self.assertTrue(result["ok"])
        self.assertEqual([x["name"] for x in result["sheets"]], ["Sales", "Notes"])
        self.assertEqual(result["sheets"][0]["first_row"], ["SKU", "Product", "Units", "Unit Price", "Unit Cost"])
        self.assertFalse((self.root/"output").exists())

    def test_read_cells_without_mutation(self):
        result = self.tools.read_range("sales_north", "Sales", "A2:C2")
        self.assertEqual([x["value"] for x in result["cells"]], ["CB001", "Canvas Bag", 10])
        self.assertFalse(result["truncated"])
        self.assertFalse((self.root/"output").exists())

    def test_find_returns_matching_coordinates(self):
        result = self.tools.find_cells("sales_north", "Sales", "mug")
        self.assertEqual(result["match_count"], 1)
        self.assertEqual(result["matches"][0]["cell"], "B3")

    def test_numeric_summary_is_deterministic(self):
        result = self.tools.summarize_range("sales_north", "Sales", "C2:C7")
        self.assertEqual(result["numeric_count"], 6)
        self.assertEqual(result["sum"], 47.0)
        self.assertAlmostEqual(result["average"], 47/6)

    def test_read_truncation_is_explicit(self):
        result = self.tools.read_range("sales_north", "Sales", "A1:E7", max_cells=5)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["returned_cells"], 5)
        self.assertEqual(result["requested_cells"], 35)

    def test_oversized_ranges_fail_closed(self):
        result = self.tools.read_range("sales_north", "Sales", "A1:XFD1048576")
        self.assertEqual(result["error"]["code"], "RANGE_TOO_LARGE")

    def test_unknown_sheet_is_visible_error_receipt(self):
        result = self.tools.read_range("sales_north", "Unknown", "A1")
        self.assertEqual(result["error"]["code"], "UNKNOWN_SHEET")


class ExcelWriteTests(Fixture):
    def test_format_and_freeze_saved_with_original_unchanged(self):
        result = self.edit(CASES["format"].steps[0]["arguments"]["operations"])
        self.assertTrue(result["ok"])
        receipt = result["results"][0]
        self.assertTrue(receipt["saved"] and receipt["reopened_after_save"] and receipt["original_unchanged"])
        wb = self.load_current()
        self.assertTrue(wb["Sales"]["A1"].font.bold)
        self.assertEqual(wb["Sales"]["A1"].fill.fgColor.rgb, "FF17324D")
        self.assertEqual(wb["Sales"].freeze_panes, "A2")
        self.assertEqual(wb["Sales"].column_dimensions["A"].width, 18)
        wb.close()
        self.assertEqual(digest(self.paths[0]), self.session.original_hashes["sales_north"])

    def test_replace_text_across_multiple_files(self):
        result = self.edit(CASES["replace"].steps[0]["arguments"]["operations"], ["sales_north", "sales_south"])
        self.assertEqual(result["saved_files"], 2)
        for name in ("sales_north", "sales_south"):
            wb = self.load_current(name)
            self.assertEqual(wb["Sales"]["B2"].value, "Canvas Tote")
            wb.close()

    def test_set_values_does_not_execute_formula_like_text(self):
        result = self.edit([{"op":"set_values","sheet":"Sales","range":"B2","values":[['=HYPERLINK("https://example.invalid","click")']]}])
        self.assertTrue(result["ok"])
        wb = self.load_current()
        self.assertEqual(wb["Sales"]["B2"].data_type, "s")
        wb.close()

    def test_formula_fill_translates_relative_references(self):
        result = self.edit(CASES["formulas"].steps[0]["arguments"]["operations"])
        self.assertTrue(result["ok"])
        receipt = result["results"][0]
        self.assertTrue(receipt["recalculation_required"])
        self.assertFalse(receipt["formula_values_recalculated"])
        wb = self.load_current()
        self.assertEqual(wb["Sales"]["F2"].value, "=C2*D2")
        self.assertEqual(wb["Sales"]["F7"].value, "=C7*D7")
        wb.close()

    def test_external_or_network_formula_rejected(self):
        for formula in ('=WEBSERVICE("https://example.invalid")', "='[secret.xlsx]Sheet1'!A1", "=HYPERLINK(A1)"):
            with self.subTest(formula=formula):
                result = self.edit([{"op":"write_formula","sheet":"Sales","range":"F2","formula":formula}])
                self.assertFalse(result["ok"])
                self.assertFalse(result["results"][0]["saved"])
        self.assertEqual(self.session.saved_receipts, [])

    def test_summary_does_not_invent_formula_values(self):
        self.edit(CASES["formulas"].steps[0]["arguments"]["operations"])
        result = self.tools.summarize_range("sales_north", "Sales", "F2:F7")
        self.assertEqual(result["error"]["code"], "FORMULA_EVALUATION_UNSUPPORTED")

    def test_operations_rollback_in_memory_before_save(self):
        result = self.edit([
            {"op":"set_values","sheet":"Sales","range":"B2","values":[["SHOULD NOT SAVE"]]},
            {"op":"set_values","sheet":"Sales","range":"A1:B2","values":[["wrong shape"]]},
        ])
        self.assertFalse(result["ok"])
        self.assertEqual(self.session.saved_receipts, [])
        wb = self.load_current()
        self.assertEqual(wb["Sales"]["B2"].value, "Canvas Bag")
        wb.close()

    def test_plain_value_rows_sort_without_header_loss(self):
        result = self.edit([{"op":"sort_rows","sheet":"Sales","range":"A1:E7","key_column":"C","descending":True}])
        self.assertTrue(result["ok"])
        wb = self.load_current()
        self.assertEqual(wb["Sales"]["A1"].value, "SKU")
        self.assertEqual(wb["Sales"]["B2"].value, "Paper Notebook")
        self.assertEqual([wb["Sales"].cell(i, 3).value for i in range(2,8)], [20,10,8,4,3,2])
        wb.close()

    def test_generic_sort_refuses_formula_dependency_risk(self):
        self.edit(CASES["formulas"].steps[0]["arguments"]["operations"])
        result = self.edit([{"op":"sort_rows","sheet":"Sales","range":"A1:F7","key_column":"C"}])
        self.assertEqual(result["results"][0]["error"]["code"], "SORT_FORMULAS_UNSUPPORTED")

    def test_later_edits_use_latest_revision(self):
        first = self.edit(CASES["replace"].steps[0]["arguments"]["operations"])
        second = self.edit([{"op":"format_range","sheet":"Sales","range":"B2","style":{"bold":True}}])
        self.assertNotEqual(first["results"][0]["output_file"], second["results"][0]["output_file"])
        self.assertEqual(second["results"][0]["revision"], 2)
        wb = self.load_current()
        self.assertEqual(wb["Sales"]["B2"].value, "Canvas Tote")
        self.assertTrue(wb["Sales"]["B2"].font.bold)
        wb.close()

    def test_report_formulas_sort_summary_and_style(self):
        result = self.skills.build_sales_report(["sales_north"])
        self.assertTrue(result["ok"])
        changes = result["results"][0]["changes"]
        self.assertEqual(changes["summary"], {"units":47.0,"revenue":673.0,"cost":478.0,"profit":195.0})
        self.assertEqual(changes["negative_profit_count"], 2)
        wb = self.load_current()
        report = wb["Sales Report"]
        self.assertEqual([report.cell(r, 1).value for r in range(5,11)], ["CB001","NB001","CM001","HF001","GC001","DL001"])
        self.assertEqual(report["F5"].value, "=ROUND(C5*D5,2)")
        self.assertEqual(report["H10"].value, "=F10-G10")
        self.assertEqual(report["H12"].value, "=SUM(H5:H10)")
        self.assertEqual(report.freeze_panes, "C5")
        self.assertEqual(report.auto_filter.ref, "A4:I10")
        self.assertEqual(len(report.conditional_formatting), 1)
        self.assertEqual(wb["Sales"]["B2"].value, "Canvas Bag")
        wb.close()

    def test_existing_report_sheet_is_not_overwritten(self):
        self.skills.build_sales_report(["sales_north"])
        result = self.skills.build_sales_report(["sales_north"])
        self.assertEqual(result["results"][0]["error"]["code"], "REPORT_SHEET_EXISTS")
        self.assertEqual(self.session.revision("sales_north"), 1)

    def test_batch_report_processes_two_distinct_inputs(self):
        result = self.skills.build_sales_report(["sales_north", "sales_south"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["saved_files"], 2)
        self.assertEqual([x["changes"]["summary"]["profit"] for x in result["results"]], [195.0,170.0])

    def test_batch_partial_failure_is_explicit(self):
        wb = load_bounded(self.paths[1])
        wb["Sales"]["A1"] = "Unsupported heading"
        wb.save(self.paths[1]); wb.close()
        session = self.new_session()
        result = ExcelSkills(session).build_sales_report(["sales_north", "sales_south"])
        self.assertFalse(result["ok"])
        self.assertTrue(result["partial_success"])
        self.assertEqual(result["saved_files"], 1)
        self.assertEqual(result["results"][1]["error"]["code"], "REPORT_SCHEMA_MISMATCH")
        self.assertTrue((self.root/result["results"][0]["output_file"]).exists())

    def test_missing_numeric_report_data_is_not_guessed(self):
        self.edit([{"op":"set_values","sheet":"Sales","range":"D2","values":[[None]]}])
        result = self.skills.build_sales_report(["sales_north"])
        self.assertFalse(result["ok"])
        self.assertEqual(result["results"][0]["error"]["code"], "NON_NUMERIC_INPUT")

    def test_unexpected_batch_error_preserves_prior_save_receipts(self):
        calls = []
        def action(wb):
            calls.append(True)
            if len(calls) == 2:
                raise RuntimeError("Private error text must not reach the model")
            wb["Sales"]["B2"] = "Canvas Tote"
            return {"changed": "B2"}
        result = self.session.mutate(["sales_north", "sales_south"], action)
        self.assertTrue(result["partial_success"])
        self.assertEqual(result["saved_files"], 1)
        self.assertEqual(result["results"][1]["error"]["code"], "OPERATION_FAILED")
        self.assertNotIn("Private error text", json.dumps(result))
        self.assertTrue((self.root/result["results"][0]["output_file"]).exists())

    def test_invalid_style_does_not_publish_a_file(self):
        result = self.edit([{"op":"format_range","sheet":"Sales","range":"A1:E1","style":{"fill_color":"navy"}}])
        self.assertEqual(result["results"][0]["error"]["code"], "INVALID_COLOR")
        self.assertEqual(self.session.saved_receipts, [])

    def test_saved_sha_and_file_size_match_actual_output(self):
        result = self.skills.build_sales_report(["sales_north"])
        receipt = result["results"][0]
        path = self.root/receipt["output_file"]
        self.assertEqual(digest(path), receipt["sha256"])
        self.assertEqual(path.stat().st_size, receipt["bytes"])


class ExcelHarnessTests(Fixture):
    def test_catalog_has_five_read_tools_and_two_write_skills(self):
        registry = build_registry(self.session)
        read = registry.catalog(("excel.read","excel.write"))
        all_caps = registry.catalog(("excel.read","excel.write"), allow_side_effects=True)
        self.assertEqual(len(read), 5)
        self.assertEqual(len(all_caps), 7)
        self.assertTrue(all(len(c.description) <= 400 for c in all_caps))

    def test_read_uses_all_three_public_prompt_phases(self):
        session = self.new_session(False)
        model = ScriptedModel(CASES["inspect"], write_authorized=False)
        result = run_agent(CASES["inspect"].question, model, session)
        self.assertTrue(result.sufficient)
        self.assertEqual(len(model.calls), 3)
        self.assertEqual([x.details["phase"] for x in result.trace if x.event=="phase_completed"], ["planner","evaluator","answer"])
        self.assertIn("Excel Domain / Planner", model.calls[0][0][0]["content"])
        self.assertIn("Excel Domain / Evaluator", model.calls[1][0][0]["content"])
        self.assertIn("Excel Domain / Answer", model.calls[2][0][0]["content"])

    def test_authorized_write_executes_through_existing_core(self):
        model = ScriptedModel(CASES["sales_report"], write_authorized=True)
        result = run_agent(CASES["sales_report"].question, model, self.session)
        self.assertTrue(result.sufficient)
        self.assertEqual(result.steps[0].status, "completed")
        self.assertTrue(result.steps[0].output["ok"])
        self.assertEqual(len(self.session.saved_receipts), 1)
        self.assertIn("output_file", model.calls[1][0][1]["content"])

    def test_ungranted_write_is_rejected_even_when_model_proposes_it(self):
        model = SequenceModel([
            {"steps": list(CASES["sales_report"].steps)},
            {"sufficient":False,"reason":"No authorized write evidence.","additional_steps":[]},
            "Writing is not authorized.",
        ])
        session = self.new_session(False)
        result = run_agent(CASES["sales_report"].question, model, session)
        self.assertFalse(result.sufficient)
        self.assertEqual(result.steps, ())
        self.assertEqual(session.saved_receipts, [])
        self.assertTrue(any(x.event=="step_rejected" for x in result.trace))

    def test_evaluator_can_request_saved_result_readback(self):
        model = SequenceModel([
            {"steps": list(CASES["replace"].steps)},
            {"sufficient":False,"reason":"Read back B2 to cover the requested verification.","additional_steps":[step("tool","read_range",workbook="sales_north",sheet="Sales",cell_range="B2")]},
            {"sufficient":True,"reason":"Saved value and readback agree.","additional_steps":[]},
            "Canvas Tote was saved and read back from the new workbook.",
        ])
        result = run_agent("Replace Canvas Bag with Canvas Tote, save, then read back B2.", model, self.session)
        self.assertTrue(result.sufficient)
        self.assertEqual(len(result.evaluations), 2)
        self.assertEqual(result.steps[-1].output["cells"][0]["value"], "Canvas Tote")
        self.assertEqual(len(model.calls), 4)
        self.assertTrue(any(x.event=="replan_accepted" for x in result.trace))

    def test_unknown_capability_never_executes(self):
        model = SequenceModel([
            {"steps":[step("tool","run_shell",command="anything")]},
            {"sufficient":False,"reason":"Unsupported capability.","additional_steps":[]},
            "Unsupported task.",
        ])
        result = run_agent("Run a shell command.", model, self.session)
        self.assertFalse(result.sufficient)
        self.assertEqual(result.steps, ())

    def test_published_scripted_cases_use_real_file_operations(self):
        for name, case in CASES.items():
            with self.subTest(case=name):
                session = self.new_session(case.writes)
                model = ScriptedModel(case, write_authorized=case.writes)
                result = run_agent(case.question, model, session)
                self.assertEqual(result.sufficient, case.sufficient)
                for outcome in result.steps:
                    self.assertEqual(outcome.status, "completed")
                    self.assertTrue(outcome.output["ok"])
                if case.writes:
                    self.assertGreater(len(session.saved_receipts), 0)
                else:
                    self.assertEqual(session.saved_receipts, [])
                self.assertEqual(result.usage.total_tokens, 0)
                details = result_details(result)
                self.assertIsNone(details["model_tokens_reported"])
                json.dumps(details)

    def test_cli_lists_english_cases_without_model_or_workspace(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--list-cases"])
        self.assertEqual(code, 0)
        self.assertIn("batch_report [WRITE]", buffer.getvalue())
        self.assertTrue(all(ord(c)<128 for case in CASES.values() for c in case.question))

    def test_live_mode_requires_credentials_without_api_call(self):
        buffer = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(buffer):
            code = main(["--workspace", str(self.root), "--mode", "live", "--case", "inspect"])
        self.assertEqual(code, 2)
        self.assertIn("MISSING_MODEL_CONFIGURATION", buffer.getvalue())
        self.assertFalse((self.root/"output").exists())

    def test_scripted_cli_detects_runtime_failure_not_just_fixed_answer(self):
        buffer = io.StringIO()
        with patch("examples.excel_agent.skills.make_sales_report", side_effect=RuntimeError("test failure")), contextlib.redirect_stdout(buffer):
            code = main(["--workspace",str(self.root),"--mode","scripted","--case","sales_report","--allow-write"])
        self.assertEqual(code, 1)
        self.assertIn("SCRIPTED FIXTURE CHECK FAILED", buffer.getvalue())

    def test_package_can_be_copied_outside_examples(self):
        import examples.excel_agent as package
        import tricall_harness
        with tempfile.TemporaryDirectory() as separate:
            shutil.copytree(Path(package.__file__).parent, Path(separate)/"excel_agent", ignore=shutil.ignore_patterns("__pycache__"))
            env = os.environ.copy()
            env["PYTHONPATH"] = str(Path(tricall_harness.__file__).resolve().parent.parent)
            completed = subprocess.run([sys.executable,"-m","excel_agent.run","--list-cases"], cwd=separate,
                                       env=env, text=True, capture_output=True, timeout=20)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("sales_report [WRITE]", completed.stdout)


if __name__ == "__main__":
    unittest.main()
