"""Host-selected workbook allowlist and write gate. Not an OS sandbox."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from .errors import DomainError


def contained(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def reject_links(path: Path, root: Path) -> None:
    """Reject symlink/reparse aliases under the selected workspace."""
    current = path
    while contained(current, root):
        is_junction = getattr(current, "is_junction", lambda: False)
        if current.is_symlink() or is_junction():
            raise DomainError("LINK_PATH_DENIED", "Linked paths are not supported in this workspace.")
        if current == root:
            break
        current = current.parent


class FilePermissions:
    """Constructed by the application, never from model-supplied arguments."""

    def __init__(self, workspace: Path | str, files: Iterable[Path | str], *, allow_write: bool = False) -> None:
        if type(allow_write) is not bool:
            raise ValueError("allow_write must be a bool")
        self.root = Path(workspace).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise DomainError("INVALID_WORKSPACE", "Workspace must be an existing directory.")
        paths = list(files)
        if not 1 <= len(paths) <= 10:
            raise DomainError("WORKBOOK_LIMIT", "Select between 1 and 10 input workbooks.")
        self.allow_write = allow_write
        self.inputs: dict[str, Path] = {}
        for index, item in enumerate(paths, 1):
            path = Path(item).expanduser()
            if not path.is_absolute():
                path = self.root / path
            reject_links(path.absolute(), self.root)
            try:
                path = path.resolve(strict=True)
            except OSError:
                raise DomainError("INPUT_NOT_FOUND", "A selected input file does not exist.") from None
            if not contained(path, self.root) or not path.is_file():
                raise DomainError("PATH_NOT_AUTHORIZED", "Input files must be inside the selected workspace.")
            if path.suffix.lower() != ".xlsx" or path.name.startswith("~$"):
                raise DomainError("UNSUPPORTED_FILE", "Only ordinary .xlsx workbooks are supported.")
            workbook_id = re.sub(r"[^A-Za-z0-9_-]", "_", path.stem).strip("_")
            if not workbook_id or not workbook_id[0].isalpha():
                workbook_id = f"book_{index}_{workbook_id}".rstrip("_")
            workbook_id = workbook_id[:64]
            if workbook_id in self.inputs or path in self.inputs.values():
                raise DomainError("DUPLICATE_INPUT", "Select files with distinct workbook IDs and paths.")
            self.inputs[workbook_id] = path

    def source(self, workbook: str) -> Path:
        if not isinstance(workbook, str) or workbook not in self.inputs:
            raise DomainError("UNKNOWN_WORKBOOK", "Use a workbook ID from the host-provided manifest, not a path.")
        return self.inputs[workbook]

    def require_write(self) -> None:
        if not self.allow_write:
            raise DomainError("WRITE_NOT_AUTHORIZED", "The host has not enabled writing for this run.")

    def validate_targets(self, workbooks: list[str]) -> list[str]:
        if not isinstance(workbooks, list) or not workbooks or len(workbooks) > 10:
            raise DomainError("INVALID_TARGETS", "workbooks must be a nonempty list of at most 10 IDs.")
        for workbook in workbooks:
            self.source(workbook)
        if len(set(workbooks)) != len(workbooks):
            raise DomainError("DUPLICATE_TARGET", "Each workbook may appear only once in a batch.")
        return workbooks
