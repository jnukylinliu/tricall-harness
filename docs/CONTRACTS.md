# TriCall Harness — Contracts and Safety Boundaries

> Current implementation after the modular directory refactor. This document defines existing behavior, not proposed advanced features.

## 1. Public interfaces and module locations

Applications should prefer stable package-root imports:

```python
from tricall_harness import (
    TriCallHarness, CapabilityRegistry,
    PromptPlanner, PromptEvaluator, PromptAnswerer,
    HarnessConfig, RetryPolicy,
)
from tricall_harness.adapters import OpenAICompatibleChatModel
```

The public package exports remain available after the refactor. Internal implementation locations have changed:

| Concern | Implementation |
| --- | --- |
| Orchestration | `src/tricall_harness/engine.py` |
| Data types, protocols, errors, context, trace and phase JSON | `src/tricall_harness/core/` |
| Planner / Evaluator / Answerer | `planner/llm_planner.py`, `evaluator/llm_evaluator.py`, `answer/llm_answerer.py` |
| Admission and Replanner / policies | `control/admission.py`, `control/policies.py` |
| Runtime and registry | `runtime/executor.py`, `capabilities/registry.py` |
| Default system prompts | `prompts/planner.md`, `prompts/evaluator.md`, `prompts/answer.md` |
| Optional provider adapter | `adapters/openai_compatible.py` |

Old **internal** paths such as `tricall_harness.phases`, `tricall_harness.runtime` and `tricall_harness.registry` are not guaranteed compatibility interfaces. Changes to Python module placement should not silently change the package-root API or behavioral contracts below.

## 2. Phase ports and model adapter

`core/ports.py` defines three replaceable phase protocols:

| Phase | Method | Required result |
| --- | --- | --- |
| Planner | `plan(request, catalog)` | `Sequence[StepProposal]` or `PhaseResponse[Sequence[StepProposal]]` |
| Evaluator | `evaluate(request, outcomes, catalog, round_index)` | `Evaluation` or `PhaseResponse[Evaluation]` |
| Answerer | `answer(request, outcomes, evaluations, stop_reason)` | `str` or `PhaseResponse[str]` |

`ChatModel.complete(messages, *, json_object=False)` returns a `ModelCompletion` carrying text and optional `TokenUsage`. Default Planner and Evaluator request JSON-object mode from the adapter; Answerer requests plain text. Provider support is not universal.

The default classes load their framework prompts via `tricall_harness.prompts.load_prompt(phase)` from packaged `.md` resources. The refactor **does not** add constructor arguments for Domain Prompt injection. Custom phases can be supplied through the existing protocols. Framework prompt text alone is **not** an authorization or accuracy guarantee.

## 3. `StepProposal` versus `PlanStep`

LLM-authored proposal:

```json
{"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
```

After Python admission:

```text
PlanStep(step_id="step_0001", kind="tool", name="get_record", arguments={"id":"abc"})
```

A model never supplies a trusted step ID. Matching is exact by `(kind, name)` against a scope-authorized Registry. Step arguments must be JSON-compatible, finite, and (where introspection is available) bind against the Handler's Python signature. **A complete per-capability input JSON Schema is not part of the current Catalog contract.**

`StepKind` values are `tool`, `skill`, and `retrieval`. `StepProposal` has exactly `kind`, `name`, and `arguments` in the model phase JSON representation.

## 4. Planner JSON contract

```json
{
  "steps": [
    {"kind":"tool","name":"get_record","arguments":{"id":"abc"}}
  ]
}
```

The root object contains only `steps`; empty arrays are permitted. Every item contains only `kind`, `name`, `arguments`. The Planner is intended to select **existing, authorized** capabilities using semantic judgment; Python still rejects any proposal that is unauthorized, incorrectly parameterized, duplicated, or over budget.

## 5. Evaluator JSON contract and limits

```json
{
  "sufficient": false,
  "reason": "The identifier exists, but required details were not returned.",
  "additional_steps": [
    {"kind":"tool","name":"get_details","arguments":{"id":"abc"}}
  ]
}
```

- `sufficient` must be a JSON boolean; `reason` a string; `additional_steps` an array of valid proposals.
- If `sufficient == true`, `additional_steps` must be empty.
- If insufficient, additional steps may be proposed only from the existing authorized Catalog. Python admission decides whether they can run.
- Evaluator receives actual StepOutcomes, not just a pre-execution plan. Its intended job is independent post-execution evidence review: evidence availability and sufficiency, and—**when Domain-supplied information supports it**—freshness, consistency, and apparent plausibility.
- Domain experts remain responsible for threshold definitions, data-validity rules, algorithms, and the meaning of professional quality states. The present model prompt does not enforce every domain's standards; Evaluator can misjudge. No mandatory generic `EvidenceRequirements` rule engine exists.
- `sufficient=True` is a semantic assessment **not** a proof that hidden Handler algorithms or output facts are correct.

