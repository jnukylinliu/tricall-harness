"""Packaged, versioned default prompts used by the three LLM phases."""
from __future__ import annotations

from functools import lru_cache
from importlib import resources

_PROMPT_NAMES = frozenset({"planner", "evaluator", "answer"})


@lru_cache(maxsize=3)
def load_prompt(phase: str) -> str:
    """Read a bundled prompt; works both from source and an installed wheel."""
    if phase not in _PROMPT_NAMES:
        raise ValueError(f"Unknown TriCall prompt phase: {phase!r}")
    return resources.files("tricall_harness.prompts").joinpath(f"{phase}.md").read_text(encoding="utf-8").strip()


__all__ = ["load_prompt"]
