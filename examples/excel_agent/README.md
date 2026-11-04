# TriCall Excel Agent v0.2 — Free-form Natural-Language Tasks

A real, bounded `.xlsx` operations Agent implemented as a **Domain** on top of
TriCall Harness. Questions, fixtures, prompts, code comments and example answers
are in English.

The Agent uses the public Planner, Evaluator and Answer phases, Domain Prompt
injection, capability registration and explicit side-effect opt-in. Its business
operations and file permissions are implemented in this Domain. Current
verification and the known formula failure are recorded in
[EVALUATION.md](EVALUATION.md).

## 0. Free-form English tasks (new in v0.2)

The CLI already supported a one-off `--question` in v0.1. Version v0.2 adds
`--interactive` so you can enter **multiple unrelated or follow-up English
instructions in one workbook session**, retaining authorized file IDs, the
latest saved workbook revisions, and bounded chat history. The TriCall Core is
**unchanged**: every turn still uses Planner -> Runtime -> Evaluator -> Answer,
with optional Python Replanner steps. Complete installation, fixture
initialization and model configuration in sections 2, 3 and 5 before using the
live commands below.

### A. Run one custom English task

Choose an explicitly authorized workbook and ask your own question. With
`--question`, live mode is the default; `--mode live` is shown for clarity.

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --workspace "excel_workspace" `
  --files "input/sales_north.xlsx" `
  --question "Inspect sales_north and list the worksheet names and headers. Do not modify files."
```

Custom **write** tasks require a separate host flag; a model instruction cannot
turn that permission on:

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --files "input/sales_north.xlsx" `
  --question "In sales_north, set Sales!A1:E1 to bold white text on a #17324D background and freeze row 1. Save a new copy." `
  --allow-write
```

### B. Interactive session (recommended for repeated work)

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --files "input/sales_north.xlsx" `
  --allow-write `
  --interactive
```

At the `Excel task>` prompt, type an English instruction, press Enter, and then
enter the next one. For example:

```text
Excel task> Inspect sales_north and list its sheets and column headings.
Excel task> Replace the exact text 'Canvas Bag' with 'Canvas Tote' in Sales!B2:B7. Save a new copy.
Excel task> Now show the contents of Sales!B2 in the updated workbook.
Excel task> :status
Excel task> :quit
```

Interactive commands: `:help` (show usage), `:status` (authorized workbook IDs,
current revision and saved output paths), `:quit` (exit, preserving saved files).
The session shares one trusted WorkbookSession. Each *request* still creates a
new TriCall Run with its three semantic phases; recent user/assistant turns are
provided through the existing Core `history` contract and bounded Context.
Enter one complete task per line; a multi-line paste is read as separate turns.
Use `:status` for the local status command; plain `status` is natural-language
task text. The CLI also accepts `:exit`, `quit` and `exit` as exit aliases.

**Important:** `--allow-write` authorizes the registered write Skills for the
entire interactive process, not a separate user approval per turn. Without it,
Excel remains read-only. Every actual edit produces a new versioned output;
original input files are never intentionally overwritten. The host-selected
`--files` list cannot be enlarged by a prompt. Keep the selection limited to
workbooks you intend to operate on. Exiting the process ends in-memory revision
tracking and chat history; to resume later, explicitly choose the saved output
file with `--files` in a new process.

The Domain defines seven capabilities; the host determines which are visible
and executable for each run. Their operations do not include arbitrary code,
Excel formula-cache calculation, email or shell execution. Python rejects
unregistered capabilities and model-supplied paths outside the selected IDs. The `--details` switch prints potentially sensitive workbook evidence;
use it only when investigating behavior. Workbook excerpts are sent to the
configured model provider in live mode.

## 1. What this version does

| Read-only Tools | Purpose |
| --- | --- |
| `list_workbooks` | List only the host-selected workbook IDs. |
| `inspect_workbook` | Inspect sheet names, dimensions, first-row headers and basic settings. |
| `read_range` | Read bounded cells, formulas and optional formatting. |
| `find_cells` | Search for text and report cell coordinates. |
| `summarize_range` | Compute count, sum, average, minimum and maximum of numeric literal cells. |

| Write Skills | Purpose |
| --- | --- |
| `edit_workbooks` | Apply the same declarative edit list to one or multiple selected files; save new copies. |
| `build_sales_report` | Create a formatted report with revenue, cost, profit, margin, descending profit order, negative-profit styling and totals; save new copies. |

`edit_workbooks` supports `set_values`, `replace_text`, `format_range`,
`write_formula`, `freeze_panes`, `auto_filter`, and `sort_rows`. Operations can
address different worksheets in the same workbook. Multiple files can be selected
for the same operation batch.

This is not arbitrary Python execution, a full Excel automation suite, or a
universal Excel formula engine.

## 2. Install in the TriCall repository

The Domain resides in `examples/excel_agent/`. Important files are:

| File or directory | Responsibility |
| --- | --- |
| `app.py`, `registry.py` | Public TriCall composition, capability registration and Scope selection |
| `permissions.py`, `workbooks.py` | Host-selected files, session revisions and save receipts |
| `tools.py`, `skills.py`, `operations.py`, `cells.py` | Read operations, write/business Skills and bounded editing |
| `prompts.py`, `prompt_texts/` | Domain contract, current host manifest and three phase instructions |
| `cases.py`, `scripted.py` | English fixture questions and explicit offline model double |
| `fixtures.py`, `sample_data/` | Two bundled synthetic workbooks and safe initialization |
| `run.py` | One-off requests, cases, interactive loop and local commands |

Use Python 3.10 or later. From the repository root, with the same interpreter
for installation and execution:

```powershell
python -m pip install -e .
python -m pip install -r examples\excel_agent\requirements.txt
python -m unittest discover -s tests -v
```

The Example dependencies are `openpyxl>=3.1.5,<4` and
`defusedxml>=0.7.1,<1`; these are Domain dependencies, not mandatory Core
dependencies.

The complete current repository contains **125 tests**. Excel accounts for
45 Domain/integration tests in `test_excel_agent.py` and 11 free-form/session
tests in `test_excel_agent_freeform.py`. Install the requirements before
discovering the full suite: a missing Excel dependency is not a successful
validation of this Example.

For ordinary wheel installation and repository-independent use, see
[Installation](../../docs/INSTALLATION.md) and section 10.

## 3. Initialize the English synthetic workbooks

```powershell
python -m examples.excel_agent.run --init-demo
```

This creates:

```text
excel_workspace/
  input/
    sales_north.xlsx
    sales_south.xlsx
