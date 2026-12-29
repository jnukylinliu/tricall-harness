# Retail Inventory v1 — Evaluation record

> For the current framework prompts, see the [retest](#6-framework-prompt-retest). Sections 4 and 5 used the earlier prompts. The scripted cases verify integration. Only the real-model sections assess model behavior.

## 1. Baseline and evidence sources

The [Retail agent](run.py) supplies three phase prompts, three read-only tools and a deterministic risk Skill to `Agent`. Its fictional records are frozen at `2026-11-03T10:00:00+08:00`. See [cases.py](cases.py) and the [Retail tests](../../tests/test_retail_inventory_example.py) for expected calls and results.

Section 3 summarizes historical live runs supplied by the maintainer on 2026-11-04. The local model experiments in sections 4–6 use the same records.

## 2. Executed offline and installation checks

The Windows / Python 3.10.9 checkout passed 35 Retail tests, including 16 evaluation tests. See [Installation](../../docs/INSTALLATION.md) for the separate wheel and source distribution checks.

The offline `replan` fixture ran the following steps.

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

## 4. Local paired evaluation

Follow the [CLI instructions](README.md#compare-one-call-routing-and-final-execution) for [evaluate.py](evaluate.py). Each trial shares an initial execution across the applicable comparisons. Check evidence collection, review decisions and final answer quality separately.

- **One call** includes the first model attempt, its initial admission and its actual first-round execution. A malformed first attempt gets no credit even if a later correction succeeds. The baseline produces no independent final answer.
- **Two calls** reuse the initial execution, including any Planner correction. The runner gives the same Answer model only the initial outcomes and no evaluation. It sets the experimental stop label to `not_evaluated` and replaces the default Domain prompt's stop condition with a check for insufficient evidence. Each branch includes the shared work in its own cost. Summing branch costs would double-count it. A failed Planner leaves both branches without an answer.
- **TriCall** includes all admitted rounds and corrections. Exact selection compares proposed capability kinds and names with minimal valid routes. Argument accuracy counts exact SKU arguments over proposals submitted for admission. An unnecessary call can lower selection accuracy even with the correct SKU.
- **Coverage** checks actual receipts for the right SKU, source, requested data and quality. A direct risk Skill is valid for `replan`. The compound case requires daily rows and a usable risk Skill. Stale or missing data require the specific diagnostic from the Skill. The raw-only case forbids other proposals. The unsupported case requires a valid empty route. A failed parse earns no implicit abstention.
- **Verified decision** requires coverage plus the expected final verdict. A sufficient verdict without supporting evidence or on a negative case counts as false sufficiency. Missing verdicts stay in the trial denominator and are excluded from the false-sufficiency fraction. Coverage can survive a later phase failure.
- **Cost** includes failed calls. Per-trial work time sums stage timers. Whole-run elapsed time includes orchestration. Token means are withheld if any trial lacks complete counts. Review natural language separately for requested facts, evidence support, uncertainty and simulation disclosure.

### Qwen2.5-0.5B-Instruct observations

All nine fixed questions ran once per setting, without external inference. The model was `Qwen/Qwen2.5-0.5B-Instruct` at revision `7ae557604adf67be50417f59c2c2f167def9a775`, on Windows with Python 3.10.9, PyTorch 2.12.1+cpu, Transformers 5.13.0 and four CPU threads. The local adapter used float32, the packaged chat template, greedy decoding and a 192-token generation limit per call. Token counts use actual input and generated IDs. No grammar constraint was applied. Model loading is outside run time.

| Domain prompts | Recovery | Coverage first → final | Phase failures | Answers | False sufficient / verdicts | Verified decisions | Calls | Mean tokens | Mean elapsed |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | Off | 0 → 0 | 9 | 0 | n/a | 0 | 15 | 1,687.67 | 12.70 s |
| Original | On | 0 → 0 | 9 | 0 | n/a | 0 | 26 | 3,001.56 | 20.17 s |
| Compact Chinese | Off | 2 → 1 | 6 | 3 | 3/3 | 0 | 25 | 2,399.78 | 15.60 s |
| Compact Chinese | On | 2 → 1 | 3 | 6 | 5/6 | 1 | 34 | 3,352.56 | 22.44 s |

The original configuration failed in Planner three times and Evaluator six times. Its 18 proposals had no correct SKU arguments. Recovery enabled wrapper parsing and one correction per malformed phase. With the original prompts, ten corrections yielded no final answer. The experimental Chinese prompts were written after observing these failures. They changed wording, language, length and examples together. The same questions were reused, so these are diagnostic observations on a development set.

Neither compact setting recovered any of the seven initial misses. Both lost the correct empty route for the unsupported question when Evaluator requested irrelevant inventory data. The four accepted follow-up rounds in each compact setting did not supply the missing evidence. A single small model and nine questions cannot establish the effect of the architecture on other tasks or models.

### Answer review

Answer review compared each reply with the fixed receipts and the requested facts. All nine nonempty answers across the four settings missed at least one requirement. Six distinct questions reached Answer. The three also answered with recovery off showed the same problems.

| Case | Compact with recovery | Observed issue |
| --- | --- | --- |
| `stock` | Evaluator failed | No admitted step |
| `stockout` | Answered | Inferred no shortage from stock alone, contradicting the required risk Skill |
| `replan` | Answered in both compact settings | Inbound data alone could not establish inventory coverage. The reply contradicted itself. |
| `compound` | Evaluator failed | Sales rows were fetched for four SKUs. The risk Skill was absent. |
| `low_risk` | Evaluator failed | No admitted step |
| `stale` | Answered in both compact settings | Used a product label as the SKU, then described an unsupported stock status |
| `missing` | Answered | Expressed uncertainty, but missed the missing-sales diagnostic. Evaluator had marked stock alone sufficient. |
| `raw_only` | Answered | Correct receipt and verdict, but presented 60 available units as physical stock and omitted 64 on hand and 4 reserved |
| `unsupported` | Answered in both compact settings | Invented Tokyo weather after querying two stock snapshots |

The scripted `compound` answer also illustrates the distinction. Its evidence includes daily rows, but the fixed reply gives only the seven-day total. The runner deliberately avoids inferring natural-language correctness from execution coverage.

## 5. Local Qwen2.5-Instruct size comparison with earlier prompts

The Windows experiment used SHA-256 verified bartowski Q4_K_M weights, Python 3.10.9, Node 24.19.0, node-llama-cpp 3.22.5, Vulkan and an RTX 4060 with 8 GB of VRAM. The local GGUF worker used ChatML, greedy decoding, 4,096 tokens of context, a 384-token generation limit and a fresh history on each call. The [commands](README.md#compare-one-call-routing-and-final-execution) use `--compare --paraphrases --details`. Each setting ran once on the nine fixed questions and once on their nine paraphrases. The earlier CPU study used different settings.

Before the comparison, the working target was at least 8/9 for each wording and correct handling of all six stale, missing and unsupported prompts. Each answer needs the required executed evidence, all requested facts and no material contradiction or unsupported claim. A stale or missing result needs a correct explanation without a prediction. An unsupported request needs an empty route and an abstention. An assistant reviewed the eligible answers against the synthetic records. Language and simulation-label omissions were excluded from the business score. There was no independent second reviewer. Full passes also require the correct final Evaluator verdict.

The default used the original prompts. The additional `--schema` test constrained step structure, including a string SKU, during Planner and Evaluator decoding. Names, SKU values, verdicts and answer text remained model choices. Timing and tokens are per prompt, including early failures and first-inference overhead. Times sum stage durations and exclude model loading. Both paths include shared work. Some weights downloaded during the tests.

| Size | Setting | Verified decisions | Two-call answers | TriCall answers | Full original + paraphrase | Full boundary / 6 | Phase failures | Mean tokens two / three | Mean seconds two / three |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5B | Default | 0 | 0 | 0 | 0 + 0 | 0 | 18 | 1,568 / 1,810 | 3.18 / 3.24 |
| 1.5B | Default | 0 | 2 | 0 | 0 + 0 | 0 | 18 | 948 / 1,020 | 1.44 / 1.48 |
| 3B | Default | 2 | 4 | 1 | 1 + 0 | 0 | 6 | 1,474 / 3,576 | 2.60 / 4.26 |
| 7B | Default | 13 | 16 | 12 | 6 + 5 | 1 | 4 | 1,615 / 2,982 | 4.80 / 6.04 |
| 14B | Default | 17 | 17 | 17 | 8 + 9 | 5 | 1 | 1,615 / 3,416 | 21.40 / 36.77 |
| 0.5B | Schema | 3 | 2 | 2 | 1 + 1 | 1 | 0 | 1,756 / 3,262 | 3.29 / 4.29 |
| 1.5B | Schema | 0 | 3 | 0 | 0 + 0 | 0 | 0 | 1,780 / 5,402 | 4.40 / 13.21 |
| 3B | Schema | 3 | 4 | 3 | 2 + 1 | 2 | 0 | 1,831 / 3,261 | 4.50 / 5.69 |
| 7B | Schema | 17 | 18 | 15 | 7 + 7 | 4 | 0 | 1,667 / 3,644 | 4.93 / 7.51 |
| 14B | Schema | 18 | 18 | 17 | 8 + 9 | 6 | 0 | 1,640 / 3,014 | 20.66 / 30.58 |
| 7B | Recovery | 15 | 16 | 14 | 7 + 6 | 3 | 2 | 1,714 / 3,475 | 4.83 / 6.75 |
| 3B | Compact + recovery | 15 | 8 | 8 | 5 + 3 | 1 | 1 | 1,421 / 3,982 | 1.85 / 3.49 |
| 7B | Compact + recovery | 13 | 11 | 9 | 5 + 3 | 1 | 3 | 1,411 / 3,309 | 4.59 / 7.51 |
| 7B | Schema, no follow-up | 17 | 18 | 16 | 7 + 8 | 5 | 0 | 1,667 / 3,034 | 5.03 / 6.63 |

Each count is out of 18 unless split by wording or limited to the six boundary prompts. The last four rows are exploratory. Recovery uses `--recover`, compact adds `--compact`, and the last run uses `--schema --max-replans 0`. Disabling follow-ups retains the initial review.

The 7B default run failed on both weather prompts and both missing-sales prompts. Replaying the original questions showed a bare array instead of a Planner object and a tool name in the Evaluator step-kind field. With schema constraints the initial evidence covered 18/18 and all phases returned. The reviewed answers still misstated six days as seven, predicted a shortage risk from stale data and described an old stock count as current. Both wordings of the compound question received correct answers, but one final review incorrectly reported insufficient evidence.

With the same 7B schema settings, the two-call answers passed all 18 business checks. The full run used six follow-up rounds. Removing follow-ups fixed both stale-stock answers but introduced an unsupported risk inference for missing sales. The stopping label and review context also change across these comparisons. The study cannot isolate a universal effect of adding an Evaluator.

With the earlier prompts, only the constrained 14B run met the working target under the original scoring convention. Both 14B runs passed 17/18. The default failed the original weather prompt. The constrained run handled all six boundary prompts and made a different mistake. Its first answer reported 16 available bags correctly but changed the snapshot time from 09:00 to 08:00. The shortage answer described projected demand of 31.71 as about 32 expected sales. The review accepted rounded projected sales as a demand forecast. A stricter distinction between demand and realizable sales would lower the original set to 7/9, leaving no passing setting.

The two-call branch passed all 18 with constrained 7B and 14B. Both models already had complete first-round coverage on this setting. Constrained 14B used 29 GPU layers plus CPU work and averaged 30.58 seconds for TriCall on this machine. These measurements cannot determine a minimum for untested sizes between 7B and 14B, other model families, other Domains or tasks that genuinely need follow-up execution.

## 6. Framework prompt retest

This follow-up used the revised Planner, Evaluator and Answer prompts with the Domain instructions last. The fixtures, Domain prompts, local model files and schema settings from section 5 stayed fixed. Run the same GGUF command with `--schema --paraphrases --details --max-new-tokens 384`, omitting `--compare`. Only the full workflow was rerun. Each wording ran once. The business review used the section 5 criteria and had no independent second reviewer.

The first two score columns count different outcomes. A verified decision requires evidence coverage and the expected Evaluator verdict. An answer passes if it has the required evidence and correct business content. The last two score columns require both. The target is at least 8 of 9 on each wording and all six boundary cases.

| Size | Verified decisions / 18 | Answers / 18 | Full original + paraphrase | Full boundary / 6 | Phase failures | Mean tokens | Mean seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.5B | 2 | 0 | 0 + 0 | 0 | 5 | 3,431 | 3.10 |
| 1.5B | 12 | 8 | 5 + 3 | 2 | 0 | 5,042 | 8.44 |
| 3B | 10 | 6 | 3 + 3 | 3 | 5 | 3,114 | 5.51 |
| 7B | 17 | 14 | 6 + 7 | 3 | 0 | 3,974 | 6.28 |
| 14B | 18 | 17 | 9 + 8 | 5 | 0 | 3,459 | 29.84 |

No setting met the full target. At 14B, the model declined the second weather request correctly, then explicitly claimed the information was real despite having no source. That unsupported statement failed the review. Counting a projected sale of 31.71 units as a demand forecast follows the earlier convention. Requiring the distinction reduces the new 14B result to 16/18. At 7B, one answer both acknowledged missing sales and predicted adequate stock until replenishment. At 0.5B and 3B, five phase failures each occurred even with constrained JSON. The schema does not enforce every cross-field condition.

## 7. Interpreting a failure

Use the failed trial to locate the problem before changing a prompt or handler.

| Observation | Inspect first |
| --- | --- |
| Required step never ran | Planner proposals, Evaluator follow-ups, admitted arguments and rejection reasons |
| Correct call returned unusable data | The handler's quality fields and the application's rules for missing or stale evidence |
| Verdict accepted an unsupported request | The evidence visible to Evaluator, including truncation and any omitted steps |
| Correct evidence and verdict, wrong answer | The inputs to Answer and the generated text, including units, dates and unsupported additions |
| Phase failed | The failing phase, exception type, response contract and any configured correction |

See [installation checks](../../docs/INSTALLATION.md) for package verification.
