"""Evidence-grounded final response generation."""
from __future__ import annotations

from collections.abc import Sequence

from ..core.context import CompactContextBuilder
from ..core.ports import ChatModel
from ..core.models import AgentRequest, Evaluation, PhaseResponse, StepOutcome
from ..prompts import _compose_phase_prompt


class PromptAnswerer:
    def __init__(
        self, model: ChatModel, context: CompactContextBuilder | None = None,
        *, domain_prompt: str | None = None,
    ) -> None:
        self.model = model
        self.context = context or CompactContextBuilder()
        self._system_prompt = _compose_phase_prompt("answer", domain_prompt)

    def answer(
        self, request: AgentRequest, outcomes: Sequence[StepOutcome],
        evaluations: Sequence[Evaluation], stop_reason: str,
    ) -> PhaseResponse[str]:
        system = self._system_prompt
        last_reason = evaluations[-1].reason if evaluations else "No evaluation"
        prompt = (
            "QUESTION:\n" + request.question +
            "\nRECENT HISTORY (JSON):\n" + self.context.history(request) +
            "\nEVIDENCE (JSON):\n" + self.context.evidence(outcomes) +
            f"\nSTOP REASON: {stop_reason}\nLAST EVALUATION: {last_reason}"
        )
        reply = self.model.complete([{"role": "system", "content": system},
                                     {"role": "user", "content": prompt}])
        return PhaseResponse(reply.text, reply.usage)
