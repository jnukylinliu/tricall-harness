# TriCall Harness — Development Instructions

This file guides coding assistants (including Codex) and contributors who modify the independent **TriCall Harness** repository. Read the actual code and contracts before assuming an earlier file layout or an unimplemented capability exists.

## 1. Project identity and purpose

**TriCall Harness — A boundary-driven approach to AI agent harness design.**

Build a reusable, domain-agnostic Python Harness for **predefined, professional analysis and bounded decision-support agents**. It should be approachable for developers without imposing a low ceiling on Domain task complexity.

Architecture principle:

> **LLMs handle semantic uncertainty; Domain experts define professional intelligence; Python controls deterministic execution; an independent Evaluator reviews actual evidence before Answer.**

Do not claim TriCall invented Agent Harness or prove that LLM planning outperforms all RAG approaches. Do not confuse semantic routing with retrieval evidence collection. Claims of quality, cost, or latency advantages require real, reproducible evaluation.

This is an independent public project—not an extracted copy of **SentimentX**. Never import, copy, depend on, or publish SentimentX private code, data, prompts, business strategies, credentials, system configurations, or Git history.

## 2. Current module organization

Use the **modularized** layout; do not recreate old top-level files such as `phases.py`, `registry.py`, `replanner.py`, `runtime.py`, `models.py`, or `context.py` beneath the package root.

| Directory/file | Responsibility |
| --- | --- |
| `src/tricall_harness/engine.py` | Top-level lifecycle, phase orchestration and stopping decisions; stays at package root |
| `src/tricall_harness/core/` | Shared models, ports, errors, bounded Context, Trace and phase JSON parsing |
| `src/tricall_harness/planner/` | First LLM semantic Planner |
| `src/tricall_harness/evaluator/` | Second LLM post-execution evidence Evaluator |
| `src/tricall_harness/answer/` | Third LLM grounded Answerer |
| `src/tricall_harness/control/` | Python admission/Replanner and policies |
| `src/tricall_harness/runtime/` | Sequential execution of admitted handlers |
| `src/tricall_harness/capabilities/` | Per-instance Registry, allowed Catalog, Scope filtering |
| `src/tricall_harness/prompts/` | Packaged default `planner.md`, `evaluator.md`, `answer.md` and loader |
| `src/tricall_harness/adapters/` | Optional model-provider adapters |
| `examples/` | Domain demonstrations with simulated or explicitly authorized data |
| `tests/` | Offline regressions and structural/package behavior tests |
| `docs/` | Architecture, contracts, roadmap and setup instructions |

Keep the public package-root imports (`from tricall_harness import ...`) and tested adapter exports stable. Moving an internal module is **not** permission to change API semantics. Prefer adding the smallest necessary change to the correct existing component over creating decorative empty packages.

## 3. Non-negotiable responsibility boundaries

1. Preserve **Planner (LLM) → Plan Admission (Python) → Runtime (Python) → Evaluator (LLM) → [legal Replanner (Python) → Runtime → Evaluator] → Answer (LLM)**.
2. The three semantic roles do **not** imply exactly three API calls. Evaluator may run again after legal supplemental execution; Replanner is Python, not a fourth LLM stage.
3. **Planner** interprets diverse/compound user intent and selects or combines **existing authorized** capabilities. It must not execute, create new Tool/Skill/Retriever implementations, invent Domain algorithms, assign trusted IDs, or fabricate live facts.
4. **Plan Admission / Python Replanner** validates registration, allowed Scope, `read_only`, signature/arguments where inspectable, deduplication and budgets. Python assigns `step_id`. Replanner may only admit new lawful proposals and must not become an open-ended LLM planning loop.
5. **Runtime** executes only admitted steps, handles failures and bounded retry, and records actual StepOutcome. Never make it a semantic router or Domain calculation engine.
6. **Domain Tools/Skills** own professional calculations, data standards, time windows, quality gates and professional rules. A Skill may encapsulate internal complexity while remaining atomic at its Harness interface; do not force Domain internals into a mandatory Graph.
7. **Evaluator** reviews executed evidence and sufficiency, including visible freshness/consistency/quality constraints when Domain returns them. It does not invent professional thresholds or prove hidden algorithms. Missing-step recovery is optional, not its only value.
8. **Answerer** must ground conclusions in actual execution and clearly report missing/insufficient evidence. An answer string does not imply `result.sufficient`.
9. Scope is a local allowlist and `read_only=True` is a developer assertion—not a security sandbox, user authentication, or guarantee against side effects.
10. Maintain the minimal no-API-key offline path. Do not introduce Django, Redis, SQLite, private APIs, proprietary Domain code, or provider SDKs as mandatory Core dependencies.

