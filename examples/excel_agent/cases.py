"""English example questions and scripted plans; never used to route live input."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def step(kind: str, name: str, **arguments: Any) -> dict[str, Any]:
    return {"kind": kind, "name": name, "arguments": arguments}


@dataclass(frozen=True)
class Case:
    question: str
    steps: tuple[dict[str, Any], ...]
    writes: bool = False
    sufficient: bool = True


CASES = {
    "inspect": Case("Inspect sales_north. List the worksheets, their dimensions, and their first-row headers. Do not modify any file.",
                    (step("tool", "inspect_workbook", workbook="sales_north"),)),
    "find": Case("Find all cells containing 'Mug' in the Sales worksheet of sales_north. Do not modify any file.",
                 (step("tool", "find_cells", workbook="sales_north", sheet="Sales", text="Mug"),)),
    "calculate": Case("Calculate the sum and average of Units in Sales!C2:C7 in sales_north. Do not modify any file.",
                      (step("tool", "summarize_range", workbook="sales_north", sheet="Sales", cell_range="C2:C7"),)),
    "format": Case("In sales_north, make Sales!A1:E1 bold with white text on a navy (#17324D) fill, center the headers, set columns A:E to width 18, and freeze row 1. Save a new copy and preserve the original.",
                   (step("skill", "edit_workbooks", workbooks=["sales_north"], operations=[
                       {"op":"format_range", "sheet":"Sales", "range":"A1:E1", "style":{"bold":True,"font_color":"#FFFFFF","fill_color":"#17324D","horizontal":"center","column_width":18}},
                       {"op":"freeze_panes", "sheet":"Sales", "cell":"A2"},
                   ]),), True),
    "replace": Case("In sales_north, replace the exact text 'Canvas Bag' with 'Canvas Tote' in Sales!B2:B7. Save a new copy and preserve the original.",
                    (step("skill", "edit_workbooks", workbooks=["sales_north"], operations=[
                        {"op":"replace_text","sheet":"Sales","range":"B2:B7","find":"Canvas Bag","replacement":"Canvas Tote"}
                    ]),), True),
    "formulas": Case("In sales_north, set Sales!F1 to 'Revenue', fill F2:F7 with row-relative formulas for Units multiplied by Unit Price, and format F2:F7 to two decimal places. Save a new copy. Formula writing is enough; do not claim recalculation.",
                     (step("skill", "edit_workbooks", workbooks=["sales_north"], operations=[
                         {"op":"set_values","sheet":"Sales","range":"F1","values":[["Revenue"]]},
                         {"op":"write_formula","sheet":"Sales","range":"F2:F7","formula":"=C2*D2"},
                         {"op":"format_range","sheet":"Sales","range":"F2:F7","style":{"number_format":"0.00"}},
                     ]),), True),
    "sales_report": Case("Build a sales report for sales_north using the Sales worksheet. Calculate revenue, cost, profit and margin per product; sort by profit descending; highlight negative profit in red; format headers and totals; and save the report on a new 'Sales Report' sheet in a new workbook. Preserve the original file.",
                         (step("skill", "build_sales_report", workbooks=["sales_north"]),), True),
    "batch_report": Case("For both sales_north and sales_south, build a new 'Sales Report' sheet from Sales. Include revenue, cost, profit, margin, descending profit order, negative-profit highlighting, formatted headers and totals. Save a new workbook for each input and preserve both originals.",
                         (step("skill", "build_sales_report", workbooks=["sales_north", "sales_south"]),), True),
    "unsupported": Case("Email sales_north to a colleague without creating or modifying any workbook.", (), sufficient=False),
}
