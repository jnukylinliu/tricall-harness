"""The replanner is deterministic Python; it never calls an LLM."""
from __future__ import annotations

import inspect
import json
from copy import deepcopy
from dataclasses import dataclass
from typing import Iterable, Sequence

from ..core.models import PlanStep, StepProposal
from ..capabilities.registry import CapabilityRegistry


def _signature(proposal: StepProposal) -> str:
    return json.dumps(
        [proposal.kind, proposal.name, proposal.arguments],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    )


@dataclass(frozen=True)
class Rejection:
    """No raw arguments are stored in the rejection/telemetry."""
    name: str
    kind: str
    reason: str


@dataclass(frozen=True)
class Admission:
    steps: tuple[PlanStep, ...]
    rejected: tuple[Rejection, ...]
    next_step_id: int


class PythonReplanner:
    """Validate catalog membership, arguments, duplicates and step budgets."""

    def __init__(self, registry: CapabilityRegistry) -> None:
        self.registry = registry

    def admit(
        self, proposals: Sequence[StepProposal], *,
        allowed_scopes: Iterable[str], seen: set[str],
        max_new_steps: int, next_step_id: int,
        allow_side_effects: bool = False,
    ) -> Admission:
        steps: list[PlanStep] = []
        rejected: list[Rejection] = []
        for proposed in proposals:
            if not isinstance(proposed, StepProposal):
                rejected.append(Rejection("<invalid>", "<invalid>", "invalid_proposal_type"))
                continue
            if len(steps) >= max_new_steps:
                rejected.append(Rejection(proposed.name, proposed.kind, "step_budget"))
                continue
            cap = self.registry.resolve(
                proposed.kind, proposed.name, allowed_scopes,
                allow_side_effects=allow_side_effects,
            )
            if cap is None:
                rejected.append(Rejection(proposed.name, proposed.kind, "not_in_allowed_catalog"))
                continue
            signature = _signature(proposed)
            if signature in seen:
                rejected.append(Rejection(proposed.name, proposed.kind, "duplicate_step"))
                continue
            # Fail closed for wrong arguments before invoking the handler.
            try:
                inspect.signature(cap.handler).bind(**proposed.arguments)
            except TypeError:
                rejected.append(Rejection(proposed.name, proposed.kind, "invalid_arguments"))
                continue
            except ValueError:
                # Some C-extension functions do not expose a signature.
                pass
            seen.add(signature)
            steps.append(PlanStep(
                step_id=f"step_{next_step_id:04d}", kind=proposed.kind,
                name=proposed.name, arguments=deepcopy(proposed.arguments),
            ))
            next_step_id += 1
        return Admission(tuple(steps), tuple(rejected), next_step_id)