## 4. Prompt management

Default prompts live in `src/tricall_harness/prompts/{planner,evaluator,answer}.md` and are read using `importlib.resources` via the package loader. The `.md` files are package data, so preserve packaging in `pyproject.toml` and keep tests for resource availability from an installed distribution.

- Do not move long system Prompt text back into Python phase implementations.
- Do not silently change domain-independent role instructions while performing structural refactors.
- Keep each Prompt's JSON contract consistent with `core/phase_json.py`, `core/models.py`, and `docs/CONTRACTS.md`.
- Distinguish **Framework Prompt** (stage duties and output contract) from **Domain Prompt** (supported professional questions and quality rules).
- Default constructors do **not yet** offer a first-class Domain Prompt injection parameter. Custom phases may be injected via `core/ports.py`; a convenient injection API is planned, **not currently implemented**.
- Do not treat Prompt wording as a security boundary; Python must enforce executable permissions and argument admission.

## 5. Workflow for all changes

1. Review the user's actual project files, `git status`, `docs/ARCHITECTURE.md`, `docs/CONTRACTS.md`, and the relevant source/tests before changing behavior.
2. Separate **implemented facts** from **design decisions**, **planned APIs**, and **unverified hypotheses**. Do not write planned work into READMEs as shipped functionality.
3. Plan first, then make one focused, testable change. Avoid unrelated reformatting, major redesigns, or Graph/Multi-Agent abstractions without evidence.
4. Add/update a regression test for each contract or behavior change. For pure documentation updates, validate links, names, and code examples against the current package.
5. On an installed source checkout run:

   ```bash
   python -m pip install -e .
   python -m unittest discover -s tests -v
   python examples/basic_demo.py
   ```

6. For Prompt/packaging changes additionally check that the three `.md` resources load using `importlib.resources`, including from a built wheel where practicable.
7. Review Git changes before staging. Do not commit `.venv`, `__pycache__`, `.egg-info`, `.env`, tokens, raw production Trace, customer data, or unrelated files.
8. If a change alters architecture, contracts, exposed interfaces, or development priorities, update **README.md**, **README.zh-CN.md**, **docs/ARCHITECTURE.md**, **docs/CONTRACTS.md** if affected, **docs/ROADMAP.md**, **CHANGELOG.md**, and this document as applicable.
9. Do not create or push commits unless explicitly requested; passing tests is not equivalent to a release.

## 6. Current verification and immediate priority

Reported Windows local verification on **2026-11-03**: editable package install, **26 unit tests passed**, offline two-step demonstration, and packaged Planner Prompt loaded. This does **not** establish real-model E2E accuracy or general production readiness.

The next intended milestone is a **self-contained, synthetic professional-analysis Example** using a real LLM, without touching private SentimentX. Cover complex implicit/compound queries, rejected unsupported capability requests, and Evaluator review when Domain evidence is stale, missing, conflicting, or insufficient. Use test failures to guide later Prompt injection, Catalog/schema improvements and quality evaluations.

## 7. Deferred or excluded by default

Do not add durable checkpoints, automatic Skill invention, arbitrary file or account modifications, trading/payment/messaging actions, distributed workers, broad Graph/DAG execution, complex parallel scheduling, hosted monitoring services, or a mandatory Core-level professional rules engine simply to enlarge the architecture. Only reconsider such features with a concrete use case, explicit safety/authorization contract and tests.
