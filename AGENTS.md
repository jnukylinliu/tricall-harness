# TriCall Harness — Development Instructions

These instructions apply to coding assistants and contributors. Check the current source and public contracts before making changes.

## 1. Identity and purpose

**A foundational design philosophy for general-purpose Agent Harnesses.**

TriCall defines reusable responsibilities for semantic planning, deterministic execution control, post-execution evidence review, and evidence-grounded answers. The current Python package is a reference implementation. Domain developers supply professional capabilities and rules; approachability does not limit the complexity of those capabilities.

Preserve the separation between the reusable Harness and application-owned Tools, Skills, Retrievers, prompts, data, algorithms, and permissions. A Skill can contain complex internal processing behind a clear public interface.

Do not claim that TriCall invented Agent Harnesses or has demonstrated universal quality, cost, or latency superiority. This repository is independent of the private SentimentX application. Do not import or publish its private code, prompts, data, credentials, configurations, strategies, or Git history.

## 2. Current module organization

| Location | Responsibility |
| --- | --- |
| `src/tricall_harness/engine.py` | Main run lifecycle and orchestration; remains at package root |
| `src/tricall_harness/core/` | Shared models, protocols, errors, Context, Trace and phase JSON parsing |
| `planner/`, `evaluator/`, `answer/` | Three semantic phase implementations |
| `control/` | Python admission/Replanner, budgets and retry policies |
| `runtime/` | Sequential execution and real outcomes |
| `capabilities/` | Registry, authorized Catalog, scope and effect filtering |
| `prompts/` | Packaged framework prompts and composition with Domain instructions |
| `adapters/` | Optional provider adapter |
| `exporters/` | Optional JSON trace persistence |
| `examples/retail_inventory/` | Retail v1, fixed synthetic data, Domain rules and paired evaluation |
| `examples/excel_agent/` | Excel v0.2, English tasks, authorized files and process-local interaction |
| `tests/` | Offline Core and Example regressions |
| `docs/` | Architecture, contracts, installation, roadmap and repository guidance |
| `MANIFEST.in` | Include Examples, fixtures and tests in source distributions |

The term “Core” in design discussion usually refers to the whole `tricall_harness` package. Its `core/` directory is one shared-infrastructure subpackage. Do not restore the former flat modules or move `engine.py` under `core/`. Preserve the package-root and adapter public imports.

The [single-file template](examples/basic_demo.py) is the starting point for new applications. Keep business prompts, data and functions in the application. Use the [independent installation guide](docs/EXTERNAL_TESTING.md) to check that a new project can use the wheel without importing `examples.*`.

## 3. Responsibility boundaries

1. Preserve Planner → Python admission → Runtime → Evaluator → optional Python admission/Runtime/Evaluator rounds → Answer.
2. Keep all three semantic roles, including for simple questions. Default runs use one Planner and Answer call and one Evaluator per execution round. A phase failure or a configured budget can interrupt the run.
3. Planner interprets intent and proposes existing authorized capabilities. Python allocates trusted step IDs and decides which proposals may execute.
4. Evaluator assesses actual evidence under Domain instructions, including visible input arguments, history and outcomes. It may propose registered follow-up steps after learning new information; follow-up execution does not necessarily mean the first plan was wrong.
5. Python Replanner performs admission, deduplication and budget control. It does not call an additional planning model or invent business methods.
6. Domain authors define calculations, freshness criteria, professional standards, file permissions and completion requirements. Do not add a Core business-quality veto or universal Evidence Validator to replace the Domain-constrained Evaluator.
7. Runtime records execution outcomes. `status="completed"` means the handler returned a JSON-compatible result; the result may still report a Domain failure or partial success.
8. Answer uses executed evidence and stop state. `RunResult.sufficient` describes the evaluator-driven stopping outcome, not a correctness proof.
9. Keep the standard-library-only Core and the no-API-key offline path. Excel dependencies belong to the Example.

## 4. Prompts, history and effects: implemented contracts

