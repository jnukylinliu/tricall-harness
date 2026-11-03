# TriCall Harness

**A boundary-driven approach to AI agent harness design.**

[简体中文](README.zh-CN.md) · [Architecture](docs/ARCHITECTURE.md) · [Contracts](docs/CONTRACTS.md) · [Roadmap](docs/ROADMAP.md)

TriCall Harness is an **independent, reusable Python Agent Harness** for applications with *predefined, expert-designed domain capabilities*. Its primary use cases are professional data analysis, evidence-based reasoning, and bounded decision support—not unrestricted autonomous actions or arbitrary code execution.

Its design principle is:

> **Use LLMs for semantic uncertainty, domain experts for professional intelligence, Python for deterministic control, and independent evaluation to examine actual evidence before answering.**

TriCall does not claim to have invented the Agent Harness, the plan–execute–evaluate pattern, or LLM-based routing. It makes a deliberate architectural choice about **where to use LLM reasoning and where not to**. The goal is to let domain developers concentrate on Tools, Skills, Prompts, data sources, and professional rules without repeatedly building their own orchestration loop.

**Status:** Early alpha (`0.1.0a1`). The modular directory layout and separately packaged default phase prompts are implemented. Meaningful real-model, multi-domain, and comparative accuracy evaluations remain to be performed.

## 1. What makes TriCall different in design

- **LLM-first semantic Planner:** Understand varied, implicit, or compound requests; select and combine **existing, authorized** Tools, Skills, and Retrievers. It is not merely a fixed `if/else` or keyword router. LLM planning is an architectural choice, **not yet a proven accuracy advantage** over other methods.
- **Expert-defined domain intelligence:** Developers specify the supported problem space, data freshness requirements, algorithms, measurement windows, quality rules, and professional conclusions. A Skill can have complex internal logic while remaining one clear callable capability to the Harness.
- **Deterministic Python control:** Python validates the plan against registered capabilities, scopes, handler signatures, duplicate detection, and budgets. Python assigns trusted step IDs, executes handlers, and controls retries and replanning.
- **Post-execution Evaluator:** Unlike a Planner, an Evaluator can inspect the actual execution evidence. Its intended role includes examining freshness, consistency, usability, and sufficiency against *domain-provided* facts and criteria—not simply looking for missing tools. It can suggest only authorized additional steps, which Python must admit.
- **Evidence-grounded Answer:** The final LLM phase is instructed to use executed evidence and communicate gaps. A model's `sufficient=True` is **not a mathematical guarantee** of correctness.

Retrieval and RAG are compatible with this design: a registered Retriever can supply evidence. The useful comparison is between different **capability-selection strategies**, rather than a claim that every RAG system lacks semantic reasoning.

## 2. Execution model

```text
User question + recent history
                │
                ▼
       Planner (LLM)              Interpret intent; propose existing capabilities
                │
                ▼
   Plan Admission (Python)        Validate catalog, scope, arguments, duplicates, budgets
                │
                ▼
       Runtime (Python)           Execute trusted, registered read-only capabilities
                │
                ▼
      Evaluator (LLM)             Inspect actual results and evidence sufficiency
          ┌─────┴────────────────────────────┐
          │ sufficient                       │ insufficient
          ▼                                  ▼
      Answer (LLM)               Additional authorized steps proposed?
          │                         │ yes                │ no / limit
          │                         ▼                    │
          │                 Replanner (Python)             │
          │                         │ validated           │
          │                         └──► Runtime ─────────┤
          │                                              ▼
          └─────────────────────────────────────► Answer (LLM)
                                                        │
                                                        ▼
                                                 RunResult + Trace
```

**Three semantic roles, not a fixed count of three API calls.** Normally Planner and Answer each run once while Evaluator runs after each execution round. A legal replan can cause another Evaluator call. The Python Replanner is not a fourth LLM stage.

## 3. Current package layout

```text
src/tricall_harness/
├── __init__.py                 Public package exports
├── engine.py                   Top-level TriCallHarness orchestration
├── py.typed
├── core/
│   ├── models.py               Shared typed data and responses
│   ├── ports.py                LLM/phase protocols
│   ├── errors.py               Typed framework errors
│   ├── context.py              Bounded history, catalog, evidence projection
│   ├── trace.py                Structured execution events
│   └── phase_json.py           Shared strict phase-JSON parsing
├── planner/llm_planner.py      First LLM phase: semantic planning
├── evaluator/llm_evaluator.py Second LLM phase: evidence evaluation
├── answer/llm_answerer.py     Third LLM phase: grounded response
├── control/
│   ├── admission.py            Python plan admission and replanning
│   └── policies.py             Step/replan/retry policies
├── runtime/executor.py        Sequential handler execution
├── capabilities/registry.py  Per-instance capability registration and scope
├── prompts/
│   ├── planner.md              Packaged default phase prompts
│   ├── evaluator.md
│   └── answer.md
└── adapters/
    └── openai_compatible.py  Minimal HTTPS Chat Completions adapter
```

The subpackages also contain `__init__.py` files. The **Domain application lives outside** `src/tricall_harness/`; this library must not import domain-specific implementations.

For full responsibilities, dependency boundaries, and what changed during the directory refactor, see [Architecture](docs/ARCHITECTURE.md).

## 4. Quick start — offline, no API key

Requires Python **3.10+**:

