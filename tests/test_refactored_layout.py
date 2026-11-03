"""Package structure regressions after modularizing the TriCall Harness."""
from __future__ import annotations

import unittest
from importlib import resources

from tricall_harness import (
    CapabilityRegistry, PromptAnswerer, PromptEvaluator, PromptPlanner,
    TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion
from tricall_harness.prompts import load_prompt


class RefactoredLayoutTests(unittest.TestCase):
    def test_bundled_prompts_are_readable_and_nonempty(self):
        for phase in ("planner", "evaluator", "answer"):
            with self.subTest(phase=phase):
                text = load_prompt(phase)
                self.assertGreater(len(text), 50)
                self.assertEqual(text, resources.files("tricall_harness.prompts")
                                 .joinpath(f"{phase}.md").read_text(encoding="utf-8").strip())

    def test_default_prompts_keep_original_boundary_requirements(self):
        self.assertIn("Select only capabilities", load_prompt("planner"))
        self.assertIn("sufficient to answer", load_prompt("evaluator"))
        self.assertIn("using ONLY", load_prompt("answer"))

    def test_stable_root_and_adapter_imports(self):
        self.assertTrue(callable(CapabilityRegistry))
        self.assertTrue(callable(TriCallHarness))
        self.assertTrue(callable(PromptPlanner))
        self.assertTrue(callable(PromptEvaluator))
        self.assertTrue(callable(PromptAnswerer))
        self.assertIsInstance(ModelCompletion(text="ok"), ModelCompletion)

    def test_unknown_prompt_is_rejected(self):
        with self.assertRaises(ValueError):
            load_prompt("unregistered")


if __name__ == "__main__":
    unittest.main()
