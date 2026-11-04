"""Deterministic context shaping, not another hidden LLM call.

Selects a bounded recent history, only authorized capability descriptions,
and bounded evidence snippets. No semantic facts are invented or summarized.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Sequence

from .models import AgentRequest, CapabilitySpec, StepOutcome


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=False, allow_nan=False)


def _clip(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + "[TRUNCATED]", True


@dataclass(frozen=True)
class ContextLimits:
    max_history_messages: int = 8
    max_history_chars_per_message: int = 1500
    max_description_chars: int = 400
    max_chars_per_result: int = 2500
    max_total_evidence_chars: int = 12000
    max_chars_per_arguments: int = 700

    def __post_init__(self) -> None:
        values = (self.max_history_messages, self.max_history_chars_per_message,
                  self.max_description_chars, self.max_chars_per_result,
                  self.max_total_evidence_chars, self.max_chars_per_arguments)
        if any(type(v) is not int or v < 1 for v in values):
            raise ValueError("Context limits must be positive integers")


class CompactContextBuilder:
    def __init__(self, limits: ContextLimits | None = None) -> None:
        self.limits = limits or ContextLimits()

    def history(self, request: AgentRequest) -> str:
        selected = request.history[-self.limits.max_history_messages:]
        messages = []
        for message in selected:
            content, clipped = _clip(message.content, self.limits.max_history_chars_per_message)
            messages.append({"role": message.role, "content": content, "truncated": clipped})
        return _json_text({"messages": messages,
                           "omitted_messages": len(request.history) - len(selected)})

    def catalog(self, specs: Sequence[CapabilitySpec]) -> str:
        items = []
        for spec in specs:
            desc, clipped = _clip(spec.description, self.limits.max_description_chars)
            items.append({"kind": spec.kind, "name": spec.name,
                          "description": desc, "description_truncated": clipped})
        return _json_text(items)

    def evidence(self, outcomes: Sequence[StepOutcome]) -> str:
        """Bounded evidence, including the input of each admitted step.

        Results and arguments share one excerpt budget. Recent steps are
        prioritized, then restored to chronological order. Failure metadata is
        retained even if no excerpt budget remains.
        """
        budget = self.limits.max_total_evidence_chars
        selected: list[dict[str, Any]] = []
        omitted = 0

        def excerpt(text: str, cap: int) -> tuple[str, bool]:
            nonlocal budget
            snippet, truncated = _clip(text, cap)
            if len(snippet) > budget:
                marker = "[TRUNCATED]"
                snippet = (snippet[:budget - len(marker)] + marker
                           if budget >= len(marker) else snippet[:budget])
                truncated = True
            budget -= len(snippet)
            return snippet, truncated

        for item in reversed(outcomes):
            if item.status == "completed" and budget <= 0:
                omitted += 1
                continue
            record: dict[str, Any] = {"step_id": item.step_id, "kind": item.kind,
                                      "name": item.name, "status": item.status}
            args, args_clipped = excerpt(
                _json_text(item.arguments), self.limits.max_chars_per_arguments
            )
            record["arguments_excerpt"] = args
            record["arguments_truncated"] = args_clipped
            if item.status == "completed":
                result, clipped = excerpt(
                    _json_text(item.output), self.limits.max_chars_per_result
                )
                record["output_excerpt"] = result
                record["truncated"] = clipped
            else:
                record["error_type"] = item.error_type
            selected.append(record)
        selected.reverse()
        return _json_text({"results": selected, "omitted_completed_steps": omitted})
