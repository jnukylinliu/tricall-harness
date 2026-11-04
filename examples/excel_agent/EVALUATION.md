# Excel Agent v0.2 — Evaluation record

> Status updated 2026-11-04. Offline execution, historical live observations
> and known failures are distinguished below. This documentation update made
> no real-model calls and changed no Core, Domain Prompt or workbook logic.

## 1. Implementation baseline

The current Example implements free-form English tasks and continuous
interaction through the existing public TriCall interfaces:
`CapabilityRegistry`, `TriCallHarness`, `PromptPlanner`, `PromptEvaluator`,
`PromptAnswerer`, `CompactContextBuilder`, `ContextLimits`, `HarnessConfig`
and the compatible model adapter.

The host selects workbook paths and authorizes writes. The Domain provides five
read Tools, two write Skills, operation validation, workbook revisions and
professional instructions. Each interactive turn starts a fresh Harness run
with recent user/assistant history while sharing the same `WorkbookSession`.

Earlier Example deliveries were built against the explicit write-opt-in Core.
The later complete-source acceptance check compared all 29 Core files with the
uploaded source and found them byte-identical in the wheel. The documentation
update continues to preserve the application/Core boundary.

## 2. Offline execution and installation evidence

| Evidence | Tests or checks | Result and scope |
| --- | --- | --- |
| Excel Domain/integration suite | 45 tests in `test_excel_agent.py` | Included in the complete passing suite below |
| Excel free-form/session suite | 11 tests in `test_excel_agent_freeform.py` | Included in the complete passing suite below |
| Linux / Python 3.12.14 complete source-distribution acceptance | 125 tests, including Core, Retail and Excel | All passed, no skips; tests loaded Core from the installed wheel |
| Earlier maintainer-supplied Windows full-suite log | 125 tests | All passed; that record does not establish a specific interpreter version |
| Later Windows / Python 3.10.9 ordinary-install acceptance | Framework resources, public API and independent Retail `replan` | Passed; this was not a full Excel or 125-test run on Python 3.10.9 |

The full Linux acceptance used openpyxl 3.1.5 and defusedxml 0.7.1.
The Domain's declared dependency ranges remain `openpyxl>=3.1.5,<4` and
`defusedxml>=0.7.1,<1`.

The original partial delivery environments had 88 tests for v0.1 and 99 for
v0.2 because 26 older repository tests were not present in those source
uploads. Those are historical partial-suite counts; the current complete-suite
record is 125. Earlier documentation's expected total and unverified
interactive status have been superseded by the evidence recorded here.

See [the test files](../../tests/) and
[Installation](../../docs/INSTALLATION.md) for the current reproduction path.
Offline test responses are predetermined; these results measure code behavior
and integration, not an LLM's semantic accuracy.

## 3. What the automated tests cover

- Host workbook allowlisting, workspace containment, denied unapproved writes,
  preserved original inputs and detection of externally changed files.
- Unsupported file types and archive parts, unknown workbook IDs and duplicate
  batch targets.
- Actual workbook inspection, bounded reads, text search and Python numeric
  summaries.
- Actual formatting, replacements, literal values, relative formula filling
  and the Domain's restricted sorting operation.
- Formula-like text remains literal; unsupported formula categories are
  rejected; no arbitrary formula cache is inferred.
- An ordered edit batch operates on a fresh in-memory copy and is published
  only after that workbook's operations and save checks succeed.
- Two-file reports, per-file partial failures, preserved save receipts and
  multiple output revisions.
- Report formulas, sorted SKU order, totals, freeze panes, filters and
  negative-profit conditional formatting.
- Public three-phase composition, Domain Prompt injection and rejection of
  unauthorized or unknown capabilities.
- Scripted supplemental proposals through the Python Replanner, including
  saved-result inspection.
- Free-form CLI input, shared session revisions, bounded history, local
  commands, host file selection and reporting of files already saved before
  a later model-phase failure.
- Copying the Domain outside `examples/`, missing live configuration and the
  scripted CLI's check that positive fixture replies do not hide failed
  workbook operations.

The file-operation assertions inspect real outputs. They are test checks,
not a Python replacement for the live LLM Evaluator. A `completed` Core
step can still carry a Domain `ok=false` or partial-success receipt; the
Evaluator must interpret the actual result.

## 4. Synthetic batch-report expectations

The scripted `batch_report` case writes two new workbooks, reopens the saved
bytes and preserves original-file hashes. Each output retains `Sales` and
`Notes` and adds `Sales Report`.

The fixture's deterministic summaries are:

| Workbook | Units | Revenue | Cost | Profit | Negative-profit rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| sales_north | 47 | 673.00 | 478.00 | 195.00 | 2 |
| sales_south | 34 | 545.00 | 375.00 | 170.00 | 2 |

For sales_north, descending profit order is
`CB001, NB001, CM001, HF001, GC001, DL001`.
The numeric summaries are calculated in Python. The saved workbook contains
formula text and requests recalculation when opened; the Domain does not
populate general Excel formula caches. Reopening saved bytes confirms readable
workbook output, not an Excel calculation-engine run.

## 5. Historical real-model observations

