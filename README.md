# TriCall Harness

[简体中文](README.zh-CN.md) · [Installation](docs/INSTALLATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Contracts](docs/CONTRACTS.md) · [Observability](docs/OBSERVABILITY.md) · [Roadmap](docs/ROADMAP.md) · [Technical Article](https://dev.to/sentimentxai/tricall-harness-separating-llm-planning-execution-control-and-evidence-evaluation-in-python-11p9)

**Build a Python agent that can decide what to do after seeing a tool result.** You supply a model, instructions and functions. TriCall checks which calls are allowed, runs them, and gives the model the results so it can answer, request more work or explain a gap.

TriCall is a design for general-purpose agent harnesses. This repository contains the Python reference implementation, currently in early alpha (`0.1.0a1`). The core package uses only the Python standard library.

## Try it offline

Run these commands at the root of a checkout with Python 3.10 or newer. The demo needs no API key or model download.

```bash
python -m pip install -e .
python examples/basic_demo.py
```

Look for **`Record A totals 5.`** and the timing report. The [demo](examples/basic_demo.py) uses scripted model replies and executes real Python functions. It starts with only the label `sample`.

| Round | What ran | What the Evaluator learned |
| --- | --- | --- |
| 1 | Retriever `find_records` | The matching key is `A`. Read that record. |
| 2 | Tool `read_record` | The values are `[2, 3]`. Request their sum. |
| 3 | Skill `total` | The result is `5`. There is enough evidence to answer. |

The first call returns a key. The second supplies the values needed by `total`. The Evaluator can propose each dependent call once its inputs are known. Python checks every proposal before execution.

## How the three roles work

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

- **Planner** interprets the request and proposes calls from the authorized catalog.
- **Evaluator** reviews the actual inputs, outputs, execution status and your quality rules. When new evidence is needed, it puts calls in [`additional_steps`](docs/CONTRACTS.md#5-default-planner-and-evaluator-json-contracts). A reason alone triggers no execution.
- **Answer** uses the available evidence and explains any remaining gaps.

The standard agent uses one model for all three roles, even for simple questions. The demo makes **five model calls** across one plan, three reviews and one answer. Python handles admission, deduplication, step IDs and limits. The default allows up to three follow-up rounds. A phase failure or a run limit can interrupt the flow.

## Build your own agent

Run this snippet from the same checkout after installation. It shows what to replace in the [single-file template](examples/basic_demo.py).

```python
from examples.basic_demo import DemoModel, find_records, read_record, total
from tricall_harness import Agent

agent = Agent(
    model=DemoModel(),
    domain_prompt="Use only the supplied records.",
    planner_prompt="Find the record key before reading an unknown record.",
    evaluator_prompt="For a sum, require the matching record and the total skill result.",
    answer_prompt="Include the record key and the result.",
    retrievers=[find_records],
    tools=[read_record],
    skills=[total],
    trace_level="minimal",
)
result = agent.run("What is the sum for the record labeled sample?")
print(result.answer, result.stop_reason)
print(result.report())
```

1. **Connect a model.** Replace `DemoModel()` with a local or hosted [model adapter](docs/CONTRACTS.md#2-phase-ports-prompts-and-model-adapter). The demo only replays this example.
2. **Register functions.** Use a Retriever for lookup, a Tool for an operation and a Skill for a domain calculation or workflow. The three lists are optional. The catalog uses names, parameters and docstrings. Functions in these lists are public and read-only. Use [`registry=`](docs/CONTRACTS.md#3-run-inputs-scope-and-side-effect-gates) for private scopes or writes.
3. **Define completion.** Set shared rules in `domain_prompt`. Use the phase prompts for selection, evidence requirements and answer format. Keep data, business logic, quality rules and permissions in your application.

Only `model` is required. For an independent application, [install the wheel](docs/INSTALLATION.md) and copy the template to your own project. The wheel includes the framework prompts. The `examples` imports above require the checkout. Use [`TriCallHarness`](docs/ARCHITECTURE.md) directly for custom phases.

## Read a result

| Inspect | What it tells you |
| --- | --- |
| `result.steps` | Which calls actually ran, with admitted arguments, status and outputs. A completed call can still report a business failure. |
| `result.sufficient`, `result.stop_reason` | Why the run stopped. The Evaluator can misjudge evidence. Check the answer against the results. |
| `result.report()`, `result.metrics.to_dict()` | Stage timing, model calls, token coverage and retries. The demo shows `?` for unreported usage. |

- **Limits.** [Call, token and time limits](docs/CONTRACTS.md#7-runtime-outcomes-retries-and-effects) are optional. Budget exhaustion can leave `answer` empty. [Context limits](docs/CONTRACTS.md#9-history-and-bounded-model-context) affect what the model sees. The host keeps the original results.
- **Writes.** Handlers run sequentially with host privileges. A write requires `read_only=False`, a visible scope and `allow_side_effects=True`. Your application must enforce user and resource permissions. Writes have no automatic retry or rollback.
- **Privacy.** [Tracing](docs/OBSERVABILITY.md) defaults to `full` and can retain prompts and business data. The template uses `minimal`. Even with tracing off, the result contains application data.

## Examples and verification

| Start here | What to try |
| --- | --- |
| [Retail inventory](examples/retail_inventory/README.md) | Review a stockout risk calculation, stale data and missing sales using fixed synthetic records. |
| [Excel agent](examples/excel_agent/README.md) | Inspect selected workbooks and optionally create versioned copies. Excel dependencies are separate. |
| [Independent integration test](docs/EXTERNAL_TESTING.md) | Install the package in a fresh environment and try a small application outside the checkout. |

Run `python -m examples.retail_inventory.evaluate` for an offline check. The [model evaluation](examples/retail_inventory/EVALUATION.md) scores evidence, decisions and answers separately. In one [Excel trial](examples/excel_agent/EVALUATION.md) the Evaluator accepted a wrong formula column. A fresh session with unchanged prompts succeeded. These observations do not establish general accuracy, cost or latency advantages.

For a live model, set `TRICALL_API_KEY`, `TRICALL_BASE_URL` and `TRICALL_MODEL` in your shell and run `python examples/live_openai_compatible.py`. The optional adapter uses HTTPS Chat Completions and requests JSON objects for Planner and Evaluator. The checkout includes an `.env.example` template. The examples do not load `.env` files automatically. Live runs send prompts and selected evidence to the provider and may incur charges.

[Installation and test results](docs/INSTALLATION.md#7-verified-environments-and-limits) · [Contributing](CONTRIBUTING.md) · [Development instructions](AGENTS.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