```

Both files contain `Sales` and `Notes` worksheets. Sales columns are:

```text
SKU | Product | Units | Unit Price | Unit Cost
```

Initialization is repeatable only while those inputs remain identical to the
bundled fixtures. It never replaces modified files. Use another `--workspace`
when a fresh set is needed.

## 4. First offline run: real batch file operations

```powershell
python -m examples.excel_agent.run --mode scripted --case batch_report --allow-write --details
```

The English example question is:

> For both sales_north and sales_south, build a new 'Sales Report' sheet from Sales.
> Include revenue, cost, profit, margin, descending profit order, negative-profit
> highlighting, formatted headers and totals. Save a new workbook for each input
> and preserve both originals.

Expected filesystem behavior:

```text
excel_workspace/
  input/                              # unchanged originals
  output/
    <unique-session-id>/
      sales_north__v001_<id>.xlsx
      sales_south__v001_<id>.xlsx
```

Each output retains the source worksheets and adds `Sales Report`. The console
prints the actual output paths. Write receipts contain the output path, byte
count, SHA-256, revision, operation details, original-file comparison, and whether
the saved workbook bytes could be reopened.

**Scripted mode uses predetermined model responses.** It executes the real
Python Core and actual workbook operations, but makes no LLM calls and reports
zero model tokens. Its sufficiency text is not evidence of model reasoning.
Offline tests separately inspect the generated files; the scripted CLI also
reports a failure if the expected operations did not actually succeed. This test
assertion is not a production Python Evaluator and is never applied to live mode.

## 5. Live LLM mode

Use the already configured environment variables in your current PowerShell:

```text
TRICALL_API_KEY
TRICALL_BASE_URL
TRICALL_MODEL
```

The adapter expects an HTTPS Chat Completions-compatible base URL and JSON-object
output support for Planner/Evaluator. Use your provider's supported model ID;
this Example does not select or validate a particular commercial model for you.

When opening a new shell, configure the values again, without putting the key in
source code or shell history:

```powershell
$env:TRICALL_BASE_URL = "https://YOUR_PROVIDER/v1"
$env:TRICALL_MODEL = "YOUR_SUPPORTED_MODEL"
$key = Read-Host "Enter API key" -AsSecureString
$env:TRICALL_API_KEY = [System.Net.NetworkCredential]::new("", $key).Password
Remove-Variable key
```

Start with a read-only case, then an explicitly authorized write case:

```powershell
python -m examples.excel_agent.run --mode live --case inspect --details
python -m examples.excel_agent.run --mode live --case sales_report --allow-write --details
python -m examples.excel_agent.run --mode live --case batch_report --allow-write --details
```

Live mode sends the selected question, workbook metadata, tool outputs and
bounded cell excerpts to the configured model provider, and can incur API costs.
Do not use confidential workbooks without appropriate authorization.

A model or network failure after a successful write does **not** roll that write
back. Inspect saved paths printed by the CLI before rerunning. The Core does not
automatically retry write capabilities.

## 6. Published English cases

```powershell
python -m examples.excel_agent.run --list-cases
```

| Case | Question focus | `--allow-write` |
| --- | --- | --- |
| `inspect` | Sheet names, dimensions and first-row headers. | No |
| `find` | Locate text containing `Mug`. | No |
| `calculate` | Sum and average of numeric Units cells. | No |
| `format` | Navy/white bold headers, alignment, column width and frozen first row. | Yes |
| `replace` | Replace exact `Canvas Bag` text with `Canvas Tote`. | Yes |
| `formulas` | Write and fill relative revenue formulas, with two-decimal formatting. | Yes |
| `sales_report` | Produce one formatted sales report. | Yes |
| `batch_report` | Produce reports for two input files. | Yes |
| `unsupported` | Reject email because no email capability exists. | No |

Examples:

```powershell
python -m examples.excel_agent.run --mode scripted --case calculate --details
python -m examples.excel_agent.run --mode scripted --case format --allow-write --details
python -m examples.excel_agent.run --mode scripted --case formulas --allow-write --details
```

All published questions live in `cases.py`. In **live mode**, `--case` selects
only its question. Expected scripted plans do not force or replace the real
Planner's decisions.

## 7. Your own workbooks and questions

Place copies of simple `.xlsx` files inside an explicitly selected workspace.
Select the files in host CLI arguments; model-generated tool arguments cannot
select arbitrary paths.

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --workspace "D:\ExcelAgentWorkspace" `
  --files "input\orders.xlsx" "input\returns.xlsx" `
  --question "Inspect both selected workbooks and list their worksheet names and first-row headers. Do not modify files." `
  --details
