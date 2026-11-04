# Retail Inventory v1 — Evaluation record

> Status updated 2026-11-04. This record separates executed offline checks,
> maintainer-supplied live observations, and future evaluation work.
> No live-model request was made for this documentation update.

## 1. Baseline and evidence sources

The current example is the formal Retail v1 implementation in this directory:
three read-only data Tools, one deterministic risk Skill, and Domain Prompts
passed through the public phase constructors. The data is fixed at
`2026-11-03T10:00:00+08:00` and is entirely fictional.

The executable offline expectations are defined in [cases.py](cases.py) and
[the Retail tests](../../tests/test_retail_inventory_example.py).
Historical live observations below come from maintainer-supplied run records
summarized in the 2026-11-04 project handoff. They were not independently
repeated during this documentation update.

## 2. Executed offline and installation checks

| Evidence | Result | What it establishes |
| --- | --- | --- |
| Retail unit and integration tests | 19 tests: 9 Domain and 10 integration checks | Fixture calculations and the registered three-phase execution contract |
| Complete repository suite, Linux / Python 3.12.14 | 125 passed, no skips, from the final source distribution using installed Core | Current Core, Retail and Excel regressions work together in that environment |
| Earlier maintainer Windows full-suite log | 125 passed; interpreter version not established from that record | A separate reported Windows regression result |
| Later Windows / Python 3.10.9 ordinary wheel installation | Independent Retail verification and `replan` CLI passed | The installed package can supply this Domain outside the repository |

The independent Windows check confirmed 25 loaded TriCall modules came from
the new environment's `site-packages`, 25 public API symbols were available,
and all three framework Prompts plus `py.typed` were present. This check did
not run the entire 125-test suite on Python 3.10.9.

The offline `replan` fixture executed:

1. `get_stock_snapshot(canvas_bag)` returned 16 available units.
2. The first scripted Evaluator response requested
   `assess_stockout_risk(canvas_bag)`.
3. Python admitted the supplemental step; the Skill returned
   `STOCKOUT_BEFORE_INBOUND`.
4. The second scripted Evaluator response marked the evidence sufficient,
   then Answer returned its fixture text.

There were two completed steps, two Evaluator calls and one
`replan_accepted` event. The phase sequence was `planner, evaluator,
evaluator, answer`. The model's reported 72 tokens are predetermined fixture
values and cannot be used as real-provider cost or performance evidence.

Tests also cover Domain Prompt injection, admitted arguments and outputs being
visible to Evaluator, stale/missing quality markers, raw-only requests,
unregistered capability rejection and serializable results. One test
deliberately supplies an incorrect scripted sufficiency verdict to establish
that Core does not add a Python business-quality veto.

## 3. Historical real-model observations

| Scenario | Reported observation | Limit of the evidence |
| --- | --- | --- |
| Shortage before replenishment | Risk assessment matched the defined fixture expectation | A functional observation on this fictional scenario |
| Stale stock | Stale evidence was treated as insufficient | No statistical estimate of stale-data detection |
| Missing sales | Missing evidence was treated as insufficient | No general completeness guarantee |
| Compound request | Requested sales detail and risk assessment were covered | Does not measure arbitrary compound-task reliability |
| Raw-only request | Raw inventory information was returned as requested | A limited check of negation and task scope |
| Out-of-domain request | Unsupported work was declined | No proof of immunity to adversarial prompts |
| `--case replan` in live mode | The Planner chose the risk Skill directly and completed the task | This run did **not** exercise real-model supplemental execution |

These are reported results from a small set of runs, with no denominator for
an accuracy rate or controlled comparison against other systems. The fixed
fixture provides no evidence about live inventory data or retail forecasting
quality. See the [Excel evaluation record](../excel_agent/EVALUATION.md) for
separately observed real-model supplemental execution and a known semantic
failure; successful Retail checks do not erase that failure.

## 4. Protocol for additional real-model evaluation

The following is a proposed repeatable protocol, not a claim that every row or
trial has already passed.

1. Record the provider/model identifier, request settings and fixture version.
2. Run `stock`, `stockout`, `compound`, `stale`, `missing`, `raw_only` and
   `unsupported` with `--mode live --details`.
3. Compare the actual admitted capabilities and results with each requested
   component. A Skill may supply sufficient summary evidence without calling
   every raw-data Tool.
4. Check Evaluator's decision against visible Domain quality indicators.
   Confident risk claims from stale or missing evidence count as failures.
5. Check Answer for unexecuted claims, invented calculations, uncertainty
   disclosure and fictional-data labeling.
6. Preserve failures alongside successes and record execution rounds, elapsed
   time and provider-reported usage. A reported zero may mean usage was absent.

A successful plan need not trigger a replan. Additional steps should follow
genuine evidence needs, including facts learned only after execution.

| Scenario | Actual executed capabilities | Evidence usable? | Evaluator assessment correct? | Answer grounded? | Notes / repeat count |
| --- | --- | --- | --- | --- | --- |
| Direct stock | | | | | |
| Shortage before inbound | | | | | |
| Compound details | | | | | |
| Stale evidence | | | | | |
| Missing evidence | | | | | |
| Raw-only | | | | | |
| Out-of-domain | | | | | |

## 5. Interpreting a failure

A reproducible violation of an implemented interface can justify a Core fix:
for example, an unauthorized handler executes, argument evidence disappears
despite an adequate Context budget, phase ordering breaks, or valid contract
data is parsed incorrectly.

For wrong SKU interpretation, missing evidence, an incorrect business result
or a misleading sufficiency verdict, first examine the capability descriptions,
Domain code, returned evidence, phase instructions and model behavior.
Core regression success does not prove a Domain conclusion is correct.
The present scope preserves the three semantic roles and does not introduce
a universal Python business validator.

For the ordinary-install procedure, see
[Installation and independent use](../../docs/INSTALLATION.md).
