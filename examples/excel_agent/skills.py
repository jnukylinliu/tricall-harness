"""Excel business capabilities, not Harness evaluation or planning logic."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from .cells import literal, numeric, sheet_for
from .errors import DomainError, domain_result
from .operations import apply_operations
from .workbooks import WorkbookSession

REQUIRED_HEADERS = ("SKU", "Product", "Units", "Unit Price", "Unit Cost")
MONEY = '#,##0.00;[Red](#,##0.00);"-"'


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def make_sales_report(wb, sheet: str, report_sheet: str) -> dict[str, Any]:
    source = sheet_for(wb, sheet)
    if not isinstance(report_sheet, str) or not report_sheet.strip() or len(report_sheet) > 31 or any(c in report_sheet for c in '[]:*?/\\'):
        raise DomainError("INVALID_REPORT_SHEET", "Choose a valid Excel worksheet title of at most 31 characters.")
    if report_sheet.casefold() in {name.casefold() for name in wb.sheetnames}:
        raise DomainError("REPORT_SHEET_EXISTS", "Report worksheet already exists; choose a new title rather than overwrite it.")
    if wb.security is not None and wb.security.lockStructure:
        raise DomainError("PROTECTED_WORKBOOK", "Workbook structure is protected.")
    headers = [source.cell(1, col).value for col in range(1, source.max_column+1)]
    if any(headers.count(name) != 1 for name in REQUIRED_HEADERS):
        raise DomainError("REPORT_SCHEMA_MISMATCH", "Source row 1 must contain each required header exactly once: SKU, Product, Units, Unit Price, Unit Cost.")
    indexes = [headers.index(name)+1 for name in REQUIRED_HEADERS]
    rows = []
    for index in range(2, source.max_row+1):
        values = [source.cell(index, column).value for column in indexes]
        if all(value is None for value in values):
            continue
        sku, product, units_raw, price_raw, cost_raw = values
        if not isinstance(sku, str) or not sku.strip() or not isinstance(product, str) or not product.strip():
            raise DomainError("INVALID_PRODUCT", "Every sales record needs literal SKU and Product text.")
        if any(source.cell(index, column).data_type == "f" for column in indexes):
            raise DomainError("REPORT_FORMULA_INPUT_UNSUPPORTED", "Sales-report inputs must be literal values, not formulas or cached results.")
        units, price, cost = map(numeric, (units_raw, price_raw, cost_raw))
        if min(units, price, cost) < 0:
            raise DomainError("NEGATIVE_SALES_INPUT", "Units, Unit Price and Unit Cost must be nonnegative.")
        revenue, total_cost = money(units*price), money(units*cost)
        profit = revenue-total_cost
        rows.append({"sku": sku, "product": product, "units": units, "price": price, "cost": cost,
                     "revenue": revenue, "total_cost": total_cost, "profit": profit})
    if not rows or len(rows) > 1000:
        raise DomainError("REPORT_ROW_LIMIT", "Sales report requires between 1 and 1,000 nonempty product rows.")
    rows.sort(key=lambda row: row["profit"], reverse=True)
    report = wb.create_sheet(report_sheet)
    report.sheet_view.showGridLines = False
    report.merge_cells("A1:I1")
    report["A1"] = "Sales performance report"
    report["A1"].font = Font(name="Calibri", size=20, bold=True, color="FF17324D")
    report.row_dimensions[1].height = 34
    report.merge_cells("A2:I2")
    report["A2"] = f"Source: {sheet} | Sorted by profit, highest first | Source worksheet preserved"
    report["A2"].font = Font(name="Calibri", size=10, color="FF526578")
    report.row_dimensions[2].height = 23
    labels = [*REQUIRED_HEADERS, "Revenue", "Cost", "Profit", "Margin"]
    for column, label in enumerate(labels, 1):
        cell = report.cell(4, column, label)
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFFFF")
        cell.fill = PatternFill("solid", fgColor="FF17324D")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    report.row_dimensions[4].height = 27
    for row_number, record in enumerate(rows, 5):
        inputs = [record["sku"], record["product"], float(record["units"]), float(record["price"]), float(record["cost"])]
        for column, value in enumerate(inputs, 1):
            literal(report.cell(row_number, column), value)
        report.cell(row_number, 6, f"=ROUND(C{row_number}*D{row_number},2)")
        report.cell(row_number, 7, f"=ROUND(C{row_number}*E{row_number},2)")
        report.cell(row_number, 8, f"=F{row_number}-G{row_number}")
        report.cell(row_number, 9, f"=IFERROR(H{row_number}/F{row_number},0)")
        report.row_dimensions[row_number].height = 23
        for cell in report[row_number]:
            cell.font = Font(name="Calibri", size=11, color="FF1F2937")
            cell.alignment = Alignment(vertical="center", horizontal="left" if cell.column < 3 else "right")
            if row_number % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="FFF1F5F9")
            if 4 <= cell.column <= 8:
                cell.number_format = MONEY
            if cell.column == 9:
                cell.number_format = '0.0%;[Red](0.0%);"-"'
    last = 4 + len(rows)
    totals_row = last + 2
    report.cell(totals_row, 2, "TOTAL")
    for column in (3, 6, 7, 8):
        letter = get_column_letter(column)
        report.cell(totals_row, column, f"=SUM({letter}5:{letter}{last})")
    report.cell(totals_row, 9, f"=IFERROR(H{totals_row}/F{totals_row},0)")
    for cell in report[totals_row]:
        cell.font = Font(name="Calibri", size=11, bold=True, color="FF17324D")
        cell.border = Border(top=Side(style="thin", color="FF94A3B8"))
        if 6 <= cell.column <= 8:
            cell.number_format = MONEY
    report.cell(totals_row, 9).number_format = "0.0%"
    report.row_dimensions[totals_row].height = 27
    report.merge_cells(start_row=totals_row+2, start_column=1, end_row=totals_row+2, end_column=9)
    note = report.cell(totals_row+2, 1, "Formulas are written, not evaluated by this Agent. Recalculate in Excel before relying on displayed formula values.")
    note.font = Font(name="Calibri", size=10, italic=True, color="FF526578")
    note.alignment = Alignment(wrap_text=True, vertical="center")
    report.row_dimensions[totals_row+2].height = 31
    widths = [12, 24, 11, 15, 15, 15, 15, 15, 13]
    for index, width in enumerate(widths, 1):
        report.column_dimensions[get_column_letter(index)].width = width
    report.freeze_panes = "C5"
    report.auto_filter.ref = f"A4:I{last}"
    report.conditional_formatting.add(f"H5:H{last}", CellIsRule(operator="lessThan", formula=["0"],
        font=Font(color="FFB42318"), fill=PatternFill("solid", fgColor="FFFEE4E2")))
    revenue_total = sum((row["revenue"] for row in rows), Decimal(0))
    cost_total = sum((row["total_cost"] for row in rows), Decimal(0))
    loss_rows = [row for row in rows if row["profit"] < 0]
    return {"skill": "build_sales_report", "source_sheet": sheet, "report_sheet": report_sheet,
            "data_range": f"A5:I{last}", "totals_row": totals_row, "product_rows": len(rows),
            "sorted_by": "profit_descending", "negative_profit_rule": f"H5:H{last} < 0: red text and pale red fill",
            "negative_profit_count": len(loss_rows), "negative_profit_skus": [row["sku"] for row in loss_rows[:20]],
            "negative_profit_skus_truncated": len(loss_rows) > 20,
            "summary_basis": "Independent Python Decimal calculation from numeric source cells, NOT evaluated Excel formula values",
            "summary": {"units": float(sum((row["units"] for row in rows), Decimal(0))),
                        "revenue": float(revenue_total), "cost": float(cost_total), "profit": float(revenue_total-cost_total)},
            "formula_values_recalculated": False}


class ExcelSkills:
    def __init__(self, session: WorkbookSession) -> None:
        self.session = session

    @domain_result
    def edit_workbooks(self, workbooks: list[str], operations: list[dict[str, Any]]) -> dict[str, Any]:
        return self.session.mutate(workbooks, lambda wb: apply_operations(wb, operations))

    @domain_result
    def build_sales_report(self, workbooks: list[str], sheet: str = "Sales", report_sheet: str = "Sales Report") -> dict[str, Any]:
        return self.session.mutate(workbooks, lambda wb: make_sales_report(wb, sheet, report_sheet))
