"""Transparent offline model double. No LLM reasoning, network, or token billing."""
from __future__ import annotations

import json
from typing import Any

from tricall_harness.adapters import ModelCompletion

from .cases import Case


class ScriptedModel:
    """Predetermined JSON/text responses for published synthetic cases only.

    These responses do not evaluate actual evidence. Integration tests inspect
    the saved files independently. Never interpret this as model-quality proof.
    """
    def __init__(self, case: Case, *, write_authorized: bool) -> None:
        enabled = not case.writes or write_authorized
        sufficient = case.sufficient and enabled
        self.responses = iter([
            json.dumps({"steps": list(case.steps) if enabled else []}),
            json.dumps({"sufficient": sufficient,
                        "reason": "Scripted fixture decision; not model reasoning." if enabled else "Writing was not authorized by the host.",
                        "additional_steps": []}),
            "Scripted wiring test completed. Inspect the actual operation receipts and saved workbooks below. This text is not an LLM assessment." if sufficient else "Scripted case has no sufficient authorized evidence. No successful task completion is claimed.",
        ])
        self.calls: list[Any] = []

    def complete(self, messages, *, json_object: bool = False) -> ModelCompletion:
        self.calls.append((messages, json_object))
        try:
            reply = next(self.responses)
        except StopIteration:
            raise RuntimeError("Scripted case exhausted its predetermined phase responses.") from None
        return ModelCompletion(reply)
