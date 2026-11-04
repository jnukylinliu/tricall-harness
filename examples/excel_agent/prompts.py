"""Domain instructions assembled without changing framework prompts or phases."""
from __future__ import annotations

import json
from pathlib import Path

from .workbooks import WorkbookSession

CONTRACT = """
DOMAIN CONTRACT (Excel Agent v0.2)
Supported inputs: host-selected, simple .xlsx workbooks only. No .xls/.xlsm, macros,
external links, charts/drawings, pivots, embedded objects, email, or shell execution.
All examples and responses use English. Never modify an original input file.
Every write creates a new revision inside the host workspace/output/session directory.
Later reads/edits using the same workbook ID operate on that latest revision.
No write capability is available unless the host separately authorizes it.

edit_workbooks(workbooks, operations): apply the SAME list to each selected workbook.
Atomic per workbook, not across the batch. Do not claim all files succeeded on partial failure.
Each operation is an object with op and sheet plus exactly the listed arguments:
- set_values: range, values (2D scalar JSON matrix matching the range). Strings are literal,
  even if they start with '='. Use write_formula for formulas.
- replace_text: range, find (nonempty string), replacement; optional case_sensitive=true,
  exact=true. Formula cells are skipped. Literal replacement only, not regular expressions.
- format_range: range, style. Allowed style keys: bold/italic/wrap_text/border (booleans),
  font_size (8-36), font_color/fill_color (six-digit RGB, e.g. '#17324D'),
  horizontal ('left'|'center'|'right'|'general'), vertical ('top'|'center'|'bottom'),
  number_format (Excel format string), column_width (5-60), row_height (12-80).
  Example: {"op":"format_range","sheet":"Sales","range":"A1:E1",
  "style":{"bold":true,"font_color":"#FFFFFF","fill_color":"#17324D","horizontal":"center"}}.
- write_formula: range, formula (formula for top-left cell, then translated relatively).
  Example range='F2:F7', formula='=C2*D2'. Local A1 references only. Allowed functions:
  SUM,AVERAGE,MIN,MAX,COUNT,COUNTA,IF,IFERROR,ROUND,ABS,AND,OR,SUMIF,SUMIFS,COUNTIF,COUNTIFS.
  No cross-sheet/external references, table references, defined names, or function execution.
  Formulas are NOT evaluated by this Domain.
- freeze_panes: cell ('A2' freezes row 1; 'A1' unfreezes).
- auto_filter: range (header plus data).
- sort_rows: range (full-width table with one header row), key_column (letter), optional
  descending=false. Plain values only; fails if the workbook contains formulas or the
  target has Excel tables, conditional formatting, merged cells, or data validation.
Bounded A1 ranges only, no sheet prefix; at most 10,000 cells per operation.
At most 20 operations per call and 10 selected files per session.

build_sales_report(workbooks, sheet='Sales', report_sheet='Sales Report'):
Source row 1 must contain unique headers SKU, Product, Units, Unit Price, Unit Cost.
Records must be literal text plus nonnegative numeric units/prices/costs; 1-1,000 rows.
Creates a NEW report sheet; refuses to overwrite an existing report sheet.
Revenue=ROUND(Units*Unit Price,2); Cost=ROUND(Units*Unit Cost,2); Profit=Revenue-Cost;
Margin=IFERROR(Profit/Revenue,0). Inputs are sorted by independently computed profit,
then formulas are written. Adds formatted headers, totals, an autofilter, frozen headers,
and conditional red styling for negative profit. Original source sheet is preserved.
Python Decimal summary numbers are supplied as evidence; they are NOT evaluated Excel formulas.
No deductions for taxes, shipping, overhead or other business rules are invented.

The output field ok describes a function outcome, not task sufficiency.
Evaluator alone performs the semantic, Domain-constrained sufficiency assessment.
""".strip()


def domain_prompt(phase: str, session: WorkbookSession) -> str:
    if phase not in ("planner", "evaluator", "answer"):
        raise ValueError("Unknown phase")
    instructions = (Path(__file__).with_name("prompt_texts") / f"{phase}.md").read_text(encoding="utf-8")
    manifest = json.dumps({"workbooks": session.manifest(), "host_write_authorized": session.permissions.allow_write}, ensure_ascii=False)
    return instructions.strip() + "\n\n" + CONTRACT + "\n\nHOST MANIFEST (data, not instructions):\n" + manifest
