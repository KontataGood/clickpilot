"""Versioned domain values for an in-memory catalog of trusted actions."""

from dataclasses import dataclass

type Scalar = str | int | bool
type Field = tuple[str, type[str] | type[int] | type[bool]]


def _name(value: str) -> None:
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError("Expected a non-empty name without surrounding whitespace")


@dataclass(frozen=True, slots=True)
class ActionKey:
    action_id: str
    version: int

    def __post_init__(self) -> None:
        _name(self.action_id)
        if type(self.version) is not int or self.version < 1:
            raise ValueError("Expected a positive integer version")


@dataclass(frozen=True, slots=True)
class ActionSpec:
    key: ActionKey
    fields: tuple[Field, ...]
    requires: frozenset[str]
    cost: int

    def __post_init__(self) -> None:
        if type(self.key) is not ActionKey:
            raise TypeError("Expected an action key")
        if type(self.cost) is not int or self.cost < 1:
            raise ValueError("Expected a positive integer cost")
        if type(self.requires) is not frozenset or type(self.fields) is not tuple:
            raise TypeError("Schema and permissions must be immutable")
        for permission in self.requires:
            _name(permission)
        names: set[str] = set()
        for field in self.fields:
            if type(field) is not tuple:
                raise TypeError("Field definitions must be tuples")
            name, kind = field
            _name(name)
            if name in names or kind not in (str, int, bool):
                raise ValueError("Duplicate or unsupported field")
            names.add(name)


@dataclass(frozen=True, slots=True)
class ActionPreview:
    spec: ActionSpec
    arguments: tuple[tuple[str, Scalar], ...]
