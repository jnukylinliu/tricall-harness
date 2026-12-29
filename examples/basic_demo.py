"""Copy this file into your application. Run it offline with python basic_demo.py."""
from __future__ import annotations

from tricall_harness import Agent
from tricall_harness.adapters import ModelCompletion


# Replace this data and these public, read-only functions with your own.
RECORDS = {"A": {"label": "sample", "values": [2, 3]}}


def find_records(label: str) -> list[str]:
    """Find record keys by exact label."""
    return [key for key, record in RECORDS.items() if record["label"] == label]


def read_record(key: str) -> dict:
    """Read one record by key."""
    return RECORDS[key]


def total(values: list[int]) -> int:
    """Sum the numbers in a list."""
    return sum(values)


def build_agent(model) -> Agent:
    return Agent(
        model=model,
        domain_prompt="Use only the supplied records.",
        planner_prompt="Find the record key before reading an unknown record.",
        evaluator_prompt="For a sum, require the matching record and the total skill result.",
        answer_prompt="Include the record key and the result.",
        tools=[read_record],
        retrievers=[find_records],
        skills=[total],
        trace_level="minimal",
    )


# Offline test only. Replace DemoModel() with your model when using real questions.
class DemoModel:
    def __init__(self):
        self.replies = iter([
            '{"steps":[{"kind":"retrieval","name":"find_records","arguments":{"label":"sample"}}]}',
            '{"sufficient":false,"reason":"Read the matching record","additional_steps":'
            '[{"kind":"tool","name":"read_record","arguments":{"key":"A"}}]}',
            '{"sufficient":false,"reason":"Compute the total","additional_steps":'
            '[{"kind":"skill","name":"total","arguments":{"values":[2,3]}}]}',
            '{"sufficient":true,"reason":"Record and total available","additional_steps":[]}',
            "Record A totals 5.",
        ])

    def complete(self, messages, *, json_object=False) -> ModelCompletion:
        return ModelCompletion(next(self.replies))


if __name__ == "__main__":
    agent = build_agent(DemoModel())
    result = agent.run("What is the sum for the record labeled sample?")
    print("TriCall Harness — offline scripted example")
    print("Answer:", result.answer)
    print(result.report())
    assert result.sufficient
    assert [s.output for s in result.steps] == [["A"], RECORDS["A"], 5]
