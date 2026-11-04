# TriCall Harness — Architecture

**A foundational design philosophy for general-purpose Agent Harnesses.**

> Implementation baseline: the current Python package and two Domain examples, reviewed on 2026-11-04. This document separates the general design philosophy from the capabilities and limits of this implementation.

## 1. Philosophy and current implementation

TriCall assigns different responsibilities to semantic reasoning, professional knowledge, execution control, and evidence review. The philosophy applies to general-purpose Agent Harness design. The current repository supplies a reusable Python implementation with explicit capability registration, bounded execution, three replaceable semantic phases, and application-owned Domains.

> Use LLMs for semantic uncertainty, expert-defined Domain capabilities for professional intelligence, Python for deterministic execution control, and an independent evaluation phase to review executed evidence before the final answer.

The current implementation asks three questions:

| Phase | Question | Responsibility |
| --- | --- | --- |
| Planner | What registered capabilities are needed for this request? | Interpret intent and propose a plan using the authorized Catalog |
| Evaluator | Does the executed evidence adequately support this request? | Review actual inputs, outputs, statuses and Domain quality indicators; propose essential additional steps when needed |
| Answer | What can be communicated from this evidence? | Explain the result, uncertainty and remaining limitations |

These are three responsibilities, not a promise of exactly three model API requests. They may use the same model adapter or different implementations. Independent evaluation means a distinct responsibility after execution; it does not imply a different model or a proof of correctness. Ordinary runs retain all three phases, including when the initial plan contains no executable steps. There is no separate fast path for simple questions.

The Domain defines its supported work, data sources, professional algorithms, quality standards, constraints and prompts. It may be substantial: a Skill can perform multiple reads, calculations, alignment and validation internally while remaining one callable capability at the Harness boundary. The retail analysis and Excel examples demonstrate current uses; they do not set a complexity ceiling on Domains.

LLM planning is intended to handle diverse, implicit and compound language within the available capability boundary. Any advantage over another routing approach must be established by task evidence. This is an arrangement of established Agent Harness mechanisms, not a claim to have invented those mechanisms or proved general superiority.

## 2. Execution lifecycle

The normal, non-exceptional path is:

```mermaid
flowchart TD
  Q["Question and host-provided history"] --> P["Planner"]
  C["Authorized Catalog"] --> P
  P --> D["Python admission / Replanner"]
  D --> R["Sequential Runtime"]
  R --> E["Evaluator"]
  C --> E
  E -->|"Insufficient; new steps within limits"| D
  E -->|"Sufficient or no further execution"| A["Answer"]
  A --> Z["RunResult"]
```

[`engine.py`](../src/tricall_harness/engine.py) owns `TriCallHarness.run()`. It prepares a per-run Catalog using both Scope and the side-effect setting. Planner proposes `StepProposal` objects. Python admission checks registered capability access, argument binding, duplicate identity and budgets, and assigns step IDs. Runtime resolves access again immediately before invoking each handler and records its actual outcome.

Evaluator receives cumulative outcomes from the current run, the request and history, the Catalog, and a zero-based round index. The default prompt implementations receive bounded excerpts of arguments and outputs. If Evaluator requests more work, `PythonReplanner.admit(...)` applies the same deterministic admission rules used for the initial plan. The Replanner itself makes no LLM call.

Additional execution responds to what was learned during execution. It can investigate missing data, a returned identifier, an inconsistency or another evidence gap. It need not indicate that Planner made an avoidable omission. Conversely, a sufficient direct plan need not trigger a replan. The implementation does not add a Python business veto around Evaluator; Domain calculations and quality indicators inform its judgment, while Python enforces execution contracts.

With the default `max_replans=3`, the engine permits the initial execution round and up to three additional rounds. Evaluator can therefore run up to four times. Planner and Answer each run once on a normal completed run. Custom phase implementations can satisfy these ports without making network calls.

Normal stopping conditions lead to Answer, including insufficient-evidence stops. A Planner, Evaluator or Answer failure can instead raise `PhaseExecutionError`; the engine does not promise a fallback answer or `RunResult` after a phase error. Earlier external effects are not rolled back. See [Contracts](CONTRACTS.md) for exact stop precedence and exception behavior.

## 3. Package organization and dependency direction

The reusable framework occupies all of `src/tricall_harness/`. **`core/` is a shared-infrastructure subpackage, not the directory containing the entire framework. `engine.py` intentionally remains at the package root.**

