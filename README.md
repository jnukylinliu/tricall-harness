# TriCall Harness

**A boundary-based Harness philosophy**

[简体中文](README.zh-CN.md) · [Architecture](docs/ARCHITECTURE.md) · [Contracts](docs/CONTRACTS.md) · [Roadmap](docs/ROADMAP.md)

TriCall Harness is a small, independent Python reference implementation exploring **boundaries between language-model reasoning and deterministic execution**. It is not another full-stack agent platform, and does not claim to invent the plan–execute–evaluate pattern.

Rather than embedding domain-specific knowledge in the runtime, the Harness defines **what each component is allowed to decide** and **what Python must validate**. It works with registered read-only Tools, Skills and Retrievers. There are no Django, Redis, SentimentX, Crypto or other business dependencies.

## Core execution model

```text
User question + recent history
        |
        v
    LLM Planner                    selects proposals from visible catalog
        |
        v
 Python Plan Admission             checks scope, args, duplicates and budgets
        |
        v
 Python RuntimeLoop                executes read-only Tool / Skill / Retrieval
        |
        v
    LLM Evaluator                  decides whether evidence is sufficient
        |                
        +-- sufficient ----------> LLM Answer --> Answer + Trace
        |
        +-- insufficient, with additional steps
                  |
                  v
          Python Replanner         validates and admits new steps
                  |
                  +--------------> Python RuntimeLoop
```

**Three roles, not necessarily three model requests.** A standard sufficient run calls Planner, Evaluator and Answer once each. With additional rounds, Evaluator is called again. Replanner is always Python, never a fourth fixed LLM role. Python assigns `step_id` values; model-generated IDs are not accepted.

## Quick start (offline; no credentials)

Requires **Python 3.10+**.

```bash
python -m pip install -e .
python examples/basic_demo.py
python -m unittest discover -s tests -v
```

The offline demo uses scripted Planner/Evaluator/Answer objects and simulated data. It exercises a full two-round execution with Python Replanner, without contacting a model or a market API.

## Minimal integration

```python
from tricall_harness import (
    CapabilityRegistry, Evaluation, StepProposal, TriCallHarness,
)

class Planner:
    def plan(self, request, catalog):
        return [StepProposal("tool", "get_value", {})]

class Evaluator:
    def evaluate(self, request, outcomes, catalog, round_index):
        return Evaluation(sufficient=bool(outcomes and outcomes[0].status == "completed"),
                          reason="Check that the read-only result exists")

class Answerer:
    def answer(self, request, outcomes, evaluations, stop_reason):
        if stop_reason != "sufficient":
            return "Insufficient evidence."
        return f"Result: {outcomes[0].output}"

registry = CapabilityRegistry()
registry.register_tool("get_value", lambda: {"value": 42},
                       description="Return a fixed demonstration value")

harness = TriCallHarness(planner=Planner(), evaluator=Evaluator(),
                         answerer=Answerer(), registry=registry)
result = harness.run("What is the demo value?")
print(result.answer)
print(result.stop_reason, result.usage.total_tokens)
```

For a model-driven implementation, compose three phase adapters:

```python
from tricall_harness import PromptPlanner, PromptEvaluator, PromptAnswerer
from tricall_harness.adapters import OpenAICompatibleChatModel

model = OpenAICompatibleChatModel(
    base_url="https://YOUR_PROVIDER/v1", model="YOUR_MODEL", api_key="YOUR_API_KEY"
)
planner = PromptPlanner(model)
evaluator = PromptEvaluator(model)
answerer = PromptAnswerer(model)
```

See `examples/live_openai_compatible.py` for an optional complete live model example. Set environment variables from `.env.example` in your shell; do not commit API keys. **Model calls can incur charges.** Some providers do not support `response_format=json_object` or the same message/usage format; adapt the client if necessary.

## What is included

- **Boundary contracts:** Planner produces proposals; Python allocates IDs and admits executable steps; Evaluator reports `sufficient`, `reason` and `additional_steps`; Answer sees executed evidence.
- **Capability isolation:** per-instance Registry, exact capability name matching, default public scope plus explicitly enabled scopes. Side-effecting capabilities are not executable in this starter.
- **Context shaping:** recent-history selection, authorized catalog projection, finite JSON evidence excerpts with truncation markers. This is deterministic context organization, **not** LLM summarization.
- **Bounded execution:** sequential RuntimeLoop, duplicate rejection, total step budget, replan limit, configurable stop-on-failure, read-only retry for timeout/connection exceptions.
- **Observability:** structured phase and step events, durations, optional provider-reported token usage; no raw prompts, tool arguments, or tool outputs in Trace by default.
- **Project foundation:** a basic HTTPS OpenAI-compatible adapter, Python types, examples, stdlib unit tests, CI, and development docs.

## What is intentionally not included

Persistent checkpoints, graph execution, parallelism, multi-agent delegation, write-action approvals, semantic summarization, full vendor SDK features, hosted UI and business-specific Skills. The starter is **not production-hardened**: synchronous handlers cannot be forcibly interrupted, and developer-supplied handlers run as ordinary Python code. Read `docs/CONTRACTS.md` before connecting external tools.

## A new, separate project

This repository is developed independently. **SentimentX is not a dependency, code source, submodule or release target.** Future integration is optional and not required to build or run this package.

## Publishing to GitHub

For a fresh empty repository, follow the [Chinese GitHub setup guide](docs/GITHUB_SETUP.zh-CN.md). You can push the extracted folder directly; never copy SentimentX history into this repository.

## Development

```bash
python -m unittest discover -s tests -v
python examples/basic_demo.py
```

Avoid committing `.env`, credentials, logs or real user/tool data. See [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md). MIT license: see [LICENSE](LICENSE). The package metadata has a technical version required by Python packaging; the project name remains **TriCall Harness**, and ordinary `git push` operations do not require version changes.
