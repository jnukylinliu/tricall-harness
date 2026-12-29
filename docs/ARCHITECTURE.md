# TriCall Harness — Architecture

TriCall separates model decisions from the Python code that authorizes and executes calls. This [reference implementation](CONTRACTS.md) lets an application supply the model, capabilities, business rules and access policy.

## 1. Three questions

| Phase | Question | Output |
| --- | --- | --- |
| Planner | Which authorized capabilities can run with the inputs known so far? | Initial proposals |
| Evaluator | Do the actual results support every requested part? | A decision, a reason and any necessary follow-up proposals |
| Answer | What can the evidence support, and what remains unknown? | A user-facing answer |

The default `Agent` uses the same model for all three roles. Each role has its own prompt and inputs. A simple request still goes through all three roles, even when the plan is empty. Each additional execution round brings another review.

In this project, **Domain** means the application code and instructions that define the task. A Skill can read several sources, validate data and run a professional calculation behind one registered interface. The application decides what counts as usable evidence.

## 2. Execution lifecycle

The diagram shows one run with enough budget to reach Answer.

```mermaid
flowchart TD
    P["Planner"] --> C["Python admission"]
    C --> R["Runtime"]
    R --> E["Evaluator"]
    E -->|New proposals| D["Python admission"]
    D -->|Accepted| R
    D -->|None accepted| A["Answer"]
    E -->|Sufficient or no proposals| A
```

1. [`TriCallHarness.run()`](../src/tricall_harness/engine.py) builds the authorized catalog from the registry, visible scopes and permission to cause side effects. Planner proposes steps.
2. [Python admission](../src/tricall_harness/control/admission.py) checks access, argument binding, duplicate calls and step budgets. It assigns trusted IDs. Runtime rechecks access before each invocation and records what happened.
3. Evaluator sees the question, bounded history, catalog, round number and evidence accumulated in this run. It can accept the evidence, identify an unresolved gap or request specific calls in `additional_steps`.
4. For follow-up work, `PythonReplanner.admit()` uses the same checks as initial admission without calling another model. Accepted steps run in order. If none qualify, Answer receives the stop reason and the available evidence.

In the [offline demo](../examples/basic_demo.py), the retriever first finds a record key. Only then can Evaluator propose reading that record. The returned values become inputs to a sum. This pattern handles dependencies that the initial plan cannot resolve.

The default `max_replans=3` permits the initial round plus up to three additional rounds. By default Planner and Answer each run once on a normal run. The built-in Planner and Evaluator can optionally accept prose around a single JSON object or make one format correction per invocation. A correction goes through the same validation and budget checks. Registered handlers are never replayed for format correction.

Run budgets can limit model calls, observed tokens and elapsed time. The engine reserves an Answer slot before accepting follow-up work. An interruption preserves completed outcomes and can leave the answer empty. Phase failures raise `PhaseExecutionError`. Neither case rolls back earlier effects. See [Contracts](CONTRACTS.md) for checks and stop precedence.

## 3. Package organization and dependency direction

The reusable framework spans `src/tricall_harness/`. Its `core/` subpackage contains shared infrastructure. The run lifecycle lives in `engine.py` at the package root.

| Location | Owns | Boundary |
| --- | --- | --- |
| `__init__.py` | Public package exports | Applications should prefer these exports |
| `engine.py` | Run lifecycle, rounds, stopping and phase calls | No business routing or Domain imports |
| `core/models.py`, `core/ports.py`, `core/errors.py` | Shared values, phase/model protocols and errors | No concrete Domain algorithms or provider SDK dependency |
| `core/context.py`, `core/trace.py`, `core/phase_json.py` | Bounded context, structured telemetry and phase JSON parsing | No semantic memory service or professional quality engine |
| `exporters/` | Optional JSON file persistence | The host chooses the destination and retention policy |
| `planner/llm_planner.py` | Default semantic planning phase | Proposals do not authorize themselves |
| `control/admission.py`, `control/policies.py` | Admission, Python Replanner, step budgets and retry policy | No new capabilities or business criteria invented by the engine |
| `runtime/executor.py` | Sequential handler invocation and outcomes | No hidden replanning or rollback |
| `capabilities/registry.py` | Explicit registration, Catalog filtering and resolution | Domain handler implementations remain application-owned |
| `evaluator/llm_evaluator.py` | Review after execution | Does not replace Domain algorithms or guarantee their correctness |
| `answer/llm_answerer.py` | Evidence-grounded response generation | Must preserve limitations in the available evidence |
| `prompts/` | Packaged Planner, Evaluator and Answer instructions | Domain instructions specialize these roles |
| `adapters/openai_compatible.py` | Optional provider-neutral model connection | No Domain or Harness control decisions |