| Location | Owns | Boundary |
| --- | --- | --- |
| `__init__.py` | Public package exports | Applications should prefer these exports |
| `engine.py` | Run lifecycle, rounds, stopping and phase calls | No business routing or Domain imports |
| `core/models.py`, `core/ports.py`, `core/errors.py` | Shared values, phase/model protocols and errors | No concrete Domain algorithms or provider SDK dependency |
| `core/context.py`, `core/trace.py`, `core/phase_json.py` | Bounded context, structured telemetry and phase JSON parsing | No semantic memory service or professional quality engine |
| `planner/llm_planner.py` | Default semantic planning phase | Proposals do not authorize themselves |
| `control/admission.py`, `control/policies.py` | Admission, Python Replanner, step budgets and retry policy | No new capabilities or business criteria invented by the engine |
| `runtime/executor.py` | Sequential handler invocation and outcomes | No hidden replanning or rollback |
| `capabilities/registry.py` | Explicit registration, Catalog filtering and resolution | Domain handler implementations remain application-owned |
| `evaluator/llm_evaluator.py` | Review after execution | Does not replace Domain algorithms or guarantee their correctness |
| `answer/llm_answerer.py` | Evidence-grounded response generation | Must preserve limitations in the available evidence |
| `prompts/` | Packaged Planner, Evaluator and Answer instructions | Domain instructions specialize these roles |
| `adapters/openai_compatible.py` | Optional provider-neutral model connection | No Domain or Harness control decisions |

Applications import the public API, register trusted handlers, and supply model adapters and Domain prompts. Dependencies point from the Domain into the framework. Core modules do not import either example. There is no automatic Domain discovery or plugin loader.

```python
from tricall_harness import (
    TriCallHarness, CapabilityRegistry,
    PromptPlanner, PromptEvaluator, PromptAnswerer,
    CompactContextBuilder, ContextLimits, HarnessConfig, RetryPolicy,
)
from tricall_harness.adapters import ModelCompletion, OpenAICompatibleChatModel
```

Package-root and adapter exports are the supported application entry points. Historical internal module paths are not promised compatibility interfaces. The installed package declares Python `>=3.10` and no third-party runtime dependencies. Domain dependencies, such as the Excel example's `openpyxl`, belong to those applications.

## 4. Framework prompts and Domain specialization

The three framework prompts are UTF-8 package resources: `prompts/planner.md`, `prompts/evaluator.md` and `prompts/answer.md`. [`load_prompt()`](../src/tricall_harness/prompts/__init__.py) reads them through `importlib.resources`; package data includes these files and `py.typed`, so loading does not depend on a source-checkout working directory.

Domain injection is implemented in all three default phase constructors:

```text
PromptPlanner(model, context=None, *, domain_prompt=None)
PromptEvaluator(model, context=None, *, domain_prompt=None)
PromptAnswerer(model, context=None, *, domain_prompt=None)
```

These lines show the signatures. In application calls, pass `domain_prompt=` explicitly. The second positional argument remains the optional context builder, preserving earlier calls such as `PromptPlanner(model, context)`. `domain_prompt` accepts a string or `None`; empty or whitespace-only strings retain the framework prompt alone. Nonempty Domain text is appended with a statement preserving the framework role, response contract, Catalog and Python execution controls.

The Domain can specialize intent, professional standards, interpretation of quality indicators and answer style. It can also supply custom phase implementations through the existing ports. Prompt wording is not the enforcement mechanism for capability access or JSON contracts. Those checks remain in Python.

Evaluator's current framework prompt explicitly asks it to review actual inputs, outputs, statuses and quality indicators. Freshness, consistency and plausibility can be assessed when Domain information makes them observable. There are no universal professional thresholds or mandatory generic `EvidenceRequirements` rule engine, and Evaluator can still misjudge evidence.

## 5. Authority and side effects

The run API defaults to `allow_side_effects=False`. A handler declared `read_only=False` becomes eligible only when the host passes `allow_side_effects=True` and its Scope is visible. `public` is an implicitly visible local Scope in every run; a public write capability still requires the side-effect opt-in. Non-public scopes require entries in `allowed_scopes`.

The same policy applies at three points:

| Gate | Effect |
| --- | --- |
| Catalog construction | Only eligible capabilities are exposed to the model |
| Plan admission | Unauthorized proposals cannot become admitted steps |
| Runtime resolution | Access is checked again immediately before invocation |

This is a local execution boundary. The framework does not identify a user, authenticate a tenant, ask for approval, or provide a filesystem/Python sandbox. Registered handlers execute with host-process privileges, and `read_only` is a trusted developer declaration rather than automatic side-effect detection. An application supplies any user-consent and resource-access policy it needs.

Side-effecting handlers are never automatically retried by Runtime, even for timeout or connection errors. There is no general rollback or batch transaction: a failed handler, a later step failure, or a later model failure can leave already-performed writes in place. The Domain should expose concrete receipts and recovery information when its operation requires them. Read-only retries are bounded and limited to configured exception classes.

## 6. Context, results and observation

`history` is an explicit sequence of `ChatMessage` values supplied by the host. The framework does not persist chat history or restore sessions. Each `run()` creates new execution state, step IDs and duplicate tracking. A Domain may separately maintain state such as workbook revisions across runs.

`CompactContextBuilder` selects recent history and bounds Catalog descriptions, arguments and result excerpts. It uses deterministic character limits, marks truncation, and prioritizes recent completed evidence while retaining failure metadata. This is not semantic summarization, relevance ranking or token-level budgeting. A truncated model context can omit material evidence.

