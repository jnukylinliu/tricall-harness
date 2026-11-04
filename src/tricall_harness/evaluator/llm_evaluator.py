"""Evidence sufficiency and quality checking after execution."""
from __future__ import annotations

from collections.abc import Sequence

from ..core.context import CompactContextBuilder
from ..core.ports import ChatModel
from ..core.errors import ContractError
from ..core.models import AgentRequest, CapabilitySpec, Evaluation, PhaseResponse, StepOutcome
from ..core.phase_json import _parse_object, _steps
from ..prompts import _compose_phase_prompt


class PromptEvaluator:
    def __init__(
        self, model: ChatModel, context: CompactContextBuilder | None = None,
        *, domain_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("evaluator", domain_prompt)

    def evaluate(
        self, request: AgentRequest, outcomes: Sequence[StepOutcome],
        catalog: Sequence[CapabilitySpec], round_index: int,
    ) -> PhaseResponse[Evaluation]:
        system = self._system_prompt
        prompt = (
            f"ROUND: {round_index}\nQUESTION:\n{request.question}"
            "\nRECENT HISTORY (JSON):\n" + self.context.history(request) +
            "\nAUTHORIZED CATALOG (JSON):\n" + self.context.catalog(catalog) +
            "\nEXECUTED EVIDENCE (JSON):\n" + self.context.evidence(outcomes)
        )
        reply = self.model.complete([{"role": "system", "content": system},
                                     {"role": "user", "content": prompt}], json_object=True)
        obj = _parse_object(reply.text)
        if set(obj) != {"sufficient", "reason", "additional_steps"}:
            raise ContractError("Evaluator must return sufficient, reason, additional_steps")
        evaluation = Evaluation(sufficient=obj["sufficient"], reason=obj["reason"],
                                additional_steps=_steps(obj["additional_steps"]))
        return PhaseResponse(evaluation, reply.usage)
