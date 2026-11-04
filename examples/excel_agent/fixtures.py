"""Install bundled English synthetic workbooks without overwriting user files."""
from __future__ import annotations

import hashlib
from pathlib import Path

from .errors import DomainError
from .permissions import reject_links

SAMPLE_IDS = ("sales_north", "sales_south")


def initialize_demo(workspace: Path | str) -> list[Path]:
    root = Path(workspace).expanduser().resolve()
    destination = root / "input"
    reject_links(destination, root)
    destination.mkdir(parents=True, exist_ok=True)
    result = []
    for name in SAMPLE_IDS:
        data = (Path(__file__).with_name("sample_data") / f"{name}.xlsx").read_bytes()
        target = destination / f"{name}.xlsx"
        reject_links(target, root)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(data).digest():
                raise DomainError("DEMO_INPUT_EXISTS", "A demo input was modified. Choose a new workspace; initialization never overwrites existing files.")
        else:
            with target.open("xb") as stream:
                stream.write(data)
        result.append(target)
    return result
