"""Bounded cell operations and JSON-friendly evidence."""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from openpyxl.utils.cell import range_boundaries

from .errors import DomainError

ADDRESS = re.compile(r"^\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6})?$")
MAX_OPERATION_CELLS = 10_000


def sheet_for(workbook, name: str, *, write: bool = False):
    if not isinstance(name, str) or name not in workbook.sheetnames:
        raise DomainError("UNKNOWN_SHEET", "Use an existing worksheet name from inspect_workbook.")
    sheet = workbook[name]
    if write and sheet.protection.sheet:
        raise DomainError("PROTECTED_SHEET", "Protected worksheets are not editable by this example.")
    return sheet


def bounds(cell_range: str) -> tuple[int, int, int, int]:
    if not isinstance(cell_range, str) or not ADDRESS.fullmatch(cell_range):
        raise DomainError("INVALID_RANGE", "Use a bounded A1 range such as B2:E20, without a sheet prefix.")
    left, top, right, bottom = range_boundaries(cell_range.upper())
    if left > right or top > bottom or right > 16384 or bottom > 1048576:
        raise DomainError("INVALID_RANGE", "Range is outside Excel's row/column bounds.")
    if (right - left + 1) * (bottom - top + 1) > MAX_OPERATION_CELLS:
        raise DomainError("RANGE_TOO_LARGE", "Each operation is limited to 10,000 cells.")
    return left, top, right, bottom


def iter_range(sheet, cell_range: str):
    left, top, right, bottom = bounds(cell_range)
    yield from sheet.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right)


def editable_range(sheet, cell_range: str):
    left, top, right, bottom = bounds(cell_range)
    for merged in sheet.merged_cells.ranges:
        if not (right < merged.min_col or left > merged.max_col or bottom < merged.min_row or top > merged.max_row):
            raise DomainError("MERGED_RANGE_UNSUPPORTED", "Editing merged ranges is not supported in v0.1.")
    return left, top, right, bottom


def as_json(value: Any) -> Any:
    if value is None or type(value) in (str, int, bool):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    return str(value)


def compact(value: Any, limit: int = 200) -> tuple[Any, bool]:
    value = as_json(value)
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + " [TRUNCATED]", True
    return value, False


def numeric(value: Any) -> Decimal:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise DomainError("NON_NUMERIC_INPUT", "Calculation requires finite numeric cell values, not text or formulas.")
    return Decimal(str(value))


def literal(cell, value: Any) -> None:
    if value is not None and type(value) not in (str, int, float, bool):
        raise DomainError("INVALID_CELL_VALUE", "Cell values must be scalar JSON values or null.")
    if isinstance(value, float) and not math.isfinite(value):
        raise DomainError("INVALID_CELL_VALUE", "Non-finite numbers are not supported.")
    if isinstance(value, str):
        if len(value) > 32767 or re.search(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", value):
            raise DomainError("INVALID_CELL_TEXT", "Cell text is too long or contains invalid control characters.")
    cell.value = value
    # Literal values must never silently become a formula or Excel error type.
    if isinstance(value, str):
        cell.data_type = "s"
