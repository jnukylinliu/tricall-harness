"""LLM-first semantic capability planning, constrained by authorized catalog."""
from __future__ import annotations

from collections.abc import Sequence

from ..core.context import CompactContextBuilder
from ..core.ports import ChatModel
from ..core.errors import ContractError
from ..core.models import AgentRequest, CapabilitySpec, PhaseResponse, StepProposal
from ..core.phase_json import _parse_object, _steps
from ..prompts import _compose_phase_prompt


class PromptPlanner:
    def __init__(
        self, model: ChatModel, context: CompactContextBuilder | None = None,
        *, domain_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("planner", domain_prompt)

    def plan(
        self, request: AgentRequest, catalog: Sequence[CapabilitySpec]
    ) -> PhaseResponse[tuple[StepProposal, ...]]:
        system = self._system_prompt
        prompt = (
            "CURRENT QUESTION:\n" + request.question +
            "\nRECENT HISTORY (JSON):\n" + self.context.history(request) +
            "\nAUTHORIZED CAPABILITY CATALOG (JSON):\n" + self.context.catalog(catalog)
        )
        reply = self.model.complete([{"role": "system", "content": system},
                                     {"role": "user", "content": prompt}], json_object=True)
        obj = _parse_object(reply.text)
        if set(obj) != {"steps"}:
            raise ContractError("Planner response must contain only 'steps'")
        return PhaseResponse(_steps(obj["steps"]), reply.usage)
