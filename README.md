# TriCall Harness

**A foundational design philosophy for general-purpose Agent Harnesses.**

[简体中文](README.zh-CN.md) · [Installation](docs/INSTALLATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Contracts](docs/CONTRACTS.md) · [Observability](docs/OBSERVABILITY.md) · [Roadmap](docs/ROADMAP.md) · [Technical Article](https://dev.to/sentimentxai/tricall-harness-separating-llm-planning-execution-control-and-evidence-evaluation-in-python-11p9)

This repository provides a reusable, domain-independent Python implementation. Application developers supply trusted Tools, Skills, Retrievers, data sources, algorithms, and professional criteria; the Harness supplies the shared execution lifecycle.

> **LLMs handle semantic uncertainty; Domain experts define professional intelligence; Python controls execution; an independent Evaluator reviews actual evidence before Answer.**

**Status:** Early alpha. `0.1.0a1` remains an unpublished packaging version. The working-tree implementation and validation described here do not constitute a new release or establish production quality.

## 1. Three roles, with evidence after execution

```mermaid
flowchart TD
    P["Planner (LLM)"] --> C["Admission (Python): initial proposals"]
    C --> R["Runtime: registered handlers"]
    R --> E["Evaluator (LLM)"]
    E -->|Additional steps proposed| RP["PythonReplanner: supplemental admission"]
    RP -->|Admitted steps| R
    RP -->|No executable steps| A["Answer (LLM)"]
    E -->|Sufficient or no additional steps| A
```

**There is no simple-question bypass.** A normally completed run retains all three semantic roles: Planner and Answer run once, and Evaluator runs after each execution round, including a round with no admitted steps. Three roles do not mean exactly three API calls.

- **Planner** interprets intent and selects or combines existing authorized capabilities. It does not invent handlers, business algorithms, facts, or trusted step IDs.
- **Admission (Python) and Runtime** validate the Planner's initial proposals, assign trusted step IDs, check scopes, arguments, duplicates and budgets, then execute admitted steps sequentially.
- **PythonReplanner (Python)** is the optional supplemental branch after Evaluator. It applies the same admission rules to Evaluator-proposed `additional_steps`, not another LLM planning phase. The current implementation reuses `PythonReplanner.admit()` for both initial and supplemental admission.
- **Evaluator** receives bounded recent history and actual execution evidence. `StepOutcome.arguments` preserves admitted inputs alongside status and output. Evaluator can propose additional steps using values returned by earlier execution; those proposals still pass Python admission. A `completed` handler is not automatically sufficient business evidence.
- **Domain** owns data standards, algorithms, quality indicators and completion criteria. A Skill may contain complex internal fetching, calculations and validation while exposing one callable interface.
- **Answer** uses executed evidence and reports gaps. Check `result.sufficient` and `result.stop_reason`, not just the answer text.

Retrievers can supply RAG evidence within this design. No general accuracy, cost, or latency advantage over other designs has been established.

## 2. Current implementation and examples

`PromptPlanner`, `PromptEvaluator`, and `PromptAnswerer` all support **`domain_prompt=`** today. Framework responsibilities and response contracts remain in three packaged Markdown resources; Domain instructions specialize the professional task. The wheel includes those resources and `py.typed`.

| Example | Implemented scope |
| --- | --- |
| [Retail v1](examples/retail_inventory/README.md) | Three read-only Tools and one stockout-risk Skill; frozen synthetic data, quality indicators, scripted and live cases, and supplemental execution. |
| [Excel v0.2](examples/excel_agent/README.md) | Five read Tools and two write Skills over explicitly selected `.xlsx` files; free-form English `--question`, multi-turn `--interactive`, saved revisions and bounded history. Each task still uses the three roles. |

`examples/` is a demonstration location, **not a required home for third-party applications**. Keep your Domain in your own project and depend on the installed package. See [Installation and independent application use](docs/INSTALLATION.md).

| Package area | Responsibility |
| --- | --- |
| `engine.py`, `core/` | Lifecycle, typed results, bounded Context, Trace and phase contracts |
| `planner/`, `evaluator/`, `answer/` | The three default semantic phases |
| `control/`, `runtime/`, `capabilities/` | Admission, policies, execution and capability registration |
| `prompts/`, `adapters/` | Packaged framework prompts and optional model adapters |

## 3. Quick start: offline

Requires **Python 3.10+**. Run from the repository root. The complete **125-test suite requires both the package installation and the Excel requirements in the same Python environment**; `pip install -e .` alone does not install Excel dependencies.

```powershell
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python examples/basic_demo.py
python -m examples.retail_inventory.run --mode scripted --case replan --details
python -m examples.excel_agent.run --init-demo
python -m examples.excel_agent.run --mode scripted --case inspect --details
python -m unittest discover -s tests -v
```

Core has no mandatory third-party runtime dependencies. The Excel requirements add `openpyxl` and `defusedxml`. Initialization copies synthetic inputs into `excel_workspace/input`; the shown `inspect` case reads them. For an explicitly authorized offline write demonstration, run:

```powershell
python -m examples.excel_agent.run --mode scripted --case batch_report --allow-write --details
```

That command creates new workbook copies. The basic demo uses deterministic phase implementations; Retail and Excel scripted cases use fixed model replies with the real public phase classes. These exercises validate execution and integration, **not real-model language understanding or reasoning**.

## 4. Compose an application through the public API

This complete offline snippet uses the existing Retail Domain and can run from the checkout root after installation:

```python
from tricall_harness import (
    HarnessConfig, PromptAnswerer, PromptEvaluator, PromptPlanner, TriCallHarness,
)
from examples.retail_inventory.cases import CASES
from examples.retail_inventory.domain import build_registry
from examples.retail_inventory.prompts import (
    ANSWER_PROMPT, EVALUATOR_PROMPT, PLANNER_PROMPT,
)
from examples.retail_inventory.run import ScriptedChatModel

case = CASES["replan"]
model = ScriptedChatModel(case.replies)
harness = TriCallHarness(
    planner=PromptPlanner(model, domain_prompt=PLANNER_PROMPT),
    evaluator=PromptEvaluator(model, domain_prompt=EVALUATOR_PROMPT),
    answerer=PromptAnswerer(model, domain_prompt=ANSWER_PROMPT),
    registry=build_registry(),
    config=HarnessConfig(max_replans=2, max_steps_per_round=5, max_total_steps=10),
)
result = harness.run(
    case.question, history=(), allowed_scopes=(), allow_side_effects=False,
)
print([(step.name, step.arguments, step.status) for step in result.steps])
print([(item.sufficient, item.reason) for item in result.evaluations])
print(result.answer)
print(result.sufficient, result.stop_reason)
```

The registration methods `register_tool`, `register_skill` and `register_retriever` use `(name, handler, *, description, scope="public", read_only=True)`. The phase constructors accept `(model, context=None, *, domain_prompt=None)`. `history` takes `ChatMessage` objects. Domain prompts do not replace Python authorization or introduce a mandatory Core business-veto layer.

For a separate application, replace the example imports with your own Domain modules. Wheel installation, resource verification and independent Retail usage are covered in [Installation](docs/INSTALLATION.md).

## 5. Live models and English Excel tasks

Reuse the configured `TRICALL_API_KEY`, `TRICALL_BASE_URL` and `TRICALL_MODEL` environment variables. The optional `OpenAICompatibleChatModel` adapter expects HTTPS Chat Completions and requests JSON-object responses for Planner and Evaluator. Provider support varies; the library does not automatically load `.env` files. Live runs call your provider and may incur charges; Excel sends selected workbook evidence to that provider.

After initializing the sample workbooks, these commands retain English Excel task wording:

```powershell
python -m examples.retail_inventory.run --mode live --case stockout --details
python -m examples.excel_agent.run --mode live --files "input/sales_north.xlsx" --question "Inspect sales_north and list the worksheet names and headers. Do not modify files."
python -m examples.excel_agent.run --mode live --files "input/sales_north.xlsx" --interactive
```

Excel is read-only unless the host adds `--allow-write`. In an interactive process that flag authorizes the registered write Skills for the entire session. The selected files remain fixed; saved revisions and recent chat history are reused across turns. See the [Excel guide](examples/excel_agent/README.md) for write tasks and session commands.

## 6. Execution boundaries and current limits

- `run(..., allow_side_effects=False)` is the default. A `read_only=False` capability requires `allow_side_effects=True` **and** a visible scope. `public` is always included; other scopes require exact membership in `allowed_scopes`, a sequence such as `("excel.write",)`. Scope and read-only metadata are trusted application declarations, not OS sandboxing, user authentication or a per-action approval system.
- Runtime executes trusted handlers with host-process privileges. Execution is sequential; bounded retries apply only to declared read-only handlers. Hard cancellation of arbitrary synchronous handlers and durable recovery are not implemented.
- Catalog descriptions do not yet provide a full input JSON Schema. Context uses deterministic character limits, so history and evidence may be truncated. Domain algorithms and quality criteria remain the application's responsibility; an Evaluator verdict can be wrong.
- `RunResult` includes steps, evaluations, answer, stop reason, Trace, reported usage and duration. Default Trace omits raw question, arguments and outputs; `RunResult.to_dict()` includes actual arguments and outputs.
- Excel writes formula text but does not recalculate formula caches. A saved and reopened workbook does not establish that its formulas were numerically evaluated.

See [Contracts](docs/CONTRACTS.md) and [Security](SECURITY.md) for precise boundaries.

## 7. Verification record

Recorded through **2026-11-04**:

| Environment / evidence | What passed | Scope |
| --- | --- | --- |
| Earlier maintainer-reported Windows transcript; interpreter not recorded | 125/125 tests | Historical full-suite record; do not assign it to Python 3.10.9. |
| Linux, Python 3.12.14 | 125/125 offline tests against the installed wheel built from the repaired source distribution | Packaging and deterministic regression coverage. |
| Maintainer-reported Windows, Python 3.10.9 | Normal wheel installation; independent Retail `verify_install.py` and CLI `replan` | Installed import origins, public API, three framework prompts, `py.typed` and the scripted supplemental path. This was not a full 125-test run. |

The Example evaluation records describe a few historical live-model runs, including failures. An Excel formula task was once incorrectly judged sufficient; a separate rerun succeeded **without changing the prompts**. These observations do not establish a success rate for free-form or interactive tasks. Prompt tuning is paused, and this documentation update makes no new live-model validation claim. Reproducible model-quality evaluation remains future work; see [Roadmap](docs/ROADMAP.md).

## 8. Contributing and license

TriCall is independently developed; private SentimentX code, prompts, data and history are not dependencies or public-project inputs. Read [CONTRIBUTING.md](CONTRIBUTING.md), [AGENTS.md](AGENTS.md) and [SECURITY.md](SECURITY.md). Ordinary commits do not require a version bump or a release. Licensed under [MIT](LICENSE).
