# Changelog

This file tracks meaningful **implemented** TriCall Harness changes. The project name remains **TriCall Harness**; a normal Git commit or documentation update does not require changing the internal package version or creating a GitHub Release.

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
