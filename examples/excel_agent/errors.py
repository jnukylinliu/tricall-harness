"""Safe, explicit Domain errors; never a replacement for LLM evaluation."""
from __future__ import annotations

from functools import wraps
from typing import Any, Callable


class DomainError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def receipt(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


def domain_result(function: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    """Return known input/permission failures as facts visible to Evaluator.

    Unexpected failures still propagate to the Harness runtime. `ok` describes
    a function outcome, NOT whether the user's whole task is sufficient.
    """
    @wraps(function)
    def wrapped(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return function(*args, **kwargs)
        except DomainError as exc:
            return {"ok": False, "error": exc.receipt()}
    return wrapped
