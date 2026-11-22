"""Evidence sufficiency and quality checking after execution."""
from __future__ import annotations

from dataclasses import asdict, replace
from collections.abc import Sequence

from ..core.context import CompactContextBuilder
from ..core.model_call import complete_with_trace, mark_parse_failure
from ..core.ports import ChatModel
from ..core.errors import ContractError
from ..core.models import AgentRequest, CapabilitySpec, Evaluation, PhaseResponse, StepOutcome
from ..core.phase_json import _parse_object, _steps
from ..prompts import _compose_phase_prompt


class PromptEvaluator:
    def __init__(
        self,
        model: ChatModel,
        context: CompactContextBuilder | None = None,
        *,
        domain_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("evaluator", domain_prompt)

    def evaluate(
        self,
        request: AgentRequest,
        outcomes: Sequence[StepOutcome],
        catalog: Sequence[CapabilitySpec],
        round_index: int,
    ) -> PhaseResponse[Evaluation]:
        messages = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    f"ROUND: {round_index}\nQUESTION:\n{request.question}"
                    + "\nRECENT HISTORY (JSON):\n" + self.context.history(request)
                    + "\nAUTHORIZED CATALOG (JSON):\n" + self.context.catalog(catalog)
                    + "\nEXECUTED EVIDENCE (JSON):\n" + self.context.evidence(outcomes)
                ),
            },
        ]
        reply, call_data = complete_with_trace(self.model, messages, json_object=True)
        try:
            obj = _parse_object(reply.text)
            if set(obj) != {"sufficient", "reason", "additional_steps"}:
                raise ContractError("Evaluator must return sufficient, reason, additional_steps")
            evaluation = Evaluation(
                sufficient=obj["sufficient"],
                reason=obj["reason"],
                additional_steps=_steps(obj["additional_steps"]),
            )
            parsed = {
                "sufficient": evaluation.sufficient,
                "reason": evaluation.reason,
                "additional_steps": [asdict(item) for item in evaluation.additional_steps],
            }
        except Exception as exc:
            traced_error = mark_parse_failure(call_data, exc)
            if traced_error is exc:
                raise
            raise traced_error from exc
        call_data = replace(call_data, parsed_response=parsed)
        return PhaseResponse(evaluation, reply.usage, call_data)