- `Agent(model=...)` assembles the default phases and inherits `TriCallHarness.run()`. Its function lists declare public read-only handlers. Use `registry=` instead for scoped handlers and writes. Keep the explicit `TriCallHarness` interface for custom phases.
- `PromptPlanner`, `PromptEvaluator` and `PromptAnswerer` accept `domain_prompt=...`. This keyword-only option preserves the earlier optional positional `context` argument.
- Keep framework prompts as packaged Markdown. Place trusted Domain guidance after the phase and authority reminder. Domain guidance cannot change permissions or response contracts. Test the Planner and Evaluator JSON examples through the real phase parsers. Use examples without invented input values that a model could copy into a live call.
- Admission snapshots nested input arguments. Each attempt gets a fresh copy. Evaluator receives bounded history and actual evidence, including `StepOutcome.arguments`.
- Planner, Evaluator and the built-in HTTP adapter reject duplicate JSON keys and non-finite numbers. The adapter preserves valid usage subtotals and flags incomplete reports.
- Optional JSON wrapper handling and one format retry per built-in Planner or Evaluator invocation preserve strict validation. Corrections count toward call, time and token budgets. Never replay handlers for a format error.
- `CompactContextBuilder` accepts phase limits and pure per-capability output summaries. Preserve complete host results, mark truncated context and fail closed if a summary cannot be produced or required prompt content cannot fit.
- Run limits are opt-in and cooperative. Keep completed receipts when a budget stops execution. A token limit requires complete usage. Check [Contracts](docs/CONTRACTS.md) before changing stop reasons.
- Preserve `result.metrics`, `result.report()` and `PhaseExecutionError.metrics` at all trace levels. `full` is the sensitive compatibility default. `standard` and `minimal` limit retained data. `off` skips events, structured trace and optional export. Trace level never changes evidence sent to phases or returned to the host.
- `TriCallHarness.run(..., allow_side_effects=False)` disables non-read-only capabilities by default. Write handlers must declare `read_only=False`; do not mislabel them to gain access.
- A non-public write capability needs both its exact scope in `allowed_scopes` and `allow_side_effects=True`. `public` remains visible under the existing scope semantics, so use a dedicated scope for application writes.
- Catalog, Admission and Runtime apply the effect gate. Side-effecting calls do not automatically retry. There is no generic rollback, cross-file transaction, identity service or operating-system sandbox.
- Host applications grant permissions. Model output cannot enable the host's write flag or authorize additional files.
- The Excel Domain creates versioned copies and reports saved files, including saves that preceded a later model failure. Formula text writing does not provide arbitrary Excel recalculation.

Use [Contracts](docs/CONTRACTS.md) for exact signatures, JSON payloads, budgets and stopping precedence.

## 5. Workflow

1. Inspect the actual Git state, relevant code, [Architecture](docs/ARCHITECTURE.md) and contracts before behavior changes. User-supplied local modifications are not automatically part of a remote commit.
2. Keep changes focused. Separate implemented behavior, observed verification, known failures and planned work.
3. For code/contract changes, add meaningful regression coverage and run the affected tests. For the complete current suite, use the same interpreter throughout:

   ```bash
   python -m pip install -e .
   python -m pip install -r examples/excel_agent/requirements.txt
   python -m unittest discover -s tests -v
   python examples/basic_demo.py
   ```

4. For documentation-only changes, validate paths, links, signatures and executable examples. Do not claim a new full regression run unless it was executed.
5. For packaging changes, check built wheel resources and source-distribution completeness. Follow [Installation](docs/INSTALLATION.md); Examples stay outside the wheel but are included in the sdist for tests.
6. Keep `excel_workspace/`, virtual environments, caches, generated build output, keys, private workbooks and production traces out of commits. Preserve the existing ignore rules.
7. Update both root READMEs, Architecture, Contracts, Roadmap, Changelog and these instructions when their facts change. Update Example documentation when its verification status changes.
8. Inspect the staged diff before any requested commit. Do not create commits, push, create releases or publish packages unless the user requests that action.

## 6. Current verification and decisions

See [Installation](docs/INSTALLATION.md#7-verified-environments-and-limits) for separate source-checkout and packaging verification results. Keep historical records tied to their original environment.

- Keep historical Retail and Excel observations separate from retests with revised framework prompts. State the model settings and sample size. Score coverage, the Evaluator verdict and the final answer separately.
- Keep Retail scoring, GGUF decoding constraints and optional local dependencies outside Core. The two-call comparison reuses initial execution, including any Planner repair, and generates a separate answer without evaluations. Keep the strict first attempt distinct. Report failures, missing usage and answer quality separately in [Retail evaluation](examples/retail_inventory/EVALUATION.md).
- A free-form Excel formula task once used the wrong column and Evaluator incorrectly marked it sufficient. A fresh-session repeat without Prompt changes succeeded. Retain both observations. The user has deferred further Excel Prompt tuning and Core changes for this issue.

Review the exact Git diff before preparing an Alpha baseline. Package version `0.1.0a1` alone does not identify the tested source or establish a published release.

## 7. Deferred work

Full capability input schemas, explicit same-argument refresh semantics, additional execution fault boundaries, richer context selection and optional concurrency require concrete use cases. Fast paths, durable recovery, DAGs, multi-agent orchestration and distributed infrastructure remain deferred. Avoid adding new abstractions solely to increase the framework's feature count.