These are maintainer-supplied run observations summarized in the 2026-11-04
handoff and reviewed alongside the current implementation. No provider call
was repeated for this documentation update.

| Scenario | Reported observation | Important boundary |
| --- | --- | --- |
| `batch_report` | Both selected files were saved as new versions; receipts recorded original preservation and readable saved workbooks | Does not establish Excel formula recalculation |
| `format` and `replace` | Generic formatting and text replacement completed | Limited fixture examples, not universal editing reliability |
| `formulas` | Formula writing/filling completed; a run included Evaluator proposals for writing and readback through supplemental execution | Does not mean every write request automatically receives a complete readback |
| `calculate` | Numeric-literal summary completed through the Domain Tool | Not arbitrary Excel formula evaluation |
| `unsupported` | The unregistered email request was declined | Some expanded refusal wording still required caution; this is not a universal security result |
| Multi-turn free-form interaction | Inspect → replace → read used the latest saved workbook version | Conversation and revision tracking remained within one process |
| Free-form gross-profit formula task | One semantic failure, followed by a successful independent retest without Prompt changes | The failure remains open evidence of model/Domain assessment variability |

These observations establish that certain real-model paths were exercised.
They do not supply a statistically meaningful success rate, broad workbook
coverage or a comparison with other Harnesses.

## 6. Known free-form formula failure and independent retest

The request was:

> In the Sales worksheet, add a column named "Gross Profit per Unit" in F1.
> Fill F2:F7 with formulas that subtract Unit Cost from Unit Price, format the
> results to two decimal places, and save a new copy.

The relevant actual headers were C = `Units`, D = `Unit Price` and
E = `Unit Cost`. The required formulas were therefore `=D2-E2` through
`=D7-E7`.

### Initial failure

The first recorded attempt wrote the `=D2-C2` series instead. Evaluator
reported `sufficient=true` even though the task's column semantics were
wrong. Answer subsequently described the formulas as Unit Price minus Units.
The original business request did not succeed.

That attempt did not retain complete phase details, so the evidence does not
establish whether Planner or Evaluator's supplemental proposals first supplied
the incorrect formula arguments. Later successful correction cannot recover
that missing provenance.

### Independent retest with unchanged Prompts

A fresh Agent session started from the original input and ran the same
question. The complete later record showed:

1. Planner selected `inspect_workbook` and `read_range`.
2. After seeing the actual headers, the first Evaluator proposed
   `edit_workbooks` with `=D2-E2`.
3. Python admission and Runtime executed the write; the receipt's
   `origin_formula` matched that proposal.
4. The second Evaluator judged the evidence sufficient.
5. A **separate later user request** read `F1:F7` and confirmed the six
   formulas from `=D2-E2` through `=D7-E7`.

The correct write parameters came from Evaluator's supplemental proposal.
The per-cell readback belonged to the later request and was not an automatic
part of the first write request. A saving receipt and an independent readback
are distinct evidence.

### Current decision

Domain Prompts were not changed between these observations. The maintainer
chose to pause Excel Prompt tuning for this issue and continue framework
validation. Neither the later success nor Core's passing regression suite
establishes a semantic fix. This record therefore retains both outcomes and
does not attribute the failure to English-language capability or add a Core
business-quality veto.

## 7. State, permission and file-operation boundaries

- `--allow-write` authorizes the process's registered write Skills, not a new
  approval on every interactive turn. The host sets both the Domain permission
  and Core's `allow_side_effects=True` with the `excel.write` Scope.
- `--files` fixes the authorized input set. Model proposals refer to workbook
  IDs; they cannot add new host-selected paths or enable write permission.
- Recent chat history supports language understanding. `WorkbookSession`
  tracks the real latest saved revision. A past answer is not a substitute for
  current file evidence.
- Exiting ends in-memory history and revision tracking. Files remain on disk;
  a later process must explicitly select a saved file as a new input.
- Writes publish separate versions. Atomicity is per workbook, not across a
  batch. A later file or model-phase failure does not roll back earlier saved
  files; the CLI reports those receipts.
- Core does not automatically retry write capabilities. This permission gate
  is not an OS sandbox, user authentication or protection from hostile
  filesystem races.
- No generic Excel formula recalculation engine, cross-file rollback, macros,
  GUI integration or production-scale benchmark is part of this Example.

## 8. Future live evaluation protocol

Further live evaluation is a separate task from the current documentation and
packaging work. When undertaken, record the provider/model, settings, question,
authorized files, executed arguments/results, evaluation decisions, saved-file
receipts, answer, latency and provider-reported usage. Preserve failed trials.

A useful order is `inspect`, `find`/`calculate`, `format`/`replace`,
`formulas`, `sales_report`, `batch_report` and `unsupported`. Check:

- Did the selected capabilities and files match all requested components?
- Did Evaluator distinguish successful execution from a failed or partial
  business result?
- Were formula column meanings grounded in actual headers?
- Did Answer identify the actual saved copies and distinguish formula text from
  calculated values?
- Were later reads based on the session's current revision?
- Could a Domain extension be implemented through public APIs?

A sufficient initial plan need not cause supplemental execution. After an
initial read, additional steps can be a normal way to decide parameters from
actual evidence rather than a sign of an incorrect initial plan.
