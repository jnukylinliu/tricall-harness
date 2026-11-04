"""Isolated workbook revisions and save receipts, owned entirely by Domain."""
from __future__ import annotations

import hashlib
import io
import os
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openpyxl import load_workbook
from openpyxl.workbook.properties import CalcProperties

from .errors import DomainError
from .permissions import FilePermissions, contained, reject_links

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_WORKBOOK_CELLS = 100_000
UNSUPPORTED_PARTS = (
    "xl/vbaproject", "xl/activex/", "xl/embeddings/", "xl/externallinks/",
    "xl/connections.xml", "xl/querytables/", "xl/pivot", "xl/slicers/",
    "xl/drawings/", "xl/charts/", "xl/macrosheets/", "xl/dialogsheets/",
    "customui/", "_xmlsignatures/",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_bounded(path: Path):
    """Load a bounded, simple workbook. No macros, links, or external execution."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise DomainError("FILE_TOO_LARGE", "Workbook exceeds the 20 MiB input limit.")
    data = path.read_bytes()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > 2000 or sum(m.file_size for m in members) > MAX_UNCOMPRESSED_BYTES:
                raise DomainError("ARCHIVE_TOO_LARGE", "Workbook archive exceeds the configured limits.")
            if any(m.filename.lower().startswith(UNSUPPORTED_PARTS) for m in members):
                raise DomainError("UNSUPPORTED_WORKBOOK_FEATURE", "This version accepts simple cell-based .xlsx files, not macros, external links, drawings, charts, pivots, or embedded objects.")
        workbook = load_workbook(io.BytesIO(data), data_only=False, keep_links=False, rich_text=True)
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError("INVALID_WORKBOOK", f"Workbook could not be loaded ({type(exc).__name__}).") from None
    size = sum(sheet.max_row * sheet.max_column for sheet in workbook.worksheets)
    if size > MAX_WORKBOOK_CELLS or len(workbook.worksheets) > 30:
        workbook.close()
        raise DomainError("WORKBOOK_TOO_LARGE", "Maximum: 30 sheets and 100,000 used-rectangle cells per workbook.")
    return workbook


class WorkbookSession:
    """A single-run workspace. Read IDs point to their latest saved revision.

    Every write works on a fresh in-memory copy and publishes a new filename.
    Originals and earlier output revisions are never overwritten. A batch is
    atomic per workbook, NOT transactional across multiple workbooks. This is
    a trusted local-process example, not protection from hostile filesystem races.
    """

    def __init__(self, permissions: FilePermissions) -> None:
        self.permissions = permissions
        self.session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:10]
        self.output_dir = permissions.root / "output" / self.session_id
        self._current = dict(permissions.inputs)
        self._hashes: dict[str, str] = {}
        self._revisions = {name: 0 for name in permissions.inputs}
        self.saved_receipts: list[dict[str, Any]] = []
        for name, path in permissions.inputs.items():
            wb = load_bounded(path)
            wb.close()
            self._hashes[name] = digest(path)
        self.original_hashes = dict(self._hashes)

    def manifest(self) -> list[dict[str, Any]]:
        return [{"workbook": name, "filename": path.name, "revision": self._revisions[name]}
                for name, path in self.permissions.inputs.items()]

    def current_path(self, workbook: str) -> Path:
        self.permissions.source(workbook)
        path = self._current[workbook]
        reject_links(path, self.permissions.root)
        if not contained(path.resolve(), self.permissions.root):
            raise DomainError("PATH_NOT_AUTHORIZED", "Workbook path is outside the workspace.")
        if digest(path) != self._hashes[workbook]:
            raise DomainError("WORKBOOK_CHANGED", "File changed outside this session; start a new run to inspect it.")
        return path

    def load(self, workbook: str):
        return load_bounded(self.current_path(workbook))

    def revision(self, workbook: str) -> int:
        self.permissions.source(workbook)
        return self._revisions[workbook]

    def _publish(self, workbook: str, wb) -> dict[str, Any]:
        self.permissions.require_write()
        reject_links(self.output_dir, self.permissions.root)
        if not contained(self.output_dir.resolve(), self.permissions.root):
            raise DomainError("OUTPUT_PATH_DENIED", "Output path is outside the workspace.")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        version = self._revisions[workbook] + 1
        target = self.output_dir / f"{workbook}__v{version:03d}_{uuid.uuid4().hex[:8]}.xlsx"
        temporary = self.output_dir / ("." + uuid.uuid4().hex + ".tmp.xlsx")
        wb.calculation = CalcProperties(calcId=0, fullCalcOnLoad=True, forceFullCalc=True, calcMode="auto")
        try:
            wb.save(temporary)
            # Reopen the staged file before it becomes a published output.
            reopened = load_bounded(temporary)
            sheet_info = [{"name": s.title, "rows": s.max_row, "columns": s.max_column} for s in reopened.worksheets]
            formula_count = sum(1 for s in reopened.worksheets for row in s for cell in row if cell.data_type == "f")
            reopened.close()
            sha = digest(temporary)
            byte_count = temporary.stat().st_size
            original_unchanged = digest(self.permissions.source(workbook)) == self.original_hashes[workbook]
            if target.exists():
                raise DomainError("OUTPUT_EXISTS", "Refusing to overwrite an existing output.")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        self._current[workbook] = target
        self._hashes[workbook] = sha
        self._revisions[workbook] = version
        receipt = {
            "workbook": workbook, "saved": True, "revision": version,
            "output_file": target.relative_to(self.permissions.root).as_posix(),
            "bytes": byte_count, "sha256": sha, "reopened_after_save": True,
            "original_unchanged": original_unchanged,
            "sheets": sheet_info, "formula_cells": formula_count,
            "formula_values_recalculated": False,
            "recalculation_required": formula_count > 0,
        }
        self.saved_receipts.append(dict(receipt))
        return receipt

    def mutate(self, workbooks: list[str], action: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
        self.permissions.require_write()
        self.permissions.validate_targets(workbooks)
        results: list[dict[str, Any]] = []
        for name in workbooks:
            wb = None
            try:
                wb = self.load(name)
                changes = action(wb)
                receipt = self._publish(name, wb)
                receipt["changes"] = changes
                results.append({"ok": True, **receipt})
            except DomainError as exc:
                results.append({"ok": False, "workbook": name, "saved": False, "error": exc.receipt()})
            except OSError as exc:
                results.append({"ok": False, "workbook": name, "saved": False,
                                "error": {"code": "FILE_IO_ERROR", "message": f"File operation failed ({type(exc).__name__}); inspect prior receipts before any retry."}})
            except Exception as exc:
                # Preserve completed receipts from earlier files in the batch.
                # Avoid forwarding raw library errors (which may contain data).
                results.append({"ok": False, "workbook": name, "saved": False,
                                "error": {"code": "OPERATION_FAILED", "message": f"Operation failed ({type(exc).__name__}); inspect prior receipts before retrying."}})
            finally:
                if wb is not None:
                    wb.close()
        successes = sum(item["ok"] for item in results)
        return {"ok": successes == len(results), "requested_files": len(results),
                "saved_files": successes, "partial_success": 0 < successes < len(results),
                "atomicity": "per_workbook_not_across_batch", "results": results}
