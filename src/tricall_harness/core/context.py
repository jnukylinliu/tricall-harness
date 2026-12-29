"""Deterministic context shaping, not another hidden LLM call.

Selects a bounded recent history, only authorized capability descriptions,
and bounded evidence snippets. No semantic facts are invented or summarized.
"""
from __future__ import annotations

import json
from copy import copy, deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Mapping, Sequence

from .errors import ContractError
from .model_call import current_attempt
from .models import AgentRequest, CapabilitySpec, StepKind, StepOutcome


_warnings: ContextVar[set[str] | None] = ContextVar("tricall_context_warnings", default=None)


@contextmanager
def capture_context_warnings() -> Iterator[set[str]]:
    """Collect limit flags for one phase without storing state on a shared builder."""
    flags: set[str] = set()
    token = _warnings.set(flags)
    try:
        yield flags
    finally:
        _warnings.reset(token)


def _warn(code: str) -> None:
    flags = _warnings.get()
    if flags is not None:
        flags.add(code)


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=False, allow_nan=False)


def _clip(text: str, max_chars: int) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + "[TRUNCATED]", True


def _fit_section(capacity: int, size: int, render: Callable[[int], str]) -> str:
    """Keep the longest fitting prefix, accounting for JSON escaping and metadata."""
    low, high = 0, size
    while low < high:
        mid = (low + high + 1) // 2
        if len(render(mid)) <= capacity:
            low = mid
        else:
            high = mid - 1
    return render(low)


@dataclass(frozen=True)
class ContextLimits:
    max_history_messages: int = 8
    max_history_chars_per_message: int = 1500
    max_description_chars: int = 400
    max_chars_per_result: int = 2500
    max_total_evidence_chars: int = 12000
    max_chars_per_arguments: int = 700
    max_prompt_chars: int | None = None

    def __post_init__(self) -> None:
        values = (self.max_history_messages, self.max_history_chars_per_message,
                  self.max_description_chars, self.max_chars_per_result,
                  self.max_total_evidence_chars, self.max_chars_per_arguments)
        if self.max_prompt_chars is not None:
            values += (self.max_prompt_chars,)
        if any(type(v) is not int or v < 1 for v in values):
            raise ValueError("Context limits must be positive integers")


