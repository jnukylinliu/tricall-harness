# TriCall Harness — Development Instructions

These instructions apply to coding assistants and contributors working on this independent repository. Read the actual files and contracts; the project has progressed beyond the initial read-only scaffold.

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
| `examples/retail_inventory/` | Retail v1, fixed synthetic data and Domain rules |
| `examples/excel_agent/` | Excel v0.2, English tasks, authorized files and process-local interaction |
| `tests/` | Nine files containing the current 125 offline tests |
| `docs/` | Architecture, contracts, installation, roadmap and repository guidance |
| `MANIFEST.in` | Include Examples, fixtures and tests in source distributions |

The term “Core” in design discussion usually refers to the whole `tricall_harness` package. Its `core/` directory is one shared-infrastructure subpackage. Do not restore the former flat modules or move `engine.py` under `core/`. Preserve the package-root and adapter public imports.

Third-party applications may live in their own repositories. `examples/` is a demonstration location, not an installation or application-layout requirement.

## 3. Responsibility boundaries

1. Preserve Planner → Python admission → Runtime → Evaluator → optional Python admission/Runtime/Evaluator rounds → Answer.
2. Retain all three semantic roles in the current implementation. There is no simple-question bypass. Normally completed runs call Planner and Answer once; Evaluator may run repeatedly. Phase failures can interrupt the run.
3. Planner interprets intent and proposes existing authorized capabilities. Python allocates trusted step IDs and decides which proposals may execute.
4. Evaluator assesses actual evidence under Domain instructions, including visible input arguments, history and outcomes. It may propose registered follow-up steps after learning new information; follow-up execution does not necessarily mean the first plan was wrong.
5. Python Replanner performs admission, deduplication and budget control. It does not call an additional planning model or invent business methods.
6. Domain authors define calculations, freshness criteria, professional standards, file permissions and completion requirements. Do not add a Core business-quality veto or universal Evidence Validator to replace the Domain-constrained Evaluator.
7. Runtime records execution outcomes. `status="completed"` means the handler returned a JSON-compatible result; the result may still report a Domain failure or partial success.
8. Answer uses executed evidence and stop state. `RunResult.sufficient` describes the evaluator-driven stopping outcome, not a correctness proof.
9. Keep the standard-library-only Core and the no-API-key offline path. Excel dependencies belong to the Example.

## 4. Prompts, history and effects: implemented contracts

- `PromptPlanner`, `PromptEvaluator` and `PromptAnswerer` accept `domain_prompt=...`. This keyword-only option preserves the earlier optional positional `context` argument.
- Framework prompts remain packaged Markdown resources. Domain prompts specialize professional scope and evaluation rules; they do not override Python permissions or phase response contracts.
- `StepOutcome.arguments` records admitted step inputs. Evaluator receives bounded history and actual input/output evidence.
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

The current records distinguish:

- An earlier user-reported Windows run: all 125 tests passed; its interpreter version was not established by that record.
- Linux / Python 3.12.14: sdist-to-wheel build, ordinary install, all 125 tests from the repaired sdist, and independent Retail verification passed.
- Windows / Python 3.10.9: ordinary wheel installation and independent Retail verification/CLI passed. This was not a complete 125-test run on that interpreter.
- Historical real-model runs covered several Retail and Excel tasks. They are functional observations, not statistical accuracy measurements.
- A free-form Excel formula task once used the wrong column and Evaluator incorrectly marked it sufficient. A fresh-session repeat without Prompt changes succeeded. Retain both observations. The user has deferred further Excel Prompt tuning and Core changes for this issue.

The next work is documentation/metadata consistency and deliberate preparation of a reviewed Alpha baseline. Package version `0.1.0a1` does not by itself imply a published release or committed working tree.

## 7. Deferred work

Full capability input schemas, explicit same-argument refresh semantics, additional execution fault boundaries, richer context selection and optional concurrency require concrete use cases. Fast paths, durable recovery, DAGs, multi-agent orchestration and distributed infrastructure remain deferred. Avoid adding new abstractions solely to increase the framework's feature count.
