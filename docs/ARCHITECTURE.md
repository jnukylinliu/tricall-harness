# TriCall Harness — Architecture

> Document baseline: modularized `src/tricall_harness/` layout, 2026-11-03. This document describes implemented behavior separately from design intent and future work.

## 1. Purpose and positioning

TriCall Harness is an independent, reusable Python orchestration core for **predefined, bounded professional-analysis and decision-support agents**. It separates general Harness lifecycle/control from the Domain application that defines supported questions, Tools, Skills, Retrievers, Prompts, data sources, algorithms, measurement standards, and business constraints.

> **Use LLMs for semantic uncertainty, expert-defined domain capabilities for professional intelligence, Python for deterministic execution control, and independent evidence evaluation before the final answer.**

This is a particular arrangement of established Agent Harness mechanisms, not a claim to have invented them. Scope-limited operation does not mean the Domain must be simple: a registered Skill may implement substantial professional analysis internally.

### Fundamental boundaries

1. **LLM Planner** interprets diverse, vague, implicit, and compound language, selects/composes *existing* capabilities in the authorized Catalog, and proposes steps. It does not invent unregistered tools, algorithms, live facts, or trusted step IDs.
2. **Domain** owns professional calculations and rules. It defines what a valid dataset, freshness requirement, analytic method, and justified conclusion mean.
3. **Python admission, Runtime, and Replanner** enforce capability visibility, arguments, execution limits, step IDs, and control flow. Proposed plans are not executable by authority of the LLM alone.
4. **LLM Evaluator** acts *after* execution, with access to actual results and domain-provided quality indicators. It examines usability, freshness, consistency, and sufficiency where evidence makes these visible; optionally it suggests additional already-registered steps. It does not independently define new business rules or prove algorithmic correctness.
5. **LLM Answer** turns executed evidence into a response while preserving uncertainty and incomplete-result boundaries. Fluent wording is not a substitute for evidence.

RAG/retrieval is a possible Domain capability. The intended advantage of LLM semantic planning over purely fixed-rule or similarity-only capability routing is **a hypothesis to test on real tasks**, not a blanket claim that other systems cannot do semantic planning.

## 2. Current top-level execution

```mermaid
flowchart TD
  U[User question + recent history] --> P[Planner: LLM semantic planning]
  C[Authorized capability Catalog] --> P
  P --> V[Python Plan Admission]
  V --> R[Runtime: sequential registered handlers]
  R --> O[StepOutcome + evidence + Trace]
  O --> E[Evaluator: LLM evidence review]
  E --> D{Sufficient?}
  D -->|Yes| A[Answer: LLM grounded response]
  D -->|No, legal new steps| RP[Python Replanner: verify and admit]
  RP --> R
  D -->|No more steps or limit reached| A
  A --> Z[RunResult + Trace]
```

`engine.py` owns the public `TriCallHarness.run()` lifecycle and orchestration. The first admission batch and later Replanner suggestions both use `PythonReplanner.admit(...)` in `control/admission.py`. Runtime executes only admitted steps.

The name **TriCall** refers to the three primary semantic roles—Planner, Evaluator, Answer—not a promise of exactly three API requests. By default `max_replans=3` permits up to three additional execution rounds after the initial one; an Evaluator may therefore be called up to four times. A typical run with no extra rounds has one call to each of the three phases, although injected implementations may not make network calls at all.

### What happens in a run

1. The `engine` builds an `AgentRequest` and asks the per-instance Registry for capabilities visible in this run's `allowed_scopes` (plus `public`).
2. The Planner receives the question, bounded recent history, and authorized Catalog descriptions; it returns `StepProposal[]` without trusted IDs.
3. Python admission resolves each proposed `(kind, name)`, validates allowed scope, read-only declaration, JSON-compatible arguments, inspectable handler signature, duplicate identity, and budgets. It assigns `step_0001`, etc.
4. The Runtime invokes registered Python handlers sequentially and records a `StepOutcome` containing a `completed` or `failed` status, attempts, elapsed time, output or error type.
5. The Evaluator sees the actual evidence and Catalog, then returns `Evaluation(sufficient, reason, additional_steps)`.
6. If insufficient evidence can be complemented through legal new proposals, the Python Replanner admits them and another execution/evaluation round begins.
7. Otherwise the engine stops with a specific `stop_reason`. The Answer stage still runs and is expected to explain any evidence gap.
8. The engine returns `RunResult` (answer, run status, steps, evaluations, Trace, reported Token Usage, elapsed time).

