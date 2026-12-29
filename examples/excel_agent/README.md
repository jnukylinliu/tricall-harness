# Excel Agent v0.2

Use English instructions to inspect selected `.xlsx` files and save changes as new versions. The example runs on TriCall's public `Agent` API. All bundled workbooks contain synthetic data.

**Start with the offline demo.** Live mode sends questions, workbook metadata and selected cell contents to your provider. The CLI defaults to read-only operations. In an interactive process, `--allow-write` authorizes the write Skills for the entire session.

## 1. Install and inspect the sample workbooks

Use Python 3.10 or newer. Run these commands from the repository root in one environment. Only this example and its tests require the [Excel dependencies](requirements.txt).

```powershell
python -m pip install -e .
python -m pip install -r examples/excel_agent/requirements.txt
python -m examples.excel_agent.run --init-demo
python -m examples.excel_agent.run --mode scripted --case inspect --details
```

The default workspace is `excel_workspace`. Initialization creates `input/sales_north.xlsx` and `input/sales_south.xlsx`. Each workbook has `Sales` and `Notes` sheets. The sales columns are `SKU`, `Product`, `Units`, `Unit Price` and `Unit Cost`.

Initialization leaves matching inputs alone and refuses to replace modified files. To start fresh, choose a new `--workspace` and pass it to every command. Scripted cases require unchanged sample files. They run real handlers with fixed model replies, require no API key and report token usage as unavailable.

## 2. Save a report offline

```powershell
python -m examples.excel_agent.run --mode scripted --case batch_report --allow-write --details
```

Each output keeps the original worksheets and adds a `Sales Report` sheet with revenue, cost, profit, margin, totals and negative-profit highlighting. Rows are sorted by descending profit.

Saved copies appear under a unique session folder.

```text
excel_workspace/
  input/                              # unchanged originals
  output/
    <unique-session-id>/
      sales_north__v001_<id>.xlsx
      sales_south__v001_<id>.xlsx
```

The CLI prints the saved paths. Each receipt includes the byte count, SHA-256, revision, operations, original-file comparison and whether the copy could be reopened. The scripted command checks the actual operation receipts. Reopening a workbook does not verify column choices or recalculate formulas.

## 3. Choose a case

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

Use `--case` with either `--mode scripted` or `--mode live`. Without an explicit mode, a built-in case uses the scripted adapter. With a live model, the case supplies only the question. The model selects the steps.

## 4. Connect a live model

Real model requests can incur charges. Use only files approved for that provider. The HTTPS Chat Completions adapter requests JSON objects for Planner and Evaluator. Set `TRICALL_API_KEY`, `TRICALL_BASE_URL` and `TRICALL_MODEL` in the current shell. The CLI does not load `.env` files automatically. If needed, replace the placeholders and enter the key at the prompt.

```powershell
$env:TRICALL_BASE_URL = "https://YOUR_PROVIDER/v1"
$env:TRICALL_MODEL = "YOUR_SUPPORTED_MODEL"
$key = Read-Host "Enter API key" -AsSecureString
$env:TRICALL_API_KEY = [System.Net.NetworkCredential]::new("", $key).Password
Remove-Variable key
```

### Inspect a workbook

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --workspace "excel_workspace" `
  --files "input/sales_north.xlsx" `
  --question "Inspect sales_north and list the worksheet names and headers. Do not modify files."
```

The model sees the selected workbook IDs and the evidence returned by the registered handlers. If `--files` is omitted, the CLI selects **both sample workbooks**. With `--question` or `--interactive`, the default mode is live. The `--files` option is available only in live mode. Use `--details` carefully because it can print workbook content.

### Save a formatted copy

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --files "input/sales_north.xlsx" `
  --question "In sales_north, set Sales!A1:E1 to bold white text on a #17324D background and freeze row 1. Save a new copy." `
  --allow-write
```

### Continue in one session

```powershell
python -m examples.excel_agent.run `
  --mode live `
  --files "input/sales_north.xlsx" `
  --allow-write `
  --interactive
```

At the `Excel task>` prompt, enter one English instruction per line and wait for the result before continuing.

