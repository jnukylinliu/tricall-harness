"""Run TriCall's retail Example via the SAME three public LLM phase classes.

From repo root:
    python -m examples.retail_inventory.run --mode scripted --case replan --details
    python -m examples.retail_inventory.run --mode live --case stockout --details
    python -m examples.retail_inventory.run --mode live --question "帆布袋能撑到补货吗？"
"""
from __future__ import annotations

import argparse
import json
import os
from typing import Any

from tricall_harness import (
    HarnessConfig, PromptAnswerer, PromptEvaluator, PromptPlanner, TokenUsage, TriCallHarness,
)
from tricall_harness.adapters import ModelCompletion, OpenAICompatibleChatModel

from .cases import CASES, Case
from .domain import SCENARIO_NOW, build_registry
from .prompts import ANSWER_PROMPT, EVALUATOR_PROMPT, PLANNER_PROMPT


class ScriptedChatModel:
    """Deterministic fake ChatModel; DOES NOT reason about natural language."""

    def __init__(self, replies: tuple[str, ...]) -> None:
        self.pending = list(replies)
        self.calls: list[dict[str, Any]] = []

    def complete(self, messages, *, json_object: bool = False) -> ModelCompletion:
        self.calls.append({"messages": list(messages), "json_object": json_object})
        if not self.pending:
            raise AssertionError("Unexpected extra LLM phase call in scripted case")
        return ModelCompletion(self.pending.pop(0), TokenUsage(12, 6, 18))


def build_harness(model: Any) -> TriCallHarness:
    """No Core edits, quality veto, hidden phase replacement or tool invention."""
    return TriCallHarness(
        planner=PromptPlanner(model, domain_prompt=PLANNER_PROMPT),
        evaluator=PromptEvaluator(model, domain_prompt=EVALUATOR_PROMPT),
        answerer=PromptAnswerer(model, domain_prompt=ANSWER_PROMPT),
        registry=build_registry(),
        config=HarnessConfig(max_replans=2, max_steps_per_round=5, max_total_steps=10),
    )


def summary(result) -> dict[str, Any]:
    """Serializable observations for review; keep raw output in memory only."""
    return {
        "stop_reason": result.stop_reason,
        "sufficient": result.sufficient,
        "steps": [
            {
                "step_id": s.step_id,
                "kind": s.kind,
                "name": s.name,
                "arguments": s.arguments,  # synthetic here; production parameters may be sensitive
                "status": s.status,
                "attempts": s.attempts,
                "duration_ms": round(s.duration_ms, 2),
                "quality": s.output.get("quality") if isinstance(s.output, dict) else None,
                "risk_code": s.output.get("risk_code") if isinstance(s.output, dict) else None,
            }
            for s in result.steps
        ],
        "evaluations": [
            {
                "sufficient": e.sufficient,
                "reason": e.reason,
                "additional_steps": [
                    {"kind": s.kind, "name": s.name, "arguments": s.arguments}
                    for s in e.additional_steps
                ],
            }
            for e in result.evaluations
        ],
        "phase_events": [
            {"phase": ev.details.get("phase"),
             "duration_ms": ev.details.get("duration_ms"),
             "total_tokens": ev.details.get("total_tokens")}
            for ev in result.trace if ev.event == "phase_completed"
        ],
        "model_tokens_reported": result.usage.total_tokens,
        "duration_ms": round(result.duration_ms, 2),
    }


def _live_model(parser: argparse.ArgumentParser):
    config = {k: os.environ.get(k) for k in
              ("TRICALL_API_KEY", "TRICALL_BASE_URL", "TRICALL_MODEL")}
    if not all(config.values()):
        parser.error("Live mode requires TRICALL_API_KEY, TRICALL_BASE_URL and TRICALL_MODEL")
    return OpenAICompatibleChatModel(
        api_key=config["TRICALL_API_KEY"],
        base_url=config["TRICALL_BASE_URL"],
        model=config["TRICALL_MODEL"],
        timeout_seconds=60,
        temperature=0.2,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TriCall Retail Agent Example (SYNTHETIC business data)"
    )
    parser.add_argument("--mode", choices=("scripted", "live"), default="scripted",
                        help="scripted = no real model; live = provider API (may incur charges)")
    parser.add_argument("--case", choices=tuple(CASES), default="replan")
    parser.add_argument("--question", help="Custom free-form question; only with --mode live")
    parser.add_argument("--details", action="store_true", help="Show steps, evaluations and usage")
    args = parser.parse_args()
    if args.mode == "scripted" and args.question:
        parser.error("--question needs --mode live; scripted cases have fixed replies")
    case: Case = CASES[args.case]
    question = args.question if args.question else case.question
    model = ScriptedChatModel(case.replies) if args.mode == "scripted" else _live_model(parser)
    result = build_harness(model).run(question)

    print("=== TriCall Retail Inventory Agent — SYNTHETIC FIXTURE ===")
    print("Scenario clock:", SCENARIO_NOW.isoformat())
    print("Mode:", args.mode, "(no LLM reasoning)" if args.mode == "scripted" else "(real provider)")
    print("Question:", question)
    print("\nAnswer:\n", result.answer, sep="")
    print("\nSufficient:", result.sufficient)
    print("Stop reason:", result.stop_reason)
    if args.details:
        print("\nRun details:")
        print(json.dumps(summary(result), ensure_ascii=False, indent=2))
    if args.mode == "scripted":
        assert not model.pending, "Scripted case reply count did not match phase calls"
        print("\nNOTE: This validates wiring, not Planner/Evaluator model quality.")


if __name__ == "__main__":
    main()