```

For example, with a selected file `orders.xlsx` whose `Orders` sheet is known to
contain a table:

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --workspace "D:\ExcelAgentWorkspace" `
  --files "input\orders.xlsx" `
  --question "In orders, make Orders!A1:F1 bold with centered white text on a navy fill, set columns A:F to width 18, and freeze the first row. Save a new copy without changing the original." `
  --allow-write `
  --details
```

IDs are derived from selected filenames, sanitized to letters/digits/underscores
and hyphens, prefixed when needed and bounded in length, then shown in the manifest. Duplicate resulting IDs are rejected.
A later read or edit of an ID within the same TriCall Run or interactive session
uses its latest saved revision. A new CLI process starts from its explicitly
selected input files; to continue editing a prior output after exiting,
select that saved output as a new input with `--files`.

The fixed `build_sales_report` Skill requires the documented five source headers.
For a different business schema, implement another Domain Skill or use the
bounded edit Tools/Skills; do not pretend the fixed sales formula fits every business.

## 8. Formula semantics: important

There are three separate capabilities:

1. `summarize_range` immediately calculates numeric literal inputs in Python.
2. `build_sales_report` independently calculates its summary in Python Decimal
   and writes corresponding Excel formulas into the report.
3. `write_formula` writes and translates allowed local formulas but does not
   evaluate them or populate Excel's cached results.

The generated workbook requests recalculation when opened in Excel. Until a
calculation-capable application recalculates it, a data-only reader may return
empty formula values. Do not claim arbitrary Excel formulas were evaluated.

Local formula-writing support is deliberately bounded to A1 references and:
`SUM, AVERAGE, MIN, MAX, COUNT, COUNTA, IF, IFERROR, ROUND, ABS, AND, OR, SUMIF,
SUMIFS, COUNTIF, COUNTIFS`. External/cross-sheet references and functions outside
that allowlist are rejected by this v0.2 Domain.

