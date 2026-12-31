"""Local catalog only. No discovery, global state, import hooks or execution loop."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from .actions import ActionKey, ActionPreview, ActionSpec, Scalar

type Handler = Callable[[], None]
type Factory = Callable[[ActionPreview], Handler]


@dataclass(frozen=True, slots=True)
class Registration:
    spec: ActionSpec
    factory: Factory


class ActionRegistry:
    """Construct once per catalog generation. Resolve exact versions only."""

    def __init__(self, entries: Iterable[Registration]) -> None:
        self._generation = object()
        self._entries: dict[ActionKey, Registration] = {}
        for entry in entries:
            key = entry.spec.key
            if key in self._entries:
                raise ValueError(f"Duplicate registration: {key}")
            if not callable(entry.factory):
                raise TypeError("Expected a handler factory")
            self._entries[key] = entry

    @property
    def generation(self) -> object:
        """Local catalog identity for comparisons only. Grants no permissions."""
        return self._generation

    def describe(self, key: ActionKey) -> ActionSpec:
        return self._entries[key].spec

    def preview(
        self,
        key: ActionKey,
        arguments: Mapping[str, Scalar],
        *,
        grants: frozenset[str],
        budget: int,
    ) -> ActionPreview:
        spec = self.describe(key)
        if type(grants) is not frozenset or not spec.requires.issubset(grants):
            raise PermissionError("Missing action permissions")
        if type(budget) is not int or budget < spec.cost:
            raise ValueError("Insufficient action budget")
        snapshot = dict(arguments)
        if snapshot.keys() != {name for name, _ in spec.fields}:
            raise ValueError("Missing or unexpected arguments")
        values: list[tuple[str, Scalar]] = []
        for name, kind in spec.fields:
            value = snapshot[name]
            if type(value) is not kind:
                raise TypeError(f"Incorrect argument type: {name}")
            values.append((name, value))
        return ActionPreview(spec, tuple(values))

    def bind(
        self,
        key: ActionKey,
        arguments: Mapping[str, Scalar],
        *,
        grants: frozenset[str],
        budget: int,
    ) -> Handler:
        """Revalidate against this catalog. Only trusted test factories are in scope."""
        preview = self.preview(key, arguments, grants=grants, budget=budget)
        return self._entries[key].factory(preview)
