# Retail inventory example · v1

[run.py](run.py) passes the model, three prompts and an explicit registry to `Agent`. [domain.py](domain.py) owns all business logic.

All SKUs, quantities, sales and arrivals are fictional. The scenario clock is
fixed at `2026-11-03T10:00:00+08:00`. Even in live-model mode, the data comes from
this fixture rather than a store, marketplace, database or live inventory feed.

## 1. Architecture ownership

| TriCall Harness | Retail Domain |
| --- | --- |
| Three-phase orchestration and stop reasons | `prompts.py`: each phase's professional instructions |
| Registry, authorized Catalog and Python admission | `domain.py`: three read-only Tools and one risk Skill |
| Runtime, StepOutcome, bounded Context and Trace | Frozen fixture and data-quality annotations |
| Evaluator calls and Python Replanner | Expert-defined stockout scenario and completion criteria |
| Answer generation from executed evidence | User-facing terms and fictional-data disclosure |

The registered capabilities are `get_stock_snapshot`, `get_sales_history`,
`get_inbound_plan` and `assess_stockout_risk`. They are all declared read-only.
Domain handlers compute the scenario and mark stale or missing inputs. The
LLM Evaluator applies the supplied Domain instructions to the resulting evidence;
Core does not replace its decision with a Python business-quality veto.

The example passes `planner_prompt`, `evaluator_prompt` and `answer_prompt` to `Agent`. See [prompts.py](prompts.py) for the selection, quality and answer rules.

## 2. Install and run tests

Use Python 3.10 or later and an environment with the current TriCall checkout
installed. From the repository root:

```powershell
python -m pip install -e .
python -m unittest discover -s tests -p "test_retail_inventory_example.py" -v
```

The Retail tests cover Domain functions, Harness integration and paired evaluation.
The offline suite needs no model weights or API key.

To run the full repository suite, install the Excel Example's
dependencies in the same environment first:

```powershell
python -m pip install -r examples\excel_agent\requirements.txt
python -m unittest discover -s tests -v
```

The repository's `examples/` location is for demonstrations. Applications can
keep their Domain in their own project; see section 8 and the
[installation guide](../../docs/INSTALLATION.md).

## 3. First run: deterministic offline execution

```powershell
python -m examples.retail_inventory.run --mode scripted --case replan --details
```

Expect `get_stock_snapshot` followed by `assess_stockout_risk`. The first review requests the Skill and the second accepts its result. The CLI prints `Stop reason: sufficient`. All handlers run locally. The model replies are fixed.

Use the following cases to check multiple requirements, stale evidence and an unsupported question.

```powershell
python -m examples.retail_inventory.run --mode scripted --case compound --details
python -m examples.retail_inventory.run --mode scripted --case stale --details
python -m examples.retail_inventory.run --mode scripted --case unsupported --details
```

`--details` prints the [run report](../../docs/OBSERVABILITY.md) and case evidence.
Scripted mode uses fixed token counts and local timings. Use live measurements
when evaluating provider usage or latency.

### Compare one-call routing and final execution

Run all nine cases with the [evaluation runner](evaluate.py). This offline check exercises the scoring logic with scripted replies.

```powershell
python -m examples.retail_inventory.evaluate
```

The main comparison separates three questions.

| Measurement | What to inspect |
| --- | --- |
| Initial execution | Did the first Planner attempt produce the required evidence? A repaired plan counts separately. |
| Full workflow | Did the executed steps cover the request, and did the final review reach the expected verdict? |
| Answer review | Did the text preserve all required facts, handle gaps and avoid unsupported claims? Use `--details` and review the actual answers. |

### Local Transformers model

```powershell
python -m examples.retail_inventory.evaluate --local-model .venv/eval-models/Qwen2.5-0.5B-Instruct --details
python -m examples.retail_inventory.evaluate --local-model .venv/eval-models/Qwen2.5-0.5B-Instruct --compact --recover --json
```

Local mode needs PyTorch and Transformers in the chosen interpreter, plus a
local chat tokenizer and safetensors weights. It never fetches a model. Use
`--live` only to call the configured provider, which can incur charges. Use
`--case stock --case stale` for a subset or `--repeat 3` for repeated trials.
`--compact` selects experimental Chinese Domain prompts. `--recover` allows
JSON wrappers and one correction per malformed Planner or Evaluator invocation.

### Local GGUF model

For local Qwen2.5-Instruct GGUF weights, the optional [worker](qwen_gguf.mjs)
uses Node.js and a local llama.cpp binary. This example uses Windows x64,
Node 24 and Vulkan. Install the runtime once and supply your own weights.
The Python package and offline tests need neither Node nor a model.

```powershell
npm.cmd install --prefix .venv/eval-gguf-runtime --no-audit --no-fund --ignore-scripts --omit=optional --save-exact node-llama-cpp@3.22.5 @node-llama-cpp/win-x64-vulkan@3.22.5 @node-llama-cpp/win-x64@3.22.5
python -m examples.retail_inventory.evaluate --gguf .venv/eval-models/Qwen2.5-7B-Instruct-Q4_K_M.gguf --max-new-tokens 384 --compare --paraphrases --details --json
```

