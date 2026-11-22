"""Evidence-grounded final response generation."""
from __future__ import annotations

from dataclasses import replace
from collections.abc import Sequence

from ..core.context import CompactContextBuilder
from ..core.model_call import complete_with_trace, mark_parse_failure
from ..core.errors import ContractError
from ..core.ports import ChatModel
from ..core.models import AgentRequest, Evaluation, PhaseResponse, StepOutcome
from ..prompts import _compose_phase_prompt


class PromptAnswerer:
    def __init__(
        self,
        model: ChatModel,
        context: CompactContextBuilder | None = None,
        *,
        domain_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("answer", domain_prompt)

    def answer(
        self,
        request: AgentRequest,
        outcomes: Sequence[StepOutcome],
        evaluations: Sequence[Evaluation],
        stop_reason: str,
    ) -> PhaseResponse[str]:
        last_reason = evaluations[-1].reason if evaluations else "No evaluation"
        messages = [
            {"role": "system", "content": self._system_prompt},
            {
                "role": "user",
                "content": (
                    "QUESTION:\n" + request.question
                    + "\nRECENT HISTORY (JSON):\n" + self.context.history(request)
                    + "\nEVIDENCE (JSON):\n" + self.context.evidence(outcomes)
                    + f"\nSTOP REASON: {stop_reason}\nLAST EVALUATION: {last_reason}"
                ),
            },
        ]
        reply, call_data = complete_with_trace(self.model, messages, json_object=False)
        if not isinstance(reply.text, str):
            error = ContractError("Answer model response must be text")
            raise mark_parse_failure(call_data, error) from error
        call_data = replace(call_data, parsed_response={"answer": reply.text})
        return PhaseResponse(reply.text, reply.usage, call_data)
