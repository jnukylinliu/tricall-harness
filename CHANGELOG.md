# Changelog

This file tracks meaningful **implemented** TriCall Harness changes. The project name remains **TriCall Harness**; a normal Git commit or documentation update does not require changing the internal package version or creating a GitHub Release.

## Unreleased — Domain integration and install acceptance (2026-11-04)

### Added and implemented

- Added keyword-only Domain Prompt injection to PromptPlanner, PromptEvaluator and PromptAnswerer, preserving the earlier optional positional context parameter.
- Included admitted arguments in StepOutcome and bounded history/input/output evidence for Evaluator.
- Added per-run side-effect opt-in, disabled by default, with consistent scope/effect checks in Catalog, Admission and Runtime. Non-read-only calls do not automatically retry.
- Added the formal Retail Inventory v1 Domain and Excel Agent v0.2, including free-form English tasks, process-local interaction, selected-file permissions and versioned workbook outputs.
- Expanded the current offline suite to 125 tests across nine files.
- Added MANIFEST.in to include the Examples, workbook fixtures and documents required for complete source-distribution testing, while keeping them outside the Core wheel.
- Added docs/INSTALLATION.md and synchronized the root, architecture, contract, development and Example documentation with the current implementation.

### Verification records

- Earlier user-reported Windows full regression: 125 tests passed; the interpreter version was not established by that record.
- Linux / Python 3.12.14: default sdist-to-wheel build, ordinary wheel installation, all 125 tests from the repaired sdist, and independent Retail verification passed.
- Windows / Python 3.10.9: ordinary wheel installation and repository-independent Retail verification/CLI passed. This record covers resources, public imports and a scripted replan; it is not a full 125-test run.
- Historical live-model Retail and Excel observations are documented in their EVALUATION files. They are small functional samples, not accuracy or performance benchmarks.

### Known limits and current decisions

- A free-form Excel formula request once used the wrong input column and Evaluator incorrectly accepted the result. A later fresh-session repeat succeeded without Prompt changes. Both observations remain documented; further Prompt tuning and Core business-quality vetoes are deferred.
- Formula text writing does not provide arbitrary Excel recalculation. Workbook version tracking and conversation history are process-local; completed writes are not rolled back after a later phase failure.
- Three semantic roles are retained. Supplemental proposals may follow new execution evidence; no simple-question bypass was added.
- Core remains synchronous and sequential. Full input schemas, durable recovery, DAG/multi-agent execution and generic transaction/rollback support remain unimplemented.
- The package version remains 0.1.0a1. These entries describe implemented working-tree changes and recorded validation; they do not assert a Git push, release, CI pass or PyPI publication.

## Unreleased — modular source organization (2026-11-03)

### Changed

- Reorganized the implementation under `src/tricall_harness/` into dedicated `core/`, `planner/`, `control/`, `runtime/`, `capabilities/`, `evaluator/`, `answer/`, `prompts/`, and `adapters/` packages.
- Retained `engine.py` as the top-level orchestration module.
- Split the former `phases.py` into three independent LLM phase implementations, plus shared strict JSON parsing in `core/phase_json.py`.
- Moved the built-in Planner, Evaluator, and Answerer **system prompts** into individually packaged `.md` files, loaded via `importlib.resources`.
- Updated internal imports and the package data declaration for Markdown prompts, while preserving tested package-root imports and the adapter exports.
- Updated README files, architecture, contracts, roadmap, and coding-agent instructions to reflect the new source layout and latest confirmed design boundaries.

### Tests and verification

- Added four layout/prompt/import regression checks (`tests/test_refactored_layout.py`) to the previous test suite.
- User-reported Windows verification (2026-11-03): `pip install -e .` succeeded; **26/26 unit tests** passed; offline `basic_demo.py` completed with `stop_reason=sufficient`, two completed steps and 23 Trace events; `planner.md` was readable as a package resource.
- These checks do **not** constitute a successful real-model E2E test, professional-domain benchmark, or release qualification.

### Not added by this refactor

- No new business Skills/Tools or real-domain example.
- No first-class Domain Prompt injection API (the default framework prompts were *moved*, not made configurable).
- No new input JSON Schema contract, forced synchronous Handler cancellation, Graph, Multi-Agent, durable execution, or arbitrary write-action support.
- No changes to the planned Planner → Python admission → Runtime → Evaluator → optional Python Replanner → Answer semantics.

## Initial scaffold — 2026-11-01

- Created an independent Python TriCall Harness core with three LLM phase roles and Python orchestration.
- Added Tool / Skill / Retrieval registration, admission, execution and bounded Python replanning.
- Added typed contracts, bounded Context, Trace, provider-reported token usage, offline and optional live-provider examples, baseline tests and GitHub CI configuration.
- Kept SentimentX private application code, data and dependencies outside the public repository.