class CompactContextBuilder:
    def __init__(
        self, limits: ContextLimits | None = None, *,
        planner: ContextLimits | None = None,
        evaluator: ContextLimits | None = None,
        answer: ContextLimits | None = None,
        summaries: Mapping[tuple[StepKind, str], Callable[[Any], Any]] | None = None,
    ) -> None:
        self._overrides = {"planner": planner, "evaluator": evaluator, "answer": answer}
        for value in (limits, planner, evaluator, answer):
            if value is not None and not isinstance(value, ContextLimits):
                raise TypeError("Expected ContextLimits or None")
        self.limits = limits or ContextLimits()
        self._summaries = dict(summaries or {})
        for key, handler in self._summaries.items():
            if (not isinstance(key, tuple) or len(key) != 2 or key[0] not in ("tool", "skill", "retrieval")
                    or not isinstance(key[1], str) or not key[1] or not callable(handler)):
                raise ValueError("summaries must map (kind, name) pairs to callables")

    def for_phase(self, phase: str) -> CompactContextBuilder:
        limits = self._overrides[phase]
        if limits is None:
            return self
        builder = copy(self)
        builder.limits = limits
        return builder

    def history(self, request: AgentRequest) -> str:
        selected = request.history[-self.limits.max_history_messages:]
        if len(selected) < len(request.history):
            _warn("history_omitted")
        messages = []
        for message in selected:
            content, clipped = _clip(message.content, self.limits.max_history_chars_per_message)
            if clipped:
                _warn("history_truncated")
            messages.append({"role": message.role, "content": content, "truncated": clipped})
        return _json_text({"messages": messages,
                           "omitted_messages": len(request.history) - len(selected)})

    def catalog(self, specs: Sequence[CapabilitySpec]) -> str:
        items = []
        for spec in specs:
            desc, clipped = _clip(spec.description, self.limits.max_description_chars)
            if clipped:
                _warn("description_truncated")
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
            if args_clipped:
                _warn("arguments_truncated")
            if item.status == "completed":
                output = item.output
                summarize = self._summaries.get((item.kind, item.name))
                if summarize is not None:
                    output = summarize(deepcopy(output))
                    record["summarized"] = True
                result, clipped = excerpt(
                    _json_text(output), self.limits.max_chars_per_result
                )
                record["output_excerpt"] = result
                record["truncated"] = clipped
                if clipped:
                    _warn("output_truncated")
            else:
                record["error_type"] = item.error_type
            selected.append(record)
        selected.reverse()
        if omitted:
            _warn("evidence_omitted")
        return _json_text({"results": selected, "omitted_completed_steps": omitted})

    def messages(
        self, system: str, prefix: str, request: AgentRequest, *,
        catalog: Sequence[CapabilitySpec] | None = None,
        outcomes: Sequence[StepOutcome] | None = None,
        stop_reason: str | None = None, last_reason: str = "",
    ) -> list[dict[str, str]]:
        """Fit complete message contents without slicing JSON or changing the task."""
        system += current_attempt().correction
        history = self.history(request)
        specs = self.catalog(catalog) if catalog is not None else ""
        evidence = self.evidence(outcomes) if outcomes is not None else ""
        limit = self.limits.max_prompt_chars

        def render() -> str:
            parts = [prefix, "\nRECENT HISTORY (JSON):\n", history]
            if specs:
                label = "AUTHORIZED CAPABILITY CATALOG" if outcomes is None else "AUTHORIZED CATALOG"
                parts.extend((f"\n{label} (JSON):\n", specs))
            if evidence:
                label = "EXECUTED EVIDENCE" if catalog is not None else "EVIDENCE"
                parts.extend((f"\n{label} (JSON):\n", evidence))
            if stop_reason is not None:
                parts.append(f"\nSTOP REASON: {stop_reason}\nLAST EVALUATION: {last_reason}")
            return "".join(parts)

        def excess() -> int:
            return len(system) + len(render()) - limit if limit is not None else 0

        if excess() > 0:
            _warn("prompt_limited")
            recent = json.loads(history)
            messages = recent["messages"]
            if messages:
                history = _fit_section(len(history) - excess(), len(messages), lambda count: _json_text({
                    "messages": messages[len(messages) - count:],
                    "omitted_messages": recent["omitted_messages"] + len(messages) - count,
                }))
                _warn("history_omitted")
        if specs and excess() > 0:
            items = json.loads(specs)
            if items:
                def catalog_prefix(length: int) -> str:
                    return _json_text([
                        dict(item, description=item["description"][:length], description_truncated=True)
                        if len(item["description"]) > length else item for item in items
                    ])

                longest = max(len(item["description"]) for item in items)
                specs = _fit_section(len(specs) - excess(), longest, catalog_prefix)
                _warn("description_truncated")
        marker = "[TRUNCATED]"
        if len(last_reason) > len(marker) and excess() > 0:
            last_reason = last_reason[:max(0, len(last_reason) - excess() - len(marker))] + marker
            _warn("evaluation_truncated")
        if evidence and excess() > 0:
            data = json.loads(evidence)
            completed = [r for r in data["results"] if r["status"] == "completed"]
            if len(completed) > 1:
                def retain_recent(extra: int) -> str:
                    omit = len(completed) - extra - 1
                    excluded = {r["step_id"] for r in completed[:omit]}
                    return _json_text({
                        "results": [r for r in data["results"] if r["step_id"] not in excluded],
                        "omitted_completed_steps": data["omitted_completed_steps"] + omit,
                    })

                evidence = _fit_section(len(evidence) - excess(), len(completed) - 1, retain_recent)
                data = json.loads(evidence)
                _warn("evidence_omitted")
            # Keep the latest result and all failure metadata. Track the characters
            # saved per field so a batch of failures needs only one final render.
            overflow = excess()
            for record in data["results"]:
                for field, flag in (("output_excerpt", "truncated"), ("arguments_excerpt", "arguments_truncated")):
                    if overflow <= 0:
                        break
                    if not record.get(field):
                        continue
                    text = record[field]
                    # Changing JSON false to true also saves one character.
                    available = len(_json_text(text)) + int(not record[flag])
                    fitted = _fit_section(available - overflow, len(text), lambda n: _json_text(text[:n]))
                    overflow -= available - len(fitted)
                    record[field] = json.loads(fitted)
                    record[flag] = True
                    _warn("output_truncated" if field == "output_excerpt" else flag)
            evidence = _json_text(data)
        if excess() > 0:
            raise ContractError("max_prompt_chars cannot fit the required prompt and evidence metadata")
        return [{"role": "system", "content": system}, {"role": "user", "content": render()}]
