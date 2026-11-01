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

    def __post_init__(self) -> None:
        values = (self.max_history_messages, self.max_history_chars_per_message,
                  self.max_description_chars, self.max_chars_per_result,
                  self.max_total_evidence_chars)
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
        """Prioritize recent evidence within a bound, then restore chronological order.

        `max_total_evidence_chars` budgets encoded result excerpts, not the
        entire outer JSON wrapper. This makes context budgets predictable while
        retaining stable metadata about attempted steps.
        """
        budget = self.limits.max_total_evidence_chars
        selected: list[dict[str, Any]] = []
        omitted = 0
        for item in reversed(outcomes):
            if item.status == "completed":
                output_repr = _json_text(item.output)
                snippet, clipped = _clip(output_repr, self.limits.max_chars_per_result)
                if budget <= 0:
                    omitted += 1
                    continue
                if len(snippet) > budget:
                    # Fit into the remaining excerpt budget, including marker.
                    marker = "[TRUNCATED]"
                    snippet = (snippet[:budget - len(marker)] + marker
                               if budget >= len(marker) else snippet[:budget])
                    clipped = True
                budget -= len(snippet)
                selected.append({"step_id": item.step_id, "kind": item.kind,
                                 "name": item.name, "status": item.status,
                                 "output_excerpt": snippet, "truncated": clipped})
            else:
                selected.append({"step_id": item.step_id, "kind": item.kind,
                                 "name": item.name, "status": item.status,
                                 "error_type": item.error_type})
        selected.reverse()
        return _json_text({"results": selected, "omitted_completed_steps": omitted})
