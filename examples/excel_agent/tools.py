"""Read-only Excel tools. Formulas are exposed as formulas, never guessed values."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .cells import bounds, compact, iter_range, numeric, sheet_for
from .errors import DomainError, domain_result
from .workbooks import WorkbookSession


class ExcelTools:
    def __init__(self, session: WorkbookSession) -> None:
        self.session = session

    @domain_result
    def list_workbooks(self) -> dict[str, Any]:
        return {"ok": True, "workbooks": self.session.manifest(), "write_authorized": self.session.permissions.allow_write}

    @domain_result
    def inspect_workbook(self, workbook: str) -> dict[str, Any]:
        wb = self.session.load(workbook)
        try:
            sheets = []
            for sheet in wb.worksheets:
                headers = [compact(sheet.cell(1, col).value)[0] for col in range(1, min(sheet.max_column, 20)+1)]
                sheets.append({"name": sheet.title, "rows": sheet.max_row, "columns": sheet.max_column,
                               "first_row": headers, "first_row_truncated": sheet.max_column > 20,
                               "protected": bool(sheet.protection.sheet), "freeze_panes": sheet.freeze_panes,
                               "auto_filter": sheet.auto_filter.ref})
            return {"ok": True, "workbook": workbook, "revision": self.session.revision(workbook), "sheets": sheets,
                    "formula_mode": "formula_text_no_recalculation"}
        finally:
            wb.close()

    @domain_result
    def read_range(self, workbook: str, sheet: str, cell_range: str, include_styles: bool = False, max_cells: int = 80) -> dict[str, Any]:
        if type(include_styles) is not bool or type(max_cells) is not int or not 1 <= max_cells <= 200:
            raise DomainError("INVALID_READ_OPTIONS", "include_styles must be boolean; max_cells must be between 1 and 200.")
        left, top, right, bottom = bounds(cell_range)
        wb = self.session.load(workbook)
        try:
            ws = sheet_for(wb, sheet)
            cells, text_truncated = [], False
            for row in iter_range(ws, cell_range):
                for cell in row:
                    if len(cells) >= max_cells:
                        break
                    value, clipped = compact(cell.value)
                    text_truncated = text_truncated or clipped
                    item = {"cell": cell.coordinate, "value": None if cell.data_type == "f" else value,
                            "formula": value if cell.data_type == "f" else None}
                    if clipped:
                        item["text_truncated"] = True
                    if include_styles:
                        item["style"] = {"bold": bool(cell.font.bold), "italic": bool(cell.font.italic),
                                         "font_size": cell.font.sz, "fill_rgb": cell.fill.fgColor.rgb if cell.fill.fgColor.type == "rgb" else None,
                                         "horizontal": cell.alignment.horizontal, "number_format": cell.number_format,
                                         "column_width": ws.column_dimensions[cell.column_letter].width,
                                         "row_height": ws.row_dimensions[cell.row].height}
                    cells.append(item)
                if len(cells) >= max_cells:
                    break
            total = (right-left+1)*(bottom-top+1)
            return {"ok": True, "workbook": workbook, "revision": self.session.revision(workbook),
                    "sheet": sheet, "range": cell_range, "requested_cells": total,
                    "returned_cells": len(cells), "truncated": len(cells) < total or text_truncated,
                    "cells": cells, "formula_values_recalculated": False}
        finally:
            wb.close()

    @domain_result
    def find_cells(self, workbook: str, sheet: str, text: str, cell_range: str | None = None, match_case: bool = False) -> dict[str, Any]:
        if not isinstance(text, str) or not text or len(text) > 500 or type(match_case) is not bool:
            raise DomainError("INVALID_SEARCH", "text must have 1-500 characters; match_case must be boolean.")
        wb = self.session.load(workbook)
        try:
            ws = sheet_for(wb, sheet)
            selected = cell_range or ws.calculate_dimension()
            matches, total = [], 0
            needle = text if match_case else text.casefold()
            for row in iter_range(ws, selected):
                for cell in row:
                    if cell.value is None:
                        continue
                    haystack = str(cell.value) if match_case else str(cell.value).casefold()
                    if needle in haystack:
                        total += 1
                        if len(matches) < 40:
                            value, clipped = compact(cell.value)
                            matches.append({"cell": cell.coordinate, "value": value, "is_formula": cell.data_type == "f", "text_truncated": clipped})
            return {"ok": True, "workbook": workbook, "revision": self.session.revision(workbook), "sheet": sheet,
                    "searched_range": selected, "match_count": total, "matches": matches, "truncated": total > len(matches)}
        finally:
            wb.close()

    @domain_result
    def summarize_range(self, workbook: str, sheet: str, cell_range: str) -> dict[str, Any]:
        wb = self.session.load(workbook)
        try:
            ws = sheet_for(wb, sheet)
            numbers, ignored = [], 0
            for row in iter_range(ws, cell_range):
                for cell in row:
                    if cell.data_type == "f":
                        raise DomainError("FORMULA_EVALUATION_UNSUPPORTED", "This range contains formulas. v0.1 does not calculate or trust cached Excel formula values.")
                    if type(cell.value) in (int, float):
                        numbers.append(numeric(cell.value))
                    else:
                        ignored += 1
            if not numbers:
                raise DomainError("NO_NUMERIC_VALUES", "The selected range contains no numeric values.")
            total = sum(numbers, Decimal(0))
            return {"ok": True, "workbook": workbook, "revision": self.session.revision(workbook),
                    "sheet": sheet, "range": cell_range, "numeric_count": len(numbers), "ignored_cells": ignored,
                    "sum": float(total), "average": float(total/len(numbers)),
                    "minimum": float(min(numbers)), "maximum": float(max(numbers)),
                    "calculation_basis": "Python Decimal over numeric literal cells; not Excel formula evaluation"}
        finally:
            wb.close()