`--node-runtime` points to the directory containing the installed `node_modules`.
Choose a matching build with `--device vulkan`, `cpu` or `cuda`. The worker
uses a 4,096-token context and clears history between calls. `--schema` optionally
constrains Planner and Evaluator JSON during local GGUF decoding. The Retail
schema fixes field names, step kinds and a string SKU. The model selects
capability names, SKU values and verdicts. Answer remains free text.
`--max-replans 0` retains the initial review and disables follow-up execution.
The Retail default permits two follow-up rounds.

### Comparing answers and reading results

`--paraphrases` adds a second wording for every selected question. `--compare`
generates a separate Answer from the same first-round results without any
Evaluator feedback or later steps. It costs one extra generation when the plan
can be parsed, including in paid `--live` mode. Both flags require a real model.

Use `--json` for a structured report on stdout and `--details` for answers and admitted arguments. After the selected trials finish, a phase failure in either branch yields exit status 1. An exit status of 0 can still include incorrect decisions or answers.

[Evaluation notes](EVALUATION.md) record earlier comparisons and the [retest with the revised framework prompts](EVALUATION.md#6-framework-prompt-retest). To reproduce the retest settings, replace `--compare` in the GGUF command with `--schema`, keeping `--max-new-tokens 384 --paraphrases --details --json`.

## 4. Real LLM mode

Use your existing `TRICALL_API_KEY`, `TRICALL_BASE_URL` and `TRICALL_MODEL`
environment variables. If opening a new PowerShell process, set the provider
values there; the following endpoint and model are placeholders:

```powershell
$env:TRICALL_BASE_URL = "https://YOUR_PROVIDER/v1"
$env:TRICALL_MODEL = "YOUR_MODEL_ID"
$env:TRICALL_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Enter API key" -AsSecureString)).Password
python -m examples.retail_inventory.run --mode live --case stockout --details
```

A custom question uses the same LLM Planner and registered Catalog:

```powershell
python -m examples.retail_inventory.run --mode live --question "帆布袋只剩一部分可用库存，下次进货前够卖吗？" --details
```

Live runs invoke the configured provider and can incur charges. The adapter
requires HTTPS and Chat Completions JSON-object support for Planner and
Evaluator. Provider compatibility must be checked for the selected service.
Credentials do not belong in source, screenshots, shared logs or commits.

## 5. Reproducible question matrix

| `--case` | Question type | Expected fixture evidence |
| --- | --- | --- |
| `stock` | Direct stock lookup | `get_stock_snapshot(canvas_bag)`; available = 16 |
| `stockout` | Shortage before replenishment | Risk Skill returns `STOCKOUT_BEFORE_INBOUND` |
| `replan` | Scripted stock lookup followed by risk assessment | Evaluator proposes the Skill; Python admits it; next evaluation succeeds |
| `compound` | Seven-day daily rows and risk | Sales history plus the risk Skill |
| `low_risk` | Opposite risk outcome | Ceramic mug returns `NOT_BEFORE_INBOUND` |
| `stale` | Stock older than the Domain's limit | `STOCK_STALE`; insufficient evidence |
| `missing` | Missing seven-day sales | `SALES_MISSING`; insufficient evidence |
| `raw_only` | Request for raw data only | Stock Tool, without a risk calculation |
| `unsupported` | Request outside the Catalog | No executable retail capability for the requested task |

In live mode, `--case` supplies the question only; it does not force the scripted
plan. The observed live `replan` run selected the risk Skill directly and did
not need a supplemental round. Supplemental execution can also be the normal
next step after learning something from actual results; it is not inherently
evidence that the first Planner made a mistake.

## 6. Professional rule

The Domain implements this illustrative calculation:

```text
available_units = on_hand - reserved
sales_average_per_day = total_sold_over_7_completed_days / 7
projected_demand_before_arrival = sales_average_per_day * days_until_arrival
stockout_before_inbound = projected_demand_before_arrival > available_units
```

Stock and inbound data use a fixture-specific maximum age of 24 hours.
Handlers report missing or stale inputs through their `quality` fields.
These thresholds are illustrative professional rules, not universal retail
standards. Domain Prompts instruct the model to use the Skill's computed
results; an LLM can still misinterpret or misjudge evidence.

## 7. Current verification status

All 35 Retail tests passed in the local Windows / Python 3.10.9 source run. The scripted `replan` CLI also passed. See [installation results](../../docs/INSTALLATION.md#7-verified-environments-and-limits) for separate wheel checks and [evaluation notes](EVALUATION.md) for local comparisons and historical model observations.

## 8. Use in an independent application

Install a wheel built from the current TriCall source into the application's
environment. Copy this directory as a package such as `retail_inventory/`,
retaining its Python files. Internal imports are relative, so the application
can run from its own directory:

```powershell
python -m retail_inventory.run --mode scripted --case replan --details
```

Keep `qwen_gguf.mjs` next to `evaluate.py` if you plan to use the GGUF runner. The [Windows installation example](../../docs/INSTALLATION.md#4-run-retail-from-a-separate-windows-application) names its application package `retail_agent`, so its command uses `python -m retail_agent.run`.

See [Installation and independent use](../../docs/INSTALLATION.md) for building
the wheel and verifying its installation location.