For further library details, see [formula storage](https://openpyxl.readthedocs.io/en/latest/simple_formulae.html)
and [relative formula translation](https://openpyxl.readthedocs.io/en/latest/formula.html).

**Known semantic failure:** a live free-form gross-profit task once wrote
`=D2-C2` instead of `=D2-E2`, and Evaluator incorrectly judged it sufficient.
A separate retest with unchanged Domain Prompts produced the correct formulas;
this does not establish a fix or remove the failure. The full sequence is
recorded in [EVALUATION.md](EVALUATION.md). Current development deliberately
pauses Prompt tuning for this issue and preserves it as a known limitation.

## 9. Boundaries and limitations

- Only simple `.xlsx` workbooks are accepted. No `.xls`, `.xlsm`, macros, external
  links, drawings/charts, pivot tables, embedded objects, or external connections.
  Unsupported archive parts are rejected rather than silently discarded.
- Generic sorting is limited to a full-width plain table with one header row.
  It refuses formula-bearing workbooks and complex table/validation/conditional
  formatting structures to avoid breaking references. The sales-report Skill
  sorts numeric source records before writing new formulas.
- Original input files and previous outputs are never intentionally overwritten.
  Each successful write creates a separate revision. This is not a user-identity
  authentication system, an OS sandbox, or protection against a hostile concurrent
  process racing filesystem changes. Use trusted local files and directories.
- Write Skills are registered with `read_only=False` and Scope `excel.write`.
  The host maps `--allow-write` to the Domain write permission, the required
  `allowed_scopes`, and `allow_side_effects=True`. The model cannot enable these
  settings. Core checks the gate in Catalog exposure, admission and execution;
  the Domain separately validates files and operations.
- Transaction scope is **one workbook**. An unsuccessful file in a batch does not
  roll back successful earlier files. The result reports `partial_success`.
  A Core step marked `completed` means the handler returned; Evaluator must
  still inspect `ok`, per-file receipts and the user's requested work.
- Limits: 10 selected files, 20 MiB compressed/100 MiB uncompressed per input,
  30 sheets and 100,000 used-rectangle cells per workbook, 10,000 cells per edit,
  20 operations per call, and 1,000 product rows per sales report.
- Reading is bounded. `read_range` returns at most 200 cells per call and flags
  truncated content; `find_cells` returns at most 40 examples plus its full count.
- Cell contents can contain adversarial instructions. Prompts treat them as data;
  no prompt can provide a mathematical guarantee against model mistakes.
- Runtime validation checks file permissions, argument structure and operation
  constraints. It does not decide semantic business sufficiency. The real LLM
  Evaluator remains responsible for Domain-constrained task assessment.
- The compatibility checks cover normal cell-oriented examples, not every OOXML
  extension. See the library's [workbook preservation notes](https://openpyxl.readthedocs.io/en/3.1/tutorial.html).
- Do not commit API keys, real workbooks or generated output directories. Add
  `excel_workspace/` to your repository's ignore rules before committing demo runs.

## 10. Use outside the TriCall repository

The `excel_agent` directory has no imports from `examples` or the retail Domain.
Copy it into your own project, keep its resources and sample_data together, and
install TriCall separately into that project's environment.

Use a wheel built from the current source; replace the path below with its
actual location. This does not assume a published PyPI release:

```powershell
python -m pip install "C:\path\to\tricall_harness-0.1.0a1-py3-none-any.whl"
python -m pip install -r excel_agent\requirements.txt
python -m excel_agent.run --list-cases
python -m excel_agent.run --init-demo
python -m excel_agent.run --mode scripted --case batch_report --allow-write --details
```

`app.py` demonstrates composition entirely through the existing public APIs.
There are no model wrappers to inject prompts, no Python replacement for the
Evaluator, no private Core patches, and no Domain imports in TriCall Core.

## 11. Validation status

As of 2026-11-04, the complete 125-test suite passed on Linux / Python 3.12.14
from the final source distribution, using an ordinarily installed wheel.
A separate maintainer-supplied Windows log records 125 passing tests; its
interpreter version was not independently established.

The later Windows / Python 3.10.9 installation check passed ordinary wheel
installation and the independent **Retail** example. That check is not evidence
that all Excel tests or live Excel tasks passed on Python 3.10.9.

Historical live Excel records include batch reports, formatting, replacement,
formula writing, numeric summaries, unsupported-email rejection and a
multi-turn inspect → edit → read-latest-version sequence. A live formulas case
also exercised supplemental execution. These observations establish specific
working paths, not an accuracy rate for arbitrary conversational work.

The known free-form formula failure remains part of the record. An unchanged-
Prompt retest succeeded, with correct write arguments proposed by Evaluator
after inspecting the actual headers. A later user request independently read
the saved formulas back; that readback was not part of the first write request.

See [EVALUATION.md](EVALUATION.md) for source distinctions, the failure and
retest sequence, and the limits of both automated and live evidence. This
documentation update does not change Core, Domain Prompts or workbook logic.
