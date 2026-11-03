"""Per-instance registry; no global Tool/Skill business imports."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from ..core.errors import ContractError
from ..core.models import CapabilitySpec, StepKind, StepProposal


@dataclass(frozen=True)
class RegisteredCapability:
    spec: CapabilitySpec
    handler: Callable[..., Any]


class CapabilityRegistry:
    """Only explicitly registered and scope-authorized read-only capabilities execute.

    `scope='public'` is available to every run. Additional scopes must be
    explicitly passed to TriCallHarness.run(allowed_scopes=...).

    `read_only` is a developer declaration, not a sandbox. Register only
    trusted handlers. Side-effecting handlers are blocked in this version.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], RegisteredCapability] = {}

    def register(
        self,
        kind: StepKind,
        name: str,
        handler: Callable[..., Any],
        *,
        description: str,
        scope: str = "public",
        read_only: bool = True,
    ) -> None:
        # Reuse proposal validation for kind/name (no ID or LLM coupling).
        StepProposal(kind=kind, name=name)
        if not callable(handler):
            raise ContractError("Handler must be callable")
        if not isinstance(description, str) or not description.strip():
            raise ContractError("Description is required for the LLM catalog")
        if not isinstance(scope, str) or not scope.strip():
            raise ContractError("Scope must be nonempty")
        if type(read_only) is not bool:
            raise ContractError("read_only must be a bool")
        key = (kind, name)
        if key in self._entries:
            raise ContractError(f"Duplicate capability: {kind}/{name}")
        self._entries[key] = RegisteredCapability(
            CapabilitySpec(kind, name, description, scope, read_only), handler
        )

    def register_tool(
        self, name: str, handler: Callable[..., Any], *, description: str,
        scope: str = "public", read_only: bool = True,
    ) -> None:
        self.register("tool", name, handler, description=description, scope=scope, read_only=read_only)

    def register_skill(
        self, name: str, handler: Callable[..., Any], *, description: str,
        scope: str = "public", read_only: bool = True,
    ) -> None:
        self.register("skill", name, handler, description=description, scope=scope, read_only=read_only)

    def register_retriever(
        self, name: str, handler: Callable[..., Any], *, description: str,
        scope: str = "public", read_only: bool = True,
    ) -> None:
        self.register("retrieval", name, handler, description=description, scope=scope, read_only=read_only)

    @staticmethod
    def _visible_scopes(allowed_scopes: Iterable[str]) -> frozenset[str]:
        return frozenset({"public", *allowed_scopes})

    def catalog(self, allowed_scopes: Iterable[str] = ()) -> tuple[CapabilitySpec, ...]:
        allowed = self._visible_scopes(allowed_scopes)
        return tuple(sorted(
            (entry.spec for entry in self._entries.values()
             if entry.spec.read_only and entry.spec.scope in allowed),
            key=lambda spec: (spec.kind, spec.name),
        ))

    def resolve(
        self, kind: StepKind, name: str, allowed_scopes: Iterable[str] = ()
    ) -> RegisteredCapability | None:
        entry = self._entries.get((kind, name))
        if entry is None or not entry.spec.read_only:
            return None
        if entry.spec.scope not in self._visible_scopes(allowed_scopes):
            return None
        return entry
