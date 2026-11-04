"""Free-form, multi-turn Excel CLI tests; no external LLM/API calls."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tricall_harness.adapters import ModelCompletion

from examples.excel_agent.app import run_agent
from examples.excel_agent.fixtures import initialize_demo
from examples.excel_agent.permissions import FilePermissions
from examples.excel_agent.run import main, parser, run_interactive
from examples.excel_agent.workbooks import WorkbookSession, digest


class QueueModel:
    """Script only LLM text; real TriCall admission/runtime/domain code executes."""

    def __init__(self, replies):
        self._replies = iter(replies)
        self.calls = []

    def complete(self, messages, *, json_object=False):
        self.calls.append((messages, json_object))
        reply = next(self._replies)
        return ModelCompletion(json.dumps(reply) if isinstance(reply, dict) else reply)


def proposed(kind, name, **args):
    return {"kind": kind, "name": name, "arguments": args}


def assessment(sufficient, reason):
    return {"sufficient": sufficient, "reason": reason, "additional_steps": []}


class FreeformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.paths = initialize_demo(self.root)
        self.source_hash = digest(self.paths[0])

    def tearDown(self):
        self.temp.cleanup()

    def session(self, write=False, both=False):
        return WorkbookSession(FilePermissions(
            self.root, self.paths if both else [self.paths[0]], allow_write=write))

    def test_run_agent_accepts_conversation_history_without_core_changes(self):
        session = self.session()
        model = QueueModel([
            {"steps": [proposed("tool", "inspect_workbook", workbook="sales_north")]},
            assessment(True, "Inspection available."),
            "Sales and Notes worksheets are available.",
        ])
        from tricall_harness import ChatMessage
        history = (
            ChatMessage("user", "I am working on sales_north."),
            ChatMessage("assistant", "The workbook is selected."),
        )
        result = run_agent("What sheets does it contain?", model, session, history=history)
        self.assertTrue(result.sufficient)
        self.assertEqual(len(model.calls), 3)
        planner_message = model.calls[0][0][1]["content"]
        self.assertIn("I am working on sales_north.", planner_message)
        self.assertIn("The workbook is selected.", planner_message)

    def test_interactive_edit_then_read_latest_revision_and_reuse_history(self):
        session = self.session(write=True)
        model = QueueModel([
            {"steps": [proposed("skill", "edit_workbooks", workbooks=["sales_north"],
                                operations=[{"op": "replace_text", "sheet": "Sales",
                                             "range": "B2:B7", "find": "Canvas Bag",
                                             "replacement": "Canvas Tote"}])]},
            assessment(True, "Saved a new revision."),
            "Canvas Bag was replaced with Canvas Tote in Sales!B2.",
            {"steps": [proposed("tool", "read_range", workbook="sales_north",
                                sheet="Sales", cell_range="B2")]},
            assessment(True, "Latest revision confirms the new cell value."),
            "Sales!B2 is Canvas Tote.",
        ])
        buffer = io.StringIO()
        with patch("builtins.input", side_effect=[
            "Replace Canvas Bag with Canvas Tote in Sales!B2:B7.",
            ":status",
            "Now read Sales!B2 in the same workbook.",
            ":quit",
        ]), contextlib.redirect_stdout(buffer):
            code = run_interactive(session, model)
        self.assertEqual(code, 0)
        self.assertEqual(len(model.calls), 6)
        self.assertEqual(session.revision("sales_north"), 1)
        self.assertEqual(len(session.saved_receipts), 1)
        self.assertEqual(digest(self.paths[0]), self.source_hash)
        latest = session.load("sales_north")
        self.assertEqual(latest["Sales"]["B2"].value, "Canvas Tote")
        latest.close()
        planner_followup = model.calls[3][0][1]["content"]
        self.assertIn("Replace Canvas Bag with Canvas Tote", planner_followup)
        self.assertIn("Canvas Bag was replaced with Canvas Tote", planner_followup)
        self.assertIn('"revision": 1', model.calls[3][0][0]["content"])
        self.assertIn("Sales!B2 is Canvas Tote", buffer.getvalue())
        self.assertIn("revision: 1", buffer.getvalue())
        self.assertEqual(buffer.getvalue().count("Saved outputs (actual Domain receipts):"), 2)

    def test_commands_and_empty_input_do_not_invoke_model(self):
        session = self.session()
        model = QueueModel([])
        buffer = io.StringIO()
        with patch("builtins.input", side_effect=["", " ", ":help", ":status", ":quit"]), \
                contextlib.redirect_stdout(buffer):
            code = run_interactive(session, model)
        self.assertEqual(code, 0)
        self.assertFalse(model.calls)
        self.assertIn("Write authorized: False", buffer.getvalue())
        self.assertIn("sales_north", buffer.getvalue())
        self.assertNotIn("sales_south |", buffer.getvalue())

    def test_interactive_history_is_bounded(self):
        session = self.session(write=False)
        replies = []
        for index in range(6):
            replies.extend([
                {"steps": [proposed("tool", "list_workbooks")]},
                assessment(True, "Read-only listing complete."),
                f"Listing response {index + 1}.",
            ])
        model = QueueModel(replies)
        questions = [f"List selected files: turn {index + 1}." for index in range(6)]
        with patch("builtins.input", side_effect=[*questions, ":quit"]), \
             contextlib.redirect_stdout(io.StringIO()):
            code = run_interactive(session, model)
        self.assertEqual(code, 0)
        last_planner = model.calls[15][0][1]["content"]
        self.assertNotIn(questions[0], last_planner)
        self.assertIn(questions[1], last_planner)
        self.assertIn(questions[2], last_planner)
        self.assertEqual(len(model.calls), 18)
        self.assertFalse(session.saved_receipts)

    def test_interactive_read_only_does_not_enable_write(self):
        session = self.session(write=False)
        model = QueueModel([
            {"steps": [proposed("skill", "edit_workbooks", workbooks=["sales_north"],
                                operations=[{"op": "set_values", "sheet": "Sales",
                                             "range": "A1", "values": [["Changed"]]}])]},
            assessment(False, "Write was not authorized."),
            "No file was modified.",
        ])
        buffer = io.StringIO()
        with patch("builtins.input", side_effect=["Change cell A1.", ":quit"]), \
                contextlib.redirect_stdout(buffer):
            code = run_interactive(session, model)
        self.assertEqual(code, 0)
        self.assertEqual(session.saved_receipts, [])
        self.assertEqual(digest(self.paths[0]), self.source_hash)
        self.assertIn("Sufficient: False", buffer.getvalue())

    def test_phase_failure_after_write_reports_saved_output(self):
        session = self.session(write=True)
        model = QueueModel([
            {"steps": [proposed("skill", "edit_workbooks", workbooks=["sales_north"],
                                operations=[{"op": "set_values", "sheet": "Sales",
                                             "range": "B2", "values": [["New product name"]]}])]},
            "this is not JSON",
        ])
        buffer = io.StringIO()
        with patch("builtins.input", side_effect=["Set B2 to New product name.", ":quit"]), \
                contextlib.redirect_stdout(buffer):
            code = run_interactive(session, model)
        self.assertEqual(code, 0)
        self.assertEqual(len(session.saved_receipts), 1)
        self.assertIn("Files were already saved before this failure", buffer.getvalue())
        self.assertIn("Model phase failed: evaluator", buffer.getvalue())
        self.assertEqual(digest(self.paths[0]), self.source_hash)

    def test_custom_question_automatically_uses_live_mode(self):
        model = QueueModel([
            {"steps": [proposed("tool", "inspect_workbook", workbook="sales_north")]},
            assessment(True, "Inspection is sufficient."),
            "The Sales and Notes sheets are present.",
        ])
        with patch.dict(os.environ, {
            "TRICALL_API_KEY": "fixture-test-key",
            "TRICALL_BASE_URL": "https://fixture.invalid",
            "TRICALL_MODEL": "fixture-model"}, clear=True), \
             patch("examples.excel_agent.run.OpenAICompatibleChatModel", return_value=model), \
             contextlib.redirect_stdout(io.StringIO()) as buffer:
            code = main(["--workspace", str(self.root), "--files", "input/sales_north.xlsx",
                         "--question", "Inspect sales_north and list its sheets. Do not edit it."])
        self.assertEqual(code, 0)
        self.assertEqual(len(model.calls), 3)
        self.assertIn("Mode: live", buffer.getvalue())
        self.assertEqual(digest(self.paths[0]), self.source_hash)

    def test_interactive_cli_uses_selected_files_and_valid_credentials(self):
        model = QueueModel([
            {"steps": [proposed("tool", "list_workbooks")]},
            assessment(True, "Selected workbooks are listed."),
            "Only sales_north is authorized.",
        ])
        with patch.dict(os.environ, {
            "TRICALL_API_KEY": "fixture-key", "TRICALL_BASE_URL": "https://fixture.invalid",
            "TRICALL_MODEL": "fixture"}, clear=True), \
             patch("examples.excel_agent.run.OpenAICompatibleChatModel", return_value=model), \
             patch("builtins.input", side_effect=["Which files can I access?", ":quit"]), \
             contextlib.redirect_stdout(io.StringIO()) as buffer:
            code = main(["--workspace", str(self.root), "--files", "input/sales_north.xlsx",
                         "--interactive", "--details"])
        self.assertEqual(code, 0)
        self.assertIn("Selected workbooks: sales_north", buffer.getvalue())
        self.assertIn("Only sales_north is authorized", buffer.getvalue())
        self.assertNotIn("Selected workbooks: sales_north, sales_south", buffer.getvalue())

    def test_scripted_interactive_is_rejected(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--mode", "scripted", "--interactive"])
        self.assertEqual(code, 2)
        self.assertIn("SCRIPTED_DEMO_ONLY", buffer.getvalue())

    def test_long_question_is_rejected_without_model_call(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--workspace", str(self.root), "--question", "a" * 8100])
        self.assertEqual(code, 2)
        self.assertIn("QUESTION_TOO_LONG", buffer.getvalue())

    def test_option_group_excludes_case_with_interactive(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            parser().parse_args(["--interactive", "--case", "find"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
