# TriCall Retail Inventory v1 — Example 01

**Purpose:** demonstrate an independent, bounded Domain using the public
TriCall Harness interfaces. The application supplies registered capabilities and
three Domain Prompts to `PromptPlanner`, `PromptEvaluator` and `PromptAnswerer`.
Its composition lives in [run.py](run.py); its business logic lives in
[domain.py](domain.py).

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

This is the formal Retail v1 baseline. It uses the existing `domain_prompt=`
API directly. The earlier v0.1 draft's model wrapper and quality-veto approach
are not part of this example.

## 2. Install and run tests

Use Python 3.10 or later and an environment with the current TriCall checkout
installed. From the repository root:

```powershell
python -m pip install -e .
python -m unittest discover -s tests -p "test_retail_inventory_example.py" -v
```

Retail has **19 offline tests**: nine Domain checks and ten Harness integration
checks. Its implementation adds no third-party runtime dependency to Core.

To run the complete **125-test** repository suite, install the Excel Example's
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

Expect `get_stock_snapshot` followed by `assess_stockout_risk`, two Evaluator
rounds, one accepted supplemental plan, and `stop_reason: sufficient`. The
scripted model drives the real public phase classes and Python execution path
with predetermined responses. It does not interpret the question or assess
evidence itself.

Other offline cases:

```powershell
python -m examples.retail_inventory.run --mode scripted --case compound --details
python -m examples.retail_inventory.run --mode scripted --case stale --details
python -m examples.retail_inventory.run --mode scripted --case unsupported --details
```

The Retail fake model supplies synthetic Token Usage. Those values and the
local execution timings are useful for checking plumbing, not measuring remote
model cost or latency.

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

As of 2026-11-04:

- The full 125-test suite, including Retail's 19 tests, passed on Linux /
  Python 3.12.14 using the installed wheel and the tests and Examples from its
  source distribution.
- A prior maintainer-supplied Windows log records 125 passing tests; that log's
  interpreter version was not independently established.
- A separate Windows / Python 3.10.9 run passed ordinary wheel installation,
  packaged-resource checks and the repository-independent Retail `replan`
  script and CLI. This is not a 125-test run on Python 3.10.9.
- Historical maintainer-supplied live runs covered shortage risk, stale data,
  missing data, compound requests, raw-only requests and out-of-domain requests
  with the reported expected outcomes. These are a small set of observations,
  not a measured accuracy rate.

See [EVALUATION.md](EVALUATION.md) for the evidence boundaries and a protocol for
future live evaluation. No real model was called while updating these docs.

## 8. Use in an independent application

Install a wheel built from the current TriCall source into the application's
environment. Copy this directory as a package such as `retail_inventory/`,
retaining its Python files. Internal imports are relative, so the application
can run from its own directory:

```powershell
python -m retail_inventory.run --mode scripted --case replan --details
```

The separate installation-acceptance bundle used the package name
`retail_agent`; that changes the CLI module path to `retail_agent.run`.
The five runtime modules were otherwise byte-identical. The application
supplies its Domain code and uses the installed `tricall_harness` package
through public APIs.

See [Installation and independent use](../../docs/INSTALLATION.md) for building
the wheel and verifying its installation location.
