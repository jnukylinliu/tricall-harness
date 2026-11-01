# TriCall Harness — Development Instructions

This file is for coding assistants and contributors working in this independent repository.

## Project purpose

**TriCall Harness — A boundary-based Harness philosophy.** Build a small, domain-agnostic Python Harness with explicit boundaries between LLM reasoning and deterministic execution.

This is a **new project**, separate from SentimentX. Do not import, copy, depend upon or publish SentimentX code, prompts, market strategies, data or Git history.

## Non-negotiable architecture rules

1. Keep **Planner (LLM) → Python plan admission → RuntimeLoop (Python) → Evaluator (LLM) → optional Replanner (Python) → Answer (LLM)**.
2. **Python assigns `step_id`**; no model may directly control trusted IDs or run arbitrary, unregistered capabilities.
3. **Replanner is Python**, not a fourth fixed LLM phase, and runs only after a full execution round and evaluator decision. Do not add a step-level LLM replan loop.
4. LLMs handle semantic decisions. Python handles authorization, arguments, state, execution, retries, deduplication, budgets and trace metadata.
5. Tool/Skill/Retriever registrations must remain **app-provided and per-instance**; never import domain tools into the core.
6. Preserve a **minimal Python-only execution path** with no API key, database, network, worker or extra runtime dependencies.
7. Every side-effecting capability must be blocked by default until an explicit authorization/approval contract exists. Developer-declared read-only is not a sandbox.
8. Runtime evidence must be clearly separated from model-authored plans and speculation.
9. Do not promise exact three model calls: Evaluator can run again after a validated Python replan.

## Workflow

- Before modifications, read `docs/ARCHITECTURE.md`, `docs/CONTRACTS.md` and the relevant module.
- Favor small, testable changes; do not add empty layers simply to look like a full-featured framework.
- Add a regression test for every boundary change or bug fix.
- Run `python -m unittest discover -s tests -v` and `python examples/basic_demo.py`.
- Keep secrets, raw production logs and confidential data out of tests and Trace events.
- Prefer Python standard library for the core. If adding a provider SDK, keep it optional and isolate it under `adapters/`.
- Documentation must distinguish implemented behavior from planned features.

## Deferred features

Durable checkpoints, Graph/DAG execution, multi-agent handoffs, distributed workers, complex parallel scheduling, hosted observability UI and business-specific algorithms are not current requirements. Do not introduce them as prerequisites to straightforward fixes.
