"""LLM-first semantic capability planning, constrained by authorized catalog."""
from __future__ import annotations

from dataclasses import asdict
from collections.abc import Sequence
from dataclasses import replace

from ..core.context import CompactContextBuilder
from ..core.model_call import complete_with_trace, mark_parse_failure
from ..core.errors import ContractError
from ..core.ports import ChatModel
from ..core.models import AgentRequest, CapabilitySpec, PhaseResponse, StepProposal
from ..core.phase_json import _parse_object, _steps


class PromptPlanner:
    def __init__(
        self,
        model: ChatModel,
        context: CompactContextBuilder | None = None,
        *,
        domain_prompt: str | None = None,
    ) -> None:
        from ..prompts import _compose_phase_prompt
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("planner", domain_prompt)

    def plan(
        self,
        request: AgentRequest,
        catalog: Sequence[CapabilitySpec],
    ) -> PhaseResponse[tuple[StepProposal, ...]]:
        messages = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    "CURRENT QUESTION:\n" + request.question
                    + "\nRECENT HISTORY (JSON):\n" + self.context.history(request)
                    + "\nAUTHORIZED CAPABILITY CATALOG (JSON):\n" + self.context.catalog(catalog)
                ),
            },
        ]
        reply, call_data = complete_with_trace(self.model, messages, json_object=True)
        try:
            obj = _parse_object(reply.text)
            if set(obj) != {"steps"}:
                raise ContractError("Planner response must contain only 'steps'")
            proposals = _steps(obj["steps"])
            parsed = {"steps": [asdict(item) for item in proposals]}
        except Exception as exc:
            traced_error = mark_parse_failure(call_data, exc)
            if traced_error is exc:
                raise
            raise traced_error from exc
        call_data = replace(call_data, parsed_response=parsed)
        return PhaseResponse(proposals, reply.usage, call_data)
