"""Strict JSON response parsing shared by TriCall's model-driven phases."""
from __future__ import annotations

import json
import math
from typing import Any

from .errors import ContractError
from .model_call import current_attempt
from .models import StepProposal


def format_correction(error: ContractError, *, phase: str) -> str:
    """Use fixed validation hints. An exception can include model-supplied data."""
    message = str(error)
    if message == "Duplicate JSON object key":
        hint = "Every JSON key must be unique."
    elif message.startswith(("Each step", "steps must", "Unsupported step", "Capability name")):
        hint = ("Each step needs exactly kind, name and arguments. Copy one kind and its matching "
                "name from the catalog. Use an object for arguments. Never assign IDs.")
    elif phase == "planner":
        hint = ('Return one JSON object with only the steps array. '
                'If no calls apply, return {"steps":[]}.')
    else:
        hint = ("Return one JSON object with sufficient (boolean), reason (string) and "
                "additional_steps (array). Use [] when sufficient. Put any requested calls in the array.")
    return f"\n\nYour previous response failed validation. {hint} No prose or Markdown."


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ContractError("Duplicate JSON object key")
    return obj


def _finite_float(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ContractError("JSON numbers must be finite")
    return number


def load_strict_json(text: str) -> Any:
    """Keep transport and phase decoding consistent, including nested objects."""
    try:
        return json.loads(text, object_pairs_hook=_unique_object,
                          parse_constant=_finite_float, parse_float=_finite_float)
    except ContractError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ContractError("Model response is not valid JSON") from exc


def _parse_object(text: str) -> dict:
    if not isinstance(text, str):
        raise ContractError("Model response must be text")
    stripped = text.strip()
    lines = stripped.splitlines()
    if (len(lines) >= 3 and lines[0].strip().lower() in ("```", "```json")
            and lines[-1].strip() == "```"):
        stripped = "\n".join(lines[1:-1]).strip()
    if current_attempt().allow_json_wrappers:
        # Strip prose only around a single intact object. Never extract an
        # inner object from an array, choose between objects, or fix JSON.
        start, end = stripped.find("{"), stripped.rfind("}")
        if start >= 0 and end > start:
            outside = stripped[:start] + stripped[end + 1:]
            if not any(c in outside for c in '[]{}"'):
                stripped = stripped[start:end + 1]
    parsed = load_strict_json(stripped)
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