## 6. Admission, execution, and duplicate semantics

`control/admission.py` implements `PythonReplanner.admit(...)` for initial and follow-up proposals:

- Rejects capabilities that are missing, not visible in the run's Scope, or not developer-declared read-only.
- Rejects invalid Handler argument binding where Python can inspect the signature.
- Applies round and total step budgets and assigns step IDs in Python.
- Rejects an already-seen identical `(kind, name, arguments)` proposal. **The current contract does not support a same-arguments freshness refresh after execution** as a distinct plan step.
- Records rejected candidate steps in Trace; no rejected proposal becomes executable.

`runtime/executor.py` executes admitted steps **sequentially**. Current `StepStatus` is only `completed` or `failed`. Runtime returns output for successful steps, or an error type for failed steps. `pending` and `skipped` states are not implemented.

Tool/Skill/Retriever output must be JSON-serializable. Runtime converts exceptions to stable **error class names** without placing raw exception messages in default Trace or LLM evidence. Each step records attempts and elapsed time.

## 7. Retry, budgets, and timeout behavior

Current defaults from `HarnessConfig` and `RetryPolicy`:

```python
HarnessConfig(
    max_replans=3,
    max_steps_per_round=5,
    max_total_steps=15,
    stop_on_failure=False,
    retry=RetryPolicy(
        max_retries=1,
        retry_on=(TimeoutError, ConnectionError),
    ),
)
```

`max_replans=3` allows up to three *additional* rounds, not three total model calls. `max_retries=1` means at most **two attempts** for a qualifying read-only Handler, not one attempt total. `stop_on_failure=False` allows an executed failure to be observed by Evaluator without necessarily ending the entire run immediately.

A synchronous Python Handler **cannot be forcibly interrupted** by the framework. The optional HTTPS ChatModel adapter has a network timeout for its own request, not a global Tool timeout. Real external I/O Handlers should enforce timeouts in their clients or run within an independently controlled execution boundary.

## 8. Stop reasons and result interpretation

| `stop_reason` | Meaning |
| --- | --- |
| `sufficient` | Evaluator judged currently executed evidence sufficient |
| `no_additional_steps` | Evidence insufficient, but Evaluator proposed no more steps |
| `no_executable_steps` | All proposed extra steps were rejected |
| `max_replans` | Additional execution round limit reached |
| `step_budget_exhausted` | Admitted step budget reached |
| `execution_stopped` | Execution failure triggered stop-on-failure policy |

`RunResult` includes `answer`, `stop_reason`, `sufficient`, `steps`, `evaluations`, `trace`, `usage`, and `duration_ms`. `result.sufficient` is true only when `stop_reason == "sufficient"`. The Answer phase still runs for insufficient outcomes and should report limitations. **Nonempty answer text is not success evidence.**

## 9. Context, Trace, errors, and token usage

`CompactContextBuilder` builds bounded representations of recent chat history, authorized Catalog descriptions, and executed outcomes. It is deterministic character-based selection/truncation, **not semantic relevance ranking, LLM memory, or professional validation**. Evidence excerpts may be truncated, and older results can be omitted from the model context when budgets are exceeded.

Default Trace records run/round/phase/step transitions, safe metadata, durations and reported usage. It omits raw questions, raw Tool arguments, result bodies and exception messages by default. However, `RunResult.to_dict()` contains real Tool outputs and must not be published or logged without appropriate handling.

Phase-level malformed JSON and typed contract errors raise `ContractError`, typically wrapped by `PhaseExecutionError` when called through the Engine. The raised phase exception preserves the phase name, run ID and partial Trace. Well-formed but illegal candidate steps are instead rejected by Python admission and recorded in Trace.

Token reporting aggregates provider-supplied phase usage when available, otherwise records zero. It **does not silently estimate** unseen token usage.

## 10. Registry and security assumptions

- `CapabilityRegistry` is per Harness instance and uses explicit registration. Default scope `public` is visible to every run; other scopes require `allowed_scopes`.
- Only `read_only=True` capabilities are exposed/executable in the current release; read-only is a **trusted developer assertion**, not automatic static or runtime side-effect detection.
- The framework is **not a Python sandbox**, multi-tenant authentication system, generalized write-action authorizer, or approval workflow. Registered Handlers execute with host-process privileges.
- User input, retrieved text, and Tool outputs may contain adversarial instructions. The default prompts tell the model to treat them as data; prompt injection cannot be completely prevented through wording alone.
- Keep private credentials, customer data, proprietary business Skills and private application prompts out of public examples and commits.

## 11. Verification status

The modularized project was reported to pass 26 Windows local unit tests, editable installation, offline demo, and bundled prompt reading on **2026-11-03**. These checks establish a tested baseline for the listed contracts; **they do not validate all possible external LLM providers, complex professional tasks, accuracy advantages, or production security**.

See [Architecture](ARCHITECTURE.md) for the design rationale and [Roadmap](ROADMAP.md) for planned improvements.
