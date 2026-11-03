"""Strict JSON response parsing shared by TriCall's model-driven phases."""
from __future__ import annotations

import json

from .errors import ContractError
from .models import StepProposal


def _parse_object(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            stripped = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ContractError("Model response is not a valid JSON object") from exc
    if not isinstance(parsed, dict):
        raise ContractError("Model response root must be a JSON object")
    return parsed


def _steps(value: object) -> tuple[StepProposal, ...]:
    if not isinstance(value, list):
        raise ContractError("steps must be a JSON array")
    results: list[StepProposal] = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"kind", "name", "arguments"}:
            raise ContractError("Each step must contain only kind, name, arguments")
        results.append(StepProposal(kind=item["kind"], name=item["name"],
                                    arguments=item["arguments"]))
    return tuple(results)