Start with [`Agent`](CONTRACTS.md#standard-agent) for standard phases. To supply different models or custom phase implementations, construct `TriCallHarness` directly. Both use the same run loop. The application registers capabilities explicitly. Core never imports an example or scans application modules.

## 4. Framework prompts and Domain specialization

The wheel includes the [framework prompts](../src/tricall_harness/prompts/) and `py.typed`. The default phase classes load their prompts with `importlib.resources`. For each call, `Agent` combines the following instructions in order.

1. The framework role and response contract.
2. When application text is present, a reminder about the phase role, response contract, catalog and Python permissions.
3. Shared `domain_prompt` text followed by the relevant `planner_prompt`, `evaluator_prompt` or `answer_prompt`.
4. On an optional format retry, a fixed correction hint.

The user message contains the request and the context selected for that phase. Planner sees the catalog. Evaluator also sees execution evidence. Answer receives evidence, the stop reason and the last review explanation. The [phase contracts](CONTRACTS.md#2-phase-ports-prompts-and-model-adapter) describe the inputs to custom implementations.

Only Python can authorize a call. A model can still misread a result or accept incomplete evidence. The application defines the business criteria used in the review.

## 5. Authority and side effects

The run API defaults to `allow_side_effects=False`. A handler declared `read_only=False` becomes eligible only when the host passes `allow_side_effects=True` and its Scope is visible. `public` is an implicitly visible local Scope in every run; a public write capability still requires the side-effect opt-in. Non-public scopes require entries in `allowed_scopes`.

The same policy applies at three points:

| Gate | Effect |
| --- | --- |
| Catalog construction | Only eligible capabilities are exposed to the model |
| Plan admission | Unauthorized proposals cannot become admitted steps |
| Runtime resolution | Access is checked again immediately before invocation |

Handlers run with host-process privileges. The host supplies identity checks, consent and resource permissions. It must declare `read_only` accurately.

Runtime limits retries to declared read-only calls and configured exception classes. A handler can write before it raises an error. Later failures leave earlier changes in place. Applications should provide receipts and any required rollback or recovery. See [Security](../SECURITY.md).

## 6. Context, results and observation

`history` is an explicit sequence of `ChatMessage` values supplied by the host. The framework does not persist chat history or restore sessions. Each `run()` creates new execution state, step IDs and duplicate tracking. A Domain may separately maintain state such as workbook revisions across runs.

The built-in phases use `CompactContextBuilder` with shared or phase-specific character limits. Domain callbacks can summarize a copy of an output for model consumption. The optional whole-prompt cap shortens context while retaining the task and structured metadata. A phase fails before dispatch if required content cannot fit. Each phase records the limits reached in `context_warnings`.

Admission snapshots the requested arguments. Runtime passes a fresh copy to each attempt and records the original input in `StepOutcome.arguments`. A completed call may still return `ok=false` or `partial_success`. Evaluator interprets the evidence under Domain rules.

`RunResult.sufficient` is true exactly when the final `stop_reason` is `sufficient`. It records the engine's stopping decision based on Evaluator, not a guarantee that every step succeeded or every business assertion is correct. Normal insufficient runs can still contain an answer. Phase exceptions can prevent a result entirely.

The engine collects `result.metrics` independently of trace retention. The report separates stage times, model calls, per-round token counts and optional export time. Phase failures retain partial metrics. [Trace levels](OBSERVABILITY.md) control the timeline and structured trace before storage or export. `full` preserves mutable evidence as separate snapshots. `standard` retains execution metadata, `minimal` retains selected events and `off` skips both traces. Each level gives the phases and the host the same business evidence.

## 7. Existing Domain examples

| Domain | Current purpose and boundaries | Details |
| --- | --- | --- |
| Retail Inventory | Three read-only tools and one risk Skill over frozen fictional data. The example scores initial and final evidence and can generate a separate answer from the initial results. These comparisons stay outside Core. | [README](../examples/retail_inventory/README.md), [paired evaluation](../examples/retail_inventory/EVALUATION.md) |
| Excel Agent v0.2 | Five read tools and two write Skills for bounded `.xlsx` work; host-selected files, explicit write permission, saved revisions and multi-turn history | [README](../examples/excel_agent/README.md), [evaluation notes](../examples/excel_agent/EVALUATION.md) |

In the Excel CLI, `--files` fixes the selected workbooks and `--allow-write` grants write access throughout the session. The application keeps workbook versions and recent conversation history across runs. A saved formula can refer to the wrong column and may lack a cached numeric result. The [evaluation record](../examples/excel_agent/EVALUATION.md) documents both a mistaken approval and a successful fresh-session retest.

## 8. Extension policy

Keep domain calculations and resource permissions in the application. Prefer existing extension points such as Retrievers for search, Skills for workflows, context summaries for large results and custom phases for model-specific behavior. Add a framework contract only when a concrete use case requires one. See the [roadmap](ROADMAP.md) for proposed work.
