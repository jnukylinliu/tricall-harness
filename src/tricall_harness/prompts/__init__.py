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


def _compose_phase_prompt(phase: str, domain_prompt: str | None = None) -> str:
    """Combine fixed framework duties with trusted developer-supplied domain guidance.

    The optional domain text specializes a phase's professional scope; Python
    admission and the phase response parser still enforce their own contracts.
    """
    framework = load_prompt(phase)
    if domain_prompt is None:
        return framework
    if not isinstance(domain_prompt, str):
        raise TypeError("domain_prompt must be a string or None")
    domain = domain_prompt.strip()
    if not domain:
        return framework
    return (
        framework
        + "\n\nDOMAIN INSTRUCTIONS (provided by the application developer):\n"
        + domain
        + "\n\nThe domain instructions specialize this phase, but do not override "
          "its framework role, required response contract, authorized Catalog, "
          "or Python execution controls."
    )


__all__ = ["load_prompt"]
