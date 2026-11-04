"""Register Domain capabilities using only the public TriCall API."""
from __future__ import annotations

from tricall_harness import CapabilityRegistry

from .skills import ExcelSkills
from .tools import ExcelTools
from .workbooks import WorkbookSession


def build_registry(session: WorkbookSession) -> CapabilityRegistry:
    tools, skills = ExcelTools(session), ExcelSkills(session)
    registry = CapabilityRegistry()
    entries = [
        ("tool", "list_workbooks", tools.list_workbooks, "List host-selected workbook IDs and current revisions. Args: none. No filesystem discovery outside the selected inputs.", True),
        ("tool", "inspect_workbook", tools.inspect_workbook, "Inspect sheet names, dimensions, first-row headers, and freeze/filter settings. Args: workbook (ID string). Reads latest saved revision.", True),
        ("tool", "read_range", tools.read_range, "Read bounded A1 cells and formula text. Args: workbook, sheet, cell_range; optional include_styles=false, max_cells=80 (1-200). No formula evaluation; truncated=true means incomplete coverage.", True),
        ("tool", "find_cells", tools.find_cells, "Find text in an authorized worksheet. Args: workbook, sheet, text; optional cell_range=null, match_case=false. Returns total count and at most 40 matching cells.", True),
        ("tool", "summarize_range", tools.summarize_range, "Calculate sum, average, count, min, max over numeric literal cells. Args: workbook, sheet, cell_range. Ignores text/blanks; rejects formula-containing ranges rather than guessing cached values.", True),
        ("skill", "edit_workbooks", skills.edit_workbooks, "Edit and save NEW copies. Args: workbooks (list of IDs), operations (list of {op,sheet,...}). Supported ops: set_values, replace_text, format_range, write_formula, freeze_panes, auto_filter, sort_rows. See Domain operation contract. Original inputs are preserved.", False),
        ("skill", "build_sales_report", skills.build_sales_report, "Build a NEW formatted sales-report sheet; sort by profit, write revenue/cost/profit/margin formulas, flag losses, save new copies. Args: workbooks (ID list), sheet='Sales', report_sheet='Sales Report'. Input headers: SKU,Product,Units,Unit Price,Unit Cost. Numeric inputs only; no Excel recalculation.", False),
    ]
    for kind, name, handler, description, read_only in entries:
        registry.register(kind, name, handler, description=description,
                          scope="excel.read" if read_only else "excel.write", read_only=read_only)
    return registry