```bash
python -m pip install -e .
python examples/basic_demo.py
python -m unittest discover -s tests -v
```

The offline demo uses simulated weather data and scripted Planner/Evaluator/Answer implementations. It exercises real Python admission, execution, a validated extra step, and Trace generation. **It does not call an LLM and must not be used as evidence of semantic planning accuracy.**

On the Windows development workstation, the modularized layout was reported to pass **26 unit tests** and the offline demo on **2026-11-03**; real-model E2E compatibility has not yet been verified.

## 5. Use a real model with registered domain capabilities

The existing package-level API remains simple despite the internal file reorganization:

```python
import os
from tricall_harness import (
    CapabilityRegistry, PromptAnswerer, PromptEvaluator,
    PromptPlanner, TriCallHarness,
)
from tricall_harness.adapters import OpenAICompatibleChatModel


def get_demo_inventory(product: str) -> dict:
    # Fixed, simulated data; replace with your own trusted read-only handler.
    return {"product": product, "stock": 12, "unit": "pcs"}


registry = CapabilityRegistry()
registry.register_tool(
    "get_demo_inventory", get_demo_inventory,
    description="Return simulated inventory for a product. Argument: product (string).",
)

model = OpenAICompatibleChatModel(
    base_url=os.environ["TRICALL_BASE_URL"],
    model=os.environ["TRICALL_MODEL"],
    api_key=os.environ["TRICALL_API_KEY"],
)
harness = TriCallHarness(
    planner=PromptPlanner(model),
    evaluator=PromptEvaluator(model),
    answerer=PromptAnswerer(model),
    registry=registry,
)
result = harness.run("How many demo keyboards are in stock?")
print(result.answer)
print(result.stop_reason, result.sufficient)
print(result.usage.total_tokens, result.duration_ms)
```

This example needs a compatible model provider and incurs provider charges. The supplied adapter uses HTTPS Chat Completions and requests JSON-object responses in the planning/evaluation phases; **not all OpenAI-compatible providers implement the same JSON mode or usage fields**. See `examples/live_openai_compatible.py` for the original complete demonstration and `.env.example` for environment variable names. The library does not automatically read `.env` files.

**Domain-specific Skills** are ordinary developer-provided Python functions registered using `register_skill(...)`. Their internal data fetching, calculations, and professional validity checks belong to the domain, not the generic runtime. Use `register_retriever(...)` for retrieval capabilities.

## 6. Default prompts vs. domain prompts

The bundled framework prompts now live in:

- `src/tricall_harness/prompts/planner.md`
- `src/tricall_harness/prompts/evaluator.md`
- `src/tricall_harness/prompts/answer.md`

They are loaded as package resources and included in the distribution. **Moving the prompts into files did not introduce configurable domain-prompt injection.** At present, the default `PromptPlanner`, `PromptEvaluator`, and `PromptAnswerer` use their packaged prompts; advanced users can inject their own phase implementations using the protocols in `core/ports.py`. A convenient, explicit domain-prompt extension interface is planned, not yet implemented.

Framework instructions describe phase responsibilities and response contracts; professional thresholds and algorithms remain owned by the Domain. The default Evaluator does **not** automatically calculate or enforce arbitrary domain freshness thresholds.

## 7. Results, current safeguards, and limits

- `RunResult` exposes `answer`, `sufficient`, `stop_reason`, steps, evaluations, Trace, reported token usage, and duration. An answer string alone does not mean the run succeeded.
- Capabilities must be registered, scope-authorized, and declared read-only to execute in this release. `read_only=True` is a developer assertion **not** a sandbox or security proof.
- Steps execute sequentially; retries are limited to declared read-only capabilities and configured exception types. The runtime cannot forcibly interrupt an arbitrary synchronous handler.
- Current catalog entries use descriptions; a complete planner-visible input JSON Schema is **not yet provided**. Admission checks function signatures when inspectable.
- Context uses deterministic character limits and truncation, not semantic evidence ranking or LLM summarization.
- Default Trace metadata omits raw question/arguments/outputs; `RunResult.to_dict()` includes actual outputs and may contain sensitive business data.
- Production-grade timeout/cancellation, durable recovery, parallel execution, arbitrary write operations, complex multi-agent graphs, and broad empirical quality validation are not shipped in this version.

See [Contracts](docs/CONTRACTS.md) and [Security](SECURITY.md) before registering external services.

## 8. Next development focus

1. Add an **independent, synthetic professional-analysis example** with a real LLM. It should test implicit intent, compound questions, correct capability selection, unsupported requests, and Evaluator decisions on insufficient/stale/conflicting evidence.
2. Use that example to identify concrete improvements in domain-prompt injection, Catalog metadata/input schema, and Evaluator prompting/tests.
3. Evaluate routing quality, evidence coverage, unsupported-answer rate, latency, and provider-reported token cost on reproducible cases.

The example and these evaluations are **planned**, not present functionality. See the [Roadmap](docs/ROADMAP.md).

## 9. Independence and contributing

TriCall is independently developed. **SentimentX is not a dependency, code source, submodule, or release target.** No private business code, strategies, credentials, or data belong in the public repository. Start with [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md), and [SECURITY.md](SECURITY.md) before changes.

The package's `0.1.0a1` is technical packaging metadata; ordinary commits do not require a version bump or GitHub Release. The repository is licensed under [MIT](LICENSE).
