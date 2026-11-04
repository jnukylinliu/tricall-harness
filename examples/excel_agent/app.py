"""Composition root: ordinary public TriCall APIs, no custom phase wrappers."""
from __future__ import annotations

from collections.abc import Sequence

from tricall_harness import (
    ChatMessage, CompactContextBuilder, ContextLimits, HarnessConfig,
    PromptPlanner, PromptEvaluator, PromptAnswerer, TriCallHarness,
)

from .prompts import domain_prompt
from .registry import build_registry
from .workbooks import WorkbookSession


def build_harness(model, session: WorkbookSession) -> TriCallHarness:
    # Evidence budgets are Domain configuration, not Core changes.
    context = CompactContextBuilder(ContextLimits(
        max_description_chars=600, max_chars_per_result=18000,
        max_total_evidence_chars=72000, max_chars_per_arguments=16000,
    ))
    return TriCallHarness(
        planner=PromptPlanner(model, context, domain_prompt=domain_prompt("planner", session)),
        evaluator=PromptEvaluator(model, context, domain_prompt=domain_prompt("evaluator", session)),
        answerer=PromptAnswerer(model, context, domain_prompt=domain_prompt("answer", session)),
        registry=build_registry(session), config=HarnessConfig(max_replans=3, max_steps_per_round=6, max_total_steps=18),
    )


def run_agent(
    question: str, model, session: WorkbookSession, *,
    history: Sequence[ChatMessage] = (),
):
    harness = build_harness(model, session)
    return harness.run(question, history=history,
                       allowed_scopes=("excel.read", "excel.write") if session.permissions.allow_write else ("excel.read",),
                       allow_side_effects=session.permissions.allow_write)
