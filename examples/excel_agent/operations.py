"""Declarative Excel edits. No eval(), arbitrary Python, shell, or model code."""
from __future__ import annotations

import re
from copy import copy
from typing import Any

from openpyxl.formula import Tokenizer
from openpyxl.formula.translate import Translator
from openpyxl.styles import Border, PatternFill, Side
from openpyxl.utils import get_column_letter

from .cells import ADDRESS, bounds, editable_range, iter_range, literal, sheet_for
from .errors import DomainError

FUNCTIONS = frozenset({"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "IF", "IFERROR", "ROUND", "ABS", "AND", "OR", "SUMIF", "SUMIFS", "COUNTIF", "COUNTIFS"})
STYLE_KEYS = frozenset({"bold", "italic", "font_size", "font_color", "fill_color", "horizontal", "vertical", "wrap_text", "number_format", "column_width", "row_height", "border"})
OPERATIONS = {
    "set_values": ({"range", "values"}, set()),
    "replace_text": ({"range", "find", "replacement"}, {"case_sensitive", "exact"}),
    "format_range": ({"range", "style"}, set()),
    "write_formula": ({"range", "formula"}, set()),
    "freeze_panes": ({"cell"}, set()),
    "auto_filter": ({"range"}, set()),
    "sort_rows": ({"range", "key_column"}, {"descending"}),
}


def check_formula(formula: str) -> None:
    if not isinstance(formula, str) or not formula.startswith("=") or len(formula) > 1000:
        raise DomainError("INVALID_FORMULA", "Use a formula beginning with '=' and at most 1,000 characters.")
    if any(x in formula for x in ("!", "[", "]", "|", ";", "\\")):
        raise DomainError("FORMULA_NOT_ALLOWED", "Only local A1 formulas are supported; external links, DDE, and cross-sheet references are not accepted.")
    try:
        tokens = Tokenizer(formula).items
    except Exception:
        raise DomainError("INVALID_FORMULA", "Formula could not be tokenized.") from None
    if not tokens:
        raise DomainError("INVALID_FORMULA", "Formula expression is empty.")
    for token in tokens:
        if token.type == "FUNC" and token.subtype == "OPEN" and token.value[:-1].upper() not in FUNCTIONS:
            raise DomainError("FORMULA_FUNCTION_NOT_ALLOWED", "Function is outside the documented local formula allowlist.")
        if token.type == "OPERAND" and token.subtype == "RANGE":
            if not ADDRESS.fullmatch(token.value):
                raise DomainError("FORMULA_REFERENCE_NOT_ALLOWED", "Only bounded local A1 references are supported; names and table references are excluded.")
            bounds(token.value)
        if token.type == "OPERAND" and token.subtype == "ERROR":
            raise DomainError("INVALID_FORMULA", "Formula contains an Excel error literal.")


def _color(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"#?[0-9A-Fa-f]{6}", value):
        raise DomainError("INVALID_COLOR", "Use a six-digit RGB color, for example #17324D.")
    return "FF" + value.lstrip("#").upper()


def _bool(value: Any) -> bool:
    if type(value) is not bool:
        raise DomainError("INVALID_BOOLEAN", "Boolean options must be true or false.")
    return value


def _dimension(value: Any, minimum: float, maximum: float) -> float:
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise DomainError("INVALID_DIMENSION", f"Size must be between {minimum} and {maximum}.")
    return float(value)


def format_range(sheet, cell_range: str, style: dict[str, Any]) -> dict[str, Any]:
    left, top, right, bottom = editable_range(sheet, cell_range)
    if not isinstance(style, dict) or not style or set(style) - STYLE_KEYS:
        raise DomainError("INVALID_STYLE", "Use nonempty style properties documented in the Domain contract.")
    for key in ("bold", "italic", "wrap_text", "border"):
        if key in style:
            _bool(style[key])
    for key in ("font_color", "fill_color"):
        if key in style:
            _color(style[key])
    if "font_size" in style:
        _dimension(style["font_size"], 8, 36)
    if "column_width" in style:
        _dimension(style["column_width"], 5, 60)
    if "row_height" in style:
        _dimension(style["row_height"], 12, 80)
    if "number_format" in style and (not isinstance(style["number_format"], str) or len(style["number_format"]) > 100):
        raise DomainError("INVALID_NUMBER_FORMAT", "Number format must be a string of at most 100 characters.")
    if "horizontal" in style and style["horizontal"] not in ("left", "center", "right", "general"):
        raise DomainError("INVALID_ALIGNMENT", "Unsupported horizontal alignment.")
    if "vertical" in style and style["vertical"] not in ("top", "center", "bottom"):
        raise DomainError("INVALID_ALIGNMENT", "Unsupported vertical alignment.")
    for row in iter_range(sheet, cell_range):
        for cell in row:
            font, alignment = copy(cell.font), copy(cell.alignment)
            for key, attribute in (("bold", "bold"), ("italic", "italic"), ("font_size", "sz")):
                if key in style:
                    setattr(font, attribute, style[key])
            if "font_color" in style:
                font.color = _color(style["font_color"])
            cell.font = font
            if "fill_color" in style:
                cell.fill = PatternFill("solid", fgColor=_color(style["fill_color"]))
            for key, attribute in (("horizontal", "horizontal"), ("vertical", "vertical"), ("wrap_text", "wrap_text")):
                if key in style:
                    setattr(alignment, attribute, style[key])
            cell.alignment = alignment
            if "number_format" in style:
                cell.number_format = style["number_format"]
            if "border" in style:
                side = Side(style="thin", color="FFD7E0E8") if style["border"] else Side()
                cell.border = Border(left=side, right=side, top=side, bottom=side)
    if "column_width" in style:
        for column in range(left, right + 1):
            sheet.column_dimensions[get_column_letter(column)].width = style["column_width"]
    if "row_height" in style:
        for row_index in range(top, bottom + 1):
            sheet.row_dimensions[row_index].height = style["row_height"]
    return {"range": cell_range, "formatted_cells": (right-left+1)*(bottom-top+1), "style": style}


def _sort_rows(workbook, sheet, operation: dict[str, Any]) -> dict[str, Any]:
    left, top, right, bottom = editable_range(sheet, operation["range"])
    if left != 1 or right != sheet.max_column or bottom <= top:
        raise DomainError("SORT_FULL_ROWS_REQUIRED", "Sort a full-width table range including exactly one header row.")
    if sheet.tables or len(sheet.conditional_formatting) or sheet.data_validations.count:
        raise DomainError("SORT_COMPLEX_SHEET", "Generic sorting supports plain value-only tables, not Excel tables, validation, or conditional formatting.")
    if any(cell.data_type == "f" for s in workbook.worksheets for row in s for cell in row):
        raise DomainError("SORT_FORMULAS_UNSUPPORTED", "Generic sort requires a formula-free workbook to avoid breaking references; the sales-report Skill sorts inputs before writing formulas.")
    key = operation["key_column"]
    if not isinstance(key, str) or key.upper() not in [get_column_letter(i) for i in range(left, right + 1)]:
        raise DomainError("INVALID_SORT_KEY", "key_column must be a column letter inside the sorted range.")
    key_index = [get_column_letter(i) for i in range(left, right + 1)].index(key.upper())
    descending = _bool(operation.get("descending", False))
    snapshots = []
    for row in sheet.iter_rows(min_row=top+1, max_row=bottom, min_col=left, max_col=right):
        snapshots.append([(c.value, copy(c._style), copy(c.comment), copy(c.hyperlink), c.data_type) for c in row])
    active = [r for r in snapshots if r[key_index][0] is not None]
    blanks = [r for r in snapshots if r[key_index][0] is None]
    kinds = {"number" if type(r[key_index][0]) in (int, float) else "text" if isinstance(r[key_index][0], str) else "other" for r in active}
    if len(kinds) > 1 or "other" in kinds:
        raise DomainError("MIXED_SORT_TYPES", "Sort key must contain only numbers or only text, plus optional blanks.")
    active.sort(key=lambda r: r[key_index][0], reverse=descending)
    for target_row, values in zip(range(top+1, bottom+1), active + blanks):
        for column, (value, style, comment, hyperlink, data_type) in enumerate(values, left):
            cell = sheet.cell(target_row, column)
            cell.value, cell._style, cell.comment = value, style, comment
            cell.data_type = data_type
            cell.hyperlink = hyperlink
    return {"range": operation["range"], "sorted_rows": len(snapshots), "key_column": key.upper(), "descending": descending}


def apply_operations(workbook, operations: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(operations, list) or not 1 <= len(operations) <= 20:
        raise DomainError("INVALID_OPERATIONS", "Supply between 1 and 20 declarative operations.")
    reports = []
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("op") not in OPERATIONS:
            raise DomainError("UNKNOWN_OPERATION", "Operation is not in the documented Domain allowlist.")
        kind = operation["op"]
        required, optional = OPERATIONS[kind]
        required = required | {"op", "sheet"}
        if required - set(operation) or set(operation) - required - optional:
            raise DomainError("INVALID_OPERATION_ARGUMENTS", f"Invalid or missing arguments for {kind}.")
        sheet = sheet_for(workbook, operation["sheet"], write=True)
        detail: dict[str, Any]
        if kind == "set_values":
            left, top, right, bottom = editable_range(sheet, operation["range"])
            values = operation["values"]
            if not isinstance(values, list) or len(values) != bottom-top+1 or any(not isinstance(row, list) or len(row) != right-left+1 for row in values):
                raise DomainError("VALUE_SHAPE_MISMATCH", "values must be a 2D array matching the entire target range.")
            for row_index, row in enumerate(values, top):
                for column, value in enumerate(row, left):
                    literal(sheet.cell(row_index, column), value)
            detail = {"range": operation["range"], "written_cells": (right-left+1)*(bottom-top+1), "literal_text_only": True}
        elif kind == "replace_text":
            editable_range(sheet, operation["range"])
            find, replacement = operation["find"], operation["replacement"]
            if not isinstance(find, str) or not find or not isinstance(replacement, str):
                raise DomainError("INVALID_REPLACEMENT", "find must be nonempty text; replacement must be text.")
            case = _bool(operation.get("case_sensitive", True))
            exact = _bool(operation.get("exact", True))
            pattern = re.compile(re.escape(find), 0 if case else re.IGNORECASE)
            changed, examples, skipped = 0, [], 0
            for row in iter_range(sheet, operation["range"]):
                for cell in row:
                    if cell.data_type == "f":
                        skipped += 1
                        continue
                    if not isinstance(cell.value, str):
                        continue
                    original = cell.value
                    match = pattern.fullmatch(original) if exact else pattern.search(original)
                    if match:
                        updated = replacement if exact else pattern.sub(lambda _: replacement, original)
                        if updated != original:
                            literal(cell, updated)
                            changed += 1
                            if len(examples) < 12:
                                examples.append(cell.coordinate)
            detail = {"range": operation["range"], "changed_cells": changed, "changed_examples": examples, "formula_cells_skipped": skipped}
        elif kind == "format_range":
            detail = format_range(sheet, operation["range"], operation["style"])
        elif kind == "write_formula":
            left, top, right, bottom = editable_range(sheet, operation["range"])
            formula = operation["formula"]
            check_formula(formula)
            origin = f"{get_column_letter(left)}{top}"
            for row in iter_range(sheet, operation["range"]):
                for cell in row:
                    try:
                        translated = Translator(formula, origin=origin).translate_formula(cell.coordinate)
                    except Exception:
                        raise DomainError("FORMULA_TRANSLATION_FAILED", "Relative formula translation exceeded supported references.") from None
                    check_formula(translated)
                    cell.value = translated
            detail = {"range": operation["range"], "formula_cells_written": (right-left+1)*(bottom-top+1), "origin_formula": formula, "formula_values_recalculated": False}
        elif kind == "freeze_panes":
            cell = operation["cell"]
            if not isinstance(cell, str) or ":" in cell:
                raise DomainError("INVALID_FREEZE_CELL", "Provide one A1 cell; A2 freezes the first row.")
            bounds(cell)
            sheet.freeze_panes = cell.upper().replace("$", "")
            detail = {"freeze_panes": sheet.freeze_panes}
        elif kind == "auto_filter":
            bounds(operation["range"])
            sheet.auto_filter.ref = operation["range"]
            detail = {"auto_filter": sheet.auto_filter.ref}
        else:
            detail = _sort_rows(workbook, sheet, operation)
        reports.append({"op": kind, "sheet": sheet.title, **detail})
    return {"operations_applied": len(reports), "operations": reports}
