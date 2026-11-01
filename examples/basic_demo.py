"""Offline, deterministic full-loop demo. No API key or external network needed."""
from __future__ import annotations

from tricall_harness import (
    CapabilityRegistry, Evaluation, HarnessConfig, StepProposal, TriCallHarness,
)


class DemoPlanner:
    def plan(self, request, catalog):
        return [StepProposal("tool", "get_temperature", {"city": "Demo City"})]


class DemoEvaluator:
    def evaluate(self, request, outcomes, catalog, round_index):
        executed = {outcome.name for outcome in outcomes if outcome.status == "completed"}
        if "get_weather_condition" not in executed:
            return Evaluation(False, "Need condition in addition to temperature", (
                StepProposal("tool", "get_weather_condition", {"city": "Demo City"}),
            ))
        return Evaluation(True, "Both temperature and condition available", ())


class DemoAnswerer:
    def answer(self, request, outcomes, evaluations, stop_reason):
        observations = {o.name: o.output for o in outcomes if o.status == "completed"}
        if stop_reason != "sufficient":
            return "Not enough evidence to answer."
        return (f"{observations['get_temperature']['city']}: "
                f"{observations['get_temperature']['celsius']} °C, "
                f"{observations['get_weather_condition']['condition']} "
                "(simulated data; not a live forecast).")


def main() -> None:
    registry = CapabilityRegistry()
    registry.register_tool(
        "get_temperature", lambda city: {"city": city, "celsius": 21},
        description="Get simulated current temperature for a city.",
    )
    registry.register_tool(
        "get_weather_condition", lambda city: {"city": city, "condition": "clear"},
        description="Get simulated current weather condition for a city.",
    )
    harness = TriCallHarness(
        planner=DemoPlanner(), evaluator=DemoEvaluator(), answerer=DemoAnswerer(),
        registry=registry, config=HarnessConfig(max_replans=3),
    )
    result = harness.run("How is the weather in Demo City?")
    print("TriCall Harness — offline example")
    print("Answer:", result.answer)
    print("Stop reason:", result.stop_reason)
    print("Steps:", [(x.step_id, x.name, x.status) for x in result.steps])
    print("Trace events:", len(result.trace))
    assert result.sufficient
    assert len(result.steps) == 2


if __name__ == "__main__":
    main()