`StepOutcome.arguments` records the admitted inputs alongside output or failure information, allowing Evaluator to review what was actually requested from a handler. `completed` means the handler returned a JSON-serializable result. It does not assert business success: a receipt containing `ok=false` or `partial_success` remains a completed call. Domain success indicators and the actual evidence still need review.

`RunResult.sufficient` is true exactly when the final `stop_reason` is `sufficient`. It records the engine's stopping decision based on Evaluator, not a guarantee that every step succeeded or every business assertion is correct. Normal insufficient runs can still contain an answer. Phase exceptions can prevent a result entirely.

Built-in Trace events record lifecycle transitions, admitted/rejected capabilities, statuses, timings and reported token usage. They omit raw questions, arguments, output bodies and exception messages by default. `RunResult.to_dict()` does include actual arguments and outputs; it is a different disclosure surface from default Trace. Usage totals come from phase/provider reports, with zero when no usage is supplied.

## 7. Existing Domain examples

| Domain | Current purpose and boundaries | Details |
| --- | --- | --- |
| Retail Inventory | Three read-only tools and one professional risk Skill over fictional data with a frozen scenario clock; uses public prompt injection and the normal Evaluator/Replanner loop | [README](../examples/retail_inventory/README.md), [evaluation notes](../examples/retail_inventory/EVALUATION.md) |
| Excel Agent v0.2 | Five read tools and two write Skills for bounded `.xlsx` work; host-selected files, explicit write permission, saved revisions and multi-turn history | [README](../examples/excel_agent/README.md), [evaluation notes](../examples/excel_agent/EVALUATION.md) |

In the Excel CLI, `--files` fixes the allowed workbooks and `--allow-write` authorizes the registered write Skills for the whole interactive process. The model cannot expand that list or enable writes. Domain permissions complement the Core gates. Saved revisions and in-memory history belong to the Domain session; exiting does not provide automatic session restoration. Multi-file work can partially succeed, and later failure does not undo prior saved files.

Formula writing and numeric recalculation are separate capabilities. The Excel Domain can save formula text, but `openpyxl` does not recalculate Excel formula caches. A correctly saved formula is also not proof that the model selected the intended columns. The recorded live formula failure and subsequent separate successful run remain useful evidence of both Evaluator's limits and the value of execution feedback; they do not establish that the original failure or prompts were repaired.

RAG can be supplied through registered Retrievers. Further domain complexity belongs in professional capabilities and application design unless a concrete need requires a new framework contract. Private SentimentX code, prompts, algorithms, credentials, data and Git history remain outside this independent public project.

## 8. Verification evidence and its limits

The verification baseline as of 2026-11-04 is:

| Evidence | What it establishes |
| --- | --- |
| 2026-11-04 Linux acceptance run, Python 3.12.14; final sdist extracted and the existing 125 tests run, all passed with zero skips | The delivered source distribution contains the tested Core and example/test materials |
| 2026-11-04 Linux installation acceptance: final wheel installed normally in a fresh runtime environment; Retail copied outside the repository; `verify_install.py` and CLI `replan` passed | Public imports, framework prompt resources and an independently located Domain work through the installed package |
| Maintainer-reported historical Windows log: complete 125-test pass; interpreter version not verified | A separate historical Windows regression result, with that version limitation |
| 2026-11-04 maintainer-reported Windows acceptance run: Python 3.10.9; ordinary wheel installation, external Retail verification and CLI `replan` passed | Windows 3.10.9 installation and independent integration evidence; not a claim that all 125 tests ran on 3.10.9 |

The source-distribution omission of examples was fixed with `MANIFEST.in`; that packaging acceptance did not change Core, `pyproject.toml` or Domain implementation files. Framework resources ship in the wheel, while example applications remain separately supplied Domain code. See [Installation and independent integration](INSTALLATION.md) for commands, artifact provenance and the limits of that acceptance.

Scripted integration checks validate deterministic wiring and contracts, not natural-language reasoning. Retail and Excel also have recorded live-model observations, including failures; these are bounded examples, not comprehensive provider compatibility, a semantic success rate, a performance comparison or production-security certification. The Python version declaration is broader than the explicitly tested environments above.

## 9. Extension policy

Keep the current three-question lifecycle, explicit Domain ownership and deterministic execution boundary. Additional semantic work should follow actual execution feedback. There is no requirement to insert a generic business veto, bypass Evaluator for simple requests, or move complex Domain algorithms into the engine.

Durable checkpoints, distributed queues, forced DAGs, multi-agent coordination, complex parallel scheduling, persistent workers, a general approval system and hosted observability UI remain outside the current implementation. Add such machinery only when a concrete use case and a testable contract require it. See [Contracts](CONTRACTS.md) for present behavior and [Roadmap](ROADMAP.md) for project direction.
