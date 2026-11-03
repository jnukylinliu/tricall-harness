# TriCall Harness — Development Roadmap

> Planning baseline: 2026-11-03. This is a sequence of proposed engineering work, **not** a release promise. Implementation facts, approved design principles, and unverified hypotheses are distinguished below.

## Project objective

Provide a reusable, domain-agnostic Python Harness for developers who already know **which professional problems their applications should solve and how their Domain Tools/Skills work**. TriCall places LLM reasoning in semantic planning, post-execution evidence assessment, and final language generation; Python retains deterministic execution control.

The goal is not a fixed number of model calls, generalized autonomous actions, or the largest possible graph of abstractions. Complex Domain analysis must remain possible without continuously expanding the Harness core.

## A. Implemented foundation (as of the modular refactor)

- [x] Independent Python package `tricall-harness`, Python 3.10+, without SentimentX or business-service dependencies.
- [x] Public `TriCallHarness` Engine and injectable Planner, Evaluator, Answerer protocols.
- [x] LLM-first default `PromptPlanner`, post-execution `PromptEvaluator`, evidence-grounded `PromptAnswerer`.
- [x] Python admission / Replanner, assigned step IDs, allowed Scope Catalog, signature checks where inspectable, duplication rejection and step budgets.
- [x] Sequential read-only Runtime, restricted retry and error-type reporting.
- [x] Per-instance Tool / Skill / Retriever registration.
- [x] Deterministic bounded Context, structured Trace, optional provider-reported Token Usage.
- [x] Modularized source tree: `core/`, `planner/`, `control/`, `runtime/`, `capabilities/`, `evaluator/`, `answer/`, `prompts/`, `adapters/`, with orchestration in root `engine.py`.
- [x] Planner/Evaluator/Answer default system prompts split into packaged `.md` resources and loaded using `importlib.resources`.
- [x] Existing scripted offline demo, optional minimal live-model demo, unit tests and GitHub Actions CI configuration.
- [x] User-reported Windows check on 2026-11-03: editable install, **26/26 unit tests**, offline two-step demo and reading bundled Planner prompt passed.

**Limit of verification:** The 26 tests and offline demo are primarily Core/contract regressions. The scripted demo makes no LLM API calls; the existence of a live demo does not establish a real provider E2E pass. The refactor was validated locally by the user but this document update is not itself a GitHub release or CI run.

## B. Confirmed design principles (not all fully tested or embodied in APIs)

- **Planner first:** Let an LLM interpret ambiguous/compound user requests and choose/combine *existing authorized* capabilities instead of requiring fixed Python routing for every wording. Claims of superior accuracy need comparative measurement.
- **Domain authority:** Professional data standards, calculations, thresholds, freshness definitions and quality criteria belong to Domain Tools/Skills/Prompts—not arbitrary LLM invention.
- **Atomic skill interfaces:** Domain Skills may internally orchestrate complex professional methods without forcing each internal operation into a Harness DAG.
- **Evaluator as post-execution quality insurance:** Evaluate actual evidence availability, freshness, consistency and sufficiency where Domain outputs support it. Missing-step detection is optional, not the sole point of the second LLM phase.
- **Python authority:** Capability membership, read-only/scope constraints, argument admission, execution, retries, budgets, ID allocation, and replanning remain deterministic and auditable.
- **Answer from evidence:** Unsupported, stale, inconsistent, or incomplete evidence must be disclosed, not replaced by model speculation.
- **Core/Domain separation:** A new professional field should be integrated by replacing Domain capabilities/configuration, without rewriting the Engine.

## C. P0 — Make the framework usable and test its central claims

### P0.1 — One executable professional-analysis example (first priority)

- [ ] Add an **independent, synthetic Domain example** outside `src/tricall_harness/` (initial candidate: retail demand/inventory/replenishment analysis).
- [ ] Supply a small number of trusted read-only data Tools and expert-authored analysis Skills with fully reproducible fictitious data.
- [ ] Use the existing public API; do not change the Engine merely to accommodate the example.
- [ ] Support real LLM questions via a configurable compatible provider; disclose that API calls may cost money.
- [ ] Include direct lookups, implicit questions, compound multi-Skill queries, negated requests ("only show raw data"), and out-of-scope questions.
- [ ] Print admitted/rejected steps, execution results, Evaluator `reason`, `sufficient`, answer, stop reason, phase/step timing and available Token Usage.
- [ ] Include cases where Planner selects the correct Skill but executed data is marked stale, missing, contradictory, or unusable by the Domain.
- [ ] Keep the existing offline demo as a deterministic Core regression, not the semantic capability showcase.