```text
Excel task> Inspect sales_north and list its sheets and column headings.
Excel task> Replace the exact text 'Canvas Bag' with 'Canvas Tote' in Sales!B2:B7. Save a new copy.
Excel task> Now show the contents of Sales!B2 in the updated workbook.
Excel task> :status
Excel task> :quit
```

Use `:help` for commands, `:status` for workbook IDs, revisions and output paths, and `:quit` to exit. The CLI also accepts `:exit`, `quit` and `exit`. Plain `status` goes to the model.

Each turn starts a new TriCall run. The session carries recent conversation history and tracks the latest saved workbook for each ID. The file selection and write permission remain fixed until exit. Omit `--allow-write` for a read-only session. If a later step or model call fails, check the saved paths before retrying. Earlier saves remain on disk.

## 5. Use your own workbooks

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

The `build_sales_report` Skill requires the five sales headers in section 1. For another schema, use the bounded editing operations or register a dedicated Skill.

## 6. Available capabilities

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

## 7. Formulas and verification

1. `summarize_range` immediately calculates numeric literal inputs in Python.
2. `build_sales_report` independently calculates its summary in Python Decimal
   and writes corresponding Excel formulas into the report.
3. `write_formula` is an operation of `edit_workbooks`. It writes and translates allowed local formulas without populating cached results.

The generated workbook requests recalculation when opened in Excel. Until a
calculation-capable application recalculates it, a data-only reader may return
empty formula values. Do not claim arbitrary Excel formulas were evaluated.

The `write_formula` operation supports A1 references and these functions.
`SUM, AVERAGE, MIN, MAX, COUNT, COUNTA, IF, IFERROR, ROUND, ABS, AND, OR, SUMIF,
SUMIFS, COUNTIF, COUNTIFS`. External/cross-sheet references and functions outside
that allowlist are rejected by this v0.2 Domain.

For further library details, see [formula storage](https://openpyxl.readthedocs.io/en/latest/simple_formulae.html)
and [relative formula translation](https://openpyxl.readthedocs.io/en/latest/formula.html).

**Known failure.** A live request for gross profit per unit wrote `=D2-C2`, subtracting Units instead of Unit Cost. Evaluator accepted the result. A fresh session with the same prompts wrote `=D2-E2`. A separate readback request verified the formulas. The [evaluation record](EVALUATION.md#6-known-free-form-formula-failure-and-independent-retest) preserves both outcomes. This remains an open limitation.

## 8. Workbooks, limits and permissions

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

## 9. Adapt the example

| File or directory | Responsibility |
| --- | --- |
| `app.py`, `registry.py` | Public TriCall composition, capability registration and Scope selection |
| `permissions.py`, `workbooks.py` | Host-selected files, session revisions and save receipts |
| `tools.py`, `skills.py`, `operations.py`, `cells.py` | Read operations, write/business Skills and bounded editing |
| `prompts.py`, `prompt_texts/` | Domain contract, current host manifest and three phase instructions |
| `cases.py`, `scripted.py` | English fixture questions and explicit offline model double |
| `fixtures.py`, `sample_data/` | Two bundled synthetic workbooks and safe initialization |
| `run.py` | CLI cases, interactive session and local commands |

For a separate application, copy the `excel_agent` directory with its `prompt_texts`, `sample_data` and requirements. Use a [wheel built from this checkout](../../docs/INSTALLATION.md#3-build-the-distribution). Replace the example wheel path with the real location.

```powershell
python -m pip install "C:\path\to\tricall_harness-0.1.0a1-py3-none-any.whl"
python -m pip install -r excel_agent\requirements.txt
python -m excel_agent.run --list-cases
python -m excel_agent.run --init-demo
python -m excel_agent.run --mode scripted --case batch_report --allow-write --details
```

## 10. Validation

Run `python -m unittest discover -s tests -p "test_excel*.py" -v` from the checkout root. The [evaluation record](EVALUATION.md) covers 56 offline tests, historical model runs and known limits. See [installation results](../../docs/INSTALLATION.md#7-verified-environments-and-limits) for separate packaging checks.
