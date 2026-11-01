"""Optional live model demo (model API calls may incur charges).

Configure environment variables, then run:
    TRICALL_API_KEY=... TRICALL_BASE_URL=https://YOUR_PROVIDER/v1 \
      TRICALL_MODEL=YOUR_MODEL python examples/live_openai_compatible.py

No real external tools: the registered tool uses fixed demo data.
"""
from __future__ import annotations

import os

from tricall_harness import (
    CapabilityRegistry, PromptAnswerer, PromptEvaluator, PromptPlanner,
    TriCallHarness,
)
from tricall_harness.adapters import OpenAICompatibleChatModel


def main() -> None:
    key = os.getenv("TRICALL_API_KEY")
    base_url = os.getenv("TRICALL_BASE_URL")
    model_id = os.getenv("TRICALL_MODEL")
    if not (key and base_url and model_id):
        raise SystemExit("Set TRICALL_API_KEY, TRICALL_BASE_URL and TRICALL_MODEL first")

    model = OpenAICompatibleChatModel(
        base_url=base_url, model=model_id, api_key=key, timeout_seconds=45,
    )
    registry = CapabilityRegistry()
    registry.register_tool(
        "get_demo_inventory", lambda product: {"product": product, "stock": 12, "unit": "pcs"},
        description="Return simulated inventory count for a product. Args: product (string).",
    )
    harness = TriCallHarness(
        planner=PromptPlanner(model), evaluator=PromptEvaluator(model),
        answerer=PromptAnswerer(model), registry=registry,
    )
    result = harness.run("How many demo keyboards are in stock?", allowed_scopes=())
    print(result.answer)
    print("Stop reason:", result.stop_reason)
    print("Model tokens reported:", result.usage.total_tokens)
    print("Note: inventory data is simulated, not real.")


if __name__ == "__main__":
    main()
