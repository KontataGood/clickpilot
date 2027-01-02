"""Windows field values for an injected memory recorder. No native bindings."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .input_guard import Admission, GuardSession, InputGuard
from .windows_display import Monitor, project


class Button(Enum):
    LEFT = (0x0002, 0x0004)
    RIGHT = (0x0008, 0x0010)


class Modifier(Enum):
    LEFT_SHIFT = 0xA0
    LEFT_CTRL = 0xA2


@dataclass(frozen=True, slots=True)
class Move:
    dx: int
    dy: int

    @property
    def flags(self) -> int:
        return 0x0001 | 0x4000 | 0x8000  # MOVE | VIRTUALDESK | ABSOLUTE

    def __post_init__(self) -> None:
        if any(type(n) is not int or not 0 <= n <= 65535 for n in (self.dx, self.dy)):
            raise ValueError("Invalid desktop point")


@dataclass(frozen=True, slots=True)
class Edge:
    control: Button | Modifier
    down: bool

    def __post_init__(self) -> None:
        if type(self.control) not in (Button, Modifier) or type(self.down) is not bool:
            raise ValueError("Invalid edge")

    @property
    def flags(self) -> int:
        if isinstance(self.control, Button):
            return self.control.value[0 if self.down else 1]
        return 0 if self.down else 0x0002  # KEYEVENTF_KEYUP


type Command = Move | Edge


class CommandPreview:
    """One fixed target and chord per guard. Retain across repeated steps."""

    def __init__(
        self, *, snapshot: tuple[Monitor, ...], current: Callable[[], tuple[Monitor, ...]],
        monitor: str, x: int, y: int, button: Button, modifiers: tuple[Modifier, ...],
        check: Callable[[str], Admission], record: Callable[[Command], int],
    ) -> None:
        if (type(button) is not Button or type(modifiers) is not tuple
                or any(type(key) is not Modifier for key in modifiers)
                or len(set(modifiers)) != len(modifiers)):
            raise ValueError("Invalid chord")
        move = Move(*project(snapshot, lambda: snapshot, monitor, x, y))
        controls = {control.name: control for control in (*modifiers, button)}
        self._resources = ("MOVE", *controls)

        def admit(name: str) -> Admission:
            project(snapshot, current, monitor, x, y)
            return check(name)

        def change(name: str, down: bool) -> int:
            if name == "MOVE":
                # No inverse movement or recorder call during unwinding.
                return record(move) if down else 1
            return record(Edge(controls[name], down))

        # A shared recorder carries the interlock across target and catalog changes.
        session = record if isinstance(record, GuardSession) else None
        self._guard = InputGuard(admit, change, session=session)

    @property
    def blocked(self) -> bool:
        return self._guard.blocked

    def stop(self) -> None:
        self._guard.stop()

    def perform(self) -> None:
        self._guard.perform(self._resources)