**Acceptance criterion:** A third-party developer can read, configure, run, and inspect a meaningful real-model example without editing `engine.py` or the core module implementations. The documented example must distinguish expected outputs from actually measured results.

### P0.2 — Evaluate Planner and Evaluator on reproducible scenarios

- [ ] Build a small, reviewed problem set with expected capability selections and expected evidence-quality decisions.
- [ ] Track tool/skill selection accuracy, required-capability recall, invalid-argument rate, unauthorized proposals, unsupported-answer rate, evidence coverage, evaluator anomaly detection and false positives.
- [ ] Record latency and provider-reported tokens to make quality/cost trade-offs visible.
- [ ] Compare with appropriately scoped baselines (e.g., fixed rules and similarity-only capability matching). Do **not** equate those baselines with all RAG/LLM systems.
- [ ] Review failed cases before changing Core: determine whether cause lies in capability descriptions, Domain Skill behavior, data availability, prompting, model compatibility, or Harness contracts.

### P0.3 — Developer ergonomics informed by the example

- [ ] Offer an explicit, safe way to inject or override **Domain prompts** for Planner/Evaluator/Answerer while preserving framework response contracts and Python admission.
- [ ] Improve capability semantic descriptions and consider planner-visible input JSON Schema with Python as final validator.
- [ ] Improve Evaluator prompting/tests for quality review without adding a mandatory cross-domain `EvidenceRequirements` business-rule layer.
- [ ] Provide a clear Quick Start that separates simple offline mechanics from real-model semantic behavior.
- [ ] Test at least one substantively different professional Domain without changing the Engine to validate the generality claim.

## D. P1 — Reliability and observability after real workloads

- [ ] More informative phase/step Trace fields and compatible versioning for structured records; verify no unintended sensitive content leaks.
- [ ] Reliable timeouts and fault boundaries, including explicit treatment of synchronous Tool cancellation limitations.
- [ ] Explicit distinction between **retrying a failed call** and **refreshing stale data with an identical capability/arguments pair**, while respecting permissions and budgets.
- [ ] Better status/error taxonomy and optional richer states (e.g., `pending`, `skipped`) where the execution model warrants it.
- [ ] Optional, minimal Domain-provided data-quality metadata conventions, rather than duplicating professional thresholds in Core.
- [ ] Reproducible failure injection, cross-Domain regression tests, package-install/wheel resource checks and provider E2E tests.
- [ ] Replaceable Context selection and relevance-aware evidence budgets when real tests justify the complexity.

## E. P2 — Optional, deliberately deferred

- [ ] MCP adapters for registered read-only capabilities, where useful (not a replacement for Runtime contracts).
- [ ] Optional Fast Path and cost-aware LLM invocation based on measured trade-offs.
- [ ] Async or limited parallel execution where required by real I/O workloads.
- [ ] Graph/DAG orchestration, Multi-Agent delegation, durable checkpoints, distributed queues and hosted observability UI **only if justified by a concrete use case**.
- [ ] Arbitrary file modification, transactions, messaging, approval workflows and unrestricted actions are not current target capabilities.

## Working discipline

1. Review current Git status, relevant implementation, `docs/ARCHITECTURE.md` and `docs/CONTRACTS.md` before edits.
2. Prefer **one small, verifiable change** at a time. Preserve public package-root imports and current behavior unless changing a contract intentionally.
3. Add regression tests for boundary or behavior changes; run `python -m unittest discover -s tests -v` and `python examples/basic_demo.py`.
4. Do not copy private SentimentX implementation, prompts, algorithms, secrets, datasets or Git history.
5. Distinguish **implemented**, **designed**, **planned**, and **empirically verified** claims in both READMEs and docs.

A more capable Domain does **not** automatically require a larger Harness core. Let real developer experience and evidence guide the next abstraction.
