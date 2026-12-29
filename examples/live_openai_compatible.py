"""Optional live model demo (model API calls may incur charges).

Configure environment variables, then run:
    TRICALL_API_KEY=... TRICALL_BASE_URL=https://YOUR_PROVIDER/v1 \
      TRICALL_MODEL=YOUR_MODEL python examples/live_openai_compatible.py

No real external tools: the registered tool uses fixed demo data.
"""
from __future__ import annotations

import os

from tricall_harness import Agent
from tricall_harness.adapters import OpenAICompatibleChatModel


def get_demo_inventory(product: str) -> dict:
    """Return the simulated inventory count for a product."""
    return {"product": product, "stock": 12, "unit": "pcs"}


def main() -> None:
    key = os.getenv("TRICALL_API_KEY")
    base_url = os.getenv("TRICALL_BASE_URL")
    model_id = os.getenv("TRICALL_MODEL")
    if not (key and base_url and model_id):
        raise SystemExit("Set TRICALL_API_KEY, TRICALL_BASE_URL and TRICALL_MODEL first")

    model = OpenAICompatibleChatModel(
        base_url=base_url, model=model_id, api_key=key, timeout_seconds=45,
    )
    agent = Agent(
        model=model,
        domain_prompt="Use the simulated data and label it as simulated.",
        tools=[get_demo_inventory],
        trace_level="minimal",
    )
    result = agent.run("How many demo keyboards are in stock?")
    print(result.answer)
    print(result.report())
    print("Note: inventory data is simulated, not real.")


if __name__ == "__main__":
    main()