**An answer was generated** does not imply **the task was satisfactorily answered**: inspect `result.sufficient` and `result.stop_reason`.

## 3. Modular package map (implemented)

```text
src/tricall_harness/
├── __init__.py                 Public exports (keep stable)
├── engine.py                   Top-level orchestration; intentionally remains at root
├── py.typed
├── core/
│   ├── __init__.py
│   ├── models.py               AgentRequest, StepProposal, PlanStep, StepOutcome,
│   │                           Evaluation, RunResult, TokenUsage, etc.
│   ├── ports.py                ChatModel + Planner/Evaluator/Answerer protocols
│   ├── errors.py               Framework exception classes
│   ├── context.py              CompactContextBuilder and limits
│   ├── trace.py                TraceRecorder
│   └── phase_json.py           Strict JSON object/step parsing shared by phases
├── planner/
│   ├── __init__.py
│   └── llm_planner.py          PromptPlanner
├── evaluator/
│   ├── __init__.py
│   └── llm_evaluator.py        PromptEvaluator
├── answer/
│   ├── __init__.py
│   └── llm_answerer.py         PromptAnswerer
├── control/
│   ├── __init__.py
│   ├── admission.py            PythonReplanner (admission and additional steps)
│   └── policies.py             HarnessConfig, RetryPolicy
├── runtime/
│   ├── __init__.py
│   └── executor.py             RuntimeExecutor
├── capabilities/
│   ├── __init__.py
│   └── registry.py             CapabilityRegistry
├── prompts/
│   ├── __init__.py             load_prompt(phase)
│   ├── planner.md
│   ├── evaluator.md
│   └── answer.md
└── adapters/
    ├── __init__.py
    └── openai_compatible.py    Optional HTTPS Chat Completions adapter
```

### Why these directories exist

| Layer | Responsibility | Must not take over |
| --- | --- | --- |
| `engine.py` | Compose the full run and decide next control transition | Domain algorithms or hand-authored LLM routing |
| `core/` | Cross-cutting typed contracts, interfaces, Context, Trace, errors and parsing | Provider SDK dependencies, business logic |
| `planner/` | First LLM semantic planning phase | Python authorization, tool execution |
| `control/` | Deterministic admission, Python Replanner, execution policies | Inventing Domain skills or semantic judgments |
| `runtime/` | Run admitted Handler calls and wrap actual outcomes | Authoring plans or professional algorithms |
| `capabilities/` | Register trusted capabilities and expose allowed Catalog | Owning concrete Domain handler implementations |
| `evaluator/` | Independently assess the adequacy of executed evidence | Replacing Domain validation or creating new metrics |
| `answer/` | Generate a response from actual evidence and stop reason | Claiming unexecuted facts as established |
| `prompts/` | Package default three-phase instruction templates | Becoming a business rule engine |
| `adapters/` | Connect a model provider to the common ChatModel protocol | Domain analysis or Harness control decisions |

All these folders are **part of the reusable Harness package**. The distinction is about responsibilities, not separate products or independently deployable services.

## 4. Python dependencies and public API

Applications should normally import from the package root rather than from internal file paths:

```python
from tricall_harness import (
    TriCallHarness, CapabilityRegistry, PromptPlanner,
    PromptEvaluator, PromptAnswerer, HarnessConfig, RetryPolicy,
)
from tricall_harness.adapters import OpenAICompatibleChatModel
```

The modular refactor preserved the tested package-root exports and the adapter exports. The previous direct internal paths such as `tricall_harness.phases`, `tricall_harness.registry`, or `tricall_harness.runtime` **are not promised as compatibility entry points** after reorganization.

`core/ports.py` declares the `ChatModel`, `Planner`, `Evaluator`, and `Answerer` protocols; the shared `ModelCompletion` type lives in `core/models.py`. The provider implementation in `adapters/openai_compatible.py` is optional and sits outside the domain-independent phase protocols.

**Design direction:** a domain application depends on the public core and supplies its own handlers and (if needed) phases; core modules do not import the application. This is a dependency direction, not a plugin discovery mechanism.

## 5. Default LLM phase prompts (implemented vs planned)

The former single `phases.py` was split into `planner/llm_planner.py`, `evaluator/llm_evaluator.py`, `answer/llm_answerer.py`, and shared parsing in `core/phase_json.py`.

Default system prompts are now separate resources:

- `prompts/planner.md`
- `prompts/evaluator.md`
- `prompts/answer.md`

`prompts/load_prompt()` reads them via `importlib.resources`, and `pyproject.toml` includes `prompts/*.md` as package data. In the refactor, prompt text was preserved rather than behaviorally redesigned. The bundled prompts can be loaded from an installed wheel as well as a local source tree.

**Not implemented yet:** a first-class constructor option for injecting Domain Planner/Evaluator/Answer prompts into the three default phase classes. For now, applications can supply custom phase implementations through the existing protocols. A future injection interface should keep framework-level response contracts separate from domain instruction content, with Python—not prompt wording—as the enforcement boundary for admissible actions.

The current default Evaluator prompt asks whether executed evidence is sufficient. The broader objective of freshness, plausibility, and consistency review is **design intent** and needs domain evidence, improved prompting where appropriate, and real-model evaluations. The Harness does not automatically impose universal professional thresholds.

## 6. Core and Domain separation

```text
Third-party application / CLI / backend
    ├── Domain Tools and Skills: trusted functions, calculations, quality checks
    ├── Domain Retrievers and data sources
    ├── Domain problem boundaries and professional prompts
    └── Domain tests / analysis benchmarks
                  │ register / inject
                  ▼
        tricall_harness public API
                  │
                  ├── Python orchestration + control + execution
                  └── Optional LLM model adapters
```

A **Skill is atomic at the Harness interface**, not necessarily internally trivial. The developer can perform multiple fetches, calculations, temporal alignment, and checks within one Skill. This does not require TriCall to expose those internal dependencies as a Graph/DAG.

If a question falls outside the supported registered Domain, the model must not create a new Tool/Skill, invent a professional method, or claim unsupported real-time facts. Such failures can inform offline developer improvements. **RAG remains available through registered Retrievers**; it is not the same thing as Python capability routing.

This repository is independent of the private SentimentX application. Do not import or copy its private code, model prompts, algorithms, secrets, data or Git history into TriCall's public core.

## 7. Context, state, Trace, and safety assumptions

- `CompactContextBuilder` limits recent history, Catalog descriptions and outcome excerpts by deterministic character budgets; it marks truncation and omits older evidence when necessary. It performs **neither semantic summarization nor evidence-quality ranking**.
- Trace records structured lifecycle/status events and timings, omitting raw question, arguments and outputs by default. `RunResult.to_dict()` includes raw outputs and requires sensitivity review before logging or publishing.
- Only registered, scope-visible, developer-declared `read_only=True` capabilities may execute. Scope is a local allowlist filter, **not** an identity or tenant authentication service.
- `read_only=True` is the developer's assertion, **not** sandbox enforcement. Trusted Python Handlers execute with host-process privileges.
- The Runtime is synchronous/sequential. It cannot force-cancel arbitrary blocking Handler code. Provider HTTP timeouts do not automatically constrain other Tools.
- Retries are bounded and apply to configured exceptions on declared read-only handlers. Exact `(kind, name, arguments)` proposals are deduplicated; refreshing an already-invoked read with identical arguments is **not supported as a distinct action** in the current contract.
- JSON structures are checked at model phase boundaries; Planner's tool arguments are not yet validated using a complete user-declared JSON Schema.

See [Contracts](CONTRACTS.md) for precise typed payloads, stop reasons, and behavior.

## 8. Verification status and next validation

**Verified in the user-reported Windows run (2026-11-03):** editable package installation, 26 unit tests, offline two-step replan demo, and reading `prompts/planner.md` as a package resource. The modular refactor was intended to preserve execution behavior.

**Not established:** actual LLM end-to-end compatibility, professional evidence evaluation accuracy, multi-domain portability at scale, performance advantages, hard cancellation for arbitrary Handlers, or production-grade security.

Next, implement a **synthetic professional-analysis example** outside the core and use real LLMs to test implicit/compound intent, capability selection, out-of-scope requests, and Evaluator behavior with valid, stale, missing, or inconsistent evidence. Use failures to drive targeted improvements to prompts, Catalog/schema, and tests—not premature additions of Graph, Multi-Agent, or a mandatory separate business-rule engine.

## 9. Deferred architectural work

Durable checkpoints, distributed queues, forced DAG, arbitrary write-action systems, complex parallel scheduling, persistent workers and hosted observability UI are **not prerequisites** for the current professional analysis use cases. Extend only when supported by concrete usage and tests.
